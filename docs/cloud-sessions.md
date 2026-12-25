# Claude Code cloud sessions and GitHub GraphQL: REST-first, end-to-end run unmeasured

Status: slice 1 of #801 (detection and reporting) plus slices 2a, 2b and 2c of #895 (single-issue READS go
REST first: sources.py, then ten more `issue view` sites; then ten `issue list` sites), slice 3a (issue
WRITES), slice 4a-1 (seven PR READS), slice 4a-2 PR A (the merge gate and doctor's landing-PR row) and PR B (the
design-PR list and the review gate's CHANGES_REQUESTED half). It
does not claim that `/sigma-loop` works in a Claude Code cloud session: that has not
been measured (no cloud session was available), and it is the follow-up smoke run. REST migration is in
progress, not complete: the remaining PR reads (the sibling list R5, `reviewDecision`, `_unresolved_threads`, replaced
by the REST refusal in a cloud session), PR writes (4b/4c) remain; the board is skipped, not migrated (slice 5, below).
Slice 6 makes the loop-path skill prose REST-first (below). The end-to-end cloud run is UNMEASURED.

## Cloud environment setup

Every cloud session starts from a fresh clone, so it never has the per-checkout verify trust
([upgrading](upgrading.md#verify-commands-need-a-one-time-per-checkout-trust)). Without it `loop.py verify` refuses
the repository's verify command, and the goal never reaches a pull request. Instead of granting that trust in every
container, the operator approves the command once, in the environment's own settings (#2066).

1. In a checkout of the repository on your own machine, from its root, print the value:

   ```
   python3 -I <installed-sigma>/skills/sigma-doctor/scripts/doctor.py verify-approval .sdlc
   ```

   It prints `repository: <owner/name>` and `SIGMA_TRUSTED_VERIFY_SHA256=<value>`, never the command. Inspect
   `verify.command` in `.sdlc/config.json` first: the value approves exactly that string, in exactly that
   repository. `-I` keeps the repository's own files off Python's import path, so a planted `json.py` cannot run.
   A failing `/sigma-doctor` trust row prints the same value.
2. Add that `SIGMA_TRUSTED_VERIFY_SHA256=<value>` line to the environment's environment variables (for a Claude Code
   cloud environment, its settings at claude.ai/code). Everyone using the environment can see it; it is a hash, not
   a secret.

**A second approval, for affected-only verify (#2535).** On a `feature/` base, [affected-only verify](configuration.md#affected-only-verify-verifyaffected)
runs under the environment only when the operator has also approved the affected command: run the gesture above with
`--affected` added after `verify-approval`, inspect the command it names, and add the second line it prints to the
same environment variables. It approves that exact command template, with repository test paths appended under
`tests/`; which tests are picked comes from repository files, so a green subset is weaker evidence than a full run.
Without it, or on any doubt, verify runs the full command and says why. It does not cover the landing:
`feature_land.py land` runs the full command only under the git-local grant.

**Only the operator sets it, never an agent**, and never from a file in the repository. Sigma cannot tell who
exported the variable. An agent that exports it, or rewrites `origin`, has granted itself the approval; the
doctor, which an agent may run, prints the value. So the rule is procedural: no skill names the variable (pinned
by `tests/test_verify_env_trust_prose.py`), and every verify records in its evidence which source granted it
(`"trust": "git-local"` or `"environment"`).

**What it grants:** `loop.py verify`, `loop.py red` and the before run (`before_run.py`, which runs the same verify command on the unchanged code) only, in a checkout whose one local `origin` URL names that
`owner/name`, and only while every command they are about to run is the approved string.
- A goal's own `verify_command` (in its acceptance record or its frontmatter) is not covered: the value is the hash
  of exactly one command, so it can approve the repository's `verify.command` and never a second one as well. In one
  private backlog that was 34 of 214 acceptance records (16%, counted 2026-10-27). Such a goal need not wait for the
  git-local grant any more: it can drop its command and verify with the repository's `verify.command` alone (see
  below).
- A runner command named by a plan's `## Tests` bullet (`tests.runners`, #2084) is not covered either: `loop.py red` and `verify` refuse it under this approval and print the git-local gesture, so a cloud run with a runner bullet needs that grant or `--no-tests`.
- Every other repository command still needs the git-local grant: pipeline checks, `review.command`, a custom
  `knowledge_graph.builder`, `autowatch.drive_cmd`, the backlog embedder, `.sdlc/risk-detect.conf`, the unit and
  upkeep rehearsal, `sigma-rebase`'s verify, and the sealed-acceptance PR gate.

**A goal's own command (#2085).** `acceptance.py record` refuses a `--verify-command` (or a goal-file
`verify_command:` line) the approval cannot cover, when the approval covers the repository's `verify.command` alone:
before it builds, posts or writes anything, naming the reason and the fixes. The check reads the process that records,
so a goal recorded in a shell without the variable is accepted there and refused at verify; `loop.py verify` stays the
authority. When a record already holds a command, `loop.py verify` and `loop.py red` exit 2 with the reason
`goal-command` and print the fix first. For a command in the acceptance record, clear it before the goal's first
verify (`<goal>` is the goal's number or path):

```
python3 -I <installed-sigma>/skills/sigma-loop/scripts/acceptance.py set-verify-command .sdlc <goal> --clear
```

- The goal then verifies with the full repository `verify.command` only, and its own command stops running: longer,
  not weaker, where that command only focused the repository's check. A check the repository's `verify.command`
  does not prove is not preserved by a clear; it belongs in the operator's route below (fold it into `verify.command`
  and re-approve that value). `--verify-command <command>` replaces the command instead and runs the same check,
  so when the approval covers the repository's `verify.command` alone, only a command it covers (the repository's
  own) is accepted; under any other approval the replace is accepted here and `loop.py verify` decides.
- It rewrites only the record's one `verify_command` line, atomically, and keeps the goal worktree's copy of the
  record identical when there is one. A differing or symlinked worktree copy is left alone and the verb prints the
  `cp` line that replaces it, for the operator or the loop slot that owns that worktree. A rerun that changes nothing
  checks the copy the same way and never writes it, so a copy a crash left stale is named, not hidden.
- It refuses once `.sdlc/state/verify/<goal>.json` exists, because that evidence binds the record's exact bytes. The
  operator's lever: remove that file, rerun the verb, then run `loop.py verify` again.
- A local goal whose frontmatter declares the command needs that `verify_command:` line deleted first (the verb
  refuses `--clear` while the file declares one), so for that case the file edit comes before the gesture.
- A root record that git tracks (this repository commits `.sdlc/acceptance/`) is still rewritten, and the verb prints
  the one command that clears the now-modified file, which would otherwise make the next `work.py start` in the root
  checkout refuse: `git -C <root> checkout -- .sdlc/acceptance/<goal>.md`, run by the operator or the loop slot that
  owns that checkout once the goal's PR carries the change.
- A rewrite changes the record's sha256. The ledger `acceptance` event keeps the old one (it is not re-paired);
  verify evidence written afterwards carries the new one.
- Measured on fixtures only. The run in a real cloud environment is UNMEASURED.

**Acceptance criteria are append-only (#2222).** After P1 the criteria in `.sdlc/acceptance/<goal>.md` can only
grow. `acceptance.py record` stores the sha256 of the original `## Done when` block as `criteria_sha256` (first record
only), and `work.py commit`, `work.py pr`, `merge()` and the `work.py rebase` force-push refuse, whether or not
`verify.enforce` is on, when the record's
criteria were edited, removed, weakened, reordered, deleted or re-recorded, or when an added criterion has no slice and
reason. The guard has no flag, environment variable or config key that loosens it (`goal_readiness` never reaches it).
Read it with `python3 skills/sigma-loop/scripts/acceptance.py check .sdlc <goal>` (it prints `baseline: <first commit>`
or `baseline: unavailable (<reason>)`); add with
`python3 skills/sigma-loop/scripts/acceptance.py extend .sdlc <goal> --slice <ref> --reason <why> --criterion <text>`
(the only verb that adds; at most 10 added criteria per goal, a goal that needs more is a new goal). `extend` appends
`- [ ] <text> (added: <slice>; reason: <why>)` under `## Added criteria`, leaves the original block byte-identical,
posts an issue comment carrying `<!-- sigma:acceptance-extend <sha256> -->` first (a failed post writes nothing; a retry
is idempotent), and syncs the worktree copy. Because the record's bytes change, verify evidence is stale: run
`loop.py verify` again. No verb edits or removes a criterion, and the agent never edits the record: a re-record
after the first commit is refused (not an ordered prefix), and `/sigma-unpark` has no acceptance path. A person who
wants different criteria closes the goal and files a new one.

- **What is checked, clause by clause.** H: the stored `criteria_sha256` equals the hash of the current original block.
  B: the record's first committed blob has criteria that are an exact, ordered prefix of the current list, equal
  hashes when both carry one, a hash the baseline carried is still there, and `drafted` equals the baseline's. That
  blob is the first add on the remote goal branch's first-parent line when the remote has one, else on the local
  branch, else on the base, chosen by that order and by ancestry, never by commit date (dates are forgeable). P: the
  record parses (3 to 7 original items, added items only under `## Added criteria`). R: no added criterion lacks slice
  and reason. D: when a committed baseline exists, a missing or unparseable record refuses. T: the record as last
  committed on the goal branch (the remote branch tip and the local branch tip, each that holds one; at `commit` that
  is the previous commit, not the bytes being staged) has a combined list, original then added rows with their slice
  and reason, that is an ordered prefix of the current one, and is missing from neither; so a committed added
  criterion cannot be deleted, rewritten or reordered either. An unreadable tip is skipped and printed. At `commit` the worktree
  copy (the bytes about to be staged) and the root copy may differ only by appended criteria, and with neither copy on
  disk `commit` and `pr` refuse (that is the deletion about to be staged or pushed). Only at `merge()`, with neither
  copy on disk (the root copy removed after a merge, #1474), is the committed branch tip read instead, so absence of
  the root file is not a refusal there.
- **Issue divergence (GitHub goals).** `commit`, `pr` and `merge()` compare the record's original criteria with the
  issue's `## Done when` in order (alias normalised, checkbox state and whitespace ignored) and refuse on a difference
  (the record wins and is never rewritten). At `commit` and `pr` the refusal records the park itself
  (`needs_decision`, skipped when the issue already carries the park label), so exit 4 means the goal already left
  the claimed state: do not `record`. The append-only refusals at `commit` and `pr` (H, B, P, R, D, T, the
  worktree/root copy check, and a missing extend comment) park the same way, a local-file goal through the loop's own
  source; a person restores the record or closes the goal, then `/sigma-unpark`. A read failure (an unreadable issue,
  comment history or git, or a guard that could not run) never parks: it leaves the goal claimed and says retry. A
  failed park says STILL CLAIMED and names the `loop.py record ... parked` command. A person restores the issue's `## Done when` to match the record, then
  `/sigma-unpark`; to change the criteria, they close the goal and file a new one. At `merge()` it is merge's own
  `PARK:` line. It runs
  whatever the record's `drafted` flag or `criteria_sha256` line say (both are in the record's own bytes, so neither
  can switch it off), and is skipped, and says so, only for an issue with no valid criteria section and a local-file
  goal. An unreadable issue fails closed at `pr` (the next tick retries, no park) and `merge()` (a `PARK:`, as merge's
  other unreadable checks), and open at `commit` (offline work stays possible). `pr` also requires, for every added
  criterion, an issue comment carrying its extend marker for that exact text, slice and reason (unreadable comment
  history refuses), and refuses a goal with no record on disk while its issue has a valid criteria section.
- **Residuals, stated.** Tamper-evident, not tamper-proof. Before the first `work.py commit` there is no committed
  baseline: a record with `criteria_sha256` is checked by that hash alone and a legacy record (no hash) not at all by
  the local clauses. The issue divergence check is then the only witness, and it covers only a GitHub goal whose issue
  has a valid criteria section and is readable at `commit`. So a record rewritten before the first commit (its hash
  recomputed, its hash line deleted, or `drafted` flipped) still passes for a local-file goal, for a GitHub goal whose
  issue has no valid criteria section (the drafted case), when the issue is unreadable at `commit`, or when whoever
  rewrites it also edits the issue to match; that tampered first commit is then the baseline forever. A legacy
  baseline (no hash) also accepts reasonless criteria appended inside its `## Done when` block (up to 7). Before the
  first push the local branch is the only witness, so rewriting local history before that push replaces the baseline;
  after it, a force-push that rewrites the remote history defeats it, and only host branch protection stops that.
  Where `.sdlc/acceptance` is gitignored there is no committed baseline; `/sigma-doctor` reports it. The extend
  comment can be fabricated by anyone who can comment: it is an audit trail, not proof of authorship. Only the
  criteria lists are compared: wording outside them (a footer paragraph under `## Done when`, other sections) can
  soften a record without changing a criterion, and only review, which sees the record verbatim, catches that.
  `merge()` judges the copy on disk, not the PR head's bytes. The scaffolded issue template's Verification command
  counts as present while it is only a comment, and its `goal` label is not a Sigma label.
- **Exits not guarded.** The `work.py rebase` force-push judges local HEAD's record and HEAD's own first add of it
  against the remote baseline before pushing, and pushes nothing on a refusal. The checkpoint push and a no-force
  `rebase` (a fast-forward, so the remote baseline stays) run no guard of their own; a raw `git push` or a hand edit
  after the last `commit` and before `pr` is caught only at `pr` and `merge()`. `commit` with no record anywhere
  passes (nothing is staged); only `pr` refuses that, and only for a GitHub goal.
- **Cost.** One file read, one `git log` bounded to one path and one `git show` per guarded call, plus one
  `cat-file -s` and one `git show` per goal-branch tip for clause T (twice at the
  `rebase` force-push, which judges HEAD's tip and first add), plus one issue read at `commit`, `pr` and `merge()`
  (at `pr` also with no record), one comment-history read at `pr`, and one label read on a divergence for a GitHub
  goal. At 10x and 100x goals the cost is per
  goal, not per fleet. Not measured; no live GitHub run (fakes only).

**Identity:** the identity is the `origin` URL's last two path segments, whatever the host. The same `owner/name` on
another host, a mirror or a local path reads the same, so set the value only in an environment used for that
repository.

**What it does not bind:** the files the command runs. `bash scripts/verify.sh` runs whatever that file holds on
the branch being verified, and the tests run as that branch wrote them, exactly as under the git-local grant.

**When it refuses**, `loop.py verify` and `loop.py red` exit 2 and say why on stderr, and `/sigma-doctor` names the
same reason, except `goal-command`, which it never reports (it checks the repository's own command and knows no goal).
Neither ever prints the variable's value:
- `empty`, `malformed`: it must be exactly one 64-character lowercase hex value, with no spaces, no newline and
  no second value.
- `mismatch`: the command changed, or the goal adds its own. A changed `verify.command` is a hard cutover: every
  container refuses until the operator sets the new value, and a session already running may keep the old one.
- `goal-command`: the value approves the repository's `verify.command`, and the goal adds its own command. The text
  leads with the goal's fix (above), then the operator's route: fold the check into `verify.command` and re-approve
  that value, or the git-local grant after inspecting the project, never an unattended run.
- `vetoed`: this checkout's git-local `sigma.allowRepositoryShellCommands` is `false` or not a boolean. An
  explicit "no" always wins.
- `no-identity`: no single local `origin` URL naming `owner/name`, or not a Git worktree. A checkout owned by
  another user and marked safe only in `~/.gitconfig` also reads this way, because Sigma reads git here with
  global config off; mark it safe in the system config instead.
- `location-variable`: `GIT_DIR`, `GIT_WORK_TREE`, `GIT_INDEX_FILE` or another git location variable is set. Every
  other `GIT_*` variable is ignored by these reads.
- `repository-sourced`: a tracked file at a host's environment-config path names the variable, so the repository
  may have approved its own command. The paths are `.claude/settings.json`, `.claude/settings.local.json`,
  `.devcontainer.json`, `.devcontainer/devcontainer.json`, `.devcontainer/*/devcontainer.json`,
  `.vscode/settings.json`, `.env`, `.envrc`, the mise config files and `.codex/config.toml`, plus a symlinked or
  submodule parent directory of any of them.
  - Escaped or recased spellings are seen, and so are case variants of the paths (`.Claude/settings.json`), which a
    case-insensitive filesystem (macOS by default) opens.
  - It is a tripwire, not a boundary. A committed env block can already run code (it can set `PATH` or `BASH_ENV`),
    and the files are read when Sigma checks, not when the host launched.
  - Not seen:
    - code that builds the name at run time: hooks, setup scripts, CI workflows, an `.envrc`, mise `env._.file`,
      a devcontainer `--env-file`, compose `env_file`. A host that runs a repository's code has already given it
      code execution;
    - directories between the repository top and the launch directory, which mise and direnv also load.
  - The mise paths come from mise's documentation and were not exercised.
- `error`: something could not be checked.

**Never in CI:** a CI job's environment comes from the repository's own workflow files.

**Status: measured in two cloud environments.** In another repository's environment on 2026-10-27 (#2085) and
in `sigma-cloud` on 2026-10-29 (#2090), a value computed on a laptop was accepted in a new session. Doctor's
trust row named the environment approval, and `loop.py verify` recorded `trust: environment`, so the clone's
`origin` matched the identity the value was computed for. Still not observed: whether a changed value reaches a session already
running, and how the panel treats surrounding whitespace. Each of those failure modes refuses, and the doctor
shows the identity it read and the value it expects.

**A worked example:** this repository's own environment, `sigma-cloud`, keeps its setup script and operator
steps in [`tools/cloud/`](../tools/cloud/README.md) (#2090): what a fresh clone of a repository whose `.sdlc/` is
git-ignored needs before `/sigma-goal <N> --land` can run there.

## What the proxy blocks

A cloud session puts a proxy in front of `api.github.com`. `skills/sigma-loop/scripts/gh_session.py`
recognises three shapes: two confirmed in #78 (a pinned-operations GraphQL allowlist, and "GitHub access
is not enabled for this session"), and a third, from #801's text, "GitHub GraphQL is not available from
Claude Code sessions" (HTTP 403). The third wording is taken from the issue, not captured live.
`gh_session.graphql_unavailable()` recognises it; it is not yet folded into `proxy_session_block`.

## The capability check

`skills/sigma-loop/scripts/gh_api.py` owns it: `graphql_available(...)`. Precedence, first hit wins:
`SIGMA_GH_GRAPHQL=off|on` (operator override), then `CLAUDE_CODE_REMOTE=true|1` (inferred from env, not
proven), then an opt-in cached probe, then "available". The probe runs once, never retries, and only
when a caller passes `probe=True` and a `run`; the cache (`.sdlc/state/gh-capability.json`, 900 s TTL)
holds no secrets and a stale "unavailable" self-heals. `/sigma-doctor` never probes.

## What doctor reports

When the check says unavailable, `/sigma-doctor` prints one advisory row,
`GitHub GraphQL unavailable (cloud proxy)`, marked OK (a permanent condition the user cannot fix, not a
MISSING gap). It names the features turned off or degraded: board/Projects mirroring (SKIPPED, not failed), `gh pr merge --auto`,
`timelineItems` (blocker/dependency edges), and `gh issue|pr` via GraphQL until migrated (slices 3-4).

A second advisory row, `plans directory is git-ignored and cloud runs look configured` (a `[WARN]`, #2087), is described under
[the reviewed plan when the container is gone](#the-reviewed-plan-when-the-container-is-gone-2087).

## The test worker row (#2360)

In a checkout whose `tests/conftest.py` defines `pytest_xdist_auto_num_workers`, `/sigma-doctor` prints one informational row
(always OK, never a failure) saying what `-n auto` will give on this machine:

```
test workers: -n auto = <N> (<C> CPUs, <M> MB memory, SIGMA_TEST_WORKER_MB=<per>[, PYTEST_XDIST_AUTO_NUM_WORKERS=<cap>])
```

`<M>` is the reading the conftest uses: `MemAvailable` from `/proc/meminfo`, else physical memory, so it moves with what
else is running. `<N>` is the smaller of the CPU count and half of that memory divided by `SIGMA_TEST_WORKER_MB`
(default 2500, the measured 2,456 MB worst-worker peak rounded up), at least 1, then lowered by `PYTEST_XDIST_AUTO_NUM_WORKERS` when that is a positive integer. The doctor holds
its own copy of this arithmetic rather than importing the conftest; a test in the Sigma repository pins the two to the same
answer. No row appears in a repository without that conftest hook. Measured only on the container the PR ran in.

## Four test workers in a 4 CPU / 16 GB container (#2431)

Sigma's own `sigma-cloud` containers (4 CPUs, MemAvailable about 15,600 MB) get three workers from `-n auto` under the
default of 2500 MB a worker. The owner approved four there on 9 Dec 2026, by one environment variable and no change to the
default formula for any other machine:

```
SIGMA_TEST_WORKER_MB=1900
```

Set it in the cloud environment's own **Environment variables** setting (outside this repository), not in `tools/cloud/setup.sh`:
the setup script runs as root before the session, so its exports are not expected to reach the session's processes (not measured),
and writing a global file from it would reach every machine that script runs on. With it, `15600 // 2 // 1900` is 4 on a 4 CPU
container, and a container with less memory still gets fewer (a 7 GB one: 1).

1900 is the figure the formula divides half of memory by; it is **not a per-worker cap**, and real workers exceed it. Measured
(whole suite, 4 workers, 16 GB, no swap):

| Run | Wall time | Worst worker | Total peak |
|---|---|---|---|
| 8 Dec 2026 | 52.5 min | 2,456 MB | 6,337 MB |
| 9 Dec 2026, `SIGMA_TEST_WORKER_MB=1900` | 47m56s | 4,151 MB | 7,824 MB |

The 9 Dec worst worker is more than twice 1900, and its total is 24 MB over half of 15,600 MB; what stayed safe is the total, about
50% of memory with 9,439 MB still available at the lowest sample. Three workers took about 66 min. Sampling of the 9 Dec run
started about 90 s after the run did. The verify command in `setup.sh` keeps its literal `-n 2` (the operator's approval is the
hash of that string), so the variable changes `-n auto` runs only. A test in the Sigma repository (#2431) pins the arithmetic and this section.

## REST-first issue reads (#895 slice 2a)

`gh_api.read_issue(run, number, fields, ...)` returns one issue in `gh issue view --json <fields>` shape.
`sources.py`'s seven issue reads use it: `fetch_comments`, `release`, `complete`, `fetch_author`,
`fetch_body_labels`, `fetch_comments_strict`, `append_to_body`. Policy:

- REST first (`api repos/<o>/<r>/issues/<n> --method GET`, plus comment pages only when comments are
  asked for). A comment read costs `1 + ceil(n/100)` requests for all comments, at most 3 for a tail of
  100 or fewer. A comment posted mid-read can shift the tail by one, so `acceptance.py` may post a
  duplicate note (ceiling).
- At most ONE `gh issue view` fallback, and only when REST fails with a rate limit (429, or a 403 whose
  text says rate limit or abuse), a 5xx, or a transport error. Never on 401/403-permission/404/410/422,
  never on a cloud proxy block, and never when `graphql_available(env)` says unavailable
  (`CLAUDE_CODE_REMOTE`, `SIGMA_GH_GRAPHQL=off`; env only, no probe). No retry loop.
- Breaker (`.sdlc/state/gh-rest-breaker.json`): after 3 consecutive fallback-class REST failures, reads
  skip REST for `SIGMA_GH_BREAKER_COOLDOWN` seconds (default 300) when the fallback is available. Each
  failed probe after the cool-down re-opens it; any REST success resets it. Corrupt or missing = closed.
  In a cloud session it still counts, and its stderr line says "REST failing" without promising a
  fallback. Concurrent workers share one file with a fixed `.tmp` name: a torn write reads as closed
  and self-heals; lost increments only delay opening (not tested).
- Fallback log (`.sdlc/state/gh-fallback.json`): the last 200 events, `{ts, op, number, kind, status,
  fell_back, why}` only, never error text, argv or body. Liveness: the newest entry's age, plus one
  stderr line per breaker open and per non-breaker fallback.
- Both files are written only when the caller passes an `sdlc_dir`, and only after `state.refuse_symlinks`
  vets each file and its `.tmp` (#708); a symlink turns persistence off for that call with a `REFUSED`
  note. `fetch_comments` passes none, so during a REST outage each call costs REST plus fallback.
- Shape: REST `state`/`state_reason` are upper-cased; comment `id` is `node_id`, equal to the GraphQL id,
  so dedup survives a REST/fallback switch. A REST Bot issue author `<slug>[bot]` reads `app/<slug>`, as
  gh shows it. Comment authors are NOT mapped yet: gh spells a bot comment author as the bare `<slug>`
  while REST says `<slug>[bot]`. Measured once on a public bot-filed GitHub Skills exercise issue on
  2026-10-09: issue author gh `app/github-actions`, REST `github-actions[bot]`; comment author gh
  `github-actions`, REST `github-actions[bot]`; REST comment `node_id` `IC_kwDOVCU5ZM8AAAABamNa1g` equal
  to gh's comment `id`. Consequence: when a claimant is a GitHub App identity, `comment_watch` can surface
  its own comment as foreign. Human claimants are unaffected. Mapping comment authors is a follow-up.

### Releasing a closed goal's dependents (#2223)

`release_dependents.py` is REST-only through the source's own helpers (`_read_issue`, `_list_issues`,
`fetch_comments_strict`, `_swap_labels`, `note`, `_issue_remove_label`), with no direct `gh` text; under a refused
GraphQL the label swap takes `_swap_labels`' REST fallback, which has been read but never run in a real cloud container,
so the end-to-end cloud run is unmeasured. A cloud container holds a dependency map only when the ledger snapshot restored one; without it the one bounded listing
(100 rows plus a probe row) is the norm there. Residual gaps, stated: a crash after `work.merge` closes the goal and
before `record done` leaves its dependents blocked until a live watcher's every-blocked-goal pass, and a cloud fleet
has no watcher; goals reconciled by `loop.py next` (not the tick) wait up to `interval_minutes` plus one pick. REST
call counts per close are arithmetic from the code, not measured.

### Slice 2b: ten more `gh issue view` sites

The same `read_issue` now serves: `auto_unpark._ref_is_open` (state, stateReason), `blockers._state`,
`promote._read_state`, `unpark._fetch_issue`, `reconcile` (three re-reads in `apply_closed_state_actions`,
`apply_proposal`, `apply_open_issue_promotions`), `triage._fetch_issue_state` and
`triage._resolve_missing_picks`, and `brainstorm._fetch_issue_live`. Added mappings: `number`, `title`, and
`state` = `MERGED` when REST says `closed` with `pull_request.merged_at` set (`gh issue view` says
MERGED; a closed-unmerged PR stays CLOSED with no stateReason, so a merged-PR blocker reads resolved and a
closed-unmerged one does not). Each site keeps its own `except` arm (auto_unpark: open; blockers/promote:
refuse; reconcile: skipped "could not re-read"; triage: skip/None; unpark and brainstorm: the caller's
arm). The first three are the `sources.GitHubSource._read_issue` path with its `sdlc_dir` breaker and log;
`triage._resolve_missing_picks` and `brainstorm._fetch_issue_live` have no source and no `sdlc_dir`, so
they write no breaker or log, and the injected `run` is also the fallback runner: during a REST outage
each such call costs REST plus one fallback and a stderr line. Cost per read is one REST request (plus
comment pages for `unpark`), the same count as one GraphQL view; not measured at scale.

Live read on 2026-10-10: `gh api repos/OWNER/NAME/issues/928` returned `state: closed`,
`state_reason: null`, `pull_request.merged_at: 2026-10-09T17:46:12Z` (read again on 2026-10-13, same values), which is the shape the MERGED
mapping keys on. Unmeasured: a real cloud session; bot-author spelling beyond the single public sample
(promote reads `author`); call counts at scale; comment-heavy `unpark` latency; an old closed issue whose
REST `state_reason` is null (it would read as unresolved, the safe direction: a stale blocker would not
auto-unpark).

Unmeasured: the real 429, secondary-limit 403 and 5xx stderr text and the Go transport wording are
inferred and tested with fixtures only; any live cloud run; live request cost. The bot spellings were
measured on one public issue, not on this repo (it has no bot-authored issue or comment; re-checked over REST on 2026-10-13 across every issue, pull request and comment).

### Slice 2c: ten `gh issue list` sites

`gh_api.list_issues_gh(run, fields, ...)` pages `gh api repos/{o}/{r}/issues` (GET, 100 per page) and
returns rows in `gh issue list --json` shape; on a rate limit, 5xx or transport failure it makes ONE
`gh issue list` fallback (never in a cloud session or with `SIGMA_GH_GRAPHQL=off`, never on a client
error, proxy block, empty or malformed output, or a page that is not a JSON list). The breaker and
fallback log are the ones `read_issue` uses (`op: issue_list`, `number: null`), written only when an
`sdlc_dir` exists. Sites: `auto_unpark` (the parked/blocked loop and the `sdlc:blocking` read; any error
keeps `complete=False` / `set()`, so a failed read never removes labels), `reconcile` census,
`assign._active_members` (a non-list page now lands in its "could not rank active repo members" arm), and
six `doctor` scans. `status.py`'s no-sources fallback stays direct by design (it tries `fetch_issues_rest` first), and the `issue edit` in `assign.py` was a write (moved in slice 3a).

Direction rule: `gh issue list` is newest-created-first, so every site asks `sort=created&direction=desc`
(a board over its cap keeps its NEWEST rows); `doctor._dependency_marker_scan` asks `updated`/`desc`
(its `max_issues` slice depends on it). Other orders are refused with a ValueError, because the fallback
argv cannot express them. Doctor stays READ-ONLY: it passes no `sdlc_dir`, so it writes no
breaker or log state even after a fallback-class failure; its runner never raises (a failure is a falsy
`_RawFailure`), so a raising wrapper built on `_gh_runner` turns it into an exception and the census
read is routed through it too, otherwise an outage would read as an empty board.

Cost, DERIVED and not measured: a list is `ceil(n/100)` REST requests instead of one GraphQL search (REST's
issues endpoint also returns pull requests, which are dropped client-side, so a label-less read such as
assign's `--state all` sample of 50 can take `ceil((issues + PRs)/50)` requests on a PR-heavy repo). Because the
breaker is shared, one rate-limited census tick (up to 50 pages) can count toward its 3-failure threshold and
turn REST single-issue reads off for the cooldown (300 s default). A
5000-cap board read (auto_unpark, reconcile's per-tick census) is up to 50 sequential requests, to be
compared with `SIGMA_WATCH_CALL_TIMEOUT` (120 s); doctor worst case is ~45 s per site and ~135 s for the
multi-state scan (from the 15 s per-call timeout; before ~15 s per site). Unmeasured: a real Claude Code
cloud session; real request counts and latency for a 5000-cap board; doctor latency; that gh's default
newest-created order still holds (assumed, not re-verified); the GraphQL points saved (#1829's ~2600 per
search, not re-measured here); label names containing a comma (cannot be sent; `sdlc:*` never do).

## Write operations (#895 slice 3a)

Seventeen issue WRITE list-literal sites moved from `gh issue ...` argv to REST helpers in `gh_api.py`
(`comment_issue`, `create_issue`, `edit_issue(body=)`, `close_issue`, `add_labels`, `remove_label`,
`add_assignees`), reached only through `GitHubSource._issue_*` wrappers. Callers: dossier and blockers
(comment, failure swallowed as before), promote and unpark (comment, body edit), assign and triage
(assignee, add/remove label), and in `sources.py` `release`, `complete`, `append_to_body`,
`create_dependency` and the priority-label mirror. Every caller keeps its own `except` arm, return value
and message.

Fallback policy, one table in code (`gh_api.WRITE_POLICY`, read by `_write_fallback_ok`; the cases below
are its ids and `test_cloud_sessions_doc_lists_every_write_policy_case` fails if one is missing here). A REST
write falls back to the matching `gh issue ...` at most ONCE and is never retried; the fallback's own error
propagates. Idempotent writes are `add_labels`, `remove_label`, `close_issue`, `edit_issue(body=)`,
`add_assignees` and `remove_assignees` (added for `chain.py arm`'s take-over: DELETE, checked against the response); non-idempotent are `comment_issue` and `create_issue`.

| case id | meaning | falls back (idempotent) | falls back (comment, create) |
|---|---|---|---|
| `primary_rate_limit` | HTTP 429, or 403 whose gh stderr says rate limit and not secondary/abuse | yes | yes |
| `secondary_rate_limit` | 403 or 429 whose stderr says secondary or abuse | no | no |
| `server_5xx` | HTTP 500-599: the write may have committed | yes | no |
| `transport_ambiguous` | timeout or connection failure after the request was sent | no | no |
| `auth_401` | HTTP 401 | no | no |
| `not_found_404` | HTTP 404 | no | no |
| `invalid_422` | HTTP 422, a dropped assignee, a team slug | no | no |
| `permission_403` | HTTP 403 that is not a rate limit | no | no |
| `proxy_block` | cloud proxy / GraphQL-unavailable text | no | no |
| `refused` | the feature-label guard (`GhApiError(kind="refused")`) | no | no |
| `other_unparsed` | anything else, a malformed 2xx body, a failure with no gh stderr | no | no |

No fallback at all in a cloud session or with `SIGMA_GH_GRAPHQL=off`. Classification of a write reads the
structured status and gh stderr (`.hint`) ONLY, never `str(exc)` (which embeds argv and so the comment or
issue BODY): a body saying "rate limit" or "timeout" is never read as a fallback-eligible failure. The
secondary-limit and 429 wording is INFERRED from documented GitHub behaviour, not captured live. Write
fallbacks share the bounded `state/gh-fallback.json` log with reads (cap 200, no text, argv or body), so a
write burst can push read entries out; writes never open, close or consult the read breaker.

Feature labels. `create_issue` and `add_labels` refuse any `feature:*` label (`kind="refused"`, before any
call) unless the caller verified it exists. `GitHubSource` does that check with one REST `GET labels/<name>`
per feature label (404 means absent; a failed lookup also refuses, fail closed) and makes zero write calls
on refusal. Label MINTING for other labels: REST `POST /issues` and `POST /labels` create a missing label
where `gh` failed, so `priority:P*` (always the canonical `priority_prefix + canon`) and triage's
arbitrary `add-label` can now mint a colourless label. That divergence is accepted and pinned by tests,
not fixed here. `create_dependency` and triage still run `label create` first.

REST-vs-gh differences handled: `add_assignees` resolves `@me` with one `GET user` (if that fails, for
example a 403 under an Actions `GITHUB_TOKEN`, nothing is sent and `gh` is NOT tried; the caller leaves the
issue unassigned and says why), refuses a team slug before any call, and raises if the response does not
list every requested login (REST silently drops unassignable users). `remove_label` still treats a 404 as
a no-op but matches only the structured 404 status; the blind spot that a vanished ISSUE is swallowed like
an absent label stays, and `release()` still surfaces a vanished issue through its following comment.

Atomicity. No lifecycle label swap is in this slice: promote, park, unpark, in-progress and complete
transitions stay on the one aliased GraphQL document (`_swap_labels`), so a cloud session still cannot do
them (owner decision D-4, #801). The priority-label mirror changed from one unordered `gh issue edit
--add-label ... --remove-label ...` to the add first, then one remove per stale label, SEQUENTIALLY. It is
NOT atomic: a failed remove leaves two priority labels. Self-heal is narrow because the loop takes the
minimum-rank (highest-priority) label: after a demotion a failed remove is retried (the field and label
disagree), but after a promotion the stale lower label is never removed by the loop. It is visible and
does not change ordering. `PUT /labels` is not used.

Deferred, still open on #895: every `label create`, lifecycle label swaps, the
D-4 REST swap, PR writes (the board is skipped in cloud, slice 5).

UNMEASURED, not claimed: REST label auto-create on `POST /issues` and `POST /labels`; that a primary
rate-limit rejection (including 429) never partially executes a write; exact 404 bodies ("label not on
issue" versus "issue missing"); the secondary-limit wording; REST assignee drop behaviour and the cost of
`GET user`; per-write request counts and latency compared with `gh issue ...`; any real Claude Code cloud
session.

## PR reads (#895 slice 4a-1)

Seven `gh pr view` READ sites now go REST first through two `gh_api` helpers:

- `gh_api.view_pr_gh(run, number, fields, ...)`: `work.merge_rights` (fork check), `work._comment_directive`
  (the review gate's `sigma:` marker scan), `work.post_review` (stale-evidence head check),
  `work._open_pr_refusal` and `work._pr_merged` (both in `finish`), and `rebase_brief.pr_description`.
- `gh_api.pr_for_branch_gh(run, branch, fields, repo, ...)`: `doctor._stray_commits_after_merge` (a PR looked
  up BY BRANCH).

Policy: REST first (`GET repos/{owner}/{repo}/pulls/<n>`, plus comment pages only when `comments` is asked
for), then at most ONE `gh pr view` fallback built inside `gh_api`, on a rate limit, 5xx or transport failure
only, never in a cloud session or with `SIGMA_GH_GRAPHQL=off`, never retried. It is `read_issue`'s machinery:
issue reads and PR reads open and reset ONE breaker (`.sdlc/state/gh-rest-breaker.json`) and share the
200-entry fallback log (`op: pr_read` / `pr_branch_read`), so a burst of PR failures can turn REST issue
reads off for the cooldown too. Breaker and log are written only where the caller passes an `sdlc_dir`:
`merge_rights`, `post_review`, `_open_pr_refusal` and `_pr_merged` do; `_comment_directive` (no `sdlc_dir`
in scope), doctor (read-only) and rebase_brief do not. Each caller keeps its posture on the REST path AND
the fallback path: `merge_rights`, `_comment_directive` and `_pr_merged` fail CLOSED (no merge, park, "not
merged"), `post_review` parks, `_open_pr_refusal`, doctor and rebase_brief fail OPEN. The fallback rule that
makes this true: a `gh pr view` that exits 0 with empty output, non-JSON, a non-object, or an object missing
any requested field RAISES `GhApiError` (kind `other`, never retried) -- it is never read as an empty PR,
because `{}` would mean "not a fork" (a merge) and "no comments" (a skipped `sigma:block`). The one stated
loosening stays: a REST pull with no `auto_merge` key makes `_open_pr_refusal` fail open. A `run(cwd, argv)` caller is adapted so that only
gh's detail (never argv) is classified: a repo named `timeout-svc` does not read as a transport failure.

Parity of the rows below is UNMEASURED against live gh: they are DERIVED from GitHub's documented REST
shapes and from reading the callers; no REST-vs-`gh pr view` comparison was run for them. `PR_FIELDS` is a
CLOSED whitelist: any other field is refused with a ValueError before any call. Slice 4a-2 (next section)
added `mergeable` and `mergeStateStatus`, partly MEASURED; `statusCheckRollup`, `reviewDecision`,
`latestReviews`, `files` and the rest are still refused by `view_pr_gh`.

| gh field | REST source | rule |
|---|---|---|
| `number` | `number` | an int; anything else is an error |
| `title` | `title` | null reads "" |
| `body` | `body` | null reads ""; an ABSENT key is an error |
| `state` | `state`, `merged`, `merged_at` | `merged: true` or a non-empty `merged_at` is MERGED; else `open` OPEN, `closed` CLOSED; anything else (or absent) is an error, never a guess |
| `headRefOid` | `head.sha` | missing reads "" (the callers' stale-PARK / no-anchor arms fire) |
| `headRefName` | `head.ref` | missing reads "" |
| `mergedAt` | `merged_at` | passthrough |
| `closedAt` | `closed_at` | passthrough |
| `autoMergeRequest` | `auto_merge` | null or object passes through; an ABSENT key is an error |
| `isCrossRepository` | `head.repo`, `base.repo` | a null `head.repo` (deleted fork) is TRUE; else the two `full_name`s compared case-insensitively; a missing `head`/`base`/`base.repo` is an error; unknown never reads FALSE |
| `author` | `user.login` | the raw REST login, NOT bot-mapped; no `user` reads `{"login": ""}` |
| `comments` | `issues/<n>/comments` pages | `{id, author, body, createdAt}`, plus `authorAssociation` ONLY when REST sent `author_association` (so the "no association" park still fires) |

Named differences, all UNMEASURED:

- Bot login spelling: REST says `<slug>[bot]` where gh says `app/<slug>`. `_comment_directive` compares the
  PR author with each commenter, and on the REST path both sides are REST (`x[bot]` == `x[bot]`); on a
  fallback both sides are gh-native. The two spellings are never compared with each other. An empty REST
  author login is treated as unknown (no `same_author`).
- `_open_pr_refusal` (R7): a REST body with NO `auto_merge` key is an error, so `finish` fails OPEN (does
  not refuse) on that reply where `gh pr view` would have read "not armed" and refused. A documented minor
  loosening on a malformed response GitHub is not known to send; the behaviour is otherwise the same, not
  byte-for-byte proven.
- `--head` fork visibility (doctor): `gh pr view <branch>` resolves a PR across forks; REST
  `pulls?head=<owner>:<branch>&state=all&sort=created&direction=desc&per_page=30` sees same-owner heads
  only, so a fork PR on a same-named branch is invisible (no alarm; the check is a fail-open diagnostic).
  No client-side scan of every open PR. gh's "open PR first, else most recent" preference is ASSUMED
  (open row first, else newest); more than 30 PRs for one head reads the 30 newest only. An empty list is
  "no PR"; a failed or non-list read is an error, never "no PR".
- Comments cost: today one GraphQL call; now `1 + (floor(n/100) + 1)` REST calls for a PR with n comments
  (stop at the first short page): 10 comments = 2, 1000 comments = 12. The page cap is 30 (3000 comments):
  if page 30 comes back full the read RAISES and the review gate parks; a truncated list could hide a
  trusted `sigma:block`. 100x a typical PR is therefore capped at 31 calls, then a park.
- REST call counts per read (derived): `merge_rights` 1, `post_review` 1, `_open_pr_refusal` 1,
  `_pr_merged` 1, `pr_description` 1, doctor 1, `_comment_directive` 2 or more (above), each against one
  GraphQL call before; all draw on the REST `core` pool (5000/h) that every other REST read shares. Not
  measured at scale.
- The GraphQL review-thread read (`_unresolved_threads`) stays GraphQL; with GraphQL unavailable its
  existing fail-open turns the thread check off silently. That gap is unchanged here.

## Merge-gate and landing-PR reads (#895 slice 4a-2, PR A)

Two more PR read sites go REST first, each keeping its posture: `work.gate()` (R1, the merge gate) fails
CLOSED, doctor's landing-PR row (R10, `_landing_pr_unverifiable`) fails OPEN.

- `gate()` reads `gh_api.view_pr_gh(..., ["mergeable", "mergeStateStatus", "headRefOid"])` (one
  `pulls/<n>` GET) on each attempt of its UNKNOWN loop, then, once the loop settles and the pull reported a
  head, `gh_api.pr_check_rollup_gh(..., sha=<that head>)` before the local-head read.
- Doctor reads `gh_api.open_pr_for_branch_gh(run, "feature/<unit>", ["number", "mergeable", "headRefOid"],
  repo)` and, ONLY when the PR is CONFLICTING, `pr_check_rollup_gh` for its head. Any failure of either
  read is None (no alarm): an unread rollup is never treated as an empty one. No `sdlc_dir`: doctor never
  writes the breaker or the fallback log. `mergeStateStatus` is no longer fetched (it was unused).

| gh field | REST source | rule | evidence |
|---|---|---|---|
| `mergeable` | `pulls/<n> .mergeable` | `true` MERGEABLE, `false` CONFLICTING, `null` UNKNOWN; an ABSENT key or any other type (the string `"true"` included) is an error. A `mergeable_state` of `unknown` makes it UNKNOWN whatever `mergeable` says, so the gate's UNKNOWN retry runs and the park reads "mergeability unknown" | `true` and `null` MEASURED (orchestrator parity, 25 PRs of this repo); `false` NOT observed (no conflicted PR in the sample), DERIVED |
| `mergeStateStatus` | `.mergeable_state` | accepted only as a string exactly in `clean, dirty, unstable, blocked, behind, draft, has_hooks, unknown` (lower-case), emitted upper-cased; absent, null, non-string, upper-case (`"CLEAN"`) or any other word is an error, never a default. A null `mergeable` forces UNKNOWN. Never CLEAN or BEHIND by default: CLEAN merges, BEHIND force-push-rebases | `blocked` and `unknown` MEASURED (same sample); the other six DERIVED from GitHub's docs |
| `statusCheckRollup` CheckRun | `commits/<sha>/check-runs` (default `filter=latest`) | `{__typename: CheckRun, name, status: UPPER, conclusion: UPPER or "" when null, detailsUrl: details_url}`; a row that is not an object, a non-string `name` / `status`, a `conclusion` that is neither a string nor null, or `completed` with a null or empty conclusion is an error (`work._check_verdict` reads empty conclusion + COMPLETED as ok) | name and state set MEASURED equal on 25/25 PRs; `detailsUrl == details_url` on 2 PRs / 7 runs; in-progress / null-conclusion shape UNMEASURED |
| `statusCheckRollup` StatusContext | `commits/<sha>/status .statuses[]` | `{__typename: StatusContext, context, state: UPPER, targetUrl: target_url}`; `statuses` absent or not a list is an error; the combined `.state` is never read (an empty set reports `pending`, MEASURED) | `context` / `state` / `targetUrl` MEASURED equal on 2 kubernetes/kubernetes PRs (21 and 13 statuses); this repo has none |
| `headRefOid` | `.head.sha` | unchanged from 4a-1: missing reads "" and the gate parks `_PARK_NO_REMOTE_HEAD` without a rollup read | 4a-1 |

Rollup rules (`pr_check_rollup_gh`): the sha must be 40 lower-case hex, else ValueError before any call (a
branch name or "" can never be queried; a SHA-256 repository's 64-hex head is refused too, so the gate parks
unreadable there although `work.py` accepts 64-hex heads elsewhere: UNMEASURED, fails closed). Check runs
then statuses (gh's order; `ci_repair` takes the first failing), 100 per page, paged by each page's own
`total_count`: a short page while fewer rows than `total_count` were fetched, or `CHECK_RUN_PAGE_CAP` (10
pages, 1000 runs) / `STATUS_PAGE_CAP` (5 pages, 500 statuses) reached below `total_count`, RAISES. A missing
failing check never reads as green. Paging is not atomic across pages (a run created between pages can
shift the set), so consumers re-read the rollup every pending round. The read is all-or-nothing: a 429 on page 2 after a good page 1 is one
fallback, never half REST. Fallback: ONE `gh pr view <n> --json statusCheckRollup,headRefOid` on a rate
limit / 5xx / transport failure, never in a cloud session or with `SIGMA_GH_GRAPHQL=off`, never on
401/404/422/permission-403/proxy, accepted only when its `headRefOid` equals the sha asked for and the rollup
is a list (else an error): a rollup for another head is never attached.

Open-PR-by-branch rules (`open_pr_for_branch_gh`): `repo` (`owner/name`) is required; ONE
`pulls?head=<owner>:<branch>&state=open&per_page=1` with `<owner>` taken from `repo` (gh's `{owner}` does
expand in a query string, MEASURED, but from the process cwd's remote, which may not be `repo`), then one
`pulls/<n>` read (list rows carry `mergeable: null` and no `mergeable_state`, MEASURED). A non-list body or a
row `number` that is not an int is an error, never "no PR". Fallback: ONE `gh pr list --repo R --head
<branch> --state open --limit 1 --json <fields>`; a row missing a requested key is an error. Named
difference (DERIVED, not re-measured): `gh pr list --head X` matches any owner, `head=<owner>:X` same-owner
heads only, so a fork landing PR is invisible to the advisory row (no alarm).

When the gate reads the rollup (D4): AFTER the UNKNOWN loop settles, once per pending round, only for a
non-empty head, for exactly the `headRefOid` the stale-head check then compares with local HEAD, and BEFORE
the local-head read, so every `data` the gate returns from that point on carries the four keys
`_behind_transient`, `normalise_ci_rollup`, `_ci_failed_check` and `ci_repair` read. On the
`_PARK_NO_REMOTE_HEAD` and "could not read" paths it carries fewer (no rollup, or `{}`), which those
consumers already tolerate. Two-read window (named, not new): REST reads the pull, then the checks, non-
atomically; a push in between leaves the rollup describing the older, compared head, and the merge itself is
guarded by `--match-head-commit` (slice 4b, unchanged).

Rollup retry: the rollup read is retried on the pull read's budget (`UNKNOWN_ATTEMPTS` 4, backoff 3 s
doubling), but ONLY for a transient failure (`gh_api.FALLBACK_KINDS`: rate limit, 5xx, transport). In a
cloud session there is no fallback, so without it one 502 on check-runs would park the goal (parking strips
`sdlc:goal`). A deterministic failure (a permission 403, a malformed or truncated page, a refused sha) parks
at once instead of sleeping ~21 s for the same answer.

Verdict precedence (changed, stated): before, one atomic read could never be "pull readable, rollup not".
Now a rollup still unreadable after its retries PRECEDES and HIDES STALE HEAD, an unreadable or empty local
head, UNKNOWN, CONFLICTING and BEHIND: the gate returns `could not read PR state (...)` with `{}`. It still
fails closed (a park, never a merge), but a BEHIND PR then parks instead of rebasing, and a stale head reads
as unreadable rather than STALE HEAD. Likewise a push between the pull read and a fallback rollup read (the
fallback answers for a newer `headRefOid` than the one asked for) parks "could not read PR state", not
STALE HEAD. Only `_PARK_NO_REMOTE_HEAD` (no head, no rollup read) is unaffected.

Costs (DERIVED from the call shapes; nothing timed): a clean gate round is 3 REST calls (pull, check-runs,
status) against 1 GraphQL call before; +1 per UNKNOWN retry; a rollup is `ceil(runs/100) +
ceil(statuses/100)`, 15 at the caps. Worst `merge()`: 11 rounds x (<= 4 pull reads + 2) = 66 calls against 44;
about 75 worst-case merges per hour on one 5,000/h token (5,000 / 66, counting only those gate reads; a documented limit, UNMEASURED). With the breaker
OPEN, both the pull read and the rollup read go straight to their GraphQL fallback: 2 GraphQL calls per round,
not 1, i.e. up to twice today's GraphQL cost while the breaker is open. Doctor: 2 calls per open unit, 4 for
a conflicted PR, against 1; 100 open units is about 200 calls per on-demand run.

Token permission (DERIVED from GitHub's docs): check-runs needs `checks:read` on a fine-grained token or a
GitHub App. A permission 403 never falls back, so on such a token the gate parks unreadable and doctor's row
says nothing.

R4, the review gate: `reviewDecision` stays GraphQL (PR B moved only its CHANGES_REQUESTED half; see the PR B
section below), because REST cannot derive APPROVED / REVIEW_REQUIRED (MEASURED: the branch-protection
endpoint 404s, and rulesets are invisible to it). That residual `gh pr view <n> --json reviewDecision` read is
skipped when GraphQL is unavailable. Under `require_review: approval` an unreadable decision is not an approval,
so the gate then passes only on a trusted `sigma:approve` comment (OWNER, MEMBER or COLLABORATOR; #1398, `work.py`
`review_gate`) and parks without one. (This paragraph said approval mode always parked in a cloud session; #1398
changed that, and #2065 corrected the text.) `_unresolved_threads`
stays GraphQL (REST has no `isResolved`) and fails open internally; in a cloud session unresolved threads stay
invisible to the gate, while a native "Request changes" review is now visible over REST.

MEASURED: the orchestrator's live parity run on 25 PRs of this repository (`mergeable` agreed 25/25,
values `true` and `null` only; `mergeable_state` `blocked` and `unknown` only; check-run name / state set
25/25; `detailsUrl == details_url` on 2 PRs / 7 runs) and research's kubernetes/kubernetes run (2 PRs, 21 and
13 statuses, `context` / `state` / `targetUrl` equal). UNMEASURED: `mergeable: false` (a conflicted PR) and
six of the eight `mergeable_state` values; the in-progress / null-conclusion check-run shape; the first-GET
`mergeable: null` rate on open PRs; the real 429 body; REST vs GraphQL latency; any cloud-session run; a
GraphQL-fallback read and a REST read mixing shapes across consecutive gate rounds; the `checks:read` 403;
the 64-hex sha refusal. Also UNMEASURED and a known divergence: GraphQL's `statusCheckRollup` can carry
EXPECTED contexts (required status contexts not yet reported), while REST `commits/<sha>/status` never
returns them, so a BLOCKED PR waiting only on such a context parks "not safe to merge (BLOCKED)" instead of
waiting and arming `--auto`. That fails closed.

Remaining PR sites, still direct `gh pr` and still open on #895 (counts from the ratchet's `scan()`, PRINTED
after PR B): at that slice, work.py 7 (R4's residual `reviewDecision` read, R5 the sibling list, and writes W1-W5 including
`--auto`), doctor 5 (all non-PR sites), verify_merge 3 (`pr ready|create|merge`); TOTAL 47, a historical snapshot (the current ratchet total is 36). Next: R5; PR writes
are slices 4b/4c.

## Design-PR list and review-gate reads (#895 slice 4a-2, PR B)

R9 `work._find_design_pr` (merge_design / close_design) now calls `gh_api.open_prs_for_head_gh` (op
`pr_list_read`): ONE `GET pulls?head=<owner>:<branch>&state=open&per_page=30`, then per row `pulls/N` (url,
mergeable and state via the PR A mapping, fork via `_cross_repo`, head ref, `changed_files`) and ONE
`pulls/N/files?per_page=100`; ONE `gh pr list --head` fallback built inside `gh_api`, on a rate limit, 5xx or
transport failure only, never in a cloud session. The head owner comes
from the checkout's slug (`feature_sync.repo_slug`: config, else the local remote; no GraphQL); when it is
unknown gh's `{owner}` placeholder is sent. Fail closed: a list of 30 or more rows (REST and fallback), a
non-list body (blank output included), a non-object row, a malformed detail and a bad fallback row all raise and
become "could not look up a PR"; only a genuine JSON `[]` is "no PR". A short files page is a files/changedFiles
mismatch that the identity check refuses. Cost: 1 + 2N calls for N rows (N <= 29), against 1 `gh pr list`; no
cheap-field filter before the per-row calls (simplest, documented). Known divergence: `head=<owner>:` hides a
fork PR from ANOTHER owner (DERIVED); before, the list showed it and the identity check refused it. It cannot
read as "merged" because the real PR is still listed and the re-check treats `(None, None)` as proof only when
the list is genuinely empty.

R4 `review_gate`'s CHANGES_REQUESTED half now calls `gh_api.pr_changes_requested` (op `pr_reviews_read`): `GET
pulls/N/reviews`, 100 per page, at most 10 pages (a full page at the cap raises), ONE `gh pr view --json reviews`
fallback through the same reducer. Only APPROVED and CHANGES_REQUESTED decide; COMMENTED, PENDING and DISMISSED
are accepted and ignored (GitHub rewrites a dismissed review's own row to DISMISSED), and any other state
raises. The key is the lower-cased login; a null user or a login-less row is keyed by its own id, so a ghost
never clears another's request. Three behaviour changes, all deliberate: (1) the review read fails CLOSED in
every mode (changes mode used to pass on an unreadable combined read); (2) in changes mode an unreadable or
unavailable `reviewDecision` no longer returns pass, so `_unresolved_threads` still runs; (3) a
CHANGES_REQUESTED followed by a COMMENTED from the same reviewer now blocks (`latestReviews` kept only the last
review).

MEASURED (live gh, this slice): `{owner}` expands inside the query string of `gh api 'repos/{owner}/{repo}/pulls?head={owner}:<branch>...'`
from the cwd's remote; pulls LIST rows carry `mergeable: null` and `changed_files: null` (the `mergeable_state` of a list row is
UNMEASURED), while `pulls/N` carries them (so the detail read is mandatory). DERIVED from GitHub's docs, UNMEASURED:
the `pulls/N/reviews` shape and ordering (`submitted_at`, `id`), the DISMISSED rewrite, the `pulls/N/files` shape
(`filename`), the `gh pr view --json reviews` row shape and order, fork invisibility, the real 429 body, any
cloud-session run, and latency. Tests use injected runners only.

## Code-goal merge (#895 slice 4b-1)

`work.merge()`'s direct merge now calls `gh_api.merge_pr_gh` (op `pr_merge`): REST `PUT pulls/N/merge` with
`merge_method` and `sha` = the head gate() vetted, through `_rest_write(idempotent=False)`. ONE `gh pr merge N
--<m> --match-head-commit SHA` fallback (argv built inside `gh_api`) runs only on a `primary_rate_limit`, and
only while `graphql_available()` says so; never a retry, never a second fallback. Success is ONLY a JSON object
with `merged: true`. Every failure carries an outcome flag, decided by the `WRITE_POLICY` case of gh's stderr:

- Definite refusal (nothing landed; `PARK: direct merge of PR #N was refused (...)`, no read): `auth_401`,
  `not_found_404`, `invalid_422`, `permission_403`, `proxy_block`, `primary_rate_limit` (when the fallback is not
  allowed, e.g. in a cloud session, or when the fallback itself hit it), and any other 4xx in gh's stderr that is
  not a secondary rate limit: 405 (not mergeable, a required check not satisfied) and 409 (head moved: the PR is
  parked, its new head is never merged; a human unparks it and the next merge vets the new head). Invalid input (a non-numeric PR, a method
  outside merge/squash/rebase, a head that is not 40/64 lower-case hex) is refused before any call.
- Unknown outcome (the merge MAY have landed): `server_5xx`, `transport_ambiguous` (including a
  `TimeoutExpired`), `secondary_rate_limit` (rejected before the write like a primary one, but treated as unknown:
  safe, and it costs the stall below), `other_unparsed` with no status, and an empty, `null`, non-object or
  `merged`-not-`true` 2xx. A CLI-fallback refusal usually has no `HTTP nnn`, so it also reads as unknown (where a
  definite refusal would park at once). An unknown outcome is NEVER re-sent and NEVER sent via `gh pr merge` or
  GraphQL: `pr_landing_state` (ONE REST `pulls/N` read each) runs up to 3 times, 5s apart (bounded 10s), while the
  answer is still open/unknown. MERGED: the normal post-landing steps (branch delete, issue close, `merged`
  record) run and the line ends `(outcome reconciled: ...)`. CLOSED unmerged: `PARK: PR #N was closed without
  merging`. Still OPEN/UNKNOWN: `merge outcome unknown for PR #N (...) -- NOT retried and NOT sent via GraphQL;
  leaving PR #N awaiting merge ...`, which is NOT a park (a park is not swept by the merge-reconcile pass): the
  caller records `review` (awaiting_merge), the merge-reconcile pass records `done` once a REST read shows it
  merged, and if it never lands doctor's stuck-merge alarm names it after `MERGE_STUCK_SECONDS` (3 days). That
  3-day latency is the cost of every unknown outcome that did not land. The MERGED branch does not compare the
  merged head to the vetted one (`pr_landing_state` returns no head); the PUT carried `sha`, so this call could
  only have merged that head (a human or an earlier arm could still have merged a different one).
- A host that cuts the tool call mid-PUT leaves nothing recorded locally and the PR may or may not have merged.
  The lever is `loop.py record review` (sets awaiting_merge; the merge-reconcile pass records `done` once a REST
  read shows MERGED, and `record done` stays refused until then). Re-running `work.py merge` is not the lever: how it reads an already-merged
  PR was not changed or measured here and it may park a PR that did land. The sha guard only proves no different head can land.

No GraphQL, pending check (#2083): `--auto` is GraphQL and REST has no auto-merge, so when
`graphql_available()` is false (`SIGMA_GH_GRAPHQL=off` or `CLAUDE_CODE_REMOTE`; env/override only, no probe)
gate() first spends its configured REST wait (`work.merge_pending_wait_s`, default 450 s = `PENDING_ATTEMPTS` x
`PENDING_INTERVAL`, 45..7200 s). Checks that turn green inside it reach the REST merge with the vetted sha. A
check still pending after it is armed through the cloud proxy's CCR route, `PUT
repos/{owner}/{repo}/pulls/N/ccr/auto_merge` (`merge_method`, `sha`), only when every pending check is named and
required by the base (classic protection UNION rulesets), GitHub reports `mergeStateStatus` BLOCKED, and the repo
allows auto-merge. The route is UNCONFIRMED: no real cloud container has armed through it; its payload mirrors
REST `PUT pulls/N/merge` and the only source for it is the proxy's own 403 text quoted on #2083. So the PUT reply
is never trusted: Sigma prints `auto-merge armed on PR #N via the cloud REST route …` only after a REST read of
`pulls/N` shows `auto_merge` set, with this merge method, on the vetted head. A first read without it is re-read
once, 5 s later (how often an arm shows up late is UNMEASURED, and it could make this path park on most runs).
Anything else sends `DELETE …/ccr/auto_merge` (best effort; it also removes an auto-merge a human armed) and parks
`PARK: auto-merge arm on PR #N could not be confirmed (…)`. A PUT that is definitely refused parks `PARK: could
not arm auto-merge on PR #N via the cloud REST route (…)` with no read-back; one with an unknown outcome (5xx,
timeout) goes to the read-back. Residuals: a bypass-capable token may still see BLOCKED, and whether GitHub's
auto-merge honours that token's bypass is UNMEASURED; the head-pin residual: even if the proxy honours `sha`, a
later push by a write-access user keeps a GitHub auto-merge armed, as `--match-head-commit` does on the GraphQL
path. A pending set that does not qualify is not armed, `allow_auto_merge` is read only once every other clause
holds, and no merge is sent: `PARK: required checks still pending after <N>s and auto-merge cannot be armed
without GraphQL (<reason>); re-run work.py merge to wait again (…); if the re-run returns this line too, record
parked`. The BLOCKED clause applies to the cloud path only (#2083 reads AC-2 that way, pending the owner's
confirmation): with GraphQL available `--auto` is still armed for a NON-required pending set, which GitHub lands
at once, before CI answers, and that arm path is byte-identical to before. No extra wait is added beyond the
configured one, so the worst case is about 4 x that wait (22.5 minutes at the default, quality ratchet off;
docs/quality-delta.md).

Since slice 4b-2 the permission and protection reads that used to stop a cloud merge before this PUT are REST too
(next section); what a cloud session still cannot do is stated there. Under `SIGMA_GH_GRAPHQL=off` the
`graphql_available()` branches above are exercised without a cloud session.

Cost (Scalability): 1 REST PUT per landing (was 1 GraphQL `gh pr merge`), + at most 1 CLI fallback, + at most 3
REST reads on an unknown outcome: a hard ceiling of 5 GitHub calls for the landing step, independent of repo
size, per goal with no shared lock, so 10x/100x merges scale linearly against the REST core budget (5,000/h per
token, documented, UNMEASURED here). The PUT and the reads have no per-call timeout of their own (`_run` sets
none; existing ceiling).

Still deferred after 4b-2 (all GraphQL; `merge_design` and `close_design` moved in 4b-3 below):
`skills/sigma-rebase/scripts/verify_merge.py` (ready/create/merge). `reviewDecision` stays GraphQL by decision;
R5 `pr list --head` stays. The `--auto` arm stays GraphQL (REST has none).

UNMEASURED, plainly: the REST merge was never run against real GitHub or in a real cloud session. The PUT 2xx
body shape, the 405/409 statuses and bodies, the 429 body, CLI `--match-head-commit` vs REST `sha` equivalence,
the merge-queue behaviour of the CLI fallback, and real merge latency all come from GitHub's docs or from fakes.
Tests use injected runners and the fake gh only.

## Cloud merge (#895 slice 4b-2)

Three GraphQL reads stood between a cloud session and the REST PUT above. All three now go over REST
(`Refs #895`; the ratchet moves work.py 6 -> 5, TOTAL 46 -> 45, from the `post_review` literal only):

- `merge_rights`: `gh api repos/{owner}/{repo} --jq .permissions` (was `gh repo view --json viewerPermission`).
  The highest true of `admin`/`maintain`/`push`/`triage`/`pull` maps to ADMIN/MAINTAIN/WRITE/TRIAGE/READ; only
  the first three may merge. Fails CLOSED: a missing/null/empty/all-false `permissions`, a known key that is not
  a bool, non-JSON or any exception returns `could not determine merge rights (...)` (routes to `record review`).
  An unknown extra key is ignored.
- `protection()`: classic `branches/<base>/protection` UNION `rules/branches/<base>?per_page=100` (rulesets);
  the `nameWithOwner` GraphQL read is gone. Required checks are unioned by context name, reviews take the larger
  count. Each read is independent and ends as one of three things (#984): it REQUIRES something, it ANSWERED
  nothing (classic: HTTP 404 whose message is exactly `Branch not protected`, or a readable object that requires
  nothing; rules: a JSON list with no counted requirement), or it is UNREADABLE (any other failure, an empty or
  non-JSON body, a classic body that is not an object, a rules body that is not a list; an item inside a rules list
  that is malformed still contributes nothing). A requirement from either source reports `enforces` (the other
  source failing only undercounts). `not protected -- nothing is enforced` is reported only when BOTH sources
  answered nothing. Otherwise `protection()` raises `ProtectionUndetermined` (`protection could not be determined
  ...`, naming the source, its failure kind from `gh_api.classify`, and the lever; a classic 404 that is not the exact
  `Branch not protected` answer says `read failed (not_found, HTTP 404; not the "Branch not protected" answer)`, so a
  reworded GitHub body is diagnosable from the line) and `merge()` stops under BOTH
  `protected` and `always` with the routed `... merging it is yours to make (auto_merge: "<policy>")` ending
  (`record review`), before any arm or merge call. Which tokens reach that stop under `always`, and what was and
  was not measured about them, is in "What a stopped `always` costs" below (a READ or TRIAGE token never reaches
  `protection()`: `merge_rights` stops it first). A repo that enforces only through rulesets, such as this one (classic is a 404 here; re-read over REST on 2026-10-13: `branches/main/protection` answers 404 "Branch not protected" while `rules/branches/main` lists the pull-request and required-check rules), used to read as
  "not protected"; it now reads as enforcing.
- `post_review`'s comment: `gh_api.comment_pr` = `POST issues/N/comments` (non-idempotent write). ONE
  `gh pr comment` fallback only on a primary rate limit while GraphQL is available, so none in a cloud session.
  The comment URL (or `#issuecomment-<id>`) is the receipt source; a reply naming neither parks with the existing
  "ID could not be confirmed" line. Any other failure keeps `PARK: remote comment outcome ambiguous` and the marker
  reconcile; no retry and no GraphQL after an ambiguous failure.

What a cloud session still CANNOT enforce or do after this slice (exact, none of it new):

- Unresolved review threads cannot be read (`_unresolved_threads` is GraphQL). With GraphQL unavailable the review
  gate instead makes ONE REST read of the PR's line comments (`pulls/N/comments?per_page=1`): an empty list means
  no threads, so the merge may proceed; any comment, or an unreadable reply, REFUSES the merge (fail closed; hand
  resolve and merge, or re-run where GraphQL works). With GraphQL available nothing changes: `_unresolved_threads`
  runs and still fails open on a read error.
- `reviewDecision` is unreadable, so in a cloud session `require_review: approval` is met only by a trusted
  `sigma:approve` comment (#1398) and parks without one; `changes` mode works from the REST `pulls/N/reviews` list
  and the `sigma:` comments (now postable).
- The `--auto` arm is unavailable; a pending check that every clause above qualifies is armed through the
  UNCONFIRMED CCR route instead, and any other still-pending check parks after `work.merge_pending_wait_s` (450 s default).
- Deferred and still GraphQL: `verify_merge.py` (`merge_design` and `close_design` moved in 4b-3, below).

What `protection()` cannot derive: bypass actors (it counts every listed rule even when this token may bypass it, so it can
OVER-report "enforces", the same blind spot classic `enforce_admins: false` has; gate() and local verify still apply), `evaluate`-mode rulesets (documented as not listed; UNMEASURED), merge queue, required
deployments / workflows / signatures / thread resolution, and more than 100 rules (`per_page=100`, no paging; an
overflowing requirement is missed, which UNDERCOUNTS, the safe direction). Residual, unchanged by #984: a rules list
that was READ but not UNDERSTOOD is still an answer of nothing, not an unreadable source. A recognised rule type with
missing or unparseable parameters contributes nothing, and so do the rule types that are never counted (merge queue,
required signatures, workflows), so a ruleset-only base can still read `nothing is enforced` while one of those is
set; and a rules reply of exactly 100 items may be truncated (`per_page=100`, no paging), which undercounts.

What a stopped `always` costs (#984, named): `always` used to merge with a WARNING when a protection read failed; it
now stops until the token can read both sources.

WHICH TOKENS STOP. `merge()` calls `merge_rights` FIRST: a READ or TRIAGE token ends at `PR #N opened — read access on
this repo — a maintainer merges` (`triage access` for TRIAGE) and never reaches `protection()`, so it is not affected. What does reach `protection()`
and stops under `always` is expected to be a WRITE- or MAINTAIN-level token without admin rights, and any token on a repository whose
plan has no rulesets, because for them the classic read is not an answer (and on such a plan the rules read is refused
too). A base whose rulesets show a requirement still reads `enforces`.

MEASURED, and no wider than this: (a) reproduced on 2026-10-28 with read-only GETs on a public sample repository, with
a token whose permissions there were `admin: false, push: false, pull: true`: `GET branches/<b>/protection` answered
HTTP 404 with the body `{"message":"Not Found",...}` (not `Branch not protected`), `GET
rules/branches/<b>?per_page=100` answered `200 []`, and `GET branches/<b>` showed `"protected": false`. That shows what
the endpoints answer to a token without admin rights; that token class is itself stopped earlier, by `merge_rights`.
(b) Measured once and NOT reproduced, with a write-level token lacking admin rights on two private repositories on a
plan without rulesets (names deliberately withheld): the classic read answered 404 `Not Found`, the rules read answered
403 with the text 'Upgrade to GitHub Pro or make this repository public to enable this feature.', and `GET branches/<b>`
showed `.protected` false. Also MEASURED 2026-10-28: the three classic 404 bodies are told apart by message only
(`Branch not protected`, `Branch not found`, `Not Found`); `rules/branches/<b>` answers `200 []` for a public repository
with no rulesets.

(c) MEASURED (#2144, reported from a cloud session and reproduced from a second one in the same environment): a
GitHub App-style token whose `GET repos/<o>/<r>` `permissions` read admin, maintain, push, triage and pull all true
answered the classic read HTTP 403 `Resource not accessible by integration` and `rules/branches/<b>?per_page=100` `200
[]`. That 403 is the credential's, not the branch's: the same answer would come for the default branch. It used to end
every cloud `--land` run under `always` at the stop. Now, ONLY when all three hold, `protection()` reports the base as
not protected (and `always` merges with the usual WARNING): the classic read is a permission 403 (not a 404, 5xx, rate
limit or transport failure), the rules read answered a JSON list with nothing counted, and `GET branches/<b>` read a
boolean `protected` that is `false`. A missing, true, non-boolean or unreadable flag, a failed rules read, or any other
classic failure still raises `ProtectionUndetermined`. Where the stop still applies, `record review` given the merge
line as its detail puts it in the issue note, so a person sees why the loop did not merge.

UNMEASURED: maintain-level tokens; a write-level token on a plan that has rulesets (expected to read as (b), not seen);
GitHub Enterprise Server; fine-grained tokens; a live `--land` run through the fallback to a merged PR (only offline
tests with a stubbed `api` ran, each clause broken alone and seen red); whether `protected: false` can be trusted for a
base enforced only by a ruleset (the rules read is what covers that case); the
private free-plan CLASSIC 403 body (the 404 in (b) is what was seen; `strict_protection`'s docstring in
`skills/sigma-status/scripts/merge_queue.py` records a 403 on that endpoint from an earlier observation). So how many
installs `always` now stops on is unknown.

CONSEQUENCE AND LEVER. On a repository whose plan has no rulesets, every PR under `always` now ends at the routed
stop, and the only lever that works there is merging by hand: a plan limit cannot be fixed by token access. Elsewhere
the stop-line levers apply: re-run `work.py merge` (a retry merges nothing until protection can be read; it does
re-enter the gate, so a BEHIND branch can still be rebased and force-pushed, and once protection reads it merges),
give the token read access to branch protection and rulesets (the line adds, only for a classic 404 that is not the
answer, that a 404 `Not Found` was the classic answer for every token without admin rights measured), or merge by
hand. This default is owner-reversible: stopping only under `protected` is a three-line change in `merge()`'s `except
ProtectionUndetermined` block (return the stop only when the policy is `protected`, otherwise fall through with the
guarded flag false and the exception text as the detail), after which `always` merges with the WARNING again.

MEASURED locally 2026-10-11 against OWNER/NAME: `GET repos/OWNER/NAME` returns
`permissions` admin/maintain/push/triage/pull; `rules/branches/main` returns a `pull_request` rule
(`required_approving_review_count` 1) and a `required_status_checks` rule (context `test`); classic protection is a
404; both `sdlc%2F895` and `sdlc/895` are accepted by `rules/branches/`.

UNMEASURED: that a cloud session's token receives `permissions` on `GET repos/{o}/{r}`; the rules read, the comment
POST and the merge PUT through the cloud proxy. Tests use injected runners and the fake gh; one end-to-end test
runs `merge()` with every GraphQL-shaped argv raising and the REST line-comment read serving `[]`; its twin serves one
line comment and asserts the refusal and no PUT.

Cost: net 0 calls per merge (+1 REST rules read, -1 `nameWithOwner`, -1 `viewerPermission`), all REST core, per
goal, no shared lock. `post_review`: 1 REST POST (was 1 GraphQL) + at most 1 CLI fallback.


## Design-PR merge and close (#895 slice 4b-3)

`work.py merge-design` / `close-design` (goal-review CONFIRM and REJECT) no longer call `gh pr merge` / `gh pr close`
(`Refs #895`; the ratchet moves work.py 5 -> 3, TOTAL 45 -> 43). The lookup (`_find_design_pr`) was already REST
(4a-2 PR B) and its identity checks are unchanged.

- Merge: `gh_api.merge_pr_gh` (the 4b-1 helper): REST `PUT pulls/N/merge` with the configured `merge_method` and the
  HEAD SHA OF THE ROW THE IDENTITY CHECK VETTED. `open_prs_for_head_gh` rows now carry `headRefOid` (REST
  `head.sha`; the `gh pr list` fallback requests it too), so the merge is pinned to the files that were checked,
  not to whatever the head is a moment later. A row with no valid sha is not merged (`could not merge ...`).
  ONE `gh pr merge N --<m> --match-head-commit SHA` fallback on a primary rate limit only, only while GraphQL is
  available (so none in a cloud session). The old 2-attempt retry (`_retry_gh`) is gone: a merge is not idempotent.
- Close: `gh_api.close_pr_gh`: the optional comment first (`comment_pr`, non-idempotent, a failure raises BEFORE
  any close, so nothing is closed), then `PATCH pulls/N state=closed` (idempotent: a 5xx may fall back to ONE
  `gh pr close N`, a transport failure may not). Success is ONLY a body whose `state` is `closed`.
- Reconcile, not inference. After any failure that may have landed (merge: `outcome_unknown`; close: any failure)
  the result is decided by ONE REST read of the PR itself (`view_pr_gh`, field `state`): only a positive `MERGED`
  (merge) or `CLOSED` (close) is reported as done, with `(confirmed on re-read after an unconfirmed reply)`. OPEN
  reads `could not merge|close PR #N (still open on re-read ...)`. A blank, truncated, `null`, `{}`, malformed or
  unreadable re-read, or an unknown state, reads `could not merge|close PR #N (outcome unconfirmed: it may have
  merged|closed -- check it by hand ...)`; it is never success. This replaces the old "the open-PR list came back
  empty, so it landed" inference, which could not tell a merge from a close by someone else or from a degraded
  empty list. A definite refusal (401/403/404/422, 405/409, a primary rate limit) is reported without a re-read.
  A re-read that finds the PR CLOSED unmerged (merge) or MERGED (close) is named as that, not as success.
  A failed close after the comment landed leaves the comment on an open PR; re-running `close-design` posts the
  comment again (bounded, visible, accepted: the alternative is closing without the reason).
  The returned strings never embed gh output (they land in a goal-review comment); detail goes to stderr.
- Not changed: `merge_design` stays gated by `work.enabled` and `auto_merge != off`; `close_design` stays ungated.
  Both still need goal-review's own CONFIRM/REJECT decision; nothing here merges or closes by itself.

NOT in this slice: `skills/sigma-rebase/scripts/verify_merge.py` (`pr ready`, `pr create`, `pr merge`, 3 ratchet
sites, human-attended). It has its own runner convention and receipts and must not import the loop skill's modules
(the rebase skill documents that boundary), so it needs its own design. It stays GraphQL, so a cloud session
cannot run the attended rebase-and-land tail.

Cost: merge 1 PUT (+1 CLI fallback, + 1 re-read on an unknown outcome); close 1 comment POST + 1 PATCH (+1 CLI
fallback, + 1 re-read); no shared lock, linear in the number of design PRs.

UNMEASURED live: the PUT / PATCH / comment POST bodies and statuses (derived from GitHub's docs), the PATCH 2xx
`state` value, the `headRefOid` field of `gh pr list --json` on the fallback, and everything through a real cloud
session. Tests use injected runners and the fake gh only.

## Runner seams (#895 slice 3b)

Six `["gh", *args]` seam literals no longer spell the argv themselves: `ledger._run_gh`, `feature_owner._run_gh`,
`cross_repo._run_gh`, `status._github_counts` (x2) and `board_setup.Board.gh` now go through `gh_api.run_gh`
(returns `(rc, out, err)`; a timeout is `(124, "", ...)`; any other exception propagates) or `gh_api.gh_argv`
(`["gh", *str args]`). These were already `gh api ...` calls (the board seam also runs `gh api graphql`, i.e. Projects v2,
which slice 5 gates rather than migrates), so this is a spelling change, not a behaviour migration. The ledger seam now loads
`gh_api.py` on first use in each process (the hook path pays that load; latency UNMEASURED). One behaviour change: a timeout now exists where none did (ledger 15 s, because a
PreToolUse hook reaches it, a judgement and UNMEASURED; feature_owner 120 s; cross_repo keeps its 30 s). `close_pr_gh`
now also rejects a 200 whose body says `merged: true`. Cost: the same single `gh` spawn per call, no per-item
growth. NOT moved: every `label create` (slice 3c), `sources.note()`, `define.py`, `status.py`'s no-sources
fallback, `doctor.py`, the board sites (gated by slice 5, still `gh`), `work.py` x3, `verify_merge.py` x3. Nothing here is tested live.

## Board (#895 slice 5)

One gate, `GitHubSource.board_active` = `discovery.github.project.enabled` AND GitHub GraphQL reachable
(`gh_api.graphql_available()`, environment only: no probe, no network). When GraphQL is unavailable
(`CLAUDE_CODE_REMOTE`, or `SIGMA_GH_GRAPHQL=off`) every Projects v2 call the loop makes is SKIPPED, not failed:
never raised, never parks a goal, and `sdlc:*` labels remain the source of truth. Exactly ONE stderr notice per
process (`phase_report.py` runs as a fresh process per phase boundary, so a cloud user can see it at each
boundary; a long-lived watch daemon prints it once ever):

    sigma: GitHub GraphQL is unavailable here (cloud proxy or SIGMA_GH_GRAPHQL=off); Projects board calls are skipped this run. sdlc:* labels remain the source of truth.

Off in cloud: Projects v2 card moves, custom/priority field writes, archive, backlog seeding, the Phase field, and
the board-queue pick (it falls back to the label queue). `promote`, `unpark` and `auto_unpark` read `board_active`,
so a skipped board never prints a false "board card did not move" hint. `/sigma-status` appends
`board: skipped (GraphQL unavailable); labels are the source of truth` when the board is configured and skipped,
and the doctor's pick-path row says `board skipped: GraphQL unavailable`.

Still GraphQL, deliberately NOT gated (label writes and timeline reads, not the board): `_swap_labels`,
`_label_node_ids`, `_issue_node_id`, and `reconcile`'s timeline reads. Also ungated: the operator-invoked
`board_migrate.py`, `board_setup.py`, `board_layout.py` and the doctor's own board reads; they run on an explicit
human gesture, already fail open to could-not-check or refuse without the `project` scope, and a silent skip would
hide the failure the operator invoked them to see.

Cost: one environment lookup per guarded call, O(1), no growth. Recovery: unset the variable or set
`SIGMA_GH_GRAPHQL=on`; the next process mirrors again and the existing backlog sync re-seeds skipped cards.
MEASURED: a recording-fake test (the board-gate test) and the unchanged boardfake suites. NOT tested in a
real Claude Code cloud session.

## Running the loop in a Claude Code cloud session (#895 slice 6)

NOT run in a real Claude Code cloud session: everything here is from code, tests and docs (UNMEASURED until the
smoke test below is run).

Prerequisites: a Sigma release that ships this slice, `python3` in the cloud image, `gh` authenticated with `repo`
scope, a GitHub remote in the checkout (the `{owner}` and `{repo}` placeholders in `gh api repos/{owner}/{repo}/...`
resolve from it), and `discovery.source: github`. The placeholders resolve from the checkout's git remote; if a cloud
checkout's remote is a proxy URL they do not resolve and every rewritten prose command fails. The lever is
`GH_REPO=owner/repo` in the environment (UNMEASURED: first verify with `gh api repos/{owner}/{repo} --jq .full_name`
that the placeholders resolve at all).

Detection: `SIGMA_GH_GRAPHQL=off|on` first, then `CLAUDE_CODE_REMOTE` in {true, 1}; environment only, no probe,
no network (`gh_api.graphql_available`).

ON in a cloud session: REST issue and PR reads and writes, the REST `PUT pulls/N/merge` carrying the vetted head
sha, and `merge_rights` over REST (slice 4b-2). The loop's skill prose now reads and labels issues with
`gh api repos/{owner}/{repo}/...`, and `Bash(gh api *)` is granted next to the old grants.

Grant breadth (decision): `Bash(gh api *)` allows any REST write and `gh api graphql`. It is as broad as the
`gh issue` / `gh pr` grants it sits beside; narrowing patterns would block the `pulls/` and `labels` forms the loop
prose needs (issue and PR reads, the triage label POST). Revisit with a per-endpoint allowlist if the owner wants one.

OFF (GraphQL): the Projects board is SKIPPED with one stderr notice per process (slice 5); `--auto` is not armed,
so a pending check is waited for (`work.merge_pending_wait_s`, 450 s default) and then armed through the UNCONFIRMED CCR route only when the base requires every pending check, else parks; `reviewDecision` is unreadable, so
`require_review: approval` is met only by a trusted `sigma:approve` comment (the post-PR review posts one),
`changes` works; a PR with line comments needs a human (any comment refuses the
merge); thread resolution is unreadable; draft readiness and merge-queue landing are unavailable.

OWNER SMOKE TEST (UNMEASURED until run):

1. Label ONE small, low-risk issue `sdlc:goal`.
2. Start a Claude Code cloud session on the repo (for example `claude --cloud` or a routine; the flags are NOT
   verified here, check your Claude Code version), with `require_review` off or `changes`.
3. Run `/sigma-loop`.
4. Expected: it claims the issue, reads it with `gh api`, opens a PR, merges by REST with the sha, the labels
   settle, ONE board-skipped notice, no GraphQL error.

Record: the Sigma version, the session transcript, the notice text, whether `GET repos/{owner}/{repo}` returned
`permissions`, whether the `{owner}/{repo}` placeholders resolved (or `GH_REPO` was needed), whether the rules read, the comment POST and the merge PUT passed the proxy, and every park reason
verbatim.

ONE GOAL, UNATTENDED, TO A MERGED PR: `/sigma-goal <N> --land` (#2065). For the owner who picks the issues and starts
one cloud session per issue. It takes ONE named issue through the loop's own picker scoped to it (`loop.py next
--land N`, REST: one issue read, the claim's label write falling back to REST), runs `/sigma-loop`'s per-goal steps
with no gate pauses, then the landing path above, and ends in exactly one of merged, parked or failed. It needs
`work.enabled: true` and `work.auto_merge` of `protected` or `always` (refused up front otherwise). Under
`require_review: approval` the post-PR review's own `sigma:approve` comment satisfies the gate here. What parks in the
cloud and not on a laptop: a check still pending after `work.merge_pending_wait_s` (450 s default) that the base
does not require, or whose CCR arm could not be confirmed, and any PR line comment. A PR left awaiting
merge is not finished by any machine once the container is gone: GitHub closes the issue on merge only when the PR body
says `Closes #N`. Details: `skills/sigma-goal/references/land.md`. Tested with fakes (`tests/test_goal_land.py`: the
landing gestures from PR open to `record done` with every GraphQL-shaped call refused); UNMEASURED in a real cloud
session. A repository whose ruleset reports every PR BLOCKED can opt in to merging through the
account's bypass: [Merging through the account's ruleset bypass](#merging-through-the-accounts-ruleset-bypass-2092).

OWNER SMOKE TEST for `--land` (UNMEASURED until run): with `work.enabled: true`, `work.auto_merge: always` and
`require_review: approval`, start one cloud session on ONE small `sdlc:goal` issue and run `/sigma-goal <N> --land`.
Expected: the pick claims it, the phases run with no pause, a PR opens, a `sigma:approve` comment is posted, the merge
lands by REST, the issue closes, and the final message says **merged**. Run it on a repository where the token can read
branch protection and rulesets; on one where it cannot, expect a parked `could not be determined` ending instead (the
`protection()` note above). Record what the smoke test above records, plus the final message verbatim.

What is still open is in "What remains (#895 slice 7)" below.

## The team ledger from a cloud container (#2076)

A cloud container is a fresh clone with no `.sdlc/ledger` worktree and no watcher, and it may be gone minutes after
it opens its PR. With `ledger.enabled: true` the loop now publishes its own entries, so the claim, the keep-alive
and the outcome reach the `sdlc-ledger` branch on origin without a daemon and without GraphQL:

- **When.** At the claim, at each lease renewal, and at the outcome (`done`, `parked`, `failed`, the
  awaiting-merge hold and `release`). Those verbs only mark the entry; the outermost `loop.py` call publishes ONE
  time after the verb returns, so a `next-batch` pays once and no claim or merge lock is held across the network.
  Any other Sigma process that records through `loop._claim`, `_record` or `_release` in-process (`work.py start`'s
  stale-resume, `/sigma-scope` assign, the liveness-prune CLI) publishes ONE time as it exits normally (#2081): the
  first mark in a loaded copy of `loop.py` arms an `atexit` hook that flushes every directory still marked. "Once" is
  per loaded copy, which is normally once per command: `loop._load("sync")` and `work._load("loop")` do not cache, so a
  process that loads a second copy arms a second hook, with its own marks and its own deadline, and a second copy of
  `sync.py` says its stderr notes again. A process ended by SIGKILL,
  SIGTERM or SIGHUP, or by `os._exit`, runs no exit hook and publishes nothing. SIGTERM is what container teardown
  sends, so the exit flush does NOT cover a container that is torn down; SIGINT does run it (it raises
  `KeyboardInterrupt`, which unwinds to a normal exit). Checked with a one-file Python child on macOS, Python 3.13.4:
  SIGINT ran the hook, SIGTERM, SIGHUP and SIGKILL did not (not checked in a container). No signal handler is added.
  The Slack listener ends its own signal handler with `os._exit(128+signum)`, so there the hook never runs and a cap of
  64 marks per directory only bounds the memory the marks take. In every one of these cases the entry is on disk and
  the next flush (the next `loop.py` call in that checkout) or watcher tick carries it, or `python3 sync.py publish
  .sdlc` does. The exit flush shares ONE deadline across every directory of one loaded copy
  (`SIGMA_LEDGER_PUBLISH_DEADLINE`, default 90 s): a directory that gets no time keeps its marks and one stderr line
  says so. Worst case, arithmetic from the
  code and NOT a measurement against a hung git: once the shared deadline is spent every remaining directory is
  skipped and every later git call of the running one fails at once, so the overshoot is ONE stale-rebase clearing,
  not one per directory. That step keeps its own three 15 s budgets (two `rev-parse`, one `rebase --abort`), so the
  exit holds for about 90 s + 45 s = 135 s per loaded copy at most from the budgets alone, and each timed-out git can
  add up to 7 s
  of kill grace (SIGTERM, a 2 s wait, SIGKILL, a 5 s wait), which is under 165 s counting the three calls and the
  one running at the deadline. Other writers of the entries stream
  (`blockers.py`, `cross_repo.py`, `spend_approval.py`, `feature_*`, `handoff.py`, `unit_completion.py`,
  `verify_merge.py`, `agent_watch.py`, `comment_watch.py`, `assign.py`'s note) call `ledger.safe_append` directly and
  do NOT arm the hook: they ride the next publish of the same actor or the watcher tick.
- **The worktree.** When `.sdlc/ledger` is not a worktree it is created from origin through `sync.py init`
  (plumbing only), and kept out of the code checkout's `git status` through `.git/info/exclude` when the repository
  does not ignore it. The code checkout's HEAD, index and working tree are not touched.
- **Bounded and fail-open.** Every git call shares one wall-time limit (`SIGMA_LEDGER_PUBLISH_DEADLINE`, default 90
  seconds), runs in its own process group with no credential prompt, and is ended with SIGTERM and then SIGKILL on
  overrun. A push that is refused or times out prints
  `ledger: NOT published (<why>) -- no other machine can see this <entry> yet ...` on stderr, with any URL
  credentials removed, and the run goes on; the entry stays on disk and the next loop step retries it. A reason that
  fails the same way on every later step until a person acts (a lock that cannot be made, a symlinked lock file, a
  rebase `git rebase --abort` cannot clear) says instead that the entry will publish once the named cause is cleared.
  `ledger.publish_on_write: false` keeps the old behaviour (nothing is published by the loop).
- **No watcher in a cloud session.** `_ensure_watcher` returns early when `CLAUDE_CODE_REMOTE` is `true` or `1`: a
  container can be gone before the next tick. On a laptop a live watcher still carries the entry and the loop does
  not race it. A laptop whose ledger had no worktree now gets one on the first claim (the opt-in is
  `ledger.enabled`), but a worktree the loop made for itself starts NO watcher (a marker,
  `.sdlc/state/ledger-self-created`, says so); running `sync.py bootstrap .sdlc` (what `/sigma-ledger` runs) is the
  explicit enrolment that clears it.
- **One publisher at a time (#2081).** Every path that rebases, resets, aborts or creates the ledger worktree takes
  one kernel `flock`, `.sdlc/state/ledger-sync.lock` (gitignored, never in the root checkout): `publish`, `pull`,
  `publish_receipt`, the ledger re-root and `publish_entry`. `publish_entry` (the loop's own flush) WAITS for it, bounded
  by the same deadline as its git calls; the watcher's `sync.py publish` and `pull`, the Slack listener, `dag_lease`
  and `bootstrap` take it without waiting and answer `publish deferred ... another ledger publisher holds the worktree
  lock (pid N (verb), held Ns)`; the next tick retries. A waiter that runs out of time prints
  `ledger: NOT published (another publisher holds the ledger worktree: pid N (verb), held Ns)`. With the lock held,
  the stale-rebase abort that `publish_entry` runs first can no longer abort another process's LIVE rebase. The
  lock file holds one line, `pid=<n> verb=<v> since=<epoch>`, written after acquiring and cleared before releasing, so
  `cat .sdlc/state/ledger-sync.lock` names the holder and an idle lock file is empty. **The lock file is never written
  through a symlink (#708):** it opens through `state.safe_state_open` (an lstat walk, `O_NOFOLLOW`, a regular file
  only), so a symlink at it, or a symlinked `state/` above it, makes every locked verb defer
  (`cannot take the lock: REFUSED: <path> is a symlink under .sdlc/ ... Fix: git rm the committed symlink`;
  `publish_entry` prints `NOT published`) and nothing outside `.sdlc` is created or emptied. `ledger.py`, `assign.py`
  and `liveness_prune.py` reach this lock without the entry guard `loop.py` and `work.py` run, which is why the check
  lives here; the holder probe never opens or creates through a symlink either, and `publish_entry`'s
  `ledger-self-created` marker follows the same rule. `SIGMA_LEDGER_ALLOW_UNSERIALISED` does not lift it. The kernel
  drops the lock with
  its process (SIGKILL or a reboot: no clock, no sweep), and a waiter probes the lock before it reports a record, so a
  dead holder's stale record is never named. **Lever for a wedged holder** (alive, held longer than 300 s, which the
  waiter's line marks `looks wedged`): end that pid AND any `git` it started in the ledger worktree (`ps` for
  `git -C <checkout>/.sdlc/ledger`; git runs in its own session, so ending the Python holder does not end it), then run
  `python3 sync.py publish .sdlc`, which takes the same lock without waiting and cannot stall anyone. A rebase directory
  a dead holder left behind is cleared first thing by the next `publish_entry` (residual (g) lists the other paths
  that abort a rebase); when `git rebase --abort` cannot clear it, `publish_entry` prints `NOT published` and says a
  rebase is still in progress instead of publishing from the middle of it (residual (h) has the lever). **Where the lock cannot be made** (a platform with no
  `fcntl`, such as Windows, or a filesystem whose `flock` is unsupported: any error other than "would block") **this
  lock REFUSES by default**, as AGENTS.md SAFETY asks: `publish`, `pull`, `publish_receipt`, the re-root and
  `publish_entry` stop before any git runs, one stderr line per loaded copy of `sync.py` (normally one per command)
  says why, and every deferral names the lever,
  `SIGMA_LEDGER_ALLOW_UNSERIALISED=1` (`true` and `yes` count too, in any case; anything else does not). Set it only
  where you accept that two publishers in one checkout can then collide, which is how publishing behaved before #2081;
  each loaded copy of `sync.py` (normally one per command) then prints one line saying it is not serialising. The cost of refusing: on such a platform every ledger
  publish defers until the operator opts in. The older locks (`_knowledge_lock`, `loop._try_acquire_claim_lock`,
  `feature_sync`) still fail OPEN there; this change does not touch them. Queueing cost: a
  waiter now queues behind tick callers that have no deadline of their own (`_ensure_ledger_delivery`, the Slack
  listener, `dag_lease`), so a hung git in one of those holds every `publish_entry` in the checkout until its 90 s is
  up. The ceiling is ONE ledger-worktree mutation at a time per checkout, with no FIFO order (waiters poll every 0.05
  to 0.1 s). Arithmetic on the research dossier's one measurement (a publish with one new entry took a median 0.236 s,
  at most 0.255 s, against a local bare origin on macOS; NOT re-measured, NOT a queue run): about 0.7 s of queue at the
  default three concurrent goals, about 7 s at 30 and about 71 s at 300, which is barely inside the 90 s limit; a real
  remote multiplies every term by its round trip (UNMEASURED). Polling costs about 3,000 to 6,000 `flock` calls a
  second in total at 300 waiters (arithmetic, not measured).
- **A writer identity per container.** Every cloud container reports one hostname, so the host token (the middle of
  `<actor>-<host>.<pid>`) is salted with an id that is the container's own: random, written once into a fixed
  directory (`/tmp`, then `/var/tmp` when `/tmp` cannot be written; the environment, `TMPDIR` included, is NOT read;
  every candidate is read before one is written, and the first valid id wins; published with a hard link, so no reader
  sees it half written), and read back only when it is 32 hex digits. This holds on POSIX, where cloud containers run;
  a non-POSIX platform keeps the platform's temporary directory (its id path can still follow the temporary
  directory), because there is no `/tmp` to pin. If neither directory can be written the token falls back to a hash of
  the boot id and the start time of pid 1, which is weaker on a shared kernel. The directory is world-writable, so what is at the file's name is not trusted: it is opened without following a
  symlink and without blocking, and used only when it is a regular file owned by this OS user holding 32 hex digits
  of text. A symlink, a FIFO (a plain read would wait for a writer for ever), another user's file or bytes that are
  not text are treated as no id there: never read through, never waited on, never an exception, and the reader goes
  on to the next directory, then to the kernel-derived id. A local user can therefore no longer choose the id, but can
  still occupy the name and so push this container to the next candidate; a process of the same user can still write
  it, as before. Nothing secret is read. A laptop's token is unchanged; `ledger.host_alias` is kept but gets
  four hex digits of the container id appended in a cloud session. **One token per container is NOT promised in every
  layout (ticket T4):** a sandboxed shell that can write neither directory computes its first token from the
  kernel-derived id, and an unsandboxed process then writes a random id, so one container can still carry two tokens.
  Not measured: whether a real container's sandbox can write either directory. **On upgrade** a container whose id file
  was in a `TMPDIR` other than `/tmp` reads its own earlier claim as another machine's, once: the claim lapses at its
  lease TTL (default 12 hours) or an operator ends it with `python3 loop.py release <sdlc_dir> <goal>`. Where
  `tempfile.gettempdir()` already resolved to `/tmp` (measured on a macOS machine with `TMPDIR` unset, NOT on a Linux
  container) the path, id and token do not change. Cloud containers are short-lived and a plugin is not upgraded
  mid-life, so the expected frequency is near zero; that is not measured.
- **The keep-alive.** While a run holds a claim, `note`, `agent-start`, `agent-beat` and `verify` write a
  `lease-renew` entry at most once per a third of the lease TTL (4 hours of the default 12). Another machine's reader
  extends the lease only for a renewal by the holder: the same actor, the same machine and a compatible run (a run id
  absent on either side is compatible). A renewal dated more than 15 minutes ahead of the reader's clock is not
  believed. An older Sigma on another machine ignores `lease-renew` and keeps reaping, so upgrade readers first.
- **A reclaim needs origin's word.** When `_auto_reclaim_stale_claims` finds an expired claim written on ANOTHER
  machine, it fetches the ledger branch (read-only, no rebase, no worktree move), reads the entries from the fetched
  ref, and releases only a claim that read still shows open and expired, using the actor and run origin shows. A
  failed read, a missing branch or no remote releases nothing and prints why. Origin is asked at most once per sweep
  and at most once per 5 minutes per checkout. A claim written on this machine, or by a pre-#540 writer with no
  host, is released as before.

MEASURED (offline, real git against a local bare origin; `tests/test_ledger_publish_entry.py`,
`tests/test_ledger_cloud_claims.py`, `tests/test_ledger_cloud_run.py`): a fresh clone publishes its claim and leaves
HEAD, index and status unchanged; 16 clones publishing 3 rounds at once land every entry (the old retry, five
attempts with no pause, lost 25 to 27 of 48 in the same race; that smoke test lost one entry once on a heavily loaded
machine and passed in isolation); a refused push is printed and the run continues; a
reclaim of another machine's claim is held back when origin shows a renewal.

MEASURED for #2081 (macOS, git 2.46.2, a machine under load, local bare origin; every figure is from the run that
produced it and none is from a Linux container or a real remote). Each guard was shown failing on the four-file command
with no flags before its fix: the publisher that found another process's live rebase aborted it (`the live holder's
rebase was aborted`); a publisher ran git while another process held the lock; 15 of 18 processes (three rounds of six)
printed `NOT published` for an entry that had landed (the same count in two runs; with the lock, none); a fresh process
that called `_release`, `_record(..., "done")` or `work.py`'s stale-resume left nothing on origin and each now puts
exactly one entry there as it exits, with no real `gh` reached; the id path took four different values for four
`TMPDIR`s, two processes with two `TMPDIRs` carried two host tokens, and a holder's own lease renewal was not written;
a forced 10 s retry pause carried a 2 s step 9.1 to 9.3 s past its deadline and now ends 0.01 s past it. Four-file
command: 69 tests before, 118 after, `118 passed in 262 s` on a machine with a load average of about 13 (the researcher's
quiet-machine baseline for the 69 was about 166 s). The memory cost of the exit hook in the test suite, on
`tests/test_merge_reconcile.py` (59 tests, serial, `/usr/bin/time -l`): peak resident set 276 MB with no hook, 696 MB with
the hook and without the suite's fixture, 272 MB with the fixture. Every clause of every new guard was broken on its own
and its test seen red (the list is in the pull request).

FIX ROUND 1 for #2081 (the same machine and git; the reviewer's findings, each shown failing before its fix with the
four-file command on a copy of the tree with only the new tests in: `46 failed, 142 passed in 273 s`): a lock that
cannot be made no longer fails open (every locked entry point ran git with no lock; now none does without
`SIGMA_LEDGER_ALLOW_UNSERIALISED=1`); a rebase that `git rebase --abort` could not clear was published over and printed
`published` (now `NOT published`); a non-UTF-8 file at the id path raised `UnicodeDecodeError` out of `container_id`, and
a FIFO there hung the read until the test's 20 s timeout; a symlink at that path was followed. Two new deterministic
probes hold the lock across every git call of `publish_entry` and of each tick verb; they pass on the code as it was
and fail only when the lock is released early (they are the guard against that, not a measurement of anything).
After the fixes the four-file command gives `188 passed in 200 s`, exit 0, on a machine with a load average of about 6
(188, not 118: 71 tests were added and one test that stayed green with the fixture it named removed).

ONE FINDING that changes what "safe on disk" means (git 2.46.2, MEASURED): `git rebase --abort` discards uncommitted
changes to tracked files. So when a publisher dies mid-rebase and the next `publish_entry` clears the rebase, an entry
appended to an entries file the dead publisher had already tracked is lost, not deferred. See residual (a).

FIX ROUND 2 for #2081 (the same machine and git; the second reviewer's findings, each shown failing before its fix with
the four-file command on a copy of the tree with only the new tests in: `23 failed, 214 passed in 150 s`): the lock
file was truncated and written THROUGH a committed symlink (the victim was left empty and `ledger: published` was
printed; now every locked verb defers and the victim is byte-identical, for a symlink at the file, a dangling one and a
symlinked `state/`), `publish_entry`'s `ledger-self-created` marker had the same hole, an empty `CONTAINER_ID_DIRS` with
a pinned id path raised `IndexError` out of `container_id`, and the NOT-published tail promised a retry that a lock
refusal cannot get. Some new tests pass on the unfixed code ON PURPOSE: they pin behaviour the code already had and go
red only when a clause is removed (the `rebase-apply` marker, the release of the lock and the clearing of its record on
every way out, the validation of a refused branch or remote AHEAD of the lock, the exit flush handing its remaining time
to `publish_entry`, the id writer never writing through a planted symlink or FIFO). After the fixes the four-file
command gives `238 passed in 131 s`, exit 0, on a machine with a load average under 5.

To check these claims on your own checkout, run
`python3 -m pytest tests/test_ledger_lease_renew.py tests/test_ledger_cloud_claims.py tests/test_ledger_publish_entry.py tests/test_ledger_cloud_run.py`.
Each guard was also broken on its own and seen to fail that gesture (see the pull request for the list).

NOT MEASURED: no controlled run has pushed the ledger branch from a real Claude Code cloud container. An adopter's ledger
branch holds many `sync.publish` commits authored from cloud sessions, which is evidence that pushes landed, not a
measurement. The container-id file, the proxy's treatment of git over the remote, and the 90-second limit against a
real remote are all untested there. Also not measured for #2081: `flock` on a real container filesystem (overlay and
network mounts included; a filesystem that silently does not exclude gives back the old behaviour); whether a real
sandboxed shell can write `/tmp` or `/var/tmp`; the real-remote latency of a queue of publishers; Windows (no `fcntl`: the refusal and the opt-in were driven by
patching `sync.fcntl`, not on a Windows machine); a real container's refusal of `flock`;
the exit-time flush from a real `work.py start` (the stale-resume function was driven in a subprocess, not the whole
verb); whether the stderr line an exit hook prints is seen on a real host (a hook-run process's stderr may go nowhere); what the next publisher does when a SIGKILLed holder's own git is still running. Lever if a cloud run left an
entry unpublished: `python3 sync.py publish .sdlc` in the checkout, or run `/sigma-ledger` once.

Residuals of the publish path (named, not closed; each is a ticket):

- (a) **A second append from one process.** `ledger.files_for` matches every pid file of the actor, so one process's
  publish stages and tracks another process's entries file. If that other process appends AGAIN while the first one's
  rebase runs, the file is dirty, the rebase refuses and the first process prints `NOT published`. The entry is on
  disk and the next flush carries it, EXCEPT after a publisher was killed mid-rebase: the next `publish_entry` clears
  the rebase with `git rebase --abort`, which discards the uncommitted entry (measured, above). "Both entries reach
  origin" is proved for the shape where each process appends ONCE before it publishes (the tests append from separate
  processes, so their files are new and untracked); it is NOT proved for a second append. `rebase.autoStash` is
  deliberately not set.
- (b) `bootstrap`'s `init` and a first `publish_entry` can still race on creating the worktree (`bootstrap`'s own
  `init` is not under the lock; it is an operator one-shot and idempotent).
- (c) A SIGKILLed `git` leaves `.git/worktrees/ledger/index.lock` and every later publish defers until a person
  removes it.
- (d) `ledger.append` and the other entries-stream writers named above do not trigger a flush. Lever:
  `python3 sync.py publish .sdlc`.
- (e) A Slack listener or `dag_lease` publish with an unbounded runner can hold the lock for as long as its git hangs.
- (f) **A SIGKILLed holder can leave a live ORPHAN `git`.** The bounded runner starts git in its own session, so the
  kernel frees the lock while the rebase is still running (MEASURED: lock free, orphan alive, `rebase-merge` present);
  the next publisher's stale-rebase abort can then meet a live git. The likely outcome is an `index.lock` deferral;
  that outcome was reasoned, not run. Lever: end the orphan git, then `python3 sync.py publish .sdlc`.
- (g) **Which paths abort a stale rebase, and what a watcher tick does about one.** A watcher call killed at its 120 s
  limit on a laptop can leave a rebase behind. Four paths run `git rebase --abort` in the ledger worktree. (1)
  `publish_entry` aborts any stale rebase FIRST (`_abort_stale_rebase`), but it returns before it when a laptop's
  watcher is live, so it is the path a cloud run takes. (2) The watcher's `pull` aborts after ITS OWN `git rebase`
  fails, and git refuses a rebase while one is stopped: MEASURED with git 2.46.2 (real worktree, nobody holding the
  lock), a `pull` over a stopped rebase answered `pull deferred` and the rebase directory was gone. (3) `publish`
  aborts only after a rejected push, when the retry's own fetch-and-rebase fails: MEASURED the same way, the rebase
  directory was gone. (4) `publish_receipt` has the same shape as (3); read from the code, NOT run. So a stale rebase
  is usually cleared by the next `pull` tick, as a side effect and without saying so. A `publish` whose push is
  ACCEPTED aborts nothing: MEASURED, it pushed the detached HEAD of the stopped rebase, answered `published` and left
  the rebase directory in place (this predates #2081). Not claimed: that a laptop's watcher always clears one within a
  tick.
- (h) **A stale rebase that `git rebase --abort` cannot clear.** Reproduced with real git: a dead publisher's rebase
  stopped BEFORE the pick that tracks another process's entries file, and that process then appended again, so the
  file reappeared UNTRACKED; `git rebase --abort` exits 128 ("untracked working tree files would be overwritten by
  reset") and the rebase directory stays. `publish_entry` used to publish from the detached HEAD and print `published`
  while origin lacked the earlier entry. It now prints `ledger: NOT published (a rebase is still in progress in the
  ledger worktree and git rebase --abort could not clear it ...)` and pushes nothing, on every step until a person acts
  (a watcher tick's own `git rebase --abort`, in `pull`, meets the same refusal). The entries are on disk. **Lever**, in the ledger worktree
  (`<checkout>/.sdlc/ledger`): run `git rebase --abort`, which prints the untracked file it would overwrite; move that
  file out of the worktree; run `git rebase --abort` again; append the moved file's lines to the file of the same name
  that the abort restored (`cat <moved> >> <file>`); then run `python3 sync.py publish .sdlc`. A test runs this exact
  sequence against real git (`test_the_documented_lever_for_a_rebase_git_cannot_abort_works`).
- (i) **`publish_receipt` defers while another publisher holds the lock.** It takes the lock without waiting, and the
  two callers (`work.py pr`, and the merge-time receipt in `work.py`) treat anything but `receipt published` as not
  done: `work.py pr` returns `receipt pending for PR #N: ...` without recording the PR, and the next run retries.
  While a loop's exit flush holds the lock (up to its 90 s) or a Slack or `dag_lease` publish with an unbounded runner
  does (residual (e)), a receipt is therefore deferred as a matter of course, where before #2081 it only collided when
  two publishers happened to overlap. Only a team that turned receipt sharing on is affected (it is off by default).
  Nothing is lost. **Lever:** run the command again once the holder is gone (`cat .sdlc/state/ledger-sync.lock` names
  it). A bounded wait, as `publish_entry` has, is a possible follow-up; it is NOT built. Not measured: how often this
  happens on a real team.
- (j) **A platform that refuses reads live while nothing publishes.** Where the ledger lock cannot be made (no
  `fcntl`, or a filesystem whose `flock` is unsupported) and `SIGMA_LEDGER_ALLOW_UNSERIALISED` is not set, the
  watcher's tick still touches its heartbeat before every call, so the heartbeat reads FRESH while its `sync.py
  publish` and `pull` defer on every tick and nothing reaches origin. The only traces are the deferral line each verb
  prints (`publish deferred ...: ledger publishes cannot be serialised here ...`, which the watcher appends to
  `.sdlc/state/watch.log`) and the one stderr note per command. **Where to look:** `.sdlc/state/watch.log`, or run
  `python3 sync.py publish .sdlc` and read its stderr. **Lever:** `SIGMA_LEDGER_ALLOW_UNSERIALISED=1` (accepting that
  two publishers in one checkout can then collide), or move the checkout to a filesystem where `flock` works. Not
  built: a doctor or session-start check that names this. Not measured on a real platform (the refusal was driven by
  patching `sync.fcntl`).

## The container's `python3` has no pytest (#2079)

An adopter's first unattended `--land` run found that `/usr/bin/python3` in the container has no pytest: `loop.py red` and verify's planned-test observation shelled out to `python3 -m pytest`, and the run got through only because the orchestrating agent put the worktree's `.venv/bin` on `PATH` by hand. Sigma now picks the interpreter itself, in this order: the worktree's `.venv` (when it has a `pyvenv.cfg`), else a venv built once with `uv run --frozen --project <worktree>` for a project with `uv.lock` and `pyproject.toml` when `uv` is on `PATH`, else `python3`. The full rules, the refusal when the chosen interpreter cannot run pytest, and what is not done are in [configuration](configuration.md#which-python-runs-a-goals-planned-tests-2079).

For a cloud container this means: a goal worktree is a fresh checkout and `.venv` is normally gitignored, so unless something creates `<worktree>/.venv` before `red` runs, a uv project gets it built by the first `red` or verify (that first call can take up to the `verify.timeout_minutes` budget). A project that is not a uv project, in a container with no `.venv`, gets `python3`, and if that cannot import pytest the run now stops at `loop.py red` with a line naming the interpreter, instead of failing later as a collection error. A uv build is expected to need the package index for anything not already cached; a container that blocks it would fail the build, which removes the venv it made and refuses (it does not fall back to `python3`). **Not measured:** a real uv build, a blocked index, and any real cloud container; the tests drive a fake `uv` and fake interpreters.

## The reviewed plan when the container is gone (#2087)

A cloud container is deleted after the session. A repository may ignore `.sdlc/plans/` on purpose, and then the plan
that plan-review approved and the pull request was built against exists only in the container's root checkout. Until
#2087 `record done` only warned (`kept .sdlc/plans/<N>.md: not on origin/<base> (commit it or it is lost)`), which
nobody in an unattended run can act on.

**What happens now.** `work.py finish` (which `record done` runs after a confirmed merge) leaves a durable copy of the
plan and prints where it went, when ALL of these hold; it is the existing root-record cleanup, one more branch of it:

- the run is a cloud session: `CLAUDE_CODE_REMOTE` is `true` or `1` (`ledger.cloud_session()`, the signal this page's
  capability check already reads). `SIGMA_GH_GRAPHQL=off` alone is not a cloud session;
- the file is the goal's own plan, untracked in the root checkout and absent from `<remote>/<base>` (a copy that
  landed is removed as before; a copy that landed but differs keeps its `differs` line; research dossiers and
  acceptance records keep today's warning, the acceptance criteria already being on the issue);
- the goal is a GitHub issue (`discovery.source: github` and an issue-number goal). A local goal file has no issue to
  carry the copy and keeps today's warning.

**Where it goes (PROVISIONAL, owner to ratify): a comment on the goal's own issue.** The alternatives were a section in
the PR body (the PR is already merged and sealed by then) and a file beside the outcome on the ledger branch (a new
writer, a new push, a new lease, and it needs the ledger on). The comment goes through `gh_api.comment_issue`, a writer
that already exists, over REST, so it adds one inventory row (`work.py` `_durable_plan_copy` in
`docs/launch/write-surface.json`) and no new kind of writer.

**What is posted.** The plan inside a `<details>` block, in a fence longer than any backtick run in the plan, under a
marker line `<!-- sigma:plan-copy goal=<N> sha256=<plan sha256> part=<i>/<n> -->`. Secret-shaped strings are redacted
first (`scrub.scrub_shapes`; ordinary text is byte-identical) and the comment says so. GitHub caps a comment at 65 536
characters: the plan is split into at most 3 parts of at most 60 000 characters, and a longer plan is cut with a
`Truncated: kept K of T characters` line. The line `record done` prints becomes
`kept .sdlc/plans/<N>.md: not on origin/<base>; durable copy of the plan: <comment url>`. The local file is still
kept: the copy adds, it moves nothing.

**Failure and retry.** A post that fails (no permission, a locked issue, a reply with no URL) keeps today's warning and
appends `; durable copy FAILED: <why>`; the merge, the record and the cleanup go on. A comment is never retried inside
one call (it is not idempotent), but a later `finish` reads the issue's comments first (`1 + ceil(n/100)` REST requests
for n comments) and reuses any part whose marker line is already there from an OWNER, MEMBER or COLLABORATOR, so a
reply lost after the comment landed does not become a second copy. If that read fails the copy is posted anyway: a
duplicate beats a lost plan.

**Outside a cloud session nothing changes**: no extra request, and the same kept line byte for byte
(a test pins it for an unset variable, `CLAUDE_CODE_REMOTE=false`, an empty value and `SIGMA_GH_GRAPHQL=off` alone).

**What the doctor says (#2087).** `/sigma-doctor` prints one `[WARN]` row, `plans directory is git-ignored and cloud
runs look configured` (advisory: the ready count does not change), when git ignores the plans path AND cloud runs look
configured. The ignore question is git's own answer for a probe path under `.sdlc/plans/`, so a negation
(`!.sdlc/plans/`) reads as not ignored. **How "configured" is decided:** the doctor can only read the environment it runs
in, so it is configured when `CLAUDE_CODE_REMOTE` is `true` or `1` (the doctor is inside a cloud session) or
`SIGMA_TRUSTED_VERIFY_SHA256` is set and non-empty (the operator's step under "Cloud environment setup"). A doctor run on a
laptop cannot see a cloud environment's own settings, so it stays silent there even for a repository that is run in
the cloud; run it in a cloud session, or read `.gitignore`. **Not measured on a real container:** neither signal has been
observed in one, and the exit codes of `git check-ignore` there are assumed to be the ones local git gives.

**Measured:** offline only, against real local git and a stateful fake issue, with each clause of the guard broken on
its own and its test seen red (cloud signal, plan-only, config present, issue goal, trusted commenter, idempotence
marker, reply URL, redaction, fence width, part cap; for the doctor, the cloud clause, the ignore clause, the hash
signal, the value test and the wiring), and the doctor row also checked through its documented gesture
(`python3 skills/sigma-doctor/scripts/doctor.py check .sdlc`). **Not measured:** a real Claude Code cloud container, a
real GitHub comment at the 65 536-character edge, a locked or permission-limited issue.

## Merging through the account's ruleset bypass (#2092)

A repository whose ruleset applies "Restrict updates" to every branch reports every pull request into it as
`mergeable_state: blocked` / `mergeStateStatus: BLOCKED`, to everyone, with every check green (measured on this
repository's own `basic` ruleset, 2026-10-29, while setting up `sigma-cloud`, #2090). `gate()` merges only a clean
pull request and never overrides protection, so a `--land` run there ends parked, awaiting merge. The opt-in
setting `work.merge_bypass` changes that for one shape only.

```json
"work": { "enabled": true, "auto_merge": "protected", "require_review": "approval", "merge_bypass": "ruleset" }
```

Only the exact string `"ruleset"` turns it on; absent, `"off"`, another case, a trailing space or a non-string all
leave today's park untouched, byte for byte. With it on, `work.py merge` reads each of the following over REST (no
GraphQL, so it works in a cloud session) and merges the BLOCKED pull request only when all four hold; a read that
fails, or a reply it does not understand, parks and names the condition (`condition N (...) not met: ...`):

1. **Required checks passed on the exact head.** Every context a rule of the base requires has a run on the head
   `gate()` read, and no check at all in that rollup is pending or failing.
2. **Only bypassable rules.** `GET rules/branches/<base>` is a readable list, non-empty (a block no ruleset explains
   is not Sigma's to bypass), shorter than one 100-rule page (a full page may be truncated), without a merge-queue
   rule; every rule names the repository or organisation ruleset it came from; classic branch protection answers
   exactly `Branch not protected` (any classic protection, even one that requires nothing, or an unreadable answer,
   parks); and every distinct ruleset (at most 10) reads with `current_user_can_bypass` equal to `always`
   (`pull_requests_only`, `never`, a missing field or any other value parks).
3. **The review gate passed**, as today (under `approval`, a trusted `sigma:approve` on the final head), re-asserted
   inside the bypass check. And where a ruleset requires approving reviews, `work.require_review` must not be `off`:
   with it off no review of any kind would have stood in for the bypassed one.
4. **Mergeable, and not behind where it matters.** `mergeable` is `MERGEABLE`; when a required-checks rule is strict,
   or does not say it is not, `compare/<base>...<head>` must read `behind_by: 0`.

It then merges with `PUT pulls/N/merge` carrying the vetted head sha, exactly as a clean merge does, and says so: the
merge line names the bypassed rules (`... through the account's ruleset bypass (work.merge_bypass: ruleset; rules
bypassed: `basic` (id 1): update, pull_request, required_status_checks)`), the ledger and journal `why` carry them,
and one PR comment lists them (posted after the merge; if it fails the merge stands and the line says the comment
failed). A merge GitHub refuses parks as any refused merge does, with a clause saying a bypass was attempted.

What it never does: bypass classic branch protection, a required check that is failing, pending or has no run on
the head, or a ruleset the account cannot always bypass; bypass a stale head, a conflict or a BEHIND branch (those
keep their own verdicts); arm auto-merge or wait on a pending check (that path is #2083's and unchanged). It adds no
action-log gate name: the existing `gate=merge` row reads `warn` and carries the withheld verdict.

Cost: with the setting on, one BLOCKED pull request costs 2 REST reads (rules, classic protection), one per
distinct ruleset (at most 10) and one compare when a rule is strict. Nothing is read when the setting is off or the
pull request is not BLOCKED, so the cost is flat for everyone else.

**What it trusts** (full list in the [threat model](threat-model.md#the-ruleset-bypass-at-workpy-merge-2092)): that
the person who set it wants this account's bypass used by an unattended run; that GitHub's `current_user_can_bypass`
and rules reads describe the repository's current rules; that `sigma:approve` is a real review (#1195: it is
self-authored). **UNMEASURED:** whether GitHub's REST `PUT pulls/N/merge` honours a ruleset bypass for the cloud
proxy's token, or for any token. #2092's AC-5, one real `--land` run in `sigma-cloud` ending merged with the setting
on, is still open. Every test drives a fake GitHub (`tests/test_work_merge_bypass.py`) and proves Sigma's reads, its
decisions and its argv, not GitHub's behaviour. If the REST merge is refused, the run parks as it did before.

## What remains (#895 slice 7)

Slice 7 made the `review_context.py` briefs REST-first (`gh api repos/{owner}/{repo}/pulls/N` with the diff Accept
header, `.../issues/N`) and corrected the `work.py` merge `mechanism` string (regenerated into `docs/enforcement.md`).
The briefs carry the literal `{owner}/{repo}` placeholder, which `gh api` expands only inside a git checkout (a
reviewer running outside one needs `GH_REPO`). NOT run in a real Claude Code cloud session; the end-to-end cloud run
stays UNMEASURED.

Real cloud limits left in the merge path (from the code, not measured):
- A pending check after `gate()`'s configured REST wait is armed only through the UNCONFIRMED CCR route, and only when the base requires every pending check; otherwise the merge parks.
- Any PR line comment parks (thread resolution is GraphQL; without it only an empty `pulls/N/comments?per_page=1` list proves none).
- `require_review: approval` needs a trusted `sigma:approve` comment (`reviewDecision` is GraphQL-only; #1398).
- `merge_rights` is REST but needs the token to receive `permissions` on `GET repos/{owner}/{repo}`: UNMEASURED; if absent it fails closed to `record review`.
- Board work is skipped with one notice (slice 5), UNMEASURED live.

The 36 ratchet sites (`tests/test_no_direct_gh.py` `scan()`, enumerated by running it; the line numbers below were re-read from `scan()`'s AST at the HEAD of the 2026-10-13 sweep and drift with every edit, so re-run `scan()` for current ones). The
transport column is DERIVED from gh CLI behaviour, UNMEASURED (no call was run).

| file:line | gh command | transport | blocks a cloud drain? |
|---|---|---|---|
| define.py:215, 311 | label create / label list | REST | no (setup) |
| board_migrate.py:122, 135 | project item-list / item-edit | GraphQL | no (operator tool) |
| doctor.py:414, 474, 905, 945 | project list / view / item-list / field-list | GraphQL | no (doctor report) |
| doctor.py:1387 | `["gh", *args]` runner | varies | no |
| sources.py:1761, 1823, 3835; triage.py:2269 | label create | REST | no |
| sources.py:2105, 3916, 3967, 3973, 4493, 4968, 4983, 5009, 5064, 5361 | project item-list / item-edit / item-add / field-list | GraphQL | no: board skipped with one notice |
| sources.py:4174, 4182, 4202, 4214, 4242, 4310 | project create / link / list / view / field-create | GraphQL | no (setup only) |
| work.py:5799 | pr view reviewDecision | GraphQL | guarded: skipped; approval mode needs a trusted `sigma:approve` |
| work.py:5963 | pr list (sibling gate) | GraphQL | no (`unit_completion`, after done, decides nothing) |
| work.py:6730 | pr merge --auto | GraphQL | guarded: only when GraphQL is available |
| verify_merge.py:299, 324, 351 | pr ready / create / merge | GraphQL | no (human-attended rebase) |
| status.py:178 | issue list | GraphQL | no (display fallback) |

`GitHubSource.note()` (fixed in slice 8, UNMEASURED in a real cloud session): REST first through
`gh_api.comment_issue` (`POST issues/N/comments`); no GraphQL-first attempt, and none at all in a cloud session. It re-POSTs
over REST only for a server 5xx or an ambiguous transport failure (the owner-accepted duplicate-on-retry ruling is retained,
REST-only). A primary rate limit gets the one policy fallback (not in cloud); active-account drift (401/403/404) and a
secondary rate limit raise at once, no retry. `loop.py note` prints FAILED / exit 1 on a raise. Whether the cloud proxy
accepts `POST issues/N/comments` is UNMEASURED. There is no Sigma-side timeout on this path; a gh-reported timeout in stderr is classified transport and
retried over REST; a silent hang blocks. UNMEASURED.

Deferred (R5): the sibling-PR read (`gh pr list` in `work.py` `_sibling_pull_requests`). REST has no `reviewDecision`,
`gh_api` has no `isDraft` mapper, and rollups need per-row calls (roughly 40-60 lines and 6 tests); `sibling_gate`
only feeds `unit_completion` after `done`, so it decides nothing.

Not scanned by either ratchet: `gh_api.py` fallback argv (EXEMPT; runs only after REST fails, so GraphQL fails by
construction in a cloud session), shell scripts, `.tmpl` prose, and argv built incrementally.

## A merged goal branch the cloud session cannot delete (#1682)

The GitHub proxy of a cloud session rejects branch deletion, so a cloud `--land` run cannot delete its own `sdlc/<goal>` branch after the merge. `work.py` used to return false there without a word; since #1682 a failed delete prints `work: remote branch delete failed for 'sdlc/<goal>': <the error>` and, when `CLAUDE_CODE_REMOTE` is true or 1, adds that the branch **needs a sweep from a host that can delete**, naming the branch and its head (the head it listed, else one REST read of the ref). `record done` still says `deleted local branch ... (remote delete unconfirmed)`. The lever is a person's, from a laptop or any host whose token can delete: `python3 skills/sigma-loop/scripts/work.py branches .sdlc` lists the merged branches still on the remote, and `... branches .sdlc --sweep` deletes them, each pinned to the listed head. A later `work.py finish` on such a host does the same for up to 10 branches. Inside the container the reconcile stops after the first rejected delete, so a run is not slowed by ten more. The reads are REST only. The merged head is not recorded anywhere for a later sweep: the sweep finds the branch from the pull request and the ref, which needs no record (recording it on the ledger branch is a PROVISIONAL idea left on the issue for the owner). **Not measured:** a real cloud container and proxy; the rejection is taken from a report on the issue, and the tests use a stand-in `gh` that fails the delete.

## A killed merge runner (#2086)

A cloud worker restart can SIGKILL `work.py merge` while `gate()` polls a pending required check (a second cloud
`--land` run saw exit 137 and `FAILED not_completed: runner pid N gone`). `gate()` only reads, so the PR stays open
and unmerged. `loop.py wait-call ... merge` now reads the PR once over REST, bounded to 10 s, and prints the PR's state
and the recovery (`agent-start --pid "$PPID"`, then `work.py merge`, then `record done`) instead of a bare `FAILED`;
the steps are in [killed-merge](../skills/sigma-loop/references/killed-merge.md). Measured: a
real `work.py merge` process SIGKILLed during pending-check polling against a fake GitHub, then the documented
gestures landing the PR once (Sigma's own test suite). **Not measured:** a real cloud container, a real
worker restart, a real GitHub, a kill inside the merge call itself. Not built: binding the agent marker to the session
id rather than a pid.

## A commit signer that is down (#2135)

When the host's commit-signing helper stops answering, every `git commit` fails with git's
`failed to write commit object` line and nothing can be committed or pushed. `work.py commit`, and every commit
`sync.py` makes to publish the ledger or the knowledge branch, now recognise that cause (signing in effect, that
line present, and no line naming a full disk or an unwritable object store) and stop with one plain message,
`Commit signing is unavailable on this machine ...`, instead of a raw git error or a "will retry" line. `commit`
returns it as a `PARK:` line and exits 4; `pr` does the same when its receipt commit cannot be signed. In a
Claude Code cloud container the signer comes back when the container restarts, so the lever is a fresh session.
There is no unsigned fallback: nothing in these paths retries the commit, adds a config override or passes
`--no-gpg-sign` (a structural test pins that), and the message says only that Sigma's commit and publish steps
will not turn signing off; the unattended rebase engine has its own deliberate, pinned unsigned path.

RESILIENCY: a failed commit never loops inside a call. The ledger watch tick tries again at its own existing
interval (`SIGMA_WATCH_INTERVAL`), unchanged and bounded, and fails the same way until the signer is back. A
failed scaffold commit in `sync.py init` leaves its files staged; the next `init` reports an existing worktree
and does not retry, and the next publish commits them. When the loop's own first publish is what creates the ledger worktree, a down signer at that scaffold commit still leaves the worktree marked as the loop's own (so the watcher is not started for it) and out of the code checkout's `git status`; only the commit and the re-root are skipped. A receipt that could not be signed is unstaged again so
a later receipt is not refused as "unrelated staged files". A signing failure during the main publish path's post-push rebase replay
is classified too (the receipt path's replay is not, and still reads "receipt pending"; the replay re-signs the local commit, and git reports the same line from `git rebase`).

**Measured:** offline, real git 2.49 with a `gpg.ssh.program` helper that prints a line and exits 1 (and a
counting variant that signs the first commit or two and then fails), against a real bare origin; the
documented `work.py commit` and `sync.py publish` gestures were run as processes. **Not measured:** the real
cloud signer, Windows git, a real ssh or gpg agent. **Not covered:** a pre-flight probe, `work.py`'s own signing
`git merge` and `git rebase`, and the commit sites in `release_manifest.py`, `decision_store.py` and `sigma-define`.

## The setup wizard in a cloud session (#2143)

A Claude Code cloud session never gets the setup wizard's yes/no question. `hooks/session_start.sh`
skips the wizard when `CLAUDE_CODE_REMOTE` is `true` or `1` (the check is `setup_wizard.is_cloud_session()`,
Python; the hook is only the accelerator), exactly as it does for a supervised run (`SIGMA_RUN_ID`): the
hook stays silent, or emits the policy brief if `session_start.enabled` is on. Two reasons: the container
is deleted, so a dismissal written to the gitignored `.sdlc/state/setup-wizard-dismissed.json` can never be
remembered and the question would return every session; and a session started as `/sigma-goal <N> --land`
has nobody to answer it, while the hook runs before the first prompt. `/sigma-doctor` still lists every
unresolved item.

A repo can state a deliberate opt-out that holds in any throwaway container (cloud, devcontainer, CI) in
committed config, read alongside the state file:

```json
{"setup_wizard": {"dismissed": ["graphify installed"]}}
```

Only the wizard's own check names count; a missing, malformed or non-list value dismisses nothing, and an
unknown name does nothing. A committed list cannot decline a setup-critical row (#2152): `project layer`
(nothing runs without it), `gh installed` and `gh auth` (the loop cannot read the backlog or open PRs) and
`verify command present (enforce is on)` (every goal is refused at `record done`). Such an entry is ignored,
the question still shows and names it as ignored. `gh project scope`, the two board-state rows and
`graphify installed` stay declinable. A person's own state-file dismissal is unchanged. When the list
declines at least one check, session start adds one line saying how many and by what mechanism (from
`setup_wizard.committed_dismissal_notice()`, also `python3 skills/sigma-init/scripts/setup_wizard.py notice
.sdlc`, so a host without hooks asks the same); with nothing declined it prints nothing. In a cloud session an ignored critical entry is reported as ignored and
reported by `/sigma-doctor`, not as "still asked about" (#2163). Not measured: a real cloud session started as `/sigma-goal <N> --land` (the
hook is tested as a process with the variable set, not inside a container). Not covered: the other
SessionStart tiers gated on `SIGMA_RUN_ID` (upkeep, north-star, dag, watcher, loop liveness, kg) do not
read `CLAUDE_CODE_REMOTE`.

## What this does NOT do

- `read_issue`, `list_issues_gh`, the seven issue write helpers and the six PR read helpers (`view_pr_gh`,
  `pr_for_branch_gh`, `pr_check_rollup_gh`, `open_pr_for_branch_gh`, `open_prs_for_head_gh`,
  `pr_changes_requested`, above) are wired to callers; of the PR WRITES only the code-goal merge (`merge_pr_gh`, slice 4b-1) and the review comment
  (`comment_pr`, slice 4b-2) are, the raw `create_pr` and the project ops have no caller, and nothing in the product
  exercises the probe or the cache.
- `/sigma-loop` is not claimed supported in cloud sessions: unmeasured, see the smoke test above. REST `merge` has no auto-merge, and none is emulated; see the
  cloud-merge section above for the exact remaining gaps.
- `create_issue` and `add_labels` in `gh_api.py` do not go through `GitHubSource._run`'s feature-label refusal, so they
  carry their own (layer 1, refuse unless the caller verified the label exists) and `GitHubSource` does the existence
  check (layer 2). A direct caller of the helper that passes `feature_labels_exist=True` without checking bypasses both.

## The ratchet

`tests/test_no_direct_gh.py` stops direct `gh issue|pr|project|label` call sites from growing
(baseline 101 sites in 21 files at slice 1, 94 after #895 slice 2a, 84 after slice 2b, 74 after slice 2c, 57 after slice 3a,
50 after slice 4a-1, 48 after slice 4a-2 PR A, 47 after PR B, 46 after slice 4b-1, 45 after slice 4b-2, 43 after 4b-3, 37 after 3b, 36 after slice 8; it only goes down). Run
`$HOME/.sigma-venv312/bin/python -m pytest tests/test_no_direct_gh.py`
(generic form: `python -m pytest tests/test_no_direct_gh.py`).
Its sibling for skill prose (loop-path commands in `skills/**/*.md`; `.tmpl`, shell scripts and the allowlisted
lines stay uncovered) is `$HOME/.sigma-venv312/bin/python -m pytest tests/test_no_direct_gh_prose.py`
(generic form: `python -m pytest tests/test_no_direct_gh_prose.py`); it also checks that every skill whose prose
runs `gh api` grants `Bash(gh api *)`.
The list-literal test covers list literals only. Shapes it CANNOT see: string-form or shell-string calls
(`"issue view".split()`); argv built incrementally (`args += [...]`, `.append`, `.extend`); lists whose first
element is a variable; positional-string wrapper calls (`_gh("issue", "view")`); `.tmpl` prose (`.md` prose is the sibling test's);
and shell scripts (`skills/**/*.sh`, `hooks/*.sh`; 9 files, none mentions `gh` today, nothing keeps it so).
So it guarantees "no new list-literal gh call", not "no new gh call". It also cannot see a REST write added
through a `gh_api` helper, and `docs/launch/write-surface.json` (scanner blind spot, same reason) records only the
helper's `_default_run`; `tests/test_issue_creation_boundary.py` pins the callers of the create helper.

## Landing plumbing (upkeep part C, slice 2)

`gh_api` gains REST-only helpers for landing a feature unit onto the base branch; only the upkeep landing path (`feature_land*.py`) calls them, and they
are inert unless the upkeep gate is open. `merge_pr_pinned` requires an explicit merge method, a repository and a
40-hex head pin, and refuses before any call otherwise; `commit_parents`, `branch_rules`, `repo_settings` and
`create_pr_nondraft` are the supporting reads and the explicit non-draft create; `bounded_runner` binds a working
directory and a timeout and keeps the exit code and failure class. They have no GraphQL fallback. In a cloud
session two things stay unavailable: draft readiness (`gh pr ready` is GraphQL only) and landing through a merge
queue (REST cannot enqueue). The alternative of the CLI merge with a head-match flag was rejected: it resolves the
repository from the working directory, exits 0 on an enqueue and cannot return the merge commit.

## Follow-ups

Remaining migration (issue read and write ops, PR ops, Projects v2, status line, the cloud
smoke run, and wiring the probe and `graphql_unavailable` into real callers) is filed as queued issues,
not done here.
