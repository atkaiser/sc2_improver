from __future__ import annotations

import os
from pathlib import Path

from sc2_improver.library import ReplayLibrary
from sc2_improver.replay_adapter import EXTRACTION_SCHEMA_VERSION
from sc2_improver.watch import ReplayWatch, standard_replay_dirs
from tests.support import terran_replay_record, watch_family


def test_one_shot_watch_ignores_existing_files_and_analyzes_the_next_stable_replay(
    tmp_path: Path,
) -> None:
    replay_dir = tmp_path / "Replays" / "Multiplayer"
    replay_dir.mkdir(parents=True)
    (replay_dir / "existing.SC2Replay").write_bytes(b"existing")
    library = ReplayLibrary(tmp_path / "data", parser=lambda _path: terran_replay_record())
    library.replace_families([watch_family(key="tvz-family")], analysis_version=1)
    watch = ReplayWatch(
        library,
        replay_dirs=[replay_dir],
        family_key="tvz-family",
        difficulty="normal",
        mode="one-shot",
    )

    watch.start(background=False)
    (replay_dir / "next.SC2Replay").write_bytes(b"next")
    watch.poll()

    assert watch.snapshot()["queue"] == []
    assert watch.snapshot()["active"] is True

    watch.poll()

    state = watch.snapshot()
    assert state["active"] is False
    assert [(item["source_name"], item["status"]) for item in state["queue"]] == [
        ("next.SC2Replay", "analyzed")
    ]
    assert state["queue"][0]["review_url"].startswith("/review/")
    assert [item.source_name for item in library.list_replays()] == ["next.SC2Replay"]


def test_continuous_watch_stops_immediately_when_an_oldest_first_replay_fails(
    tmp_path: Path,
) -> None:
    replay_dir = tmp_path / "Replays" / "Multiplayer"
    replay_dir.mkdir(parents=True)

    def parser(path: Path) -> dict:
        if path.read_bytes() == b"broken":
            return {
                "extraction_schema_version": EXTRACTION_SCHEMA_VERSION,
                "status": "failed",
                "failure": {"stage": "parser", "message": "broken replay"},
            }
        return terran_replay_record()

    library = ReplayLibrary(tmp_path / "data", parser=parser)
    library.replace_families([watch_family(key="tvz-family")], analysis_version=1)
    watch = ReplayWatch(
        library,
        replay_dirs=[replay_dir],
        family_key="tvz-family",
        difficulty="normal",
        mode="continuous",
    )
    watch.start(background=False)
    files = [
        replay_dir / "first.SC2Replay",
        replay_dir / "second.SC2Replay",
        replay_dir / "third.SC2Replay",
    ]
    for index, (path, contents) in enumerate(
        zip(files, (b"good", b"broken", b"also good"), strict=True), start=1
    ):
        path.write_bytes(contents)
        os.utime(path, ns=(index, index))

    watch.poll()
    watch.poll()

    state = watch.snapshot()
    assert state["active"] is False
    assert [(item["source_name"], item["status"]) for item in state["queue"]] == [
        ("first.SC2Replay", "analyzed"),
        ("second.SC2Replay", "failed"),
    ]
    assert state["queue"][1]["message"] == "broken replay"


def test_unexpected_replay_error_is_visible_and_stops_the_watch(tmp_path: Path) -> None:
    replay_dir = tmp_path / "Replays" / "Multiplayer"
    replay_dir.mkdir(parents=True)

    def broken_parser(_path: Path) -> dict:
        raise RuntimeError("unexpected parser failure")

    library = ReplayLibrary(tmp_path / "data", parser=broken_parser)
    library.replace_families([watch_family(key="tvz-family")], analysis_version=1)
    watch = ReplayWatch(
        library,
        replay_dirs=[replay_dir],
        family_key="tvz-family",
        difficulty="normal",
        mode="continuous",
    )
    watch.start(background=False)
    (replay_dir / "broken.SC2Replay").write_bytes(b"broken")

    watch.poll()
    watch.poll()

    state = watch.snapshot()
    assert state["active"] is False
    assert state["queue"] == [{
        "source_name": "broken.SC2Replay",
        "status": "failed",
        "message": "unexpected parser failure",
    }]


def test_standard_replay_dirs_include_every_sc2_profile(tmp_path: Path) -> None:
    accounts = (
        tmp_path
        / "Library"
        / "Application Support"
        / "Blizzard"
        / "StarCraft II"
        / "Accounts"
    )
    expected = [
        accounts / "account-a" / "profile-1" / "Replays" / "Multiplayer",
        accounts / "account-b" / "profile-2" / "Replays" / "Multiplayer",
    ]
    for replay_dir in expected:
        replay_dir.mkdir(parents=True)
    (accounts / "account-a" / "profile-1" / "Replays" / "Campaign").mkdir()

    assert standard_replay_dirs(tmp_path) == [path.resolve() for path in expected]
