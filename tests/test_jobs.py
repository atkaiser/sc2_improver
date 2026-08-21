from __future__ import annotations

from pathlib import Path

from sc2_improver.jobs import ImportJobRunner
from sc2_improver.library import ReplayLibrary


def test_import_job_persists_progress_and_rebuilds_reference_results(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    (source / "one.SC2Replay").write_bytes(b"one")
    (source / "two.SC2Replay").write_bytes(b"two")

    def parser(path: Path) -> dict:
        player = {"id": 1, "name": "Pro", "actual_race": "Terran"}
        return {
            "extraction_schema_version": 2,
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
            "extraction_schema_version": 2, "status": "success",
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
