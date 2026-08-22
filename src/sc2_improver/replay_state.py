"""Canonical projection of normalized replay events into state at one game loop."""

from __future__ import annotations

from collections import Counter
from typing import Any


UNIT_TYPE_ALIASES = {
    "BarracksFlying": "Barracks", "CommandCenterFlying": "CommandCenter",
    "FactoryFlying": "Factory", "LiberatorAG": "Liberator",
    "OrbitalCommandFlying": "OrbitalCommand", "SiegeTankSieged": "SiegeTank",
    "StarportFlying": "Starport", "SupplyDepotLowered": "SupplyDepot",
    "VikingAssault": "Viking", "VikingFighter": "Viking",
    "WidowMineBurrowed": "WidowMine",
}
NON_COUNTABLE_UNIT_PREFIXES = ("Beacon",)
NON_COUNTABLE_UNIT_TYPES = {"KD8Charge", "MULE"}


def canonical_unit_name(name: str | None) -> str | None:
    return UNIT_TYPE_ALIASES.get(name, name) if name else None


def is_countable_unit(name: str | None) -> bool:
    return bool(
        name and name not in NON_COUNTABLE_UNIT_TYPES
        and not name.startswith(NON_COUNTABLE_UNIT_PREFIXES)
    )


def project_replay_state(
    lifecycle: list[dict[str, Any]],
    stats: list[dict[str, Any]],
    upgrades: list[dict[str, Any]],
    checkpoint: int,
) -> dict[str, Any]:
    """Reconstruct the one canonical unit/economy/upgrade state."""
    units: dict[Any, dict[str, Any]] = {}
    for event in lifecycle:
        if event.get("loop", 0) > checkpoint or event.get("unit_id") is None:
            continue
        unit_id, kind = event["unit_id"], event.get("kind")
        unit_type = canonical_unit_name(event.get("unit_type"))
        if kind in {"UnitBornEvent", "UnitInitEvent"}:
            units[unit_id] = {
                "type": unit_type, "alive": True, "complete": kind == "UnitBornEvent",
            }
        elif unit_id in units and kind == "UnitDoneEvent":
            units[unit_id]["complete"] = True
            units[unit_id]["type"] = unit_type or units[unit_id]["type"]
        elif unit_id in units and kind == "UnitTypeChangeEvent":
            units[unit_id]["type"] = unit_type or units[unit_id]["type"]
        elif unit_id in units and kind == "UnitDiedEvent":
            units[unit_id]["alive"] = False
    completed = Counter(
        item["type"] for item in units.values()
        if item["alive"] and item["complete"] and is_countable_unit(item["type"])
    )
    in_progress = Counter(
        item["type"] for item in units.values()
        if item["alive"] and not item["complete"] and is_countable_unit(item["type"])
    )
    latest_stats = next(
        (sample for sample in reversed(stats) if sample.get("loop", 0) <= checkpoint), None
    )
    return {
        "completed": dict(sorted(completed.items())),
        "in_progress": dict(sorted(in_progress.items())),
        "stats": latest_stats,
        "upgrades": [
            item["name"] for item in upgrades
            if item.get("loop", 0) <= checkpoint and item.get("name")
        ],
    }
