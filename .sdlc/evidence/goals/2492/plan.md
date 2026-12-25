# Plan: 2492 — Show existing functions before new ones are written

Lane: large. Risk: contract. Work in `.sdlc/work/2492` (branch `sdlc/2492`). Stdlib only, no network, no model call, no new `gh` call site, no SKILL.md change, no version bump. No step commits (`work.py commit` is the only commit). Every test is written first and seen red. No test is skipped or disabled.

## Files

- Create `skills/sigma-loop/scripts/reuse_candidates.py` (read by Research): ranks existing functions against a capability and attaches recorded wording. Hides graph loading and line-to-function resolution. `rank()` is pure, so the measurement uses the same code.
- Create `skills/sigma-loop/scripts/reuse_resemble.py` (read by Review): lists added functions that look like existing ones.
- Modify `skills/sigma-loop/scripts/reuse.py`: verbs `candidates` and `resemble`, the `**Candidates:**` line and its rule, two brief lines, usage and docstring.
- Modify `skills/sigma-loop/scripts/review_context.py`: one optional section for `code-review` and `pr-review`.
- Create `tools/reuse_recall.py`: the model-free measurement.
- Modify `docs/reuse-and-test-design.md`, `docs/knowledge-graph.md`, `CHANGELOG.md`.
- Create `tests/test_reuse_candidates.py`, `tests/test_reuse_resemble.py`, `tests/test_reuse_recall.py`.
- Modify `tests/test_reuse_brief.py`, `tests/test_reuse_docs.py` (verb list grows from six to eight), and only if their fixtures now meet the new rule, `tests/test_reuse.py`.
- Not modified: `graph.py` (only called), every SKILL.md, `doctor.py`.

## Contracts

1. `reuse.py candidates <sdlc_dir> <goal> <capability>`. The goal is needed to search the goal's worktree and to leave out the goal's own report.
   - At most 10 lines `<n>. <qualname>(<args>) - <first doc line, or "no doc line"> - <path>:<line>`, then `plain search: git grep -n -i -E '<tok1|tok2>' -- '*.py'` (tokens are `[a-z0-9]` only).
   - When there is a candidate: `If you choose new, write under ## Reuse: **Candidates:** RU-<n>: <qualname> (<path>)`, and the reason must name `` `<qualname>` ``.
   - Also: `functions not indexed for <ext>` from the graph's language counts.
   - Unavailable (no `fcntl`, Python < 3.10, not git, partial or failed build): one line `candidates unavailable: <why>`, exit 0. Exit 2 for usage only.
   - All quoted text goes through `reuse._one_line` and `scrub.scrub`.
2. Report line, one per `new` row, inside `## Reuse`: `**Candidates:** RU-<n>: <qualname> (<path>)`. It must not start with `- `, because `parse_reuse` reads every such line as a query.
3. Rule.
   - `check-research --at-research`: for each `new` row, look up its Capability cell over the functions that exist at `**Searched at:**` (a goal's own later function cannot turn an approved report red). With a candidate, the line must exist and equal the closest, and the Reason must hold `` `<qualname>` ``. A line that differs, is repeated, is malformed or names a non-`new` row is an error. The error prints the line to paste and the candidate list. No candidate or unavailable: nothing is required (unavailable is one warning).
   - Every other run (`check-research`, `check-plan`, plan-review record): reads recorded lines only. A recorded line for a `new` row requires the reason to name it. No recorded line, no requirement.
4. `reuse.py resemble <sdlc_dir> <goal>`: a list under `New functions that resemble existing ones (a list, not a finding). For each: if one changes, must the other?`. Always exit 0 (2 for usage). The review brief adds the same text for `code-review` and `pr-review` only, and nothing at all when there is nothing to say.

## Fixed rules (set before any measurement, not tuned on it)

- Tokens: split on non-alphanumerics and camelCase, lower-case, drop one trailing `s` from words over 3 letters, drop a short stopword list and 1-letter words.
- Corpus: `kind == function` defs of `graph.assemble(serialise=False).files` facts. Function nodes carry no args or doc, so the research's "Function nodes" is replaced by the file facts. Excluded: paths matching `tamper_scan._TEST_PATH`, and dunder names.
- Score: for each distinct query token, field weight times IDF over the corpus. Weights: wording 3, name 3, doc 2, args 1, path 1. Zero overlap is not a candidate.
- Order: recorded wording matches first (at least `min(2, number of query tokens)` shared tokens), then score, then path, then line.
- Wording: `reused` rows of tracked research reports, decisions `reuse` and `extend` only, never the current goal's. Only rows sharing a query token are resolved. The row's line is resolved in the file at its `**Searched at:**` commit (regex `reuse.SEARCHED_AT`), else at the first parent of the commit that added the report, then matched by qualified name to today's function. Otherwise it is printed as `recorded for <path>, function unknown: "<wording>"` and ranks no function. Blobs are read with one `git cat-file --batch`, lazy fetch off.
- Resemblance fingerprint: 4-grams of the AST node-type sequence of a function (docstring left out, identifiers and literal values dropped, operators kept by node type). Floor 30 nodes. Listed at Jaccard 0.8 or more. A size-ratio prefilter skips pairs that cannot reach it. The threshold and floor are judgements, not measured.
- Added function: a qualified name in the working-tree file that is not in the merge-base version. Merge base of `reuse.base_ref` with HEAD; if that does not resolve, HEAD, and the output says so. Files are `git diff --name-only --relative <mb>` (test files and scripts under `.sdlc/` left out) plus `git ls-files -o --exclude-standard`, run in `review_tests._root`, so files outside the project root are never read.
- Bounds: 200 changed files, 1 MiB per file (skipped and named), 20 listed pairs then `... and <k> more`, 60 s then `compared <n> of <m>` (the 60 s covers parsing the existing corpus as well as comparing; the at most 200 changed files are parsed first), and memory bounded as `graph.assemble` bounds it (half of what the machine has available; unreadable means unavailable, a file too large for what is left is skipped and named). A file that does not parse is named and the rest continues. Each added function is listed with its closest existing one.

## Scaling (estimates except where marked measured)

- `candidates` and the research gate cost one graph read (measured on this repo, one run each: 3.1 s warm, 16.6 s cold, 213 MiB peak), only when a report has a `new` row, once per run. At 10x the design measured 3.3 to 4.1 s per read and 704 MB on copied files. At 100x it is over the memory budget, the build is partial, and candidates are reported unavailable and required of nobody. Ranking is linear in functions.
- Wording is linear in matching rows, in one git process.
- Resemblance is added functions times existing functions, with the size prefilter, the 60 s ceiling (corpus parsing included) and the memory budget. It holds no AST, only fingerprints. At 100x it stops and says how far it got. Time and peak memory are measured in Task 7.

## Tasks

### Task 1: lookup and ranking (AC-1)
1. `tests/test_reuse_candidates.py` (load the module behind an `assert SCRIPT.is_file()`, git-repo helpers as in `tests/test_graph.py`, refusal asserted on hosts without `fcntl`). Tests: at most ten lines of 12 matches, each with name, args, purpose, place; plain-search line; test-path and dunder functions absent; zero overlap gives none; camelCase and `_` split; control characters and a secret-shaped docstring are one-lined and redacted; non-git directory prints the unavailable line, exit 0; a `.go` file gives `functions not indexed for .go`; a partial build is unavailable; the CLI through `reuse.py candidates`. Red.
2. Write `reuse_candidates.py` (`tokens`, `rank`, `lookup`, `render`) and the verb in `reuse.py`. Green.
3. `tests/test_reuse_brief.py::test_research_brief_asks_for_a_candidate_lookup`: the brief holds the `reuse.py candidates .sdlc "7" "<capability>"` command, "use the row's Capability text" and the `**Candidates:**` shape, stays within 12,000 characters. Red, add to `_research_blocks`, green, run the whole file.

### Task 2: recorded wording (AC-2)
1. Tests in `tests/test_reuse_candidates.py`: a reused function is found by wording that shares no word with its name or doc; `extend` counts, `new` does not; drifted line (lines inserted above after the recording) still names the recorded function, and a control asserts today's line would name another; absent Searched-at commit falls back to the adding commit's parent; neither gives the file note and boosts nothing; renamed function gives the file note; wording with pipes and regex characters; a single common word does not outrank by wording; own goal's report ignored. Red.
2. Implement. Green.

### Task 3: the `new` rule (AC-4)
1. Tests in the same file, through `check_research` and the CLI gesture `check-research <sdlc> <goal> --at-research`: `new` with a candidate and no line is exit 2 and prints the line and list; line present but reason without the name is refused; both present passes; wrong name in the line is refused; line for a `reuse` row, a repeated line and a malformed line are refused; no candidate requires nothing; unavailable requires nothing and warns; own report does not change the result; `check-plan` refuses a recorded line whose reason does not name it, and passes a report with no line even when candidates now exist; a plain-word reason that merely contains the name without backticks is refused. Red.
2. `reuse.py`: `parse_reuse` collects `**Candidates:**` lines into `parsed["candidates"]`; `_check` calls `candidate_errors`; one corpus per run. Green.
3. Run `tests/test_reuse*.py`. Where an existing fixture's `new` row now has candidates, change the fixture's expected text only, never the assertion's strength.

### Task 4: resemblance (AC-3)
1. `tests/test_reuse_resemble.py`, repos with an `origin/main` ref: renamed near-copy listed with both places; look-alike with different thresholds and operators' rules listed, exit 0, no refusal; unrelated function not listed; function under the floor not listed; test files ignored on both sides; uncommitted and untracked files seen; an unchanged pair already on base not listed; a moved file does not list against its deleted self; unparsable file named and the other still listed; oversize file named; more than 20 pairs cut with the count; time limit says how far it got (injected clock); no base ref falls back to HEAD and says so; a changed file outside the project root is not read; review brief holds the heading and "must the other" for `code-review` and `pr-review`, not `plan-review`, holds nothing when there is nothing, and survives a raising module. Red.
2. Write `reuse_resemble.py`, the verb, and the section in `review_context.brief` inside `try/except`. Green. Run `tests/test_review_context.py tests/test_phase_context_budget.py`.

### Task 5: measurement (AC-5)
1. Before any run, write the stop rule into the script docstring and the docs page: if the function list does not beat plain search by at least 10 points at top 10, function candidates are not pushed; the lookup stays something asked for; numbers are published whichever way they fall.
2. `tests/test_reuse_recall.py` on a small built repo: gold rows are `reuse`/`extend` rows of tracked reports; corpus is the tree at Searched-at (else the adding commit's parent); wording only from reports present in that tree and not the goal's own; a planted later report is caught by an ancestry check separate from the collection, exit non-zero; unavailable commit excluded and counted; baseline ranks by distinct query words; top 5 and top 10 per area with row counts, with and without wording; fewer than five areas is stated; non-Python gold rows counted. Red.
3. Write `tools/reuse_recall.py`. It reads blobs from git and calls `reuse_candidates.rank`; it never fetches and writes only stdout.
   - Areas, fixed now: graph (1981, 2487, 2488, 681), reuse tooling (2281, 2282, 2283, 2285, 2286, 2290), decision records (665, 2482), doctor (2504), acceptance criteria (535), parallel holds (544). Others are `other` and not counted toward five.
   - Baseline, fixed now: `git grep -l -i -F` per query token over the same non-test `.py` files at the same commit; files ranked by distinct tokens matched, then path.
   - File-level metric, fixed before any run: for the list, the files among the 10 function lines the product shows (top 5 = files of the first 5 lines); for plain search, the first 5 and 10 files. Report file-level top 5 and top 10 for both, function-level for the list, with and without wording. Headline is rows whose gold is a non-test `.py` file; a second table counts all rows (baseline over all tracked files outside `.sdlc/`, list scoring zero on non-Python).
   - Printed biases: wording was written by an agent that had already found the code; rows cluster (75 of 101 cite `skills/sigma-loop`); scoring untuned.
4. Green.

### Task 6: docs
1. `tests/test_reuse_docs.py`: add both verbs to `VERBS` and the eight-verb count; add `test_the_page_states_candidates_and_resemblance` (one assert per phrase: `a list, not a finding`, the `**Candidates:**` shape, the stop-rule sentence, `candidates unavailable`, `plain search`). Red.
2. `docs/reuse-and-test-design.md`: usage block, two verb rows, the rule, limits, measurement table. Replace "writes no files" here and in the `reuse.py` docstring with: writes no tracked file; `candidates` and `check-research --at-research` may update the ignored graph fact store. `docs/knowledge-graph.md`: name the new reader. CHANGELOG `## Unreleased` bullet. Green with `tests/test_docs.py`.

### Task 7: run the real gestures and publish
1. Run `candidates` and `resemble` on this checkout through the documented commands; record time, peak memory and how many pairs `resemble` lists for the last few merged commits. These are reported, not used to tune.
2. `git rev-parse --is-shallow-repository` is true here (64 commits). Fetching more history is the only network use and is the operator's step (`git fetch --unshallow origin`); run it before the measurement if allowed, else report the excluded count. Run `python3 tools/reuse_recall.py`, paste the output into the docs page with commit, date and machine.

### Task 8: controls
Break each clause alone, see the named test red, restore; put the table in the PR body.

| Break (one at a time) | Red test group |
| --- | --- |
| limit of ten; test-path exclusion; dunder exclusion; zero-overlap rule; scrub; one-line; partial-build check | lookup tests |
| resolve at today's line; drop the parent fallback; let file-level wording rank; drop the `reuse`/`extend` filter; drop own-goal exclusion; `min(2, …)` to 1; wording-first order to score only | wording tests |
| drop each error clause (missing line, name not in reason, mismatch, wrong row, repeated, malformed); weaken backtick match to substring; recompute outside `--at-research` | rule tests |
| fingerprint keeps identifiers; drop literal normalising; drop floor; threshold to 1.0; drop test exclusion on each side; drop untracked; drop `--relative`; compare only changed files; drop parse-error handling; drop size cap; drop list cap; drop time limit; add the section to plan-review; remove the `try` | resemblance tests |
| collect wording from HEAD; remove the leak check; baseline counts hits not distinct words; drop the exclusion count; include own report | recall tests |
| each asserted doc phrase and brief line | docs and brief tests |

## Tests

- `tests/test_reuse_candidates.py`
- `tests/test_reuse_resemble.py`
- `tests/test_reuse_recall.py`
- `tests/test_reuse_brief.py::test_research_brief_asks_for_a_candidate_lookup`
- `tests/test_reuse_docs.py::test_the_page_states_candidates_and_resemblance`

## Reuse

- RU-1: `graph.assemble(serialise=False)` supplies per-file defs and research rows in `reuse_candidates` (Task 1).
- RU-2: `graph._python_facts` parses historical blobs for wording and recall (Tasks 2, 5); `ast` is used directly for fingerprints.
- RU-3: `parse_reuse` and `reuse_rows_with_lines` read reports; `parse_reuse` is extended with the Candidates line (Tasks 2, 3).
- RU-4: `tamper_scan._TEST_PATH` excludes test files (Tasks 1, 4).
- RU-5: `scrub.scrub` with `reuse._one_line` cleans quoted text (Tasks 1, 4).
- RU-6: `reuse.base_ref`, `resolve_commit` and `review_tests._root` find the base and tree (Task 4).
- RU-7: `rank()` in the new module (Task 1); `backlog_check._tokens/_idf/_cosine` is not reused (no camelCase or snake_case split of names, issue-prose stop list, one bag of words with no field weights).
- RU-8: the fingerprint in `reuse_resemble.py` (Task 4).
- RU-9: `re` splits words in `tokens()` (Task 1).

## Test map

- AC-1: tests/test_reuse_candidates.py, tests/test_reuse_brief.py::test_research_brief_asks_for_a_candidate_lookup
- AC-2: tests/test_reuse_candidates.py
- AC-3: tests/test_reuse_resemble.py
- AC-4: tests/test_reuse_candidates.py
- AC-5: tests/test_reuse_recall.py

## Definition of done

- `python3 -m pytest tests/test_reuse*.py tests/test_review_context.py tests/test_graph.py tests/test_graph_query.py tests/test_phase_context_budget.py tests/test_skill_structure.py tests/test_no_direct_gh.py tests/test_no_direct_gh_prose.py tests/test_no_unsupervised_process_pause.py tests/test_docs.py` passes, nothing skipped or disabled by this change.
- `python3 -m pytest tests/test_shared_sdlc_paths.py` passes (separate CI job; run by hand).
- Every line of `.sdlc/acceptance/2492.md` holds; Task 8 reds and Task 7 numbers are recorded.

## Open questions, answered with the recommendation (quote in the PR body)

1. Design stop rule (stage 1 must beat plain search by 10 points at top 10, else do not push candidates): the lookup is built as something asked for; the brief prints only the command; numbers are published whichever way they fall; any default push is left to the measurement goal. The one place that shows candidates unasked is the `check-research --at-research` refusal, which AC-4 needs. The review list is not function candidates and is pushed as design section 6 says.
2. May the local graph be read by default? Yes: it sends nothing, spends nothing and starts no background process.
3. Should a suggestion block? The resemblance list never does. The only refusal is AC-4's missing or unnamed reason, and only at research time plus recorded lines.
4. Without Python 3.10 and `fcntl`, or with a partial build: candidates are unavailable and nothing is required.
5. Only Python is indexed; other extensions are named as not indexed.
6. "Names the closest one" means the qualified name in backticks.

## Known limits (state in the PR body)

- The AC-4 recompute runs only at `check-research --at-research` and is on no gate.
- In a shallow clone a report's commits can be missing, so recorded wording yields only a file note (weakens AC-2).
- An agent can word the Capability cell to get weak or no candidates; the plain search and the reviewer remain.
- Wording is read from tracked reports only; a function moved to another file or renamed keeps only a file note or nothing.
- `graph.py who` and `find` still resolve reuse lines against today's file (TD-1 is fixed for the lookup only).
- A plan's optional table with a `new` row is not held to the rule.
- Resemblance compares shape, so look-alikes are listed by design and rewrites of the same rule in another shape are missed.
