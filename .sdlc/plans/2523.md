# Plan #2523: cost-by-cause report and baseline on orchestrate runs

Branch `sdlc/2523` (worktree `.sdlc/work/2523`, base `feature/token-optimization`). Lane: medium.
Research: `.sdlc/research/2523.md`. Acceptance: `.sdlc/acceptance/2523.md` (never edited).

## Files
- `skills/sigma-loop/scripts/orchestrator_context_report.py`: cause split, role split, goal-session detection, aggregate pricing (`price_aggregate`), missing counts, render.
- `skills/sigma-loop/scripts/phase_report.py`: reader reports what it could not read; `merge_usage_into` made public. Pricing unchanged.
- `tests/test_orchestrator_context_report.py`: all new tests.
- `docs/bench/cost-baseline-orchestrate.md`, `docs/bench/cost-baseline-orchestrate.json`: baseline prose and numbers (no new script).
- `CHANGELOG.md`: Unreleased entry.

No new module. Existing report keys keep their meaning; new keys only: `causes`, `by_role`, `records_missing`. No new cost in scaling terms beyond one read of each subagent file of the one session (linear in transcript bytes; not timed).

## Definitions (the contract the tests pin)
Scope = one transcript file (main or one subagent), deduped calls in `ts` order. Input side = uncached input + both cache writes + cache read.
Each priced call's money goes to exactly one place per token kind:
| Cause (key) | What goes in |
| --- | --- |
| `startup` | all input-side cost of the first call of a scope |
| `reread` | cache-read cost of every later call |
| `reload` | later call after an expired cache: cost of the written + uncached tokens that are not growth |
| `new_content` | the rest of later calls' write + uncached input cost, plus web search and web fetch fees |
| `output` | output cost of every call, the first included |

- Growth = `max(0, context(call) - context(previous))` (`context_tokens`). `reload` share = `max(0, W - growth) / W` of the write+input cost, `W` = written + uncached tokens. Pro rata across mixed rates.
- Expired = gap to the previous call >= TTL. TTL = 3600 s if the most recent earlier call that wrote cache wrote any `ephemeral_1h`, else 300 s. An unparseable `ts` is never "expired".
- Limits to state in the docstring and baseline: compaction and cache breaks without a wait fall in `new_content`; the split is derived, not recorded by the host.
- Unpriced call (`price_turn` is None): in no cause, counted in `unpriced_calls`, still serves as "previous".
- Sum of the five == `cost_usd` of the same scope (causes are not rounded; `math.isclose`, `abs_tol=1e-6`).
- `--since/--until` filter calls AFTER classification (history stays whole). `causes`/`by_role` are whole-session: `--goal` does not narrow them; the text says so.

Roles (`by_role`): main transcript = `goal session` when it holds ANY of these records, else `main session`. Prompt prose is never matched (a launch prompt can be worded freely, and a supervisor quotes it).
1. Assistant `tool_use` named `Skill`, `input.skill` whose last `:` part is `sigma-goal`, `--land` a whole token of `input.args`. Seen on a real record on this host.
2. Assistant `tool_use` named `Bash` whose command RUNS `work.py start <dir> <N> ... --land`: a python word at the start of a command segment (line start, `;`, `&`, `|`, `(`, `then`, `do`), then `work.py start`, and `--land` before the segment ends. Seen on real records on this host; the pattern skipped a search command on them that only mentioned it.
3. User record (string, or text block) that BEGINS with a `<command-message>` or `<command-name>` tag, with a `<command-name>` ending `sigma-goal` and `--land` a token of `<command-args>` (typed slash command). NOT seen on a real record here: tested from the tag shape only, stated as such.

Limits: a session that stopped before any of the three reads as `main session`; a heredoc line that starts with the exact command would match 2. A wrong-typed `input`, `command` or `content` never raises. Subagent: description `^#N P<n> NAME` -> `P<n> NAME` (any depth, parent not required); `#N goal-slot` -> `goal-slot`; anything else, including a non-string description or unreadable meta -> `other subagent`.

Missing (`records_missing = {"files": n, "lines": n}`): file = transcript that raises OSError, meta without transcript, unreadable or non-object meta, unlistable directory under `subagents/`; line = non-blank line that is not a JSON object, a non-synthetic assistant line without model or timestamp, or an assistant line whose `usage` is present and not an object (its call is kept, unpriced). A scope with no priced call has `cost_usd` None, never 0. Any missing count > 0 prints `PARTIAL: ... not in any total`. Limit: a subagent whose transcript and meta are both gone is not detectable.

Aggregate pricing (`price_aggregate(model, tokens, ts, rates)`, for per-model SESSION totals only): each token kind at the BASE row (`select_rate(..., prompt_tokens=0)`), web search per request. It never calls `price_turn`, whose tier is chosen from one request's prompt length and would read summed tokens as one long prompt (Haiku 5.5: 5x). For a model with any `min_prompt_tokens` row the result is a LOWER BOUND (`lower_bound: true`): which requests were long is not in an aggregate. A missing base rate for a nonzero kind -> None. Returns `(usd_or_None, {token_kind: usd}, lower_bound)`.

## Tasks
Every step: write the named test, run it, see it fail for the stated reason, minimal code, run green. No commits.

### Task 1: the reader says what it could not read (AC-2)
1. Test `test_reader_counts_unreadable_file` (monkeypatch `builtins.open` to raise `PermissionError` for that path; chmod does nothing as root) and `test_reader_counts_bad_lines` (one truncated line, one JSON array, one assistant line with no model, one with no timestamp; plus a blank, a user line and a `<synthetic>` line that must NOT count).
2. `iter_assistant_turns(path, stats=None)` and `iter_raw_assistant_calls(path, stats=None)`; `stats` keys `files`, `lines`. `stats=None` keeps today's behaviour (the `price_transcript`, `loop_session_model` and context-meter callers).

### Task 2: one dedup rule for money (TD-3)
1. Test `test_dedup_keeps_a_counter_only_an_earlier_snapshot_had` (`server_tool_use` on line 1, absent on line 2) and `test_dedup_does_not_mutate_its_input`.
2. `dedup_calls` merges usage with `phase_report.merge_usage_into` (rename of `_merge_usage_into`, update its caller) into a deep copy. `ts`/`model` rule unchanged.
3. Test `test_non_dict_usage_does_not_crash`: parametrised `usage` = string, list, number, alone and as one snapshot among good ones, through `dedup_calls` AND `price_transcript` (red today and after a naive merge: `.items()` on a non-dict). `merge_usage_into` returns without change when either argument is not a dict.

### Task 3: cause split (AC-1, AC-4)
1. Tests (hand-computed dollar values, rates from a fixture card):
   - `test_causes_sum_to_the_priced_total`: 1h and 5m writes, reads, output, web search, a Haiku prompt over 100000 (tier), one unpriced model, one huge count; asserts the sum and a nonzero value in all five.
   - `test_first_call_input_side_is_startup`.
   - `test_reload_after_expired_cache_excludes_growth`.
   - `test_reload_waits_for_the_written_ttl`: parametrised 1h-write/10 min gap -> no reload; 5m-write/10 min gap -> reload; gap exactly at TTL -> reload.
   - `test_cache_read_is_reread_and_web_fees_are_new_content`.
   - `test_aggregate_pricing_uses_the_base_tier`: 10 requests' worth of Haiku 5.5 summed (1,000,000 uncached input) -> literal `0.10`, not `0.50`, `lower_bound` True; an untiered model -> literal value, `lower_bound` False; missing rate -> None. Literals only, no rate lookup in the test.
2. `split_causes(calls, rates)` -> per-call rows `(call, cost_or_None, {cause: usd})`, using `phase_report.RATE_KIND_USAGE`, `select_rate`, `price_units`, `prompt_tokens`; the total comes from `price_turn` unmodified.

### Task 4: roles, whole-session totals, output (AC-1, AC-2)
1. Tests:
   - `test_report_splits_by_role_including_depth_one_phases` (orchestrate shape: no goal-slot; also a goal-slot, a nested depth-2 file, a numeric description, a transcript with no meta).
   - `test_goal_session_role_from_tool_and_command_records` (parametrised, synthetic records in the real shapes, no copied content). `goal session`: prose first prompt ("Run the sigma-goal skill for goal 5 with the --land option.") then a `Skill` call; `Bash` `python3 $L/work.py start .sdlc 5 --land --session-pid "$PPID"; echo rc=$?` alone; command tags. `main session`: launch text in a user message or another tool's input only; `Skill` or `work.py start` without `--land`; `grep`/`echo` that mentions the command; command tags quoted mid-message or in a tool result.
   - `test_report_counts_missing_records_and_never_zero`: one case each, parametrised: unreadable main, unreadable subagent, meta without transcript, bad meta JSON, non-object meta, unlistable directory, bad line. Each asserts its counter, the `PARTIAL` text, and that the unreadable scope's cost is None.
   - `test_report_finds_subagents_filed_under_another_project_folder`.
   - `test_agent_in_two_project_folders_is_counted_once`: same agent id in two folders (full copy; copy with one extra call) -> one agent, each message priced once, the extra call included.
   - `test_window_filter_keeps_classification_from_full_history`.
2. `session_agents(session_id, home, stats)`: every `<root>/*/<session>/subagents/**/agent-*.{jsonl,meta.json}` over `claude_projects_roots`, walked with `iterdir` (glob hides PermissionError), no symlinked directories. Grouped by agent id across folders: one agent, one role (first readable meta in path order), raw calls of all its transcripts concatenated then `dedup_calls` (an id-less line identical in two files counts once). `build_report` adds the three keys before the `session_dir is None` return; existing goal rows get reason `transcript unreadable` when that applies. `render_text` prints `BY CAUSE`, one `BY ROLE` line per role, and `PARTIAL`. Update the module docstring.

### Task 5: baseline (AC-3)
1. Test `test_committed_baseline_is_consistent` (red: file absent): JSON has `collected_on`, `source`, `limits` (non-empty), `sample_size == len(sessions)`, `not_readable` and `total_decreased` counts, date range equal to the sessions' min/max, per session only the allowed keys (`goal`, `date`, `host_cost_usd`, `repriced_usd`, `lower_bound`, `models{model: token counts}`, optional `web_search_requests`, `subagents`), and the `.md` states the same sample size, dates, every model, "no cause ranking" and "token kind". `repriced_usd` is checked WITHOUT `price_aggregate` or `select_rate`: the test reads the CSV with `csv`, keeps rows with empty `min_prompt_tokens` in effect on the session date, and multiplies; `lower_bound` is True exactly when a session model has a tiered row.
2. Numbers are collected by an agent holding `list_sessions` / `list_events` (kind `result`); the script cannot call it. Sample rule, fixed before looking at costs: every session titled `Goal #<N> land run (...)` of the most recent batches, up to 30. Per session page back from the newest until two `result` events are read (or the start). The last total is used only if totals and token counts never decrease across those read; otherwise the session counts in `total_decreased` and joins no total. A session with no readable `result` goes in `not_readable`, not in as 0. No session ids, titles, transcript text, names or emails are committed.
3. Prose: how obtained, sample size, dates, models, per-model token and cost totals, host vs repriced difference. Costs per input, output, cache read and cache write are labelled **token kinds, not causes**; the baseline gives **no cause ranking** and draws no "biggest cause" conclusion. Limits:
   - host-reported cumulative totals; that the last `result` total survives process restarts was checked on ONE session only (likewise the rate card matching the host figure); the never-decreases check covers only the results read;
   - repricing is from per-model session totals at the base tier: a lower bound for long-prompt-priced models;
   - cause split and role split **not collected**: it needs paging every event of every session, per-call `assistant` events carry only a partial streaming `output_tokens`, and whether subagent events are returned with their parent is unverified. Not a claim that the source lacks them;
   - supervisor cost excluded unless collected and listed separately; unfinished or deleted sessions absent; list price, not a bill; small recent sample, not representative.

   If the tool is unavailable to the implementer, stop and return to the orchestrator: never invent or estimate numbers.
4. CHANGELOG entry: report gains causes, roles, missing counts; dedup change can raise a figure; tested on fixtures on Linux only.

## Run the control
After green, break each clause alone, see the named test red, restore; record the list in the PR:
startup-first-call; TTL 1h clause; TTL 5m default; `>=` to `>`; growth subtraction; web-fee routing; unpriced exclusion; unreadable-file count; bad-JSON count; non-object count; no-model and no-timestamp counts (separately); synthetic exclusion; meta-without-transcript; meta unreadable vs non-object; unlistable directory; each of the three goal-session signals; `--land` requirement per signal; command-segment anchor in signal 2; tag-must-begin-the-message; non-dict `usage` guard and its bad-line count; base-tier pricing (pass the summed prompt length); tiered `lower_bound` flag; agent-id grouping; other-folder walk; filter-after-classify; merge vs last-wins; deep copy; each baseline assertion (edit the JSON).

## Definition of done
`$HOME/.sigma-venv312/bin/python -m pytest <files below>` is green (never the full suite):
- `tests/test_orchestrator_context_report.py`
- `tests/test_phase_report.py`
- `tests/test_context_meter_2026.py`
- `tests/test_loop_session_model_1951.py`
- `tests/test_committed_test_deps_2404.py` (if red, regenerate with `tools/test_deps.py`)
- `tests/test_public_tree_docs.py`, `tests/test_docs.py`
- `tests/test_no_unsupervised_process_pause.py`, `tests/test_no_direct_gh.py`
Plus one real run of the report on this session's local transcripts, stated as a smoke run, not a baseline. Done = AC-1, AC-2, AC-4 by test, AC-3 by the committed files and their test.

## Tests
- `tests/test_orchestrator_context_report.py::test_reader_counts_unreadable_file`
- `tests/test_orchestrator_context_report.py::test_reader_counts_bad_lines`
- `tests/test_orchestrator_context_report.py::test_dedup_keeps_a_counter_only_an_earlier_snapshot_had`
- `tests/test_orchestrator_context_report.py::test_dedup_does_not_mutate_its_input` pin: today's dedup does not mutate; guards the new merge
- `tests/test_orchestrator_context_report.py::test_non_dict_usage_does_not_crash`
- `tests/test_orchestrator_context_report.py::test_aggregate_pricing_uses_the_base_tier`
- `tests/test_orchestrator_context_report.py::test_agent_in_two_project_folders_is_counted_once`
- `tests/test_orchestrator_context_report.py::test_causes_sum_to_the_priced_total`
- `tests/test_orchestrator_context_report.py::test_first_call_input_side_is_startup`
- `tests/test_orchestrator_context_report.py::test_reload_after_expired_cache_excludes_growth`
- `tests/test_orchestrator_context_report.py::test_reload_waits_for_the_written_ttl`
- `tests/test_orchestrator_context_report.py::test_cache_read_is_reread_and_web_fees_are_new_content`
- `tests/test_orchestrator_context_report.py::test_report_splits_by_role_including_depth_one_phases`
- `tests/test_orchestrator_context_report.py::test_goal_session_role_from_tool_and_command_records`
- `tests/test_orchestrator_context_report.py::test_report_counts_missing_records_and_never_zero`
- `tests/test_orchestrator_context_report.py::test_report_finds_subagents_filed_under_another_project_folder`
- `tests/test_orchestrator_context_report.py::test_window_filter_keeps_classification_from_full_history`
- `tests/test_orchestrator_context_report.py::test_committed_baseline_is_consistent`

## Test map
- AC-1: `tests/test_orchestrator_context_report.py::test_report_splits_by_role_including_depth_one_phases`
- AC-2: `tests/test_orchestrator_context_report.py::test_report_counts_missing_records_and_never_zero`
- AC-3: `tests/test_orchestrator_context_report.py::test_committed_baseline_is_consistent`
- AC-4: `tests/test_orchestrator_context_report.py::test_causes_sum_to_the_priced_total`

## Reuse
- RU-1: Task 3 prices calls through `price_turn` and its helpers; aggregates use the same `select_rate`/`price_units`, base tier only.
- RU-2: Task 3 extends the report next to `rewrites_by_gap`, which stays as is.
- RU-3: Task 4 extends the role logic; `classify_tree` and goal rows unchanged.
- RU-4: Task 4 reuses `claude_projects_roots` and the `_project_transcripts` walking rule, narrowed to one session.
- RU-5: Task 1 extends the shared reader rather than adding a second parser.

## Out of scope
Multi-session discovery or aggregation in the script; collecting cloud records from code; TD items beyond TD-1..TD-4; #2520's supervisor metrics (check at Review that the report keys do not collide); running-the-loop budget prose.
