# Replay parsing foundation

## Question

Which maintained, deterministic, local replay-parsing foundation should `sc2_improver` use to extract Terran build actions, time-indexed game state, and replay metadata from current `.SC2Replay` files on macOS and Linux, and what should happen when the primary parser cannot read a replay?

## Recommendation

Use a deliberately layered Python stack:

1. **`sc2reader` 1.9.x is the decoding and event-model foundation.** Pin it directly, even when it also arrives transitively. It is the best current high-level parser: version 1.9.0 was released in June 2026, supports Python 3.9–3.14, publishes a platform-independent wheel, and added StarCraft II 5.0.16 balance data ([PyPI metadata](https://pypi.org/project/sc2reader/), [1.9.0 release notes](https://github.com/ggtracker/sc2reader/releases/tag/v1.9.0)).
2. **Use `spawningtool` 3.0.x as the initial build-order projection on top of `sc2reader`, not as the application's domain model.** It exists specifically to turn `sc2reader` events into human-readable build orders, abilities, supply timelines, and unit-loss timelines ([project README](https://github.com/StoicLoofah/spawningtool), [parser entry point and timelines](https://github.com/StoicLoofah/spawningtool/blob/master/spawningtool/parser.py)). Version 3.0.0, released in July 2026, chooses historical build times by replay date and covers LotV changes back to 3.8.0 ([PyPI changelog](https://pypi.org/project/spawningtool/)).
3. **Immediately translate both libraries' objects into a small, versioned `sc2_improver` replay record.** Persist normalized metadata, actions, lifecycle events, periodic statistics, parser versions, and warnings. Downstream clustering, benchmarks, and coaching should depend only on this record. This adapter boundary makes it possible to patch extraction behavior or replace a library without rewriting the coaching system.
4. **Keep Blizzard's `s2protocol` as an optional raw-decoding diagnostic fallback, not the normal application API.** It is the authoritative low-level decoder and is updated per retail protocol, but explicitly provides neither balance data nor high-level analysis ([Blizzard README](https://github.com/Blizzard/s2protocol)). The July 2026 PyPI release contains protocol 5.0.16.97563 ([PyPI release metadata](https://pypi.org/project/s2protocol/)).

This is a stronger foundation than choosing just one package. `sc2reader` gives current, comprehensible events; `spawningtool` avoids needlessly re-inventing the first build-order extractor; and the application-owned normalized record prevents either dependency's assumptions from leaking into clustering and diagnosis.

## Required normalized record

The parser adapter should emit deterministic data with integer game loops as canonical time. Convert to display seconds only at the UI boundary.

### Replay metadata

- content hash and managed replay path
- parser and extractor package versions
- game version, base/data build where available, played-at timestamp, and an application-defined **balance regime**
- map name, game duration, category/type, expansion, and game speed
- each player's stable replay-local id, name, selected/actual race, team, and result
- matchup from the Terran perspective (`TvT`, `TvZ`, or `TvP`)
- parse status and structured warnings

`sc2reader` documents replay version, map, datetime, game type/speed, player race/team/result, and the different load levels for details, tracker events, and game events ([replay capabilities and loading levels](https://pypi.org/project/sc2reader/)). A balance regime must be application-owned: protocol/base build identifies the file schema, while actual build-time and balance semantics can vary by date or hotfix. `spawningtool` 3.0.0 demonstrates why this distinction matters by selecting historical build data by played-at date ([3.0.0 changelog](https://pypi.org/project/spawningtool/)).

### Terran execution facts

- ordered production and technology actions: structures, add-ons, morphs/lift-land transitions when strategically relevant, units, upgrades, cancels, and completions
- start and completion game loops where the replay exposes them
- supply used at the action; preserve “unknown” rather than manufacture a value
- unit/building lifecycle: initialized/born, type-changed, completed, and died
- periodic player-stat samples: food used/made, minerals/gas available, collection rates, resources spent/lost, and other stable tracker fields
- a derived state function able to answer “what units, workers, bases, production, upgrades, and resources did this player have at loop N?”

This coverage is present at the necessary level. `sc2reader` exposes unfiltered train/build/ability commands; unit creation, position, and death state; resource and spending statistics; and explicitly calls out deriving supply, expansion timings, and build orders ([capabilities](https://github.com/ggtracker/sc2reader#replays)). Blizzard documents the underlying tracker events: `SUnitInitEvent` marks construction start, `SUnitDoneEvent` completion, `SUnitBornEvent` fully-created units, `SUnitDiedEvent` deaths, and `SPlayerStatsEvent` the periodic player statistics ([tracker-event notes](https://github.com/Blizzard/s2protocol#tracker-events)).

Do not attempt to reproduce every hidden game-engine state. Replays contain player inputs and tracker outputs, not a complete state dump; even the official protocol notes limitations in unit positions and revived/placeholder unit tracking ([Blizzard tracker-event caveats](https://github.com/Blizzard/s2protocol#tracker-events)). The coaching use case needs an auditable economic/production projection, not a second StarCraft engine.

## Candidate comparison

| Candidate | Current compatibility and maintenance | Useful coverage | Material constraints | Decision |
|---|---|---|---|---|
| [`sc2reader`](https://github.com/ggtracker/sc2reader) | 1.9.0 shipped June 2026 with 5.0.16 data; current PyPI metadata supports Python 3.9–3.14 and an OS-independent pure-Python wheel ([PyPI](https://pypi.org/project/sc2reader/)). Repository activity continued through 2026 ([commit history](https://github.com/ggtracker/sc2reader/commits/upstream/)). | High-level replay/player metadata, game and tracker events, commands, unit lifecycle, player stats, supply/build-order derivation. | Its own README warns that packaged unit metadata is not historically versioned and reflects the latest build ([data warning](https://github.com/ggtracker/sc2reader#replays)). Its old ReadTheDocs reference is not a reliable statement of current package versions. | **Primary event foundation.** Treat event facts as authoritative; do not trust its latest-only balance constants for old replay semantics. |
| [`spawningtool`](https://github.com/StoicLoofah/spawningtool) | 3.0.0 shipped July 2026, requires Python 3.10+, and publishes a platform-independent wheel ([PyPI](https://pypi.org/project/spawningtool/)). It depends on `sc2reader` ([package source](https://github.com/StoicLoofah/spawningtool/blob/master/setup.py)). | Purpose-built build-order extraction; emits build order, abilities, supply and unit losses; accepts an analysis cutoff ([parser source](https://github.com/StoicLoofah/spawningtool/blob/master/spawningtool/parser.py)). Historical LotV build-time lookup now follows replay date. | It is a build-order projection, not a complete state/benchmark or clustering model. A few newly introduced internal names can lag patches; 3.0.0 explicitly records two still-unknown 5.0.14 names. | **Use behind an adapter as the MVP build-order extractor.** Cross-check its output against underlying `sc2reader` events and retain warnings. |
| [`zephyrus-sc2-parser`](https://github.com/ZephyrBlu/zephyrus-sc2-parser) | Latest PyPI release is 0.3.8 from November 2022 ([release history](https://pypi.org/project/zephyrus-sc2-parser/)). Its checked-in protocol list stops at base build 89165, before the official 5.0.11 build 90136 and later protocols ([protocol list](https://github.com/ZephyrBlu/zephyrus-sc2-parser/blob/master/protocols.py), [official protocol history](https://github.com/Blizzard/s2protocol/commits/master/)). | Excellent fit in theory: reconstructed mutable game state, five-second snapshots, raw objects/events, resources, units/buildings/upgrades, and detailed control data; reportedly used across 70,000 replays ([README](https://github.com/ZephyrBlu/zephyrus-sc2-parser)). | Only 1v1 is supported; map-size lookup may use the network unless disabled; bundled protocol/game data is stale for current replays. Adopting it would mean owning a fork and protocol/data updates from day one. | **Reject as the foundation.** Its state model is useful design reference, but current replay compatibility is more important. |
| [`s2protocol`](https://github.com/Blizzard/s2protocol) | Blizzard's reference decoder promises retail replay support; its repository and PyPI package were updated for 5.0.16.97563 in July 2026 ([repository](https://github.com/Blizzard/s2protocol), [PyPI](https://pypi.org/project/s2protocol/)). | Header, details, init data, game, message, and tracker streams; exact raw structures. | Explicitly no balance information or high-level analysis. PyPI packaging metadata still advertises legacy Python classifiers, so integration should be smoke-tested against the project's selected modern Python rather than assumed. | **Diagnostic fallback and escape hatch.** Do not make raw protocol dictionaries the application domain API. |
| Go/Java ports linked by Blizzard | Blizzard lists `icza/s2prot` and Scelight as unofficial ports ([ports list](https://github.com/Blizzard/s2protocol#ports-and-related-projects)). | Viable if Python throughput or runtime becomes a measured constraint. | Introduces a second runtime or process boundary and still requires application-specific high-level state logic. There is no demonstrated need at “hundreds of replays.” | **Defer.** Reconsider only after profiling the selected Python path. |

## Why Zephyrus should not win despite its state snapshots

Zephyrus is closest to the desired benchmark API: its README says it recalculates state after relevant events and records a timeline at configurable intervals, with units, buildings, upgrades, workers, supply, resources, and collection rates ([stateful parser description](https://github.com/ZephyrBlu/zephyrus-sc2-parser#core-features)). Its architecture document also makes the tradeoff explicit: mutable current state loses some history, while periodic snapshots preserve selected state ([architecture](https://github.com/ZephyrBlu/zephyrus-sc2-parser/blob/master/ARCHITECTURE.md)).

However, replay parsers fail at the protocol/data frontier, not at API elegance. Zephyrus's public release and protocol inventory are years behind current SC2 builds. The MVP is supposed to ingest newly acquired professional and personal replays over time. Starting from Zephyrus therefore converts a product project into maintenance of a replay-parser fork. Reimplementing its useful idea—a deterministic reducer from normalized lifecycle/stat events into time-indexed snapshots—is much smaller and safer than maintaining its entire decoder, bundled protocols, game data, map behavior, and analysis surface.

## Fallback and compatibility strategy

### Parse pipeline

1. Hash and copy the replay into managed local storage before analysis. Never mutate it.
2. Read lightweight metadata with `sc2reader`; record exact game/base build, played-at time, map, players, races, and matchup.
3. Reject unsupported game modes from coaching with a structured reason, while retaining metadata. The product currently needs normal 1v1 Terran executions, not arcade, co-op, or team-game semantics.
4. Parse tracker and game events with pinned `sc2reader`, then run pinned `spawningtool` extraction.
5. Normalize output and run invariant checks: two participants for 1v1, monotonic loops, resolvable owners, nonnegative counts, plausible initial Terran state, and consistency between lifecycle events and build-order actions.
6. Store the normalized record plus package versions and all warnings. Derived clusters and benchmarks can then be rebuilt without parsing again unless the extraction version changes.

### Failure classes

- **Known unsupported mode:** retain metadata; exclude from the corpus with an explicit reason.
- **Unknown protocol/high-level parser failure:** run `s2protocol` in a quarantined diagnostic path. If Blizzard's decoder can read header/details/events, capture its base build and event counts, mark the replay `awaiting_parser_support`, and preserve it for automatic retry after dependency upgrades. Do not silently produce a partial coaching record.
- **Both decoders fail:** mark `corrupt_or_unsupported`, retain the original and exception summaries, and let the UI expose the failure.
- **Successful parse with unknown unit/ability names:** preserve raw ids/names, emit a warning, and exclude only affected features from family comparison. Do not discard the entire replay when unaffected build facts remain usable.
- **Map download failure:** core extraction should run with map loading disabled. Map geometry is not required for the first build-order/benchmark slice; map name from replay details is sufficient. This also keeps core processing local and deterministic.

### Upgrade policy

Pin exact parser versions in the lockfile. Track an application `extraction_schema_version` independently. On a parser upgrade or extraction-rule change, run a fixture corpus before switching, then reparse managed source replays and compare normalized outputs. Group family learning by matchup and application-defined balance regime; never use parser version itself as the patch boundary.

The fixture corpus should include current TvZ, TvP, and TvT ladder/pro replays, at least one replay from each materially different balance regime kept in the library, a TvT replay proving both Terran perspectives are extracted, cancels/add-ons/lift-land events, early worker/structure deaths, and a deliberately unsupported replay. Check exact metadata, stable normalized action prefixes, and benchmark state at fixed loops—not opaque library object equality.

## Decision

Adopt **`sc2reader` 1.9.x + `spawningtool` 3.0.x behind an application-owned normalized replay adapter**, with **Blizzard `s2protocol` as an optional diagnostic fallback**. Build the benchmark state reducer in `sc2_improver` from normalized lifecycle and player-stat events. Do not base the MVP on Zephyrus, and do not couple clustering or diagnosis directly to any third-party parser objects.

Before broader product work, implement one narrow parser spike against a handful of real, current TvZ replay files. The spike should prove: metadata and matchup extraction, Terran build actions through the first transition, SCV/marine/tank/building counts at chosen loops, upgrades, and structured failure output. That evidence is the appropriate final check for library behavior that documentation alone cannot guarantee.

## Primary sources

- [Blizzard `s2protocol` repository and tracker notes](https://github.com/Blizzard/s2protocol)
- [`s2protocol` PyPI release metadata](https://pypi.org/project/s2protocol/)
- [`sc2reader` repository](https://github.com/ggtracker/sc2reader)
- [`sc2reader` 1.9.0 release](https://github.com/ggtracker/sc2reader/releases/tag/v1.9.0)
- [`sc2reader` PyPI metadata](https://pypi.org/project/sc2reader/)
- [`spawningtool` repository](https://github.com/StoicLoofah/spawningtool)
- [`spawningtool` parser source](https://github.com/StoicLoofah/spawningtool/blob/master/spawningtool/parser.py)
- [`spawningtool` PyPI changelog and release metadata](https://pypi.org/project/spawningtool/)
- [Zephyrus replay parser repository](https://github.com/ZephyrBlu/zephyrus-sc2-parser)
- [Zephyrus architecture](https://github.com/ZephyrBlu/zephyrus-sc2-parser/blob/master/ARCHITECTURE.md)
- [Zephyrus protocol inventory](https://github.com/ZephyrBlu/zephyrus-sc2-parser/blob/master/protocols.py)
- [Zephyrus PyPI release history](https://pypi.org/project/zephyrus-sc2-parser/)
