# Plan: #1981, sysgraph 1.1 (decision, goal and file nodes)

**Lane**: medium. **Base**: 9df626e. **Worktree**: `.sdlc/work/1981` (branch `sdlc/1981`); all paths below are in it.
**Scope**: `.sdlc/acceptance/1981.md`. Research `.sdlc/research/1981.md`; its D-1 to D-10 are accepted.

## Files
- `skills/sigma-kg/schema/sysgraph.v1.json` (modify): the vocabulary, as data.
- `skills/sigma-kg/scripts/sysgraph.py` (modify): the rules that read it. Stays one module, stdlib only (imports unchanged).
- `tests/test_sysgraph.py` (modify): new tests and the new pins.
- `tests/fixtures/sysgraph/valid-1.1.json` (create): one valid 1.1 fragment. The two 1.0 fixtures are not touched.
- `docs/system-graph.md` (modify): the contract page.
- `CHANGELOG.md` (modify): one "Unreleased" entry.

`tools/test_deps.json` is generated and is not hand-edited. No producer or consumer is added.

## Design

### Schema (`sysgraph.v1.json`)
- `sysgraph_version` "1.1". `node_types` + `PDR`, `GoalDecision`, `Goal`, `File`.
- `edge_types` + `supersedes`, `decided_in`, `planned`, `changed`, `reused`, `part_of`, `blocked_by`, `imports`, `contains`, `tested_by`.
- `evidence.fields` + `blob`; `evidence.anchor` text "commit OR blob OR (url AND version)".
- `evidence.sources.doc`: `{"requires": ["file","line"], "premise_eligible": true, "url_anchor": false, "intent_only": true}`.
- `intent_edges`: `governs`, `supersedes`, `decided_in`, `planned`.
- `superseding`: `ADR`, `PDR`, `GoalDecision`.
- `endpoints` (only the ten new edge types; `governs` and `calls` have none):

| edge | from | to |
| --- | --- | --- |
| `supersedes` (`same_type: true`) | ADR, PDR, GoalDecision | ADR, PDR, GoalDecision |
| `decided_in` | GoalDecision | Goal |
| `planned` | Goal | File |
| `changed` | Goal | File |
| `reused` | Goal | Function, File |
| `part_of` | Goal | Goal, Feature |
| `blocked_by` | Goal | Goal, Feature |
| `imports` | File, Function | File, Function |
| `contains` | File, Function | Function |
| `tested_by` | File, Function | File, Function |

- `attributes`: per node type, `name: {"kind": ..., "required": bool, "values": [...]}`; `limits.text` 2000, `limits.list` 20.
  - `ADR`, all optional: `status` (enum `proposed`, `accepted`, `superseded`, `deprecated`), `date` (date), `statement`, `must_not`, `revisit_when` (text), `rejected_options` (texts).
  - `PDR`: the same six; `status`, `statement`, `must_not` required.
  - `GoalDecision`: `how` (enum `autonomous`, `human`, `imported`; required), optional `status`, `date`, `choice`, `reason`.
  - `Goal`: optional `state` (enum `open`, `closed`). `File`: none.
  - Kinds: `text` = string of 1 to 2,000 characters; `texts` = list of 0 to 20 such strings; `enum` = a listed string; `date` = `YYYY-MM-DD` by shape (no calendar check).

### Validator (`sysgraph.py`)
1. **Attributes** (`_check_attributes`, node loop): when `type` is a known string with an entry in `attributes`. A required key absent is a finding; a present key (explicit `null` included) is checked. One finding per attribute, `nodes[i]: "field": ...`, value echoed only through `_echo` (80 characters, control characters replaced). Use `fullmatch` for `date` and `blob` (`$` accepts a trailing newline).
2. **Endpoints** (edge loop): when the edge type has a set and both ids pass `_id_problem`, compare the id prefixes, so dangling ends are checked. One finding per edge: `edges[i] (...): endpoints: <etype> cannot join <FromType> -> <ToType> (from: ...; to: ...[; same type])`.
3. **`superseded` and `supersedes`**: linear, no nested scan. The node loop records `decisions[nid] = (i, node)` (first of a duplicate id) for ids with no problem whose prefix equals `type` and is in `superseding`. The edge loop, for `supersedes` with two good ids: `incoming.add(dst)` always; `required[dst] = i` (first edge) only when the endpoint check passed. One pass over `decisions` afterwards: `status == "superseded"` and `nid not in incoming` is a finding; `nid in required` and status not `superseded` is a finding (absent status fails), except when a present status is outside the enum (the attribute finding already names it). Findings name the node index and id. A target outside the fragment is unchecked; self-loops and cycles are not checked. Cost O(nodes + edges).
4. **Anchor** (`sysgraph.py:201-228`): `blob` must be 40 or 64 lowercase hex. A present `blob` makes `file` required ("required with blob" unless the source already requires `file`, so one finding, not two). Anchor is `commit_ok or blob_ok or (url_ok and ver_ok and source.url_anchor, default true)`. The anchor finding is suppressed when `commit` **or `blob`** is present (that field has its own finding, or `file` does), so one fault does not print twice. `doc` refuses `url`+`version` as its anchor with a message saying so; extra `url`/`version` beside a good hash stay allowed.
5. **`premise_eligible`**: skip an entry whose source has `intent_only` when `edge.get("type")` is not in `schema["intent_edges"]`. A missing or non-string type is not an intent edge.

No change to `version_warning`, the CLI, exit codes or the 100-finding cap.

### Compatibility: what a 1.0 fragment newly gets refused for
The two 1.0 fixtures pass unchanged. A 1.0 fragment that passed before can now fail only when:
- an `ADR` node carries a key named `status`, `date`, `statement`, `must_not`, `revisit_when` or `rejected_options` that breaks its rule (for example `status: "Accepted"` or `rejected_options: "x"`);
- an `ADR` node carries `status: "superseded"` (1.0 has no `supersedes` edge);
- an evidence entry carries an extra key `blob` that is malformed, or has no `file` beside it.

Attribute and evidence checks are not gated on the declared minor (D-3); no producer of fragments exists (research Q-1). The doc and CHANGELOG state these three cases. A 1.0 reader refuses the new types, the `doc` source and a `blob`-only anchor.

## Tasks
Each task: write its tests, run, see them red, make the change, run green. No commit step.

**Task 1: vocabulary and endpoints** (AC-1, AC-3). Add `valid-1.1.json` (every new node type; a superseded/current pair for each of the three decision types; each new edge type; one `governs` with `doc`; one entry anchored by `blob`) and the tests. The expected endpoint table is a literal in the test, so a narrowed or widened schema set fails. Negatives **append** an edge to the valid fragment (never retarget an existing `supersedes`), one finding each: wrong `from` and wrong `to` for all ten types, mixed-type `supersedes`, a swapped `decided_in`, dangling ids. The widening test first asserts the finding on the real tree (so base is an assertion red), then copies script and schema into `tmp_path`, widens one side (or drops `same_type`) to every node type and asserts exit 0: 21 cases. Then the schema changes and validator item 2.
Done: `python3 -m pytest -q tests/test_sysgraph.py` green.

**Task 2: attributes and supersession** (AC-2, AC-4 part). Tests: each rule broken alone (required absent; `null`; empty; 2,001 characters; 21 options; non-list; non-string or empty option; bad enum; `2026-1-1`, date with trailing newline); boundaries accepted (1, 2,000, 20, 0 options); echo (500 characters not printed past 80; a newline cannot forge a `valid:` line). Each direction of the consistency rule alone for ADR, PDR and GoalDecision; absent status on a targeted ADR; target outside the fragment valid; invalid status gives one finding; wrong-endpoint edge into a superseded node gives one finding, and into an accepted node gives one finding; the 1.0 compatibility cases above.
Done: same command green.

**Task 3: `doc`, `blob`, trust** (AC-4, AC-5). Tests: `blob` 40 and 64 accepted; 39, 41, 63, 65, uppercase, trailing newline, non-string refused (with and without a good `commit`); `blob` without `file`; `doc` without `file`, without `line`, with `url`+`version` only, with a path escape; a url with userinfo still refused; anchor faults give one finding. Premise: `human`+`doc` on `calls` true; `doc` alone true on each of the four intent edges, false on `calls`, `reused`, missing type and non-string type; non-list evidence false; `static` on `calls` still true.
Done: same command green.

**Task 4: docs and CHANGELOG** (AC-6). `docs/system-graph.md`: 15 node and 21 edge types; a per-type attribute table; an endpoint table with one row per new edge; replace the "no endpoint type matrix" sentence (only the ten 1.1 edge types are checked); the consistency rule and its limits; `doc` and `blob` with the anchor rule; id conventions `ADR:<repo>/<YYYY-MM-DD-slug>`, `PDR:<repo>/<YYYY-MM-DD-slug>`, `GoalDecision:<repo>/<store id>`, `Goal:<repo>#<issue or local goal id>`, `File:<repo>/<path>` (conventions, not enforced); intent edges and the trust rule; Versions (the three newly refused cases, what a 1.0 reader refuses); shape example to "1.1". Do not cite `.sdlc/` files (public tree). `test_docs_name_every_type_and_field` also covers attribute names, enum values and `blob`. CHANGELOG "Unreleased": one entry with the new types, checks, the three refusals and "no producer yet".
Done: `test_docs_state_v11_rules` green.

**Task 5: controls and verify** (AC-7).
a. Run `python3 skills/sigma-kg/scripts/sysgraph.py validate <file>` on broken copies of `valid-1.1.json` written to the scratchpad (each clause above), keep the exit codes and finding lines as evidence.
b. Code and data mutants, one at a time in a scratch copy of `skills/`, `docs/system-graph.md` and `tests/fixtures/sysgraph/`, run with `SYSGRAPH_TREE=<copy> python3 -m pytest -q tests/test_sysgraph.py`; each must go red; a survivor means a missing test. Never committed.
   - endpoints: check removed; `from` ignored; `to` ignored; `same_type` ignored; dangling ends skipped.
   - supersession: each direction removed; absent status accepted; invalid-status exception removed; `incoming` only for endpoint-valid edges; `required` for invalid edges too; each of the three types dropped from `superseding`.
   - attributes: `required` ignored; `null` treated as absent; lower bound, upper bound, list bound, list-type, item and enum checks removed one by one; `date` `fullmatch` weakened to `match`.
   - evidence: uppercase allowed; 64 dropped; `blob` regex to `match`; `blob` no longer needs `file`; `blob` not an anchor; `"blob" not in entry` removed; `url_anchor` ignored; `file` and `line` dropped from `doc.requires` separately.
   - trust: intent rule removed; rule applied to every source; `calls` added to `intent_edges`; each of the four removed.
c. Run `tests/test_sysgraph.py`, then every test that reads the changed files (research Q-2; includes the `docs/system-graph.md` readers), then the repository's verify. Nothing skipped, disabled or quarantined.
d. Measure on this container: base and new script, 10,000 and 100,000 edges, plus one decision-heavy fragment (as many decision nodes as `supersedes` edges) at both sizes, three runs each, wall time and peak memory. Add one dated sentence to the doc's Measurements; the existing table is labelled as measured on 1.0. 1,000,000 edges is not re-measured, and the doc says so.

### Red on base
Every one must fail on base by assertion (read schema keys with `.get` and assert, so base does not raise `KeyError`); parametrized cases are chosen so none is green on base. `test_schema_file_loads_and_matches_vocabulary_counts` pins the exact 15 and 21 names (so no Requirement or quality type) and "1.1"; `test_version_verb` expects "1.1".

## Tests
- `tests/test_sysgraph.py::test_schema_file_loads_and_matches_vocabulary_counts`
- `tests/test_sysgraph.py::test_version_verb`
- `tests/test_sysgraph.py::test_v11_fixture_valid`
- `tests/test_sysgraph.py::test_every_allowed_endpoint_pair_accepted`
- `tests/test_sysgraph.py::test_endpoint_sets_refuse`
- `tests/test_sysgraph.py::test_widening_an_endpoint_set_silences_its_fixture`
- `tests/test_sysgraph.py::test_superseded_disagreement_names_node`
- `tests/test_sysgraph.py::test_superseded_scope_and_single_finding`
- `tests/test_sysgraph.py::test_attribute_rules`
- `tests/test_sysgraph.py::test_attribute_boundaries_accepted`
- `tests/test_sysgraph.py::test_doc_and_blob_rules`
- `tests/test_sysgraph.py::test_anchor_fault_is_one_finding`
- `tests/test_sysgraph.py::test_premise_eligible_intent_rule`
- `tests/test_sysgraph.py::test_1_0_fragment_extra_keys_newly_checked`
- `tests/test_sysgraph.py::test_docs_state_v11_rules`

## Reuse
- RU-1: Task 1, new node and edge types appended to the schema's lists; the reader already reads them.
- RU-2: Task 3, `_check_entry` extended for `doc` and `blob`.
- RU-3: Tasks 1 and 2, `_validate` node and edge loops extended with `_Findings`, `_id_problem` and `_echo`.
- RU-4: Task 3, `premise_eligible` and `_SCHEMA_CACHE` extended.
- RU-5: all tasks, `run`, `check`, `put`, `one_finding`, `SYSGRAPH_TREE` and `documented_gesture` reused.

## Test map
- AC-1: `tests/test_sysgraph.py::test_v11_fixture_valid`
- AC-2: `tests/test_sysgraph.py::test_superseded_disagreement_names_node`
- AC-3: `tests/test_sysgraph.py::test_endpoint_sets_refuse`
- AC-4: `tests/test_sysgraph.py::test_doc_and_blob_rules`
- AC-5: `tests/test_sysgraph.py::test_premise_eligible_intent_rule`
- AC-6: `tests/test_sysgraph.py::test_docs_state_v11_rules`
- AC-7: `tests/test_sysgraph.py::test_widening_an_endpoint_set_silences_its_fixture`

## Definition of done
All seven acceptance lines, proven by the test map; Task 5 a to d recorded; `/sigma-contract-check` at Review (published format).

## Risks
- The format ships before any producer; a later minor may need to loosen it.
- `valid-1.1.json` is absent from `tools/test_deps.json` until the map is re-recorded, so a change to the fixture alone may not select the test.
- Not verified: run from an installed plugin; hosts other than this container.
