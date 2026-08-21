# sc2_improver

A local StarCraft II replay coaching tool, beginning with deterministic TvZ
replay analysis.

The current code is a validated extraction spike. See
[`docs/spikes/tvz-replay-extraction.md`](docs/spikes/tvz-replay-extraction.md)
for its results and limitations.

```sh
UV_CACHE_DIR=/tmp/uv-cache uv sync --group dev
UV_CACHE_DIR=/tmp/uv-cache uv run pytest
```
