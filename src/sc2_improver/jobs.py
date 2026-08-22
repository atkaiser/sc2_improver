"""Persisted in-process jobs for slow local replay parsing."""

from __future__ import annotations

import threading
from pathlib import Path

from .library import ReplayLibrary
from .workflow import rebuild_reference_analysis


class JobAlreadyRunning(RuntimeError):
    pass


class ImportJobRunner:
    _guard = threading.Lock()
    _active_roots: set[Path] = set()

    def __init__(self, library: ReplayLibrary) -> None:
        self.library = library

    def start(self, source: str | Path, *, kind: str, background: bool = True) -> int:
        path = Path(source).expanduser()
        candidates = (
            sorted(path.rglob("*.SC2Replay")) if path.is_dir()
            else [path] if path.suffix.casefold() == ".sc2replay" else []
        )
        with self._guard:
            if self.library.root in self._active_roots:
                raise JobAlreadyRunning("another replay import is already running")
            self._active_roots.add(self.library.root)
        job_id = self.library.create_job(f"import-{kind}", total=len(candidates))
        if background:
            threading.Thread(
                target=self._run, args=(job_id, candidates, kind), daemon=True,
                name=f"sc2-import-{job_id}",
            ).start()
        else:
            self._run(job_id, candidates, kind)
        return job_id

    def _run(self, job_id: int, candidates: list[Path], kind: str) -> None:
        imported = duplicates = failed = 0
        affected_partitions: set[tuple[str, str]] = set()
        try:
            self.library.update_job(job_id, status="running", message="Parsing replay files")
            for index, candidate in enumerate(candidates, 1):
                result = self.library.import_path(candidate, kind=kind)
                imported += result.imported
                duplicates += result.duplicates
                failed += result.failed
                if kind == "reference":
                    for content_hash in result.content_sha256:
                        replay = self.library.get_replay(content_hash)
                        metadata = replay.record.get("metadata", {}) if replay else {}
                        if replay and replay.status == "success" and metadata.get("matchup") and metadata.get("release"):
                            affected_partitions.add((metadata["matchup"], metadata["release"]))
                self.library.update_job(
                    job_id, progress=index,
                    message=f"Parsed {index}/{len(candidates)} · {candidate.name}",
                )
            self.library.update_job(job_id, message="Refreshing outdated replay analysis")
            refresh = self.library.reextract_outdated()
            failed += refresh.failed
            affected_partitions.update(refresh.partitions)
            if affected_partitions:
                self.library.update_job(job_id, message="Discovering Build Families")
                rebuild_reference_analysis(
                    self.library, partitions=affected_partitions
                )
            self.library.update_job(
                job_id, status="completed",
                message=(
                    f"Imported {imported}; {duplicates} duplicate; "
                    f"{refresh.refreshed} refreshed; {failed} failed."
                ),
            )
        except Exception as error:
            self.library.update_job(job_id, status="failed", error=f"{type(error).__name__}: {error}")
        finally:
            with self._guard:
                self._active_roots.discard(self.library.root)
