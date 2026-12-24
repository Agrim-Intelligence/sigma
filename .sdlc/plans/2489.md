# Plan: #2489 stage 1 - measure whether the graph helps

**Goal**: #2489 (stage 1 only). Stage 2 is not approved and not built. No model call anywhere. PR says "Part of #2489", never "Closes".
**Worktree**: `.sdlc/work/2489`. **Inputs**: `.sdlc/research/2489.md`, `.sdlc/acceptance/2489.md`, design sections 6, 7, 9 goal 8.

## Files
- `tools/graph_replay.py` (new, stdlib only): the whole replay. Owner: the person running the measurement.
- `tests/test_graph_replay.py` (new): synthetic git fixtures only; no network, no full history.
- `docs/graph-measurement.md` (new): the stop rule and method, frozen before the first run.
- `docs/graph-measurement-results.md` (new, task 3): results.
- `docs/knowledge-graph.md`: one link to the two documents (BR-3).
- `docs/launch/write-surface.json`, `docs/launch/write-surface.md`: entries for the tool's writes (CI ratchet `tools/readiness/write_surface.py check`).

Nothing under `skills/` or `hooks/` changes.

## The frozen method (goes into docs/graph-measurement.md word for word in substance)

**Sample.** `TIP = 950957edd29a6f5860efaed3eeec740c51d69f4a`. All goals on `TIP`'s first-parent line whose commit subject ends `(#G) (#PR)` or starts `sdlc: G`, where the snapshot says G is an issue. No sampling. Goal commits = every such commit of G; base = first parent of the oldest.

**Paths.** Test file = a `tests` path component, `test_*.py` or `*_test.py`. Always excluded: `.sdlc/`, release notes, version manifests. A goal whose issue `created_at` is later than the base commit's committer time is left out of the primary, counted, and reported on its own. Goal excluded if it changes more than 40 non-test `.py` files, has no non-test `.py` change, its build is partial, or its issue is 404. Every exclusion is counted by reason.

**Candidates (all arms, identical).** Every function and method (not classes) in non-test `.py` files at base, from `graph._python_facts`.

**Words (all arms, one function).** `words(text)`: every run `[A-Za-z0-9_]+`, lower-cased, followed by its snake and camel parts; parts and runs shorter than 3 are dropped. A match is equality of two words, never a substring. Matching is done in the tool on the base blobs, so it ignores case everywhere.

**Query (all arms, identical).** The issue title as it read at the base commit's time (the `rename.from` of the first `renamed` timeline event after it, else the current title). `words(title)`, a fixed stopword list removed, `#N` dropped first, deduplicated in order, first 20.
Secondary: title plus body, labelled **"may contain later edits"** (REST keeps no body history).

**Shared base score S(f).** BM25 (k1 1.2, b 0.75). Document = the words of f's whole source span; term frequency adds 2 for a word in the function's name and 1 for a word in its path; length = span lines. S'(f) = S(f) / max S. It sees every body line, docstring and argument.

**Arms.** F(file) = max S' of the file's functions. Ties in every arm: path, then line. All weights are fixed here and never tuned on the sample.
- Non-graph N1, plain: S'.
- Non-graph N2: S' + 0.5 F.
- Non-graph N3, popularity: S' + 0.25 R. R(f) = log(1+c) / max over candidates, c = number of other non-test `.py` files at base whose words contain the function's name. Counted from text, no graph.
- Non-graph N4: S' + 0.5 F + 0.25 R.
- Graph: S' + 0.5 F + 0.25 N(file). N = max F over neighbour files: joined by an `imports` edge either way, or `planned`/`reused` by the same Goal node. Against N2 the only difference is the graph links.

**Also reported, never deciding.** Shipped `find`: for each query word in order, `graph_query.match` then `graph_query.walk` (depth 2, budget 10000), Function nodes in the order returned; the lists are merged round-robin (each word's first, then each word's second, and so on, in word order), duplicates dropped, first 10. In memory, so no gap is logged.

**Primary endpoint (the only one that decides).** Reused functions, recall@10 = |top 10 and truth| / |truth| per goal, mean over goals. Compared: the graph arm minus the **strongest** non-graph arm (highest mean of N1 to N4), in points; so the graph must beat every non-graph arm by the threshold.

**Ground truth (model free).** Candidates at base that the goal's commits newly reference. For each goal commit and each added or modified non-test `.py` file (renames followed with `-M`): targets referenced after, minus targets referenced before. A reference resolves through `ast` only: (1) a bare name defined at module level in the same file; (2) `from M import n`; (3) `a.n` where `a` comes from `import M as a`, `from P import M as a`, or `a = _load("M")`, and `_load("M").n`; (4) `self.n` / `cls.n` to a method of the enclosing class. `M` resolves to a file in the same directory, else the only base file with that stem, else it is ignored. A reference inside a function whose `ast.dump` body already existed at base is moved code and is skipped. Only targets that are base candidates and still exist after the commit count. Dynamic dispatch is missed, equally for every arm.

**Decision.** n = goals with non-empty truth.
- n < 30, or partial builds exceed 5% of goals: **no verdict (do not push)**.
- graph mean minus the strongest non-graph mean >= 10.0 points: **function candidates may be pushed**, by this exact ranker only. Shipped `find` does not rank, so the verdict says nothing in its favour.
- otherwise: **do not push**.

`--tip` other than TIP prints "no verdict". For the graph against the strongest arm: median, quartiles, wins/ties/losses, a bootstrap 95% interval (10000 resamples, seed 2489), recall@5, splits by area and month; every arm's mean. None changes the verdict. Thresholds never change after the first run; if the tool must be fixed after a run, the results record both runs and why.

**Expected size, stated before the run.** The plan reviewer's approximation is about 44 usable goals with a median of 2 targets, so the interval may be about as wide as the 10-point threshold. n < 30 stays "no verdict".

**Bias of the truth, stated in the results.** By the reviewer's estimate about 96% of targets are reachable through an import or `_load`, which the graph arm's links follow. Read a graph win with that in mind.

**Secondary, descriptive.** recall@10 and @5 for changed source files and changed test files that existed at base (non-graph: the best S' per file, or BM25 over file text and path for a file with no function; graph: the same plus 0.25 N; tests ranked among test files); count of new files (unfindable, excluded); recall on recorded `reuse`/`extend` rows (about 9 goals).

## Tool interface

    python3 tools/graph_replay.py snapshot --source FULL --tip TIP --repo OWNER/NAME --out SNAP
    python3 tools/graph_replay.py control  --source FULL --tip TIP
    python3 tools/graph_replay.py timing   --source FULL --commit SHA
    python3 tools/graph_replay.py run      --source FULL --tip TIP --snapshot SNAP --out DIR
    python3 tools/graph_replay.py stage2

- **Never writes to the shared repo.** `--source` is only read; the tool makes its own `git clone --no-hardlinks` in `tempfile.mkdtemp` and removes it, so every checkout and clean is inside it. It refuses a shallow source, a partial or promisor source (`remote.*.promisor`, `remote.*.partialclonefilter`, `extensions.partialclone`, or a `*.promisor` pack), and an `--out` inside this repository's main working tree (resolved through `git rev-parse --git-common-dir`). `GIT_*` variables are stripped from children.
- **Network.** Only `snapshot`, only `["gh", "api", "repos/<o>/<n>/issues/<int>"]` and `.../timeline?per_page=100&page=N`, GET, argv. `OWNER/NAME` is regex-checked, ids are ints. A non-404 error aborts (no silent shrinking). The snapshot stays in scratch and is never committed. `GH_CONFIG`, tokens and titles are never printed.
- **Leak guard** `check_base(clone, goal, base, commits)`, run before every build (after `git clean -xfdq -e .sdlc/state/graph` and a detached checkout), four clauses: (1) HEAD equals base; (2) `status --porcelain --ignored --untracked-files=all` shows no path outside `.sdlc/state/graph/` (without `=all` git collapses a directory to one line, checked on git 2.56.1); (3) no goal commit is an ancestor of or equal to HEAD (`merge-base --is-ancestor`, not list membership); (4) no `.sdlc/{plans,research,acceptance}` file in the base commit's tree (`ls-tree`) whose `graph.goal_of(stem)` is this goal.
- **Planted leak** `control`: on the first usable goal plants one case per clause, each caught by that clause alone (older ancestor checked out; an untracked `.sdlc/plans/answers.md` naming the answers (not the goal's stem, so only clause 2 sees it); base set to a commit after a goal commit; a committed plan named `<goal>-pass2.md` with base given as that commit). Exit 0 only if all four are refused, else 1 naming the plant that got through.
- **Rule freeze** for `run`: `docs/graph-measurement.md`, `tools/graph_replay.py` and every `.py` file under `skills/sigma-kg/scripts/` and `skills/sigma-loop/scripts/` (a superset of what the run loads: `graph`, `graph_query`, `graph_store`, `kg`, `reuse`, `zones` and others, so no list goes stale) must each be (1) not a symlink, (2) tracked, (3) equal to HEAD (`git diff --quiet HEAD --`, so staged edits count). The report prints the rule's last commit sha, the blob hashes (or the two directories' tree hashes) and the sha256 of the snapshot file.
- **Stage 2** `stage2`: reads only `docs/graph-stage2-approval.json` when tracked and unmodified. Exit 2 "no recorded approval"; exit 2 "no spending limit" (not a positive number); with both, exit 3 "stage 2 is not implemented". The file is not created by this goal. Nothing from a snapshot or issue is ever read as approval. No model client is imported.
- POSIX and Python 3.10+ only; elsewhere refuse with a message.
- Output: `DIR/report.md` and `DIR/goals.jsonl` with goal numbers, figures, month, area only. No titles, bodies or machine paths.

**Cost and resume.** One graph build per goal, measured by research at 4.7 s (oldest) to 15.6 s (today, cold): 217 goals is about 60 minutes as an upper estimate, single process. The tool's own `ast` results (candidates, references, words) are cached by blob sha; the graph keeps its content-keyed store between goals. A background run here stops at 2 h at most, so `run` appends each finished goal to `DIR/goals.jsonl`, stops cleanly after `--max-seconds` (default 6000, exit 4) and, rerun with the same `--out`, skips finished goals. The first line records the rule, code and snapshot hashes; a mismatch refuses. The report is written only when every goal is done. `timing` measures one build before the run (seconds only, no scores). 10x goals on a 10x tree (design: 208 s cold, about 4 s warm per read) is 2.5 h to days, several resumed runs; 100x is beyond the graph's memory ceiling, builds go partial and the rule yields "no verdict".

## Tasks

### Task 1 - tool and tests (test first)
1. Write fixture helper (tiny repo: module A, a goal commit that newly calls `A.f`, a later commit, a snapshot dict) and the guard tests; run, see red (tool missing, AssertionError not ImportError).
2. Implement clone, goal discovery, `check_base`, `control`; green.
3. Break each guard clause alone (mutated copy of the tool in a scratch root with `skills/` copied, run the documented `control` gesture) and see exit 1 for each; keep as the parametrized test. Also mutate ancestry to membership and see red.
4. Rule-freeze and stage-2 tests, then code; same per-clause mutation (symlink, tracked, HEAD-diff weakened to index diff; approval clause, limit clause).
5. Words, case-only match (the only hit differs from the query in case), query, truth, title-as-of-base, late-created issues, partial source, resume, snapshot (fake `gh` on PATH records argv), arms, report and verdict tests, then code.
6. `timing` on one commit of a scratch full clone; record seconds in the rule document.

Done: `$HOME/.sigma-venv312/bin/python -m pytest tests/test_graph_replay.py -q` passes, nothing skipped.

### Task 2 - rule document and gates
1. Write `docs/graph-measurement.md` from "The frozen method"; the constants test ties TIP, 10, 30, 10.0 to the tool.
2. Link from `docs/knowledge-graph.md`; add write-surface entries and re-render the `.md`.
3. Run, all green: `pytest tests/test_graph_replay.py tests/test_shared_sdlc_paths.py tests/test_docs.py tests/test_doc_links.py tests/test_doc_claims.py tests/test_documented_gestures.py tests/test_public_surface.py tests/test_build_public_tree.py tests/test_leak_scan.py tests/test_no_direct_gh.py tests/test_no_direct_gh_prose.py`; `python3 tools/leak_scan.py`; `python3 tools/rename_check.py`; `python3 tools/readiness/write_surface.py check . docs/launch/write-surface.json`.

### Hand-back to the orchestrator (no agent commits by hand)
`work.py commit`, then checkpoint (rule commit pushed, so its sha is reachable on the PR). No `run` happens before this; the tool refuses anyway.

### Task 3 - real run and results
1. In a fresh scratch directory: `git clone https://github.com/Agrim-Intelligence/sigma FULL` (never `fetch --unshallow` in the shared repo). `snapshot`, then `control` (must exit 0), then `timing`, then `run` in the background, rerun until exit 0.
2. Write `docs/graph-measurement-results.md`: verdict (for this exact ranker only); rule commit sha, code hashes and snapshot sha256 (the squash merge hides the order on main); every arm's mean; the truth's import bias; late-created goals on their own; n and every exclusion count; mean, median, quartiles, wins/ties/losses, interval; secondary figures including poor ones; by area and month; run time; limits (title only, ground truth is an ast proxy, a squash base can hold sibling goals, no `tested_by`/`changed` edges or function purpose on main (TD-1), design's 57-decision figures not reproduced, stage 2 not run).
3. Re-run the gates of task 2 step 3; hand back for the second `work.py commit`.

## Tests
- `tests/test_graph_replay.py::test_control_catches_every_planted_leak`
- `tests/test_graph_replay.py::test_control_goes_red_when_a_leak_clause_is_broken`
- `tests/test_graph_replay.py::test_rule_freeze_refuses_uncommitted_edited_or_symlinked`
- `tests/test_graph_replay.py::test_rule_freeze_clause_removed_goes_red`
- `tests/test_graph_replay.py::test_refuses_shallow_or_partial_source_and_out_inside_repo`
- `tests/test_graph_replay.py::test_match_ignores_case`
- `tests/test_graph_replay.py::test_verdict_compares_with_strongest_non_graph_arm`
- `tests/test_graph_replay.py::test_issue_created_after_base_is_reported_apart`
- `tests/test_graph_replay.py::test_run_resumes_and_refuses_changed_inputs`
- `tests/test_graph_replay.py::test_stage2_refuses_without_approval_and_limit`
- `tests/test_graph_replay.py::test_stage2_ignores_approval_text_in_issue`
- `tests/test_graph_replay.py::test_rule_document_matches_tool_constants`
- `tests/test_graph_replay.py::test_report_states_sample_spread_and_verdict`
- `tests/test_graph_replay.py::test_too_few_goals_is_no_verdict`
- `tests/test_graph_replay.py::test_truth_counts_only_newly_referenced_existing_functions`
- `tests/test_graph_replay.py::test_hostile_title_is_inert_words`
- `tests/test_graph_replay.py::test_title_is_taken_as_of_base`
- `tests/test_graph_replay.py::test_snapshot_uses_only_gh_api_get`
- `tests/test_graph_replay.py::test_no_model_or_network_client`

## Reuse
- RU-1: `graph.assemble` builds the graph of each base checkout in the scratch clone (loaded by file path).
- RU-2: `graph_query.match` and `walk`, unchanged, give the shipped `find` figure; the scored ranker is new code in the tool.
- RU-3: `graph._python_facts` gives the candidate universe (name, args, docstring line, span).
- RU-4: not used, against the research row: `reuse.git_grep` has no case-insensitive option (reuse.py:981-1002) and matches substrings. The tool reads base blobs with `git cat-file --batch` and matches `words()`, the same for every arm; nothing under `skills/` changes.
- RU-5: `reuse.reuse_rows_with_lines` reads recorded rows for the descriptive figure.
- RU-6: `random` with a fixed seed and `statistics` for the interval and quartiles.
- RU-7: new harness and leak guard in `tools/graph_replay.py`.

## Test map
- AC-1: `tests/test_graph_replay.py::test_control_catches_every_planted_leak`, `tests/test_graph_replay.py::test_control_goes_red_when_a_leak_clause_is_broken`
- AC-2: `tests/test_graph_replay.py::test_rule_freeze_refuses_uncommitted_edited_or_symlinked`, `tests/test_graph_replay.py::test_rule_freeze_clause_removed_goes_red`
- AC-3: `tests/test_graph_replay.py::test_stage2_refuses_without_approval_and_limit`, `tests/test_graph_replay.py::test_stage2_ignores_approval_text_in_issue`
- AC-4: `tests/test_graph_replay.py::test_report_states_sample_spread_and_verdict`, `tests/test_graph_replay.py::test_too_few_goals_is_no_verdict`

## Definition of done
Both documents tracked; `control` exit 0 and the run report quoted in the results; gates of task 2 green; no test skipped or disabled; PR body without "Closes #2489".
