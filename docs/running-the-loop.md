# Running the loop

How Sigma runs a goal: the two modes, the seven phases, and model selection. Back to the [README](../README.md).

## Two ways to run: interactive or autonomous

Both modes drive the **same seven phases** per goal — they differ in who's in the loop and what
happens at a checkpoint. The repo-scoped prompt hook underpins both.

### `/sigma-goal <goal>` — interactive

One goal through the engine, **pausing for your approval at each gate**. Take a goal from
`.sdlc/goals/` (preferred — so it's tracked) or inline text, then walk Goal → Research → Plan →
**Plan-Review** (via `sigma-plan-review`; recorded, and the loop refuses `done` without it) → Implement (test-first) → Review (evidence
before "done"). It does **not** auto-proceed past checkpoints — you approve each one. The outcome is
recorded to `.sdlc/` (`done`, or `parked` with a reason) so it shows in `/sigma-status`.

### `/sigma-goal <N> --land` — one named goal, unattended

The same run with nobody in the loop, for ONE GitHub issue you picked — built for starting one
Claude Code cloud container per issue. It selects through the loop's own picker scoped to N
(`loop.py next --land N`), so N is taken only when `/sigma-loop` would take it: open, labelled
`sdlc:goal`, not parked, blocked, in progress or awaiting merge, with no open prerequisite and no
live claim held by another run. It then runs `/sigma-loop`'s own per-goal steps for N — the phase
subagents at the resolved tier, Plan-Review, review and verify, then the landing path (commit, PR,
post-PR review, merge) — with no gate pauses, and parks wherever the loop would park.

> **While a `--land` run is active, no goal other than the one it names may be picked, and no other goal is written to.**

Four exceptions, named in the skill: the ledger watcher (`ledger.enabled`), whose sweeps are its
own; new issues the run files through `handoff.py`; and, with `backlog_check.enabled`, the
pre-check's resolution of N's own blockers; and, when N closes, the release of its dependents (the open
`sdlc:blocked` goals that name N, only when every dependency they name is closed, never a parked goal): each
loses `sdlc:blocked`, gets one audit note and, when a board is active, has its card moved to Ready, and N itself
loses `sdlc:blocking`
(prose plus a behaviour test, not a code gate: `record done` sees no `--land` scope). The run ends in exactly one of **merged**, **parked** (the reason is posted on the
issue; "awaiting merge" is reported as parked too, with its reason) or **failed** (reason given;
"not started" when the pick did not take N), and its final message says which. It needs
`work.enabled: true` and `work.auto_merge` of `protected` or `always`, and refuses up front otherwise.
Details: `skills/sigma-goal/references/land.md`. Unmeasured in a real cloud container: fakes only.

### `/sigma-loop` — autonomous

Pulls the backlog — local `.sdlc/goals/` files or [GitHub issues](backlog.md#your-backlog-local-files-or-github-issues) —
and runs **each goal autonomously** through the same phases, one dispatched subagent per phase, each bracketed
by `phase_report.py` (banner and cost line) and recorded in the action log; `loop.py phases <dir> <goal>` shows
what is recorded and the next step. A trivial goal can waive research and retro only
(`loop.py waive-phases`, recorded and visible); more phases mean more spend, so measure it on your own goals. Anything
that needs a human is **parked to `.sdlc/state/review-queue.md`** and the loop continues — it parks,
it does not force. It parks on:

- a hard checkpoint / a decision only you can make,
- an **irreversible or expensive action** (deploy, delete, overwrite, spend, migrate) — its
  instructions ask the agent to park it rather than run it unattended (advice: no code reads `gates.irreversible_actions` unless `rulebook.hard_stops.enabled` is true, default false, where it is the legacy alias for the class toggles;
  that advice is about the agent, and two things Sigma's own code does are outside it because each is bounded by
  construction: the lease-protected force-push of a unit branch, and, only once you enable upkeep, the removal of old
  backup refs under Sigma's own backup namespace; see `docs/branching-model.md` section 13b),
  unless you opted in (`spend_approval`, off by default) and wrote a single-use
  `sigma:spend-approved=<label>` line as the first line of that goal's issue body, which
  `loop.py spend-approval` checks, audits and then honours once (a per-use go-ahead, not a spend cap; the check is on who opened the issue, so any repo writer could add the marker to it),
- a hard failure it cannot resolve — recorded as **`failed`** (needs a fix), distinct from
  parked (needs a decision), so the review queue separates the two.

It halts on the **per-run budgets** (`config.json` → `budget`) — `max_iterations`, `max_minutes`
(wall-clock from the session's own `start`), `max_tokens` (cost-equivalent tokens from fully priced
Claude phase reports or explicit `loop.py spend`), and `max_codex_raw_tokens` (measured Codex phase
input + output tokens, including cached input; the reported cached and reasoning subsets are
already inside those two and are never added again). The two token counters use different units and never
mix. Codex's token ceiling is a **phase-boundary admission stop**, not a quota or billing cap: it
checks the next pick after measured phases finish and does not include orchestrator or unmeasured
turns. Keep `max_minutes` and a goal-count ceiling for those gaps. A run, and so every budget, belongs
to the session that started it: the token ceilings count the phases (and `loop.py spend <dir>
<tokens> <goal>` reports) of goals that session holds, and spend that names no goal, or a goal no
live session holds, is charged to every live session, so it over-counts rather than escapes a
ceiling. Another session's `start` in the same checkout neither resets nor inherits them, so **N
concurrent sessions may together spend N x each ceiling** — the same as N sequential runs. Size the
ceilings with that in mind if you run sessions side by side. Each key enforces only when set;
an absent/zero key enforces nothing. When a Claude model is absent from the rate card, every phase
end warns that `max_tokens` did not count its turns and `/sigma-doctor` reports the same coverage
gap. Independently,
a NEW `handoff.after_goals` ceiling (default 20, ON even when the
key is absent — see `config.json.tmpl`) stops the ORCHESTRATING session itself after that many
goals and hands off to a fresh one, so its own context never keeps growing across an unattended
drain. It also hands off once the session's own measured context (Claude Code and Codex) reaches
`handoff.after_context_tokens`, by default derived as 3x its first-pick context and capped at 45%
of the host window; `enabled: false` opts back into the old behaviour. Goal-count limits retain their count
throughout one session, including refills; a new session resets them. A stopped run is
resume-safe (a budget stop, re-run, picks up
where it left off).
**Overnight without babysitting:** `python3 <installed-sigma>/skills/sigma-loop/scripts/supervise_daemon.py .sdlc` wraps the
loop in a zero-polling supervisor — blocked while a session runs, and on exit it classifies the
tail: loop finished → stop; per-run budget → relaunch; **usage-limit exhaustion → sleeps until the
stated reset time (+ jitter) and relaunches**; unknown crash → capped escalating backoff. Stop it
any time with `touch .sdlc/state/supervisor.stop`. (Sleeping *machine* ≠ sleeping process — on a
macOS laptop run it under `caffeinate -is`.)
**Compaction safety net (#2028).** The supervisor and `autowatch.py`'s drive set
`CLAUDE_CODE_AUTO_COMPACT_WINDOW` in the launched session's environment only when
`handoff.after_context_tokens` is set and you have not set the window yourself (the env var, a
`--autocompact` flag in the command, or `autoCompactWindow` in your user, project, local or
file-based managed settings; MDM and server-managed policy cannot be detected). The value is
`max(2 x after_context_tokens, 420,000)`, set only below 900,000; otherwise nothing is set and the
host's own threshold applies. Subagents and nested `claude -p` inherit the variable, which is why
the 420,000 floor exists: it is the measured p99 subagent peak (411,359 tokens over 6,906 subagent
transcripts). After any compaction the SessionStart hook re-injects Sigma's rules and the live
slot block, supervised runs included. Measured in temp-dir tests only, not in a live compaction.
For Codex, follow the [Codex-only opt-in migration](codex-autonomy.md) first; it verifies the enabled
Codex plugin and launches a fresh Codex session without changing Claude's installation.
Run **`/sigma-status`** any time for backlog counts (pending / in-progress / done / parked / failed) + whether the
review queue needs attention.

### Start headroom

A new goal also needs room under `max_tokens`: with less than `budget.start_headroom_tokens`
left in the run (75,000 unless set; a flat value, not derived from the machine) the pick answers
`BUDGET` and nothing is claimed. It is a floor, not a guarantee against overshoot. A `max_tokens`
smaller than the floor starts no goal at all. `0` turns it off.

### Stopping inside a goal

By default a ceiling is checked when a goal is picked, so a goal that has started runs to its end.
With `"budget": {"check_at_phase_boundary": true}`, `phase_report.py start` also checks it: over a
ceiling it writes nothing, exits 3 and prints the `loop.py release` command that returns the goal to
the queue. Its limits:

- It acts only inside a session run (`loop.py start`), so a supervised `/sigma-goal` is never paused.
- Once the goal has a PR it is left to finish, and `retro` always runs.
- The next run resumes the goal from its dossier, plan and worktree. With `action_log.enabled` on,
  `loop.py phases` also names the next step. It may need a fresh verify.
- While the goal's retained agent marker is alive another session is refused it;
  `loop.py agent-reclaim` applies only once that agent is dead.

| | `/sigma-goal` (interactive) | `/sigma-goal <N> --land` (unattended) | `/sigma-loop` (autonomous) |
|---|---|---|---|
| Scope | one goal | one named GitHub issue, only if the loop would pick it | the whole `.sdlc/goals/` backlog |
| At a checkpoint | pauses for you | parks it, and the run ends | parks to the review queue, continues |
| Approval | every gate | only what it parks | only what it parks |
| Stops on | goal complete / you stop | merged, parked or failed (named in its final message) | backlog empty, per-run budget, or a context hand-off (then resumes fresh) |
| Context bounded across goals | not yet — see issue tracker for the follow-up | one goal per run | the session hands off at 20 goals (`handoff.after_goals`) or once its measured context reaches the threshold (`handoff.after_context_tokens`, by default 3x its first-pick context, capped at 45% of the host window); Cursor has no meter and uses the goal count; post-change token measurement pending |
| Irreversible action | asks you | as `/sigma-loop` | asks the agent to park it (advice; a code check only when `rulebook.hard_stops.enabled` is true) |

`/sigma-goal` (without `--land`) claims its own named goal directly with `loop.py claim`, never
through `loop.py next`/`next-batch`, so the hand-off ceiling above does not reach it — a human re-running `/sigma-goal` many times in one
long conversation can still grow that conversation's context unbounded. Tracked separately, since
`/sigma-goal`'s own approval-gated, single-goal design needs a different answer than an autonomous
loop's does, not merely the same mechanism wired in.

## Hand-off: who starts the next session

When `loop.py next` or `next-batch` returns `HANDOFF`, it prints a **successor brief** on stderr,
built from local files and the call's own flags: the resume command with this run's `--feature` and
`--label`, the live slots (`log.py slots`, verbatim), and the open decisions. Stdout stays the bare
`HANDOFF`. The retiring session finishes its live goals; the brief reads the same on every host.
Who acts on it depends on the host:

- **Unattended, any host with a CLI:** `supervise_daemon.py` relaunches a fresh session by itself
  (it relaunches bare `/sigma-loop`, without `--feature`/`--label`).
- **Claude desktop app, attended:** an optional *supervisor session* that holds no goal state. When
  woken it reads the brief and the live slots, proposes the successor as a one-click card, and
  replaces itself the same way when its own meter crosses its threshold. A card is the only form the
  app allows on a turn another session's note or an event started: Omega's supervisor transcript
  (2026-10-24) shows 10 launch attempts, none started unattended; one was refused outright with
  "Start sessions only on the user's own words". Measured once, on that transcript; not re-run.
- **Cursor and other hosts:** a person or a scheduler starts the next session from the brief.

The attended supervisor, on each wake:

```
python3 <installed-sigma>/skills/sigma-log/scripts/log.py slots .sdlc
python3 <installed-sigma>/skills/sigma-loop/scripts/loop.py meter .sdlc --baseline <first-reading>
```

Without `--baseline`, `meter` reads the `first_pick` in this session's own heartbeat when there is one
(the output says `derived from heartbeat first_pick`); `--baseline` overrides it, and with no heartbeat the
output is `threshold=none (no baseline)` as before.

`loop.py meter` is read-only: it prints this session's context, its hand-off threshold with its
origin, and `verdict=under|over|unknown`. It picks, claims and records nothing, apart from the
bounded timing row every `loop.py` call writes under `.sdlc/state/time/`. `<first-reading>` is the
`context=` value from the supervisor's own first wake (it never picks, so it has no recorded first
pick). On a brief, propose its resume line as a new session; at `verdict=over`, propose its own
successor the same way and stop. It never calls `next` and never claims.

The pattern is cheap only if nothing wakes the supervisor. Omega's long-lived supervisor peaked at
966,234 tokens, read 575.5M cached tokens and was woken 360 times by child notes. So:

- Orchestrators message the supervisor **only at hand-off**, once, with the brief.
- Goals inside an orchestrator run **as subagents**, never as separate sessions, so their progress
  never wakes it.
- The meter is valid only in a **top-level** session. A subagent's shell inherits its parent's
  `CLAUDE_CODE_SESSION_ID`, so its reading is the parent's: never run `loop.py meter` from a
  subagent.

Nothing detects the desktop app: no documented signal tells it from the CLI. The undocumented
`CLAUDE_CODE_ENTRYPOINT=claude-desktop` exists, and Sigma does not read it.

## The seven phases

Each phase runs via one of Sigma's own `sigma-*` skills, on every host.

1. **Goal** — restate the objective as one concrete, checkable goal. For feature/creative work, this
   is where you explore intent and requirements first.
   → *executor:* `sigma-brainstorm`.
2. **Research** — map the blast radius: affected files, existing patterns, constraints, prior art —
   then size the goal into a lane (`small`/`medium`/`large`) from what was actually measured, so small
   goals skip the ceremony they don't earn. Research also records what the goal can reuse and how each
   criterion will be tested: see [reuse and test design](reuse-and-test-design.md).
   → *executor:* **`sigma-research`** (Sigma's own).
3. **Plan** — write the plan: steps, files, tests, and a definition-of-done. Size it against real
   throughput with **`/sigma-velocity`** (measured git pace), not "this feels like weeks." The plan must
   cite every reuse decision and map every criterion to a test: see [reuse and test design](reuse-and-test-design.md).
   → *executor:* `sigma-plan`.
4. **Plan-Review** — adversarially review the plan **before** any edit: verify each claim against the
   real code, stress-test what breaks after it ships, check scope/fit, and (vision-first) check it
   against your strategy. The skills ask the agent never to skip it. In the loop it is also checked: `gates.phase_record` (on in a fresh `/sigma-init`) makes `loop.py record done` and `work.py merge` refuse a goal with no approved plan-review (recorded through `work.py record-plan-review`, which binds it to the exact plan bytes; the gate needs `action_log.enabled`), and the opt-in `gates.plan_review.enabled` (off by default; needs `work.enabled`) additionally refuses the push in `work.py pr`. Interactive work that never calls `record done` or `work.py merge` is asked, not gated; the record is agent-written, so it proves a verdict was recorded, not who reviewed. Sigma owns this step.
   → *owned by* **`sigma-plan-review`** (Sigma's own).
5. **Implement** — build test-first and execute the plan step by step.
   Before implement starts, record the before run on the unchanged code: `before_run.py record <sdlc> <goal>`. It runs what `loop.py verify` runs for the goal (the declared verify command, or, on a feature base unless `verify.affected.enabled` is `false`, its selection over the planned files that already exist), through the same trust (git-local grant or the operator's environment approval), resource guard and timeout, and keeps the base commit, the exit status and, where pytest's summary can be read, the failing ids. A red run is a valid baseline. With `gates.phase_record` on, `phase_report.py start … implement` refuses without the record and prints the command. It rejects a run when, before it starts, anything but `.sdlc/`, `.gitignore`, documentation or newly added test files differs from the base; what the run itself rewrites (a lockfile, a snapshot) is listed in the record as `touched` (with work off the base is HEAD: a run taken AFTER a change was committed is accepted, so the before run proves nothing about work already committed; an earlier goal's uncommitted work must be committed first; before recording again, check a rewritten tracked file with `git diff -- <file>` and restore it with `git checkout -- <file>` only if you did not edit it, and ignore or delete test output). Typed reasons: `no-git`, `no-verify-command`, and `run-failed` through `--cannot-run "<why>"`, accepted only after the run really did not finish (timeout, guard refusal, exit 126/127, a signal, including a shell's 128+N). An exit above 128 is ambiguous: a shell reports a child killed by signal N as 128+N, which looks the same as a process that exits with that code (`exit 137`, a failure count), so the refusal names the code, says the runner cannot tell the two apart, and offers the way out (rerun if it was killed, make the runner exit 1 on failures, or `--cannot-run`); a negative code is reported as a direct signal, and the row records `exit_reading` (`signal`, `signal-or-exit`, `not-run`). The set of codes that count is unchanged. `before_run.py compare <sdlc> <goal>` re-runs the same thing afterwards: exit 1 on a new failure, 3 when it cannot tell; it is a command, not a gate. With `work.enabled` on and no work record for the goal (and no goal worktree on disk), `before_run.py record` refuses and prints the `work.py start` command: without the record there is no base, so the run would be a full suite in the shared checkout and affected-only could not apply (#2442). The record reaches a fresh container only after `work.py commit` and a push. A long run has no `wait-call` receipt.
   Record the red with `loop.py red <sdlc> <goal>` once the planned tests fail (selector-only, no full verify), then code, then `loop.py verify` for green, then `work.py pr`. A `## Tests` bullet may also be `` `runner: path > suite > test` `` for a runner configured at `tests.runners.<name>` (e.g. vitest; see [configuration](configuration.md)); it needs the git-local grant, and its red is a nonzero exit (confirmed by the runner's `red_pattern`, else recorded as weaker). Red must be on the final test bytes: edit a test and record red again. `red` exits 1 when nothing is red, no assertion failure was recorded, or only some planned nodes are red (the PR gate needs every node), 2 when refused, 6 while a verify runs. It writes no verify evidence; the full verify is still required for green. Only a planned test that did not exist on the base owes a red (judged from the base's file text, so a test added to an existing file counts); an id that cannot be judged (parametrised, class member, imported or decorated name, unreadable base) owes one too, and the `red` line names both sides. The plan is saved with the other goal evidence on the goal branch, and `phase_report.py start review` refuses when the plan is absent but the goal's records show it had one.
   **No-progress park.** `loop.py verify` compares each red run with the one before. Three in a row with the same failure and nothing changed between them park the goal: verify records it itself (`--qkind failing_check`, with the signature and the three attempts), prints `PARKED exit=7`, and you do not run `loop.py record` again; take the next goal. A changed file (or, with no base ref, a new commit), a different failure, a pass, or a `record` of `done`, `failed` or `parked` starts the count again (`record ... review` does not, nor does a park that did not land); a timeout, a signal or exit 126/127 neither counts nor resets it. The count lives in `state/verify/<goal>.json`, so it survives a session restart but not a fresh container. What the park publishes: the failing test ids (at most 10), and no output lines. The parameter part `[...]` of an id is not shown (`[…]` stands for it) and home-directory paths and recognised secrets are redacted; other names in an id, including a path outside a home directory, are published as they are. Limits: edits and commits inside a submodule or a nested repository read as an unchanged diff once it shows as changed, so they do not reset the count; a base change to a file the goal also changes resets the count; an edit made while a run is in progress is read as that run's output, and output written by hand between runs (an untracked, unignored file) reads as a change; with failing test ids only the ids are compared, not their messages; if the park does not land (the line says so) each further identical run tries again and repeats the ledger entry and comment. Not measured: a real GitHub park from verify, Cursor, Codex.
   → *executor:* `sigma-implement`.
6. **Review** — code-review the diff for real findings, then verify every claim with evidence before
   declaring anything done.
   → *executor:* `sigma-review` + `sigma-verify` (optional extra: `/code-review`).
7. **Retrospective** — surface the structural + product debt the fix left behind, grade
   intent-vs-shipped, and route each durable lesson to the right store (advisory).
   → *executor:* **`sigma-retro`** (Sigma's own).

## Cost per merged goal

```sh
python3 <installed-sigma>/skills/sigma-loop/scripts/phase_report.py cost --all .sdlc [--batch <name>]
```

A read-only report from this machine's records: per merged goal the cost, `parks`, `send-backs`,
`escalations`, `review rounds` (plan and code) and `first verify`, then the priced total, merged goals and average per complete goal for
each host. `--by goal|host|model` prints one breakdown; `--window N` keeps goals merged in the last N
days; `--batch <name>` keeps one orchestrate batch and adds its supervising session. It writes nothing
and calls no model or GitHub.

**Which goals count.** A goal is merged when the journal or the action log says so: a `merge_observed`
event, a `merged` record, or a `done` record together with a pull request sign. A goal the two cannot
decide reads `unknown` with the reason. Without `journal.enabled: true` costs read unavailable, and the
merged set and counters come from the action log.

- **No price is guessed.** An attempt with no price (or partly priced, or a phase that started and
  never ended) counts as `unpriced` and is in no dollar total. A goal with no price reads
  `unavailable`, never `$0.00`.
- **Averages use complete goals only**, because an incomplete goal's subtotal leaves out its unpriced
  attempts.
- **The host is inferred from the model name**: `claude-*` is Claude, `gpt-*` and `codex-*` are Codex,
  anything else reads `unknown`, and Cursor is never named. Codex phases read unpriced until #1666.
- **Not lifetime totals.** The journal keeps about 30 days and drops whole files, so a retained goal
  can be missing its early attempts and still read complete.
- **Two known double counts, not reconciled**: a `loop.py spend` that restates a measured attempt, and
  re-running a `phase_report.py end` that had no start marker, which writes a second id-less pair that
  is summed twice. Re-running a `start` also leaves an unpriced attempt that never ran.
- **Re-running a successful `end` from another session or process** (without `--agent-id`) reads the
  start marker as stale and writes a second, unmeasured end, which marks the goal incomplete.
- **An end without an `attempt_id`** takes a `spend` row of its goal and phase only when the input
  and output token counts match.

**Limits of the merged set and counters.**

- This machine's records only; a log resumed in another container can be partial.
- Counters are the records found, and pairing plan reviews and code reviews can undercount. The
  figures are as of the read and may include work outside one batch.
- A code review `approve` and a `post_review` approval with no real verify run between them count as
  one round, even when they were two (the same for two blocking ones).
- Parks include dependency blocks. An unverified first test run reads as a pass, and a run that passed
  with known flakes reads as a fail. A `post_review` unblock writes a passing verdict, so it counts as
  a code review round.
- A confirmed merge recorded first as parked because `source.complete()` raised (#1201), then as
  `done`, reads `unknown` unless a `merged` or `merge_observed` record exists. A park followed by a
  hand merge also reads `unknown`.
- A `done` written before #232 could follow an armed, unmerged pull request. A `done` passes without
  the merge read when the work record is missing.
- A date taken from `done` is when it was observed, not when the merge happened.

**The batch's supervising session.** `/sigma-orchestrate` records the session with
`batch_state.py supervisor`; the report prices that session's Claude transcript (with its subagents)
from the recorded start. Spend before the record (preflight) is not included. Goal sessions are
separate sessions, so they are not in that transcript. An unreadable (torn or non-JSON) line, a turn without a readable timestamp, or a turn with unreadable token counts marks the figure incomplete (tokens read unavailable when no turn
is readable). A Codex supervisor shows tokens and `cost unavailable (no OpenAI rates)`, marked incomplete when a usage row or a rollout line is unreadable;
Cursor reads unavailable. On a cloud supervisor, goals that ran in other containers have no record
here and are listed as unavailable.

Measured on a 4-core Linux container with generated journals, before the action log was read as well:
0.23 s for 10,000 rows and 1.4 s for 100,000. The action logs and `--batch` are not timed. It is one
linear scan that holds every retained row in memory. Tested offline on written records only; not run
against a real project's journal or a real batch.

## Match the model to the goal (optional)

A one-line rename doesn't need Opus; a schema migration shouldn't run on Haiku. Set
**`model_selection: auto`** in `.sdlc/config.json` and `/sigma-loop` **predicts a tier per goal** —
`haiku · sonnet · opus · fable` (`fable` only if `model_selection_max_tier` is raised; the default is `opus`) — from the goal text (deterministic regex, zero-dep), then runs that
goal's phases at it inside a subagent (the session can't switch its own model). Conflicts resolve
**upward**, so a hard goal is never under-powered, and a review send-back a tier cannot converge raises it one
rung (`loop.py escalate`) instead of parking. Off by default; run **`/sigma-model "<goal>"`** any
time to see the recommended tier. `/sigma-goal` also dispatches each phase at the selected tier
when subagents are available. Claude accepts the tier alias; Codex resolves it to an exact model ID
and reasoning effort before dispatch, checks the observed phase rollout, and uses a plugin-versioned
map. `model_host_overrides.codex` can choose a release-approved ID; a changed catalog needs a plugin update, never an arbitrary model string or portable tier such as `sonnet`.

### The loop session's own model

The session that runs `/sigma-loop` spends its model on every orchestration step, however cheap the
goal's phases are. Choose it with **`loop.session_model`** in `.sdlc/config.json` (letters, digits, `.`,
`_`, `-` only; anything else is refused with exit 2). The supervisor (`supervise_daemon.py`) passes it as
`--model` when `SIGMA_CLAUDE_CMD` is not set; with `model_selection: auto` and no key it defaults to
`sonnet`, and with neither it adds no flag. An explicit `SIGMA_CLAUDE_CMD` is never rewritten.
`/sigma-doctor` shows a "loop session model" row read from the session transcript and warns when that
model is priced above every tier the session dispatched; a host that exposes no transcript says so.
Measured: temp-dir tests only, not a live session.
