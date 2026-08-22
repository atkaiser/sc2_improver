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


def test_benchmark_single_values_do_not_render_as_ranges(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    configure_django(data_root, migrate=True)
    store = ReplayLibrary(data_root, parser=lambda _path: {})
    store.replace_families(
        [{
            "key": "single-value", "name": "Test family", "matchup": "TvP",
            "patch": "5.0.16", "confidence": "provisional", "member_count": 1,
            "members": [], "plan": [], "horizon_time": "7:00",
            "signature": {
                "opening": "Reaper Expand", "transition": "Test",
                "third_base": "Two-base first", "first_air": "Medivac first",
            },
            "plain_text": "", "clock_benchmarks": [{
                "label": "5:00", "workers": [35, 35], "supply": [58, 60],
            }],
        }],
        analysis_version=2,
    )

    response = Client().get("/families/single-value/")

    assert response.status_code == 200
    assert b"35 SCVs" in response.content
    assert b"35\xe2\x80\x9335" not in response.content
    assert b"58\xe2\x80\x9360 supply" in response.content


def test_family_and_review_show_complete_clock_and_milestone_evidence(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    configure_django(data_root, migrate=True)
    store = ReplayLibrary(data_root, parser=lambda _path: {})
    expected = {
        "workers": [20, 22], "supply": [30, 32],
        "completed": {"Barracks": [1, 1]},
        "in_progress": {"Factory": [1, 1]},
        "upgrades": ["Stimpack"],
    }
    family = {
        "key": "evidence", "name": "Evidence family", "matchup": "TvT",
        "patch": "5.0.16", "confidence": "provisional", "member_count": 1,
        "members": [], "plan": [], "horizon_time": "7:30", "plain_text": "",
        "signature": {"opening": "Test", "transition": "Test", "third_base": "Test", "first_air": "Test"},
        "clock_benchmarks": [{"label": "5:00", "loop": 6720, **expected}],
        "milestone_benchmarks": [{
            "name": "Factory starts", "action_name": "Factory", "ordinal": 1,
            "time": ["2:35", "2:45"], "supply": [20, 21], **expected,
        }],
    }
    store.replace_families([family], analysis_version=2)
    analysis_id = store.save_analysis("replay", "replay:1", family["key"], "normal", {
        "diagnosis": None, "adaptation_point": None, "adaptation_candidates": [],
        "action_results": [],
        "benchmark_results": [{
            "label": "5:00", "status": "pass", "misses": [], "expected": expected,
            "observed": {"workers": 21, "supply": 31, "completed": {"Barracks": 1},
                         "in_progress": {"Factory": 1}, "upgrades": ["Stimpack"]},
        }],
        "milestone_benchmark_results": [{
            "label": "Factory starts", "status": "pass", "misses": [], "expected": expected,
            "observed": {"workers": 21, "supply": 31, "completed": {"Barracks": 1},
                         "in_progress": {"Factory": 1}, "upgrades": ["Stimpack"]},
        }],
    })

    detail = Client().get("/families/evidence/")
    review = Client().get(f"/review/{analysis_id}/")

    for response in (detail, review):
        assert response.status_code == 200
        assert b"Barracks" in response.content
        assert b"Factory" in response.content
        assert b"Stimpack" in response.content
    assert b"Milestone Benchmarks" in detail.content
    assert b"Observed: 21 SCVs" in review.content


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
