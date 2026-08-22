from __future__ import annotations

from sc2_improver.replay_adapter import EXTRACTION_SCHEMA_VERSION


def terran_replay_record(
    *,
    players: list[dict] | None = None,
    actions: list[dict] | None = None,
) -> dict:
    players = players or [{"id": 1, "name": "Me", "actual_race": "Terran"}]
    actions = actions or []
    return {
        "extraction_schema_version": EXTRACTION_SCHEMA_VERSION,
        "status": "success",
        "metadata": {"matchup": None, "release": "5.0.16", "duration_seconds": 600},
        "players": players,
        "executions": [{
            "player_id": player["id"],
            "player": player,
            "actions": [dict(action) for action in actions],
            "commands": [],
            "lifecycle": [],
            "stats": [],
            "upgrades": [],
        } for player in players],
    }


def watch_family(
    *,
    key: str = "watch-family",
    name: str = "Watch build",
    plan: list[dict] | None = None,
) -> dict:
    return {
        "key": key,
        "name": name,
        "matchup": "TvZ",
        "patch": "5.0.16",
        "confidence": "provisional",
        "member_count": 1,
        "members": [],
        "plan": plan or [],
        "clock_benchmarks": [],
        "milestone_benchmarks": [],
        "response_rarity": {},
    }
