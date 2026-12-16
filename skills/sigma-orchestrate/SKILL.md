---
name: sigma-orchestrate
description: Run a batch of goals as parallel `--land` sessions in dependency waves, merging and reporting. Use for 'run these goals in waves', a list or search of goals to drain in parallel, or /sigma-orchestrate.
argument-hint: "[--max-seats N] [--name BATCH] [--where cloud|local] [--model auto|sonnet|opus] [--max-opus N] [--no-merge] [--dry-run] [--yes] [--autonomy step|checkpoint|unattended] <issue numbers | GitHub search | description>"
allowed-tools: Bash(python3 *), Bash(gh api *), Bash(git *), Read, Grep
---

## Codex path resolution

Codex has no `CLAUDE_SKILL_DIR`. In each command, replace `${CLAUDE_SKILL_DIR}` with the
absolute directory of this installed `SKILL.md` (shown in the skill catalog); never run an
empty path. Claude keeps its provided value.

# sigma-orchestrate

You are the orchestrator for one batch of goals. You do not write product code: every goal is built,
reviewed and landed by its own `/sigma-goal <N> --land` session. You decide what runs when, launch the
sessions, watch them through GitHub, merge approved PRs, unblock what they free, and report.

Detailed selection triggers: [selection](references/selection.md). Reference page: [orchestrate](../../docs/orchestrate.md).

It drives only the kit's own scripts and never edits the kit. How it differs from its neighbours:
`/sigma-triage` plans a drain for one `/sigma-loop`; `/sigma-chain` solves one goal plus its prerequisites in
one run; this skill starts and supervises one `--land` session per goal, across a batch of unrelated goals.

## Arguments

| Argument | Meaning | Default |
|---|---|---|
| `--max-seats N` (also `--max-seats=N`) | most goal sessions running at once | no limit: every goal that is ready runs at once |
| `--name BATCH` | batch name; the label is `orchestrate:BATCH` | `orch-<yyyymmdd>-<hhmm>` |
| `--where cloud\|local` | cloud sessions, or local worktree sessions on this machine | cloud when this host can start one, else local |
| `--model auto\|sonnet\|opus` | model for goal sessions, where the launcher lets you choose | `auto` ([launch § model](references/launch.md#model)) |
| `--max-opus N` | most Opus sessions at once | no limit |
| `--no-merge` | leave approved PRs for a person | merge them |
| `--dry-run` | stop at the go-ahead screen; nothing written to GitHub or the repository | off |
| `--yes` | skip the go-ahead question: the `unattended` control level for this run | ask |
| `--autonomy L` | `step`, `checkpoint` or `unattended` for this run ([control level](../sigma-loop/references/control-level.md)); beats config | the project's level, else today's behaviour |
| the rest | the goals: `#12 34 56`, a GitHub search (`is:open label:priority:P1 label:feature:x`), or a description ("everything blocking #N", "the open children of epic #N", "P1 goals in unit X") | required |

## Control level and unattended mode

The level is code, not your judgment: `python3 "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/control_level.py" gate "$S" sigma-orchestrate <launch|merge> [--yes] [--no-merge] [--dry-run] [--autonomy L] [--approved]`
([control level](../sigma-loop/references/control-level.md), [page](../../docs/control-levels.md)). `launch` is the go-ahead of
step 5 (`step`: ask before each goal launches; `checkpoint`: once per batch or wave, then `--approved`; `unattended`: none),
`merge` is [run § merge](references/run.md#merge) (`ask` leaves the pull request for a person; `--no-merge` always does).
`today` (no level set) is everything below as written. **The unattended machinery switches on only at `unattended`**
(`--yes`, `--autonomy unattended`, or the config key): the placement check (step 5), the mandatory self-wake and launch
confirmation ([run](references/run.md#each-wake)), the ops-branch state (step 6) and the background launcher
([launch § fall-through](references/launch.md#fall-through-and-the-background-launcher)). Below it a person is present.

`--where local` with no `--max-seats` uses the project's `parallel.goals.max_concurrent` (else 3): one
machine's memory and disk are the limit there, not GitHub. Say so on the go-ahead screen.

## Ground rules, every step

- **The project's rules win, with one exception.** Read its `CLAUDE.md` (and what it points to),
  `.sdlc/config.json`, and the person's notes for this project before step 2. Areas, iteration rules, model
  policy, merge method, branch rules, single-writer files and "never" lists bind you exactly as they bind a
  goal session. Follow-ups are decided in code by the project's `followups.mode`
  (`handoff.py followup-mode "$S"`, [follow-ups](references/follow-ups.md)): nothing goes in a prompt.
- **Only this batch.** Never steer, message, merge, promote, unpark or comment on a goal or session outside
  this batch, except to read it.
- **Never**: force-push or rewrite history; edit `.sdlc/config.json`, gates, workflows or rulesets; add
  `sdlc:goal` by hand (promotion is `promote.py`, unparking is `unpark.py`); run `loop.py note`, `verify`
  or `agent-start` on a goal (each one claims it; your own comments go through `gh api`); push to a branch
  the project forbids; put a client string or a secret anywhere.
- **GitHub is the record.** Cloud sessions never report back. Read every goal's state from GitHub (labels,
  PRs, comments, commits) and the tracker, never only from session messages.
- **REST for every GitHub read and write** (`gh api ...`): it works on every host, including cloud sessions,
  where GraphQL is unavailable, so the issue and pull-request list and view subcommands of `gh` do not work.
- **Writes wait for the go-ahead.** Steps 1-5 only read GitHub and the repository; their working files go in a
  scratch directory. `--dry-run` stops at step 5. "Read-only" does not cover the kit's own call counter: the
  scripts still append to `.sdlc/state/gh-calls.jsonl` (git-ignored local state) for each GitHub call they make.
- **Talk to the person the way their instructions say** (plain words, outcome first). The tables below are
  for your tracker; the person gets the short version.

Paths used below (`<o>/<r>` is the repository's owner/name; every kit script is spelled in full with
`${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/`, this skill's own with `${CLAUDE_SKILL_DIR}/scripts/`):

- `S` is the project's `.sdlc` directory **as a path**, the second argument of most kit scripts (`deps.py`,
  `promote.py`, `goal_cost.py`, `loop.py`, `unpark.py`, `handoff.py` take it positionally; `dag.py` takes
  `--sdlc "$S"`). `.sdlc/*` is git-ignored, so a worktree or a fresh clone has no config of its own: set `S`
  to the main checkout's directory with
  `S="$(cd "$(git rev-parse --git-common-dir)/.." && pwd)/.sdlc"` (in the main checkout this is just `./.sdlc`).
  Without it, `deps.py` ends in a `ConfigMissing` traceback and `dag.py` exits 3 "map unusable (missing)".
- `T` is the tracker directory from step 6 on: `.sdlc/state/orchestrate/<batch>` holding `goals.json`,
  `state.json`, `tracker.md` and `launches.jsonl`.

Before step 6, `goals.json` lives in a scratch directory (the session's scratchpad, else `mktemp -d`).

## 1. Preflight (read only)

Stop with one plain sentence when any of these fails:

1. A git repository with a GitHub remote, and `"$S/config.json"` present (`S` as defined above: from a
   worktree it is the main checkout's `.sdlc`, because the worktree has none of its own). No config at
   either place, no run: "this works in Sigma Loop projects only".
2. The kit's scripts resolve: `${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/loop.py` exists. A plugin copy that
   lacks it is too old or broken: say so and point at `/sigma-doctor`.
3. `/sigma-goal --land` can end merged here: `discovery.source` is `github`, `work.enabled` is true,
   `work.auto_merge` is `protected` or `always` ([sigma-goal/land.md](../sigma-goal/references/land.md) § Prerequisites).
   A miss fails every session the same way, so it stops the batch.
4. The GitHub account the sessions will run as (`gh api user --jq .login`) is the goals' assignee /
   `discovery.github.assignee`. A goal assigned to someone else is refused at pick ("not taken").
5. A session launcher exists for `--where` ([launch § launchers](references/launch.md#launchers)); with none, the
   person starts the sessions by hand from a printed list, which is a supported mode.

Report, without stopping (they become go-ahead warnings): the four readiness checks in
[sigma-goal/cloud-burst.md](../sigma-goal/references/cloud-burst.md) (dependency bot while CI is paused, services the suite
needs, ambient tokens, base branch green — `/sigma-doctor` shows the last recorded verify; it is not a
run of the base), and for `--where local` the project's worktree bootstrap from its docs.

**Resume first.** Before naming a new batch, look for `.sdlc/state/orchestrate/*/goals.json` and for
`orchestrate:*` labels on the requested goals. A batch that overlaps the request and still has unfinished
goals is resumed, not restarted (say so): rebuild from its tracker, the issues carrying its label, the open
PRs on its goal branches and the session list, then go to step 7. Never relabel or relaunch a goal another
open batch holds.

## 2. Resolve and acknowledge (read only)

Turn the input into issue numbers:

- Numbers: as given.
- A GitHub search: `gh api -X GET search/issues -f q="repo:<o>/<r> is:issue is:open <query>" -f per_page=100 --paginate --jq '.items[].number'`
  (the search API stops at 1000 results; say so if it hits that).
- A description: translate it into a search or a computed set and show the translation — "everything
  blocking #N" is `python3 "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/dag.py" chain N --json --verify --sdlc "$S"` (exit 2 goal not in the map, 3 map
  unusable, 4 map mode off: use `python3 "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/deps.py" report "$S" --chain N`); "children of epic #N" is
  `gh api repos/<o>/<r>/issues/N/sub_issues --paginate`.

An epic, or an issue labelled `needs-decomposition`, is replaced by its open sub-issues (say so); one with
no sub-issues goes on the needs-you list ("needs breaking into goals first").

Classify every number (`gh api repos/<o>/<r>/issues/N` each):

| Class | When | Goes to |
|---|---|---|
| in scope | open, agent-ready (below), current iteration, ours to run | the batch |
| closed | closed | excluded |
| held by another run | `sdlc:in-progress`, a live claim, or an open pull request that links the issue (below), that this batch did not create | excluded |
| parked or blocked | `sdlc:parked` or `sdlc:blocked` | needs-you with its reason — unless it waits only on a blocker inside the batch: then in scope, waiting until that blocker lands |
| later iteration | the project's iteration rule puts it later | excluded |
| person's gate | an approval or release check meant for people (project rules) | excluded |
| upper tier or not a goal | carries `story`, `epic`, `dossier` or `spec`, or `promote.py` says it is not a goal (below) | needs-you: "slice it into goals first" |
| not ready | not agent-ready (below), or assigned to another account | needs-you, naming what is missing |

**Agent-ready** means all of: the issue carries `sdlc:goal` or can be given it (`promote.py apply --dry-run`
below does not refuse it); it is not an upper tier (`story`, `epic`, `dossier`, `spec`) and not an issue
filed only for triage; and its body says how to tell it is done (an acceptance or "done when" section or
checklist). A project's own definition in its `CLAUDE.md` adds to this and never relaxes it.

**Classification probe.** Before the go-ahead, run, for each number still in scope,
`python3 "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/promote.py" apply "$S" <N> --dry-run`. It only reads and prints what
promotion would do: a line such as "an upper tier (story), not a goal" or a refusal for a parked, blocked or
unit-held goal moves the issue to the matching row above, with that line as the reason. "already carries `sdlc:goal` — nothing to do"
is not a refusal, and "names a blocker that is not confirmed CLOSED" is not one either when that blocker is in the
batch (the goal is in scope, waiting until it lands). This is the same command [launch](references/launch.md#just-before-a-launch)
runs again right before a launch; running it here keeps a story out of the plan and off the go-ahead screen.

**Open pull requests.** An open pull request with no `sdlc:in-progress` label and no claim file still means the
work is in flight, on any branch name. For each in-scope issue read
`gh api repos/<o>/<r>/issues/N/timeline --paginate --jq '.[] | select(.event=="cross-referenced") | select(.source.issue.pull_request != null and .source.issue.state=="open") | .source.issue.number'`,
then read each of those pull requests' bodies and keep the ones with a closing reference to the issue
(`closes`, `fixes` or `resolves`, with an optional colon, then `#N` or the issue's URL). A match is held by
another run: excluded, or, when the person keeps it in the batch, put into the goal's `open_prs` in `goals.json` so
`waves.py` holds it and everything waiting on it. A mere mention is not a link.

**Acknowledge** to the person: how many you were given, how many are in scope, and each exclusion with its
reason in one line.

## 3. Facts per goal (read only)

For each in-scope goal gather one `goals.json` row (schema at the top of `${CLAUDE_SKILL_DIR}/scripts/waves.py`):

- `priority` from its `priority:*` label; `base` = `feature/<unit>` from its `feature:<unit>` label, else
  `work.base`.
- Dependencies: `python3 "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/deps.py" report "$S" <N>` lists every `#ref` in the title, body and
  comments and how Sigma reads it; it does not say whether a ref is open. Read each one: an open blocker
  inside the batch goes in `blockers`, one outside in `external_blockers`. A real prose dependency that is
  unmarked is noted for `deps.py mark` in step 6 (`mark` is a write).
- `claims`: the files, directories and contracts the goal will touch (its "may touch", scope, named paths),
  plus any hot shared file **that this goal will change**: a single-writer file the project lists, or, with
  no such list, the files most goals end up editing (a registry, a lockfile, a changelog, a shared
  configuration or schema file, a central index) when the goal's text names one. Nothing named: use its
  `area:*` directories from CODEOWNERS. When CODEOWNERS has no area mapping and the project lists no single-writer
  files, use the paths the goal's own text mentions; with none of those either, `["*"]` — it runs alone. Say on the
  go-ahead screen which goals fell back to `*` or to their own file mentions, because that is what limits parallelism.
- Model signals and needs-a-person signals ([launch § model](references/launch.md#model)).

For more than ~15 goals, hand batches of 10-15 numbers to read-only subagents that return exactly these
fields as JSON; check the claims yourself for each goal before you launch it.

## 4. Waves (read only)

Build `goals.json` with `python3 "${CLAUDE_SKILL_DIR}/scripts/goal_list.py" build facts.json` (blockers come from `deps.py`'s own
parser, never a hand-written one), then `python3 "${CLAUDE_SKILL_DIR}/scripts/waves.py" plan goals.json --facts facts.json` (and `--md` for the table):
it refuses, naming each goal, when the goal file's blockers differ from the parsed ones. Always pass `--facts`. A wave is a set of goals that can run at
the same time: their batch blockers sit in earlier waves and no two share a claim. Held goals — outside
blocker, cycle, a reason you set — are listed with the reason, and so is every goal waiting on one.
`cross_base` lists dependencies between goals on different bases: the dependent cannot start until the
blocker's merge reaches its own base, which this skill does not do (landing or catching up a unit is
separate work). Record each goal's planned wave in `goals.json` as `"wave"`.

## 5. The go-ahead

Show the person, briefly:

- the batch name and label; the acknowledged count, in scope, excluded (one line each);
- the waves table, and one line: **"Waves are the plan; launches roll — a goal starts as soon as its
  blockers have merged into its base and a seat is free."**;
- held, cross-base and needs-you items, each with what would release it;
- seats (the limit, or "no limit"), where, models (how many on Opus and why — or "the cloud environment's
  model" where the launcher cannot choose), merging on or off, and a cost line from
  `python3 "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/goal_cost.py" report "$S"`, keeping only the rows of
  this batch's goals: when it has none for them (it also prints unrelated goals, or "not measured"), the line says
  "no data for these goals";
- the follow-up rule in one line — "follow-up work stays in its goal as a slice (`work.py add-slice`); it is
  filed separately only for another feature or past the slice cap" — and the project's `followups.mode`;
- the readiness warnings from step 1;
- at `unattended`: `python3 "${CLAUDE_SKILL_DIR}/scripts/launchers.py" report "$S" --supervisor <local-desktop|cloud|cli|unknown> --tools <the wake and start tools this host has> --level unattended`
  prints supervisor placement, the wake-up tool, which launchers are enabled and whether the host session-start tool has
  refused unattended starts. A local desktop supervisor gets the warning and the cloud-supervisor recommendation; no wake-up
  tool or no way to start sessions unattended is said plainly ("unattended mode is not possible here") and the batch runs
  at `checkpoint` instead. With the background launcher enabled, print `launchers.first_use_line` once per project.

`--dry-run`: stop here. Otherwise ask once and wait for a clear yes, unless `--yes`. A no ends the run with
nothing written.

## 6. Start (writes begin)

1. Create the label: `gh api repos/<o>/<r>/labels -f name="orchestrate:<batch>" -f color=5319e7 -f description="sigma-orchestrate batch <batch>"`
   (already there: reuse it) and add it to every in-scope goal, held ones included
   (`gh api repos/<o>/<r>/issues/N/labels -f "labels[]=orchestrate:<batch>"`).
2. Mark the real prose dependencies from step 3, while their blockers are still open:
   `python3 "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/deps.py" mark "$S" <N> <ref> "<reason>"`. This is what keeps other loops on the
   same account from taking an already-labelled goal before its blocker lands. `mark` refuses a goal with no
   Sigma label and a reference that is not open; skip those (the batch's own ordering still holds them).
3. Move `goals.json` into `$T`; write `$T/state.json` (`{}`) and `$T/tracker.md`. At `unattended`, push them:
   `python3 "${CLAUDE_SKILL_DIR}/scripts/batch_state.py" publish . <batch> "$T"` (ops branch `sigma-batch-state`, never forced);
   a supervisor that starts without `$T` runs `batch_state.py fetch`, or, with no branch, rebuilds from the
   `orchestrate:<batch>` labels (`batch_state.py rebuild`) and re-derives blockers with the goal-list builder.
4. Go to step 7. Promotion happens per goal, right before its launch, so other loops on the same account
   cannot take an unlabelled goal early.

## 7. Run

Follow [run](references/run.md) every wake until step 9's stop condition. In short: refresh each goal's
state from GitHub; merge what is approved ([run § merge](references/run.md#merge)); release the blocked dependents of every merged goal (`release_dependents.py`, [run § unblocking](references/run.md#unblocking); a parked dependent still goes through `/sigma-unpark`);
then `python3 "${CLAUDE_SKILL_DIR}/scripts/waves.py" ready "$T/goals.json" "$T/state.json"
[--seats N] --facts facts.json` and launch what it lists ([launch](references/launch.md)); write the tracker; at
`unattended` publish the state again and **re-arm the next check with the host's own tool** (never a child's note), recording
`next_wake` in `state.json`, then run `launchers.py wake-check "$T/state.json"`: exit 1 means no check is armed and the
cycle is not over.

## 8. Follow-ups stay in their goal

Follow-up work never becomes a new goal on its own: `handoff.py track` routes it, and the session adds it to its goal's plan
as a slice with `work.py add-slice`. A separate goal appears only for another feature or past the slice cap, with its
reason recorded. Details: [follow-ups](references/follow-ups.md).

## 9. Stop and report

Stop when every batch goal is merged, stopped (parked, failed, needs-you), stuck or held, and nothing is running or awaiting merge. Cancel your pending
check-in, then give the final report ([run § final report](references/run.md#final-report)).
