# Cost baseline: orchestrate land sessions (#2523)

Collected 2026-12-25. 29 sessions, dated 2026-12-23 to 2026-12-25 (UTC date of each session's last result). Data: [cost-baseline-orchestrate.json](cost-baseline-orchestrate.json).

## How it was obtained

The cloud session list and session events were read by an agent; the report script cannot call them. Sample rule, fixed before any cost was looked at: every completed session titled `Goal #<N> land run (...)` in this repository's two most recent batches, up to 30. One goal ran in two sessions and both are counted. Each session was paged back from the newest event until two result events had been read, or to its start.
Not readable: 0. Dropped because a total went down: 0.

## Totals

- Host-reported: $442.83
- Repriced from token counts at base-tier list price: $442.68
- Difference (host minus repriced): $0.14, in the session for goal #2521, which used a model with a long-prompt price.
- Per session, host-reported: lowest $0.39, median $14.72, highest $39.74.
- Web searches recorded: none.

## Per model and token kind

These are token kinds, not causes. This baseline gives no cause ranking and draws no conclusion about what the biggest cause of cost is. Dollar figures are repriced at base-tier list price.

| model | token kind | tokens | repriced USD |
|---|---|---:|---:|
| claude-haiku-5-5 | input | 221,438 | 0.02 |
| claude-haiku-5-5 | output | 17,009 | 0.01 |
| claude-haiku-5-5 | cache read | 3,031,728 | 0.03 |
| claude-haiku-5-5 | cache write (5 min) | 174,435 | 0.02 |
| claude-haiku-5-5 | cache write (1 h) | 0 | 0.00 |
| claude-haiku-5-5 | all | 3,444,610 | 0.08 |
| claude-opus-5-6 | input | 180 | 0.00 |
| claude-opus-5-6 | output | 114,178 | 2.28 |
| claude-opus-5-6 | cache read | 14,189,434 | 2.84 |
| claude-opus-5-6 | cache write (5 min) | 1,600,231 | 8.00 |
| claude-opus-5-6 | cache write (1 h) | 0 | 0.00 |
| claude-opus-5-6 | all | 15,904,023 | 13.12 |
| claude-sonnet-5-6 | input | 706,909 | 1.41 |
| claude-sonnet-5-6 | output | 7,132,745 | 71.33 |
| claude-sonnet-5-6 | cache read | 1,123,305,425 | 112.33 |
| claude-sonnet-5-6 | cache write (5 min) | 64,536,493 | 161.34 |
| claude-sonnet-5-6 | cache write (1 h) | 20,765,864 | 83.06 |
| claude-sonnet-5-6 | all | 1,216,447,436 | 429.48 |

## Limits

- Totals are the host's own cumulative session totals, read from the last result event. That they survive a process restart, and that the rate card matches the host figure, were each checked directly on one session only. The never-decreases check covers only the result events read (at least two per session, or all of them).
- Repricing uses per-model session totals at the base price tier, so it is a lower bound for a model with a long-prompt price.
- Cause split and role split were not collected. They need every event of every session paged, per-call assistant events carry only a partial streaming output count, and whether subagent events are returned with their parent is unverified. This is not a claim that the source lacks them.
- Supervisor sessions are excluded. Unfinished, running and deleted sessions are absent. Sessions for other repositories are excluded. A session whose title does not match the rule (for example one naming a stage) is excluded.
- Subagent counts are the highest value of a counter seen in the results read. The counter reads 0 after some restarts, so a count is a floor.
- List price, not a bill. A small recent sample from one repository, not representative.
