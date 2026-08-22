"""Portable on-disk Replay Library.

Replay bytes remain ordinary files while searchable, replaceable analysis state
lives in one SQLite database beneath the same data root.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator

from .replay_adapter import EXTRACTION_SCHEMA_VERSION, extract_replay


@dataclass(frozen=True)
class ImportResult:
    imported: int = 0
    duplicates: int = 0
    failed: int = 0
    content_sha256: tuple[str, ...] = ()


@dataclass(frozen=True)
class RefreshResult:
    refreshed: int = 0
    failed: int = 0
    partitions: frozenset[tuple[str, str]] = frozenset()


@dataclass(frozen=True)
class StoredReplay:
    content_sha256: str
    source_name: str
    kind: str
    status: str
    managed_path: Path
    record: dict
    failure: dict
    selected_execution_id: str | None


@dataclass(frozen=True)
class StoredExecution:
    execution_id: str
    replay_sha256: str
    source_name: str
    kind: str
    player_id: int
    player_name: str
    matchup: str
    patch: str
    record: dict


@dataclass(frozen=True)
class FamilyReplay:
    content_sha256: str
    source_name: str
    managed_path: Path | None
    player_names: tuple[str, ...]
    map_name: str
    played_at: str
    representative: bool
    available: bool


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

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.database_path)
        connection.row_factory = sqlite3.Row
        try:
            with connection:
                yield connection
        finally:
            connection.close()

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
                    selected_execution_id TEXT,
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
                    execution_id TEXT,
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
            columns = {
                row["name"] for row in connection.execute("PRAGMA table_info(replay_records)")
            }
            if "selected_execution_id" not in columns:
                connection.execute(
                    "ALTER TABLE replay_records ADD COLUMN selected_execution_id TEXT"
                )
            analysis_columns = {
                row["name"] for row in connection.execute("PRAGMA table_info(practice_analyses)")
            }
            if "execution_id" not in analysis_columns:
                connection.execute("ALTER TABLE practice_analyses ADD COLUMN execution_id TEXT")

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
            for execution in record.get("executions", []):
                execution["execution_id"] = f"{content_hash}:{execution['player_id']}"
            status = record.get("status", "failed")
            metadata = record.get("metadata") or {}
            failure = record.get("failure") or {}
            terran_executions = [
                execution for execution in record.get("executions", [])
                if (execution.get("player") or {}).get("actual_race") == "Terran"
            ]
            selected_execution_id = (
                terran_executions[0]["execution_id"]
                if kind == "player" and len(terran_executions) == 1 else None
            )
            with self._connect() as connection:
                connection.execute(
                    """INSERT INTO replay_records
                    (content_sha256, source_name, kind, status, managed_path, matchup, patch,
                     record_json, failure_json, selected_execution_id)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        content_hash, candidate.name, kind, status,
                        str(managed.relative_to(self.root)), metadata.get("matchup"),
                        metadata.get("release"), json.dumps(record), json.dumps(failure),
                        selected_execution_id,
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
                selected_execution_id=row["selected_execution_id"],
            )
            for row in rows
        ]

    def get_replay(self, content_sha256: str) -> StoredReplay | None:
        return next((item for item in self.list_replays() if item.content_sha256 == content_sha256), None)

    def list_executions(
        self, *, kind: str | None = None, race: str | None = "Terran"
    ) -> list[StoredExecution]:
        """Return participant Build Executions without exposing storage layout."""
        result = []
        for replay in self.list_replays(kind=kind):
            if replay.status != "success":
                continue
            metadata = replay.record.get("metadata") or {}
            for execution in replay.record.get("executions", []):
                player = execution.get("player") or {}
                if race is not None and player.get("actual_race") != race:
                    continue
                execution_id = execution.get("execution_id") or (
                    f"{replay.content_sha256}:{execution['player_id']}"
                )
                analysis_record = {
                    "status": "success",
                    "source_name": replay.source_name,
                    "content_sha256": replay.content_sha256,
                    "execution_id": execution_id,
                    "metadata": metadata,
                    "players": replay.record.get("players", []),
                    "player": player,
                    "execution": execution,
                    "warnings": replay.record.get("warnings", []),
                }
                result.append(
                    StoredExecution(
                        execution_id=execution_id,
                        replay_sha256=replay.content_sha256,
                        source_name=replay.source_name,
                        kind=replay.kind,
                        player_id=execution["player_id"],
                        player_name=player.get("name", "Unknown"),
                        matchup=metadata.get("matchup", ""),
                        patch=metadata.get("release", ""),
                        record=analysis_record,
                    )
                )
        return sorted(result, key=lambda item: (item.source_name.casefold(), item.player_id))

    def select_player_execution(self, replay_sha256: str, execution_id: str) -> None:
        replay = self.get_replay(replay_sha256)
        if not replay or replay.kind != "player":
            raise ValueError("Player replay was not found")
        candidates = [
            item for item in self.list_executions(kind="player")
            if item.replay_sha256 == replay_sha256
        ]
        if not any(item.execution_id == execution_id for item in candidates):
            raise ValueError("execution must be a Terran participant in this Player replay")
        with self._connect() as connection:
            connection.execute(
                "UPDATE replay_records SET selected_execution_id = ? WHERE content_sha256 = ?",
                (execution_id, replay_sha256),
            )

    def get_player_execution(self, replay_sha256: str) -> StoredExecution | None:
        replay = self.get_replay(replay_sha256)
        if not replay or not replay.selected_execution_id:
            return None
        return next(
            (
                item for item in self.list_executions(kind="player")
                if item.execution_id == replay.selected_execution_id
            ),
            None,
        )

    def get_execution(self, execution_id: str) -> StoredExecution | None:
        return next(
            (item for item in self.list_executions(race=None) if item.execution_id == execution_id),
            None,
        )

    def reextract_outdated(self) -> RefreshResult:
        """Reparse old managed records in place without duplicating replay bytes."""
        refreshed = failed = 0
        partitions: set[tuple[str, str]] = set()
        for replay in self.list_replays():
            version = replay.record.get("extraction_schema_version", 0)
            if version >= EXTRACTION_SCHEMA_VERSION:
                continue
            old_metadata = replay.record.get("metadata") or {}
            if replay.kind == "reference" and old_metadata.get("matchup") and old_metadata.get("release"):
                partitions.add((old_metadata["matchup"], old_metadata["release"]))
            record = self.parser(replay.managed_path)
            record["content_sha256"] = replay.content_sha256
            record["source_name"] = replay.source_name
            for execution in record.get("executions", []):
                execution["execution_id"] = (
                    f"{replay.content_sha256}:{execution['player_id']}"
                )
            status = record.get("status", "failed")
            metadata = record.get("metadata") or {}
            if replay.kind == "reference" and metadata.get("matchup") and metadata.get("release"):
                partitions.add((metadata["matchup"], metadata["release"]))
            failure = record.get("failure") or {}
            terran_ids = [
                execution["execution_id"] for execution in record.get("executions", [])
                if (execution.get("player") or {}).get("actual_race") == "Terran"
            ]
            selected = replay.selected_execution_id if replay.selected_execution_id in terran_ids else None
            if replay.kind == "player" and selected is None and len(terran_ids) == 1:
                selected = terran_ids[0]
            with self._connect() as connection:
                connection.execute(
                    """UPDATE replay_records SET status = ?, matchup = ?, patch = ?,
                    record_json = ?, failure_json = ?, selected_execution_id = ?
                    WHERE content_sha256 = ?""",
                    (
                        status, metadata.get("matchup"), metadata.get("release"),
                        json.dumps(record), json.dumps(failure), selected,
                        replay.content_sha256,
                    ),
                )
            refreshed += 1
            failed += status != "success"
        return RefreshResult(
            refreshed=refreshed, failed=failed, partitions=frozenset(partitions)
        )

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

    def replace_family_partitions(
        self,
        families: list[dict],
        *,
        partitions: set[tuple[str, str]],
        analysis_version: int,
    ) -> None:
        """Atomically replace only the requested Matchup/patch results."""
        requested = set(partitions)
        if any((family["matchup"], family["patch"]) not in requested for family in families):
            raise ValueError("all families must belong to the requested partitions")
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.executemany(
                "DELETE FROM build_families WHERE matchup = ? AND patch = ?",
                sorted(requested),
            )
            connection.executemany(
                """INSERT INTO build_families
                (family_key, name, matchup, patch, confidence, member_count, family_json, analysis_version)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                [
                    (
                        family["key"], family["name"], family["matchup"], family["patch"],
                        family["confidence"], family["member_count"], json.dumps(family),
                        analysis_version,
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

    def list_family_replays(self, key: str) -> list[FamilyReplay]:
        """Return each distinct replay that contributed to a Build Family."""
        family = self.get_family(key)
        if not family:
            return []
        representative_sha = (family.get("representative") or {}).get("content_sha256")
        grouped: dict[str, list[dict]] = {}
        for member in family.get("members", []):
            content_sha256 = member.get("content_sha256")
            if content_sha256:
                grouped.setdefault(content_sha256, []).append(member)
        result = []
        for content_sha256, members in grouped.items():
            replay = self.get_replay(content_sha256)
            metadata = (replay.record.get("metadata") if replay else None) or (
                members[0].get("metadata") or {}
            )
            player_names = tuple(sorted({
                (member.get("player") or {}).get("name", "Unknown") for member in members
            }))
            managed_path = replay.managed_path if replay else None
            result.append(FamilyReplay(
                content_sha256=content_sha256,
                source_name=replay.source_name if replay else members[0].get("source_name", "Replay"),
                managed_path=managed_path,
                player_names=player_names,
                map_name=metadata.get("map") or "Unknown map",
                played_at=metadata.get("played_at") or "Unknown date",
                representative=content_sha256 == representative_sha,
                available=bool(managed_path and managed_path.is_file()),
            ))
        return sorted(
            result,
            key=lambda item: (
                not item.representative,
                item.played_at,
                item.source_name.casefold(),
            ),
        )

    def save_analysis(
        self, replay_sha256: str, execution_id: str, family_key: str,
        difficulty: str, result: dict,
    ) -> int:
        with self._connect() as connection:
            cursor = connection.execute(
                """INSERT INTO practice_analyses
                (replay_sha256, execution_id, family_key, difficulty, result_json)
                VALUES (?, ?, ?, ?, ?)""",
                (replay_sha256, execution_id, family_key, difficulty, json.dumps(result)),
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
