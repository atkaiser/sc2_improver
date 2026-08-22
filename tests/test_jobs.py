from __future__ import annotations

from pathlib import Path

from sc2_improver.jobs import ImportJobRunner
from sc2_improver.library import ReplayLibrary
from sc2_improver.replay_adapter import EXTRACTION_SCHEMA_VERSION


def test_import_job_persists_progress_and_rebuilds_reference_results(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    (source / "one.SC2Replay").write_bytes(b"one")
    (source / "two.SC2Replay").write_bytes(b"two")

    def parser(path: Path) -> dict:
        player = {"id": 1, "name": "Pro", "actual_race": "Terran"}
        return {
            "extraction_schema_version": EXTRACTION_SCHEMA_VERSION,
            "status": "success", "source_name": path.name,
            "metadata": {"matchup": "TvZ", "release": "5.0.16"},
            "players": [player],
            "executions": [{"player_id": 1, "player": player, "actions": []}],
        }

    library = ReplayLibrary(tmp_path / "data", parser=parser)
    job_id = ImportJobRunner(library).start(source, kind="reference", background=False)
    job = library.get_job(job_id)

    assert job["status"] == "completed"
    assert job["progress"] == 2
    assert job["total"] == 2
    assert len(library.list_families()) == 1


def test_reference_import_job_reextracts_outdated_managed_replays(tmp_path: Path) -> None:
    replay_path = tmp_path / "old.SC2Replay"
    replay_path.write_bytes(b"old")
    calls = 0

    def parser(_path: Path) -> dict:
        nonlocal calls
        calls += 1
        if calls == 1:
            return {
                "extraction_schema_version": 1, "status": "failed",
                "failure": {"stage": "matchup", "message": "unsupported"},
            }
        player = {"id": 1, "name": "Pro", "actual_race": "Terran"}
        return {
            "extraction_schema_version": EXTRACTION_SCHEMA_VERSION, "status": "success",
            "metadata": {"matchup": "TvP", "release": "5.0.16"},
            "players": [player],
            "executions": [{"player_id": 1, "player": player, "actions": []}],
        }

    library = ReplayLibrary(tmp_path / "data", parser=parser)
    imported = library.import_path(replay_path, kind="reference")

    job_id = ImportJobRunner(library).start(replay_path, kind="reference", background=False)

    assert library.get_job(job_id)["status"] == "completed"
    assert library.get_replay(imported.content_sha256[0]).status == "success"
    assert len(library.list_executions(kind="reference")) == 1


def test_reference_import_rebuilds_only_the_affected_partition(tmp_path: Path) -> None:
    replay_path = tmp_path / "new-tvz.SC2Replay"
    replay_path.write_bytes(b"new tvz")
    player = {"id": 1, "name": "Pro", "actual_race": "Terran"}
    library = ReplayLibrary(tmp_path / "data", parser=lambda _path: {
        "extraction_schema_version": EXTRACTION_SCHEMA_VERSION, "status": "success",
        "metadata": {"matchup": "TvZ", "release": "5.0.16"},
        "players": [player],
        "executions": [{"player_id": 1, "player": player, "actions": []}],
    })
    library.replace_families([{
        "key": "tvp-existing", "name": "Existing TvP", "matchup": "TvP",
        "patch": "5.0.16", "confidence": "provisional", "member_count": 1,
    }], analysis_version=1)

    ImportJobRunner(library).start(replay_path, kind="reference", background=False)

    assert {family["matchup"] for family in library.list_families()} == {"TvZ", "TvP"}


def test_player_import_rebuilds_reference_partitions_refreshed_in_the_same_job(
    tmp_path: Path,
) -> None:
    reference_path = tmp_path / "old-reference.SC2Replay"
    player_path = tmp_path / "player.SC2Replay"
    reference_path.write_bytes(b"old reference")
    player_path.write_bytes(b"player")
    player = {"id": 1, "name": "Terran", "actual_race": "Terran"}
    calls = 0

    def parser(_path: Path) -> dict:
        nonlocal calls
        calls += 1
        version = 1 if calls == 1 else EXTRACTION_SCHEMA_VERSION
        return {
            "extraction_schema_version": version, "status": "success",
            "metadata": {"matchup": "TvZ", "release": "5.0.16"},
            "players": [player],
            "executions": [{"player_id": 1, "player": player, "actions": []}],
        }

    library = ReplayLibrary(tmp_path / "data", parser=parser)
    library.import_path(reference_path, kind="reference")
    library.replace_families([{
        "key": "stale", "name": "Stale", "matchup": "TvZ", "patch": "5.0.16",
        "confidence": "provisional", "member_count": 1,
    }], analysis_version=1)

    ImportJobRunner(library).start(player_path, kind="player", background=False)

    assert library.get_family("stale") is None
    assert len(library.list_families()) == 1
