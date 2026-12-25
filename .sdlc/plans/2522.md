# Plan: #2522 record the per-phase token split

Code is in the goal worktree (`.sdlc/work/2522`). All paths below are relative to it.

## Design

The `phase_cost` row gains six string fields: `uncached_input`, `cache_read`, `cache_write_5m`,
`cache_write_1h`, `first_turn_context`, `turns`. Output is the existing `tokens_out`; the observed
model is the existing `model`. Every one of these, plus `tokens_in`, is always present on the row, as
a number or the string `unavailable` (the log drops `None` and `""`).

Definitions:

- turn: one deduplicated `message.id` (Claude) or one request row (Codex).
- first-turn context: uncached input + cache read + 5m write + 1h write of the first counted turn.
- A counter missing in any counted turn makes that total `unavailable`, never a partial sum or 0.
  `first_turn_context` depends only on the first turn's four counters. A reported 0 stays `0`.
- The flat `cache_creation_input_tokens` key is never read or added.
- Codex: uncached = input - cached and cache read = cached, only if every request reported cached.
  5m and 1h are `unavailable`. First-turn context is the first request's `input_tokens`. If
  `find_codex_token_totals` reports `unreadable > 0`, every Codex value is `unavailable`.

Decision on the existing `tokens_in` / `tokens_out` zeros: in the `phase_cost` row only, they become
`unavailable` when the counter is missing in any counted turn or the host is unavailable. Today they
hold `"0"` or a partial sum, or are omitted on unmeasured rows. Consequences:

- `actionlog.cost_records` (the `cost` verb, `goal_cost.py`) reads `tokens` and `cost_usd`, not
  these two. `tokens` keeps its meaning (sum of the readable counts, a lower bound), is omitted when
  it would be 0 only because counters are missing, and is never `unavailable`. Such a row drops from
  rank 1 to rank 0 there and shows as having no token count.
- `log.py` displays `model`, which now reads `unavailable` when none was observed.
- Ledger `phase`/`spend` events, the Block B line, budgets and `price_transcript`'s existing keys do
  not change. They still read a missing counter as 0; that is outside this goal.
- The markerless `attempt` key keeps using the result's `tokens_in`/`tokens_out`.
- Rows written before this change are not rewritten.

Cost: computed in the existing single pass over the transcript, with no second read. Linear in turns,
and the Codex split is linear in the rows already held in memory. At most seven short fields are
added per row, one row per phase end. No new process, network call or config key.

`action_log.enabled: false` still writes no row (existing opt-out, documented). AC-3 concerns the
journal.

## Files

- `skills/sigma-loop/scripts/phase_report.py`: `price_transcript`, `collect_phase_usage`, `_write_phase_cost`.
- `skills/sigma-loop/scripts/actionlog.py`: the `phase_cost` field allow-list.
- `tests/test_phase_report.py`, `tests/test_actionlog.py`.
- `docs/action-log-and-ledger.md`, `CHANGELOG.md`.

## Tasks

### Task 1: allow-list

1. Write the failing test `test_phase_cost_allow_list_keeps_the_split_fields` in
   `tests/test_actionlog.py`: append a `phase_cost` row with the six new fields, read it back, and
   assert each literal value.
2. Run it and see it red (unknown field).
3. Add the six names to `"phase_cost"` in `actionlog.py`.
4. Run it green. This lands before Task 3, because an unlisted field makes `safe_append` drop the
   whole row.

### Task 2: Claude split

1. Write the failing test `test_phase_cost_row_matches_a_hand_count_of_a_claude_transcript`, driven
   through the documented `start` / `end` CLI gesture, parametrized over subagent (`--agent-id`) and
   inline. Fixture with explicit ids (not `_assistant_line`'s fresh id per call):

   | id | input | read | 5m | 1h | output | flat key |
   |----|-------|------|----|----|--------|----------|
   | m1 (first line) | 100 | 1000 | 200 | 30 | 5 | 230 |
   | m1 (second line) | 100 | 1000 | 200 | 30 | 50 | 230 |
   | m2 | 7 | 1300 | 40 | 0 | 60 | 40 |
   | m3 | 3 | 1340 | 0 | 500 | 11 | 500 |

   Add one `<synthetic>` line and one garbage line. The inline case also has an earlier turn
   (ts in 2000; fixture turns in 2099) that must be excluded. Literal expectations: uncached 110,
   read 3640, 5m 240, 1h 530, output (`tokens_out`) 121, `tokens_in` 110, `tokens` 231,
   first-turn context 1330, turns 3, model `claude-sonnet-5`.
2. Write the failing test `test_phase_cost_row_says_unavailable_for_an_unreported_counter`,
   parametrized with one case per counter deleted (input, output, cache read, 5m, 1h), each from a
   later turn and from the first turn; flat-only `cache_creation_input_tokens`; no `usage` at all
   (no `tokens` field, `turns` still counted); no transcript (unavailable host: all eight fields
   including `turns` and `model` are `unavailable`); and all real zeros (stay `0`). Assert the exact
   value of all eight fields in every case.
3. Run both and see them red.
4. Minimal code:
   - `price_transcript`: in the existing loop, accumulate with `usage_value` (no `or 0`) and return
     one new key `split` = `{uncached_input, cache_read, cache_write_5m, cache_write_1h,
     first_turn_context, turns, input, output}`, each an int or `None`. Claude `input` equals
     `uncached_input`. Do not use `prompt_tokens` without the presence check (it reads missing as 0).
   - `_write_phase_cost`: write the six new fields from `result.get("split")`, `unavailable` when
     absent or `None`. With a split, `tokens_in`/`tokens_out` come from `split["input"]` /
     `split["output"]`. Without one but measured (hand-built results, as in
     `test_cost_verb_prints_per_phase_and_total`), keep the result's counts. Unmeasured rows write
     `unavailable` for both and no `tokens`. `model` is `unavailable` when `models` is empty.
     A stale marker's `unavailable` source takes the same path.
5. Run green.

### Task 3: Codex split and journal off

1. Write the failing test `test_phase_cost_row_holds_the_codex_split`, using the `_rollout_1452` /
   `_record_1452` helpers and the `end` gesture. Requests (input, cached, output):
   (1000, 900, 200), (1500, 1400, 50). Expect uncached 200, read 2300, `tokens_in` 2500,
   `tokens_out` 250, `tokens` 2750, first-turn 1000, turns 2, 5m and 1h `unavailable`.
   Cases: cached absent on one request only (uncached and read `unavailable`, first-turn 1000);
   one unreadable usage row (all counters, turns and first-turn `unavailable`).
2. Write the failing test `test_phase_cost_split_is_written_with_the_journal_off`, parametrized over
   `journal.enabled: false` and no journal key, asserting all six new values through the CLI.
3. Run and see red.
4. Minimal code, in `collect_phase_usage` only: call `find_codex_token_totals` with `report={}` and
   build `split` from `requests`. Do not add keys inside `find_codex_token_totals` (existing tests
   assert its return dict exactly). `_codex_usage_pair` already rejects cached > input, so uncached
   cannot be negative. Garbled lines do not mark the total incomplete (same as Claude skipping a bad
   line); say so in the docs.
5. Run green.

### Task 4: controls (run each guard's break alone, see red, restore)

Record each result in the implement notes. A break that stays green means the test is fixed first.

1. Remove each of the six names from the allow-list, one at a time.
2. For each of input, output, read, 5m, 1h: read a missing value as 0.
3. Replace the written `unavailable` with `0`; separately, omit the field.
4. Remove the first-turn presence check.
5. Remove message-id dedup from the split loop.
6. Add the flat cache-creation key into the writes; separately, swap 5m and 1h.
7. First-turn context taken from the last turn instead of the first.
8. Remove the `since_ts` filter for the inline path.
9. Codex: require `any` request to report cached instead of `all`; separately, ignore
   `report["unreadable"]`; separately, do not subtract cached from input.
10. Gate the row write on `journal.enabled`.
11. Let `tokens` be written as `0` when both counts are unknown.

### Task 5: docs and changelog

1. `docs/action-log-and-ledger.md`, beside the `phase_cost` description: field list, `unavailable`
   meaning, and these limits: `tokens_in` differs by host (Claude excludes cache, Codex includes
   it); whether Codex cache-write tokens are a subset of input is unverified; an inline phase's
   context includes the prior conversation; a resumed agent's whole-file read reports its original
   first turn; compaction can shrink context; `action_log.enabled: false` writes nothing.
2. `CHANGELOG.md`: an entry under `## Unreleased`, bold title with `(#2522)`, stating the
   `tokens_in`/`tokens_out` behavior change and that it was tested on fixture transcripts, not a
   paid host run. No version bump (release commits do that).

### Task 6: targeted verification

The full verify command (all of `tests/`) must NOT be run for this goal. Run only:

`python3 -m pytest tests/test_phase_report.py tests/test_actionlog.py tests/test_log.py tests/test_gh_calls.py tests/test_goal_land.py tests/test_goal_state_prune.py tests/test_state_retention.py tests/test_evidence_store_2294.py tests/test_orchestrator_context_report.py tests/test_bench_meter.py tests/test_ledger_docs.py tests/test_ledger_host_token.py tests/test_handoff.py tests/test_readme_first_run.py tests/test_rulebook_docs_e2e.py tests/test_docs_template_mismatches.py tests/test_doc_links.py tests/test_changelog_release_layout.py`

`tests/test_doctor.py` and `tests/test_orchestrate_docs.py` mention `phase_cost` but cover text this
change does not touch; they are left out.

## Definition of done

- AC-1 to AC-4 each have a passing test that was seen red first.
- Every control in Task 4 was seen red on its own.
- The targeted files pass; the report says the full suite was not run.
- Docs and CHANGELOG are updated.

## Tests

- `tests/test_actionlog.py::test_phase_cost_allow_list_keeps_the_split_fields`
- `tests/test_phase_report.py::test_phase_cost_row_matches_a_hand_count_of_a_claude_transcript`
- `tests/test_phase_report.py::test_phase_cost_row_says_unavailable_for_an_unreported_counter`
- `tests/test_phase_report.py::test_phase_cost_row_holds_the_codex_split`
- `tests/test_phase_report.py::test_phase_cost_split_is_written_with_the_journal_off`

## Reuse

- RU-1: Task 2 extends `price_transcript`'s existing loop with the `split` key.
- RU-2: Task 2 counts turns from `_dedup_turns_by_message_id`'s output.
- RU-3: Task 2 reads every counter with `usage_value`, with no `or 0`.
- RU-4: Task 3 builds the Codex split from `find_codex_token_totals`' `requests` and `report`, return value unchanged.
- RU-5: Tasks 1 and 2 extend the `_write_phase_cost` row and its allow-list; no new record.
- RU-6: the Claude first-turn context is the same four-part prompt sum as `prompt_tokens`, computed with `usage_value` because `prompt_tokens` hides a missing counter.

## Test map

- AC-1: tests/test_phase_report.py::test_phase_cost_row_matches_a_hand_count_of_a_claude_transcript
- AC-2: tests/test_phase_report.py::test_phase_cost_row_says_unavailable_for_an_unreported_counter
- AC-3: tests/test_phase_report.py::test_phase_cost_split_is_written_with_the_journal_off
- AC-4: tests/test_phase_report.py::test_phase_cost_row_matches_a_hand_count_of_a_claude_transcript
