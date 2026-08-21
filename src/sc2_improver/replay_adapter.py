"""Narrow replay-parser adapter used by the TvZ extraction spike.

Third-party replay objects stop at this module. Callers receive JSON-compatible,
versioned application records with integer game loops as canonical time.
"""

from __future__ import annotations

import hashlib
import importlib.metadata
from collections import Counter
from pathlib import Path
from time import perf_counter
from typing import Any, Iterable

import sc2reader
from spawningtool.parser import parse_replay


EXTRACTION_SCHEMA_VERSION = 1
CHECKPOINT_LOOPS = (6_720, 8_064, 9_408)  # 5:00, 6:00, 7:00 at 22.4 loops/sec.
DISPLAY_SECONDS_PER_LOOP = 1 / 22.4
LIFECYCLE_TYPES = {
    "UnitBornEvent",
    "UnitInitEvent",
    "UnitDoneEvent",
    "UnitTypeChangeEvent",
    "UnitDiedEvent",
}
COMMAND_SUFFIX = "CommandEvent"
UNIT_TYPE_ALIASES = {
    "BarracksFlying": "Barracks",
    "CommandCenterFlying": "CommandCenter",
    "FactoryFlying": "Factory",
    "LiberatorAG": "Liberator",
    "OrbitalCommandFlying": "OrbitalCommand",
    "SiegeTankSieged": "SiegeTank",
    "StarportFlying": "Starport",
    "SupplyDepotLowered": "SupplyDepot",
    "VikingAssault": "Viking",
    "VikingFighter": "Viking",
    "WidowMineBurrowed": "WidowMine",
}
NON_COUNTABLE_UNIT_PREFIXES = ("Beacon",)
NON_COUNTABLE_UNIT_TYPES = {"KD8Charge", "MULE"}
COSMETIC_UPGRADE_PREFIXES = ("Reward", "Spray")


def _package_version(name: str) -> str:
    return importlib.metadata.version(name)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as replay_file:
        for chunk in iter(lambda: replay_file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_sha256(path: Path) -> str | None:
    try:
        return _sha256(path)
    except OSError:
        return None


def _player_pid(value: Any) -> int | None:
    player = getattr(value, "player", None)
    if player is not None:
        return getattr(player, "pid", None)
    unit = getattr(value, "unit", None)
    owner = getattr(unit, "owner", None)
    if owner is not None:
        return getattr(owner, "pid", None)
    controller = getattr(value, "unit_controller", None)
    if controller is not None:
        return getattr(controller, "pid", None)
    return None


def _display_time(loop: int) -> str:
    total_seconds = round(loop * DISPLAY_SECONDS_PER_LOOP)
    minutes, seconds = divmod(total_seconds, 60)
    return f"{minutes}:{seconds:02d}"


def _unit_name(event: Any) -> str | None:
    explicit = getattr(event, "unit_type_name", None)
    if explicit:
        return str(explicit)
    unit = getattr(event, "unit", None)
    name = getattr(unit, "name", None)
    return str(name) if name else None


def _canonical_unit_name(name: str | None) -> str | None:
    return UNIT_TYPE_ALIASES.get(name, name) if name else None


def _is_countable_unit(name: str | None) -> bool:
    return bool(
        name
        and name not in NON_COUNTABLE_UNIT_TYPES
        and not name.startswith(NON_COUNTABLE_UNIT_PREFIXES)
    )


def _normalize_players(replay: Any) -> list[dict[str, Any]]:
    return [
        {
            "id": player.pid,
            "name": player.name,
            "selected_race": player.pick_race,
            "actual_race": player.play_race,
            "team": getattr(player.team, "number", None),
            "result": player.result,
        }
        for player in replay.players
    ]


def _terran_matchup(replay: Any, terran_pid: int) -> str | None:
    opponents = [player.play_race for player in replay.players if player.pid != terran_pid]
    if len(opponents) != 1:
        return None
    opponent_code = {"Terran": "T", "Zerg": "Z", "Protoss": "P"}.get(opponents[0])
    return f"Tv{opponent_code}" if opponent_code else None


def _normalize_actions(
    parsed: dict[str, Any], player_pid: int, warnings: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    player = parsed["players"].get(player_pid)
    if not player:
        raise ValueError(f"spawningtool output omitted player {player_pid}")

    actions: list[dict[str, Any]] = []
    for item in player.get("buildOrder", []):
        name = item.get("name")
        loop = round(item.get("frame", 0))
        if not name:
            warnings.append(
                {"code": "unknown_action_name", "player_id": player_pid, "loop": loop, "raw": dict(item)}
            )
        actions.append(
            {
                "loop": loop,
                "display_time": item.get("time") or _display_time(loop),
                "name": name,
                "supply": item.get("supply"),
                "is_worker": bool(item.get("is_worker", False)),
            }
        )
    return actions


def _normalize_commands(
    events: Iterable[Any], player_pid: int, cutoff_loop: int
) -> list[dict[str, Any]]:
    commands: list[dict[str, Any]] = []
    for event in events:
        if event.frame > cutoff_loop or not type(event).__name__.endswith(COMMAND_SUFFIX):
            continue
        if _player_pid(event) != player_pid:
            continue
        if not getattr(event, "has_ability", False):
            continue
        commands.append(
            {
                "loop": int(event.frame),
                "kind": type(event).__name__,
                "ability_id": getattr(event, "ability_id", None),
                "ability_name": getattr(event, "ability_name", None),
            }
        )
    return commands


def _normalize_lifecycle(
    events: Iterable[Any], player_pid: int, cutoff_loop: int
) -> list[dict[str, Any]]:
    lifecycle: list[dict[str, Any]] = []
    for event in events:
        kind = type(event).__name__
        if event.frame > cutoff_loop or kind not in LIFECYCLE_TYPES:
            continue
        if _player_pid(event) != player_pid:
            continue
        unit = getattr(event, "unit", None)
        raw_unit_type = _unit_name(event)
        lifecycle.append(
            {
                "loop": int(event.frame),
                "kind": kind,
                "unit_id": getattr(unit, "id", getattr(event, "unit_id", None)),
                "unit_type": _canonical_unit_name(raw_unit_type),
                "raw_unit_type": raw_unit_type,
            }
        )
    return lifecycle


def _normalize_stats(
    events: Iterable[Any], player_pid: int, cutoff_loop: int
) -> list[dict[str, Any]]:
    samples: list[dict[str, Any]] = []
    fields = (
        "food_used",
        "food_made",
        "workers_active_count",
        "minerals_current",
        "vespene_current",
        "minerals_collection_rate",
        "vespene_collection_rate",
        "minerals_used_current_army",
        "minerals_used_current_economy",
        "minerals_used_current_technology",
        "vespene_used_current_army",
        "vespene_used_current_economy",
        "vespene_used_current_technology",
    )
    for event in events:
        if event.frame > cutoff_loop or type(event).__name__ != "PlayerStatsEvent":
            continue
        if _player_pid(event) != player_pid:
            continue
        sample = {"loop": int(event.frame)}
        sample.update({field: getattr(event, field, None) for field in fields})
        samples.append(sample)
    return samples


def _normalize_upgrades(
    events: Iterable[Any], player_pid: int, cutoff_loop: int
) -> list[dict[str, Any]]:
    return [
        {
            "loop": int(event.frame),
            "name": getattr(event, "upgrade_type_name", None),
        }
        for event in events
        if event.frame <= cutoff_loop
        and type(event).__name__ == "UpgradeCompleteEvent"
        and _player_pid(event) == player_pid
        and event.frame > 0
        and not (getattr(event, "upgrade_type_name", "") or "").startswith(COSMETIC_UPGRADE_PREFIXES)
    ]


def _normalize_positions(
    events: Iterable[Any], player_pid: int, cutoff_loop: int
) -> list[dict[str, Any]]:
    """Preserve sparse tracker positions; they are observations, not vision state."""

    samples: list[dict[str, Any]] = []
    for event in events:
        if event.frame > cutoff_loop or type(event).__name__ != "UnitPositionsEvent":
            continue
        units = []
        for unit, position in getattr(event, "units", {}).items():
            owner = getattr(unit, "owner", None)
            if getattr(owner, "pid", None) != player_pid:
                continue
            raw_name = getattr(unit, "name", None)
            units.append(
                {
                    "unit_id": getattr(unit, "id", None),
                    "unit_type": _canonical_unit_name(raw_name),
                    "raw_unit_type": raw_name,
                    "x": position[0],
                    "y": position[1],
                }
            )
        if units:
            samples.append({"loop": int(event.frame), "units": units})
    return samples


def _state_at_loop(
    lifecycle: list[dict[str, Any]],
    stats: list[dict[str, Any]],
    upgrades: list[dict[str, Any]],
    checkpoint: int,
) -> dict[str, Any]:
    units: dict[int, dict[str, Any]] = {}
    for event in lifecycle:
        if event["loop"] > checkpoint or event["unit_id"] is None:
            continue
        unit_id = event["unit_id"]
        kind = event["kind"]
        if kind in {"UnitBornEvent", "UnitInitEvent"}:
            units[unit_id] = {
                "type": event["unit_type"],
                "alive": True,
                "complete": kind == "UnitBornEvent",
            }
        elif unit_id in units and kind == "UnitDoneEvent":
            units[unit_id]["complete"] = True
            units[unit_id]["type"] = event["unit_type"] or units[unit_id]["type"]
        elif unit_id in units and kind == "UnitTypeChangeEvent":
            units[unit_id]["type"] = event["unit_type"] or units[unit_id]["type"]
        elif unit_id in units and kind == "UnitDiedEvent":
            units[unit_id]["alive"] = False

    completed = Counter(
        unit["type"]
        for unit in units.values()
        if unit["alive"] and unit["complete"] and _is_countable_unit(unit["type"])
    )
    in_progress = Counter(
        unit["type"]
        for unit in units.values()
        if unit["alive"] and not unit["complete"] and _is_countable_unit(unit["type"])
    )
    latest_stats = next((sample for sample in reversed(stats) if sample["loop"] <= checkpoint), None)
    return {
        "loop": checkpoint,
        "display_time": _display_time(checkpoint),
        "completed_units": dict(sorted(completed.items())),
        "in_progress_units": dict(sorted(in_progress.items())),
        "stats": latest_stats,
        "completed_upgrades": [item["name"] for item in upgrades if item["loop"] <= checkpoint],
    }


def _failure_record(path: Path, stage: str, error: Exception, elapsed_seconds: float) -> dict[str, Any]:
    return {
        "extraction_schema_version": EXTRACTION_SCHEMA_VERSION,
        "source_name": path.name,
        "content_sha256": _safe_sha256(path),
        "status": "failed",
        "failure": {
            "stage": stage,
            "error_type": type(error).__name__,
            "message": str(error),
        },
        "elapsed_seconds": round(elapsed_seconds, 4),
    }


def _normalize_execution(
    replay: Any,
    parsed: dict[str, Any],
    player: Any,
    cutoff_loop: int,
    warnings: list[dict[str, Any]],
) -> dict[str, Any]:
    actions = _normalize_actions(parsed, player.pid, warnings)
    commands = _normalize_commands(replay.events, player.pid, cutoff_loop)
    lifecycle = _normalize_lifecycle(replay.events, player.pid, cutoff_loop)
    stats = _normalize_stats(replay.events, player.pid, cutoff_loop)
    upgrades = _normalize_upgrades(replay.events, player.pid, cutoff_loop)
    if not actions:
        warnings.append({"code": "empty_build_order", "player_id": player.pid})
    if not stats:
        warnings.append({"code": "missing_player_stats", "player_id": player.pid})
    for command in commands:
        if command["ability_name"] is None:
            warnings.append(
                {
                    "code": "unknown_ability_name",
                    "player_id": player.pid,
                    "loop": command["loop"],
                    "raw_ability_id": command["ability_id"],
                }
            )
    for event in lifecycle:
        if event["raw_unit_type"] is None:
            warnings.append(
                {
                    "code": "unknown_unit_type",
                    "player_id": player.pid,
                    "loop": event["loop"],
                    "raw_unit_id": event["unit_id"],
                }
            )
    for upgrade in upgrades:
        if upgrade["name"] is None:
            warnings.append(
                {"code": "unknown_upgrade_name", "player_id": player.pid, "loop": upgrade["loop"]}
            )
    if any(actions[index]["loop"] > actions[index + 1]["loop"] for index in range(len(actions) - 1)):
        warnings.append({"code": "non_monotonic_build_order", "player_id": player.pid})

    return {
        "player_id": player.pid,
        "actions": actions,
        "commands": commands,
        "lifecycle": lifecycle,
        "stats": stats,
        "upgrades": upgrades,
        "position_samples": _normalize_positions(replay.events, player.pid, cutoff_loop),
        "benchmarks": [
            _state_at_loop(lifecycle, stats, upgrades, checkpoint)
            for checkpoint in CHECKPOINT_LOOPS
            if checkpoint <= cutoff_loop
        ],
    }


def extract_replay(path: str | Path, cutoff_loop: int = 13_440) -> dict[str, Any]:
    """Extract one replay into a JSON-compatible application record.

    The default cutoff is ten display minutes. Any stage failure returns a
    structured failed record and never a partial successful coaching record.
    """

    replay_path = Path(path)
    started = perf_counter()
    try:
        replay = sc2reader.load_replay(str(replay_path), load_level=4)
    except Exception as error:  # The adapter deliberately converts parser exceptions.
        return _failure_record(replay_path, "sc2reader", error, perf_counter() - started)

    terrans = [player for player in replay.players if player.play_race == "Terran"]
    if len(replay.players) != 2 or len(terrans) != 1:
        error = ValueError("expected one Terran participant in a two-player replay")
        return _failure_record(replay_path, "matchup_validation", error, perf_counter() - started)
    terran = terrans[0]
    matchup = _terran_matchup(replay, terran.pid)
    if matchup != "TvZ":
        error = ValueError(f"expected TvZ replay, observed {matchup or 'unknown'}")
        return _failure_record(replay_path, "matchup_validation", error, perf_counter() - started)

    try:
        parsed = parse_replay(str(replay_path), cutoff_time=_display_time(cutoff_loop))
        if not parsed.get("buildOrderExtracted"):
            raise ValueError(parsed.get("message") or "spawningtool did not extract a build order")
    except Exception as error:
        return _failure_record(replay_path, "spawningtool", error, perf_counter() - started)

    opponent = next(player for player in replay.players if player.pid != terran.pid)
    warnings: list[dict[str, Any]] = []
    try:
        terran_execution = _normalize_execution(replay, parsed, terran, cutoff_loop, warnings)
        opponent_execution = _normalize_execution(replay, parsed, opponent, cutoff_loop, warnings)
    except Exception as error:
        return _failure_record(replay_path, "normalization", error, perf_counter() - started)

    return {
        "extraction_schema_version": EXTRACTION_SCHEMA_VERSION,
        "source_name": replay_path.name,
        "content_sha256": _sha256(replay_path),
        "status": "success",
        "parser_versions": {
            "sc2reader": _package_version("sc2reader"),
            "spawningtool": _package_version("spawningtool"),
        },
        "metadata": {
            "release": replay.release_string,
            "base_build": replay.base_build,
            "played_at": replay.date.isoformat() if replay.date else None,
            "map": replay.map_name,
            "duration_seconds": int(replay.real_length.seconds),
            "category": replay.category,
            "type": replay.real_type,
            "expansion": replay.expansion,
            "speed": replay.speed,
            "matchup": matchup,
        },
        "players": _normalize_players(replay),
        "terran_execution": terran_execution,
        "opponent_execution": opponent_execution,
        "warnings": warnings,
        "elapsed_seconds": round(perf_counter() - started, 4),
    }
