from __future__ import annotations

from pathlib import Path

from django.test import Client

from sc2_improver.library import ReplayLibrary
from sc2_improver.web.bootstrap import configure_django


def test_four_stage_local_workflow_is_navigable(tmp_path: Path) -> None:
    configure_django(tmp_path / "data", migrate=True)
    client = Client()

    library = client.get("/")
    families = client.get("/families/")
    practice = client.get("/practice/")

    assert library.status_code == 200
    assert b"Replay Library" in library.content
    assert b"1" in library.content and b"Import" in library.content
    assert families.status_code == 200
    assert b"Choose a Build Family" in families.content
    assert practice.status_code == 200
    assert b"Prepare a Practice Replay" in practice.content


def test_practice_flow_requires_explicit_player_selection_for_tvt(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    configure_django(data_root, migrate=True)
    replay_path = tmp_path / "mirror.SC2Replay"
    replay_path.write_bytes(b"ambiguous player replay")
    players = [
        {"id": 1, "name": "Alpha", "actual_race": "Terran"},
        {"id": 2, "name": "Bravo", "actual_race": "Terran"},
    ]
    record = {
        "extraction_schema_version": 2, "status": "success",
        "metadata": {"matchup": "TvT", "release": "5.0.16", "duration_seconds": 600},
        "players": players,
        "executions": [
            {"execution_id": "parser:1", "player_id": 1, "player": players[0], "actions": []},
            {"execution_id": "parser:2", "player_id": 2, "player": players[1], "actions": []},
        ],
    }
    store = ReplayLibrary(data_root, parser=lambda _path: record)
    imported = store.import_path(replay_path, kind="player")
    store.replace_families(
        [
            {
                "key": "tvt-family", "name": "TvT test", "matchup": "TvT", "patch": "5.0.16",
                "confidence": "provisional", "member_count": 1, "members": [], "plan": [],
                "clock_benchmarks": [],
            },
            {
                "key": "tvz-family", "name": "TvZ test", "matchup": "TvZ", "patch": "5.0.16",
                "confidence": "provisional", "member_count": 1, "members": [], "plan": [],
                "clock_benchmarks": [],
            },
        ],
        analysis_version=1,
    )
    client = Client()

    choose = client.post(
        "/practice/",
        {"family_key": "tvt-family", "path": str(replay_path), "difficulty": "normal"},
    )

    assert choose.status_code == 200
    assert b"Which Terran player are you?" in choose.content
    assert b"Alpha" in choose.content and b"Bravo" in choose.content

    candidates = store.list_executions(kind="player")
    mismatch = client.post(
        "/practice/",
        {
            "family_key": "tvz-family", "replay_sha256": imported.content_sha256[0],
            "execution_id": candidates[1].execution_id, "difficulty": "normal",
        },
    )
    assert mismatch.status_code == 400
    assert b"does not match" in mismatch.content

    coached = client.post(
        "/practice/",
        {
            "family_key": "tvt-family", "replay_sha256": imported.content_sha256[0],
            "execution_id": candidates[1].execution_id, "difficulty": "normal",
        },
    )

    assert coached.status_code == 302
    assert store.get_player_execution(imported.content_sha256[0]).player_name == "Bravo"
