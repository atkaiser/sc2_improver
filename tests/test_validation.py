from sc2_improver.validation import _spread_sample, compact_fixture, summarize
from sc2_improver.replay_adapter import EXTRACTION_SCHEMA_VERSION


def test_spread_sample_covers_the_ordered_corpus() -> None:
    paths = list(range(10))
    assert _spread_sample(paths, 3) == [0, 4, 9]


def test_summary_reports_structured_failures() -> None:
    records = [
        {
            "status": "success",
            "elapsed_seconds": 1.0,
            "metadata": {"map": "Rainfall LE", "release": "5.0.16.97563"},
            "warnings": [{"code": "unknown_action_name"}],
        },
        {
            "status": "failed",
            "elapsed_seconds": 2.0,
            "failure": {"stage": "spawningtool"},
        },
    ]

    result = summarize(records, corpus_count=96)

    assert result["candidate_replays"] == 96
    assert result["success_rate"] == 0.5
    assert result["failure_stages"] == {"spawningtool": 1}
    assert result["warning_codes"] == {"unknown_action_name": 1}


def test_compact_fixture_removes_commands_and_downsamples_positions() -> None:
    execution = {
        "execution_id": "abc:1",
        "player_id": 1,
        "player": {"id": 1, "name": "Pro", "actual_race": "Terran"},
        "actions": [],
        "commands": [{"ability_name": "Move"}],
        "lifecycle": [],
        "stats": [{"loop": 1}],
        "upgrades": [],
        "position_samples": [{"loop": loop, "units": []} for loop in range(7)],
        "benchmarks": [],
    }
    record = {
        "extraction_schema_version": EXTRACTION_SCHEMA_VERSION,
        "source_name": "example.SC2Replay",
        "content_sha256": "abc",
        "status": "success",
        "parser_versions": {},
        "metadata": {},
        "players": [],
        "executions": [execution],
        "warnings": [],
        "elapsed_seconds": 1,
    }

    compact = compact_fixture([record])[0]

    assert "commands" not in compact["executions"][0]
    assert "lifecycle" not in compact["executions"][0]
    assert "stats" not in compact["executions"][0]
    assert [sample["loop"] for sample in compact["executions"][0]["position_samples"]] == [0, 3, 6]
