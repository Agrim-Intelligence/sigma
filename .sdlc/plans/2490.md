# Plan #2490: every decision is in the graph and attached

Worktree: `.sdlc/work/2490`. Research: `.sdlc/research/2490.md`. Acceptance: `.sdlc/acceptance/2490.md`.
ADR and PDR only; goal decisions join when #2484 lands. No model call, no network, nothing sent. No step commits.
No test is skipped, disabled or quarantined.

## Governing decisions

None: `decisions.py binding` returned 0 accepted records (research).

## Design

### One home for the rule
`decisions.py` gains `link_report(repo_root, sdlc_dir, tracked=None)` (owner: the record format). It lists record files,
parses them, resolves every `applies_to` and `supersedes` item once, and returns the records (with resolved targets and
`unplaced`), the faults `(clause, reason, record paths, item, message)` and a note. Clause 4 is its own pure function,
`supersession_faults(records)`, over parsed records only, so the gate can run it on the merge base too. `graph.py` (build, status, check) and `work.py`
only consume it: matching stays in `_path_matches` / `_unmatchable`. `tracked` is `{path: blob id}`; `graph.py` passes its
own hardened `ls-files`, the default runs `git -c core.fsmonitor=false ls-files -s -z`. No facts cache, so the parser
fingerprint (BR-2) does not change: record files are few and are read each time.

`sdlc_dir` is always the owning checkout's `.sdlc`, never the view's: `graph.py check [DIR]`, `build` and `status`
pass `Checkout(DIR).main / ".sdlc"` (where `build` already reads loader names), and `work.py` passes its own. Records
and tracked files come from the view; config and the feature registry come from that `sdlc_dir`.

### The four clauses
| Clause | Fails when | Record named |
| --- | --- | --- |
| 1 | a file in a record folder is not read as a record: misnamed, not a regular file, unreadable, or over the 1 MiB read cap | that file |
| 2 | the record declares nothing: `applies_to` absent, empty, a block scalar, or no frontmatter | that record |
| 3 | a declared item resolves to nothing: `path:` matching no tracked file; `feature:` not in the registry; an item that can never match; `<prefix>:` with an empty value, whatever the prefix (`path:`, `foo:`, `:`) | that record |
| 4 | status `superseded` with no `accepted`, `superseded` or `deprecated` record declaring `supersedes` it; or `supersedes` naming a missing id, itself or the other kind; or, from a declarer that is not `proposed`, a target that is not `superseded` | the superseded record, or the declarer and its target |

A clause-1 file is judged by clause 1 only. Clause 3 is not applied to `superseded` or `deprecated` records.
A supersede declaration is **valid** when its target is a record that was read, of the declarer's kind, and not the
declarer. An ADR and a PDR may share a stem: the same kind wins. `foo:value` (unknown prefix) can never match; `foo:`
(empty value) is faulted by the row above. Neither changes what binds: `_item_applies` is untouched.

Pass with no records prints `no decision records exist`. Cannot tell (bad config, unreadable folder, a folder leaving
the checkout, `git ls-files` failing) is never a pass.

### How an item resolves (the graph's `governs` edges)
| Item | Target | Fault if missing |
| --- | --- | --- |
| `everything` | `Repo:<repo>` | never |
| `path:<glob>` | every matching tracked file that has a `File` node | clause 3 (no tracked file matches) |
| `feature:<name>` | `Feature:<repo>/<name>`, the unit in the owning checkout's registry (case-folded, registry spelling) | clause 3; with no registry folder it goes to `Repo` and is not judged |
| `contract:<name>`, bare component name | `Repo:<repo>` | never (nothing to resolve against); counted in `unresolved` as `decision_contract` / `decision_component` |

Every record with no resolved target gets `governs` to `Repo`. `unplaced: true` is set for a record failing clause 1, 2 or
3, never for one that merely fell back.

`governs` edges go only to `File` nodes that exist: a tracked symlink, submodule or other path `_scan` skips counts as
existing for clause 3 but gets no edge (a record matching only such paths falls back to `Repo`).

The registry is read with `feature_registry.read(feature_registry.registry_dir(sdlc_dir))`, which merges the shards
over the index; compare with `feature_registry.unit_key` on both sides. A worktree copy may be stale and is not read.

A `supersedes` edge is emitted only for a valid declaration from a declarer that is not `proposed`, to a target whose
status is `superseded`. A cross-kind, self or missing target gets no edge (`sysgraph.py` rejects a cross-kind edge and
`build` would exit 1); it is a clause-4 fault.
The Repo edge never satisfies clause 2 (clause 2 reads the declaration, not the edges).

### Nodes
`ADR:<repo>/<stem>` / `PDR:<repo>/<stem>` for a file with a record name; `Repo:<repo>` only when a decision exists.
A misnamed file is `<KIND>:<repo>/file/<full file name>`: `record()` strips `.md`, and the full name alone would still
give a file `2026-01-01-a` the id of `2026-01-01-a.md`, so the `file/` segment keeps the two apart. Names are escaped
before they enter an id, a node or output: control, unprintable and undecodable bytes as `\xNN` (other unprintable
characters as `\uNNNN`), a backslash doubled. An id over the 500-character limit is cut and ends in a hash of the raw
name. Matching against tracked and diff paths uses the raw name. A file whose name needed escaping gets its node and no
edge, since no evidence `file` can name it. **Every file in a record folder
gets a node** (every non-dot entry but `README.md`, as lint lists them), even one that cannot be read (`unread: true`,
`unplaced: true`, clause 1). A missing or invalid required attribute is omitted and the node gets `incomplete: true`;
text over 2,000 characters is cut. `sysgraph.py` then does not require an absent attribute on an `incomplete` node
(present values are still checked). `status: superseded` is kept only when a `supersedes` edge is emitted to the node;
a record that declares it without one has `status` omitted, `no_successor: true` (and `incomplete: true` where status
is required, the PDR).
Evidence: `source: doc`, record path, line of the declaring key, the record's blob id; an unreadable untracked entry has
no bytes, so it gets the node and no edge.

### Commands
- `graph.py check [DIR]`: exit 0 pass, 1 faults (one line each: `clause N: <ADR|PDR> <path>: <why>`), 2 usage or cannot
  tell. Needs git only: no `fcntl`, Python 3.10, memory reading or store, and not `knowledge_graph.enabled`.
  DIR picks the view; config and registry come from the owning checkout's `.sdlc` (above).
- `graph.py build`: adds the nodes and edges; prints `decision files: N  nodes: M` and the unplaced list. A record fault
  never changes its exit code. Cannot tell prints `decisions: cannot tell: ...` and builds the rest.
- `graph.py status`: prints the same count and one line per unplaced decision (never truncated), before any early
  return about the store; still writes nothing. Cannot tell prints the same line and the store report follows.
- All three catch `decisions.CannotTell` (with `architecture_doc.Refusal` and `OSError`), never a traceback, taking the
  classes from the one `decisions` module object `graph.py` loaded (`_load` does not cache: a second load has another
  class).

### The gate (`work.py pr`)
New `_decision_link_refusal(sdlc_dir, rec, run)` beside the two record gates. `pr()` has already returned on a dirty
worktree (`git status --porcelain`), so the files read are HEAD's and the gate has no uncommitted case.
1. No file in any record folder of the worktree: return None, no `git` call through `run`.
2. Touched records = diff `<remote>/<base>...HEAD`, `--no-renames`.
3. A fault blocks (`REFUSED:`, nothing pushed) when it names a touched record, or when it is a clause-4 fault that the
   merge base does not have. So removing a `supersedes:` line or deleting a successor is refused although the faulted
   record is untouched. The base side is `supersession_faults` over `decisions._read_folder` at
   `git merge-base <remote>/<base> HEAD`; faults are the same when reason, record paths and item are equal. It is read
   only when the branch touches a record folder and a clause-4 fault names no touched record.
4. Every other fault is printed to stderr as a warning. A renamed governed file (clause 3) lands here.
5. Cannot tell: refuse when the branch touches a record folder (or the diff itself fails), warn otherwise.
An enforcement-table row states its conditions: `work.py pr` only; a hand-opened PR or a later push is not checked.

## Choices the design leaves open (state these in the PR body)

1. Bare component names and `contract:` items are never clause-3 faults; they attach to the repository node.
2. `feature:` is judged against the owning checkout's `.sdlc/features/`, and not judged where that folder does not
   exist. A unit that exists only on a goal branch reads as missing.
3. New optional frontmatter `supersedes:` (one id, a comma list or a block list). Existing `superseded` records without a
   successor declaring it make `graph.py check` fail until the key is added. This is a change to the record format;
   no ADR is drafted for it, so the PR body must put it to the reviewer as a choice.
4. A `proposed` record's `supersedes` only has to name an existing record of its kind, so a goal can draft one without
   editing the accepted record it would replace.
5. Clause split: nothing declared is clause 2; a declared item that resolves to nothing (including one that can never
   match) is clause 3.
6. `superseded` and `deprecated` records are exempt from clause 3.
7. Clause 1 means "Sigma cannot read this file as a record"; the file still gets a node so the counts always agree.
8. `work.py pr` blocks for records the branch added or changed, and for clause-4 faults that are new since the merge
   base; everything else is a warning. Bare `check` still exits 1. No CI line is documented, because bare `check` there would block unrelated pull requests.
9. `proposed` records are checked like accepted ones.
10. sysgraph 1.1 gains the `incomplete` exemption (no version bump).
11. `check` is not added to `decisions.py lint`, doctor or the `/sigma-kg` skill page.

## Files
- `skills/sigma-loop/scripts/decisions.py`: `link_report`, `supersession_faults`, `supersedes` reader, tracked-file
  default, name escaping.
- `skills/sigma-init/scripts/architecture_doc.py`: `record_entries` factored from `_check_record_folder`; lint the `supersedes` key.
- `skills/sigma-kg/scripts/graph.py`: nodes, edges, `check`, status and build lines, usage text.
- `skills/sigma-kg/scripts/sysgraph.py`: the `incomplete` exemption.
- `skills/sigma-loop/scripts/work.py`: the gate, the shared touched-records diff, its enforcement row.
- `docs/enforcement.md` (generated), `docs/knowledge-graph.md`, `docs/architecture-doc.md`, `docs/system-graph.md`, `CHANGELOG.md`.
- `tests/test_decision_links.py` (new), `tests/test_decision_link_gate.py` (new), `tests/test_sysgraph.py`, `tests/test_architecture_doc.py`.

## Tasks

Run tests with `$HOME/.sigma-venv312/bin/python -m pytest <selector>` from the worktree. Each step: write the test, see it
fail for the stated reason, write the least code, see it pass.

### T1. sysgraph exemption
1. `tests/test_sysgraph.py::test_incomplete_node_may_omit_required_attributes`: a PDR with `incomplete: true` and no
   `must_not` validates; the same without the flag does not; with the flag and `status: "bogus"` does not.
2. Change `_check_attributes`. Done: that test and all of `tests/test_sysgraph.py` pass.

### T2. Listing rule and `supersedes` lint
1. `tests/test_architecture_doc.py::test_lint_refuses_a_bad_supersedes_value` (documented `lint <dir>` gesture): empty
   value, a non-record-name item, and a good list that passes.
2. Factor `record_entries(base, folder)` (name, path, problem); add the finding. Done: whole file passes unchanged.

### T3. `link_report` and `graph.py check` (`tests/test_decision_links.py`, real git, real CLI child)
1. One test per row of the control table below, each asserting exit 1, **the exact set of clause numbers** printed
   (only the planted one) and the record's path. Each fixture also asserts exit 0 once repaired.
2. `test_check_with_no_records_passes_and_says_so` (exit 0, the sentence); `test_check_cannot_tell_is_not_a_pass`
   (bad config, `decisions_dir` = ADR folder, unreadable folder: exit 2); `test_check_url_system_root_says_adrs_not_read`;
   `test_check_needs_no_fcntl_or_store` (in process, `_require_fcntl` raising; no `.sdlc/state` created);
   `test_check_runs_no_planted_fsmonitor`.
   Also `test_a_unit_only_in_the_root_registry_resolves` (real goal worktree, the unit only in the root's
   `.sdlc/features/`, written in another case: `check` from the worktree exits 0), and
   `test_an_empty_value_under_any_prefix_is_clause_3` (`foo:`, `path:`).
3. `test_a_renamed_governed_file_names_the_record` (`git mv`, one non-ASCII path): clause 3 naming the record.
4. Implement in `decisions.py`, wire `check` in `graph.py`.

### T4. Graph nodes, build and status (same test file)
1. `test_graph_holds_one_node_per_decision_file`: good, unplaced, misnamed, symlink, untracked and no-frontmatter files;
   node count equals an `os.listdir` count made by the test; `build` exit 0; `sysgraph.py validate` on `--out` is clean.
   Also `test_misnamed_twin_gets_its_own_node` (`2026-01-01-a` beside `2026-01-01-a.md`: two nodes) and
   `test_a_control_character_name_builds_escaped` (a newline and `\x01` in misnamed files: `build` exit 0, validate
   clean, `status` prints the escaped name on one line). The non-UTF-8 case is asserted on the escape function with a
   surrogate-escaped string everywhere, and in the same CLI test where the filesystem accepts the name (macOS may
   refuse to create it; the test does not skip).
2. `test_a_file_hidden_from_the_parser_fails_clause_1`: in process, make the parse step return nothing for one path;
   `check` names it under clause 1 and the node is marked `unread`.
3. `test_unplaced_decision_is_kept_marked_and_listed_by_status`: status with the store absent and present, and it writes
   nothing; 21 unplaced records are all listed.
4. `test_hostile_records_still_build`: PDR without `must_not`, status outside the enum, 2,001-character statement,
   BOM, `superseded` with no successor (node has `no_successor`, no `status`), self-`supersedes`: build exit 0.
   Also `test_a_cross_kind_supersedes_builds_without_an_edge`: a PDR declaring `supersedes` a superseded ADR, and the
   reverse: `build` exit 0, validate clean, no `supersedes` edge, target marked `no_successor`, `check` clause 4; with
   an ADR and a PDR of one stem, the edge joins the declarer's own kind.
5. `test_governs_and_supersedes_edges`: each row of the resolution table; a `path:` glob that also matches a
   symlink and a submodule gets edges to the `File` nodes only; no edge or node at all with no records; two builds
   byte-identical.
   Also `test_build_and_status_report_cannot_tell` (bad config: the `cannot tell` line, no traceback; `build` still
   builds the rest).
6. Implement in `graph.py`. Done: this file and all of `tests/test_graph.py` pass.

### T5. The gate (`tests/test_decision_link_gate.py`, fixtures as in `tests/test_adr_pr_refusal.py`)
1. `test_a_branch_adding_a_dead_link_is_refused_and_nothing_is_pushed` (through `work.pr`, `ls-remote` empty).
2. `test_a_branch_renaming_a_governed_file_warns_and_pushes` (through `work.pr`; stderr names the record; pushed).
3. `test_an_unrelated_goal_passes_with_an_old_broken_link`.
4. `test_cannot_tell_refuses_only_a_branch_that_touches_records`; `test_no_record_files_costs_no_run_call`.
   `test_removing_a_supersedes_line_is_refused` and `test_deleting_a_successor_is_refused` (through `work.pr`). The
   successor in both is `deprecated`, so `_adr_record_refusal` allows the change and the refusal seen is this gate's;
   the faulted target is untouched. The unrelated-goal test (3) also carries an old clause-4 fault.
5. Implement, add the enforcement row, regenerate `docs/enforcement.md`. Done: also `tests/test_enforcement_table.py`,
   `tests/test_adr_pr_refusal.py`, `tests/test_decision_records.py`, `tests/test_decisions.py` pass.

### T6. Docs and changelog
- `docs/knowledge-graph.md`: decisions in the local graph, `check` with its exit codes and clauses, limits (bare names and
  `contract:` not judged, edges = records x matched files, hand-opened PRs), remove "no decisions" from the limits line.
  The command is written in the same `<installed-sigma>` form as the two beside it.
- `docs/architecture-doc.md`: the `supersedes` key row, how to supersede (set the old status and add the key), what a
  rename does, the `work.py pr` row in the "what refuses" table.
- `docs/system-graph.md`: `Repo:<repo>`, `Feature:<repo>/<name>`, the `file/` id of a misnamed record, `unplaced`,
  `unread`, `incomplete`, `no_successor`.
- `CHANGELOG.md`: one bullet under `## Unreleased` with a "Before you upgrade" sentence (old superseded records fail
  `check`; lint now validates `supersedes`) and what was not run (macOS, Windows, Cursor, Codex, live GitHub). No version
  bump: acaf58d added only an Unreleased bullet.

### T7. Proof
- Run the control table; record each red in the evidence.
- Gesture from the docs: `python3 skills/sigma-kg/scripts/graph.py check` in this checkout must print
  `no decision records exist` and exit 0; then in a scratch repo plant one fault per clause and see exit 1.
- Measure `check` and `build` wall time on a scratch repo with 100 records, `path:` items, about 3,600 and 36,000 files;
  put the numbers, and the records x items x files ceiling, in the docs. Not measured means say so.
- Selectors to run: the four test files, `tests/test_graph.py`, `tests/test_script_help.py`,
  `tests/test_enforcement_table.py`, `tests/test_no_network_in_core.py`, `tests/test_unattended_isolation.py`,
  `tests/test_doc_links.py`, `tests/test_doc_claims.py`, `tests/test_documented_gestures.py`; then
  `python3 tools/readiness/write_surface.py check . docs/launch/write-surface.json`. The full suite is `loop.py verify`.

## Break-each-clause controls

Break one thing, see the named test red, restore. Every row is a separate run.

| Guard | Break | Red in |
| --- | --- | --- |
| clause 1 name | accept any file name | misnamed test |
| clause 1 regular file | drop the lstat check | symlink test, directory test |
| clause 1 readable, cap | treat read failure as empty; drop the cap | unreadable test, oversize test |
| clause 1 isolation | run clauses 2 and 3 on unread records | exact-clause-set assertion |
| clause 2 | drop it | empty list, no frontmatter tests |
| clause 2 vs fallback | judge clause 2 from the edges | same tests |
| clause 3 path | always resolve | dead `path:`, dead item beside a live one, rename |
| clause 3 feature | always resolve; judge with no registry | missing-unit test; no-registry pass test |
| clause 3 unmatchable, empty value | drop each; fault only known prefixes | brace glob test; `path:` and `foo:` empty-value tests |
| owning registry | read the view's `.sdlc/features/`; compare without the fold | root-only unit test |
| clause 3 exemption | exempt nothing; exempt `proposed` too | superseded-with-dead-path pass test; proposed dead-path fail test |
| clause 4 no successor | drop; let a `proposed` declarer count | two successor tests |
| clause 4 missing id, self, other kind | drop each | three tests |
| clause 4 target not superseded | drop; apply to `proposed` declarers | accepted-declarer test; proposed-draft pass test |
| `everything`, `contract:`, bare name | judge them | `applies_to: kafka` pass test and siblings |
| cannot tell | return "none" | exit-2 test |
| node per file | build nodes from parsed records only | node-count test |
| hidden parser | skip the clause-1 comparison | hidden-file test |
| status listing | print after the store early return; cap the list | status tests |
| supersedes edge: target status | always emit; never omit status | build-validate and hostile tests |
| supersedes edge: same kind | drop it; let the other kind win a shared stem | cross-kind test |
| supersedes edge: self, proposed declarer | drop each | self-`supersedes` marker assertion; proposed-only successor marker assertion |
| `no_successor` marker | never set it | hostile and cross-kind tests |
| misnamed id | build it from `record()`'s id; drop `file/`; drop the escape | twin test; twin test; control-character test |
| edges to existing nodes | emit for every tracked match | symlink and submodule edge test |
| cannot tell in build, status | stop catching it | build-and-status cannot-tell test |
| sysgraph exemption | remove it; exempt every node | T1, existing required-attribute tests |
| gate touched filter | block all faults; block no touched fault | rename and unrelated tests; refused test |
| gate new clause 4 | warn on every untouched fault; block every clause 4 | removed-line and deleted-successor tests; unrelated test |
| gate cannot tell | always warn; always refuse | cannot-tell test, both halves |
| gate no-records shortcut | drop it | no-run-call test |
| gate placement | move after the push | `ls-remote` assertion |

## Scale and recovery
Cost is records x `applies_to` items x tracked files, about 2 million `fnmatch` calls for 100 records of 3 items here
(estimate until T7 measures it); 10x in both dimensions is 100x that, the named ceiling. Edges grow with matched files and
stay under `build`'s memory check. The gate's base read adds one `ls-tree` and one `cat-file` per record folder, linear
in records, and only in the case of step 3. Nothing is stored, so recovery is running the command again.

## Reuse
- RU-1: `record()` stays the parser; `link_report` builds on it and `_applies_to`'s list reading serves `supersedes` too.
- RU-2: `record_folders` locates both folders, URL note included.
- RU-3: `_path_matches`, `_path_glob`, `_unmatchable` decide clause 3 and the edges.
- RU-4: `_check_record_folder`'s listing becomes `record_entries`, shared by lint and `link_report`.
- RU-5: `sysgraph._check_supersession` is left as the fragment backstop; T4 runs `validate` on every supersession fixture.
- RU-6: the diff and path unquoting in `_adr_record_refusal` become one helper used by both gates.
- RU-7: `Graph._edge` and `fragment` assemble the decision edges; the facts store is not used.
- RU-8: `status` gains the decision lines; `_scan` supplies the file list.
- Also: `feature_registry.read(registry_dir(sdlc_dir))` (`feature_registry.py:626`, `:245`) and its `unit_key` fold
  answer `feature:`; no second reader of `.sdlc/features/` is written. `decisions._read_folder` reads the merge-base
  records for the gate.

## Test map
- AC-1: `tests/test_decision_links.py`
- AC-2: `tests/test_decision_links.py`
- AC-3: `tests/test_decision_link_gate.py`
- AC-4: `tests/test_decision_links.py`
- AC-5: `tests/test_decision_links.py`

## Tests
- `tests/test_decision_links.py`
- `tests/test_decision_link_gate.py`
- `tests/test_sysgraph.py::test_incomplete_node_may_omit_required_attributes`
- `tests/test_architecture_doc.py::test_lint_refuses_a_bad_supersedes_value`

## Risks
- A `path:` record drafted before its code exists is refused at `pr` (choice 9).
- A `feature:` unit later removed from the registry, or an unreadable registry shard, reads as gone.
- The owning checkout's `.sdlc/features/` may itself be behind the default branch, so a new unit can read as missing
  until it is pulled; the same commit can then check differently on two machines.
- Hand-opened pull requests, where records are usually accepted, are not checked.
- `sdlc:in-progress` #2484 may touch `decisions.py`; not fetched.

## Done when
Every AC maps to a passing test, every control row has been seen red, the selectors in T7 pass and `loop.py verify` is green.
