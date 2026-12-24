# Plan: #2519 — price the current Claude models and name any unpriced one

Lane: medium. Code paths are relative to `.sdlc/work/2519`. Detail and sources: `.sdlc/research/2519.md`.

## Research
- Card: `skills/sigma-loop/rates/anthropic_list_prices.csv`. `load_rate_rows`, `select_rate`, `price_turn` (`skills/sigma-loop/scripts/phase_report.py`). A turn with any unpriced kind is unpriced.
- Readers: `price_transcript` callers (including `feature_upkeep_launcher.metered_cost`), `orchestrator_context_report.py` (`price_turn`), `evals/bench/meter.py` (calls `select_rate` directly), `evals/bench/bench.py --rates` (loads a user's card).
- `feature_upkeep_launcher.CATALOG` already dispatches `claude-haiku-5-5`; unpriced today, so the run is charged the full cap.
- Doctor `_rate_card_coverage_state` reads only journal phase events (journal off by default). A gappy event's `model` is the joined list, so it names priced models too.
- Prices (pricing page, read 2026-12-24), USD per MTok: input / output / cache read / 5m write / 1h write. `effective_from` is the release date at 00:00:00.
  - `claude-opus-5-6` (2026-12-21): 4 / 20 / 0.20 / 5 / 8
  - `claude-sonnet-5-6` (2026-12-21): 2 / 10 / 0.10 / 2.50 / 4
  - `claude-fable-5-2` (2026-11-09): 8 / 40 / 0.20 / 10 / 16
  - `claude-haiku-5-5` (2026-10-07), prompt up to 100000: 0.10 / 0.50 / 0.01 / 0.125 / 0.20; over 100000: 0.50 / 2.50 / 0.05 / 0.625 / 1. Prompt length counts input, cache reads and cache writes; each request on its own.
  - `web_search`: $10 per 1000 requests.
  - `claude-sonnet-5-5` cache read 0.20 to 0.10 on 2026-10-07 (release notes; time of day is our assumption).

## Governing decisions
none: `decisions.py brief 2519` reports no accepted records.

## Files
- `skills/sigma-loop/rates/anthropic_list_prices.csv`: new rows; one new optional column `min_prompt_tokens`.
- `skills/sigma-loop/scripts/phase_report.py`: load the column, tier selection, and the transcript model listing (it owns transcript reading).
- `evals/bench/meter.py`: pass prompt length to `select_rate`.
- `skills/sigma-doctor/scripts/doctor.py`: coverage row.
- `tests/test_phase_report.py`, `tests/test_bench_meter.py`, new `tests/test_doctor_rate_coverage_2519.py`.
- `CHANGELOG.md` (`## Unreleased`).
- Not edited: `feature_upkeep_launcher.py` (fixed by the rows), `bench.py`, `docs/running-the-loop.md` (lines 78-80 stay true), `tools/test_deps.json` (refreshed from nightly CI; `test_committed_test_deps_2404.py` checks shape only, and a changed test file is always selected), `tools/ci_shard_weights.json` (a new file gets the median weight).

## Tasks
Each step: failing test, see it red, minimal code, green.

1. **Recheck prices** on the pricing page before writing rows. A difference from the table above stops the task and is reported.
2. **New rows and Sonnet 5.5 change.** Tests: each of the four ids has the five token kinds and `web_search` at its release time; a 1M-of-each-kind turn prices to the hand-computed figure; Sonnet 5.5 cache read is 0.20 on 2026-10-06 and 0.10 on 2026-10-07. Close the old cache-read row with `effective_to` = `2026-10-07 00:00:00` and add the new one. Also: every id in `feature_upkeep_launcher.CATALOG` has all five token kinds, and `metered_cost` on a Haiku 5.5 transcript returns a number.
3. **Prompt-length tier.**
   - Loader: `int(raw.get("min_prompt_tokens") or 0)`, so a `--rates` card without the column still loads and prices.
   - `select_rate(..., prompt_tokens=0)`: eligible when the minimum is 0 or `prompt_tokens > minimum`; pick by `(min_prompt_tokens, effective_from)`.
   - Prompt length is input + cache read + the 5m and 1h writes; never add the flat `cache_creation_input_tokens` to the split. `price_turn` computes it per turn.
   - Tests: 100000 is low, 100001 is high (output too), default argument prices base rows, flat field plus split is not counted twice, a card without the column loads and prices.
   - Add the column to the real CSV but keep it out of `REQUIRED_RATE_COLUMNS` (custom cards). Adjust the exact-equality column assertion near `tests/test_phase_report.py:106-145` to require it of the shipped card only.
4. **Meter.** `usage_by_rate_kind` passes prompt length to `select_rate`; `_rate_details` includes `min_prompt_tokens` only when nonzero (published evidence shape unchanged). Test: an over-threshold Haiku turn carries high-tier rates and the lines sum to `cost_usd`.
5. **Doctor, transcript scan.**
   - Folders: in every `claude_projects_roots()` root, the directory named exactly `<slug>` or starting `<slug>--sdlc-work-`, where `<slug>` is `decision_import._folder_name(sdlc_dir)`. List the projects directory itself, not existing worktrees, so removed worktrees are found. No bare-slug prefix (it takes sibling repos).
   - Session ids from those folders are resolved across all folders with `_claude_session_dirs`, including `subagents/*.jsonl` (cloud sessions can split across slugs).
   - Newest first, bounded by file count and bytes; the row says how many files were scanned and whether the bound cut it short. Model ids and counts only; never message content. An unreadable file is counted, not an exception.
   - Unpriced means `select_rate` at the turn's time fails for any of the five token kinds.
6. **Doctor, combined row.**
   - Remove the early return for "no phase events". Transcript MISSING wins over journal READY. Journal READY with no readable transcripts stays READY with a note. Neither source: says nothing could be checked.
   - Journal branch: keep the MISSING/READY rule, but split each gappy event's joined `model` and name only ids with no token rate at the event's `ts`. If every id has rates now, name them all and say so (unpriced for another reason, or recorded before the row). Never claim a priced model needs a row.
   - Tests: each combined case; a subagent transcript under another slug; a folder of a removed worktree is scanned; a sibling `<slug>-other` folder is not; a mixed priced and unpriced event names only the unpriced id. Tests set both `HOME` and `CLAUDE_CONFIG_DIR`. `tests/test_budget_caps_gesture.py` (unknown model still named) stays green unchanged.
7. **Changelog.** New rows and the Sonnet 5.5 change (already-journaled costs stay); budgets now count turns they skipped, so a capped run can stop earlier; upkeep resolver runs on Haiku are charged their cost, not the cap; doctor reads local transcripts (model ids only). Say which hosts were not measured.
8. **Controls (AC-5).** Remove each new model's rows and the new Sonnet row and see the matching test red; break each tier clause, each folder-match clause and each combination rule on its own and see red. Run the documented doctor command (`/sigma-doctor`'s script, as its SKILL.md gives it) on a fixture and see MISSING.

## Done when
AC-1 to AC-5 hold; `python -m pytest tests/test_phase_report.py tests/test_bench_meter.py tests/test_doctor_rate_coverage_2519.py tests/test_budget_caps_gesture.py tests/test_orchestrator_context_report.py tests/test_changelog_release_layout.py` passes; each control was seen red.

## Out of scope
Fast mode (#184), `inference_geo` 1.1x, the wrong reason text (#163), Codex prices (#1666), `predict.py`'s tier catalog, older models absent from the card (the doctor will now name them).

## Risks
- A card reader outside this repo that ignores `min_prompt_tokens` would see two Haiku rows per kind.
- Transcript scan cost on large histories is unmeasured; hence the bound.
- Multi-slug and worktree transcript layouts are tested on fixtures only; only one project folder exists here. Claude Code's folder naming for very long paths is unmeasured; a miss there reads as "no transcripts", not as a priced result.

## Tests
- `tests/test_phase_report.py::test_new_models_have_every_token_rate_2519`
- `tests/test_phase_report.py::test_new_models_price_a_turn_2519`
- `tests/test_phase_report.py::test_sonnet_5_5_cache_read_price_change_2519`
- `tests/test_phase_report.py::test_upkeep_catalog_models_are_priced_2519`
- `tests/test_phase_report.py::test_haiku_long_prompt_tier_2519`
- `tests/test_phase_report.py::test_card_without_min_prompt_column_still_prices_2519` pin: base already loads such a card
- `tests/test_bench_meter.py::test_usage_by_rate_kind_uses_long_prompt_tier_2519`
- `tests/test_doctor_rate_coverage_2519.py`

## Test map
- AC-1: `tests/test_phase_report.py::test_new_models_have_every_token_rate_2519`, `tests/test_phase_report.py::test_new_models_price_a_turn_2519`
- AC-2: `tests/test_phase_report.py::test_sonnet_5_5_cache_read_price_change_2519`
- AC-3: `tests/test_phase_report.py::test_haiku_long_prompt_tier_2519`, `tests/test_bench_meter.py::test_usage_by_rate_kind_uses_long_prompt_tier_2519`
- AC-4: `tests/test_doctor_rate_coverage_2519.py`
- AC-5: UNTESTABLE: a process criterion, proved by the recorded red runs of task 8
