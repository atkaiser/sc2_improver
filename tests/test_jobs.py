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
        return {
            "status": "success", "source_name": path.name,
            "metadata": {"matchup": "TvZ", "release": "5.0.16"},
            "terran_execution": {"actions": []},
        }

    library = ReplayLibrary(tmp_path / "data", parser=parser)
    job_id = ImportJobRunner(library).start(source, kind="reference", background=False)
    job = library.get_job(job_id)

    assert job["status"] == "completed"
    assert job["progress"] == 2
    assert job["total"] == 2
    assert len(library.list_families()) == 1
