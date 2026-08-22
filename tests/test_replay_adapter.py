from types import SimpleNamespace

import sc2_improver.replay_adapter as replay_adapter
from sc2_improver.replay_adapter import (
    _canonical_unit_name,
    _display_time,
    _failure_record,
    _is_countable_unit,
    _state_at_loop,
    extract_replay,
)


def extract_stubbed_replay(
    tmp_path, monkeypatch, players, *, filename: str, real_type: str
) -> dict:
    replay_path = tmp_path / filename
    replay_path.write_bytes(filename.encode())
    replay = SimpleNamespace(
        players=players, events=[], release_string="5.0.16.97563", base_build=97563,
        date=None, map_name="Test Map", real_length=SimpleNamespace(seconds=600),
        category="Ladder", real_type=real_type, expansion="LotV", speed="Faster",
    )
    parsed = {
        "buildOrderExtracted": True,
        "players": {
            player.pid: {"buildOrder": [
                {"frame": 100, "time": "0:04", "name": "SCV", "supply": 12}
            ]}
            for player in players
        },
    }
    monkeypatch.setattr(replay_adapter.sc2reader, "load_replay", lambda *_args, **_kwargs: replay)
    monkeypatch.setattr(replay_adapter, "parse_replay", lambda *_args, **_kwargs: parsed)
    return extract_replay(replay_path)


def test_display_time_uses_faster_speed_game_loops() -> None:
    assert _display_time(6_720) == "5:00"
    assert _display_time(8_064) == "6:00"
    assert _display_time(9_408) == "7:00"


def test_state_reducer_tracks_completion_type_changes_and_deaths() -> None:
    lifecycle = [
        {"loop": 0, "kind": "UnitBornEvent", "unit_id": 1, "unit_type": "SCV"},
        {"loop": 10, "kind": "UnitInitEvent", "unit_id": 2, "unit_type": "CommandCenter"},
        {"loop": 20, "kind": "UnitDoneEvent", "unit_id": 2, "unit_type": "CommandCenter"},
        {"loop": 30, "kind": "UnitTypeChangeEvent", "unit_id": 2, "unit_type": "OrbitalCommand"},
        {"loop": 40, "kind": "UnitDiedEvent", "unit_id": 1, "unit_type": "SCV"},
    ]
    stats = [{"loop": 5, "workers_active_count": 12}, {"loop": 25, "workers_active_count": 15}]
    upgrades = [{"loop": 24, "name": "Stimpack"}]

    state = _state_at_loop(lifecycle, stats, upgrades, 35)

    assert state["completed_units"] == {"OrbitalCommand": 1, "SCV": 1}
    assert state["in_progress_units"] == {}
    assert state["stats"]["workers_active_count"] == 15
    assert state["completed_upgrades"] == ["Stimpack"]

    after_death = _state_at_loop(lifecycle, stats, upgrades, 45)
    assert after_death["completed_units"] == {"OrbitalCommand": 1}


def test_unit_modes_share_a_coaching_identity_and_temporary_objects_are_hidden() -> None:
    assert _canonical_unit_name("SupplyDepotLowered") == "SupplyDepot"
    assert _canonical_unit_name("SiegeTankSieged") == "SiegeTank"
    assert _canonical_unit_name("Marine") == "Marine"
    assert not _is_countable_unit("KD8Charge")
    assert not _is_countable_unit("BeaconZerg")
    assert not _is_countable_unit("MULE")


def test_failure_record_survives_an_unreadable_source(tmp_path) -> None:
    record = _failure_record(tmp_path / "missing.SC2Replay", "sc2reader", ValueError("bad"), 0.1)

    assert record["status"] == "failed"
    assert record["content_sha256"] is None
    assert record["failure"]["stage"] == "sc2reader"


def test_extracts_each_terran_participant_as_a_stable_tvt_build_execution(
    tmp_path, monkeypatch
) -> None:
    players = [
        SimpleNamespace(
            pid=1, name="Alpha", pick_race="Terran", play_race="Terran",
            team=SimpleNamespace(number=1), result="Win",
        ),
        SimpleNamespace(
            pid=2, name="Bravo", pick_race="Terran", play_race="Terran",
            team=SimpleNamespace(number=2), result="Loss",
        ),
    ]
    record = extract_stubbed_replay(
        tmp_path, monkeypatch, players, filename="mirror.SC2Replay", real_type="1v1"
    )

    assert record["status"] == "success"
    assert record["metadata"]["matchup"] == "TvT"
    assert [item["player"]["name"] for item in record["executions"]] == ["Alpha", "Bravo"]
    assert [item["execution_id"] for item in record["executions"]] == [
        f"{record['content_sha256']}:1",
        f"{record['content_sha256']}:2",
    ]
    assert all(item["player"]["actual_race"] == "Terran" for item in record["executions"])


def test_extracts_team_replay_without_forcing_a_one_on_one_matchup(
    tmp_path, monkeypatch
) -> None:
    races = ("Terran", "Zerg", "Protoss", "Zerg")
    players = [
        SimpleNamespace(
            pid=index, name=f"Player {index}", pick_race=race, play_race=race,
            team=SimpleNamespace(number=1 if index < 3 else 2), result="Win" if index < 3 else "Loss",
        )
        for index, race in enumerate(races, 1)
    ]
    record = extract_stubbed_replay(
        tmp_path, monkeypatch, players, filename="team.SC2Replay", real_type="2v2"
    )

    assert record["status"] == "success"
    assert record["metadata"]["matchup"] is None
    assert record["metadata"]["type"] == "2v2"
    assert len(record["executions"]) == 4


def test_two_allied_players_do_not_create_a_reference_matchup(
    tmp_path, monkeypatch
) -> None:
    players = [
        SimpleNamespace(
            pid=1, name="Terran", pick_race="Terran", play_race="Terran",
            team=SimpleNamespace(number=1), result="Win",
        ),
        SimpleNamespace(
            pid=2, name="Protoss", pick_race="Protoss", play_race="Protoss",
            team=SimpleNamespace(number=1), result="Win",
        ),
    ]
    record = extract_stubbed_replay(
        tmp_path, monkeypatch, players, filename="allied.SC2Replay", real_type="2v0"
    )

    assert record["status"] == "success"
    assert record["metadata"]["matchup"] is None
