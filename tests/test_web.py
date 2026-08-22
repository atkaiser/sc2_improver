from __future__ import annotations

from pathlib import Path

from django.test import Client, override_settings

from sc2_improver.library import ReplayLibrary
from sc2_improver.replay_adapter import EXTRACTION_SCHEMA_VERSION
from sc2_improver.web.bootstrap import configure_django
from sc2_improver.watch import replay_watch_registry
from tests.support import terran_replay_record, watch_family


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


def test_practice_flow_selects_the_terran_execution_and_checks_only_patch(
    tmp_path: Path,
) -> None:
    data_root = tmp_path / "data"
    configure_django(data_root, migrate=True)
    replay_path = tmp_path / "mirror.SC2Replay"
    replay_path.write_bytes(b"ambiguous player replay")
    players = [
        {"id": 1, "name": "Alpha", "actual_race": "Terran"},
        {"id": 2, "name": "Bravo", "actual_race": "Terran"},
    ]
    record = {
        "extraction_schema_version": EXTRACTION_SCHEMA_VERSION, "status": "success",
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
            {
                "key": "old-patch", "name": "Old patch", "matchup": "TvT", "patch": "5.0.15",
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
    cross_matchup = client.post(
        "/practice/",
        {
            "family_key": "tvz-family", "replay_sha256": imported.content_sha256[0],
            "execution_id": candidates[1].execution_id, "difficulty": "normal",
        },
    )
    assert cross_matchup.status_code == 302

    patch_mismatch = client.post(
        "/practice/",
        {
            "family_key": "old-patch", "replay_sha256": imported.content_sha256[0],
            "execution_id": candidates[1].execution_id, "difficulty": "normal",
        },
    )
    assert patch_mismatch.status_code == 400
    assert b"replay patch" in patch_mismatch.content

    coached = client.post(
        "/practice/",
        {
            "family_key": "tvt-family", "replay_sha256": imported.content_sha256[0],
            "execution_id": candidates[1].execution_id, "difficulty": "normal",
        },
    )

    assert coached.status_code == 302
    assert store.get_player_execution(imported.content_sha256[0]).player_name == "Bravo"


def test_practice_flow_accepts_a_terran_execution_from_a_team_replay(
    tmp_path: Path,
) -> None:
    data_root = tmp_path / "data"
    configure_django(data_root, migrate=True)
    replay_path = tmp_path / "team.SC2Replay"
    replay_path.write_bytes(b"team practice replay")
    terran = {"id": 1, "name": "Me", "actual_race": "Terran"}
    ally = {"id": 2, "name": "Ally", "actual_race": "Protoss"}
    opponents = [
        {"id": 3, "name": "Opponent 1", "actual_race": "Zerg"},
        {"id": 4, "name": "Opponent 2", "actual_race": "Terran"},
    ]
    players = [terran, ally, *opponents]
    record = {
        "extraction_schema_version": EXTRACTION_SCHEMA_VERSION, "status": "success",
        "metadata": {
            "matchup": None, "release": "5.0.16", "duration_seconds": 600,
            "type": "2v2",
        },
        "players": players,
        "executions": [
            {"player_id": player["id"], "player": player, "actions": []}
            for player in players
        ],
    }
    store = ReplayLibrary(data_root, parser=lambda _path: record)
    store.replace_families([{
        "key": "tvz-family", "name": "TvZ reference build", "matchup": "TvZ",
        "patch": "5.0.16", "confidence": "provisional", "member_count": 1,
        "members": [], "plan": [], "clock_benchmarks": [],
        "milestone_benchmarks": [], "response_rarity": {},
    }], analysis_version=2)
    store.import_path(replay_path, kind="player")

    response = Client().post(
        "/practice/",
        {"family_key": "tvz-family", "path": str(replay_path), "difficulty": "normal"},
    )

    assert [(item.status, item.failure) for item in store.list_replays(kind="player")] == [
        ("success", {})
    ]
    assert response.status_code == 200
    assert b"Which Terran player are you?" in response.content
    assert b"Me" in response.content
    assert b"Opponent 2" in response.content

    imported = store.list_replays(kind="player")[0]
    me = next(
        item for item in store.list_executions(kind="player")
        if item.player_name == "Me"
    )
    analyzed = Client().post(
        "/practice/",
        {
            "family_key": "tvz-family", "replay_sha256": imported.content_sha256,
            "execution_id": me.execution_id, "difficulty": "normal",
        },
    )

    assert analyzed.status_code == 302
    assert analyzed.url.startswith("/review/")


def test_practice_page_starts_and_stops_one_active_replay_watch(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    replay_dir = tmp_path / "Accounts" / "profile" / "Replays" / "Multiplayer"
    replay_dir.mkdir(parents=True)
    configure_django(data_root, migrate=True)
    store = ReplayLibrary(data_root, parser=lambda _path: {})
    store.replace_families([watch_family()], analysis_version=1)

    with override_settings(SC2_IMPROVER_REPLAY_DIRS=[replay_dir]):
        client = Client()
        started = client.post("/practice/watch/start/", {
            "family_key": "watch-family",
            "difficulty": "hard",
            "mode": "one-shot",
        })
        page = client.get("/practice/")

        assert started.status_code == 302
        assert started.url == "/practice/"
        assert b"Watching all 1 SC2 replay folder" in page.content
        assert b"One-shot" in page.content
        assert b"Stop watching" in page.content

        already_active = client.post("/practice/watch/start/", {
            "family_key": "watch-family",
            "difficulty": "normal",
            "mode": "continuous",
        })
        assert already_active.status_code == 409
        assert b"A Replay Watch is already active" in already_active.content

        stopped = client.post("/practice/watch/stop/")
        stopped_page = client.get("/practice/")

    assert stopped.status_code == 302
    assert b"Stop watching" not in stopped_page.content


def test_family_lists_unique_replays_representative_first_and_downloads_one(
    tmp_path: Path,
) -> None:
    data_root = tmp_path / "data"
    configure_django(data_root, migrate=True)
    player = {"id": 1, "name": "Pro", "actual_race": "Terran"}

    def parser(path: Path) -> dict:
        return {
            "extraction_schema_version": EXTRACTION_SCHEMA_VERSION,
            "status": "success",
            "metadata": {
                "matchup": "TvT", "release": "5.0.16", "map": "Oceanborn",
                "played_at": "2026-08-20T12:00:00",
            },
            "players": [player],
            "executions": [{"player_id": 1, "player": player, "actions": []}],
        }

    store = ReplayLibrary(data_root, parser=parser)
    first_path = tmp_path / "first.SC2Replay"
    representative_path = tmp_path / "representative.SC2Replay"
    outside_path = tmp_path / "outside.SC2Replay"
    first_path.write_bytes(b"first replay")
    representative_path.write_bytes(b"representative replay")
    outside_path.write_bytes(b"outside replay")
    first_sha = store.import_path(first_path, kind="reference").content_sha256[0]
    representative_sha = store.import_path(
        representative_path, kind="reference"
    ).content_sha256[0]
    outside_sha = store.import_path(outside_path, kind="reference").content_sha256[0]
    executions = {item.replay_sha256: item.record for item in store.list_executions()}
    store.replace_families([{
        "key": "download-family", "name": "Download family", "matchup": "TvT",
        "patch": "5.0.16", "confidence": "established", "member_count": 3,
        "members": [
            executions[first_sha], executions[representative_sha], executions[first_sha],
        ],
        "representative": executions[representative_sha],
        "plan": [], "plain_text": "", "horizon_time": "7:00",
        "clock_benchmarks": [], "milestone_benchmarks": [],
        "signature": {
            "opening": "Reaper Expand", "transition": "Bio Tank",
            "first_air": "Medivac first", "third_base": "Two-base first",
        },
    }], analysis_version=1)
    client = Client()

    detail = client.get("/families/download-family/")

    assert detail.status_code == 200
    assert b"Family replays" in detail.content
    replay_panel = detail.content.split(b"<h2>Family replays</h2>", 1)[1].split(
        b"</section>", 1
    )[0]
    assert replay_panel.count(b"first.SC2Replay") == 1
    assert replay_panel.count(b"representative.SC2Replay") == 1
    assert replay_panel.index(b"representative.SC2Replay") < replay_panel.index(
        b"first.SC2Replay"
    )
    assert b"Representative" in replay_panel

    downloaded = client.get(
        f"/families/download-family/replays/{representative_sha}/download/"
    )
    assert downloaded.status_code == 200
    assert b"".join(downloaded.streaming_content) == b"representative replay"
    assert "representative.SC2Replay" in downloaded.headers["Content-Disposition"]

    not_a_member = client.get(
        f"/families/download-family/replays/{outside_sha}/download/"
    )
    assert not_a_member.status_code == 404


def test_one_shot_watch_status_points_to_analysis_and_queue_survives_navigation(
    tmp_path: Path,
) -> None:
    data_root = tmp_path / "data"
    replay_dir = tmp_path / "Replays" / "Multiplayer"
    replay_dir.mkdir(parents=True)
    configure_django(data_root, migrate=True)
    store = ReplayLibrary(data_root, parser=lambda _path: terran_replay_record())
    store.replace_families([watch_family()], analysis_version=1)
    watch = replay_watch_registry.start(
        store,
        replay_dirs=[replay_dir],
        family_key="watch-family",
        difficulty="normal",
        mode="one-shot",
        poll_interval=3600,
    )
    (replay_dir / "ladder-game.SC2Replay").write_bytes(b"ladder game")
    watch.poll()
    watch.poll()

    client = Client()
    status = client.get("/practice/watch/status/")
    page = client.get("/practice/")

    assert status.status_code == 200
    assert status.json()["active"] is False
    assert status.json()["next_url"].startswith("/review/")
    assert status.json()["queue_size"] == 1
    assert b"ladder-game.SC2Replay" in page.content
    assert b"Open analysis" in page.content


def test_watched_team_replay_uses_participant_selection_then_completes_queue(
    tmp_path: Path,
) -> None:
    data_root = tmp_path / "data"
    replay_dir = tmp_path / "Replays" / "Multiplayer"
    replay_dir.mkdir(parents=True)
    configure_django(data_root, migrate=True)
    players = [
        {"id": 1, "name": "Me", "actual_race": "Terran"},
        {"id": 2, "name": "Other Terran", "actual_race": "Terran"},
    ]
    store = ReplayLibrary(
        data_root, parser=lambda _path: terran_replay_record(players=players)
    )
    store.replace_families([watch_family()], analysis_version=1)
    watch = replay_watch_registry.start(
        store,
        replay_dirs=[replay_dir],
        family_key="watch-family",
        difficulty="normal",
        mode="one-shot",
        poll_interval=3600,
    )
    (replay_dir / "team-game.SC2Replay").write_bytes(b"team game")
    watch.poll()
    watch.poll()

    client = Client()
    selection_url = client.get("/practice/watch/status/").json()["next_url"]
    queue_page = client.get("/practice/")
    selection = client.get(selection_url)

    assert b"Choose participant" in queue_page.content
    assert selection.status_code == 200
    assert b"Which Terran player are you?" in selection.content
    assert b"Me" in selection.content and b"Other Terran" in selection.content

    replay = store.list_replays(kind="player")[0]
    me = next(item for item in store.list_executions(kind="player") if item.player_name == "Me")
    analyzed = client.post("/practice/", {
        "family_key": "watch-family",
        "replay_sha256": replay.content_sha256,
        "execution_id": me.execution_id,
        "difficulty": "normal",
    })

    assert analyzed.status_code == 302
    assert watch.snapshot()["queue"][0]["status"] == "analyzed"
    assert watch.snapshot()["queue"][0]["review_url"] == analyzed.url


def test_participant_selection_analysis_failure_stops_continuous_watch(
    tmp_path: Path,
) -> None:
    data_root = tmp_path / "data"
    replay_dir = tmp_path / "Replays" / "Multiplayer"
    replay_dir.mkdir(parents=True)
    configure_django(data_root, migrate=True)
    players = [
        {"id": 1, "name": "Me", "actual_race": "Terran"},
        {"id": 2, "name": "Other Terran", "actual_race": "Terran"},
    ]
    store = ReplayLibrary(
        data_root,
        parser=lambda _path: terran_replay_record(
            players=players,
            actions=[{"name": "SupplyDepot", "loop": 100, "supply": 14}],
        ),
    )
    store.replace_families([
        watch_family(
            key="broken-family",
            name="Broken build",
            plan=[{"name": "SupplyDepot"}],
        )
    ], analysis_version=1)
    watch = replay_watch_registry.start(
        store,
        replay_dirs=[replay_dir],
        family_key="broken-family",
        difficulty="normal",
        mode="continuous",
        poll_interval=3600,
    )
    (replay_dir / "team-game.SC2Replay").write_bytes(b"team game")
    watch.poll()
    watch.poll()
    replay = store.list_replays(kind="player")[0]
    me = next(item for item in store.list_executions(kind="player") if item.player_name == "Me")

    response = Client().post("/practice/", {
        "family_key": "broken-family",
        "replay_sha256": replay.content_sha256,
        "execution_id": me.execution_id,
        "difficulty": "normal",
    })

    assert response.status_code == 400
    state = watch.snapshot()
    assert state["active"] is False
    assert state["queue"][0]["status"] == "failed"
    assert state["queue"][0]["message"]
