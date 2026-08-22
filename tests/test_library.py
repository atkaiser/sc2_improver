from __future__ import annotations

from copy import deepcopy
from pathlib import Path

from sc2_improver.library import ReplayLibrary
from sc2_improver.replay_adapter import EXTRACTION_SCHEMA_VERSION
from sc2_improver.workflow import rebuild_reference_analysis


def participant_record(content_hash: str = "parser-hash") -> dict:
    players = [
        {"id": 1, "name": "Alpha", "actual_race": "Terran"},
        {"id": 2, "name": "Bravo", "actual_race": "Terran"},
    ]
    return {
        "extraction_schema_version": EXTRACTION_SCHEMA_VERSION,
        "status": "success",
        "source_name": "mirror.SC2Replay",
        "content_sha256": content_hash,
        "metadata": {"matchup": "TvT", "release": "5.0.16"},
        "players": players,
        "executions": [
            {
                "execution_id": f"{content_hash}:1", "player_id": 1, "player": players[0],
                "actions": [{"name": "Barracks", "loop": 1_000, "supply": 13}],
            },
            {
                "execution_id": f"{content_hash}:2", "player_id": 2, "player": players[1],
                "actions": [{"name": "Factory", "loop": 2_000, "supply": 20}],
            },
        ],
    }


def test_imports_replays_into_a_self_contained_deduplicated_library(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    replay = source / "match.SC2Replay"
    replay.write_bytes(b"replay-one")
    (source / "ignore.txt").write_text("not a replay")

    def parser(path: Path) -> dict:
        return {
            "status": "success",
            "source_name": path.name,
            "content_sha256": "parser-value-is-not-trusted",
            "metadata": {"matchup": "TvZ", "release": "5.0.16"},
            "terran_execution": {"actions": []},
        }

    library = ReplayLibrary(tmp_path / "data", parser=parser)
    first = library.import_path(source, kind="reference")
    second = library.import_path(replay, kind="reference")

    assert first.imported == 1
    assert second.duplicates == 1
    stored = library.list_replays()[0]
    assert stored.kind == "reference"
    assert stored.status == "success"
    assert stored.managed_path.read_bytes() == b"replay-one"
    assert stored.managed_path.is_relative_to(tmp_path / "data")


def test_retains_useful_failure_records(tmp_path: Path) -> None:
    replay = tmp_path / "broken.SC2Replay"
    replay.write_bytes(b"broken")

    library = ReplayLibrary(
        tmp_path / "data",
        parser=lambda _path: {
            "status": "failed",
            "source_name": "broken.SC2Replay",
            "failure": {"stage": "parser", "message": "unsupported build"},
        },
    )
    result = library.import_path(replay, kind="player")

    assert result.failed == 1
    stored = library.list_replays()[0]
    assert stored.kind == "player"
    assert stored.failure["message"] == "unsupported build"


def test_reapplies_a_family_rename_as_player_intent(tmp_path: Path) -> None:
    library = ReplayLibrary(tmp_path / "data", parser=lambda _path: {})
    family = {
        "key": "stable-key", "name": "Automatic name", "matchup": "TvZ", "patch": "5.0.16",
        "confidence": "provisional", "member_count": 1, "members": [], "plan": [],
    }
    library.replace_families([family], analysis_version=1)
    library.save_correction("rename", "stable-key", {"name": "My build"})

    rebuild_reference_analysis(library, discovered=[family])

    assert library.get_family("stable-key")["name"] == "My build"
    assert library.list_corrections()[0]["status"] == "active"


def test_split_correction_distinguishes_two_executions_from_one_replay(
    tmp_path: Path,
) -> None:
    library = ReplayLibrary(tmp_path / "data", parser=lambda _path: {})
    members = [
        {"content_sha256": "same-replay", "execution_id": "same-replay:1"},
        {"content_sha256": "same-replay", "execution_id": "same-replay:2"},
    ]
    family = {
        "key": "stable-key", "name": "Mirror build", "matchup": "TvT", "patch": "5.0.16",
        "confidence": "developing", "member_count": 2, "members": members, "plan": [],
    }
    library.save_correction(
        "split", "stable-key", {"member_execution_id": ["same-replay:2"]},
    )

    rebuilt = rebuild_reference_analysis(library, discovered=[family])

    assert sorted(group["member_count"] for group in rebuilt) == [1, 1]
    assert {group["members"][0]["execution_id"] for group in rebuilt} == {
        "same-replay:1", "same-replay:2",
    }


def test_one_replay_exposes_each_terran_participant_as_a_reference_execution(
    tmp_path: Path,
) -> None:
    source = tmp_path / "mirror.SC2Replay"
    source.write_bytes(b"one replay binary")
    library = ReplayLibrary(tmp_path / "data", parser=lambda _path: participant_record())

    library.import_path(source, kind="reference")
    executions = library.list_executions(kind="reference")

    assert len(library.list_replays()) == 1
    assert [(item.player_id, item.player_name) for item in executions] == [
        (1, "Alpha"), (2, "Bravo")
    ]
    assert len({item.execution_id for item in executions}) == 2
    assert executions[0].record["execution"]["actions"][0]["name"] == "Barracks"


def test_player_selects_one_terran_execution_from_an_ambiguous_tvt_replay(
    tmp_path: Path,
) -> None:
    source = tmp_path / "practice.SC2Replay"
    source.write_bytes(b"personal mirror")
    library = ReplayLibrary(tmp_path / "data", parser=lambda _path: participant_record())
    imported = library.import_path(source, kind="player")
    candidates = library.list_executions(kind="player")

    assert library.get_player_execution(imported.content_sha256[0]) is None

    library.select_player_execution(imported.content_sha256[0], candidates[1].execution_id)

    selected = library.get_player_execution(imported.content_sha256[0])
    assert selected is not None
    assert selected.player_name == "Bravo"
    assert selected.execution_id == candidates[1].execution_id


def test_player_replay_auto_selects_its_only_terran_execution(tmp_path: Path) -> None:
    source = tmp_path / "practice-tvp.SC2Replay"
    source.write_bytes(b"personal tvp")
    record = participant_record()
    record["metadata"]["matchup"] = "TvP"
    record["players"][1]["actual_race"] = "Protoss"
    record["executions"][1]["player"] = record["players"][1]
    library = ReplayLibrary(tmp_path / "data", parser=lambda _path: deepcopy(record))

    imported = library.import_path(source, kind="player")

    selected = library.get_player_execution(imported.content_sha256[0])
    assert selected is not None
    assert selected.player_name == "Alpha"


def test_saved_analysis_keeps_its_participant_when_player_selection_changes(
    tmp_path: Path,
) -> None:
    source = tmp_path / "practice.SC2Replay"
    source.write_bytes(b"personal mirror")
    library = ReplayLibrary(tmp_path / "data", parser=lambda _path: participant_record())
    imported = library.import_path(source, kind="player")
    candidates = library.list_executions(kind="player")
    library.select_player_execution(imported.content_sha256[0], candidates[0].execution_id)

    analysis_id = library.save_analysis(
        imported.content_sha256[0], candidates[0].execution_id,
        "family", "normal", {"status": "ok"},
    )
    library.select_player_execution(imported.content_sha256[0], candidates[1].execution_id)

    analysis = library.get_analysis(analysis_id)
    assert analysis["execution_id"] == candidates[0].execution_id
    assert library.get_execution(analysis["execution_id"]).player_name == "Alpha"


def test_reextracts_outdated_managed_records_without_copying_the_binary_again(
    tmp_path: Path,
) -> None:
    source = tmp_path / "previously-unsupported.SC2Replay"
    source.write_bytes(b"one durable replay")
    parser_result = {
        "extraction_schema_version": 1,
        "status": "failed",
        "failure": {"stage": "matchup_validation", "message": "expected TvZ"},
    }

    def parser(_path: Path) -> dict:
        return deepcopy(parser_result)

    library = ReplayLibrary(tmp_path / "data", parser=parser)
    library.import_path(source, kind="reference")
    parser_result.clear()
    parser_result.update(participant_record())

    refreshed = library.reextract_outdated()

    assert refreshed.refreshed == 1
    assert refreshed.failed == 0
    assert len(list((tmp_path / "data" / "replays").rglob("*.SC2Replay"))) == 1
    assert library.list_replays()[0].status == "success"
    assert len(library.list_executions(kind="reference")) == 2


def test_reference_rebuild_consumes_terran_executions_not_whole_replays(
    tmp_path: Path,
) -> None:
    source = tmp_path / "reference.SC2Replay"
    source.write_bytes(b"terran versus zerg")
    record = participant_record()
    record["metadata"]["matchup"] = "TvZ"
    record["players"][1]["actual_race"] = "Zerg"
    record["executions"][1]["player"] = record["players"][1]
    record["executions"][0]["actions"] = [
        {"name": "SupplyDepot", "loop": 600, "supply": 10},
        {"name": "Barracks", "loop": 1_200, "supply": 13},
        {"name": "CommandCenter", "loop": 2_700, "supply": 17},
        {"name": "Factory", "loop": 3_500, "supply": 21},
    ]
    library = ReplayLibrary(tmp_path / "data", parser=lambda _path: deepcopy(record))
    library.import_path(source, kind="reference")

    families = rebuild_reference_analysis(library)

    assert len(families) == 1
    assert families[0]["member_count"] == 1
    assert families[0]["members"][0]["player"]["name"] == "Alpha"
    assert families[0]["members"][0]["execution_id"].endswith(":1")


def test_partition_rebuild_atomically_preserves_unaffected_families(tmp_path: Path) -> None:
    library = ReplayLibrary(tmp_path / "data", parser=lambda _path: {})
    tvz = {
        "key": "tvz-old", "name": "TvZ old", "matchup": "TvZ", "patch": "5.0.16",
        "confidence": "provisional", "member_count": 1,
    }
    tvp = {
        "key": "tvp-stays", "name": "TvP stays", "matchup": "TvP", "patch": "5.0.16",
        "confidence": "provisional", "member_count": 1,
    }
    library.replace_families([tvz, tvp], analysis_version=1)
    replacement = {**tvz, "key": "tvz-new", "name": "TvZ new"}

    library.replace_family_partitions(
        [replacement], partitions={("TvZ", "5.0.16")}, analysis_version=2
    )

    assert {family["key"] for family in library.list_families()} == {"tvz-new", "tvp-stays"}

    try:
        library.replace_family_partitions(
            [tvp], partitions={("TvZ", "5.0.16")}, analysis_version=3
        )
    except ValueError as error:
        assert "requested partitions" in str(error)
    else:
        raise AssertionError("a mismatched family must not be published")
    assert {family["key"] for family in library.list_families()} == {"tvz-new", "tvp-stays"}
