"""Portable on-disk Replay Library.

Replay bytes remain ordinary files while searchable, replaceable analysis state
lives in one SQLite database beneath the same data root.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .replay_adapter import extract_replay


@dataclass(frozen=True)
class ImportResult:
    imported: int = 0
    duplicates: int = 0
    failed: int = 0
    content_sha256: tuple[str, ...] = ()


@dataclass(frozen=True)
class StoredReplay:
    content_sha256: str
    source_name: str
    kind: str
    status: str
    managed_path: Path
    record: dict
    failure: dict


class ReplayLibrary:
    """Own replay files and current structured analysis beneath one root."""

    def __init__(
        self,
        data_root: str | Path,
        *,
        parser: Callable[[Path], dict] = extract_replay,
    ) -> None:
        self.root = Path(data_root).expanduser().resolve()
        self.replays_dir = self.root / "replays"
        self.database_path = self.root / "library.sqlite3"
        self.parser = parser
        self.replays_dir.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path)
        connection.row_factory = sqlite3.Row
        return connection

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS replay_records (
                    content_sha256 TEXT PRIMARY KEY,
                    source_name TEXT NOT NULL,
                    kind TEXT NOT NULL CHECK(kind IN ('reference', 'player')),
                    status TEXT NOT NULL,
                    managed_path TEXT NOT NULL,
                    matchup TEXT,
                    patch TEXT,
                    record_json TEXT NOT NULL,
                    failure_json TEXT NOT NULL DEFAULT '{}',
                    imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS build_families (
                    family_key TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    matchup TEXT NOT NULL,
                    patch TEXT NOT NULL,
                    confidence TEXT NOT NULL,
                    member_count INTEGER NOT NULL,
                    family_json TEXT NOT NULL,
                    analysis_version INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS practice_analyses (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    replay_sha256 TEXT NOT NULL,
                    family_key TEXT NOT NULL,
                    difficulty TEXT NOT NULL,
                    result_json TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS player_corrections (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    kind TEXT NOT NULL,
                    target_key TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'active'
                );
                CREATE TABLE IF NOT EXISTS analysis_jobs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    kind TEXT NOT NULL,
                    status TEXT NOT NULL,
                    progress INTEGER NOT NULL DEFAULT 0,
                    total INTEGER NOT NULL DEFAULT 0,
                    message TEXT NOT NULL DEFAULT '',
                    error TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    finished_at TEXT
                );
                """
            )

    @staticmethod
    def _sha256(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for block in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(block)
        return digest.hexdigest()

    def import_path(self, source: str | Path, *, kind: str) -> ImportResult:
        if kind not in {"reference", "player"}:
            raise ValueError("kind must be reference or player")
        path = Path(source).expanduser()
        candidates = (
            sorted(path.rglob("*.SC2Replay")) if path.is_dir()
            else [path] if path.suffix.casefold() == ".sc2replay" else []
        )
        imported = duplicates = failed = 0
        content_hashes: list[str] = []
        for candidate in candidates:
            content_hash = self._sha256(candidate)
            content_hashes.append(content_hash)
            with self._connect() as connection:
                if connection.execute(
                    "SELECT 1 FROM replay_records WHERE content_sha256 = ?", (content_hash,)
                ).fetchone():
                    duplicates += 1
                    continue
            managed = self.replays_dir / content_hash[:2] / f"{content_hash}.SC2Replay"
            managed.parent.mkdir(parents=True, exist_ok=True)
            if not managed.exists():
                shutil.copy2(candidate, managed)
            record = self.parser(managed)
            record["content_sha256"] = content_hash
            record["source_name"] = candidate.name
            status = record.get("status", "failed")
            metadata = record.get("metadata") or {}
            failure = record.get("failure") or {}
            with self._connect() as connection:
                connection.execute(
                    """INSERT INTO replay_records
                    (content_sha256, source_name, kind, status, managed_path, matchup, patch,
                     record_json, failure_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        content_hash, candidate.name, kind, status,
                        str(managed.relative_to(self.root)), metadata.get("matchup"),
                        metadata.get("release"), json.dumps(record), json.dumps(failure),
                    ),
                )
            imported += 1
            failed += status != "success"
        return ImportResult(
            imported=imported, duplicates=duplicates, failed=failed,
            content_sha256=tuple(content_hashes),
        )

    def list_replays(self, *, kind: str | None = None) -> list[StoredReplay]:
        query = "SELECT * FROM replay_records"
        parameters: tuple[str, ...] = ()
        if kind:
            query += " WHERE kind = ?"
            parameters = (kind,)
        query += " ORDER BY imported_at DESC, source_name"
        with self._connect() as connection:
            rows = connection.execute(query, parameters).fetchall()
        return [
            StoredReplay(
                content_sha256=row["content_sha256"], source_name=row["source_name"],
                kind=row["kind"], status=row["status"],
                managed_path=self.root / row["managed_path"],
                record=json.loads(row["record_json"]), failure=json.loads(row["failure_json"]),
            )
            for row in rows
        ]

    def get_replay(self, content_sha256: str) -> StoredReplay | None:
        return next((item for item in self.list_replays() if item.content_sha256 == content_sha256), None)

    def replace_families(self, families: list[dict], *, analysis_version: int) -> None:
        """Atomically publish one successful generation of derived results."""
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute("DELETE FROM build_families")
            connection.executemany(
                """INSERT INTO build_families
                (family_key, name, matchup, patch, confidence, member_count, family_json, analysis_version)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                [
                    (
                        family["key"], family["name"], family["matchup"], family["patch"],
                        family["confidence"], family["member_count"], json.dumps(family), analysis_version,
                    )
                    for family in families
                ],
            )

    def list_families(self) -> list[dict]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT family_json FROM build_families ORDER BY member_count DESC, name"
            ).fetchall()
        return [json.loads(row["family_json"]) for row in rows]

    def get_family(self, key: str) -> dict | None:
        return next((family for family in self.list_families() if family["key"] == key), None)

    def save_analysis(self, replay_sha256: str, family_key: str, difficulty: str, result: dict) -> int:
        with self._connect() as connection:
            cursor = connection.execute(
                """INSERT INTO practice_analyses
                (replay_sha256, family_key, difficulty, result_json) VALUES (?, ?, ?, ?)""",
                (replay_sha256, family_key, difficulty, json.dumps(result)),
            )
            return int(cursor.lastrowid)

    def get_analysis(self, analysis_id: int) -> dict | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM practice_analyses WHERE id = ?", (analysis_id,)
            ).fetchone()
        if not row:
            return None
        return {**dict(row), "result": json.loads(row["result_json"])}

    def update_analysis(self, analysis_id: int, result: dict) -> None:
        with self._connect() as connection:
            connection.execute(
                "UPDATE practice_analyses SET result_json = ? WHERE id = ?",
                (json.dumps(result), analysis_id),
            )

    def save_correction(self, kind: str, target_key: str, payload: dict) -> int:
        if kind not in {"rename", "merge", "split"}:
            raise ValueError("unknown correction kind")
        with self._connect() as connection:
            cursor = connection.execute(
                """INSERT INTO player_corrections (kind, target_key, payload_json)
                VALUES (?, ?, ?)""",
                (kind, target_key, json.dumps(payload)),
            )
            return int(cursor.lastrowid)

    def list_corrections(self) -> list[dict]:
        with self._connect() as connection:
            rows = connection.execute("SELECT * FROM player_corrections ORDER BY id").fetchall()
        return [{**dict(row), "payload": json.loads(row["payload_json"])} for row in rows]

    def set_correction_status(self, correction_id: int, status: str) -> None:
        with self._connect() as connection:
            connection.execute(
                "UPDATE player_corrections SET status = ? WHERE id = ?", (status, correction_id)
            )

    def create_job(self, kind: str, *, total: int) -> int:
        with self._connect() as connection:
            cursor = connection.execute(
                "INSERT INTO analysis_jobs (kind, status, total) VALUES (?, 'queued', ?)",
                (kind, total),
            )
            return int(cursor.lastrowid)

    def update_job(
        self,
        job_id: int,
        *,
        status: str | None = None,
        progress: int | None = None,
        message: str | None = None,
        error: str | None = None,
    ) -> None:
        values: dict[str, object] = {}
        if status is not None:
            values["status"] = status
        if progress is not None:
            values["progress"] = progress
        if message is not None:
            values["message"] = message
        if error is not None:
            values["error"] = error
        if status in {"completed", "failed"}:
            values["finished_at"] = "CURRENT_TIMESTAMP"
        assignments = []
        parameters: list[object] = []
        for field, value in values.items():
            if field == "finished_at":
                assignments.append("finished_at = CURRENT_TIMESTAMP")
            else:
                assignments.append(f"{field} = ?")
                parameters.append(value)
        if not assignments:
            return
        parameters.append(job_id)
        with self._connect() as connection:
            connection.execute(
                f"UPDATE analysis_jobs SET {', '.join(assignments)} WHERE id = ?", parameters
            )

    def get_job(self, job_id: int) -> dict | None:
        with self._connect() as connection:
            row = connection.execute("SELECT * FROM analysis_jobs WHERE id = ?", (job_id,)).fetchone()
        return dict(row) if row else None

    def fail_stale_jobs(self) -> None:
        with self._connect() as connection:
            connection.execute(
                """UPDATE analysis_jobs SET status = 'failed',
                error = 'The local server stopped before this job completed.',
                finished_at = CURRENT_TIMESTAMP WHERE status IN ('queued', 'running')"""
            )
