# Domain glossary

## Player

The sole user of the coaching tool. The Player's main race is Terran.

## Matchup

One of the three Terran opponent pairings: Terran versus Terran (TvT), Terran versus Zerg (TvZ), or Terran versus Protoss (TvP).

## Pro Replay

A StarCraft II replay containing a professional player's execution that may be used as coaching reference material.

## Replay Collection

A Player-supplied set of Pro Replays from which the tool discovers and summarizes Build Families.

## Replay Library

The Player's durable, managed set of imported replays. A replay remains available to the coach independently of the location from which it was imported.

## Build Family

A group of strategically equivalent professional executions for one Matchup. A family includes the intended strategic transition, not merely a shared opening. Members may differ in harmless reactions and ordering details while sharing that commitment. Executions from different Matchups never belong to the same family.

## Build Execution

The observable actions and game state from one player in one replay, interpreted as an instance of a Build Family.

Every Terran participant in a supplied Pro Replay is presumed suitable as a reference Build Execution.

## Representative Execution

The real Build Execution that is most representative of a Build Family. Its action sequence anchors the Build Plan so the plan is not a synthetic combination that no professional actually performed.

## Build Plan

A flexible, representative sequence of actions derived from a Build Family for the Player to follow. Supply is the primary cue for each action; approximate clock time and prerequisites provide secondary context rather than false precision.

A Build Plan covers the opening through the first committed transition or planned move-out, commonly through establishing two bases and their production and sometimes a third base. It never attempts to describe the whole game or extend beyond four bases.

## Benchmark

An expected game state at a clock time or meaningful milestone in a Build Plan. Clock time is the primary cue for time-based Benchmarks, which may include economy, army, production, technology, upgrades, and resources.

## Adaptation Point

The earliest moment when opponent interaction reasonably forces an execution to depart from its Build Plan. Comparison after this point is not reliable evidence of how well the Player followed the plan.

## Tolerance Level

A Player-selected difficulty setting that controls whether a Player's Build Execution falls within acceptable learned variation. Difficulty does not change the Build Plan shown to the Player. The tool estimates tolerances even for a provisional one-execution family and clearly communicates the resulting uncertainty. The MVP does not use manually configured per-step tolerances.

## Cluster

A tool-proposed grouping of Build Executions that is presented as a candidate Build Family. Clustering and initial naming are automatic; the Player may optionally rename, merge, or split the result.

## Player Correction

The Player's explicit intent to rename, merge, or split generated Build Families. A correction persists across reanalysis when it remains compatible and is flagged for review when it no longer maps cleanly.

## Diagnostic Confidence

The tool's degree of confidence that its selected Meaningful Divergence best explains later missed Benchmarks. When confidence is low, the diagnosis includes plausible alternatives.

## Meaningful Divergence

The earliest actionable deviation from a Build Plan that falls outside acceptable variation and plausibly causes later problems. Later consequences are symptoms of that divergence, not separate root mistakes.
