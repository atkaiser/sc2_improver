"""Validate the replay adapter against a real local Terran corpus."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from statistics import mean, median
from typing import Any

from .replay_adapter import extract_replay


def _candidate_paths(corpus: Path) -> list[Path]:
    labelled = [
        path
        for path in corpus.glob("*.SC2Replay")
        if path.name.startswith(("[TvZ]", "[ZvT]", "[TvP]", "[PvT]", "[TvT]"))
    ]
    return sorted(labelled, key=lambda path: path.name.casefold())


def _spread_sample(paths: list[Path], limit: int | None) -> list[Path]:
    if limit is None or limit >= len(paths):
        return paths
    if limit <= 0:
        return []
    if limit == 1:
        return [paths[0]]
    indices = {round(index * (len(paths) - 1) / (limit - 1)) for index in range(limit)}
    return [paths[index] for index in sorted(indices)]


def summarize(records: list[dict[str, Any]], corpus_count: int) -> dict[str, Any]:
    successes = [record for record in records if record["status"] == "success"]
    failures = [record for record in records if record["status"] != "success"]
    elapsed = [record["elapsed_seconds"] for record in records]
    maps = Counter(record["metadata"]["map"] for record in successes)
    versions = Counter(record["metadata"]["release"] for record in successes)
    failure_stages = Counter(record["failure"]["stage"] for record in failures)
    warning_codes = Counter(
        warning["code"] for record in successes for warning in record.get("warnings", [])
    )
    return {
        "candidate_replays": corpus_count,
        "attempted": len(records),
        "successful": len(successes),
        "failed": len(failures),
        "success_rate": round(len(successes) / len(records), 4) if records else 0,
        "maps": dict(sorted(maps.items())),
        "game_versions": dict(sorted(versions.items())),
        "failure_stages": dict(sorted(failure_stages.items())),
        "warning_codes": dict(sorted(warning_codes.items())),
        "elapsed_seconds": {
            "total": round(sum(elapsed), 4),
            "mean": round(mean(elapsed), 4) if elapsed else 0,
            "median": round(median(elapsed), 4) if elapsed else 0,
            "maximum": round(max(elapsed), 4) if elapsed else 0,
        },
    }


def compact_fixture(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep downstream-useful evidence while dropping bulky diagnostic streams."""

    compact = []
    for record in records:
        if record["status"] != "success":
            compact.append(record)
            continue
        item = {
            key: record[key]
            for key in (
                "extraction_schema_version",
                "source_name",
                "content_sha256",
                "status",
                "parser_versions",
                "metadata",
                "players",
                "warnings",
            )
        }
        item["executions"] = []
        for execution in record["executions"]:
            item["executions"].append({
                "execution_id": execution["execution_id"],
                "player_id": execution["player_id"],
                "player": execution["player"],
                "actions": execution["actions"],
                "upgrades": execution["upgrades"],
                "position_samples": execution["position_samples"][::3],
                "benchmarks": execution["benchmarks"],
            })
        compact.append(item)
    return compact


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("corpus", type=Path)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--records", type=Path, required=True)
    parser.add_argument("--summary", type=Path, required=True)
    parser.add_argument("--fixture", type=Path)
    args = parser.parse_args()

    candidates = _candidate_paths(args.corpus)
    selected = _spread_sample(candidates, args.limit)
    records: list[dict[str, Any]] = []
    for index, path in enumerate(selected, 1):
        record = extract_replay(path)
        records.append(record)
        print(f"[{index}/{len(selected)}] {record['status']:7} {path.name}", flush=True)

    args.records.parent.mkdir(parents=True, exist_ok=True)
    args.summary.parent.mkdir(parents=True, exist_ok=True)
    args.records.write_text(json.dumps(records, indent=2, ensure_ascii=False) + "\n")
    result = summarize(records, len(candidates))
    args.summary.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    if args.fixture:
        args.fixture.parent.mkdir(parents=True, exist_ok=True)
        args.fixture.write_text(json.dumps(compact_fixture(records), indent=2, ensure_ascii=False) + "\n")
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
