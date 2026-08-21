from __future__ import annotations

from pathlib import Path

from sc2_improver.library import ReplayLibrary
from sc2_improver.workflow import rebuild_reference_analysis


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
