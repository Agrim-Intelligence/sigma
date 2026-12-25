# Plan #2490, slice 2: goal decisions are in the graph and attached

Worktree: `.sdlc/work/2490`. Research: `.sdlc/research/2490.md` (section "Slice 2"). Acceptance: `.sdlc/acceptance/2490.md`, unchanged.
Slice 1 (ADR and PDR, PR #2536) is merged. This slice adds only goal decisions (#2484).
No model call, no network, nothing sent, nothing written except `graph.py build --out`. No step commits.
No test is skipped, disabled or quarantined.

## Governing decisions

None: `decisions.py binding` returned 0 accepted records (slice 1 research). Re-run it before implementing.

## Design

### What is read
- **Local records:** `state/decision-outbox/*.json` under the MAIN checkout's `.sdlc` (on by default, git-ignored).
- **Tracked store:** `<store_dir>/*.json`, including `archive-<year>.json`, under the VIEW's `.sdlc` (opt-in, default
  `decisions`), as ADRs are read from the view. An uncommitted store record in the main checkout is therefore not seen
  from a goal worktree. `store_dir` comes from the main checkout's config.
- Names starting `_` and names not ending `.json` are not records. Files are read whether or not `decision_log` or
  `rulebook` is on. `decision_store._all` is not reused: it is inert when closed and drops unreadable files.

### One owner
`decision_record.report(outbox_sdlc, store_sdlc, goals_dirs, bound)` returns records, faults and a note, with the fault
shape of `decisions.link_report`. Listing is separate from parsing, so the count does not depend on the parser.
`decisions.link_report` is not changed.

**One record per id. Which copy wins:** loose tracked file, then tracked archive entry (lowest year first), then local
outbox copy. The losing copies are not judged.

### Id shape
A record id is what `decision_store.new_id` writes: `[0-9]{8}T[0-9]{6}-[0-9a-f]{8}`. A loose file whose stem does not
match (or an archive not named `archive-[0-9]{4}.json`) is still one record, but its name appears nowhere: node
`GoalDecision:<repo>/file/<first 16 hex of sha256(name)>`, printed as `<folder>/<unrecognised:hash>`, no edge (an
evidence path would carry the name). An archive entry with a bad id is `<archive>/file/<index>`.

### The goal a record names (normalised in the reader; the writers are not changed)
Real writers store what they were given (`gate_hold._log_park`, `handoff.py:669`, `decisions.py record`): an int, a
number as text, `#12`, a local goal id, or a goal file path.

| `issue` | Reads as |
| --- | --- |
| positive int, `12`, `#12` (1 to 9 digits, no leading zero) | GitHub goal 12 |
| `[0-9]{4,}-[A-Za-z0-9_-]{1,80}`, bare, or as `<id>.md` or `<...>/goals/<id>.md` | that local goal id |
| 4 or more digits with a leading zero (`0001`) | local goal id |
| `null` | repository-wide |
| anything else (prose, spaces, `owner/repo#1`, bool, missing key) | unusable |

A local id enters the graph only when a goal file for it exists, so a record cannot put a sentence-like slug there.

### Node and edges
- Node `GoalDecision:<repo>/<id>`, `name` = id; `how`; `date`; and `unplaced`, `unread`, `incomplete` where true.
- **Schema-valid under every fault:** a bad or missing `how` is omitted and `incomplete` set; `date` is omitted unless
  the first 10 characters of `time` fully match `YYYY-MM-DD`.
- **No `choice`, `reason`, `rule_id`, `answer`, `area` or `origin`, and no raw `issue` text.**
- A usable goal: `decided_in` to `Goal:<repo>#<id>`. `graph_goals._goal` formats with `%d` today and raises on a local
  id; it becomes `%s` of `str(id)`. `graph_query.py:511` already splits the id as text.
- Repository-wide: `governs` to `Repo`, placed. Failing clause 1, 2 or 3: `unplaced`, `governs` to `Repo`.
- Evidence: `doc`, the record file's path, line 1, blob of its bytes. A path that cannot be an evidence path gives no edge.

### The four clauses for a goal decision
| Clause | Fails when |
| --- | --- |
| 1 | not read as a record: (a) a symlink or not a regular file; (b) a loose file over 1 MiB; (c) not a JSON object (decode error, `ValueError`, `RecursionError`); (d) stem not the id shape; (e) `id` differs from the stem; (f) `how` not `autonomous`, `human`, `imported`; (g) an archive that is not `{"records": [...]}`; (h) an archive entry that is not an object with a well-shaped id |
| 2 | `issue` unusable (table above) |
| 3 | a local goal id with no goal file in the main checkout's or the view's `.sdlc/goals/`. A GitHub number is never judged (no network) |
| 4 | not asked: the format has no `supersedes` and no status, and nothing writes one. ADR and PDR keep clause 4 |

A bad `time` is not a fault. A fault message never quotes record content.

### Cannot tell (exit 2 in `check`; `goal decisions: cannot tell: <why>` in `build` and `status`)
- `config.json` exists and is unreadable, not JSON or not an object (absent means defaults).
- `.sdlc/state`, the outbox or the store folder is a symlink.
- A record folder that exists cannot be listed.
- A yearly archive over the memory bound. **The 1 MiB cap does not apply to archives**: the bound is
  `graph._budget() // graph.PARSE_COST` (half of available memory, over 100), passed in as `bound`. No memory reading,
  with an archive present, is also cannot tell. It is never reported as a fault of the records.

The reader is wrapped so that no `ValueError`, `OSError` or `RecursionError` escapes as a traceback.

### Command output
- `build` and `status` add `goal decisions: N  nodes: M` (`status`: `goal decisions: N`) only when `N > 0`, then
  `unplaced: GoalDecision <path> (clause n)`. ADR and PDR lines do not change.
- `check`: `clause N: GoalDecision <path>: <why>`, counted toward exit 1. `no decision records exist` prints only when
  both kinds are empty.
- `graph_query.py`: `Cited.untracked` includes `GoalDecision`.

### Gate (design section 4: a bad link is refused in the pull request that adds it)
Tracked store records are on branches, so `work.py pr` checks them. `_decision_link_refusal` also runs `report` on the
worktree's tracked store (no outbox), with goal folders from the worktree and the main checkout:
- A fault on a loose record the branch added or changed refuses.
- A fault in a changed archive refuses only if the same (clause, id) is not at the merge base (read with `git show`);
  a fold moves old records and must not block on them. Other faults warn.
- Cannot tell refuses a branch that touches the store folder and warns otherwise.
- No `*.json` in the worktree's store: no `run` call, as today. **Local outbox records are never read by the gate.**

The refusal is added inside the existing function, so the enforcement table keeps one entry with a longer `mechanism`.

## Choices the design leaves open (state these in the PR body)
The six open questions in the research file, each resolved as its recommendation.

## Files

| File | Change |
| --- | --- |
| `skills/sigma-loop/scripts/decision_record.py` | add `report()`, id shape and goal normalisation |
| `skills/sigma-kg/scripts/graph.py` | call it, add nodes and edges, pass the bound, print lines, join `check` |
| `skills/sigma-kg/scripts/graph_goals.py` | `_goal` accepts a local goal id |
| `skills/sigma-kg/scripts/graph_query.py` | `GoalDecision` in the untracked citation set |
| `skills/sigma-loop/scripts/work.py` | `_decision_link_refusal` also judges the tracked store |
| `docs/enforcement.md` | the `_decision_link_refusal` row also names tracked goal records |
| `tests/test_goal_decision_graph.py` | new |
| `docs/knowledge-graph.md`, `docs/system-graph.md`, `docs/decision-rulebook.md`, `docs/architecture-doc.md` | what is read, clause table, what stays out, what `pr` refuses |
| `skills/sigma-kg/SKILL.md`, `CHANGELOG.md` | one entry each |

## Tasks

Each task: write the failing tests, run `$HOME/.sigma-venv312/bin/python -m pytest <selector>`, see them fail for the
stated reason, write the minimal code, see them pass. Fixtures are throwaway git repositories (harness as in
`tests/test_decision_links.py`); no test touches the real outbox. Every test that is not marked `pin:` first asserts
that the `GoalDecision` node, fault or refusal it is about exists, so it is red before the code.

1. `graph_goals._goal` and the reader: listing, id shape, clause 1, copy precedence, archive bound.
2. Goal normalisation, clauses 2 and 3, using records written by the real writers.
3. Graph nodes and edges, schema validity, no free text, main and view roots.
4. `check`, `status`, `build` lines and every cannot-tell case.
5. `graph_query` citation.
6. `work.py` gate.
7. Docs and changelog; run `$HOME/.sigma-venv312/bin/python -m pytest tests/test_doc_links.py tests/test_doc_claims.py tests/test_documented_gestures.py tests/test_enforcement_table.py`.

## Break-each-clause controls

The tests of the five review controls (fold key, entry with no id, file name, merge-base caps, 1a before the open) are only listed here:
`## Tests` holds at most 25 selectors.

Break one at a time, run, record the red test, restore.

| Guard | Break | Red in |
| --- | --- | --- |
| 1a symlink | follow it | `test_clause_1_unreadable_file_is_named_and_kept` |
| 1b size | drop the cap | same, oversized case |
| 1c parse | skip unparseable files; separately, stop catching `RecursionError` | same |
| 1d stem shape | accept any stem | `test_unrecognised_file_name_never_reaches_output` |
| 1e id equals stem | drop it | `test_clause_1_id_differs_from_file_name` |
| 1f `how` | accept any value | `test_clause_1_bad_how` |
| 1g, 1h archive | skip a bad archive; separately, skip a bad entry | `test_clause_1_unreadable_archive` |
| 2 unusable | accept any `issue` | `test_clause_2_unusable_issue` |
| 2 `#N` and path forms | drop each form in turn | `test_issue_forms_from_real_writers_are_normalised` |
| 2 `null` | treat as a fault | `test_null_issue_is_repository_level_and_placed` |
| 3 lookup | never fail | `test_clause_3_missing_local_goal` |
| 3 view goals folder | read the main one only | same, goal file only on the branch |
| 3 scope | judge numbers too | `test_github_number_is_never_judged` |
| local edge | restore `%d` | `test_local_goal_id_gets_decided_in_edge` |
| count | build records from parsed files only | `test_node_count_equals_record_count_with_one_hidden` |
| precedence | drop dedupe; separately, reverse each pair of the order | `test_one_node_per_id_and_which_copy_wins` |
| archive bound | apply 1 MiB to archives | `test_large_yearly_archive_is_read` |
| schema | keep a bad `how`; separately, a non-ISO date | `test_fragment_with_every_fault_validates` |
| no free text | copy `choice`; separately, raw `issue` | `test_no_record_text_reaches_the_fragment` |
| roots | read the outbox from the view; separately, the store from main | `test_tracked_store_is_read_from_the_view_and_outbox_from_main` |
| cannot tell | remove each case in turn (config, three symlinks, listing, archive bound) | `test_cannot_tell` |
| no-records line | judge ADR and PDR only | `test_records_present_never_print_no_records` |
| gate touched | block nothing; separately, block every fault; separately, skip the merge-base comparison | `test_work_pr_refuses_a_bad_tracked_record` |
| gate fold key | key a loose odd-named file by its path; separately, key an odd entry by its content | `test_work_pr_lets_a_real_fold_move_a_file_with_a_non_standard_name` |
| gate entry with no id | key every one alike | `test_work_pr_tells_two_entries_without_an_id_apart` |
| gate file name | drop the not-UTF-8 check | `test_work_pr_refuses_a_store_file_name_that_is_not_utf_8` |
| merge-base size caps | drop the cap; separately, fetch every loose blob whatever its size | `test_the_merge_base_store_is_read_within_the_size_caps` |
| 1a before the open | drop the `lstat` check (without `O_NOFOLLOW`, as on Windows) | `test_clause_1_symlink_is_named_where_open_cannot_refuse_one` |
| gate outbox | read the outbox in the gate | `test_work_pr_never_blocks_on_a_local_record` |
| citation | leave `GoalDecision` out | `test_query_reports_untracked_record_citation` |

After the unit breaks, run the documented gesture `python3 skills/sigma-kg/scripts/graph.py check .` on a planted
fixture and see exit 1; and `work.py pr` in the gate fixture and see `REFUSED:`.

## Scale and recovery

One read and one parse per record on every `build`, `status`, `check`, and on `pr` for the tracked store. Measured
2026-12-24 (Linux, 4 cores, Python 3.13.18, warm cache, 1 KB records, read + parse + blob hash, two runs): 1,000 in
0.015 s, 10,000 in 0.086 s, 100,000 in 0.88 s. Node and edge assembly, archive parsing and cold cache: not measured;
measure with 10,000 records before the PR. Unplaced lines are not truncated. Nothing prunes the outbox (doctor warns
at 5,000). A year's archive grows without limit and ends in "cannot tell" at the memory bound; say so in the docs.
Recovery: no cache and no new state; the next run re-reads.

## Reuse

- RU-1: parser and fault shape, `skills/sigma-loop/scripts/decisions.py`: fault shape reused; the Markdown parser does not apply.
- RU-2: record folder lookup: not used; goal records have their own store and outbox folders.
- RU-3: `applies_to` matching: not used; a goal record has none.
- RU-5: supersession agreement: not used; a goal record has no `supersedes`.
- RU-4: record enumeration: its rule (list before parsing) is followed; the Markdown lister does not read JSON.
- RU-6: branch-touched records, `work._branch_paths` and `_as_record_paths`: reused for the tracked store.
- RU-7: graph assembly, `skills/sigma-kg/scripts/graph.py`: extended, no cache.
- RU-8: unplaced lines in `status`, `skills/sigma-kg/scripts/graph.py`: extended.
- `graph_goals._goal`, `graph.goal_of` id rule, `decision_store.settings`, `decision_record.OUTBOX`: reused.
- Run `python3 skills/sigma-loop/scripts/reuse.py brief .sdlc "2490" plan` and cite any remaining RU id it lists.

## Test map

- AC-1: `tests/test_goal_decision_graph.py::test_clause_1_unreadable_file_is_named_and_kept`
- AC-2: `tests/test_goal_decision_graph.py::test_unplaced_is_kept_and_listed_by_status`
- AC-3: `tests/test_goal_decision_graph.py::test_renamed_governed_file_names_no_goal_decision` (asserts the ADR or PDR is named and `pr` is not refused), with the slice 1 rename test
- AC-4: `tests/test_goal_decision_graph.py::test_node_count_equals_record_count_with_one_hidden`
- AC-5: `tests/test_goal_decision_graph.py::test_no_records_passes_and_says_so` pin; `test_records_present_never_print_no_records` is its control

## Tests

- `tests/test_goal_decision_graph.py::test_clause_1_unreadable_file_is_named_and_kept`
- `tests/test_goal_decision_graph.py::test_clause_1_id_differs_from_file_name`
- `tests/test_goal_decision_graph.py::test_clause_1_bad_how`
- `tests/test_goal_decision_graph.py::test_clause_1_unreadable_archive`
- `tests/test_goal_decision_graph.py::test_unrecognised_file_name_never_reaches_output`
- `tests/test_goal_decision_graph.py::test_clause_2_unusable_issue`
- `tests/test_goal_decision_graph.py::test_issue_forms_from_real_writers_are_normalised`
- `tests/test_goal_decision_graph.py::test_null_issue_is_repository_level_and_placed`
- `tests/test_goal_decision_graph.py::test_clause_3_missing_local_goal`
- `tests/test_goal_decision_graph.py::test_github_number_is_never_judged`
- `tests/test_goal_decision_graph.py::test_local_goal_id_gets_decided_in_edge`
- `tests/test_goal_decision_graph.py::test_unplaced_is_kept_and_listed_by_status`
- `tests/test_goal_decision_graph.py::test_node_count_equals_record_count_with_one_hidden`
- `tests/test_goal_decision_graph.py::test_one_node_per_id_and_which_copy_wins`
- `tests/test_goal_decision_graph.py::test_large_yearly_archive_is_read`
- `tests/test_goal_decision_graph.py::test_fragment_with_every_fault_validates`
- `tests/test_goal_decision_graph.py::test_no_record_text_reaches_the_fragment`
- `tests/test_goal_decision_graph.py::test_tracked_store_is_read_from_the_view_and_outbox_from_main`
- `tests/test_goal_decision_graph.py::test_cannot_tell`
- `tests/test_goal_decision_graph.py::test_records_present_never_print_no_records`
- `tests/test_goal_decision_graph.py::test_no_records_passes_and_says_so` pin: the base already passes with no records
- `tests/test_goal_decision_graph.py::test_work_pr_refuses_a_bad_tracked_record`
- `tests/test_goal_decision_graph.py::test_work_pr_never_blocks_on_a_local_record` pin: the base gate never reads the outbox
- `tests/test_goal_decision_graph.py::test_renamed_governed_file_names_no_goal_decision` pin: slice 1 already names the ADR or PDR; asserts that name and an unrefused `pr`
- `tests/test_goal_decision_graph.py::test_query_reports_untracked_record_citation`

## Risks

- A local record fault turns `check` red on that machine only; CI, which has no outbox, stays green. State it in the docs.
- A tracked record with a prose goal is refused at `pr`; its owner edits `issue` in the record.
- Two machines on one commit build different graphs (different local records), as they already do for goal files.
- A fixture that runs as root cannot make a folder unlistable by mode; inject the listing error instead.

## Done when

- `$HOME/.sigma-venv312/bin/python -m pytest tests/test_goal_decision_graph.py tests/test_decision_links.py tests/test_decision_link_gate.py tests/test_graph.py tests/test_sysgraph.py tests/test_decision_records.py tests/test_no_network_in_core.py` passes.
- The configured verify command passes.
- `python3 tools/readiness/write_surface.py check . docs/launch/write-surface.json` passes.
- `tests/test_decision_link_gate.py` and `tests/test_enforcement_table.py` pass.
- Each control above was seen red under its own break.
- `graph.py build`, `status` and `check` were run end to end on this repository, output in the PR body.
