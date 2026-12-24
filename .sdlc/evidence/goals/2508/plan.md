# Plan: #2508 sysgraph 1.2, requirement and quality nodes

Inputs: `.sdlc/research/2508.md` (lane medium, risk contract, R-1..R-7), `.sdlc/acceptance/2508.md` (AC-1..AC-3),
issue #1981 body (proposals 1, 3, 6, 7, as cut by its 2026-12-22 amendment). Worktree `.sdlc/work/2508`, base f276b17
(`tests/test_sysgraph.py` 215 passed there, per the dossier). `decisions.py brief`: no decision records exist.

## Scope
In: node types `Requirement`, `QualityAttribute`, `QualityScenario`; edge types `addresses`, `constrains`, `refines`;
their attributes and endpoint sets; the slug list; the three new intent edges; version 1.2; docs; CHANGELOG.
Out: `Constraint`, `Risk`, `threatens`, `mitigated_by`, any producer or consumer, checks on 1.0 edge types, EARS
re-checking, any change to `premise_eligible`, `superseding` or the version-warning code.

Adopted from the dossier: R-1 `addresses` is from `ADR` only (not `PDR` or `GoalDecision`). R-2 `constrains` targets
`Service`, `Endpoint`, `Datastore`, `Topic` only. R-3 the slug rule is checked on node ids, and on `refines` targets
that are absent from the fragment; one fault, one finding.

## Rules (the whole behaviour)
1. Schema `sysgraph.v1.json`: `sysgraph_version` "1.2"; append the three node types and three edge types at the end of
   their lists; append the three edges to `intent_edges`.
2. Endpoints: `addresses` `{"from": ["ADR"], "to": ["QualityScenario", "Requirement"]}`; `constrains`
   `{"from": ["QualityScenario"], "to": ["Service", "Endpoint", "Datastore", "Topic"]}`; `refines`
   `{"from": ["QualityScenario"], "to": ["QualityAttribute"]}`. No `same_type`. The existing loop enforces them.
3. Attributes: `Requirement.statement` text, required. `QualityScenario.source|stimulus|environment|response` text,
   optional; `response_measure` kind `measure`, required. `QualityAttribute` has none.
4. Kind `measure` in `_attribute_problem`: a text of 1..2000 characters that has an ASCII digit anywhere
   (`[0-9]`, searched) or starts with `^test:\s*\S` (matched). Mirrors `goal_design.py` `_measure_ok`. Finding:
   `must be a string of 1 to 2000 characters holding a digit or a test:<name> pointer`.
5. New schema key `quality_attributes`: the 11 ids of `goal_design.py nfr-bank`, in its order. `sysgraph.py` reads the
   key; it does not import `goal_design` (stdlib allowlist).
6. Slug rule, a small helper used twice in `_validate`:
   - node loop: only when the id is well formed, `ntype == "QualityAttribute"` and the id prefix equals it (a type
     mismatch already has its own finding);
   - edge loop: only when `etype == "refines"`, `to` is well formed, its prefix is `QualityAttribute` (another type
     already has an endpoint finding) and it is not in `ids`.
   Finding names node or edge and field `"id"` / `"to"`, lists the slugs, echoes the value through `_echo`.
   Dangling `QualityAttribute` ends of other edge types are not judged (documented).
7. Compatibility: no existing type gains a rule, so a fragment valid under 1.1 stays valid. A 1.1 reader warns on "1.2"
   and refuses the new node and edge types.

Cost: one regex search over at most 2,000 characters per scenario and one 11-item membership test per
`QualityAttribute` node or dangling `refines` edge, so still linear in nodes plus edges. Not measured.

## Files
- `tests/fixtures/sysgraph/valid-1.2.json` (new): a positive fixture using every new type and attribute.
- `tests/test_sysgraph.py`: new tests, 1.2 expectation tables beside the 1.1 ones, updated version and list pins.
- `skills/sigma-kg/schema/sysgraph.v1.json`: data for rules 1, 2, 3, 5.
- `skills/sigma-kg/scripts/sysgraph.py`: rules 4 and 6 only.
- `docs/system-graph.md`: the contract page.
- `CHANGELOG.md`: one new "Unreleased" bullet; the #1981 bullet stays.
Unchanged, byte for byte: `valid.json`, `valid-1.1.json`, `no-evidence.json`.

## Tasks
Test command: `python3 -m pytest tests/test_sysgraph.py`. No step commits.

### Task 1: tests and fixture first
1. Write `valid-1.2.json` (`"sysgraph_version": "1.2"`, no dangling ends): an `ADR`; a `Requirement`
   (`Requirement:billing#12/FR-1`, `statement`); `QualityAttribute:reliability` and `QualityAttribute:performance_efficiency`;
   scenario A with all five attributes and a digit measure; scenario B with only `response_measure`
   `test:test_retry_recovers`; `Service`, `Endpoint`, `Datastore`, `Topic`, `Feature`, `Function`. Edges: `addresses`
   (to a scenario and to the requirement, one with only `doc` evidence), `constrains` to all four target types, `refines`
   from both scenarios, `governs`, `realised_by`, `enforced_in`. The fixture lands before the red run so failures are
   assertions, not `FileNotFoundError`.
2. In the test file add beside the 1.1 tables: `NEW_NODE_TYPES_1_2`, `NEW_EDGE_TYPES_1_2`, `ENDPOINTS_1_2`,
   `ATTRIBUTES_1_2` (with `_attr("measure", True)`), `SLUGS`, `valid12()`. Do not add to `ENDPOINTS`, so the existing
   `ENDPOINT_CASES` and `WIDENINGS` stay as they are.
3. Update existing expectations: version "1.2" (`test_version_verb`,
   `test_schema_file_loads_and_matches_vocabulary_counts`, the doc needle `"sysgraph_version": "1.2"`), list
   concatenations, `INTENT_EDGES` (+3), `others` in `test_premise_eligible_intent_rule`,
   `test_every_allowed_endpoint_pair_accepted` over `{**ENDPOINTS, **ENDPOINTS_1_2}` (use
   `QualityAttribute:security` for a `QualityAttribute` end), the attribute-table comparison and the intent-edge
   sentence in `test_docs_state_v11_rules`.
4. Write the new tests (below). Negative ones are derived from `valid12()`, assert exactly one finding, and use
   `one_finding_both_ways` so the documented `sysgraph.py validate <file>` gesture is what goes red. Read schema keys
   with `.get` so base fails by assertion.
   - `test_v12_fixture_valid`: exit 0, node and edge counts, 0 dangling, empty stderr (no newer-minor warning), every
     new type present.
   - `test_schema_declares_1_2_vocabulary`: version, lists, `intent_edges`, `endpoints`, `attributes`.
   - `test_previous_fixtures_validate_unchanged_under_1_2` (pin): `valid.json` and `valid-1.1.json` exit 0 with empty
     stderr, `no-evidence.json` exit 1 with its one finding.
   - `test_v12_attribute_rules` (parametrized): `statement` absent, empty, 2001, non-string; `response_measure` absent;
     each optional scenario field empty. Each names node and field.
   - `test_response_measure_refused`: `fast`, `test:`, `test:   `, `see test:x`, a non-ASCII digit (U+0663), a number
     `5`, `""`, 2001 characters of `1`.
   - `test_response_measure_accepted`: `p95 under 300 ms`, `test:x`, `test: x`, `1` * 2000; separate fragments or nodes.
   - `test_quality_slugs_equal_nfr_bank`: schema `quality_attributes` equals `nfr_bank()` ids, loading
     `goal_design.py` by path from `REPO` (not `TREE`).
   - `test_unknown_quality_attribute_slug_refused`: an added node `QualityAttribute:speed`, then a 500-character slug
     with a bounded echo.
   - `test_dangling_refines_target_slug`: absent `QualityAttribute:speed` is one `"to"` finding; absent
     `QualityAttribute:security` is valid and counted dangling.
   - `test_slug_check_scope`: in-fragment bad node plus a `refines` edge to it gives one finding; a `Team` node with id
     `QualityAttribute:speed`, and separately a `QualityAttribute` node with id `Team:speed`, give only the mismatch
     finding; a `QualityAttribute` node with id `5` and a `refines` edge with `to` `5` each give one finding and no
     traceback; `refines` to an absent `Team:x` gives only the endpoint
     finding; `governs` to an absent `QualityAttribute:speed` is valid.
   - `test_v12_endpoint_refused` (parametrized over the 6 sides): wrong from `PDR` (addresses), `Requirement`
     (constrains, refines); wrong to `Goal` (addresses), `Function` (constrains), `Team` (refines). Names both types.
     Add `GoalDecision` and `File` as extra from/to cases for R-1 and R-2.
   - `test_v12_widened_endpoint_silences` (parametrized, 6 sides): same scratch-tree widening as the 1.1 test.
   - `test_doc_evidence_counts_on_1_2_intent_edges` (parametrized over the 3): `premise_eligible` is True with only
     `doc` evidence. No CLI gesture exists for this function.
   - `test_docs_state_v12_rules`: endpoint and attribute rows, the 11 slugs, the three id conventions,
     `addresses`/`constrains`/`refines`, "a 1.1 reader", the intended uses of `realised_by`, `enforced_in`, `governs`.
5. Run the file. Expected: the new tests red by assertion except the pin; record the failing ids.

### Task 2: schema and validator
6. Edit the schema (rules 1, 2, 3, 5). Run; the slug, measure and docs tests stay red.
7. Edit `sysgraph.py`: `_DIGIT_RE`, `_TEST_MEASURE_RE`, the `measure` branch (rule 4), the slug helper and its two
   call sites (rule 6). Run; only docs tests red.

### Task 3: docs and changelog
8. `docs/system-graph.md`: intro sentence; example `"sysgraph_version": "1.2"`; node list; id conventions
   (`Requirement:<repo>#<issue>/FR-<n>`, `QualityScenario:<repo>#<issue>/<slug>`, `QualityAttribute:<slug>`) with the
   11 slugs and the dangling-target scope; attribute rows and the measure rule; edge list; "ten edge types" becomes the
   thirteen added after 1.0; three endpoint rows; intended uses of `realised_by` (Requirement to Feature, Endpoint,
   Function), `enforced_in` (QualityScenario to Function) and `governs` (no endpoint check); trust rule list; Versions
   (a 1.1 reader warns and refuses the new types; no 1.1-valid fragment is newly refused); Measurements: the 1.2
   checks are unmeasured; no producer exists.
9. `CHANGELOG.md`: bullet under Unreleased saying the same compatibility facts and that nothing produces these nodes.
10. Run `tests/test_sysgraph.py` and `tests/test_committed_test_deps_2404.py`; if the latter asks for it, regenerate
    with `tools/test_deps.py` as it says. Run the mutation list, restore, run again.

## Mutation list (AC-3)
Method: copy `skills/sigma-kg/`, `docs/system-graph.md` and `tests/fixtures/sysgraph/` into a scratch tree, apply ONE
mutant there, run `SYSGRAPH_TREE=<scratch> python3 -m pytest tests/test_sysgraph.py`, and for every CLI-visible mutant
also run `python3 skills/sigma-kg/scripts/sysgraph.py validate <broken fragment>` from the scratch tree and see the
wrong result. Discard the copy; the worktree is never mutated. Record each red test id.

| id | mutant | test that must go red |
|---|---|---|
| M1 | version back to "1.1" | `test_v12_fixture_valid` (warning) |
| M2a-c | drop one new node type | `test_v12_fixture_valid` |
| M3a-c | drop one new edge type | `test_v12_fixture_valid` |
| M4a-c | drop `addresses` / `constrains` / `refines` from `intent_edges` | `test_doc_evidence_counts_on_1_2_intent_edges` |
| M5a-f | widen one endpoint side to all node types (6) | `test_v12_endpoint_refused` for that side |
| M6a-f | narrow: drop each `to` member (`QualityScenario`, `Requirement`, `Service`, `Endpoint`, `Datastore`, `Topic`) | `test_v12_fixture_valid` |
| M7a-b | `statement` / `response_measure` not required | `test_v12_attribute_rules` |
| M8a-d | each optional scenario field made required | `test_v12_fixture_valid` (scenario B) |
| M8e | remove an optional field's rule | `test_v12_attribute_rules` |
| M9 | `response_measure` kind `text` | `test_response_measure_refused` (`fast`) |
| M10 | remove the digit branch | `test_response_measure_accepted` |
| M11 | remove the `test:` branch | `test_response_measure_accepted` |
| M12 | regex `^test:` (drop `\s*\S`) | `test_response_measure_refused` (`test:`) |
| M13 | `.search` for the pointer, unanchored (drop `^` too) | `test_response_measure_refused` (`see test:x`) |
| M14 | digit class `\d` | `test_response_measure_refused` (U+0663) |
| M15 | remove `is_text` from the measure branch | `test_response_measure_refused` (2001 ones) |
| M16a-b | remove one slug / add one slug | `test_quality_slugs_equal_nfr_bank` |
| M17 | remove the node-id slug call | `test_unknown_quality_attribute_slug_refused` |
| M18 | remove the dangling-target slug call | `test_dangling_refines_target_slug` |
| M19a | node check: drop the `ntype == "QualityAttribute"` conjunct | `test_slug_check_scope` (`Team` node) |
| M19b | node check: drop the prefix-equals-type conjunct | `test_slug_check_scope` (`Team:speed` id) |
| M19c | node check: drop the well-formed-id conjunct | `test_slug_check_scope` (id `5`) |
| M20 | drop `etype == "refines"` | `test_slug_check_scope` (`governs` case) |
| M21 | drop the `QualityAttribute` prefix guard on the target | `test_slug_check_scope` (`Team:x` case) |
| M21b | drop the `to` well-formed conjunct | `test_slug_check_scope` (`to` `5`) |
| M22 | drop `not in ids` | `test_slug_check_scope` (one-finding case) |
| M23 | echo the slug value without `_echo` | `test_unknown_quality_attribute_slug_refused` |

A mutant that stays green is a test gap: strengthen the test, watch it red, then continue.

## Done when
- AC-1: schema 1.2 declares the three node and edge types with #1981's attributes and endpoints.
  `python3 skills/sigma-kg/scripts/sysgraph.py validate tests/fixtures/sysgraph/valid-1.2.json` exits 0 with no
  warning; `sysgraph.py version` prints 1.2.
- AC-2: `git diff --exit-code f276b17 -- tests/fixtures/sysgraph/valid.json tests/fixtures/sysgraph/valid-1.1.json
  tests/fixtures/sysgraph/no-evidence.json` is empty and the pin test passes.
- AC-3: every mutation row was seen red and restored; results recorded for Review.
- `python3 -m pytest tests/test_sysgraph.py` passes; docs and CHANGELOG updated. Review runs `/sigma-contract-check`.

## Known limits
No producer exists, so the shapes are untested on real data. The test-held slug copy drifts only in CI. Timings with
the 1.2 checks and an installed-plugin run in a real host are unmeasured.

## Tests
- `tests/test_sysgraph.py::test_v12_fixture_valid`
- `tests/test_sysgraph.py::test_schema_declares_1_2_vocabulary`
- `tests/test_sysgraph.py::test_previous_fixtures_validate_unchanged_under_1_2` pin: AC-2 holds on the base already
- `tests/test_sysgraph.py::test_v12_attribute_rules`
- `tests/test_sysgraph.py::test_response_measure_refused`
- `tests/test_sysgraph.py::test_response_measure_accepted`
- `tests/test_sysgraph.py::test_quality_slugs_equal_nfr_bank`
- `tests/test_sysgraph.py::test_unknown_quality_attribute_slug_refused`
- `tests/test_sysgraph.py::test_dangling_refines_target_slug`
- `tests/test_sysgraph.py::test_slug_check_scope`
- `tests/test_sysgraph.py::test_v12_endpoint_refused`
- `tests/test_sysgraph.py::test_v12_widened_endpoint_silences`
- `tests/test_sysgraph.py::test_doc_evidence_counts_on_1_2_intent_edges`
- `tests/test_sysgraph.py::test_docs_state_v12_rules`

## Test map
- AC-1: `tests/test_sysgraph.py::test_v12_fixture_valid`, `tests/test_sysgraph.py::test_schema_declares_1_2_vocabulary`, `tests/test_sysgraph.py::test_docs_state_v12_rules`
- AC-2: `tests/test_sysgraph.py::test_previous_fixtures_validate_unchanged_under_1_2`
- AC-3: `tests/test_sysgraph.py::test_v12_attribute_rules`, `tests/test_sysgraph.py::test_response_measure_refused`, `tests/test_sysgraph.py::test_response_measure_accepted`, `tests/test_sysgraph.py::test_quality_slugs_equal_nfr_bank`, `tests/test_sysgraph.py::test_unknown_quality_attribute_slug_refused`, `tests/test_sysgraph.py::test_dangling_refines_target_slug`, `tests/test_sysgraph.py::test_slug_check_scope`, `tests/test_sysgraph.py::test_v12_endpoint_refused`, `tests/test_sysgraph.py::test_v12_widened_endpoint_silences`, `tests/test_sysgraph.py::test_doc_evidence_counts_on_1_2_intent_edges`
