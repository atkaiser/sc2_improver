"""Deterministic, framework-independent StarCraft II coaching analysis."""

from __future__ import annotations

import hashlib
from collections import Counter
from collections import defaultdict
from copy import deepcopy
from typing import Any, Iterable


LOOPS_PER_SECOND = 22.4
AIR_UNITS = ("Medivac", "Banshee", "Viking", "Liberator", "Raven")
ACTION_ALIASES = {
    "Combat Shield": "CombatShield",
    "Cloaking Field": "CloakingField",
    "Concussive Shells": "ConcussiveShells",
    "Drilling Claws": "DrillingClaws",
    "Infernal Pre-Igniter": "InfernalPreIgniter",
    "Mag-Field Accelerator": "MagFieldAccelerator",
    "Orbital Command": "OrbitalCommand",
    "Planetary Fortress": "PlanetaryFortress",
    "Siege Tank": "SiegeTank",
    "Widow Mine": "WidowMine",
}
DISPLAY_NAMES = {value: key for key, value in ACTION_ALIASES.items()}
STRUCTURES = {
    "SupplyDepot", "CommandCenter", "Barracks", "Refinery", "Factory", "Starport",
    "EngineeringBay", "Armory", "GhostAcademy", "FusionCore",
    "BarracksReactor", "BarracksTechLab", "FactoryReactor", "FactoryTechLab",
    "StarportReactor", "StarportTechLab",
}
REACTIONS = {"Bunker", "MissileTurret", "SensorTower"}
UNIT_LIMITS = {
    "Marine": 1, "Marauder": 1, "Reaper": 1, "Hellion": 6, "Cyclone": 4,
    "Banshee": 2, "Liberator": 2, "Viking": 2, "WidowMine": 4,
    "SiegeTank": 2, "Medivac": 2, "Raven": 1, "Thor": 1, "Ghost": 1,
}
UPGRADES = {
    "Stimpack", "ShieldWall", "CombatShield", "CloakingField", "DrillingClaws",
    "InfernalPreIgniter", "ConcussiveShells", "MagFieldAccelerator",
}
STRICT_REQUIREMENTS = {
    "Factory": "Barracks", "Starport": "Factory", "Banshee": "StarportTechLab",
    "Raven": "StarportTechLab", "Medivac": "Starport", "Viking": "Starport",
    "Liberator": "Starport", "SiegeTank": "FactoryTechLab", "Hellion": "Factory",
    "WidowMine": "Factory", "Cyclone": "Factory", "Stimpack": "BarracksTechLab",
    "DrillingClaws": "FactoryTechLab", "InfernalPreIgniter": "FactoryTechLab",
    "Reaper": "Barracks", "Marine": "Barracks", "Marauder": "BarracksTechLab",
}


def _occurrences(actions: Iterable[dict[str, Any]], name: str) -> list[dict[str, Any]]:
    return [action for action in actions if _action_name(action.get("name")) == name]


def _action_name(name: str | None) -> str | None:
    return ACTION_ALIASES.get(name, name)


def _execution(record: dict[str, Any]) -> dict[str, Any]:
    """Read the canonical participant execution, accepting schema-1 fixtures."""
    execution = record.get("execution") or record.get("terran_execution")
    if execution is None:
        raise ValueError("record does not contain a Build Execution")
    return execution


def _opening(actions: list[dict[str, Any]]) -> str:
    barracks = _occurrences(actions, "Barracks")
    command_centers = _occurrences(actions, "CommandCenter")
    first_cc = command_centers[0]["loop"] if command_centers else float("inf")
    first_rax = barracks[0]["loop"] if barracks else float("inf")
    second_rax = barracks[1]["loop"] if len(barracks) > 1 else float("inf")
    if first_cc < first_rax:
        return "CC First"
    if second_rax < first_cc:
        return "2 Rax"
    if _occurrences(actions, "Reaper") and first_cc < float("inf"):
        return "Reaper Expand"
    return "One Base"


def _transition(actions: list[dict[str, Any]]) -> str:
    names = [_action_name(action.get("name")) for action in actions]
    barracks_count = names.count("Barracks")
    if "Cyclone" in names and (names.count("Cyclone") >= 2 or names.count("Factory") >= 2):
        result = "Cyclone Mech"
    elif "SiegeTank" in names and barracks_count >= 2:
        result = "Bio Tank"
    elif "WidowMine" in names and barracks_count >= 2:
        result = "Bio Mine"
    elif "SiegeTank" in names:
        result = "Tank"
    elif "WidowMine" in names:
        result = "Mine"
    else:
        result = "Transition Unrevealed"
    return f"Banshee → {result}" if "Banshee" in names and not result.startswith("Banshee") else result


def _third_base_band(actions: list[dict[str, Any]]) -> str:
    command_centers = _occurrences(actions, "CommandCenter")
    if len(command_centers) < 2:
        return "No third CC"
    seconds = command_centers[1]["loop"] / LOOPS_PER_SECOND
    if seconds <= 300:
        return "Third CC by 5:00"
    if seconds <= 360:
        return "Third CC by 6:00"
    return "Third CC after 6:00"


def _first_air(actions: list[dict[str, Any]]) -> str:
    air = [action for action in actions if _action_name(action.get("name")) in AIR_UNITS]
    if not air:
        return "No air unit first"
    first = _action_name(min(air, key=lambda action: action["loop"])["name"])
    return f"{first} first"


def _signature(record: dict[str, Any]) -> tuple[str, str, str, str]:
    actions = _execution(record)["actions"]
    return _opening(actions), _transition(actions), _third_base_band(actions), _first_air(actions)


def discover_build_families(records: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group successful executions by accepted strategic signature.

    Matchup and patch are hard partitions. The returned dictionaries are JSON
    compatible so Django, tests, and later batch tools share this seam.
    """

    grouped: defaultdict[tuple[str, str, tuple[str, str, str, str]], list[dict[str, Any]]]
    grouped = defaultdict(list)
    for record in records:
        if record.get("status") != "success":
            continue
        metadata = record.get("metadata", {})
        matchup = metadata.get("matchup")
        patch = metadata.get("release")
        if matchup != "TvZ" or not patch:
            continue
        grouped[(matchup, patch, _signature(record))].append(record)

    families = []
    for (matchup, patch, signature), members in grouped.items():
        raw_key = "|".join((matchup, patch, *signature))
        count = len(members)
        families.append(
            {
                "key": hashlib.sha256(raw_key.encode()).hexdigest()[:16],
                "matchup": matchup,
                "patch": patch,
                "signature": {
                    "opening": signature[0],
                    "transition": signature[1],
                    "third_base": signature[2],
                    "first_air": signature[3],
                },
                "name": " · ".join(signature),
                "member_count": count,
                "confidence": "provisional" if count == 1 else "developing" if count < 5 else "established",
                "members": sorted(members, key=lambda item: item.get("source_name", "").casefold()),
            }
        )
    return sorted(families, key=lambda family: (-family["member_count"], family["name"]))


def _indexed_actions(record: dict[str, Any]) -> list[dict[str, Any]]:
    counts: defaultdict[str, int] = defaultdict(int)
    result = []
    for action in _execution(record)["actions"]:
        name = _action_name(action.get("name"))
        if not name:
            continue
        counts[name] += 1
        result.append({**action, "name": name, "ordinal": counts[name]})
    return result


def _nth(record: dict[str, Any], name: str, ordinal: int) -> dict[str, Any] | None:
    items = [
        action for action in _execution(record)["actions"]
        if _action_name(action.get("name")) == name
    ]
    return items[ordinal - 1] if len(items) >= ordinal else None


def _milestone_keys(family: dict[str, Any]) -> list[tuple[str, int]]:
    base = [("Barracks", 1), ("Refinery", 1), ("Reaper", 1), ("CommandCenter", 1),
            ("Factory", 1), ("Starport", 1), ("CommandCenter", 2)]
    transition = family["signature"]["transition"]
    if "Tank" in transition:
        base.extend([("SiegeTank", 1), ("SiegeTank", 2)])
    if "Mine" in transition:
        base.extend([("WidowMine", 1), ("WidowMine", 2)])
    if "Cyclone" in transition:
        base.extend([("Cyclone", 1), ("Cyclone", 2)])
    first_air = family["signature"]["first_air"].removesuffix(" first")
    if first_air in AIR_UNITS:
        base.append((first_air, 1))
    return base


def _record_distance(left: dict[str, Any], right: dict[str, Any], keys: list[tuple[str, int]]) -> float:
    distance = 0.0
    for name, ordinal in keys:
        a, b = _nth(left, name, ordinal), _nth(right, name, ordinal)
        if not a or not b:
            distance += 4.0 if bool(a) != bool(b) else 0.0
            continue
        distance += abs(a["loop"] - b["loop"]) / (45 * LOOPS_PER_SECOND)
        if a.get("supply") is not None and b.get("supply") is not None:
            distance += abs(a["supply"] - b["supply"]) / 4
    return distance


def _representative(family: dict[str, Any]) -> dict[str, Any]:
    members = family["members"]
    keys = _milestone_keys(family)
    return min(
        members,
        key=lambda member: (
            sum(_record_distance(member, other, keys) for other in members),
            member.get("source_name", "").casefold(),
        ),
    )


def _quantile(values: list[float | int], fraction: float) -> float:
    ordered = sorted(values)
    if not ordered:
        raise ValueError("cannot calculate a quantile without evidence")
    position = (len(ordered) - 1) * fraction
    lower, upper = int(position), min(int(position) + 1, len(ordered) - 1)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def _is_upgrade(name: str) -> bool:
    return name in UPGRADES or "Level" in name


def _keep_plan_action(action: dict[str, Any], family: dict[str, Any]) -> bool:
    name, ordinal = action["name"], action["ordinal"]
    if name in REACTIONS or action.get("is_worker"):
        return False
    if name in STRUCTURES or _is_upgrade(name):
        return True
    if name == "Reaper" and family["signature"]["opening"] == "2 Rax":
        return ordinal <= 6
    return ordinal <= UNIT_LIMITS.get(name, 0)


def _plan_horizon(family: dict[str, Any], representative: dict[str, Any]) -> int:
    keys = _milestone_keys(family)
    observed = [item["loop"] for name, ordinal in keys if (item := _nth(representative, name, ordinal))]
    endpoint = max(observed, default=7 * 60 * LOOPS_PER_SECOND)
    return round(max(7 * 60 * LOOPS_PER_SECOND, min(endpoint + 45 * LOOPS_PER_SECOND, 9 * 60 * LOOPS_PER_SECOND)))


def _format_time(loop: int | float) -> str:
    seconds = round(loop / LOOPS_PER_SECOND)
    return f"{seconds // 60}:{seconds % 60:02d}"


def _state_at(execution: dict[str, Any], loop: int) -> dict[str, Any]:
    existing = next((item for item in execution.get("benchmarks", []) if item.get("loop") == loop), None)
    if existing:
        stats = existing.get("stats") or {}
        return {
            "completed": existing.get("completed_units", {}),
            "in_progress": existing.get("in_progress_units", {}),
            "workers": stats.get("workers_active_count", 0),
            "supply": stats.get("food_used", 0),
            "upgrades": existing.get("completed_upgrades", []),
        }
    units: dict[Any, dict[str, Any]] = {}
    for event in execution.get("lifecycle", []):
        if event.get("loop", 0) > loop or event.get("unit_id") is None:
            continue
        unit_id, kind = event["unit_id"], event.get("kind")
        if kind in {"UnitBornEvent", "UnitInitEvent"}:
            units[unit_id] = {"type": event.get("unit_type"), "alive": True, "complete": kind == "UnitBornEvent"}
        elif unit_id in units and kind == "UnitDoneEvent":
            units[unit_id]["complete"] = True
            units[unit_id]["type"] = event.get("unit_type") or units[unit_id]["type"]
        elif unit_id in units and kind == "UnitTypeChangeEvent":
            units[unit_id]["type"] = event.get("unit_type") or units[unit_id]["type"]
        elif unit_id in units and kind == "UnitDiedEvent":
            units[unit_id]["alive"] = False
    completed = Counter(item["type"] for item in units.values() if item["alive"] and item["complete"] and item["type"])
    in_progress = Counter(item["type"] for item in units.values() if item["alive"] and not item["complete"] and item["type"])
    stats = next((item for item in reversed(execution.get("stats", [])) if item.get("loop", 0) <= loop), {})
    upgrades = [item.get("name") for item in execution.get("upgrades", []) if item.get("loop", 0) <= loop and item.get("name")]
    return {"completed": dict(completed), "in_progress": dict(in_progress), "workers": stats.get("workers_active_count", 0), "supply": stats.get("food_used", 0), "upgrades": upgrades}


def _range(values: list[int | float]) -> list[int]:
    if not values:
        return [0, 0]
    return [round(_quantile(values, 0.2)), round(_quantile(values, 0.8))]


def _aggregate_states(states: list[dict[str, Any]]) -> dict[str, Any]:
    names = sorted({name for state in states for name in state["completed"]})
    progress_names = sorted({name for state in states for name in state["in_progress"]})
    common_upgrades = sorted(
        name for name in {upgrade for state in states for upgrade in state["upgrades"]}
        if sum(name in state["upgrades"] for state in states) >= max(1, round(len(states) * 0.6))
    )
    return {
        "support": len(states),
        "workers": _range([state["workers"] for state in states]),
        "supply": _range([state["supply"] for state in states]),
        "completed": {name: _range([state["completed"].get(name, 0) for state in states]) for name in names},
        "in_progress": {name: _range([state["in_progress"].get(name, 0) for state in states]) for name in progress_names},
        "upgrades": common_upgrades,
    }


def _clock_benchmarks(family: dict[str, Any], horizon: int) -> list[dict[str, Any]]:
    result = []
    for minute in range(5, 10):
        loop = round(minute * 60 * LOOPS_PER_SECOND)
        if loop > horizon:
            continue
        states = [_state_at(_execution(member), loop) for member in family["members"]]
        result.append({"label": f"{minute}:00", "loop": loop, **_aggregate_states(states)})
    return result


def _milestone_specs(family: dict[str, Any]) -> list[tuple[str, int, str]]:
    specs = [("CommandCenter", 1, "Natural Command Center starts"), ("Factory", 1, "Factory starts")]
    first_air = family["signature"]["first_air"].removesuffix(" first")
    if first_air in AIR_UNITS:
        specs.append((first_air, 1, f"First {first_air} starts"))
    transition = family["signature"]["transition"]
    if "Tank" in transition:
        specs.append(("SiegeTank", 1, "Tank commitment starts"))
    elif "Mine" in transition:
        specs.append(("WidowMine", 1, "Mine commitment starts"))
    elif "Cyclone" in transition:
        specs.append(("Cyclone", 2, "Cyclone commitment reached"))
    if family["signature"]["third_base"] != "No third CC":
        specs.append(("CommandCenter", 2, "Third Command Center starts"))
    return specs


def _milestone_benchmarks(family: dict[str, Any]) -> list[dict[str, Any]]:
    result = []
    for action_name, ordinal, label in _milestone_specs(family):
        evidence = [(member, _nth(member, action_name, ordinal)) for member in family["members"]]
        evidence = [(member, action) for member, action in evidence if action]
        if not evidence:
            continue
        states = [_state_at(_execution(member), action["loop"]) for member, action in evidence]
        loops = [action["loop"] for _, action in evidence]
        supplies = [action["supply"] for _, action in evidence if action.get("supply") is not None]
        result.append(
            {
                **_aggregate_states(states),
                "name": label,
                "action_name": action_name,
                "ordinal": ordinal,
                "loop": _range(loops),
                "time": [_format_time(value) for value in _range(loops)],
                "supply": _range(supplies),
            }
        )
    return sorted(result, key=lambda item: item["loop"][0])


def derive_family(
    family: dict[str, Any],
    *,
    action_priors: dict[tuple[str, int], list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Add the accepted representative-spine plan to a discovered family."""

    result = deepcopy(family)
    representative = _representative(family)
    horizon = _plan_horizon(family, representative)
    source = [
        action for action in _indexed_actions(representative)
        if action["loop"] <= horizon and _keep_plan_action(action, family)
    ]
    plan = []
    for action in source:
        aligned = []
        for member in family["members"]:
            match = _nth(member, action["name"], action["ordinal"])
            if (
                match
                and match.get("supply") is not None
                and action.get("supply") is not None
                and abs(match["supply"] - action["supply"]) <= 2
            ):
                aligned.append(match)
        loops = [item["loop"] for item in aligned] or [action["loop"]]
        borrowed = []
        if len(family["members"]) < 5 and action_priors:
            prior = action_priors.get((action["name"], action["ordinal"]), [])
            prior = [item for item in prior if item.get("supply") is not None and abs(item["supply"] - action["supply"]) <= 2]
            if len(prior) > len(loops):
                center = _quantile([item["loop"] for item in prior], 0.5)
                borrowed = [round(action["loop"] + item["loop"] - center) for item in prior]
                loops = [*loops, *borrowed]
        plan.append(
            {
                "name": action["name"],
                "display_name": DISPLAY_NAMES.get(action["name"], action["name"]),
                "ordinal": action["ordinal"],
                "loop": action["loop"],
                "display_time": _format_time(action["loop"]),
                "supply": action.get("supply"),
                "requires": STRICT_REQUIREMENTS.get(action["name"]),
                "time_low_loop": round(_quantile(loops, 0.2)),
                "time_high_loop": round(_quantile(loops, 0.8)),
                "timing_support": len(aligned),
                "time_evidence": loops,
                "supply_evidence": [item["supply"] for item in aligned],
                "borrowed_timing_support": len(borrowed),
            }
        )
    lines = [family["name"], f"Representative: {representative.get('source_name', 'unknown replay')}"]
    for step in plan:
        timing = _format_time(step["time_low_loop"])
        if step["time_high_loop"] != step["time_low_loop"]:
            timing += f"–{_format_time(step['time_high_loop'])}"
        requirement = f"; requires {step['requires']}" if step["requires"] else ""
        lines.append(f"{step['supply']} supply — {step['display_name']}{requirement}; about {timing}")
    result.update(
        {
            "representative": representative,
            "horizon_loop": horizon,
            "horizon_time": _format_time(horizon),
            "plan": plan,
            "plain_text": "\n".join(lines),
            "clock_benchmarks": _clock_benchmarks(family, horizon),
            "milestone_benchmarks": _milestone_benchmarks(family),
        }
    )
    return result


def analyze_reference_collection(records: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Discover and derive all TvZ families with same-patch sparse-family priors."""
    families = discover_build_families(records)
    by_partition: defaultdict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for family in families:
        by_partition[(family["matchup"], family["patch"])].append(family)
    result = []
    for family in families:
        priors: defaultdict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
        for peer in by_partition[(family["matchup"], family["patch"])]:
            for member in peer["members"]:
                for action in _indexed_actions(member):
                    priors[(action["name"], action["ordinal"])].append(action)
        result.append(derive_family(family, action_priors=priors))
    return result


def _adaptation_point(record: dict[str, Any]) -> dict[str, Any] | None:
    execution = _execution(record)
    duration_loop = round(record.get("metadata", {}).get("duration_seconds", 0) * LOOPS_PER_SECOND)
    deaths = [
        event for event in execution.get("lifecycle", [])
        if event.get("kind") == "UnitDiedEvent"
        and (not duration_loop or event.get("loop", 0) < duration_loop - LOOPS_PER_SECOND)
    ]
    forcing_types = {
        "CommandCenter", "OrbitalCommand", "PlanetaryFortress", "Barracks", "Factory",
        "Starport", "EngineeringBay", "Armory",
    }
    events = sorted(deaths, key=lambda item: item.get("loop", 0))
    for index, event in enumerate(events):
        loop = event.get("loop", 0)
        nearby_workers = [
            item for item in events[index:]
            if item.get("loop", 0) <= loop + round(25 * LOOPS_PER_SECOND)
            and item.get("unit_type") == "SCV"
        ]
        structures = [
            item for item in events[index:]
            if item.get("loop", 0) <= loop + round(25 * LOOPS_PER_SECOND)
            and item.get("unit_type") in forcing_types
        ]
        if len(nearby_workers) >= 3 or structures:
            reasons = []
            if len(nearby_workers) >= 3:
                reasons.append(f"{len(nearby_workers)} workers lost in a short episode")
            if structures:
                reasons.append(f"{structures[0]['unit_type']} lost or cancelled")
            return {"loop": loop, "time": _format_time(loop), "confidence": "high", "reasons": reasons}

    uncommon = {"Bunker", "MissileTurret", "SensorTower"}
    reactions = [action for action in execution.get("actions", []) if action.get("name") in uncommon]
    commands = execution.get("commands", [])
    cancellations = [item for item in commands if "Cancel" in (item.get("ability_name") or "")]
    if len(reactions) >= 2 or (reactions and cancellations):
        loop = min([item["loop"] for item in reactions + cancellations])
        return {
            "loop": loop,
            "time": _format_time(loop),
            "confidence": "medium",
            "reasons": ["committed uncommon defensive response with cancellation"],
        }
    return None


def _tolerance_window(step: dict[str, Any], difficulty: str) -> tuple[tuple[int, int], tuple[int, int]]:
    if difficulty not in {"easy", "normal", "hard"}:
        raise ValueError("difficulty must be easy, normal, or hard")
    quantiles = {"easy": (0.1, 0.9), "normal": (0.25, 0.75), "hard": (0.4, 0.6)}[difficulty]
    cap = {"easy": 2, "normal": 1, "hard": 0}[difficulty]
    supply = step.get("supply")
    supply_values = step.get("supply_evidence") or [supply]
    supply_low = max(supply - cap, round(_quantile(supply_values, quantiles[0])))
    supply_high = min(supply + cap, round(_quantile(supply_values, quantiles[1])))
    times = step.get("time_evidence") or [step["loop"]]
    time_low = min(step["loop"], round(_quantile(times, quantiles[0])))
    time_high = max(step["loop"], round(_quantile(times, quantiles[1])))
    return (supply_low, supply_high), (time_low, time_high)


def _practice_correction(step: dict[str, Any]) -> str:
    requirement = f" after {step['requires']}" if step.get("requires") else ""
    return f"At {step.get('supply', 'the planned')} supply, start {step.get('display_name', step['name'])}{requirement}."


def coach_player_replay(
    family: dict[str, Any],
    player_record: dict[str, Any],
    *,
    difficulty: str = "normal",
    adaptation_override: int | str | None = None,
) -> dict[str, Any]:
    """Compare one Player execution with a selected family and diagnose one cause."""

    automatic = _adaptation_point(player_record)
    if adaptation_override == "dismiss":
        adaptation = None
    elif isinstance(adaptation_override, int):
        adaptation = {"loop": adaptation_override, "time": _format_time(adaptation_override), "confidence": "player", "reasons": ["Player-selected cutoff"]}
    else:
        adaptation = automatic
    cutoff = adaptation["loop"] if adaptation else None
    action_results = []
    for step in family["plan"]:
        observed = _nth(player_record, step["name"], step["ordinal"])
        comparison_loop = observed["loop"] if observed else step["loop"]
        if cutoff is not None and comparison_loop >= cutoff:
            status, reason = "not_reliable", "comparison no longer reliable after this point"
        elif not observed:
            status, reason = "fail", "planned action is missing"
        else:
            supply_window, time_window = _tolerance_window(step, difficulty)
            supply_ok = observed.get("supply") is not None and supply_window[0] <= observed["supply"] <= supply_window[1]
            time_ok = time_window[0] <= observed["loop"] <= time_window[1]
            status = "pass" if supply_ok and time_ok else "fail"
            failures = []
            if not supply_ok:
                failures.append("supply")
            if not time_ok:
                failures.append("clock")
            reason = "within learned tolerance" if status == "pass" else f"outside {' and '.join(failures)} tolerance"
        action_results.append(
            {
                "id": f"{step['name']}:{step['ordinal']}",
                "action": step["name"],
                "ordinal": step["ordinal"],
                "expected": step,
                "observed": observed,
                "status": status,
                "reason": reason,
                "role": "observed",
            }
        )

    benchmark_results = []
    for benchmark in family.get("clock_benchmarks", []):
        if cutoff is not None and benchmark["loop"] >= cutoff:
            status, misses = "not_reliable", []
        else:
            observed_state = _state_at(_execution(player_record), benchmark["loop"])
            misses = []
            if observed_state["workers"] < benchmark["workers"][0]:
                misses.append(
                    f"{observed_state['workers']} workers, below the observed {benchmark['workers'][0]}–{benchmark['workers'][1]} range"
                )
            if observed_state["supply"] < benchmark["supply"][0]:
                misses.append(
                    f"{observed_state['supply']} supply, below the observed {benchmark['supply'][0]}–{benchmark['supply'][1]} range"
                )
            for name, expected in benchmark.get("completed", {}).items():
                actual = observed_state["completed"].get(name, 0)
                if expected[0] > 0 and actual < expected[0]:
                    misses.append(f"{actual} {name}, below the observed {expected[0]}–{expected[1]} range")
            status = "fail" if misses else "pass"
        benchmark_results.append(
            {
                "label": benchmark["label"], "loop": benchmark["loop"], "status": status,
                "misses": misses, "expected": benchmark,
                "observed": None if status == "not_reliable" else _state_at(_execution(player_record), benchmark["loop"]),
            }
        )

    failed = [item for item in action_results if item["status"] == "fail"]
    edges: dict[str, list[str]] = defaultdict(list)
    for parent in failed:
        for child in failed:
            if child is parent:
                continue
            child_loop = (child.get("observed") or child["expected"])["loop"]
            parent_loop = (parent.get("observed") or parent["expected"])["loop"]
            if child_loop <= parent_loop:
                continue
            requirement = child["expected"].get("requires")
            if requirement == parent["action"]:
                edges[parent["id"]].append(child["id"])

    def descendants(item_id: str) -> list[str]:
        result: list[str] = []
        for child_id in edges.get(item_id, []):
            if child_id not in result:
                result.append(child_id)
                result.extend(identifier for identifier in descendants(child_id) if identifier not in result)
        return result

    benchmark_effects: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
    for candidate in failed:
        candidate_loop = (candidate.get("observed") or candidate["expected"])["loop"]
        for benchmark in benchmark_results:
            if benchmark["status"] != "fail" or benchmark["loop"] <= candidate_loop:
                continue
            worker_miss = any("workers" in miss for miss in benchmark["misses"])
            unit_miss = any(candidate["action"] in miss for miss in benchmark["misses"])
            if candidate["action"] == "CommandCenter" and worker_miss:
                benchmark_effects[candidate["id"]].append(benchmark)
            elif candidate["action"] in {"Barracks", "Factory", "Starport"} and unit_miss:
                benchmark_effects[candidate["id"]].append(benchmark)

    candidates = [item for item in failed if descendants(item["id"]) or benchmark_effects[item["id"]]]
    selected = candidates[0] if candidates else None
    diagnosis = None
    if selected:
        chain_ids = [selected["id"], *descendants(selected["id"])]
        chain = [next(item for item in action_results if item["id"] == identifier) for identifier in chain_ids]
        selected["role"] = "cause"
        for symptom in chain[1:]:
            symptom["role"] = "symptom"
        effects = benchmark_effects[selected["id"]]
        causal_chain = [{"action": item["action"], "reason": item["reason"]} for item in chain]
        causal_chain.extend(
            {"action": f"{item['label']} benchmark", "reason": "; ".join(item["misses"])}
            for item in effects
        )
        symptom_ids = set(descendants(selected["id"]))
        alternatives = [
            {
                "action": item["action"],
                "time": _format_time((item.get("observed") or item["expected"])["loop"]),
                "reason": item["reason"],
            }
            for item in candidates[1:]
            if item["id"] not in symptom_ids
        ]
        alternatives = alternatives[:2]
        diagnosis = {
            "action": selected["action"],
            "ordinal": selected["ordinal"],
            "loop": (selected.get("observed") or selected["expected"])["loop"],
            "time": _format_time((selected.get("observed") or selected["expected"])["loop"]),
            "supply": (selected.get("observed") or selected["expected"]).get("supply"),
            "confidence": "high" if descendants(selected["id"]) and not alternatives else "medium",
            "reason": selected["reason"],
            "causal_chain": causal_chain,
            "alternatives": alternatives,
            "correction": _practice_correction(selected["expected"]),
        }
    return {
        "difficulty": difficulty,
        "automatic_adaptation_point": automatic,
        "adaptation_point": adaptation,
        "action_results": action_results,
        "benchmark_results": benchmark_results,
        "diagnosis": diagnosis,
    }
