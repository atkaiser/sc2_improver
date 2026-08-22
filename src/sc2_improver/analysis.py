"""Deterministic, framework-independent StarCraft II coaching analysis."""

from __future__ import annotations

import hashlib
from collections import defaultdict
from copy import deepcopy
from typing import Any, Iterable

from .matchup_profiles import MatchupProfile
from .replay_state import project_replay_state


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
SUPPORTED_MATCHUPS = {"TvZ", "TvP", "TvT"}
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
FORCING_STRUCTURE_TYPES = {
    "CommandCenter", "OrbitalCommand", "PlanetaryFortress",
    "Barracks", "Factory", "Starport",
    "BarracksReactor", "BarracksTechLab", "FactoryReactor", "FactoryTechLab",
    "StarportReactor", "StarportTechLab",
    "EngineeringBay", "Armory", "GhostAcademy", "FusionCore",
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


def _tvz_opening(actions: list[dict[str, Any]]) -> str:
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


def _tvz_transition(actions: list[dict[str, Any]]) -> str:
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


def _loop(actions: list[dict[str, Any]], name: str, ordinal: int = 1) -> float:
    occurrences = _occurrences(actions, name)
    return occurrences[ordinal - 1]["loop"] if len(occurrences) >= ordinal else float("inf")


def _count(actions: list[dict[str, Any]], name: str) -> int:
    return len(_occurrences(actions, name))


def _seconds(loop: float) -> float:
    return loop / LOOPS_PER_SECOND


def _first_of(actions: list[dict[str, Any]], names: Iterable[str], fallback: str) -> str:
    options = sorted(((_loop(actions, name), name) for name in names))
    return options[0][1] if options and options[0][0] < float("inf") else fallback


def _tvp_opening(actions: list[dict[str, Any]]) -> str:
    cc, barracks = _loop(actions, "CommandCenter"), _loop(actions, "Barracks")
    factory, second_barracks = _loop(actions, "Factory"), _loop(actions, "Barracks", 2)
    if cc < barracks:
        return "CC First"
    if second_barracks < cc:
        return "2 Rax"
    if factory < cc:
        return "1-1-1 Before Expand"
    if _loop(actions, "Reaper") < cc + 900:
        return "Reaper Expand"
    return "Marine Expand"


def _tvp_factory_support(actions: list[dict[str, Any]]) -> str:
    return _first_of(actions, ("WidowMine", "SiegeTank", "Cyclone"), "No Factory support observed")


def _first_air_name(actions: list[dict[str, Any]], fallback: str = "No air observed") -> str:
    return _first_of(actions, ("Raven", "Medivac", "Viking", "Liberator", "Banshee"), fallback)


def _tvp_third_posture(actions: list[dict[str, Any]]) -> str:
    return "Fast 3CC" if _seconds(_loop(actions, "CommandCenter", 2)) <= 315 else "Two-base first"


def _tvp_package(actions: list[dict[str, Any]]) -> str:
    support = _tvp_factory_support(actions)
    air = _first_air_name(actions)
    factory, second_barracks = _loop(actions, "Factory"), _loop(actions, "Barracks", 2)
    starport = _loop(actions, "Starport")
    if second_barracks < factory and _seconds(factory) > 225:
        return f"{_tvp_third_posture(actions)} 3 Rax Bio"
    if starport == float("inf"):
        return f"{support} pressure (air unrevealed)"
    if air == "Medivac" and support == "WidowMine" and _seconds(_loop(actions, "Medivac")) <= 285:
        return "Widow Mine Drop into Bio"
    if air == "Raven":
        return f"Raven {DISPLAY_NAMES.get(support, support)} Push"
    if air == "Banshee":
        return f"Banshee {DISPLAY_NAMES.get(support, support)} Pressure"
    if air == "Viking":
        return f"Viking {DISPLAY_NAMES.get(support, support)} Pressure"
    if air == "Medivac":
        return f"{DISPLAY_NAMES.get(support, support)} Medivac Pressure"
    return f"{DISPLAY_NAMES.get(support, support)} Tech Pressure"


def _tvt_opening(actions: list[dict[str, Any]]) -> str:
    barracks, gas = _loop(actions, "Barracks"), _loop(actions, "Refinery")
    cc, factory = _loop(actions, "CommandCenter"), _loop(actions, "Factory")
    second_barracks, second_gas = _loop(actions, "Barracks", 2), _loop(actions, "Refinery", 2)
    if cc < barracks:
        return "CC First"
    if second_barracks < cc:
        return "2 Rax Before Expand"
    if factory < cc:
        return "Factory Before Expand"
    if gas < barracks and second_gas < cc:
        return "Gas First 2 Gas Expand"
    if gas < barracks:
        return "Gas First Expand"
    if _loop(actions, "Reaper") < cc + 900:
        return "Reaper Expand"
    return "Marine Expand"


def _tvt_factory_commitment(actions: list[dict[str, Any]]) -> str:
    first = _first_of(actions, ("Cyclone", "SiegeTank"), "Factory unit unrevealed")
    return "Hellion" if first == "Factory unit unrevealed" and _count(actions, "Hellion") else first


def _tvt_air_control(actions: list[dict[str, Any]]) -> str:
    return _first_air_name(actions, "Air unrevealed")


def _tvt_expansion(actions: list[dict[str, Any]]) -> str:
    seconds = _seconds(_loop(actions, "CommandCenter", 2))
    if seconds <= 240:
        return "Fast 3CC"
    if seconds <= 390:
        return "Standard 3CC"
    return "Two-base first"


def _tvt_transition(actions: list[dict[str, Any]]) -> str:
    bio = bool(_count(actions, "Stimpack") or _count(actions, "Barracks") >= 3 or _count(actions, "Medivac") >= 2)
    mech = bool(_count(actions, "Factory") >= 3 or (_count(actions, "Armory") and _count(actions, "Cyclone") >= 3))
    if mech and not bio:
        return "Mech"
    if bio and _count(actions, "SiegeTank"):
        return "Bio–Tank"
    if bio and _count(actions, "Cyclone"):
        return "Bio–Cyclone"
    return "Bio" if bio else "Follow-up unrevealed"


def _tvt_package(actions: list[dict[str, Any]]) -> str:
    factory, air = _tvt_factory_commitment(actions), _tvt_air_control(actions)
    shown_factory = DISPLAY_NAMES.get(factory, factory)
    if factory == "SiegeTank" and air == "Raven":
        return "Raven Tank Push"
    if factory == "SiegeTank" and air == "Viking":
        return "Viking Tank Control"
    if factory == "Cyclone" and air == "Raven":
        return "Raven Cyclone Pressure"
    if factory == "Cyclone" and air == "Viking":
        return "Viking Cyclone Control"
    if air == "Banshee":
        return f"Banshee {shown_factory} Pressure"
    if air == "Medivac":
        return f"{shown_factory} Medivac Pressure"
    if air == "Air unrevealed":
        return f"{shown_factory} Pressure (air unrevealed)"
    return f"{air} {shown_factory} Pressure"


def _tvz_identity(actions: list[dict[str, Any]]) -> tuple[tuple[str, ...], dict[str, Any]]:
    opening, transition = _tvz_opening(actions), _tvz_transition(actions)
    third, first_air = _third_base_band(actions), _first_air(actions)
    parts = (opening, transition, third, first_air)
    return parts, {
        "opening": opening, "transition": transition, "third_base": third,
        "first_air": first_air,
    }


def _tvp_identity(actions: list[dict[str, Any]]) -> tuple[tuple[str, ...], dict[str, Any]]:
    opening, package = _tvp_opening(actions), _tvp_package(actions)
    third = _tvp_third_posture(actions)
    air, support = _first_air_name(actions), _tvp_factory_support(actions)
    parts = [opening, package]
    if "3 Rax" not in package and third == "Fast 3CC":
        parts.append(third)
    return tuple(parts), {
        "opening": opening, "package": package, "transition": package,
        "third_base": third, "first_air": f"{air} first", "factory_support": support,
    }


def _tvt_identity(actions: list[dict[str, Any]]) -> tuple[tuple[str, ...], dict[str, Any]]:
    opening, package = _tvt_opening(actions), _tvt_package(actions)
    expansion, follow_up = _tvt_expansion(actions), _tvt_transition(actions)
    air, factory = _tvt_air_control(actions), _tvt_factory_commitment(actions)
    parts = [opening, package]
    if follow_up == "Mech":
        parts.append("Mech follow-up")
    if expansion == "Fast 3CC" and "Push" not in package:
        parts.append(expansion)
    return tuple(parts), {
        "opening": opening, "package": package, "transition": follow_up,
        "third_base": expansion, "first_air": f"{air} first", "factory_support": factory,
    }


def _tvz_key_extension(signature: dict[str, Any]) -> list[tuple[str, int]]:
    transition = signature["transition"]
    if "Tank" in transition:
        return [("SiegeTank", 1), ("SiegeTank", 2)]
    if "Mine" in transition:
        return [("WidowMine", 1), ("WidowMine", 2)]
    if "Cyclone" in transition:
        return [("Cyclone", 1), ("Cyclone", 2)]
    return []


def _tvz_benchmark_extension(signature: dict[str, Any]) -> list[tuple[str, int, str]]:
    specs = []
    first_air = signature["first_air"].removesuffix(" first")
    if first_air in AIR_UNITS:
        specs.append((first_air, 1, f"First {first_air} starts"))
    transition = signature["transition"]
    if "Tank" in transition:
        specs.append(("SiegeTank", 1, "Tank commitment starts"))
    elif "Mine" in transition:
        specs.append(("WidowMine", 1, "Mine commitment starts"))
    elif "Cyclone" in transition:
        specs.append(("Cyclone", 2, "Cyclone commitment reached"))
    if signature["third_base"] != "No third CC":
        specs.append(("CommandCenter", 2, "Third Command Center starts"))
    return specs


def _other_benchmark_extension(signature: dict[str, Any]) -> list[tuple[str, int, str]]:
    specs = []
    support = signature.get("factory_support")
    first_air = signature["first_air"].removesuffix(" first")
    if support in {"WidowMine", "SiegeTank", "Cyclone", "Hellion"}:
        specs.append((support, 1, f"First {DISPLAY_NAMES.get(support, support)} starts"))
    if first_air in AIR_UNITS:
        specs.append((first_air, 1, f"First {first_air} starts"))
    if signature["third_base"] == "Fast 3CC":
        specs.append(("CommandCenter", 2, "Third Command Center starts"))
    return specs


MATCHUP_PROFILES = {
    "TvZ": MatchupProfile(
        "TvZ", _tvz_identity, 7, 9, ("Bunker", "MissileTurret"),
        _tvz_key_extension, _tvz_benchmark_extension,
    ),
    "TvP": MatchupProfile(
        "TvP", _tvp_identity, 7, 9, ("Bunker", "MissileTurret", "SensorTower"),
        lambda _signature: [], _other_benchmark_extension,
    ),
    "TvT": MatchupProfile(
        "TvT", _tvt_identity, 7.5, 10, ("Bunker", "MissileTurret", "SensorTower"),
        lambda _signature: [], _other_benchmark_extension,
    ),
}


def _signature(record: dict[str, Any]) -> tuple[tuple[str, ...], dict[str, Any]]:
    matchup = record.get("metadata", {}).get("matchup")
    actions = _execution(record)["actions"]
    try:
        profile = MATCHUP_PROFILES[matchup]
    except KeyError as error:
        raise ValueError(f"unsupported Matchup: {matchup}") from error
    return profile.identity(actions)


def _confidence(member_count: int, name: str) -> str:
    if member_count == 1:
        return "provisional"
    if "unrevealed" in name.casefold() or "No " in name:
        return "low"
    return "developing" if member_count < 5 else "established"


def discover_build_families(records: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group successful executions by accepted strategic signature.

    Matchup and patch are hard partitions. The returned dictionaries are JSON
    compatible so Django, tests, and later batch tools share this seam.
    """

    grouped: defaultdict[tuple[str, str, tuple[str, ...]], list[dict[str, Any]]]
    grouped = defaultdict(list)
    signatures: dict[tuple[str, str, tuple[str, ...]], dict[str, Any]] = {}
    for record in records:
        if record.get("status") != "success":
            continue
        metadata = record.get("metadata", {})
        matchup = metadata.get("matchup")
        patch = metadata.get("release")
        if matchup not in SUPPORTED_MATCHUPS or not patch:
            continue
        identity, signature = _signature(record)
        key = (matchup, patch, identity)
        grouped[key].append(record)
        signatures[key] = signature

    families = []
    for (matchup, patch, signature), members in grouped.items():
        raw_key = "|".join((matchup, patch, *signature))
        count = len(members)
        name = " · ".join(signature)
        families.append(
            {
                "key": hashlib.sha256(raw_key.encode()).hexdigest()[:16],
                "matchup": matchup,
                "patch": patch,
                "signature": signatures[(matchup, patch, signature)],
                "name": name,
                "member_count": count,
                "confidence": _confidence(count, name),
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
    return MATCHUP_PROFILES[family["matchup"]].milestone_keys(
        family["signature"], air_units=AIR_UNITS
    )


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
    if name == "Reaper" and family["signature"]["opening"].startswith("2 Rax"):
        return ordinal <= 6
    return ordinal <= UNIT_LIMITS.get(name, 0)


def _plan_horizon(family: dict[str, Any], representative: dict[str, Any]) -> int:
    keys = _milestone_keys(family)
    observed = [item["loop"] for name, ordinal in keys if (item := _nth(representative, name, ordinal))]
    return MATCHUP_PROFILES[family["matchup"]].horizon(observed, LOOPS_PER_SECOND)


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
    state = project_replay_state(
        execution.get("lifecycle", []), execution.get("stats", []),
        execution.get("upgrades", []), loop,
    )
    stats = state["stats"] or {}
    return {
        "completed": state["completed"], "in_progress": state["in_progress"],
        "workers": stats.get("workers_active_count", 0),
        "supply": stats.get("food_used", 0), "upgrades": state["upgrades"],
    }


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
    return MATCHUP_PROFILES[family["matchup"]].milestone_specs(
        family["signature"], air_units=AIR_UNITS
    )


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
    response_priors: dict[str, float] | None = None,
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
            "response_rarity": response_priors or _response_rates(
                family["members"], family["matchup"]
            ),
        }
    )
    return result


def _response_rates(records: Iterable[dict[str, Any]], matchup: str) -> dict[str, float]:
    records = list(records)
    response_actions = MATCHUP_PROFILES[matchup].response_actions
    if not records:
        return {name: 0.0 for name in response_actions}
    return {
        name: sum(bool(_occurrences(_execution(record)["actions"], name)) for record in records) / len(records)
        for name in response_actions
    }


def analyze_reference_collection(records: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Discover all Matchup families with same-partition sparse evidence."""
    records = list(records)
    families = discover_build_families(records)
    by_partition: defaultdict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for family in families:
        by_partition[(family["matchup"], family["patch"])].append(family)
    result = []
    for family in families:
        priors: defaultdict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
        peers = by_partition[(family["matchup"], family["patch"])]
        for peer in peers:
            for member in peer["members"]:
                for action in _indexed_actions(member):
                    priors[(action["name"], action["ordinal"])].append(action)
        partition_records = [member for peer in peers for member in peer["members"]]
        result.append(derive_family(
            family,
            action_priors=priors,
            response_priors=_response_rates(partition_records, family["matchup"]),
        ))
    return result


def _adaptation_candidates(
    record: dict[str, Any], family: dict[str, Any]
) -> list[dict[str, Any]]:
    """Return explainable replay events to which the Player may move the cutoff."""
    execution = _execution(record)
    duration_loop = round(
        record.get("metadata", {}).get("duration_seconds", 0) * LOOPS_PER_SECOND
    )
    rarity = family.get("response_rarity") or _response_rates(
        family.get("members", []), family["matchup"]
    )
    candidates = []
    deaths = sorted(
        (
            item for item in execution.get("lifecycle", [])
            if item.get("kind") == "UnitDiedEvent" and item.get("loop") is not None
            and (not duration_loop or item["loop"] < duration_loop - LOOPS_PER_SECOND)
        ),
        key=lambda item: item["loop"],
    )
    for index, item in enumerate(deaths):
        nearby_workers = [
            event for event in deaths[index:]
            if event["loop"] <= item["loop"] + round(25 * LOOPS_PER_SECOND)
            and event.get("unit_type") == "SCV"
        ]
        if item.get("unit_type") in FORCING_STRUCTURE_TYPES or (
            item.get("unit_type") == "SCV" and len(nearby_workers) >= 3
        ):
            candidates.append({
                "loop": item["loop"], "time": _format_time(item["loop"]),
                "label": f"{item.get('unit_type') or 'Unit'} lost",
            })

    uncommon = {name for name, frequency in rarity.items() if frequency < 0.25}
    reactions = [
        item for item in execution.get("actions", [])
        if item.get("loop") is not None and _action_name(item.get("name")) in uncommon
    ]
    cancellations = [
        item for item in execution.get("commands", [])
        if item.get("loop") is not None and "Cancel" in (item.get("ability_name") or "")
    ]
    if (len(reactions) >= 2 or (reactions and cancellations)) and reactions:
        first_loop = min(item["loop"] for item in reactions + cancellations)
        if _response_consequence(record, family, first_loop):
            candidates.extend({
                "loop": item["loop"], "time": _format_time(item["loop"]),
                "label": (
                    f"{DISPLAY_NAMES.get(_action_name(item.get('name')), _action_name(item.get('name')))} started"
                ),
            } for item in reactions)
    unique = {item["loop"]: item for item in candidates}
    return sorted(unique.values(), key=lambda item: item["loop"])


def _response_consequence(
    record: dict[str, Any], family: dict[str, Any], response_loop: int
) -> str | None:
    """Explain the first plan/economy consequence following a defensive response."""
    for step in family.get("plan", []):
        if step["loop"] < response_loop:
            continue
        observed = _nth(record, step["name"], step["ordinal"])
        if observed is None:
            return f"{step['display_name']} was newly missed after the response"

    stats = sorted(_execution(record).get("stats", []), key=lambda item: item.get("loop", 0))
    before = next((item for item in reversed(stats) if item.get("loop", 0) <= response_loop), None)
    after = next((item for item in stats if item.get("loop", 0) > response_loop), None)
    if before and after:
        workers_before = before.get("workers_active_count")
        workers_after = after.get("workers_active_count")
        if workers_before is not None and workers_after is not None and workers_after < workers_before:
            return f"worker count fell from {workers_before} to {workers_after} after the response"
        income_before = before.get("minerals_collection_rate")
        income_after = after.get("minerals_collection_rate")
        if income_before and income_after is not None and income_after < income_before * 0.8:
            return "mineral income fell measurably after the response"
    return None


def _adaptation_point(record: dict[str, Any], family: dict[str, Any]) -> dict[str, Any] | None:
    execution = _execution(record)
    duration_loop = round(record.get("metadata", {}).get("duration_seconds", 0) * LOOPS_PER_SECOND)
    deaths = [
        event for event in execution.get("lifecycle", [])
        if event.get("kind") == "UnitDiedEvent"
        and (not duration_loop or event.get("loop", 0) < duration_loop - LOOPS_PER_SECOND)
    ]
    events = sorted(deaths, key=lambda item: item.get("loop", 0))
    for index, event in enumerate(events):
        loop = event.get("loop", 0)
        if event.get("unit_type") not in {"SCV", *FORCING_STRUCTURE_TYPES}:
            continue
        nearby_workers = [
            item for item in events[index:]
            if item.get("loop", 0) <= loop + round(25 * LOOPS_PER_SECOND)
            and item.get("unit_type") == "SCV"
        ]
        worker_burst = event.get("unit_type") == "SCV" and len(nearby_workers) >= 3
        structure_loss = event.get("unit_type") in FORCING_STRUCTURE_TYPES
        if worker_burst or structure_loss:
            reasons = []
            if worker_burst:
                reasons.append(f"{len(nearby_workers)} workers lost in a short episode")
            if structure_loss:
                reasons.append(f"{event['unit_type']} lost or cancelled")
            return {"loop": loop, "time": _format_time(loop), "confidence": "high", "reasons": reasons}

    rarity = family.get("response_rarity") or _response_rates(
        family.get("members", []), family["matchup"]
    )
    uncommon = {name for name, frequency in rarity.items() if frequency < 0.25}
    reactions = [
        action for action in execution.get("actions", [])
        if _action_name(action.get("name")) in uncommon
    ]
    commands = execution.get("commands", [])
    cancellations = [item for item in commands if "Cancel" in (item.get("ability_name") or "")]
    if len(reactions) >= 2 or (reactions and cancellations):
        loop = min([item["loop"] for item in reactions + cancellations])
        consequence = _response_consequence(record, family, loop)
        if consequence:
            return {
                "loop": loop,
                "time": _format_time(loop),
                "confidence": "medium",
                "reasons": [
                    "committed defensive response uncommon in this Matchup and patch; "
                    + consequence
                ],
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


def _below_observed(actual: int | float, label: str, expected: list[int]) -> str:
    if expected[0] == expected[1]:
        return f"{actual} {label}, below the observed value of {expected[0]}"
    return f"{actual} {label}, below the observed {expected[0]}–{expected[1]} range"


def _state_misses(observed: dict[str, Any], expected: dict[str, Any]) -> list[str]:
    misses = []
    if observed["workers"] < expected["workers"][0]:
        misses.append(_below_observed(observed["workers"], "workers", expected["workers"]))
    if observed["supply"] < expected["supply"][0]:
        misses.append(_below_observed(observed["supply"], "supply", expected["supply"]))
    for state_key, label_suffix in (("completed", "completed"), ("in_progress", "in progress")):
        for name, expected_range in expected.get(state_key, {}).items():
            actual = observed[state_key].get(name, 0)
            if expected_range[0] > 0 and actual < expected_range[0]:
                misses.append(_below_observed(actual, f"{name} {label_suffix}", expected_range))
    for upgrade in expected.get("upgrades", []):
        if upgrade not in observed["upgrades"]:
            misses.append(f"{upgrade} not completed")
    return misses


def coach_player_replay(
    family: dict[str, Any],
    player_record: dict[str, Any],
    *,
    difficulty: str = "normal",
    adaptation_override: int | str | None = None,
) -> dict[str, Any]:
    """Compare one Player execution with a selected family and diagnose one cause."""

    automatic = _adaptation_point(player_record, family)
    adaptation_candidates = _adaptation_candidates(player_record, family)
    if adaptation_override == "dismiss":
        adaptation = None
    elif isinstance(adaptation_override, int):
        selected_event = next(
            (item for item in adaptation_candidates if item["loop"] == adaptation_override), None
        )
        if selected_event is None:
            raise ValueError("adaptation cutoff must be an observed event")
        adaptation = {
            "loop": selected_event["loop"], "time": selected_event["time"],
            "confidence": "player", "reasons": [selected_event["label"]],
        }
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
            misses = _state_misses(observed_state, benchmark)
            status = "fail" if misses else "pass"
        benchmark_results.append(
            {
                "label": benchmark["label"], "loop": benchmark["loop"], "status": status,
                "misses": misses, "expected": benchmark,
                "observed": None if status == "not_reliable" else _state_at(_execution(player_record), benchmark["loop"]),
            }
        )

    milestone_benchmark_results = []
    for benchmark in family.get("milestone_benchmarks", []):
        observed_action = _nth(
            player_record, benchmark["action_name"], benchmark["ordinal"]
        )
        observed_loop = observed_action["loop"] if observed_action else None
        comparison_loop = observed_loop
        if comparison_loop is None:
            benchmark_loop = benchmark.get("loop") or [0, 0]
            comparison_loop = benchmark_loop[0] if isinstance(benchmark_loop, list) else benchmark_loop
        if cutoff is not None and comparison_loop >= cutoff:
            status, misses, observed_state = "not_reliable", [], None
        elif observed_loop is None:
            status, misses, observed_state = "fail", ["milestone action is missing"], None
        else:
            observed_state = _state_at(_execution(player_record), observed_loop)
            misses = _state_misses(observed_state, benchmark)
            status = "fail" if misses else "pass"
        milestone_benchmark_results.append({
            "label": benchmark["name"], "action_name": benchmark["action_name"],
            "ordinal": benchmark["ordinal"], "loop": observed_loop, "status": status,
            "misses": misses, "expected": benchmark, "observed": observed_state,
        })

    failed = [item for item in action_results if item["status"] == "fail"]
    edges: dict[str, dict[str, str]] = defaultdict(dict)
    producers = {
        "Barracks": {"Marine", "Reaper", "Marauder"},
        "Factory": {"Hellion", "WidowMine", "Cyclone", "SiegeTank", "Thor"},
        "Starport": {"Medivac", "Viking", "Raven", "Banshee", "Liberator"},
    }
    gas_dependent = {
        "Factory", "Starport", "BarracksTechLab", "FactoryTechLab", "StarportTechLab",
        "Marauder", "Cyclone", "SiegeTank", "Thor", "Medivac", "Viking", "Raven",
        "Banshee", "Liberator", *UPGRADES,
    }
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
                if child["action"] in producers.get(parent["action"], set()):
                    reason = f"{parent['action']} provided the production capability for {child['action']}"
                else:
                    reason = f"{parent['action']} is a strict prerequisite for {child['action']}"
                edges[parent["id"]][child["id"]] = reason
            if parent["action"] == "Refinery" and child["action"] in gas_dependent:
                edges[parent["id"]].setdefault(
                    child["id"], f"Refinery timing constrained the gas economy for {child['action']}"
                )
            if parent["action"] == "SupplyDepot":
                expected_parent_loop = parent["expected"]["loop"]
                was_capped = any(
                    expected_parent_loop <= sample.get("loop", 0) <= child_loop
                    and sample.get("food_used") is not None
                    and sample.get("food_made") is not None
                    and sample["food_used"] >= sample["food_made"]
                    for sample in _execution(player_record).get("stats", [])
                )
                if was_capped:
                    edges[parent["id"]].setdefault(
                        child["id"], f"the observed supply cap delayed {child['action']}"
                    )

    def descendants(item_id: str) -> list[str]:
        result: list[str] = []
        for child_id in edges.get(item_id, {}):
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
        causal_chain = [{"action": chain[0]["action"], "reason": chain[0]["reason"]}]
        for item in chain[1:]:
            parent = next(
                (candidate for candidate in chain if item["id"] in edges.get(candidate["id"], {})),
                None,
            )
            causal_chain.append({
                "action": item["action"],
                "reason": edges[parent["id"]][item["id"]] if parent else item["reason"],
            })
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
            "confidence": (
                "high"
                if descendants(selected["id"])
                and not alternatives
                and not any(
                    "gas economy" in reason
                    for reason in edges.get(selected["id"], {}).values()
                )
                else "medium"
            ),
            "reason": selected["reason"],
            "causal_chain": causal_chain,
            "alternatives": alternatives,
            "correction": _practice_correction(selected["expected"]),
        }
    return {
        "difficulty": difficulty,
        "automatic_adaptation_point": automatic,
        "adaptation_point": adaptation,
        "adaptation_candidates": adaptation_candidates,
        "action_results": action_results,
        "benchmark_results": benchmark_results,
        "milestone_benchmark_results": milestone_benchmark_results,
        "diagnosis": diagnosis,
    }
