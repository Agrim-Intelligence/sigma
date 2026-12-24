# Does the graph help find code to reuse? Stage 1 results

**Verdict: do not push.** The graph ranker did not beat the strongest non-graph ranker, so function
candidates are not pushed at a goal. The verdict is about this exact ranker only, under
[the method and stop rule](graph-measurement.md). The shipped `find` does not rank, so the verdict says
nothing in its favour.

## The run

This was the first scored run; a second one, after two text fixes, is recorded below. The rule was committed and pushed before it. (The rule document's
cost figures come from an earlier full pass, on 211 goals, that printed no arm figures.) A squash merge hides that order
on main, so the hashes are given here.

| Item | Value |
| --- | --- |
| tip | `950957edd29a6f5860efaed3eeec740c51d69f4a` |
| rule commit (2026-12-24 15:39:21 UTC) | `66ef33381d7ce346f6b8c4acbbe2dfe9a55fc46c` |
| snapshot sha256 | `eed04222dbacd163cf937a361757a8833a75ddfdd3158021b22cf4efda485a99` |
| `docs/graph-measurement.md` | `f059e9f80e27e3c90671134ffd2247c766866f47` |
| `tools/graph_replay.py` | `464b703b12115614f52e0cdc050f9d1481048d31` |
| `skills/sigma-kg/schema` | `976164b67acc6575ff2455f7ad772d62b1374403` |
| `skills/sigma-kg/scripts` | `63466511569a89694eda5800c02562be2c5d5c76` |
| `skills/sigma-loop/scripts` | `d0b1eded24a39d0a3ef5db479f3a4fa0c79e5885` |

Run time was about 49 minutes, read from file times (snapshot written 15:43:46, report 16:32:17 UTC).

**Planted leak control** (goal 239, exit 0). Each plant was refused by its own clause:

| Plant | Refused by |
| --- | --- |
| older ancestor checked out | head |
| untracked answers file | dirty |
| base after a goal commit | ancestor |
| committed record of the goal | record |

## Sample and exclusions

| Goals | Count |
| --- | --- |
| seen | 241 |
| excluded: no non-test `.py` change | 43 |
| measured | 198 |
| excluded from n: no reused function | 147 |
| **n (primary)** | **51** |

No goal was excluded for any other reason, including partial builds. Late-filed goals (issue created after the
goal's first commit): 0. Reused functions per primary goal: median 2, range 1 to 18.

## Primary: reused functions

Percent recall, mean over the 51 goals.

| Arm | recall@10 | recall@5 |
| --- | --- | --- |
| N1, plain | 6.2 | 3.9 |
| N2, file | 6.8 | 3.9 |
| N3, popularity | 7.0 | 5.6 |
| N4, file and popularity (strongest non-graph) | 8.1 | 5.6 |
| Graph | 6.8 | 3.9 |

Graph minus N4, recall@10, per goal, in points:

| Figure | Value |
| --- | --- |
| mean | -1.3 (the rule needs at least +10.0) |
| median | 0.0 |
| quartiles | 0.0 / 0.0 / 0.0 |
| 95% bootstrap interval (10000 resamples, seed 2489) | -3.8 to 0.3 |
| wins / ties / losses | 1 / 48 / 2 |

The three goals that differ are 684 (graph 8.3, N4 0.0), 2087 (0.0, 25.0) and 2471 (0.0, 50.0).

Recall is very low in every arm: N4 put at least one right function in its top 10 on 7 of the 51 goals, each
other arm on 6. The comparison therefore has little resolution. The shipped `find` had recall@10 of 1.6.

## Secondary figures (descriptive, none decides)

Title and body (**may contain later edits**), n = 51:

| Arm | recall@10 | recall@5 |
| --- | --- | --- |
| N1 | 7.3 | 4.6 |
| N2 | 9.5 | 4.6 |
| N3 | 6.3 | 5.6 |
| N4 | 10.9 | 4.6 |
| Graph | 10.1 | 6.5 |

Goals filed before the base commit, n = 46:

| Arm | recall@10 | recall@5 |
| --- | --- | --- |
| N1 | 6.7 | 4.3 |
| N2 | 7.3 | 4.3 |
| N3 | 7.8 | 6.2 |
| N4 | 7.9 | 6.2 |
| Graph | 7.3 | 4.3 |

Changed files that existed at base, over all measured goals that had one:

| Files | n | Ranker | recall@10 | recall@5 |
| --- | --- | --- | --- | --- |
| source | 175 | plain | 63.1 | 50.9 |
| source | 175 | graph | 62.6 | 53.1 |
| test | 153 | plain | 46.9 | 40.1 |
| test | 153 | graph | 44.8 | 38.5 |

New files, which cannot be found and are not scored: 135.

`reuse` and `extend` rows recorded by the goal's own research, n = 8:

| Arm | recall@10 | recall@5 |
| --- | --- | --- |
| N1 | 10.0 | 7.5 |
| N2 | 10.0 | 10.0 |
| N3 | 7.5 | 5.0 |
| N4 | 10.0 | 5.0 |
| Graph | 10.0 | 10.0 |

## Primary, by area and month

recall@10. The report splits areas under both current and retired-prefix skill folder names; here each
retired-prefix row is folded into its current skill name, weighted by n (`sigma-doctor`, `sigma-init` and
`sigma-loop` include them).

| Area | n | Graph | N4 | Difference |
| --- | --- | --- | --- | --- |
| evals | 2 | 0.0 | 0.0 | 0.0 |
| skills/sigma-doctor | 2 | 0.0 | 12.5 | -12.5 |
| skills/sigma-init | 3 | 33.3 | 33.3 | 0.0 |
| skills/sigma-kg | 1 | 0.0 | 0.0 | 0.0 |
| skills/sigma-loop | 42 | 5.8 | 6.8 | -1.0 |
| tools | 1 | 0.0 | 0.0 | 0.0 |

| Month | n | Graph | N4 | Difference |
| --- | --- | --- | --- | --- |
| 2026-09 | 7 | 0.0 | 0.0 | 0.0 |
| 2026-10 | 27 | 4.8 | 5.4 | -0.6 |
| 2026-11 | 9 | 24.1 | 24.1 | 0.0 |
| 2026-12 | 8 | 0.0 | 6.2 | -6.2 |

## Limits

- The primary query is the issue title only.
- Ground truth is an `ast` proxy. It is biased to what an import or `_load` can reach, which are the links the
  graph follows (the plan review estimated about 96% of targets; this run did not measure it). Only the loader
  named `_load` is followed.
- A squash commit can hold sibling goals' work, so a goal's truth can include their references.
- An issue filed in the middle of the work, before the squash merge, counts as not late.
- The graph at the pinned tip has no `tested_by` or `changed` edges and no function purpose (`changed` edges
  reached main later, with #2491, and were not measured).
- The design's 57-decision figures were not reproduced.
- The weights are untuned. This says this ranker failed, not that every graph ranker would.

## Stage 2

Stage 2 (a paid model run) was not run and is not approved. No model call was made.

## Did the links add anything

The graph arm differs from N2 only by the graph links. Their recall@10 is identical on all 51 primary goals
(0 wins, 0 losses), so on this endpoint the links changed no goal's figure.

## Second run, after two text fixes

The repository's full test suite then failed on two strings in frozen files: the rule document named a
platform and Python version CI does not run, and the tool spelled a planted test file's path in a form read as
a citation of an untracked file. Both were reworded. Neither changes scoring, but the rule says a change after
a run means recording both runs, so the measurement was run again on the run commit plus only those two edits,
with the same snapshot and tip.

| Item | First run | Second run |
| --- | --- | --- |
| commit | `66ef33381d7ce346f6b8c4acbbe2dfe9a55fc46c` | `8bfee1bcc5c9d45a7566df6174f3b017ce877f26` (local, not pushed) |
| `docs/graph-measurement.md` | `f059e9f80e27e3c90671134ffd2247c766866f47` | `703d992d157d4918b0615bcd9d5a7be2d045f41d` |
| `tools/graph_replay.py` | `464b703b12115614f52e0cdc050f9d1481048d31` | `b3ed7212233b9c97c7dd75803446865fb0c7618c` |

The second run's blobs are the ones on the branch. Every per-goal record and every figure in the report is
identical to the first run; only the commit and these two hashes differ. The verdict stands. Thresholds were
not touched.
