# TvZ replay extraction validation

## Outcome

The selected parser stack is suitable for the TvZ Build Family and Adaptation
Point prototypes. The application-owned adapter successfully normalized all 96
filename-identified TvZ/ZvT replays in the supplied professional corpus without
returning a partial record or a warning.

The validation used:

- `sc2reader==1.9.0` for replay metadata, tracker events, command events, player
  statistics, upgrades, and sparse unit positions;
- `spawningtool==3.0.0` for supply-bearing build-order actions; and
- integer game loops as canonical time, using 22.4 loops per displayed second
  only when producing UI-oriented timestamps.

Third-party parser objects do not leave `replay_adapter.py`. Successful records
are JSON-compatible and carry an extraction schema version, parser versions,
source hash, metadata, normalized player identities, and separate Terran and
opponent executions. Failures identify their extraction stage and exception
instead of returning partially trustworthy coaching data.

## Corpus result

Validation ran against `/Users/akaiser/Desktop/replays` on 2026-08-21.

| Measure | Result |
| --- | ---: |
| Candidate TvZ/ZvT replays | 96 |
| Successful | 96 |
| Failed | 0 |
| Warnings | 0 |
| Game version | 5.0.16.97563 (96) |
| Maps represented | 9 |
| Total extraction time | 74.72 seconds |
| Mean per replay | 0.78 seconds |
| Median per replay | 0.67 seconds |
| Maximum per replay | 3.40 seconds |

Every replay yielded player and matchup metadata, supply-bearing actions,
commands, unit and structure lifecycle events, player-stat samples, upgrades,
and 5:00, 6:00, and 7:00 state benchmarks. Terran action counts through the
ten-minute cutoff ranged from 16 to 268, with a median of 222. Terran position
observations ranged from 3 to 37 samples, with a median of 24. The low-action
record is retained: a later stage must use the Adaptation Point to decide whether
an execution was disrupted too early to derive a plan.

The nine maps were At Eternity's Edge, Blackrock, Lockdown, Old Sun Temple,
Rainfall, Rorschach, Sanctuary III, Submarine, and Washout. Because this corpus
contains only one game version, grouping by materially different patches remains
an architectural requirement rather than a behavior exercised by this spike.

## Normalization decisions

- Flying/landed, raised/lowered, sieged/unsieged, and burrowed/unburrowed modes
  share a coaching identity while the raw parser name remains on lifecycle and
  position observations.
- Temporary and cosmetic objects such as KD8 Charges, MULEs, and map beacons do
  not inflate persistent benchmark counts.
- Cosmetic reward and spray upgrades are removed; strategic upgrades remain.
- Unknown actions, abilities, unit types, or upgrades retain available raw IDs
  or names and create structured warnings. No such warnings occurred here.
- Benchmarks count live completed and in-progress units from lifecycle events and
  attach the latest player-stat sample at or before the checkpoint.

## Fixture and reproduction

`fixtures/tvz-normalized-sample.json` is a deterministic spread sample of six
successful records. It retains both players' actions, upgrades, benchmarks, and
downsampled positions. Full lifecycle, command, and high-frequency statistic
streams are deliberately omitted from the checked-in fixture to keep it small;
the adapter emits them in normal extraction output.

Run the tests and the full corpus validation with:

```sh
UV_CACHE_DIR=/tmp/uv-cache uv run --python 3.13 --group dev pytest -q
UV_CACHE_DIR=/tmp/uv-cache uv run --python 3.13 validate-tvz-extraction \
  /Users/akaiser/Desktop/replays \
  --records .sc2-improver-data/spike/all-records.json \
  --summary .sc2-improver-data/spike/all-summary.json
```

The `.sc2-improver-data` directory is ignored because full extraction output is
rebuildable and was about 63 MB for this corpus. Replay binaries are never copied
into the repository.

## Known limits for downstream prototypes

- `UnitPositionsEvent` is sparse tracker state and exposes global positions. It
  is not a visibility or scouting record and must not by itself prove when the
  Terran learned about an opponent choice.
- Parser events establish observable execution, not strategic intent. Build
  Family discovery still needs explainable sequence features and Player
  Corrections.
- The fixed ten-minute spike cutoff safely covers the planned MVP opening window,
  but the final analysis must stop each replay at its learned Adaptation Point or
  first committed transition.
- This run does not validate old balance patches. Unknown game-data identifiers
  on future patches should surface as warnings, and hard parser failures should
  be retained for diagnostic fallback rather than silently accepted.

These limits do not block the next prototypes. They define the evidence boundary
that clustering and Adaptation Point explanations must respect.
