"""Watch StarCraft II replay folders for new Practice Replays."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from .library import ReplayLibrary
from .practice import analyze_selected_replay


class ReplayWatchStatus(StrEnum):
    CHOOSE_PARTICIPANT = "choose-participant"
    ANALYZED = "analyzed"
    FAILED = "failed"


class ReplayWatchMode(StrEnum):
    ONE_SHOT = "one-shot"
    CONTINUOUS = "continuous"


@dataclass
class ReplayWatchQueueEntry:
    source_name: str
    status: ReplayWatchStatus
    replay_sha256: str | None = None
    selection_url: str | None = None
    review_url: str | None = None
    message: str | None = None

    def as_dict(self) -> dict:
        result = {"source_name": self.source_name, "status": self.status.value}
        for field in ("replay_sha256", "selection_url", "review_url", "message"):
            value = getattr(self, field)
            if value is not None:
                result[field] = value
        return result


class ReplayWatch:
    """Detect and analyze completed replays created after the watch is armed."""

    def __init__(
        self,
        library: ReplayLibrary,
        *,
        replay_dirs: list[Path],
        family_key: str,
        difficulty: str,
        mode: str,
        poll_interval: float = 1.0,
    ) -> None:
        try:
            watch_mode = ReplayWatchMode(mode)
        except ValueError as error:
            raise ValueError("mode must be one-shot or continuous") from error
        self.library = library
        self.replay_dirs = [Path(path).expanduser().resolve() for path in replay_dirs]
        self.family_key = family_key
        self.difficulty = difficulty
        self.mode = watch_mode
        self.poll_interval = poll_interval
        self._active = False
        self._known_paths: set[Path] = set()
        self._pending: dict[Path, tuple[int, int]] = {}
        self._queue: list[ReplayWatchQueueEntry] = []
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self, *, background: bool = True) -> None:
        with self._lock:
            self._known_paths = set(self._replay_files())
            self._pending.clear()
            self._queue.clear()
            self._stop_event.clear()
            self._active = True
        if background:
            self._thread = threading.Thread(
                target=self._run,
                daemon=True,
                name=f"sc2-replay-watch-{self.library.root.name}",
            )
            self._thread.start()

    def stop(self) -> None:
        with self._lock:
            self._active = False
            self._stop_event.set()

    def poll(self) -> None:
        with self._lock:
            if not self._active:
                return
            stable: list[Path] = []
            for path in self._replay_files():
                if path in self._known_paths:
                    continue
                signature = self._signature(path)
                if self._pending.get(path) == signature:
                    stable.append(path)
                else:
                    self._pending[path] = signature
            stable.sort(key=lambda path: (path.stat().st_mtime_ns, str(path)))
            for path in stable:
                try:
                    result = self._analyze(path)
                except Exception as error:
                    result = self._failure(path, str(error) or type(error).__name__)
                self._queue.append(result)
                self._known_paths.add(path)
                self._pending.pop(path, None)
                if (
                    self.mode is ReplayWatchMode.ONE_SHOT
                    or result.status is ReplayWatchStatus.FAILED
                ):
                    self._active = False
                    self._stop_event.set()
                    break

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "active": self._active,
                "mode": self.mode.value,
                "family_key": self.family_key,
                "difficulty": self.difficulty,
                "replay_dir_count": len(self.replay_dirs),
                "queue": [item.as_dict() for item in self._queue],
            }

    def complete_participant_selection(self, replay_sha256: str, review_url: str) -> None:
        with self._lock:
            item = self._queued_replay(replay_sha256)
            if item and item.status is ReplayWatchStatus.CHOOSE_PARTICIPANT:
                item.status = ReplayWatchStatus.ANALYZED
                item.review_url = review_url
                item.selection_url = None

    def fail_participant_selection(self, replay_sha256: str, message: str) -> None:
        with self._lock:
            item = self._queued_replay(replay_sha256)
            if item and item.status is ReplayWatchStatus.CHOOSE_PARTICIPANT:
                item.status = ReplayWatchStatus.FAILED
                item.message = message
                item.selection_url = None
                self._active = False
                self._stop_event.set()

    def _queued_replay(self, replay_sha256: str) -> ReplayWatchQueueEntry | None:
        return next(
            (item for item in self._queue if item.replay_sha256 == replay_sha256),
            None,
        )

    def _run(self) -> None:
        while not self._stop_event.wait(self.poll_interval):
            self.poll()

    def _replay_files(self) -> list[Path]:
        return sorted(
            path.resolve()
            for replay_dir in self.replay_dirs
            if replay_dir.is_dir()
            for path in replay_dir.rglob("*")
            if path.is_file() and path.suffix.casefold() == ".sc2replay"
        )

    @staticmethod
    def _signature(path: Path) -> tuple[int, int]:
        stat = path.stat()
        return stat.st_size, stat.st_mtime_ns

    def _analyze(self, path: Path) -> ReplayWatchQueueEntry:
        family = self.library.get_family(self.family_key)
        if family is None:
            return self._failure(path, "The selected Build Family no longer exists.")
        imported = self.library.import_path(path, kind="player")
        replay = (
            self.library.get_replay(imported.content_sha256[0])
            if imported.content_sha256 else None
        )
        if replay is None or replay.status != "success":
            message = (replay.failure or {}).get("message") if replay else None
            return self._failure(path, message or "The replay could not be parsed.")
        selected = self.library.get_player_execution(replay.content_sha256)
        if selected is None:
            return ReplayWatchQueueEntry(
                source_name=path.name,
                status=ReplayWatchStatus.CHOOSE_PARTICIPANT,
                replay_sha256=replay.content_sha256,
                selection_url=f"/practice/?watch_replay={replay.content_sha256}",
            )
        analysis = analyze_selected_replay(
            self.library,
            replay_sha256=replay.content_sha256,
            family_key=family["key"],
            difficulty=self.difficulty,
        )
        return ReplayWatchQueueEntry(
            source_name=path.name,
            status=ReplayWatchStatus.ANALYZED,
            replay_sha256=replay.content_sha256,
            review_url=analysis.review_url,
        )

    @staticmethod
    def _failure(path: Path, message: str) -> ReplayWatchQueueEntry:
        return ReplayWatchQueueEntry(
            source_name=path.name,
            status=ReplayWatchStatus.FAILED,
            message=message,
        )


class ReplayWatchAlreadyActive(RuntimeError):
    pass


class ReplayWatchRegistry:
    """Keep the single active or most recent Replay Watch for each data root."""

    def __init__(self) -> None:
        self._guard = threading.Lock()
        self._watches: dict[Path, ReplayWatch] = {}

    def start(
        self,
        library: ReplayLibrary,
        *,
        replay_dirs: list[Path],
        family_key: str,
        difficulty: str,
        mode: str,
        poll_interval: float = 1.0,
    ) -> ReplayWatch:
        with self._guard:
            current = self._watches.get(library.root)
            if current and current.snapshot()["active"]:
                raise ReplayWatchAlreadyActive("A Replay Watch is already active.")
            watch = ReplayWatch(
                library,
                replay_dirs=replay_dirs,
                family_key=family_key,
                difficulty=difficulty,
                mode=mode,
                poll_interval=poll_interval,
            )
            self._watches[library.root] = watch
            watch.start()
            return watch

    def get(self, data_root: str | Path) -> ReplayWatch | None:
        root = Path(data_root).expanduser().resolve()
        with self._guard:
            return self._watches.get(root)

    def stop(self, data_root: str | Path) -> None:
        watch = self.get(data_root)
        if watch:
            watch.stop()


def standard_replay_dirs(home: str | Path | None = None) -> list[Path]:
    """Find every standard StarCraft II Multiplayer replay directory."""
    home_path = Path(home).expanduser() if home is not None else Path.home()
    account_roots = [
        home_path / "Library/Application Support/Blizzard/StarCraft II/Accounts",
        home_path / "Documents/StarCraft II/Accounts",
    ]
    return sorted({
        path.resolve()
        for root in account_roots
        if root.is_dir()
        for path in root.rglob("Multiplayer")
        if path.is_dir() and path.parent.name == "Replays"
    })


replay_watch_registry = ReplayWatchRegistry()
