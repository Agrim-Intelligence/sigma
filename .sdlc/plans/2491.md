# Plan: Goals and what they changed (#2491)

**Goal**: #2491 · **Lane**: medium · **Base**: acaf58d · one PR · code worktree `.sdlc/work/2491`
Inputs: `.sdlc/research/2491.md`, `.sdlc/acceptance/2491.md`, design `.sdlc/design/knowledge-graph.md`
(on `claude/epic-hawking-pjon6m`, sections 3 to 7, 9 goal 4). No accepted decision records exist
(`decisions.py brief`), so there is no `## Governing decisions` section. Risk: sensitive (external text), so
Review runs `/sigma-security-review`.

## Shape

The dependency map refresh already holds every issue's title and body. It keeps a few derived facts in a local
sidecar `.sdlc/state/dag-goals.json`. `graph.py build` reads that sidecar, the stored map and `git log`. No new
GitHub call, no network call in `build`, no schema vocabulary change, no version bump. One validator change:
`sysgraph.py` accepts a 64-hex `commit` anchor (SHA-256 repositories).

Sidecar (`dag-goals/1`): `{schema, repo, read_at, goals: {"<n>": {title, epic, feature, url, updated_at,
read_at}}}`. Only these keys are ever written, so no body or comment can be stored. State and blockers stay in
`dag.json` and are read from there.

## Files
- `skills/sigma-loop/scripts/dag_goals.py` (new): the one home of the sidecar format. `clean_title`, `entry`,
  `save` (merge, bound, atomic), `load` (validate and re-clean). Actor: the dependency map refresh.
- `skills/sigma-loop/scripts/dag_collect.py`: capture entries from payloads in hand; write after a saved map.
- `skills/sigma-kg/scripts/graph_goals.py` (new): reads sidecar, map and history; adds Goal/Feature nodes and
  `part_of`, `blocked_by`, `changed` edges; returns the lines `build` prints. Takes `graph._git` as a parameter
  (no second git runner).
- `skills/sigma-kg/scripts/graph.py`: an `after` hook in `assemble`, anchored (non-file) evidence, the printed
  lines, the shallow line in `status`. Extend at these seams only.
- `skills/sigma-kg/scripts/sysgraph.py`: `commit` accepts 40 or 64 lowercase hex.
- `skills/sigma-loop/scripts/dag.py`: `rebuild` reports a failed goal-facts write.
- `tests/test_dag_collect.py`, `tests/test_graph.py`, `tests/test_sysgraph.py`: the tests below.
- `tests/test_script_help.py`, `evals/skills/cards/sigma-kg.json` and the sigma-loop card that lists the `dag_*`
  scripts: list the two new library scripts.
- `docs/knowledge-graph.md`, `docs/launch/write-surface.md`, `docs/launch/write-surface.json`, `docs/system-graph.md`, `CHANGELOG.md`.

## Tasks

Each task: write the named tests, run them, see them red; write the code; see them green. Then break each listed
clause on its own, see the named test red, restore. Record the results for the PR body. No skips (on a host
without `fcntl` the graph tests assert the refusal through the existing `posix_only`). No commit step.
Test command: `$HOME/.sigma-venv312/bin/python -m pytest tests/test_dag_collect.py tests/test_graph.py`
(else `python -m pytest`).

### Task 1: capture goal facts during the refresh

`dag_goals.py`:
- `clean_title(value)`: non-string gives None; replace every Unicode category `C*` character with a space,
  collapse whitespace, `scrub.scrub`, THEN cut to 200 characters (cutting first could leave half a secret that
  no pattern matches). Empty gives None.
- `entry(item, repo, stamp)`: never raises. `title` = `clean_title`. `epic` = the one distinct number on a line
  `Part of epic #N.` of `features._visible(body)` (N 1 to 9 digits); none or two different gives None.
  `feature` = `features.read(item).unit`, any exception (incl. `AmbiguousUnit`) gives None; the slug is external
  text, so it is kept only if `scrub.scrub(slug) == slug`, it passes `features._is_unit_name` and is at most
  100 characters (never a redacted name, which would invent a feature). `load` applies the same rule. `url` = the
  payload's `html_url` if it is `https://`, has no `@`, `?`, `#`, and is at most 2048 characters; else
  `https://github.com/<repo>/issues/<n>` when `repo` is set; else None. `updated_at` if a `_TS`-shaped string.
- `save(sdlc, repo, entries, stamp)`: merge over the previous file (dropped when its `repo` differs); keep at
  most 5000, oldest `read_at` then lowest number dropped; publish with `state.atomic_write_text`.
- `load(sdlc)`: None for missing, over 16 MiB, unparseable, wrong schema or wrong shape; every field is
  re-validated and every title re-cleaned (the file can be hand edited); unknown keys dropped. Never raises.

`dag_collect.py`: `collect` fills `rep["goals"]` for listed items without a `pull_request` key and, through a
new optional `sink=None` argument of `_outside`, for outside issues (never pull requests; `dag_check` and
`dag_chain` callers unchanged). `refresh` pops `goals` from the report, and only after `dag_store.save` returned
ok calls `dag_goals.save` inside `try/except`. A failure keeps status `saved`, sets `rep["goals_error"]` (the
exception class name), writes one stderr line `dag: goal facts not saved (<class>); graph goals will age` (this
is what a pick or the watcher log shows), and `dag.py rebuild` appends `, goals not saved (<class>)` to its
line. The age printed by `graph.py build` also keeps growing.
Mode off, `busy`, `kept`: nothing is written. Update the module docstring (the map still holds no titles).

Controls (break, then the test that goes red):
| Clause broken | Red test |
| --- | --- |
| capture reads an issue with `view_issue` | `test_goal_capture_adds_no_github_call` |
| drop `scrub` / cut before scrub / keep control chars (three breaks) | `test_goal_sidecar_holds_scrubbed_title_and_no_body` |
| store `body` in the entry | same |
| write before or without the `ok` check | `test_failed_refresh_leaves_goal_sidecar_byte_identical` |
| replace instead of merge / no cap / no repo check (three breaks) | `test_goal_sidecar_merges_bounds_and_drops_other_repo` |
| remove the `try` around `save`; no stderr line; `rebuild` ignores `goals_error` (three breaks) | `test_goal_sidecar_write_failure_keeps_the_map` |
| no scrub check on the slug (writer), then on `load` | `test_goal_epic_and_feature_are_read_from_body`, `test_hostile_sidecar_is_cleaned_before_the_graph` |
| no `_visible`; no single-value rule; no `except` around `features.read`; PR guard removed | `test_goal_epic_and_feature_are_read_from_body` |

The byte-identical test covers: list raises, map save fails, mode off (no file). The token-shaped fixture is
built by concatenation so the commit secret gate does not refuse the test file; the 200-character case puts the
token across the cut.

### Task 2: goals in the graph

`graph_goals.py` `read(checkout, now)`: `sdlc = checkout.main/".sdlc"`; `dag_goals.load` and `dag_store.load`
(local files; mode off or a bad map gives no map). `add(graph, data)`:
- Goal node per sidecar entry and per map node of kind `issue`; `name` = title, else the number. A node made
  from a plan or research file is updated, not replaced (so `add` runs after the file loop).
- `state` only when the map says `open` or `closed`; otherwise absent (never guessed).
- Sidecar `epic`: `part_of` to that Goal (node added); `feature`: `Feature:<repo>#<slug>` node and `part_of`.
  Self-epic skipped.
- Map edges with both ends issues: `blocked_by` from blocked to blocker.
- Evidence: `{source: human, url, version: updated_at, extracted_at: HEAD time, confidence}` of the issue that
  states the fact (the blocked one). No url or version: the edge is skipped and counted `goal_no_anchor`.

`graph.py`: `assemble(files, after=None)` calls `after(self)` before `fragment()`, so the memory `check` and
`sysgraph.validate` cover the new nodes; `_fact_edge(type, from, to, evidence)` keeps at most `MAX_EVIDENCE`.
`build` gains `now=time.time`; it prints `goals: N, read <age> ago` (N = sidecar entries) or `goals: none known`.
The age is printed only, never put in the fragment, so equal inputs still give equal bytes.

| Clause broken | Red test |
| --- | --- |
| no title on node / goals added before file loop / state defaults to closed / no `part_of` / `blocked_by` reversed | `test_goal_facts_reach_the_graph_offline` |
| age from HEAD time instead of `read_at`; age line removed | `test_last_known_goals_are_shown_with_their_age` |
| no size limit; no schema check; `load` raises on bad JSON (each alone) | `test_damaged_goal_sidecar_reads_as_none_known` |
| no re-clean on load; url check removed | `test_hostile_sidecar_is_cleaned_before_the_graph` |

The offline test reuses the network guard of `test_build_makes_no_network_call`, puts a `gh` on PATH that
writes a marker, and asserts the fragment validates. The age test publishes through the real
`dag_collect.refresh` with a scripted run, then refreshes with a failing run, then builds with an injected `now`.

### Task 3: `changed` edges and the shallow line

In `graph_goals.py`:
- Base: first of `refs/remotes/origin/HEAD`, `origin/main`, `origin/master` that exists (`rev-parse -q
  --verify`); walk `merge-base HEAD <base>`. No such ref: walk HEAD and print
  `history: walked from HEAD (no origin default branch); unmerged commits may count`. A ref exists but
  `merge-base` fails (unrelated history, or a shallow clone without the common commit): walk NOTHING and print
  `history: not read (no common history with <ref>)`, so unmerged commits are never linked silently.
- One call: `git log --no-show-signature --no-ext-diff --no-textconv --encoding=UTF-8 --max-count=20000
  --first-parent --diff-merges=first-parent --no-renames --name-only -z
  --format=%x00%H%x00%P%x00%s <rev> --`. Parse positionally: empty token(s), sha, parents, subject, then file
  names until the next empty token (a leading newline is stripped from the first). Verified output shape on
  this git, including an empty subject and an empty commit.
  `--no-show-signature` is required: a repository's `log.showSignature=true` plus `gpg.program` would otherwise
  run that program on a signed commit.
- Ceiling: the log output is buffered whole by `subprocess` before the memory budget can look at it. The commit
  count is capped at `HISTORY_MAX = 20000` (print `history: newest 20000 commits only` when reached), and the
  call has `GIT_TIMEOUT`. Bytes grow with commits times changed paths and are NOT otherwise bounded: a history of
  very large commits can pass the budget, which the next `check` then reports as a partial build (exit 3). Task 4
  records the measured output size here and the estimate at 20000 commits, in the docs.
- SHA-256 repositories: the commit id is 64 hex and is stored as is. `sysgraph.py` `_COMMIT_RE` becomes
  `[0-9a-f]{40}|[0-9a-f]{64}` used with `fullmatch` (drop the `len == 40` test), message `must be 40 or 64
  lowercase hex characters`; `docs/system-graph.md` and the unreleased #1981 CHANGELOG bullet say so. The 1.1
  format is not released yet, so no version change. Without this a linked commit fails the whole build.
- Shallow: `rev-parse --is-shallow-repository` is `true`: skip commits with no parents (they diff as the whole
  tree) and print `change history is partial (shallow clone)` in `build` and in `status`, edges or not.
- Attribution, in order: (a) `Merge pull request #P from <o>/sdlc/N` gives N; (b) a trailing run of two or more
  `(#N)`: all but the last (the PR), at most 8, numbers the map knows as `pr` dropped; (c) exactly one trailing
  `(#N)`: only if N is known (sidecar, map issue, plan/research Goal node, or a tracked
  `.sdlc/acceptance/N.md` or `.sdlc/evidence/goals/N/`); else counted unattributed. N is 1 to 9 digits.
- Edge `changed` Goal to File only for paths that are File nodes (else counted); Goal node created if absent.
  Evidence `{source: human, commit, extracted_at, confidence: resolved}`, the newest 8.
- Print `history: N commits, M linked, K unattributed, P paths not in this view`. A failing git call prints
  `history: not read` and the build continues (`_git`'s `Refusal` for a timeout is caught here).

| Clause broken | Red test |
| --- | --- |
| rule (b) takes the last ref; rule (a) removed (each alone) | `test_commit_links_goal_not_pull_request` |
| rule (c) accepts any number; trailing anchor removed; PR-kind filter removed; path filter removed | `test_unattributable_commits_are_counted_not_linked` |
| walk HEAD even with a default branch; drop `--first-parent` | `test_only_default_branch_history_is_linked` |
| drop `--no-show-signature` | `test_history_runs_no_configured_program` |
| merge-base failure walks HEAD | `test_only_default_branch_history_is_linked` |
| no `--max-count`; no cap line (each alone) | `test_history_is_capped_and_says_so` |
| `_COMMIT_RE` back to 40 hex only | `test_sha256_repository_links_a_commit` |
| no boundary skip; shallow line removed from `build`; from `status` (each alone) | `test_shallow_clone_says_history_is_partial` |

The planted-program test sets `log.showSignature=true` and `gpg.program=<script that writes a marker>` in the
repo config, writes a commit object carrying a fake PGP `gpgsig` header (`git hash-object -t commit -w --stdin`,
then `update-ref`), first proves that a plain `git log` there DOES create the marker (so the fixture can fail),
deletes it, builds, and asserts no marker and the goal linked. The SHA-256 test uses
`git init --object-format=sha256`, a `(#1) (#2)` commit, and asserts exit 0, a 64-hex `commit` on the `changed`
edge and a valid fragment. The cap test lowers `HISTORY_MAX` in process. The default-branch test adds a case with
an orphan `origin/main`. The shallow test uses `git clone --depth 2 file://...` and also asserts a full clone prints no such line.

### Task 4: docs, registers, measurement
- `docs/knowledge-graph.md` also states: `--first-parent` means a goal that landed on a feature branch which was
  then merged to the default branch with a merge commit is left unattributed (only the merge commit is walked, and
  its subject names no goal; its files are not linked to the goal). Squash-merged landings are not affected. Also
  the 20000-commit cap and the buffering ceiling of task 3.
- `docs/knowledge-graph.md`: remove "no issue titles or `changed` edges yet"; describe the sidecar, the sources,
  attribution and its limits: titles exist only with the map on and a GitHub source; a goal never listed while
  open has no title; state only while the map holds it; a ledger-folded machine gets no titles; base branch is
  origin's default only; other repos' subjects may be unattributed; two builds are equal for one tree AND one
  set of goal files.
- `docs/launch/write-surface.md` / `.json`: the `dag_goals.save` write; regenerate the way the file says and
  run `tests/test_write_surface.py`.
- `CHANGELOG.md`: one bullet at the top of the `## Unreleased` list (as acaf58d did; no version change).
- MEASURED: rerun the docs' `build` timing on 1x (wall, peak RSS, three runs), time the `git log` call alone on
  this shallow clone and on a generated repo of about 10x its commits; write the numbers with the machine; say
  100x is not run.
- Run: `tests/test_dag_collect.py tests/test_dag_store.py tests/test_dag_check.py tests/test_graph.py
  tests/test_script_help.py tests/test_unattended_isolation.py tests/test_write_surface.py
  tests/test_no_direct_gh.py tests/test_sysgraph.py`, the skill-card tests, then the goal's full verify command.

## Definition of done
All `## Tests` green, each clause break above seen red, the listed suites and verify green,
`git status` in the root checkout unchanged by a refresh or a build (both write only under `.sdlc/state/`),
`reuse.py brief` items cited.

## Reuse
- RU-1: extend `dag_collect.collect` and `_outside`; capture from payloads already read (task 1).
- RU-2: reuse `scrub.scrub` for titles (task 1).
- RU-3: reuse `features.read` (and `features._visible` for the epic line) (task 1).
- RU-4: reuse `dag_store.load` for state and blockers (task 2).
- RU-5: reuse `graph._git`, passed into `graph_goals` (task 3).
- RU-6: new commit-to-goal parser in `graph_goals.py`; none exists (task 3).
- RU-7: stdlib `subprocess` git `rev-parse --is-shallow-repository` for shallow detection (task 3).

## Design open questions (recommendation used)
- Graph on by default (design open question 1): unchanged here; `graph.py` still runs only by hand.
- Where titles live: a new local sidecar, not `dag.json` (which holds none by design, with a guard test).
- A goal gone from the open lists: no `state`, not a guessed `closed`.
- Feature source: the body `Feature:` line wins over the label (branching contract), via `features.read`.
- Incremental map writers (`dag_check`, `dag_insert`) do not refresh titles: left out; the printed age is the
  sidecar's own.

## Tests
- `tests/test_dag_collect.py::test_goal_capture_adds_no_github_call`
- `tests/test_dag_collect.py::test_goal_sidecar_holds_scrubbed_title_and_no_body`
- `tests/test_dag_collect.py::test_failed_refresh_leaves_goal_sidecar_byte_identical`
- `tests/test_dag_collect.py::test_goal_sidecar_merges_bounds_and_drops_other_repo`
- `tests/test_dag_collect.py::test_goal_sidecar_write_failure_keeps_the_map`
- `tests/test_dag_collect.py::test_goal_epic_and_feature_are_read_from_body`
- `tests/test_graph.py::test_goal_facts_reach_the_graph_offline`
- `tests/test_graph.py::test_last_known_goals_are_shown_with_their_age`
- `tests/test_graph.py::test_damaged_goal_sidecar_reads_as_none_known`
- `tests/test_graph.py::test_hostile_sidecar_is_cleaned_before_the_graph`
- `tests/test_graph.py::test_commit_links_goal_not_pull_request`
- `tests/test_graph.py::test_unattributable_commits_are_counted_not_linked`
- `tests/test_graph.py::test_only_default_branch_history_is_linked`
- `tests/test_graph.py::test_shallow_clone_says_history_is_partial`
- `tests/test_graph.py::test_history_runs_no_configured_program`
- `tests/test_graph.py::test_history_is_capped_and_says_so`
- `tests/test_graph.py::test_sha256_repository_links_a_commit`

## Test map
- AC-1: `tests/test_dag_collect.py::test_goal_capture_adds_no_github_call`, `tests/test_graph.py::test_goal_facts_reach_the_graph_offline`, `tests/test_dag_collect.py::test_goal_epic_and_feature_are_read_from_body`
- AC-2: `tests/test_graph.py::test_last_known_goals_are_shown_with_their_age`, `tests/test_dag_collect.py::test_failed_refresh_leaves_goal_sidecar_byte_identical`, `tests/test_graph.py::test_damaged_goal_sidecar_reads_as_none_known`, `tests/test_dag_collect.py::test_goal_sidecar_merges_bounds_and_drops_other_repo`, `tests/test_dag_collect.py::test_goal_sidecar_write_failure_keeps_the_map`
- AC-3: `tests/test_graph.py::test_commit_links_goal_not_pull_request`, `tests/test_graph.py::test_unattributable_commits_are_counted_not_linked`, `tests/test_graph.py::test_only_default_branch_history_is_linked`, `tests/test_graph.py::test_sha256_repository_links_a_commit`, `tests/test_graph.py::test_history_runs_no_configured_program`, `tests/test_graph.py::test_history_is_capped_and_says_so`
- AC-4: `tests/test_dag_collect.py::test_goal_sidecar_holds_scrubbed_title_and_no_body`, `tests/test_graph.py::test_hostile_sidecar_is_cleaned_before_the_graph`
- AC-5: `tests/test_graph.py::test_shallow_clone_says_history_is_partial`
