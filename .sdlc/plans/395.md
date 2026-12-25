# Plan #395: budgets that hold and spend you can attribute

One PR, three slices in order: A record and readers, B headroom, C phase-boundary pause.
Inputs: `.sdlc/research/395.md` (BR-1..BR-19), `.sdlc/acceptance/395.md` (AC-1..AC-7). Read at HEAD 6ca178c.
All edits are in the goal worktree `.sdlc/work/395`.

## Decisions

**Q1, record with `action_log` unset or false.** Two kinds, `phase_cost` and `model_choice`
(`actionlog.LOCAL_DEFAULT_KINDS`), are written unless `action_log.enabled` is explicitly `false` (absent block
or key still writes). Every other kind keeps the strict `is True`. An explicit `false` is an opt-out and is
honoured for both kinds; doctor names it with the one-line fix. `model_choice` follows the same rule so AC-7's
"on every resolve" is met on a default install (`resolve` with a goal and `model_selection: auto`; when auto
is off there is no choice to record, and `resolve-phase`/`why` record nothing). It does not depend on
`journal.enabled`. The records are local and gitignored; nothing is sent. That needs one filter:
`work.py commit` calls `evidence_store.persist`, which today copies every action-log line into the goal branch
with no `action_log` check. So unless `action_log.enabled is True`, `persist` leaves local
`LOCAL_DEFAULT_KINDS` lines (and local lines that do not parse) out of the copy; lines already on the branch
are kept. With `enabled: true` the copy is as today, both kinds included (the operator opted in).

**Limits with `action_log` unset (state in `docs/action-log-and-ledger.md` and fix the `docs/upgrading.md`
`action_log.enabled` row):** only `log.py goal <id>` and `phase_report.py cost` show the new rows.
`log.py slots` still prints the off line; `log.py status` prints `active goals: 0` (no `claimed` row).
No other kind is recorded.

**Q2, how a paused goal resumes.** `phase_report.py start` refuses with exit 3 and starts nothing. The
slot then runs the existing gesture:

```
loop.py release .sdlc "$goal" "<reason>" --note "Paused at a phase boundary (budget)"
```

It never runs `record` or parks. Verified in code: `_release` (loop.py ~5971) returns the goal to pending
(GitHub: removes in-progress), releases the ledger claim, refunds the session slot, does not advance the
cursor, and keeps the worktree, work record, phase rows and agent marker. The same run's `next` answers
`BUDGET`. `--note` is used because the default comment says "claimed but not started", which would be false.

**What resume guarantees, and no more.** The goal is pending again with its work intact. It is NOT the
promised next pick: a later run (`loop.py start` resets `run_tokens`) picks by normal order and may serve
another goal first. When it is picked, `work.py start` reattaches and `loop.py phases` names the next step,
but it REFUSES a different session while the retained agent marker is alive (`work._blocked_by_a_live_foreign_agent`,
`loop.agent_alive`). That refusal ends when the pausing orchestrator process exits, or the marker goes past
the ledger lease TTL with no heartbeat; `loop.py agent-reclaim` clears it only once it reads dead. The same
session (same `$PPID`) is never refused. A resumed run may need a fresh `verify`. This wording goes into
`references/running.md`.

**Retro is never paused.** It can follow a landed PR, where a release cannot resume cleanly. `end` and `step`
are never refused.

**Pause** is opt-in (`budget.check_at_phase_boundary is True`), checks the existing ceilings only (not
headroom). It acts **only when the caller has a session run block**: `--pid` given, that session's marker
exists and `_session_read(marker)["run"]` is not None; then it reads `_session_cursor`. Otherwise it never
pauses. The checkout cursor is not used: it can hold an old `run_started_at` or accumulated `run_tokens` that
`release` does not reset, which would pause every phase for good. `loop.py start --session-pid` creates the
block (`/sigma-loop` and `--land`). Limit to document: supervised `/sigma-goal` (no `loop.py start`), a call
without `--pid`, and a `--pid` that does not match the session's are never paused.

**No pause once a PR is open.** When the goal's local work record has a non-empty `pr`
(`work._record(sdlc_dir, goal)`, no network), `start` never pauses: this covers the CI-repair `implement`
(`references/landing.md` ~227) and review-feedback cycles, and avoids releasing a goal that has an open PR.
The run finishes that goal and the ceiling applies at the next pick. So with `work` on, the pause acts only
on phases before `work.py pr`. An unreadable record counts as no PR. Document this limit.

**Other hosts of a phase start.** A `/sigma-loop` goal slot releases and ends the slot. A `--land` session
(also how sigma-orchestrate runs goals) releases and ends **failed (not started)** with the `PAUSED` line as
its reason: add that row to `skills/sigma-goal/references/land.md`'s ending table. orchestrate then records
it as stopped by its existing rule; no orchestrate code changes.

**Headroom** is `budget.start_headroom_tokens`, default 75000 when absent, applied only when `max_tokens` is
set. Refuse when `max_tokens - spent < headroom` (equal admits). `0` turns it off. Negative, boolean or
non-numeric values fall back to 75000 and the refusal says so. It is a flat floor, not derived from the
machine and not an overshoot guarantee: N concurrent picks each pass against the same remainder.
`max_tokens` below 75000 refuses every pick, also at zero spend; the refusal names the off switch.
It does not apply to `max_codex_raw_tokens`.

**One cost reader (#2019 reconciled).** `goal_cost.py` already sums `phase` end rows for `loop.py cost-report`,
`goal_cost.py report` and sigma-orchestrate. There is one aggregation and one dedupe rule, in `actionlog`:
`cost_records` yields one record per `phase_cost` row (last per `attempt`), plus one per `phase` end row whose
`attempt` matches no `phase_cost` row (older rows have none; they count as today, cost from their `cost`
string, tokens unknown). `cost_summary` totals those records and `goal_cost.goal_costs` calls it; its report
format, lanes and `not measured` rule are unchanged.

**Headroom gates picks and reservations only**, not the sweeps gate: that gate also holds the awaiting-merge
reconcile (#232), which closes already-merged goals and costs no model tokens. So a headroom `BUDGET` run
may still write labels and close merged goals; the #1468 comment there is updated to say so. A real ceiling
breach still stops the sweeps as today.

**`model_choice` in the action log, one writer per path.** `loop.py emit ... model_choice` (the subprocess
`predict.py resolve` already makes) also writes the action log, actor `agent` (the verb is CLI-reachable);
the pick path writes it in process, actor `loop`. The prose telling the agent to `loop.py log` it is removed,
so there are no duplicate rows. Both use the `LOCAL_DEFAULT_KINDS` gate (Q1), as do the existing
`lane-tier`, `escalate` and `loop.py log` writers of this kind. A later
prediction never displaces an escalated tier in `/sigma-log`.

**Other non-blocking.** `end` re-run: each row carries `attempt`, a hash of (goal, phase, agent id) for an
agent-id end that is not a Codex read (the subagent transcript is read whole, so a later read contains the
earlier one; this key survives `record` removing the marker); else (goal, phase, start epoch, agent id) with a
start marker; else (goal, phase, agent id, token counts). `cost_summary` keeps ONE row per attempt: the best
by rank (has `cost_usd` > has tokens only > neither), and the last among equal rank. Rows also carry `window`
(goal, phase, start epoch) and `agent_id`: an unmeasured row is dropped when the same phase has a measured
row for the same agent (and window, if it has one) or, with no agent id, for the same window. So a re-run
`end` on a stale marker never displaces or duplicates a priced row. `emit` writes to the action log only when the goal id is digits or an existing goal file;
`model_selection` off writes no row. `dispatched_tiers` (loop_session_model.py) is left unchanged: it already
counts predicted tiers when the journal is on. No contract bump: both records are local.

## Consumers of the new default-on rows

Every reader of the action log and of `INTERNAL_KINDS` (grep over `skills/` and `evals/`), for an install with
`action_log` unset. No path found sends the rows off the machine once A7 is in.

| Consumer | Treatment |
| --- | --- |
| `evidence_store.persist` (goal branch, pushed) | filtered unless enabled (A7). The only path off the machine found |
| `evidence_store.restore` | a local log holding only these rows counts as present. No change: unset installs put no phase log on a branch. Limit after switching `true` to unset: an older branch log is not restored over them |
| `retention._judge` | A6 |
| `goal_state_prune._terminal_stamp` | A8 |
| `goal_cost`, `phase_report.py cost` | intended readers; console only (orchestrate's cost line included) |
| `log.py` `active` / `slots` / `status` | no `claimed` row, so never active; off line and `active goals: 0` (Decisions) |
| `log.py` `goal`, `phase_kind`, `model_tier` | A3, A4 |
| `log.py` `newest_code_written` / `is_closed` / marker | unchanged: unset installs have no `recorded`; enabled installs already append a `phase` row after `phase_cost` |
| `tier_escalation` (`escalate`, `lane-tier`, shown tier) | only `escalated: ` rows raise a tier; on unset installs those are now kept, so an escalation is remembered. Intended; CHANGELOG says so |
| `loop_session_model.dispatched_tiers` (doctor, session start) | now counts predicted tiers on unset installs too, so its local line can change. CHANGELOG says so |
| `phase_gate`, `seal_tests`, `work.py`, `triage`, `footprint`, `loop._claimed_at`, `outcomes`, `doctor` dispatch rows | filter on other kinds or require `enabled`; unaffected |
| `hard_stop_guard.record_done_net` | reads `action`/`command` fields; neither kind has one |
| `evals/regression/record.py` (developer harness, not shipped runtime) | includes `phase_cost` in a run record through `INTERNAL_KINDS`, scrubbed; written to the operator's run directory. No change |
| `ledger` publish, `sync.py`, hooks | do not read the action log |

## Files

| File | Change | Responsibility |
| --- | --- | --- |
| `skills/sigma-loop/scripts/actionlog.py` | modify | kind `phase_cost`, `LOCAL_DEFAULT_KINDS` gate, `cost_records`, `cost_summary`, `format_cost_summary` |
| `skills/sigma-loop/scripts/retention.py` | modify | age rule for streams that hold only `LOCAL_DEFAULT_KINDS` |
| `skills/sigma-loop/scripts/evidence_store.py` | modify | keep local-default kinds off the goal branch unless `action_log` is enabled |
| `skills/sigma-loop/scripts/goal_state_prune.py` | modify | terminal stamp ignores local-default kinds |
| `skills/sigma-goal/references/land.md` | modify | ending row for exit 3 |
| `docs/upgrading.md` | modify | what `action_log.enabled` unset now records |
| `skills/sigma-loop/scripts/goal_cost.py` | modify | `goal_costs` reads through `actionlog.cost_summary` |
| `skills/sigma-loop/scripts/phase_report.py` | modify | write the row at `end`; `cost` verb; pause at `start` |
| `skills/sigma-loop/scripts/loop.py` | modify | `_budget_headroom_reason`, its two gates, `model_choice` to the action log (pick and emit), `ENFORCEMENT_GATES` rows |
| `skills/sigma-log/scripts/log.py` | modify | render `phase_cost`; `CODE_WRITTEN_KINDS`; escalated tier not displaced |
| `skills/sigma-model/SKILL.md` | modify | `emit` records both destinations |
| `skills/sigma-doctor/scripts/doctor.py` | modify | attribution escalation, budget default rows |
| `skills/sigma-init/templates/config.json.tmpl` | modify | two budget keys and note |
| `skills/sigma-loop/SKILL.md`, `references/running.md` | modify | exit 3 gesture; remove the manual `model_choice` log prose |
| `skills/sigma-goal/SKILL.md` | modify | exit 3 gesture |
| `docs/enforcement.md` | regenerate | never hand-edited |
| `README.md`, `docs/configuration.md`, `docs/running-the-loop.md`, `docs/action-log-and-ledger.md`, `CHANGELOG.md` | modify | keys, verb, record |
| `tests/test_gh_calls.py` (holds the `goal_cost` tests), `test_actionlog.py`, `test_phase_report.py`, `test_log.py`, `test_loop.py`, `test_model_predict.py`, `test_doctor.py`, `test_budget_caps_gesture.py`, `test_state_retention.py`, `test_evidence_store_2294.py`, `test_goal_state_prune.py` | modify | new tests |

No new module or file under `skills/`. Tests go into the existing files named below.

Design: one job per addition. `cost_summary` is pure over `read_goal` rows (formatting is separate), so
a later cross-goal rollup can call it without printing. Headroom is its own function rather than a branch
inside `_budget_resource_reason`, so the pause cannot inherit it and no third copy of the ceiling branches
appear. Scale: one row per phase attempt and per resolve; `cost` reads one goal's file. Retention: a goal
closed as `done` is pruned as today; a stream that holds only `LOCAL_DEFAULT_KINDS` rows (the default
install, which never writes `recorded`) is pruned by age alone (A6). Either way it needs no fresh owner
marker and no surviving goal branch, default 90 days, and the sweep runs on a `record done` or
`loop.py prune-state`. A surviving goal branch keeps the stream, as it does today. Document this.

## Test running (owner rule)

Implement and Review run ONLY the related test files. The full suite runs once, at the end, as the merge gate.
Runner: `$HOME/.sigma-venv312/bin/python -m pytest <files> -q`.

## Steps

Each step: write the test, run it and see it fail for the stated reason, write the code, see it pass.

### Slice A: record and readers

- **A1 (AC-1, AC-6).** Tests in `tests/test_actionlog.py` (gate cases) and `tests/test_phase_report.py` (end).
  Code: `actionlog.py` adds `phase_cost` to `INTERNAL_KINDS` with fields `phase, model, tokens_in,
  tokens_out, tokens, cost_usd, reason, attempt`, and `attempt` to the `phase` fields (the same value on both
  rows). In the SAME step `log.py` adds `phase_cost` to `CODE_WRITTEN_KINDS`, identical to `INTERNAL_KINDS`
  (`test_code_written_kinds_match_the_writers_own_list`), and to `BOUNDED_FIELDS`
  (`test_bounded_fields_are_a_subset_of_what_the_writer_actually_writes`); in `append`, this kind returns early only when
  `action_log.enabled is False` (the same test covers `model_choice`, via `LOCAL_DEFAULT_KINDS`). `cmd_end` calls `safe_append` BEFORE the existing `phase state=end` row (so
  the newest entry stays the phase row), also on the `uncredited_codex_budget` path and when usage is
  unavailable (then `reason`, no `cost_usd`). `model` is the observed models joined by `,`; all strings are
  whitespace-collapsed and capped so a newline cannot drop the row. `step` writes nothing. Further tests in
  `tests/test_phase_report.py`: `step` writes no `phase_cost` row; an uncredited Codex `end` (exit 2) still
  writes one; an unavailable `end` writes `reason` and no `cost_usd`.
- **A2 (AC-7).** Tests in `tests/test_actionlog.py`, `tests/test_phase_report.py`.
  Code: `cost_records(rows)` (pure; the rule under Decisions) and `cost_summary(sdlc_dir, goal)`, which returns
  per-phase and total tokens and USD plus priced and unpriced counts over those records (dedupe by the rank
  rule under Decisions). Test through the real gesture: `start`, priced `end`, then `end` again with a
  mismatched `--pid` (stale marker, `unavailable`), and `cost` still prints the priced figure. Corrupt lines and
  non-numeric values are skipped. `goal_cost.goal_costs` uses it (load `actionlog` as siblings are loaded),
  keeping `priced`, `ended`, `usd`, `lane`; the existing tests in `tests/test_gh_calls.py` stay unchanged. New
  tests there: `phase_cost`-only rows appear in `cost-report`; a re-run `end` counts once and an older
  phase row without `phase_cost` still counts. `format_cost_summary`
  labels a total with unpriced rows "at least" and prints an honest line for no rows.
  `phase_report.py cost <dir> <goal>`: exit 0, exit 2 on an unsafe goal id; add to `USAGE` and the
  unknown-verb message.
- **A3 (AC-6).** Test in `tests/test_log.py`. Code: `BOUNDED_FIELDS["phase_cost"] = ("phase", "model",
  "cost_usd")` (entry added in A1). Assert the `goal` view shows the row with `action_log` absent, and that it
  moves neither the displayed phase nor tier.
- **A4 (AC-7).** Tests in `tests/test_model_predict.py` (real subprocess), `tests/test_loop.py`, `tests/test_log.py`.
  Code, all without touching `predict.py`, so it still makes ONE subprocess and the `len(calls) == 1`
  assertions there stand unchanged:
  (1) `loop.py` `emit`, kind `model_choice`: after validation and before the journal-off return, call
  `actionlog.safe_append(..., "model_choice", actor="agent", model, signal)` under the goal-id check.
  Both tests run with `action_log` ABSENT and the journal off.
  (2) `_predict_model_choice_at_pick`: widen its pre-gate to `journal_on or action_log.enabled is not False`
  and add the same write with `actor="loop"`. With the journal off this adds one issue read per pick under
  `model_selection: auto`, default installs included; say so in the CHANGELOG.
  (3) Delete the manual `log ... model_choice` prose: `SKILL.md` ~86, `running.md` ~38-45 (goal level) and
  ~96-99 (step level: pass the goal id to `resolve-step`, which records it); update `sigma-model/SKILL.md`.
  (4) `log.py` `model_tier`: the newest row, unless an `escalated: ` row ranks higher, then that tier (copy
  the prefix and tier order; pin both against `tier_escalation` in the test).
  Run `tests/test_tier_escalation.py`, `tests/test_loop_session_model_1951.py`,
  `tests/test_model_choice_signal.py`, `tests/test_vocabulary_coverage.py`. They should pass unchanged; if one
  goes red only because it relied on an unset `action_log` dropping `model_choice`, set
  `"action_log": {"enabled": false}` in that fixture and name it in the PR. No assertion is weakened.
- **A5 (AC-4, AC-7).** Test in `tests/test_doctor.py`. Code: a "spend attribution" row. Escalate when the
  journal is off AND (`model_selection` is `auto` OR any `budget` ceiling is set), with the fix
  `"journal": {"enabled": true}` (local only); separately name `action_log.enabled: false` with its fix.
  A non-object `budget` block must not crash. The text says `journal`. The existing `action_log` status row
  (ON/off) also says that the two local kinds are still written when the key is unset.
- **A6 (AC-1, AC-6).** Tests in `tests/test_state_retention.py`. With `action_log` unset, run the real
  `phase_report.py end`, age the file (mtime and row `ts`) and its owner markers past the window, run
  `loop.py prune-state`: the stream is removed. Also: an old stream holding a `claimed` row and no `recorded`
  is kept, including when more than 8 KiB of `phase_cost` rows follow the `claimed` row.
  Code, `retention._judge`: (a) find `newest` as the newest `INTERNAL_KINDS` row OTHER THAN
  `LOCAL_DEFAULT_KINDS`, so a late `end` cannot unclose a done goal; (b) if the tail holds none, read the
  whole file: when every parsed row's kind is in `LOCAL_DEFAULT_KINDS`, skip the done condition and keep the
  other conditions (window, owner marker, branch); otherwise keep as "goal is not closed as done". Update the
  module docstring's condition 1.
- **A7 (AC-1, AC-6).** Test in `tests/test_evidence_store_2294.py`, in the same step as A1 or right after it.
  `action_log` absent: run the real `phase_report.py end`, then `work.py commit` (add the work record the
  fixture lacks). Assert the evidence `phase-log.jsonl` holds neither kind; a branch line already there stays;
  and with a clean worktree whose only local log rows are of these kinds (no witness, plan or before-run),
  commit still answers "nothing to commit". Code, `evidence_store._compose`, for `phase-log.jsonl` only:
  unless `actionlog.enabled(state.load_config(sdlc_dir))`, keep from `mine` only lines that parse as an object
  whose `kind` is not in `LOCAL_DEFAULT_KINDS`, filtering BEFORE the `not mine and not kept` return; when
  nothing is left and there is no `kept`, return `(None, "")`, never a bare newline (which would write a file
  and manifest).
- **A8 (AC-6).** Test in `tests/test_goal_state_prune.py`: `recorded result=done` followed by a `phase_cost`
  row stays terminal. Code: both `_terminal_stamp` call sites pass `INTERNAL_KINDS` minus
  `LOCAL_DEFAULT_KINDS`, consistent with A6. A tail full of `phase_cost` rows that pushes `recorded` out keeps
  the files (today's fail-toward-keeping).

### Slice B: headroom

- **B1 (AC-2).** Tests in `tests/test_budget_caps_gesture.py`, using `_live_session` and `_next`.
  Code: `_budget_headroom_reason(cursor, budget)`; call it after `_budget_resource_reason` returns nothing at
  the pick gate (~3318) and `_reserve_goal_slot` (~4311) only, NOT the sweeps gate (~3163); update that
  gate's #1468 comment. The stdout line stays the
  bare `BUDGET`; the reason (remaining, floor, `budget.start_headroom_tokens: 0` to turn off) goes where the
  existing reason goes.
  Existing tests with small `max_tokens` (`tests/test_loop.py` ~1101, 1133, 1181, 1395; any others that go red
  in the targeted files) get `"start_headroom_tokens": 0`; no assertion is weakened.
- **B2 (AC-4).** Tests in `tests/test_doctor.py`, `tests/test_docs_template_mismatches.py` files as needed.
  Code: `ENFORCEMENT_GATES` headroom row (enabled_by `budget.max_tokens`, setting
  `budget.start_headroom_tokens`); fix the existing ceiling row's "at a phase boundary" to "at a pick" (TD-1);
  doctor row printing value in force, default 75000, "flat value, not machine-derived", off switch, and the
  invalid-value fallback; template key and note; README ~368, `docs/configuration.md` ~69,
  `docs/running-the-loop.md`. Regenerate:
  `python3 skills/sigma-doctor/scripts/enforcement_table.py > docs/enforcement.md`.

### Slice C: phase-boundary pause

- **C1 (AC-3).** Tests in `tests/test_budget_caps_gesture.py` (two-run test) and `tests/test_phase_report.py`.
  Code: in `cmd_start`, after the `phase_gate.start_refusal` check and before the marker, ledger, action-log
  and board writes: if the key is `True`, phase is not `retro` and the work record has no `pr`, evaluate
  `loop._budget_resource_reason(loop._session_cursor(sdlc_dir, pid), budget)`; on a reason print to stderr
  `phase_report.py: PAUSED: <reason>. Nothing was started. Release, do not record or park: <command>` and
  return 3. The evaluation runs only when `pid` is given, `loop._session_marker_path(sdlc_dir, pid)` is a
  file and `loop._session_read(...)["run"]` is not None (Decisions). A meter or config error must not be swallowed into a false pause or a crash of `end`.
  Control for this clause, `test_pause_ignores_a_checkout_cursor_without_a_session_run`: `max_minutes` set, an
  old `run_started_at` in `STATE.md`, no session marker, `start --pid` exits 0. The off-by-default, retro and
  open-PR tests create a run block first, or they pass vacuously.
  Two-run test: `loop.py start --session-pid`, claim, `work`/marker setup as in the CLI, spend over the ceiling, `start` exits 3 with no
  `phase state=start` row, `release`, the goal file's status is `pending`, `next` answers `BUDGET`; `loop.py start` again, `next` returns the SAME
  goal, `loop.py phases` still lists the earlier phases, `start` exits 0.
  Order and other-session refusal are not asserted here (see Decisions). Second test in
  `tests/test_phase_report.py`: over the ceiling with `pr` set in the work record, `start <goal> implement`
  exits 0.
- **C2 (AC-4).** `ENFORCEMENT_GATES` pause row (enabled_by `budget.check_at_phase_boundary`); doctor row with
  default off and how to switch; template key; docs as in B2; `CHANGELOG.md` `## Unreleased` entries for all
  three slices; regenerate the table. Loop prose: one sentence in SKILL.md at the `phase_report.py` block
  ("`start` exit 3 = budget pause: release, never record or park; see running.md") and the command with
  `--note`, the slot-ends rule and the open-PR exemption in `references/running.md`; the
  `land.md` ending row. `skills/sigma-goal/SKILL.md`, at
  its `phase_report.py start` sentence: "Exit 3 is a budget pause: end the goal here with `loop.py release` (see
  `skills/sigma-loop/references/running.md`), never record or park." SKILL.md step 2 need not change. The A4 prose
  removal from `running.md` (counted in both the orchestrator and goal-slot budgets) pays for these; goal-slot
  has 42 spare tokens today. Trim further if needed; never raise a ceiling. Check:
  `python3 evals/skill_structure.py && python3 evals/phase_context_budget.py`.

## Red-run controls (run each, paste the red output in the PR)

Break ONE clause at a time, see the named test fail, restore.

| Guard | Break | Test that must go red |
| --- | --- | --- |
| retention age rule | require `recorded`/done for every stream | `test_retention_age_prunes_only_local_kind_streams` |
| retention rule scope | treat any stream without `recorded` as age-only | `test_retention_age_prunes_only_local_kind_streams` |
| retention reads past the tail | judge "only local kinds" from the 8 KiB tail | `test_retention_age_prunes_only_local_kind_streams` (long case) |
| priced row never displaced | plain last-wins | `test_cost_verb_prints_per_phase_and_total` |
| `model_choice` default-on | remove it from `LOCAL_DEFAULT_KINDS` | `test_resolve_records_model_choice_in_action_log` |
| pick pre-gate, unset | gate on `actionlog.enabled` (strict) | `test_next_pick_writes_model_choice_to_action_log_with_journal_off` |
| `step` writes nothing | add a `phase_cost` write to `cmd_step` | `test_phase_cost_rows_on_every_path` |
| uncredited Codex path | move the write inside `if not uncredited_codex_budget` | `test_phase_cost_rows_on_every_path` |
| unavailable row written | skip the write when source is `unavailable` | `test_phase_cost_rows_on_every_path` |
| unavailable row reason | drop `reason` | `test_phase_cost_rows_on_every_path` |
| headroom only on `max_tokens` | also apply it to `max_codex_raw_tokens` | `test_headroom_refuses_when_key_absent` |
| open-PR exemption | remove it | `test_pause_never_refuses_retro_end_or_open_pr` |
| AC-1 record | delete the `safe_append` in `cmd_end` (documented `end` gesture) | `test_end_writes_phase_cost_with_journal_off` |
| gate: unset writes | restore strict `is True` for `phase_cost` | `test_local_default_kinds_gate` |
| gate: false opts out | drop the `is False` return | `test_local_default_kinds_gate` |
| gate: exemption scope | exempt every kind | `test_local_default_kinds_gate` |
| newline sanitising | drop it | `test_end_writes_phase_cost_with_journal_off` |
| dedupe | drop it | `test_cost_summary_counts_an_attempt_once` |
| emit id check, digits clause | remove | `test_resolve_records_model_choice_in_action_log` |
| emit id check, goal-file clause | remove | same test (goal-file case) |
| emit id check, whole | remove | `test_resolve_prose_writes_no_goal_log` |
| headroom default | default 0 | `test_headroom_refuses_when_key_absent` |
| headroom at pick gate | remove call | `test_headroom_refuses_when_key_absent` |
| headroom at reserve | remove call | `test_headroom_refuses_slot_reservation` |
| headroom not at sweeps | add the call to the sweeps gate | `test_headroom_keeps_merge_reconcile` |
| cost-report reads `phase_cost` | restore `goal_costs`' own loop | `test_cost_report_reads_phase_cost_rows` |
| one dedupe rule, paired rows | count every phase end row | `test_cost_report_counts_an_attempt_once_and_keeps_older_rows` |
| older rows counted | drop unmatched phase rows | same test |
| pick-path write | remove it | `test_next_pick_writes_model_choice_to_action_log_with_journal_off` |
| pick pre-gate | restore `journal_on` only | same test |
| escalated not displaced | newest row only | `test_a_later_prediction_does_not_displace_an_escalated_tier` |
| no budget no-op | drop the `max_tokens` condition | `test_headroom_admits_without_budget_or_on_equal_remainder` |
| `<` boundary | change to `<=` | `test_headroom_admits_without_budget_or_on_equal_remainder` |
| zero off | treat 0 as absent | `test_headroom_admits_without_budget_or_on_equal_remainder` (zero case) |
| invalid value | treat invalid as off | `test_headroom_refuses_when_key_absent` |
| opt-in | drop the `is True` condition | `test_pause_is_off_by_default` |
| run block required | fall back to `_session_cursor` without the run-block check | `test_pause_ignores_a_checkout_cursor_without_a_session_run` |
| evidence filter | remove it | `test_commit_leaves_local_default_kinds_out_when_action_log_unset` |
| evidence filter, enabled scope | filter even when enabled | same test (enabled case) |
| evidence, empty result | return `b"\n"` instead of `(None, "")` | same test (nothing-to-commit case) |
| evidence, branch lines | filter `kept` as well | same test (branch-line case) |
| prune terminal stamp | pass all `INTERNAL_KINDS` | `test_late_phase_cost_row_does_not_unclose_a_done_goal` |
| retro exemption | remove | `test_pause_never_refuses_retro_end_or_open_pr` |
| pause order | move the check after the marker and start row | `test_paused_goal_resumes_in_the_next_run` |
| resume | make `release` skip `source.release` (status stays `in_progress`) | `test_paused_goal_resumes_in_the_next_run` |
| doctor, journal clause | ignore journal state | `test_doctor_escalates_unattributed_spend` (journal-on case) |
| doctor, auto clause / budget clause | remove each | same test (auto-only and budget-only cases) |

Controls with no failing test after the break mean the test is wrong; fix the test before going on.
Several cases share one selector (the 25 cap); each case is still broken on its own.

## Tests

- `tests/test_phase_report.py::test_end_writes_phase_cost_with_journal_off`
- `tests/test_phase_report.py::test_phase_cost_rows_on_every_path`
- `tests/test_phase_report.py::test_cost_verb_prints_per_phase_and_total`
- `tests/test_state_retention.py::test_retention_age_prunes_only_local_kind_streams`
- `tests/test_budget_caps_gesture.py::test_headroom_refuses_when_key_absent`
- `tests/test_phase_report.py::test_pause_never_refuses_retro_end_or_open_pr`
- `tests/test_actionlog.py::test_local_default_kinds_gate`
- `tests/test_actionlog.py::test_cost_summary_counts_an_attempt_once`
- `tests/test_log.py::test_goal_view_and_slots_render_phase_cost`
- `tests/test_model_predict.py::test_resolve_records_model_choice_in_action_log`
- `tests/test_contract_generation.py::test_vocabulary_generated_from_ledger` pin: green on the base
- `tests/test_doctor.py::test_doctor_escalates_unattributed_spend`
- `tests/test_doctor.py::test_doctor_prints_budget_defaults_and_off_switches`
- `tests/test_budget_caps_gesture.py::test_headroom_admits_without_budget_or_on_equal_remainder` pin: admitted today
- `tests/test_budget_caps_gesture.py::test_headroom_refuses_slot_reservation`
- `tests/test_budget_caps_gesture.py::test_headroom_keeps_merge_reconcile`
- `tests/test_gh_calls.py::test_cost_report_reads_phase_cost_rows`
- `tests/test_gh_calls.py::test_cost_report_counts_an_attempt_once_and_keeps_older_rows`
- `tests/test_loop.py::test_next_pick_writes_model_choice_to_action_log_with_journal_off`
- `tests/test_log.py::test_a_later_prediction_does_not_displace_an_escalated_tier`
- `tests/test_budget_caps_gesture.py::test_paused_goal_resumes_in_the_next_run`
- `tests/test_phase_report.py::test_pause_is_off_by_default` pin: no pause exists today
- `tests/test_phase_report.py::test_pause_ignores_a_checkout_cursor_without_a_session_run` pin: no pause exists today
- `tests/test_evidence_store_2294.py::test_commit_leaves_local_default_kinds_out_when_action_log_unset`
- `tests/test_goal_state_prune.py::test_late_phase_cost_row_does_not_unclose_a_done_goal` pin: `phase_cost` is not a code-written kind today

## Unchanged files to run

Contract and ratchet files run unchanged: `tests/test_enforcement_table.py`, `tests/test_config_discoverability.py`,
`tests/test_docs_template_mismatches.py`, `tests/test_docs.py`, `tests/test_skill_structure.py`,
`tests/test_phase_context_budget.py`, `tests/test_contract_generation.py`, `tests/test_ledger_contract.py`,
`tests/test_no_direct_gh.py`, `tests/test_no_direct_gh_prose.py`, `tests/test_log_rotation.py`,
`tests/test_phase_report_pid_gesture.py`, `tests/test_loop.py`, `tests/test_run_cursor_955.py`,
`tests/test_context_handoff_2027.py`, `tests/test_tier_escalation.py`, `tests/test_loop_session_model_1951.py`,
`tests/test_model_choice_signal.py`, `tests/test_vocabulary_coverage.py`, `tests/test_orchestrate_docs.py`,
`tests/test_evidence_paths_2341.py`, `tests/test_evidence_cwd_2354.py`.

## Reuse

- RU-1: A1, `phase_cost` is a new kind through the existing `actionlog.append` / `safe_append`.
- RU-2: A1, `cmd_end` passes on what `collect_phase_usage` already returned; no second collection.
- RU-3: A2, extends `goal_cost.py`'s aggregation: the one rule moves to `actionlog.cost_summary` and `goal_costs` calls it.
- RU-4: B1, headroom sits beside `_budget_resource_reason` and reuses its spent figure and gates.
- RU-5: C1, the pause is a second refusal in `cmd_start`.
- RU-6: A4, the existing `emit` subprocess and pick-time record gain an action-log write.
- RU-7: A5, B2, C2, rows next to `_budget_enforcement_state`.

## Test map

- AC-1: `tests/test_phase_report.py::test_end_writes_phase_cost_with_journal_off`
- AC-2: `tests/test_budget_caps_gesture.py::test_headroom_refuses_when_key_absent`
- AC-3: `tests/test_budget_caps_gesture.py::test_paused_goal_resumes_in_the_next_run`
- AC-4: `tests/test_doctor.py::test_doctor_prints_budget_defaults_and_off_switches`
- AC-5: `tests/test_contract_generation.py::test_vocabulary_generated_from_ledger`
- AC-6: `tests/test_log.py::test_goal_view_and_slots_render_phase_cost`
- AC-7: `tests/test_phase_report.py::test_cost_verb_prints_per_phase_and_total`

## Risks

- Default-on headroom changes pick behaviour on upgrade, and refuses all picks when `max_tokens` < 75000.
- The pause cannot act after `work.py pr`; spend can exceed the ceiling by the rest of that goal.
- The pause never acts without a session run block (supervised `/sigma-goal` included). Document it.
- Default installs now create `.sdlc/state/log/<goal>.jsonl` files (two kinds, local, gitignored).
- A paused goal can be refused to another session, or wait behind other goals (Decisions Q2). Document it; do
  not clear the marker in `release` (#1391).
- `cost-report` and the orchestrate cost line now include goals that only have `phase_cost` rows.
- Unpriced or unfed phases never count, so neither gate trips on a host that reports no tokens.
- Open PRs #2528 (loop.py, docs) and #2534 (docs, CHANGELOG) may conflict; rebase before merge.
- No added line contains the old name for the journal; shipped text says "the predecessor"; nothing from
  the private-side folders; no new `gh` call site.

## Definition of done

1. All tests under `## Tests` were seen red (or are pins) and now pass; the control table's red runs are in
   the PR.
2. The related files above pass: `$HOME/.sigma-venv312/bin/python -m pytest <those files> -q`, 0 failed.
3. `python3 skills/sigma-doctor/scripts/enforcement_table.py | diff - docs/enforcement.md` prints nothing.
4. `python3 evals/skill_structure.py && python3 evals/phase_context_budget.py` exit 0, ceilings unchanged.
5. The added lines of `git diff origin/main -- . ':(exclude).sdlc'` contain, in any letter case, no occurrence of the predecessor's former name for the journal settings (the word AC-7 forbids).
6. Once, at the end: the full suite passes; `test (3.10)` and `test (3.12)` are green on the current PR head
   before `work.py merge`.
