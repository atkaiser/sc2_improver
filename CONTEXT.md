# Domain glossary

## Player

The sole user of the coaching tool. The Player's main race is Terran.

## Matchup

One of the three one-versus-one Terran opponent pairings: Terran versus Terran (TvT), Terran versus Zerg (TvZ), or Terran versus Protoss (TvP). Matchup partitions professional reference evidence and Build Families; a Practice Replay need not have a one-versus-one Matchup.

## Pro Replay

A StarCraft II replay containing a professional player's execution that may be used as coaching reference material.

## Practice Replay

A replay containing the Player's Terran Build Execution for comparison with an explicitly selected Build Family. It may come from any game format or opponent composition, including team games. Its balance patch must remain compatible with the selected family.

## Replay Watch

A Player-armed request to detect newly completed Practice Replays across all of the Player's StarCraft II replay folders and compare them with a selected Build Family at a selected Tolerance Level. A one-shot watch stops after the next detected replay succeeds or fails; a continuous watch keeps accepting new replays until the Player stops it or any detected replay fails.

## Replay Collection

A Player-supplied set of Pro Replays from which the tool discovers and summarizes Build Families.

## Replay Library

The Player's durable, managed set of imported replay files and their current structured analysis. Replay files remain immutable ordinary files beneath one self-contained data root; generated results and useful failure records live in the accompanying SQLite database.

## Build Family

A group of strategically equivalent professional executions for one Matchup. A family includes the intended strategic transition, not merely a shared opening. Members may differ in harmless reactions and ordering details while sharing that commitment. Executions from different Matchups never belong to the same family.

## Family Replay

A distinct Pro Replay containing one or more Build Executions that belong to a Build Family. A family presents each replay once even when several of its participants contributed member executions.

## Build Execution

The observable actions and game state from one player in one replay, interpreted as an instance of a Build Family. Its identity is the replay and participant together; a TvT replay therefore contains two distinct Build Executions, and a team replay contains one for every participant independently of the opposing teams.

Every Terran participant in a supplied Pro Replay is presumed suitable as a reference Build Execution.

## Representative Execution

The real Build Execution with the smallest overall distance from the other members of a Build Family. Its action sequence anchors the Build Plan so the plan is not a synthetic combination that no professional actually performed.

## Build Plan

A flexible sequence of actions anchored to a Representative Execution for the Player to follow. Each action preserves the representative's exact supply cue and real ordering; supply-aligned family evidence provides approximate clock timing, while sequencing cues and prerequisites provide secondary context.

A Build Plan covers the opening through the first committed transition or planned move-out, commonly through establishing two bases and their production and sometimes a third base. It never attempts to describe the whole game or extend beyond four bases.

## Benchmark

An expected game state near a meaningful point in a Build Plan. Benchmarks may include economy, army, production, technology, upgrades, and resources.

## Clock Benchmark

A Benchmark at a fixed game time whose expected state answers whether the Player is on pace.

## Milestone Benchmark

A Benchmark at a meaningful Build Plan event whose expected state answers whether the Player reached that event with the right economy, production, technology, and army.

## Adaptation Point

The first forcing event in the earliest consequential Adaptation Episode. Comparison before this point remains valid; after it, the tool reports that comparison is no longer reliable instead of blaming appropriate departure from the Build Plan.

The proposed point must be explained from observable effects on the Terran execution, without treating global tracker positions as Player vision. The Player may accept the proposal, move it to another observed event, or dismiss it. A move or dismissal changes the comparison boundary, not the underlying replay evidence.

## Adaptation Episode

A short sequence of observable losses, cancellations, economy shocks, committed defensive responses, and resulting plan effects that together show opponent interaction made the original Build Plan unreasonable to follow. Later evidence may establish that the episode was consequential, while its Adaptation Point remains anchored to the first forcing event.

Several worker losses in a burst or the loss of key production, technology, or a base can establish an episode directly. An uncommon defensive commitment requires a newly missed plan action or measurable economy effect. One routine worker or scouting-unit loss, global unit position, generic combat commands, and terminal replay cleanup do not establish an episode by themselves.

## Tolerance Level

A Player-selected difficulty setting that controls whether each action in a Player's Build Execution falls within acceptable learned variation. Difficulty never changes the Build Plan shown to the Player.

The MVP judges supply, action-specific clock time, and strict prerequisites independently. Easy uses the learned 10th–90th percentile with supply capped within two of the Representative Execution's exact cue. Normal uses the 25th–75th percentile with supply capped within one. Hard uses the 40th–60th percentile and requires the exact representative supply cue. Clock ranges remain specific to each action rather than using a fixed number of seconds across the plan. A missing action or violated technology prerequisite fails at every level.

An established family learns directly from its supply-aligned members. A small family blends its observations with same-patch, same-Matchup evidence for that action. A provisional one-execution family centers that borrowed evidence on its one real execution and reports low confidence rather than inventing family variation. The MVP does not use manually configured per-step tolerances.

Tolerance evaluation reports whether actions pass and may identify the first observed failure. That observation is not itself a Meaningful Divergence; diagnosis must separately establish actionability, plausible downstream effect, and the Adaptation Point boundary.

## Cluster

A tool-proposed grouping of Build Executions that is presented as a candidate Build Family. Clustering and initial naming are automatic; the Player may optionally rename, merge, or split the result.

## Player Correction

The Player's explicit intent to rename, merge, or split generated Build Families. A correction persists separately from generated analysis and is reapplied during compatible rebuilds. If it no longer maps cleanly, the tool flags it for review instead of discarding it or forcing a bad family.

## Diagnostic Confidence

The strength and uniqueness of the reliable Causal Chain supporting the selected Meaningful Divergence. Direct prerequisite, observed supply-cap, or production evidence without an independent competing cause yields high confidence; soft economy evidence, incomplete observations, or overlapping independent causes lower it.

The coach always presents one best candidate. It presents plausible alternatives only when Diagnostic Confidence is low.

## Meaningful Divergence

The earliest actionable deviation from a Build Plan that falls outside the selected Tolerance Level, occurs before the Adaptation Point, and has a supported Causal Chain to a later reliable miss. A prior tolerance failure with no downstream effect is not meaningful, and chronology alone never establishes causality.

Deviations reached from the selected cause are symptoms rather than competing diagnoses. If no candidate and supporting effect are both reliable before the Adaptation Point, the coach reports that no Meaningful Divergence can be supported instead of promoting the first observed failure.

## Causal Chain

An evidence path from a candidate Meaningful Divergence to a later missed Build Plan action or Benchmark. It may use strict prerequisites, an observed supply cap, production capability, or an economy relationship; every node used for diagnosis must occur before the Adaptation Point.
