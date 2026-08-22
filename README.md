# sc2_improver

A local StarCraft II replay coaching tool for deterministic Terran replay
analysis across TvZ, TvP, and TvT.

The MVP is a local, deterministic Terran coaching workflow. It imports professional
replays, proposes explainable Build Families, derives supply-led build orders and
timestamp-led benchmarks, then identifies the earliest supported build-execution
mistake in a selected Player replay. Replay data never leaves the computer.

```sh
UV_CACHE_DIR=/tmp/uv-cache uv sync --group dev
UV_CACHE_DIR=/tmp/uv-cache uv run pytest
UV_CACHE_DIR=/tmp/uv-cache uv run sc2-improver serve
```

The server opens `http://127.0.0.1:8765/` and stores its movable library under
`.sc2-improver-data/`. Use `--data-dir /some/other/path` to override that root,
or `--no-browser` when running on Linux without a desktop session.

The four stages are:

1. Import a directory of professional reference replays.
2. Inspect, rename, merge, or split automatically proposed Build Families.
3. Select the intended family, difficulty, and one Terran Build Execution from a
   practice replay. Practice replays may be one-versus-one or team games with any
   opponent composition; only the balance patch must match the selected family.
4. Review one earliest Meaningful Divergence, its causal evidence, the automatic
   Adaptation Point, and timestamp benchmarks.

On the Practice page, **Analyze the next replay** watches every standard
StarCraft II `Replays/Multiplayer` directory on the computer. One-shot mode stops
after the next replay succeeds or fails. Continuous mode keeps analyzing new
replays until you stop it or one replay fails. Leave the local server running;
the Practice page keeps the current watch and its detected-replay queue across
navigation and refreshes.

Each Build Family page lists its distinct source replays with the representative
first. Use the Download link beside one replay to save that original
`.SC2Replay` file for viewing in StarCraft II.

Each Matchup uses its own deterministic Build Family profile while sharing the
participant-aware replay library, Build Plans, Benchmarks, learned tolerances,
Adaptation Points, and Meaningful Divergence diagnosis. See
[`docs/spikes/tvz-replay-extraction.md`](docs/spikes/tvz-replay-extraction.md)
for parser findings and known replay-data limits.
