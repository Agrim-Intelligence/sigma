# `/sigma-goal <N> --land` — one named goal, unattended, to a merged PR

The detail behind step 1's `--land` line in [`../SKILL.md`](../SKILL.md). Built for one Claude Code
cloud container per issue, each started by a person who picked that issue; it runs the same on a
laptop. It is `/sigma-loop` for exactly one goal: the loop's own picker, scoped to N, then the
loop's own per-goal steps, with nothing copied out of them — so the two cannot drift apart. It lives
here, not in SKILL.md or the loop's `picking.md`, because those load into the orchestrator and goal-slot contexts by default and
their size is budgeted (`evals/phase_context_budget.py`, #2075); only a `--land` run reads this.

## Contract

This replaces SKILL.md's steps 1 to 5: no `loop.py claim`, no approvals, no gate pauses.

> **While a `--land` run is active, no goal other than the one it names may be picked, and no other goal is written to.**

Four exceptions, named rather than hidden: with `ledger.enabled`, the loop's verbs keep the ledger
watcher alive, a separate process whose own sweeps are not this run's; an issue the run files
through `handoff.py` (a hand-off or a tracked follow-up) is a NEW issue, never an existing goal (under the default
`followups.mode: in-goal`, it is filed only for another feature or past the slice cap; else `work.py add-slice`); and
with `backlog_check.enabled`, the pre-check that finds N blocked resolves N's blockers, which writes
to those blocker issues; and when N itself closes, `record done` runs `release_dependents.py`, whose writes
are limited to dependents of N (open `sdlc:blocked` goals that name N, only when every dependency they name
is closed, never a parked goal): each loses `sdlc:blocked`, gets one audit note and, when a board is active,
has its card moved to Ready; N itself loses `sdlc:blocking`. The picker flag that enforces the sentence is `loop.py next --land`;
`skills/sigma-loop/references/picking.md` points here. Quote the sentence, never reword it.

## Prerequisites

Each is refused by the picker before any query (exit 2, one stderr line), which is the ending
**failed (not started)**:

- A GitHub backlog (`discovery.source: github`) and an issue number. A local goal file, a bare
  `--land` or a value that is not a number is refused.
- `work.enabled: true` — without it no pull request is opened.
- `work.auto_merge` set to `protected` or `always`. Under `off` the loop leaves every PR for a person,
  so the run could never end merged. `protected` against a base with no required checks or reviews
  always ends **parked, awaiting merge**; use `always` there. `always` merges only where protection could be read
  or nothing is enforced: where it cannot be read it ends parked too (the `protection()` note in
  `docs/cloud-sessions.md`). A cloud session's credential may be refused the classic protection read (HTTP 403).
  `protection()` then falls back to the branch's own `protected` flag and treats the base as unprotected only when
  the rulesets read answered with nothing enforced AND that flag reads false; otherwise `always` cannot merge there
  and the run ends awaiting merge (#2144).
- `--land` on its own: never beside `--feature` or `--label`, and never on `next-batch`.

`work.require_review` is unchanged: whatever the project sets binds this run exactly as it binds
`/sigma-loop`.

## The run

```
g=$(python3 "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/loop.py" start .sdlc --session-pid "$PPID")
python3 "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/loop.py" next .sdlc --land <N> --session-pid "$PPID"
# ...steps 3 to 6 of /sigma-loop for N...
python3 "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/loop.py" session-end .sdlc --session-pid "$PPID" --session-generation "$g"
```

1. **Start** as `/sigma-loop` starts. A nonzero exit is **failed (not started)**.
2. **Pick** with the scoped `next`. It serves N only when an unscoped `/sigma-loop` pick would serve
   it — open, labelled `sdlc:goal`, not parked, blocked, in progress or awaiting merge, no open
   `**Blocked by:**` prerequisite, no live claim or claim lock held by another run, and, with a
   board, a card in the Ready lane or no card — then claims it and prints `<N>`. The model-tier line
   on stderr is the loop's; use it as the loop does. `HOLD` is not an ending: run
   `python3 "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/resource_lease.py" wait --max 540`, then pick
   again. Nor is a first `DEGRADED <epoch>` (N's read failed or was rate-limited): run
   `python3 "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/loop.py" wait-degraded <epoch>` once, then pick
   again. Anything else is an ending (below). The pick reads N with one REST call, then applies the
   same per-issue filter, dependency hold, lease, claim lock, budget, attach, scope and owner checks
   as an unscoped pick. It runs none of the sweeps that write to other goals (the map refresh,
   reconcile, auto-unpark, stale-claim reclaim, the release of unstarted holds, merge-reconcile);
   the two that clear a held goal's own overlay run for N alone. When N is not taken, stdout is
   `DONE` and stderr ends with `loop.py: --land #<N> not taken (not started): <why>`. It refuses
   before any query, exit 2: `--feature` or `--label` beside it, `next-batch`, a local-goals
   backlog, `work.enabled` off, and `work.auto_merge: off`.
3. **Run steps 3 to 6 of [`/sigma-loop`](../../sigma-loop/SKILL.md) for N**, exactly as a goal slot
   does, and the references they name: [running](../../sigma-loop/references/running.md),
   [progress](../../sigma-loop/references/progress.md),
   [filing](../../sigma-loop/references/filing.md) and
   [landing](../../sigma-loop/references/landing.md) — the pre-checks, recall, the tier, one
   subagent per phase, the worktree, Research to Review, Retrospective, then verify, commit, PR,
   post-PR review, merge and `record`. Follow them as written; nothing here restates them, with one
   change: where step 3 says to loop back to step 1 and take the next goal (a pre-check printed
   `PARKED <reason>` or `BLOCKED <reason>`), this run never loops back to step 1 — it ends there,
   **parked**. It never takes
   step 7 (no refill), never calls `next-batch`, and never calls `loop.py claim`. A verify that holds mid-goal
   (exit 5, `RESOURCE-HOLD`) is a wait: [verify-hold](../../sigma-loop/references/verify-hold.md).
4. **End the session** with the `session-end` above, on every ending.
5. **Say which ending**, as below.

**No gate pauses.** Nothing waits for a person between phases. Plan-Review, `sigma-review` and
`sigma-verify` still run on every goal, at every lane, and any of them can stop the run. A question
the interactive run would put to you is settled the way `/sigma-loop` step 3 settles it: decide when
the answer is clear; park with the question on the issue when it is genuinely ambiguous, a decision
only a person can make, or an irreversible or expensive action (`gates.irreversible_actions`, the
hard stops) that `loop.py spend-approval` has not approved; record a failure you cannot resolve as
failed.

### The goal branch is pushed before the full verify (#2161)

The first push of the goal branch used to be `work.py pr`, after a green full verify, so a container that died
before it took the code with it. Two changes, both for this run only:

- Start with `--land`: `work.py start .sdlc "$goal" --land --session-pid "$PPID"`.
- After each implement commit, and before every full verify, push a checkpoint (no PR):
  `python3 "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/work.py" checkpoint .sdlc "$goal"`, then
  `python3 "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/loop.py" verify .sdlc "$goal"`.

`checkpoint` goes through the gates `pr`'s push is behind and adds a path scan and a content scan of everything the
branch adds. A refusal (`REFUSED`) pushes nothing: fix it as `commit`'s refusals say, then checkpoint again. A push that fails
for any other reason prints `WARN: checkpoint not pushed` and the run goes on: it is a safety copy, not a gate. The push is a plain
fast-forward, never forced. `work.checkpoint_prefix` (default empty: the goal branch itself) sends it to
`<prefix><N>` instead, so a push-triggered workflow on goal branches does not run on unverified checkpoints
([configuration](../../../docs/configuration.md)). In an issue-backed goal it also leaves the plan's durable copy on the issue.

`start --land` looks for that branch on the remote. One that holds commits the base does not is **resumed**: the
worktree is cut from it, the current base is **merged** into it (a merge commit, so the remote's branch stays an ancestor
and the next push is a plain fast-forward; a conflict is aborted), and the plan on the branch must match a durable plan
copy on the issue. It prints `resumed from ... re-enter at <phase>`: the first phase this checkout's log shows started
and not ended, else P5 IMPLEMENT. A resume carries over no plan-review verdict, review or verify evidence, so each runs
again before `pr`. A branch whose pull request already merged (a squash merge leaves its commits out of the base's
history) is never resumed.

When it cannot resume (a merge conflict, a plan that changed or has no durable copy, a merged pull request, a read that
failed, or a leftover branch holding commits it cannot account for) the old branch is **left exactly as it is**. The
work is cut onto a fresh name, `<branch>-2`, then `-3`, the first one absent on the remote (its checkpoint ref
too), recorded as the goal's branch so `pr` opens the PR from it, and the issue gets a note naming both branches.
Nothing is forced, copied or deleted: no push in this flow is a force push, and a person removes the old branch when
they choose. A checkpoint push the remote refuses because the branch moved prints `WARN ... the branch moved` and
names the fix (merge the remote branch in, then checkpoint again); the run continues. UNMEASURED live: no real
container has taken this path; the tests use a local bare remote and a seam for the issue's comments and the
merged-pull-request read.

### A goal whose tests no runner here can record red for (#2116)

Open the PR with `work.py pr .sdlc "$goal" --land` (the flag is `--land`'s only effect there). When the test-first gate would
refuse and the planned tests have no runner that can record red in this container, `pr` takes `--no-tests` itself instead of
parking. The cases, named in the reason and in the PR body's `## Test-first exception`: `no-selectors` (nothing planned),
`unconfigured-runner` (a runner bullet with no `tests.runners` entry), `runner-untrusted` (a runner bullet, but only the
git-local grant runs a runner command, and an environment approval is not that). A pytest plan that never went red, or a
`none:` plan that touches code, is **not** a case and is refused as before. Without `--land`, nothing changes.

The post-PR review brief then carries the reason and the reviewer must end with `TEST-FIRST-EXCEPTION: accept - <why>` or
`TEST-FIRST-EXCEPTION: reject - <why>`. A reject, or neither line, is written as `block` (an ordinary review cycle: fix, then re-review).
UNMEASURED live: no real container has taken this path.

The post-PR reviewer gives its verdict only through the landing path's post-review gesture, which
posts an issue comment. It never leaves a PR line comment: without GraphQL, thread resolution is
unreadable, so any line comment refuses the merge.

## Endings — the final message names exactly one

Keyed on the last `record` verb. Which `work.py merge` line leads to which verb is
[landing](../../sigma-loop/references/landing.md)'s routing, followed as it stands.

| Last step | Ending |
|---|---|
| `record done` succeeded | **merged** |
| `record parked "<reason>" --qkind <kind>` | **parked** — `record` posts the reason on the issue |
| a step-3 pre-check (`precheck`, `decompose-check`, `design-check`) printed `PARKED <reason>` or `BLOCKED <reason>` | **parked** — the pre-check has already posted the reason on the issue |
| step 3a stopped: `agent-start` exited nonzero, or `work.py start` exited 4 | **failed (not started)** for `agent-start` (another live agent may own N); for exit 4, **parked** when it printed a conflict it parked, else **failed (not started)** — it has already released or parked N, so never `record` on top of it |
| `record review` | **parked, awaiting merge (not `sdlc:parked`)** — `record review` posts why on the issue; see below. Run it with the `work.py merge` line as its detail, `record review "<that line>"`, and the note carries it, redacted of paths, mentions and blocker phrasing (#2144, #2151) |
| `phase_report.py start` exited 3 (`PAUSED`), then the printed `loop.py release` | **failed (not started)** — the `PAUSED` line is the reason. N stays queued for a later run; never `record` on top of it |
| `record failed "<reason>"` | **failed** — the reason is on the issue and in the final message |
| the pick printed `loop.py: --land #<N> not taken (not started): <why>`, `BUDGET`, `HANDOFF` or a second `DEGRADED`, or refused with exit 2 | **failed (not started)** — that line is the reason. Nothing was claimed. A refusal at attach, scope or owner may have left a hold and a comment on N, which say what a person must do; a re-run after they act takes N |

Not endings: `HOLD` and a first `DEGRADED` (wait, then pick again), a `loop.py verify` that exits 5 with
`RESOURCE-HOLD` on stderr (wait, then verify again, never a code fix or a review cycle, parked after 6 holds in a row:
[verify-hold](../../sigma-loop/references/verify-hold.md)), `REPAIR:` and `RERUN:` (the bounded CI-fix cycle), and
a `record done` that is REFUSED — do what the refusal names; the ending is whichever `record` verb
finally lands.

The final message carries the ending in bold, the goal ref, the PR link when there is one, and the
reason verbatim — the park or fail reason, the `not taken` line, or the `work.py merge` line. Quote
it; never paraphrase it.

### Awaiting merge when the container is gone

The merge-reconcile pass that records `done` once a waiting PR merges reads only this checkout's
work records, so once the container is gone no machine finishes N. What happens instead depends on
the PR body `work.py pr` wrote:

- `Closes #N`: GitHub closes N when the PR merges into the default branch. `sdlc:in-progress` and
  the ledger's open claim are left for a person to clear.
- `Refs #N` (a `feature/` base, or a default-branch read that failed when the PR opened): nothing
  closes N. A person closes it after merging the PR.

UNMEASURED live.

### A merge runner killed mid-merge

A worker restart (exit 137) during `work.py merge` leaves `wait-call ... merge` reporting `FAILED not_completed:
runner pid N gone`. That is not an ending. With the PR open and unmerged it is safe to re-register
(`loop.py agent-start .sdlc <N> --pid "$PPID"`) and re-run `work.py merge`; the steps, the other PR states and the
window one read cannot close are in [killed-merge](../../sigma-loop/references/killed-merge.md).
UNMEASURED live.

### The reviewed plan when the container is gone

In a cloud session, `record done` (through `work.py finish`) leaves a durable copy of the goal's plan as a comment on
the goal's issue when the plan is not on the base branch, and prints `durable copy of the plan: <url>` in the `kept`
line; outside a cloud session, and for a local goal file, nothing changes. A failed post keeps the old warning with
`; durable copy FAILED: <why>`. UNMEASURED live. Detail, retry and the doctor's matching row:
[cloud sessions](../../../docs/cloud-sessions.md#the-reviewed-plan-when-the-container-is-gone-2087).

### A run that died before its ending

A crashed or killed run leaves N carrying `sdlc:in-progress`, perhaps with a pushed branch or an open
PR. A re-run then reports `not taken (not started): it carries sdlc:in-progress`, because `--land`
never reclaims a claim — reclaiming is a sweep, and this run writes to N only through its own pick.
The lever is a person's, and it depends on the PR:

- **The PR merged** (or the person merges it now): the work has landed. Close N if GitHub did not
  (a `Refs #N` body never closes it). Do not re-run `--land`: it would redo merged work.
- **The PR was closed, or there is none:** run
  `python3 "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/loop.py" release .sdlc <N> "<why>"`, which
  removes the claim with an audit comment, then start `--land` again. When the run had pushed a checkpoint
  branch, the comment names it and its last commit (`checkpoint branch origin/sdlc/<N>, last commit <sha>`),
  and the next `--land` pick **resumes from it** instead of starting over
  ([above](#the-goal-branch-is-pushed-before-the-full-verify-2161)). The comment is built from the goal number, so a
  release from another machine than the one that died still names it; it lists `<branch>-2`, `-3` too, and says
  `could not read the remote for a checkpoint branch` when its one bounded `ls-remote` fails. A branch that cannot be
  resumed is left as it is and the next run works on `<branch>-2`; nothing deletes anything.

An unscoped `/sigma-loop` pick reclaims a claim whose lease is older than `ledger.lease.ttl_hours`
only where `ledger.enabled` is on and that checkout's ledger holds the dead run's claim. A run in a
container now publishes its own claim, keep-alive (`lease-renew`, at most once per a third of the TTL) and
outcome to origin's ledger without a watcher, so another machine sees a live claim as live, and a claim
written on another machine is released only after a fresh read of origin's ledger branch still shows it
expired (a failed read releases nothing). Lever for a run that left an entry unpublished: `python3
"${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/sync.py" publish .sdlc`. UNMEASURED live: no real container has
pushed the ledger branch under this; see [cloud sessions](../../../docs/cloud-sessions.md#the-team-ledger-from-a-cloud-container-2076).

## Before a burst

The launch prompt (only `/sigma-goal <N> --land` plus facts) and the four per-repository readiness checks are in
[cloud burst](cloud-burst.md).

## In a Claude Code cloud session

GitHub GraphQL is unavailable there (`CLAUDE_CODE_REMOTE=true`, or `SIGMA_GH_GRAPHQL=off`). The pick,
the claim and the landing path all go over REST — see
[cloud sessions](../../../docs/cloud-sessions.md). What still parks there and nowhere else: a check
still pending after the gate's wait (`work.merge_pending_wait_s`) that the base does not
require, or whose unconfirmed cloud CCR arm no REST read confirmed, and any PR line comment. `require_review: approval` is satisfied by the trusted `sigma:approve` comment the post-PR
review posts.

## What is measured

Fakes only (`tests/test_goal_land.py`): the scoped pick, its refusals and its sweeps; the landing
gestures from PR open to `record done` on one stateful fake GitHub with every GraphQL-shaped call
refused. No real cloud container has run `--land` end to end.
