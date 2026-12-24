# Plan: #681 ask the local graph narrow, cited questions

**Goal**: #681. **Research**: `.sdlc/research/681.md`. **Acceptance**: `.sdlc/acceptance/681.md`. **PR base**: `main`
(no `feature/architecture-aware-design` on origin). **Risk**: contract (two new CLI entry points).

## Rulings

- One new library `graph_query.py` holds seed match, walk, citations, refusals, gap log and both renderings.
  `graph.py` gets only: loader detection, an `assemble` seam split out of `build`, a goal-to-record map, dispatch.
  `sysgraph.py query` delegates.
- Loader detection (departs from design section 4, "declare"): in its own file, a function is a loader when exactly
  one parameter reaches the FINAL path component given to `spec_from_file_location` (right side of `/`, or the last
  argument of `join`/`joinpath`, directly or through local assignments). Calls are followed by that parameter's
  position or keyword name, not by "first argument": `_sibling(skill, name)`, `_load(skill, name)` and
  `_load(directory, name)` follow `name`. If another parameter also reaches the path, the literal resolves only by a
  unique file stem (no same-folder preference). Not followed, counted as `unfollowed_loader`: a whole path passed in
  (`_load(path, name)`, `_load_path`), and a choice between a passed path and a name (`add_slice`, `init_flow`).
  A file's own definition overrides a declared name; declared `knowledge_graph.loaders` names otherwise keep the
  first-argument rule and apply repo-wide. The one-parameter probe found the nine production importers of
  `decision_store.py`; the position rule is new and is proved by `test_loader_detection_rules`.
- Challenges to research: (a) `--graph FILE` is dropped: every criterion is testable on a throwaway git repository,
  and a second input path is surface nobody asked for. (b) The gap is written only when git ignores
  `.sdlc/knowledge/gaps.md` in the main checkout (`sigma-init` ignores it). Otherwise the answer says "gap not
  recorded" and why: an untracked or tracked write there could block `git pull` (AGENTS.md).
  (c) Staleness compares each cited file's bytes with HEAD's blob id (`git ls-tree`), not `git diff`, which can run
  repository clean filters; it also covers non-Python files.
- Deferred with a note on the issue: issue item 2 (`/sigma-context`, goal-design) and item 5 (doctor advice).
  `_light`-style wrappers around a loader are not followed (label_drain is still listed through its `_load` call).

## Contract

    graph.py find|who|why|history TERM... [--dir DIR] [--depth N] [--budget N]
    sysgraph.py query --seeds TERM... [--depth N] [--budget N] [--dir DIR]

- `--depth` 0..6 (default: query 2, find 1; who is always 1). `--budget` 1..500 nodes (query 40, find/who 50).
  At most 20 seeds. A value out of range, not an integer, or too many seeds exits 2. `why`, `history`: `--dir` only.
- Exit codes: 0 answered (an empty answer too); 1 the assembled graph fails `sysgraph.validate` (findings on stderr,
  no answer, no gap); 2 usage or refused (no git checkout); 3 partial build (no answer, no gap); 4 a gap was due
  but not recorded, whether `gaps.md` is not git-ignored, is a symlink or leads outside the main checkout, or the
  write failed (answer still printed, with `gap not recorded: <reason>`; this visibly narrows AC-3); 5 `why` and
  `history`.
- `query`, `find` and `who` log a gap when no seed matches; `why` and `history` never do.
- Seeds: each seed is matched on its own, first tier with a hit wins for THAT seed: exact id or path; then basename,
  stem, function qualname or its last part, goal number (`681` or `#681`); then the same ignoring case. No substring
  match. All matches are kept.
- Walk: both directions; order (distance, `contains` last, type, id) per seed; the budget is filled round-robin, one
  node from each matched seed in turn, duplicates skipped, so a common seed cannot starve the others. Edges only
  between kept nodes. `cut: {nodes, edges}` = within-depth items left out.
- `who <file>`: incoming `imports`, `planned`, `reused` of the matched file and its functions, one line per source
  (first evidence line, `+N more`), imports first by path; the budget is applied after that order. It also prints the
  count of unresolved loader calls by reason and the shapes not followed (above, plus wrappers such as `_light` and
  `handle.attribute`).
- `who <function>`: prints `calls are not recorded: this does not show who calls <name>` first, then the containing
  file's importers (labelled as such), any `reused` edges on the function, and the check command. Exit 0.
- `+N more` and a query edge's `evidence_cut: N` are counted from `Graph.edges` before the 8-evidence cap in
  `fragment()`, so they are exact.
- Citation per element: `file`, `line`, `confidence`, `source`, `staleness` (`committed`, `uncommitted`, `unread`).
  `doc` evidence also says `recorded, not re-verified`. File node: line 1, `exact`. Function: its `contains` line.
  Goal: a record file and line, plus `issue` when the id is numeric. `as_of` is HEAD's commit time.
- `query` prints one JSON document with one node or edge per line: `as_of`, `seeds`, `unmatched_seeds`, `nodes`,
  `edges`, `cut`, `not_indexed` (languages, files not parsed or read, untracked file count), `gap`, `check`. Verbs
  print the same as text.
- Seed cleaning, in this order: remove every Unicode control/format/surrogate and line-separator character
  (categories C*, Zl, Zp), THEN `scrub.scrub`, THEN cap at 200 characters. Scrubbing first would let a token split
  by a control byte be rebuilt. Every echo, gap line and check term is built from the cleaned seed; only matching
  uses the raw one. `gap` says `recorded` for a new or already-known line.
- Gap text is `graph query found no node for: <sorted cleaned seeds>` (the fixed prefix stops a seed such as
  `[x] a` reading as resolved). Before `kg.gap_log`: the ignore check, then the refusal `graph_store.refusal`
  applies to the store (not a symlink, realpath inside the main checkout), on `gaps.md`; `OSError` and
  `UnicodeError` are caught (exit 4). The answer prints the exact `kg.py gap list <main>/.sdlc` command.
- Check commands, `shlex.quote`d, always `git -C <view root>` so a run from a subdirectory searches the whole tree.
  Per seed: `git -C R grep -n -w -F -e <term>`, term = last id part without `.py` (a function: the last part of its
  qualname), from the cleaned seed.
- `why`: `not answerable: the graph has no decision records (#2490)` plus the grep command. `history`: `not
  answerable: the graph has no changed edges (#2491)`, points to `who` for planned/reused goals, and prints one
  `git -C R log --oneline` command by term shape: a path, `-- <path>`; a name with an extension,
  `-- ':(glob)**/<name>'`; `681`/`#681`, `-F --grep='#681'`; a bare stem or function name, `-S <term>`. Both build
  nothing and log no gap.

## Files

- `skills/sigma-kg/scripts/graph_query.py` (create, library: owns "answering a question")
- `skills/sigma-kg/scripts/graph.py`
- `skills/sigma-kg/scripts/sysgraph.py`
- `tests/test_graph_query.py` (create)
- `tests/test_script_help.py`
- `evals/skills/cards/sigma-kg.json`
- `skills/sigma-kg/SKILL.md`
- `docs/knowledge-graph.md`
- `docs/system-graph.md`
- `CHANGELOG.md`

## Tasks

Zone for both script paths reads `unknown` (merge base unresolved): follow the surrounding code (stdlib only,
sibling scripts loaded lazily, no I/O at import).

1. **Loader detection** (`graph.py`). Test first (`who` nine importers, per-file scope, two-parameter shapes). Py
   facts gain a `loaders` list (name, parameter position and name, whether unique-stem only or unfollowed), added to
   `_SHAPES`; call facts keep the literal at every position and keyword; `_loader_calls` applies the file's own
   definitions over the declared names. The parser fingerprint includes `graph.py`, so old cached rows are not
   served. Done: new tests green, `tests/test_graph.py` unchanged and green.
2. **Assemble seam** (`graph.py`). Move budget, scan, parse with store fallback and assemble out of `build` into one
   non-printing function returning checkout, graph, fragment, counts, languages, complete; `build` prints as before.
   Add `Graph.records` (goal id to record paths); the seam
   also returns the `Graph`, so uncapped evidence counts are readable. Done: `tests/test_graph.py` green without edits (pin).
3. **Query core** (`graph_query.py`, `sysgraph.py query`, `graph.py` dispatch and docstring): seed cleaning and matching,
   walk, citations, staleness, cut counts, check commands, gap. Write the query tests first and see them fail. Add `graph_query` to the
   library list in `tests/test_script_help.py` and to the eval card.
4. **Verbs**: `find`, `who`, `why`, `history`. Tests first.
5. **Docs**: the gesture line `python3 <installed-sigma>/skills/sigma-kg/scripts/sysgraph.py query --seeds <term>`
   in `docs/knowledge-graph.md` (verbs, exit codes, limits: absence is not proof, calls are not recorded, loader
   shapes followed and not, evidence cap
   of 8, autocrlf can read `uncommitted`, open gaps feed `/sigma-loop` gap closing when the graph is enabled);
   short entries in `skills/sigma-kg/SKILL.md` and `docs/system-graph.md`; one `## Unreleased` paragraph in the
   changelog. Gesture test reads the line from the doc and runs it.
6. **Controls and measurement.** Break each on its own, see a test go red, restore: depth bound; budget bound;
   round-robin; cut-node count; cut-edge count; uncapped `+N`; evidence on nodes; staleness comparison; each seed
   tier and per-seed tiering; seed cap; no-match gap call; "only when no seed matches"; ignored-path, symlink and
   containment conditions; the `UnicodeError` catch; control removal; control-before-scrub ORDER (swap them); scrub;
   length cap; gap prefix; partial and invalid-fragment refusals; sorted order (rerun under two
   `PYTHONHASHSEED`s); loader final-component rule; "another parameter means unique stem"; per-file override;
   declared-loader union; function `who` notice; `why` and `history` refusal; `-C <view root>` and each `history`
   command shape. Then time one cold and one warm `who decision_store.py` here and record both.

## Definition of done

- `python -m pytest tests/test_graph_query.py tests/test_graph.py tests/test_sysgraph.py tests/test_script_help.py
  tests/test_write_surface.py tests/test_bk_gate.py` passes (venv `$HOME/.sigma-venv312` if present), then the
  goal's full verify through `loop.py verify`.
- The documented gesture with a nonsense seed adds one line to `kg.py gap list`; `who decision_store.py` on a fresh
  copy of this repository lists all nine.

## Follow-up to file

- `gaps.md` grows without bound: nothing prunes it and each `gap_log` reads the whole file, so a miss costs O(open
  and resolved lines). One miss adds at most one line of about 4 KB (20 seeds of 200 characters); unmeasured at
  scale. File with the deferral note on #681; not fixed here.

## Red/green

Each test below asserts an exit code or output the base cannot produce, so each is red on the base.

## Test assertions

- gap text: a token (built at run time) split by a control byte appears in no output, gap line or check command.
- gap not written (not ignored; `gaps.md` a symlink; not UTF-8): exit 4, `gap not recorded` and the reason printed.
- no match: `query`, `find` and `who` each record; more than 20 seeds exits 2.
- budget: a very common seed beside a rare one still returns the rare one's nodes.
- loader rules: `(skill, name)`, `(directory, name)` follow `name`; `(path, name)` is counted unfollowed.
- text verbs: each check command is run (from a subdirectory, argv from `shlex.split`) and its output must CONTAIN
  the expected file and line (grep) or commit subject (each `history` shape), not only exit 0; an edge with more
  than 8 evidence lines prints the exact `+N more`.
- nine loaders: the copy holds tracked `skills/**/*.py`, `tests/**/*.py` and the `.sdlc/plans|research` records
  that name `decision_store.py`; with the DEFAULT `who` budget all nine are listed and the answer also has test
  importers and goal lines. Measured here in memory with `_load`, `_load_loop_script` declared: 9 production, 2 test
  and 4 goal sources, under 50.

## Tests

- `tests/test_graph_query.py::test_query_stays_within_depth_and_budget_and_counts_cuts`
- `tests/test_graph_query.py::test_query_rejects_out_of_range_limits`
- `tests/test_graph_query.py::test_every_node_and_edge_has_evidence_and_staleness`
- `tests/test_graph_query.py::test_seed_match_tiers`
- `tests/test_graph_query.py::test_no_match_logs_one_gap_and_returns_empty`
- `tests/test_graph_query.py::test_gap_text_is_scrubbed_capped_and_open`
- `tests/test_graph_query.py::test_gap_not_written_when_git_does_not_ignore_it`
- `tests/test_graph_query.py::test_partial_build_answers_nothing_and_logs_no_gap`
- `tests/test_graph_query.py::test_same_query_twice_prints_identical_bytes`
- `tests/test_graph_query.py::test_documented_query_gesture_logs_a_gap`
- `tests/test_graph_query.py::test_who_lists_the_nine_loaders_of_decision_store_on_a_fresh_copy`
- `tests/test_graph_query.py::test_loader_detection_rules`
- `tests/test_graph_query.py::test_text_verbs_cite_count_cuts_and_print_a_runnable_check`
- `tests/test_graph_query.py::test_why_and_history_refuse_and_log_nothing`
- `tests/test_graph_query.py::test_who_on_a_function_says_calls_are_not_recorded`
- `tests/test_graph_query.py::test_invalid_graph_answers_nothing_and_logs_no_gap`

## Test map

- AC-1: `tests/test_graph_query.py::test_query_stays_within_depth_and_budget_and_counts_cuts`
- AC-2: `tests/test_graph_query.py::test_every_node_and_edge_has_evidence_and_staleness`
- AC-3: `tests/test_graph_query.py::test_no_match_logs_one_gap_and_returns_empty`
- AC-4: `tests/test_graph_query.py::test_same_query_twice_prints_identical_bytes`
- AC-6: `tests/test_graph_query.py::test_documented_query_gesture_logs_a_gap`

Added criteria (no ids): citation and confidence on every line, the evidence test and the text verbs test; cut count,
the budget and text verbs tests; check command, the text verbs test (runs it, asserts the hit); nine loaders, the `who` test (asserts
the nine are a subset of the output, each with path and line).

## Reuse

- RU-1: Task 2, the assemble seam split out of `graph.py` `build`.
- RU-2: Task 3, `kg.gap_log` called unchanged.
- RU-3: not applied. `--graph FILE` is dropped (see Rulings), so no fragment file is read.
- RU-4: Task 3, `scrub.scrub` on every echoed or logged seed.
- RU-5: Task 1, `kg.loader_names` unioned with detected names.
- RU-6: Task 3, the new walk in `graph_query.py`.

## Risks

- Every query reads the whole tree: 2.5 s warm, 13 s cold, about 190 MiB here (research, build only); 10x warm
  20-24 s and 1.65 GB (documented, not re-measured); 100x exceeds the memory budget and the query refuses (exit 3).
- Detection adds `imports` edges to every `build` output and may add unresolved counts for non-literal calls.
- The nine-file test parses a copy of `skills` and `tests` Python; several seconds of suite time (not measured).
- Unmeasured: macOS, Cursor, Codex.
