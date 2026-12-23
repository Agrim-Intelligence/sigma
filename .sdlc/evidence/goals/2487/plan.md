# Plan: 2487 — Stop the graph from replacing a working search

Lane: small. Work in `.sdlc/work/2487` (branch `sdlc/2487`). No new module, schema, dependency or version bump. No step commits (`work.py commit` is the only commit).

## Files
- `skills/sigma-loop/scripts/reuse.py`: stop refusing grep in graph mode; ask for both searches in the brief; reword the docstring.
- `skills/sigma-doctor/scripts/doctor.py`: one new failing row for `auto_refresh` with `scope: full`.
- `docs/reuse-and-test-design.md`, `docs/knowledge-graph.md`: say what the code does.
- `CHANGELOG.md`: one Unreleased bullet.
- `tests/test_reuse_source.py`, `tests/test_reuse_brief.py`, `tests/test_doctor.py`, `tests/test_reuse_docs.py`.

## Steps

### Task 1: a grep Source passes with a usable graph (AC-1)
1. In `tests/test_reuse_source.py`, replace `test_at_research_refuses_grep_when_the_graph_is_usable` with `test_at_research_accepts_grep_when_the_graph_is_usable`: same graph `result`, Source `grep (knowledge graph disabled)`, expect `([], [])` and `len(seen) == 1`. Run it, see red.
2. `reuse.py` `source_errors`: delete the `elif live["mode"] == "graph":` branch. Keep the ancestor rule and both `graph@` refusals. Update its docstring (only a `graph@` claim is checked against the live graph). Run `tests/test_reuse_source.py`, green.
3. Grep with no reason text is still refused by `SOURCE_FORM`, unchanged (existing form tests).

### Task 2: the brief asks for both searches (AC-2)
1. Add `test_research_brief_asks_for_graph_results_and_a_plain_search` to `tests/test_reuse_brief.py`. Graph mode: the text holds `Search both.`, `Query the knowledge graph.`, ``Also run a plain `git grep` of the whole repository.`` and `never replaces it`, each asserted separately, plus the changed-file header and every file name; `Search the knowledge graph first` is absent. Grep mode: `Search the repository with git grep.` present, `knowledge graph.` and `Search both.` absent. Red.
2. `_research_blocks`, graph branch: replace the header with these lines, keeping the file list, cap and cut-name text as they are:
   - `Search both. The graph adds to the plain search and never replaces it.`
   - `Query the knowledge graph.`
   - ``Also run a plain `git grep` of the whole repository.``
   - `These %d files changed since the graph was built, so the graph does not cover them:`
3. Update the pinned sentence in `test_research_brief_lists_delta_files_in_graph_mode`, and move the grep-mode `not in` assertion at line 97 to `Search both.` so it does not become vacuous. Run the whole brief file (delta caps and the 12,000 limit), green.
4. Module docstring of `reuse.py`: "uses the knowledge graph or `git grep`" becomes "uses the knowledge graph as well as `git grep`, or `git grep` alone"; the "must agree with the live `source()`" sentence applies to a `graph@` line only. Leave the first paragraph (usage) alone.

### Task 3: doctor reports the pair (AC-3)
1. In `tests/test_doctor.py`, using `_doc`, `_sdlc`, `_runner`, `_by_name`; row name `knowledge graph auto-refresh can run at this scope`:
   - `test_flags_auto_refresh_with_scope_full`: cases `scope: "full"`, scope absent, and `auto_refresh: "yes"` with full (truthy, as `build_plan` reads it); no graph file needed. Row is `ok False`; `fix` holds `"scope": "research"`, `"auto_refresh": false` and `/sigma-kg`.
   - `test_no_scope_row_when_refresh_can_run_or_is_off`: research+true, full+false, `enabled: false` with full+true, and `knowledge_graph: "x"`. No row. Mark it ` pin: absence of the row holds on base`.
2. `doctor.py`, inside `if kg.get("enabled") is True:`, before the `auto_refresh is True` block:
   `if kg.get("auto_refresh") and kg.get("scope", "full") == "full":` append `_chk(<name>, False, <fix>)`. Comment: restates `kg.py build_plan`'s predicate, keep in step.
   Fix text: `scope "full" is not auto-refreshed, so every recorded goal is refused: set "knowledge_graph": {"scope": "research"} (notes only, not code; needs an LLM backend), or set "auto_refresh": false and run /sigma-kg by hand`.
3. Leave the existing "is working" row alone, so its tests stay honest. Run `tests/test_doctor.py tests/test_kg.py tests/test_kg_auto_refresh.py`.

### Task 4: docs and changelog (AC-4)
1. Add `test_the_pages_say_the_graph_adds_to_plain_search` to `tests/test_reuse_docs.py`, one assert per phrase. Red.
   - Reuse page, section "Graph and plain search": `adds to plain search and never replaces it`; whole page: ``A `grep` Source is accepted with a usable graph``; `cannot confirm that either search was run`.
   - `docs/knowledge-graph.md`: `adds to plain search and never replaces it`; ``/sigma-doctor` reports `auto_refresh: true` with `scope: full` ``.
   - Old text absent: `## Graph or plain search`, `It cannot confirm the agent queried it.`
2. `docs/reuse-and-test-design.md`: rename the heading to "Graph and plain search"; with a usable graph the search uses both; a failing condition leaves the graph out; the eight rows are reasons the graph is left out. Line ~120: only a `graph@` claim is checked against the live graph. Replace the limit at ~141 with the two phrases above. Line ~145: plain search also runs in Research, and the re-run stays the backstop. Keep the pasted usage block, ladder table and limit phrases.
3. `docs/knowledge-graph.md`: add the "adds to plain search" sentence; say the end-of-Retrospective rebuild happens at `scope: research` only, and that `/sigma-doctor` reports the full+auto_refresh pair at once with the fix.
4. `CHANGELOG.md` under `## Unreleased`: `- **Stop the graph from replacing a working search (#2487)**: with a usable knowledge graph, Research searches the graph and also runs a plain search, and a grep Source is no longer refused. /sigma-doctor now reports auto_refresh: true with scope: full, with the fix.`

### Task 5: controls (AC-5)
Break each clause alone, run the named test, record the red, restore. Record the table in the PR body.

| Break | Test that must go red |
| --- | --- |
| restore the `elif mode == "graph"` refusal | accepts-grep test |
| delete each of the four new brief lines, one at a time | brief both-searches test |
| print the new lines in grep mode too | brief both-searches test |
| doctor: drop the `auto_refresh` clause | no-row test (full+false) |
| doctor: `is True` instead of truthiness | flags test (`"yes"`) |
| doctor: drop the scope clause | no-row test (research+true) |
| doctor: drop the `"full"` default | flags test (scope absent) |
| doctor: move the row outside the `enabled` gate | no-row test (disabled) |
| revert each doc phrase, or restore each old sentence, one at a time | docs test |

## Tests
- `tests/test_reuse_source.py::test_at_research_accepts_grep_when_the_graph_is_usable`
- `tests/test_reuse_brief.py::test_research_brief_asks_for_graph_results_and_a_plain_search`
- `tests/test_doctor.py::test_flags_auto_refresh_with_scope_full`
- `tests/test_doctor.py::test_no_scope_row_when_refresh_can_run_or_is_off` pin: the row is absent on base
- `tests/test_reuse_docs.py::test_the_pages_say_the_graph_adds_to_plain_search`

## Reuse
- RU-1: `source()` is used unchanged by `source_errors` and the brief.
- RU-2: `source_errors` is extended by removing the grep refusal (Task 1).
- RU-3: the graph branch of `_research_blocks` is extended (Task 2).
- RU-4: the `_chk` row shape in doctor's `enabled` block takes the new row (Task 3).
- RU-5: `build_plan`'s predicate is restated in doctor, not imported (doctor stays standalone), with a comment.

## Test map
- AC-1: tests/test_reuse_source.py::test_at_research_accepts_grep_when_the_graph_is_usable
- AC-2: tests/test_reuse_brief.py::test_research_brief_asks_for_graph_results_and_a_plain_search
- AC-3: tests/test_doctor.py::test_flags_auto_refresh_with_scope_full
- AC-4: tests/test_reuse_docs.py::test_the_pages_say_the_graph_adds_to_plain_search
- AC-5: UNTESTABLE: it is the break-and-see-red procedure of Task 5, recorded in the PR body

## Definition of done
- `python3 -m pytest tests/test_reuse_source.py tests/test_reuse_brief.py tests/test_reuse_docs.py tests/test_reuse.py tests/test_reuse_source_legacy.py tests/test_doctor.py tests/test_kg.py tests/test_kg_auto_refresh.py tests/test_docs.py tests/test_phase_context_budget.py tests/test_skill_structure.py tests/test_no_direct_gh.py tests/test_no_direct_gh_prose.py` passes, nothing skipped or disabled by this change.
- Every acceptance line in `.sdlc/acceptance/2487.md` holds; Task 5's reds are recorded.
- PR body says these open design questions were answered with the recommendation:
  1. `**Source:**` grammar is unchanged: the brief pastes `graph@<commit>`, `grep (...)` is also accepted, no combined form.
  2. The shipped default `scope` is not changed; doctor reports the pair.
  3. `kg.py status`, `plan` and `warn` do not also refuse or report it.
  4. The brief keeps the changed-file list although grep covers the whole repository.

Out of scope: 2488, 2489, 2492, 2493, 2494, and any skill file.
