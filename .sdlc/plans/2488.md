# Plan: #2488 Build a local graph from git content, with no model

Goal: `graph.py build` and `graph.py status`. Inputs: `.sdlc/research/2488.md`, `.sdlc/acceptance/2488.md`,
`docs/system-graph.md`, `skills/sigma-kg/scripts/sysgraph.py`. Risk: contract. Nothing runs automatically.

## Files
- `skills/sigma-kg/scripts/graph.py` (new): CLI, git listing, parsers, connect, the fragment. One module owns the
  graph; the store is a small class inside it (one file that changes together; split only above ~700 lines, into
  `graph_store.py`, and then add it here and to `LIBRARY_ONLY` in the script-help test).
- `skills/sigma-loop/scripts/zones.py`: extract the pure `files_section_spans(text)` from `_plan_paths`, returning
  `[(span, line)]` (1-based line) or None with no such section; `_plan_paths` drops the line. No behaviour change.
- `skills/sigma-loop/scripts/reuse.py`: add `reuse_rows_with_lines(text)` -> `[(row, line)]`. `_section_lines` becomes a
  wrapper over a numbered variant; `parse_reuse`'s returned shape is unchanged (`tests/test_reuse.py` compares it exactly).
- `skills/sigma-kg/scripts/kg.py`: add `loader_names(sdlc_dir)` -> (valid sorted names, rejected count). `_DEFAULTS` unchanged.
- `skills/sigma-init/templates/config.json.tmpl`: `knowledge_graph.loaders: []` (config discoverability).
- `tests/test_graph.py` (new).
- `docs/launch/write-surface.json` and `docs/launch/write-surface.md`: one row per new write site in `graph.py`
  (`mkdir` of the store folder, `unlink` of the store's own files, `write_bytes` for `--out`; rows are per function).
  Gate texts edited by hand, never by `write_surface.py scan`, which would overwrite the existing gates.
- `docs/knowledge-graph.md`, `docs/system-graph.md` (name the producer), `docs/configuration.md`, `CHANGELOG.md`.

## Contract

CLI: `graph.py build [DIR] [--out FILE]` and `graph.py status [DIR]`, DIR default `.` (any path in the checkout, so
`.sdlc` works). `-h`/`--help`: usage, exit 0, writes nothing. Exit 0 ok (memory fallback included, with a line saying
so); 1 the produced fragment fails `sysgraph.validate` (nothing written to `--out`); 2 usage or refusal (not a git
checkout, no commit, no memory reading, no `fcntl`, Python without `sys.stdlib_module_names`); 3 partial: `covered N of M
files`, whether the budget stopped the build or any file was skipped as `too_large` (nothing written to `--out`).
`knowledge_graph.enabled` is not required. Also `build(start, sample=resource_guard.sample, peak=_peak_bytes)` for
in-process tests: both memory readings are injectable, because `VmHWM` in a test process is pytest's own peak.

`fcntl`, `sqlite3` users and sibling modules are imported inside the commands, not at module top, so `--help` works on
Windows. `build` reads `getattr(sys, "stdlib_module_names", None)`; absent (Python 3.9) -> exit 2 saying it cannot
classify stdlib imports and needs 3.10+ (the same no-crash rule as `breaker.py:340`; a refusal, not a guessed graph).

Two roots: the view root is `git -C DIR rev-parse --show-toplevel`; the main root is `north_star.project_root`, and
holds the store and `.sdlc/config.json`. `<repo>` is the main root's directory name.

Git: every call through one helper (`_git`, with an injectable runner): `bounded_run.unattended_env()` (drops
`LOCATION_VARS`) plus `GIT_NO_LAZY_FETCH=1`, argv `git --no-optional-locks -c core.fsmonitor=false ...`, bytes output. Only `rev-parse`,
`ls-files -s -z`, `ls-files -o --exclude-standard -z` (count only), `cat-file commit HEAD`, `check-ignore`.
The location variables are removed from `os.environ` around `project_root` too (it spawns git itself), then restored.
No `git status`, `git log` or `cat-file` of a file blob.

Tree: tracked paths from the index (deduplicate conflict stages); bytes from the working tree. Symlinks (mode 120000)
and submodules (160000) are never read; a path whose lstat is not a regular file, or whose realpath leaves the view
root, is counted and not read. Untracked files are excluded and counted. Cache key = git blob hash of the bytes read
(sha1 or sha256, chosen by the index object id length). Only `.py`, `.sdlc/plans/*.md` and `.sdlc/research/*.md`
(direct children) are read; other files are File nodes only.

Bad paths (not UTF-8, control character, leading backslash or drive, `..`, containing `::`, over the id or evidence
length limits) are counted and skipped.

Facts (cached per file, JSON): Python: defs (qualname, kind function/class, args, first docstring line capped at 200,
start and end line), imports (module, names, level, line), and every bare-name, non-builtin call with an argument
(name, first string-constant positional argument or null, line). Plan: the Files-section spans with their lines. Research: reuse rows
(id, capability, decision, evidence, line) from `reuse.reuse_rows_with_lines`. The walk over the AST uses an explicit stack. SyntaxWarning is
silenced; `SyntaxError`, `ValueError`, `RecursionError`, `MemoryError` list the file under `does_not_parse`.
Key = (hash, kind, fingerprint, python major.minor), where fingerprint is a sha256 of the bytes of `graph.py`,
`zones.py` and `reuse.py`, so a parser change cannot serve old facts.

Connect (all in memory, per call, from this view only; nodes and edges sorted):
- Ids `File:<repo>/<path>`, `Function:<repo>/<path>::<qualname>` (`@<line>` on a repeat; classes are `Function` with
  `kind: class`), `Goal:<repo>#<goal>` from plan and research file names.
- Goal name from a doc stem (the repo has `-retro`, `-controls`, `-review`, `-plan-review-1`, `.addendum`, `895-4a2b`):
  strip trailing `-retro`, `-controls`, `-review`, `-plan-review[-N]`; then a stem starting `0` and shaped
  `<digits>-<slug>` is a local goal and stays whole (`0001-slug`; local files are `%04d-<slug>`); else
  `<digits>` or `<digits><-or-.><suffix>` -> `<digits>`; else no Goal node, the doc stays a File node, counted
  `unnamed_doc` under skipped. Docs that map to one goal share its node and merge their edges.
- `contains` (confidence exact), `imports` (resolved), `planned` and `reused` (resolved; source `doc`). Code edges are
  source `static`. `doc` evidence points at the plan line holding the span, or the research table row. Every evidence: `file`, `line`, `blob`, `extracted_at` = HEAD committer time UTC (never the clock).
  One edge per (type, from, to); at most 8 evidence entries, lowest lines first.
- Import order: relative by directory; else sibling `<dir>/<mod>`; else view root; else stdlib name -> external; else
  a unique path-suffix match; several -> `ambiguous_import`; else a top name that exists locally -> `missing_import`;
  else external. `from a import b` tries `a.b` as a module first. External imports are counted apart from unresolved.
- Loader names (from `knowledge_graph.loaders`, filtered at connect time, so a config change reparses nothing):
  literal (optional `.py` stripped) resolves to sibling `<dir>/<name>.py`, else the unique file of that name; else
  counted `ambiguous_loader`, `missing_loader`, `non_literal_loader` or, for a literal with `/`, `\` or `..`,
  `invalid_loader`. A configured name that is not an identifier, or is a builtin, is rejected and counted.
- `planned`: spans with `/` or a file extension, normalised lexically against the view; unknown -> `planned_path`.
- `reused`: only rows whose decision is `reuse` or `extend`. `dependency` is excluded (its evidence is a manifest line, so
  the edge would say a goal reused `pyproject.toml`); `stdlib`, `dependency-new`, `new` and `dependency` rows make no edge
  and are not unresolved. The decision stays in the facts. Evidence `path[:start[-end]]`; the innermost function
  containing the whole range, else the File; capability text on the edge (`capabilities`, at most 20 of 2000
  characters); a `reuse`/`extend` row with an unknown or unreadable path -> `reuse_evidence`.
- Languages without a parser: tracked code files counted by extension (a fixed table in `graph.py`: sh, js, ts, go,
  rs, java, rb, c, cpp, etc.). Docs and data files are not languages.

Output: counts of nodes, edges, parsed, cached, unresolved by kind, unparsed languages, skipped by reason, external
imports, untracked, `does_not_parse` names (first 20, then "and N more"), peak memory, budget, store path or why it
is memory, and `sha256` of the canonical fragment (`sort_keys`, compact separators, sysgraph 1.1 header).
`--out` writes those exact bytes.

Store: `<main>/.sdlc/state/graph/facts.sqlite` (tables `facts(key..., payload BLOB, payload_sha256, seen)`, `meta`;
`user_version` = schema number). `payload` is a BLOB so a corrupt row cannot raise a text-decoding `OperationalError`.
- Used only if `git check-ignore` reports all of db, `-wal`, `-shm`, `build.lock` as ignored, and the directory's
  realpath stays inside the main root; else memory, and say why.
- Every `build` holds `flock` LOCK_SH on `build.lock` while the db is open. Lock conversion is not atomic, so the store's
  state is checked again after every lock acquisition. All lock waits are bounded.
- State, one of: **uninitialised** (db absent, or `user_version` 0 and no tables; a zero-byte file is this);
  **healthy**; **damaged** (only: a `sqlite3.DatabaseError` whose type is exactly `DatabaseError`, which is how corrupt
  and not-a-database arrive; `quick_check` not ok; or tables present with a wrong `user_version` or wrong columns, read
  with `PRAGMA table_info`, never inferred from a failed query).
- `sqlite3.OperationalError` (locked, busy, disk full, read-only, disk I/O) is a subclass of `DatabaseError`, so it is
  caught FIRST: bounded retry for locked/busy, else memory with the reason. It never deletes anything; nor does any other
  `DatabaseError` subclass (`IntegrityError`, `ProgrammingError`, ...). Residual: damage that SQLite reports as an I/O
  error does not self-heal; the output names the store folder to delete.
- Uninitialised: take LOCK_EX, re-check; if the db is absent, delete any leftover `-wal`/`-shm` first; set WAL (outside a
  transaction); then `BEGIN IMMEDIATE`, create tables, set `user_version`, `COMMIT`; downgrade to LOCK_SH. It is not
  reported as a rebuild and the file is not deleted.
- Damaged: close, release, take LOCK_EX, re-check, delete db, `-wal`, `-shm`, create as above, say it was rebuilt,
  downgrade to LOCK_SH. Lock not obtained, or any later store error: memory, and say so.
- Busy timeout `BUSY_SECONDS` = 30 (a module value tests lower); bounded retry around the WAL switch; writes in short
  `BEGIN IMMEDIATE` batches; no transaction open while parsing. A row whose checksum or shape is wrong is a miss and is
  rewritten.
- Growth: `seen` is a per-build sequence from `meta`; after a complete build, if rows > 4 x the rows this view used,
  delete the oldest until <= 4 x.

Memory: budget = `sample().available // 2`; `Unsupported` -> exit 2 with its reason. Peak is `VmHWM` from
`/proc/self/status` on Linux (`ru_maxrss` survives exec on Linux and would report the parent's peak), `ru_maxrss`
bytes on macOS. Checked before each parse and during assembly. A file whose size x `PARSE_COST` (bytes of AST per
source byte; start at 100, replace with the measured figure) exceeds what is left is skipped and counted `too_large`;
the build goes on, then exits 3 with `covered N of M` and writes no `--out`, because the graph is partial. Over budget ->
stop, exit 3, `covered N of M`. Facts already parsed stay cached. No wall-clock limit in this goal.

`status` never creates the folder, the lock or any store file: store path, ok/absent/uninitialised/damaged/locked/not
ignored, rows, size, and how many of this view's parsable files are cached. A plain `mode=ro` open of a WAL db creates
`-shm` and `-wal`, so the open depends on the lock (URI from `Path.as_uri()`):
- no `build.lock`, or non-blocking LOCK_EX on it succeeds (no builder): `mode=ro&immutable=1`, holding the lock while it
  reads. `immutable` ignores the WAL, so with a non-empty `-wal` (killed builder) the counts are reported as not yet
  folded in, lower bounds, and a missing table is not called damage.
- else non-blocking LOCK_SH succeeds (builders hold it): `mode=ro`.
- else: report `locked` without opening the db.
It applies the same error split as `build` and deletes nothing.

Scale: one full read and hash of `.py` and plan/research files per build, assembly linear in nodes plus edges. The
ceiling is in-memory assembly (design: a little above 10x); the budget check is what reports it. Store pruned as above.

## Tasks

Bad loader names and config shapes are cases inside `test_declared_loader_names_resolve`. `## Tests` holds at most 25
selectors (`red_green.py`), so related cases share one test.
Each step: write the named test, run it, see it fail, write the code, see it pass. For every guard with more than one
clause, break each clause on its own in a scratch copy and see its test go red; list the results in the PR body. A
test that stays green under its break is rewritten, not kept. No skips. No commit step.
The tests build throwaway git repos in `tmp_path` and run the real CLI by subprocess, except where they inject
`sample` or a seam. On a platform with no `fcntl` or sample reader they assert the refusal.

1. Listing and facts: git helper, tree reading, Python parser, canonical fragment, validation.
   Tests: network, git argv/env (with the partial clone), fsmonitor, location variables, hostile files, invalid
   fragment, determinism, unsupported host (no memory reading, no `fcntl` with `--help` still working, no
   `sys.stdlib_module_names`).
   Controls, each seen red:
   - git helper (`test_git_helper_pins_environment_and_argv`): capture argv and env through the runner seam for every
     subcommand; break `GIT_NO_LAZY_FETCH`, `--no-optional-locks`, `core.fsmonitor=false` and the env strip one at a
     time. The partial-clone case in the same test is smoke only and says so: `build` reads no file blob, so
     removing the variable cannot turn it red.
   - network: the CLI is a child process, so it is blocked by a `sitecustomize.py` in a `tmp_path` folder on the child's
     `PYTHONPATH`, which makes `socket.socket`, `create_connection` and `getaddrinfo` record the attempt to a marker file
     and raise, and records that it loaded; `GIT_ALLOW_PROTOCOL` set to a name no transport has covers git. The test
     asserts loaded, no recorded attempt, exit 0. Red: plant a swallowed `socket.create_connection` in `build` in a
     scratch copy; and drop the `sitecustomize` path (the loaded assertion fails).
   - also break: read blobs with `cat-file` (assert on the captured argv); use the clock.
2. Store: incremental parse, locking, recovery, ignore check, pruning, status.
   Tests: parse count (rename included), concurrency, first creation, held write lock, locked/read-only kept, rebuild lock, damage,
   killed builder, unwritable, not ignored, pruning, status.
   - `test_locked_or_read_only_store_is_kept`: build, note the rows; (a) a second connection holds
     `locking_mode=EXCLUSIVE` with `BUSY_SECONDS` lowered; (b) a seam raises `OperationalError("attempt to write a
     readonly database")` and `("database or disk is full")` (chmod is useless as root). Each: memory, same inode, same
     rows. Red: replace the two handlers with one `except DatabaseError` that rebuilds.
   - `test_uninitialised_store_is_created_not_rebuilt`: a zero-byte db keeps its inode and no rebuild is reported; with
     the db absent and a leftover `-wal`/`-shm` planted, a seam on `sqlite3.connect` sees them gone at the first
     connect (SQLite 3 here also discards a stale WAL itself, so behaviour alone cannot go red). Red: count no-tables as
     damage; remove the leftover delete. The four-builds test also asserts no build reports a rebuild.
   - `test_status_writes_nothing`: idle healthy store, absent store (no folder or lock appears), killed-builder WAL, and a
     builder holding LOCK_SH; the file list and the db and `-wal` bytes are unchanged. Red: open the idle store with
     plain `mode=ro` (`-shm` appears).
   - Other breaks: busy timeout 0; no LOCK_EX; drop each damage clause; drop the checksum; drop each ignore path; drop
     the fallback.
3. Connect: imports, loaders (`kg.loader_names`), `files_section_spans`, `reuse_rows_with_lines`, goal names, planned,
   reused, counts, worktrees.
   Tests: unresolved counts, loaders (bad names and config shapes), plan and reuse edges (goal names), two worktrees. Run
   `tests/test_zones.py`, `tests/test_reuse.py` and `tests/test_kg.py` for the three edits.
   - `test_plan_and_reuse_edges` reads each `doc` evidence `file` at `line` and asserts that line holds the span or the
     row's evidence text (fixtures put blank and fenced lines above); asserts `dependency`, `stdlib` and `new` rows give
     no edge and no unresolved count. Red: line off by one; each decision filter.
   - `loader_names` does not let a non-object `knowledge_graph` (a list, string or number) reach the caller as the
     `TypeError` from `load_config`'s merge: it returns `([], 1)`; a non-list `loaders` likewise. `load_config` unchanged.
   - `test_plan_and_reuse_edges` also covers goal names: `7.md`, `7-retro.md`, `7-plan-review-1.md`, `7.addendum.md`, `895-4a2b.md`,
     `0001-slug.md`, `0001-slug-retro.md`, `notes.md`. Break each naming rule.
   - Other breaks: each resolution rule and each rejection clause on its own.
4. Budget: `test_over_budget_or_oversize_is_partial`, with `sample` and `peak` injected. Oversize asserts exit 3,
   `covered N of M`, and no `--out` file. Breaks: remove each of the three checks; let `too_large` exit 0.
5. Measure and document (AC-7): on this checkout run `python3 skills/sigma-kg/scripts/graph.py build` cold, then warm,
   then after one edit; record wall time (`/usr/bin/time -v` or a timing wrapper), peak memory, store size, counts,
   machine and date. 10x: a scratch repo holding ten copies of the tracked tree under `c0/`..`c9/`, same three runs.
   If 10x exceeds the budget or fails, the docs say that. Once by hand: `unshare -rn python3 .../graph.py build`
   (record the result, or that unshare is unavailable). Measure PARSE_COST on the largest `.py` files.
   Docs: gesture, loader key with Sigma's own names as the example (`_load`, `_load_loop_script`, `_sibling`,
   `_load_sibling`), store path and how to delete it, limits, exit codes, measured numbers, what is not indexed.
6. Gates: `python -m pytest tests/test_graph.py tests/test_zones.py tests/test_kg.py tests/test_sysgraph.py
   tests/test_script_help.py tests/test_config_discoverability.py tests/test_no_network_in_core.py
   tests/test_no_cross_boundary_paths.py tests/test_no_private_sdlc_citations.py tests/test_public_surface.py
   tests/test_no_private_names.py tests/test_no_direct_gh.py tests/test_reuse.py tests/test_write_surface.py
   tests/test_shared_sdlc_paths.py tests/test_third_party_imports.py` all pass. Shipped code and docs cite no design file.

Done when: AC-1..AC-7 map to passing tests below, the manual `unshare` and measurements are recorded, step 6 is green.

## Decisions to record in the PR body (design recommendation or research answer taken)
- sqlite store of per-file facts only; the view is assembled per call and not persisted.
- Tracked files with working-tree content; untracked excluded and counted.
- `extracted_at` is HEAD's commit time, also for dirty edits; `blob` names the bytes actually read.
- Loader names are config, resolved sibling-then-unique; explicit command only, no `enabled` requirement, no trigger.
- Design section 5's build time limit is not implemented (no criterion); memory limit is.
- `reused` uses `doc` evidence, which is not premise-eligible on that edge type; only `reuse` and `extend` rows make it.
- A `too_large` skip makes the build partial (exit 3). Python without `sys.stdlib_module_names` is refused.
- Only a corrupt, not-a-database, failed-check or wrong-schema store is deleted; an operational error never is.
- Not in this goal: decisions, titles, `changed`, `calls`, `tested_by`, Repo node, Graphify, skill or doctor changes.
- Not run: macOS, Windows, git older than the installed one.

## Tests
- `tests/test_graph.py::test_build_makes_no_network_call`
- `tests/test_graph.py::test_planted_fsmonitor_is_not_run`
- `tests/test_graph.py::test_git_helper_pins_environment_and_argv`
- `tests/test_graph.py::test_git_location_variables_are_ignored`
- `tests/test_graph.py::test_hostile_files_are_counted_not_fatal`
- `tests/test_graph.py::test_invalid_fragment_is_refused`
- `tests/test_graph.py::test_two_builds_are_byte_identical`
- `tests/test_graph.py::test_only_the_changed_file_is_parsed`
- `tests/test_graph.py::test_four_concurrent_builds_finish`
- `tests/test_graph.py::test_writer_waits_for_a_held_lock`
- `tests/test_graph.py::test_uninitialised_store_is_created_not_rebuilt`
- `tests/test_graph.py::test_locked_or_read_only_store_is_kept`
- `tests/test_graph.py::test_rebuild_waits_for_other_users`
- `tests/test_graph.py::test_damaged_store_is_rebuilt`
- `tests/test_graph.py::test_killed_builder_leaves_a_usable_store`
- `tests/test_graph.py::test_unwritable_store_falls_back_to_memory`
- `tests/test_graph.py::test_store_that_is_not_ignored_is_not_written`
- `tests/test_graph.py::test_old_rows_are_pruned`
- `tests/test_graph.py::test_status_writes_nothing`
- `tests/test_graph.py::test_two_worktrees_see_only_their_own_code`
- `tests/test_graph.py::test_unresolved_and_unparsed_are_counted`
- `tests/test_graph.py::test_declared_loader_names_resolve`
- `tests/test_graph.py::test_plan_and_reuse_edges`
- `tests/test_graph.py::test_over_budget_or_oversize_is_partial`
- `tests/test_graph.py::test_unsupported_host_refuses`

## Reuse
- RU-1: reuse `sysgraph.load_schema(1)` and `sysgraph.validate` on every built fragment (task 1); sysgraph is not edited.
- RU-2: reuse `north_star.project_root` for the main root that holds store and config (task 2).
- RU-3: reuse `resource_guard.sample` for the budget; no new memory reader (task 4).
- RU-4: reuse the `reuse.parse_reuse` table reader for research tables, through a small addition in `reuse.py`,
  `reuse_rows_with_lines`, because evidence needs the row's line (task 3).
- RU-5: extend `zones.py`: `files_section_spans(text)` -> spans with lines, used by `_plan_paths` and by graph (task 3).
- RU-6: extend `kg.py`: `loader_names` on top of `load_config` (task 3).
- RU-7: reuse `bounded_run.unattended_env` (drops `LOCATION_VARS`) for every git call (task 1).
- RU-8: stdlib `sqlite3` for the facts store (task 2).
- RU-9: stdlib `ast` for functions, imports and loader calls (task 1).

## Test map
- AC-1: `tests/test_graph.py::test_build_makes_no_network_call`, `tests/test_graph.py::test_planted_fsmonitor_is_not_run`, `tests/test_graph.py::test_git_helper_pins_environment_and_argv`
- AC-2: `tests/test_graph.py::test_only_the_changed_file_is_parsed`, `tests/test_graph.py::test_two_builds_are_byte_identical`, `tests/test_graph.py::test_hostile_files_are_counted_not_fatal`
- AC-3: `tests/test_graph.py::test_four_concurrent_builds_finish`, `tests/test_graph.py::test_writer_waits_for_a_held_lock`, `tests/test_graph.py::test_killed_builder_leaves_a_usable_store`, `tests/test_graph.py::test_uninitialised_store_is_created_not_rebuilt`
- AC-4: `tests/test_graph.py::test_damaged_store_is_rebuilt`, `tests/test_graph.py::test_rebuild_waits_for_other_users`, `tests/test_graph.py::test_unwritable_store_falls_back_to_memory`, `tests/test_graph.py::test_store_that_is_not_ignored_is_not_written`, `tests/test_graph.py::test_locked_or_read_only_store_is_kept`
- AC-5: `tests/test_graph.py::test_two_worktrees_see_only_their_own_code`, `tests/test_graph.py::test_git_location_variables_are_ignored`
- AC-6: `tests/test_graph.py::test_unresolved_and_unparsed_are_counted`, `tests/test_graph.py::test_declared_loader_names_resolve`, `tests/test_graph.py::test_plan_and_reuse_edges`
- AC-7: `tests/test_graph.py::test_over_budget_or_oversize_is_partial`, `tests/test_graph.py::test_unsupported_host_refuses`
