# Plan #619: `phase_report.py cost --all`, cost per merged goal per host

Code worktree: `.sdlc/work/619` (branch `sdlc/619`, read at b19f482). Every path below is relative to it.
Inputs: `.sdlc/research/619.md`, `.sdlc/acceptance/619.md`. Size target: about 400 lines, tests included where possible. No `gh`, no model call, stdlib only.

## Decisions (unattended defaults; overrule at review if wrong)
- D1. No new journal field. Host comes from the observed model: every comma-separated name starts `claude-` gives `claude`; every name starts `gpt-` or `codex-` gives `codex`; empty, mixed or anything else gives `unknown`. An attempt's names are the union of its `phase` end and `spend` rows. Cursor can never appear as a host; an unrecognised id reads `unknown`, and the footer says both. An attempt known only from a start row has no model, so it is `unknown`.
- D2. A merged goal counts once under each host it has attempts on, each summing only its own spend. A merged goal with no attempts counts under `unknown`. `mixed-host goals` counts goals with attempts on both `claude` and `codex`; `unknown` is not a second host.
- D3. Merged means a `merge_observed` row with `subject_kind == "goal"`; identity is `work.stem(subject)`, de-duplicated by goal (this covers repeated `observation_key`). The `goal` of every `phase` and `spend` row goes through the same `work.stem`, so a path-named goal joins its merge row.
- D4. A goal is **complete** when it has at least one priced attempt and no unpriced attempt on any host. Priced with some unpriced prints the subtotal flagged `incomplete` with the count. No priced attempt prints `unavailable`.
- D5. **Incomplete and unavailable goals are not in the per-host average.** Averaging a partial subtotal would count the unpriced attempts as zero (AC-2). The host's priced total still includes their priced spend. Each host line prints `merged goals` and `complete`, so the exclusion is visible. No complete goal gives `average ... unavailable`. The footer, the docs and the PR body say that incomplete goals are excluded and why. "Complete" means complete among retained rows: pruning drops whole files, so a lost attempt whose start and end rows are both gone cannot be seen, and early attempts of a goal can be dropped with them; the footer says so. Average is rounded half up to a cent.
- D6. `--window N` is days (integer 1 to 36500). It selects goals whose latest merge observation is within N days; all retained attempts of a selected goal are summed, whatever their age. N above 30 is allowed and the output says it exceeds retention.
- D7. `--by` picks the sections: omitted prints per goal and per host; `goal`, `host` or `model` prints that one. The model label is the sorted joined names, or `unrecorded`. Header and footer lines print in every mode.
- D8. `cost --all [sdlc_dir]`, default `.sdlc`. `cost <dir> <goal>` (issue 395) is not built: it exits 2 and says so. `--all` with two positionals also exits 2. 395 later adds its arm in the `not all` branch.
- D9. Journal off: exit 0, say so, print retention and orchestrator lines, print no goals or totals.

## Files
| File | Change | Responsibility |
| --- | --- | --- |
| `skills/sigma-loop/scripts/cost_rollup.py` | new, library (no `__main__`) | the accounting rules: rows in, report lines out. Owner: the operator reading spend. No I/O. |
| `skills/sigma-loop/scripts/phase_report.py` | modify | argv, `journal_on` gate, reading the two journal directories, `USAGE`, dispatch, module docstring |
| `tests/test_cost_rollup.py` | new | CLI-level tests (a new file, not the 4000-line `test_phase_report.py`) |
| `tests/test_script_help.py` | modify | add `"cost_rollup"` to `LIBRARY_ONLY` |
| `docs/running-the-loop.md`, `docs/action-log-and-ledger.md`, `README.md`, `CHANGELOG.md` | modify | see Docs |

`tools/test_deps.json` is generated; regenerate only if `tests/test_committed_test_deps_2404.py` asks. `contract/vocabulary.json` is unchanged.

## Interfaces
`phase_report.py`:
- `_VALUE_FLAGS` gains `--by`, `--window`.
- `_journal_paths(ledger, sdlc_dir) -> list[Path]`: `local_events_dir/*.jsonl` then `entries_dir(stream=EVENTS)/*.jsonl`. `_recorded_attempt_kinds` uses it too (behaviour unchanged).
- `_cost_args(rest) -> (opts, error)`: walks tokens, skipping the value of any `_VALUE_FLAGS` flag, to collect positionals; flag values come from `_flags(rest)`. The skip is identical to `_flags` (`phase_report.py:1665`): a `_VALUE_FLAGS` flag without `=` consumes the next token whatever it looks like, only when one exists; `--name=value` consumes nothing. A bare `--by` or `--window` at the end reads as the string `true`, which the two value checks refuse. Refuses, in order: a flag outside `{all, by, window}`; a value after `--all=`; no `--all` with two positionals (message names issue 395 and the per-goal form); no `--all` otherwise; more than one positional with `--all`; `--by` outside `goal|host|model`; `--window` not `[0-9]{1,5}` in 1..36500.
- `cmd_cost(rest)`: refusal prints `phase_report.py cost: <error>` and the usage line to stderr, exit 2. Non-directory `sdlc_dir`: exit 2, `not a directory`. Otherwise gate on `ledger.journal_on(sdlc_dir, state.load_config(sdlc_dir))`; read each file with `ledger.entries_from_text(path.read_text(encoding="utf-8-sig", errors="replace"))`, counting `OSError` files; call `cost_rollup.aggregate` and `cost_rollup.lines`; exit 0.

`cost_rollup.py`:
- `aggregate(rows, stem, since=None, parse_ts=None) -> dict`
- `lines(report, by, retention_days, window, unreadable, journal_on) -> list[str]`

Accounting rules, in `aggregate`:
1. Drop exact duplicate rows (key `json.dumps(row, sort_keys=True)`).
2. Guard every field before it is used as a key, sorted or matched. A row whose `goal`/`subject` is not a non-empty string is skipped. A non-string `model`, `attempt_id`, `phase`, `ts`, `unpriced_turns` or `cost_cents` is read as absent: `phase` and `ts` become `""`, so grouping never sees a list and sorting never compares `None`. "Positive `unpriced_turns`" is `[0-9]+` with a non-zero digit, tested without `int()`.
3. Priced or finished attempts come from `phase` rows with `state == "end"` and from `spend` rows. A valid price is `cost_cents` as a string fully matching `[0-9]{1,12}`.
4. With `attempt_id`: group by `(goal, attempt_id)`. Priced once (first valid price in `ts` order) when a valid `spend` exists and no `phase` end of the group has positive `unpriced_turns`; otherwise one unpriced attempt and zero cents. A group belongs to the `(goal, phase)` of its first row in `ts` order.
5. Without `attempt_id` (`loop.py spend`, `loop.py:9631`, writes no id unless one is passed). No reconciliation with id-carrying attempts:
   - Every id-less `spend` row is its own attempt: priced with a valid price, else unpriced.
   - Per `(goal, phase)`, each id-less `phase` end without positive `unpriced_turns` takes one id-less `spend` row and adds nothing (a markerless priced phase, one `phase` row and one `spend` row, counts once). Ends with no row left are one unpriced attempt each.
   - An id-less end with positive `unpriced_turns` takes no row (`phase_report.py:2249` writes no spend for it) and is one unpriced attempt.
   - Limit, stated in docs and the footer: a hand-reported `loop.py spend` that restates a measured attempt is counted twice. Nothing is dropped.
6. Killed or crashed attempts: `cmd_start` writes a `phase` row with `state == "start"` (`phase_report.py:1964`). Per `(goal, phase)`, walk `phase` rows in `ts` order (at equal `ts`, starts first). Each end closes one earlier open start; an end with no open start closes nothing, so an orphan end never cancels a later crashed start. Only the first end of an `attempt_id` closes. Every start still open is one unpriced attempt with no model. Host reports never price these. A phase still running for a merged goal (a P7 retro after the merge) reads unpriced until it ends. A `start` that was re-run leaves a phantom unpriced attempt (documented).
7. Only merged goals enter any total, count or average. Money is integer cents throughout.

## Output (exact strings the tests assert)
```
cost rollup: journal on this machine
journal retention: 30 days, approximate (whole files are dropped by age); these are not lifetime totals
merged goals: 3
per goal:
  101: $3.50 | hosts: claude
  102: $1.25 | hosts: codex
  103: $1.05 | hosts: claude, codex
per host:
  claude: priced $3.90 | merged goals 2 | complete 2 | average per complete goal $1.95
  codex: priced $1.90 | merged goals 2 | complete 2 | average per complete goal $0.95
priced total: $5.80
mixed-host goals: 1
unpriced attempts: 0 (in no dollar total)
orchestrator spend: unavailable (no orchestrator spend meter exists)
host: inferred from the model family; Cursor is never named; unrecognised ids read unknown
complete: means complete among retained journal rows; pruning drops whole files, so early attempts can be missing
host-reported: a `loop.py spend` that restates a measured attempt is counted twice
average: complete goals only; an incomplete subtotal leaves out its unpriced attempts
```
Variants: `  101: $1.20 (incomplete: 1 unpriced attempts) | hosts: claude`; `  102: unavailable (0 unpriced attempts) | hosts: unknown`; host `priced unavailable` when the host has no priced attempt; `priced total: unavailable` when nothing is priced; `per model:` uses the host line shape; `window: merged in the last N days`, plus `(exceeds the 30-day retention)` above 30; `journal: off (journal.enabled is not true); nothing read`; `warning: N journal file(s) unreadable; totals are incomplete`. Retention days come from `ledger.JOURNAL_RETENTION_DAYS`.

Fixture behind the sample: 101 claude 120+230 cents (two attempts, same phase); 102 gpt 75+50; 103 claude 40 and gpt 65; unmerged 104 claude 999.

## Tasks
Each step: write the test, see it fail on an assertion, write the minimal code, see it pass. No `git commit`.

**Task 1: red suite.** Write `tests/test_cost_rollup.py` in full before any source edit. Helpers only: `_sdlc(tmp_path, journal=True)`, `_put(sdlc, rows, legacy=False, name=...)` writing raw JSON lines (fixed `id`, `ts`), `_cost(cwd, *args)` running `phase_report.py` by subprocess. No import of `cost_rollup` anywhere, so the base failure is an assertion. Every refusal test also asserts its own stderr text, because the base already exits 2 (`unknown verb`). Every exit-0 test asserts `returncode == 0` first. Run `python -m pytest tests/test_cost_rollup.py`: every node fails on `assert`.

**Task 2: argv and empty report** (`phase_report.py`, `cost_rollup.py`, `test_script_help.py`): `_VALUE_FLAGS`, `_cost_args`, `cmd_cost`, dispatch, `USAGE` (add `cost --all [sdlc_dir] [--by goal|host|model] [--window N]`), the unknown-verb message, journal gate, header and footer. Green: the argv, journal-off, retention and orchestrator tests.

**Task 3: accounting** (`cost_rollup.py`, `_journal_paths`): rules 1 to 7, per goal, per host, mixed count, totals. Green: the AC-1, AC-2, AC-3 tests. Then `python -m pytest tests/test_phase_report.py -k "record or attempt or retry or repair"` for the `_journal_paths` refactor.

**Task 4: `--by` and `--window`.** Green: the remaining nodes.

**Task 5: docs, controls, measurement.** Docs below; mutation table below; time the verb on a generated temporary journal of 10,000 and 100,000 rows (scratch directory) and put the measured figures in CHANGELOG.

## Tests
- `tests/test_cost_rollup.py::test_three_merged_goals_two_hosts_match_the_hand_sum`
- `tests/test_cost_rollup.py::test_rows_written_by_ledger_safe_append_are_rolled_up`
- `tests/test_cost_rollup.py::test_both_journal_dirs_are_read_and_copies_count_once`
- `tests/test_cost_rollup.py::test_only_goal_merge_observations_and_merged_goals_count`
- `tests/test_cost_rollup.py::test_phase_without_price_is_counted_and_in_no_total`
- `tests/test_cost_rollup.py::test_partly_priced_phase_and_bad_cost_values_are_unpriced`
- `tests/test_cost_rollup.py::test_rows_without_attempt_id_are_not_double_counted`
- `tests/test_cost_rollup.py::test_a_start_without_an_end_is_one_unpriced_attempt`
- `tests/test_cost_rollup.py::test_path_named_goals_share_one_identity`
- `tests/test_cost_rollup.py::test_every_host_reported_spend_row_is_added`
- `tests/test_cost_rollup.py::test_malformed_field_types_do_not_break_the_rollup`
- `tests/test_cost_rollup.py::test_incomplete_and_unavailable_goals_leave_the_average`
- `tests/test_cost_rollup.py::test_merged_goal_with_no_spend_reads_unavailable_not_zero`
- `tests/test_cost_rollup.py::test_host_comes_from_model_family_and_unknown_is_not_mixed`
- `tests/test_cost_rollup.py::test_journal_off_says_so_and_reads_nothing`
- `tests/test_cost_rollup.py::test_retention_and_orchestrator_lines_print_in_every_mode`
- `tests/test_cost_rollup.py::test_by_selects_sections_and_model_labels`
- `tests/test_cost_rollup.py::test_window_selects_goals_by_merge_time_and_keeps_all_attempts`
- `tests/test_cost_rollup.py::test_dir_is_optional_and_accepted_on_either_side_of_all`
- `tests/test_cost_rollup.py::test_dir_goal_form_is_not_run_as_the_rollup`
- `tests/test_cost_rollup.py::test_bad_arguments_are_refused_with_their_reason`
- `tests/test_cost_rollup.py::test_unreadable_file_is_warned_and_bad_lines_are_skipped`

## Test content notes
`copies`: the same id-less spend row and the same `attempt_id` row in both directories, plus two distinct-`id` spend rows sharing one `attempt_id`. `bad cost values`: missing, `"-5"`, `"1.5"`, `"abc"`, a 5000-digit string, a list-valued `attempt_id`. `unpriced phase`: one unmatched `phase` end, plus its matched start row, which adds nothing (count stays 1). `start without end`: (a) one matched start/end pair priced: 0 unpriced, goal complete; (b) two starts and one priced end in one phase: 1 unpriced, goal incomplete and out of the average; (e) an orphan end with an earlier `ts` than a lone start in the same phase: 1 unpriced; (f) two starts, then two `end` rows of one `attempt_id`: 1 unpriced; (c) a lone start in `plan` beside an end without a start in `implement`: the lone start still counts; (g) a start and its end with the same `ts`: 0 unpriced; (d) a lone start only: `unavailable (1 unpriced attempts)`. `path goals`: `phase` and `spend` rows with goal `.sdlc/goals/foo.md`, merge subject `foo`, and the reverse pairing for a second goal. `host-reported`: a measured 120 cent attempt plus an id-less 120 row in the same phase prints $2.40; an id-less 80 row beside an `attempt_id` end with no `spend` prints $0.80, incomplete (1); an id-less tokens-only row beside a measured attempt makes the goal incomplete (1); an id-less end with `unpriced_turns` `"2"` plus an id-less 50 row prints $0.50, incomplete (1). `malformed types`: rows with `phase` as a list and a dict, `ts` missing, `null`, a number and a list, `unpriced_turns` as a number, a list and a 5000-digit string, `cost_cents` as a list, number and `null`, mixed with good rows of the same goal: exit 0, no traceback, the exact total and unpriced count. `unreadable`: a directory named `x.jsonl`, a non-JSON line, a deeply nested line. `bad arguments`: `--bogus`, `--all=x`, `--by nope`, bare `--by`, bare `--window`, `--window --all`, `0`, `-1`, `abc`, `100000`, a missing dir, one positional without `--all`, `--all a b`.

## Test map
- AC-1: `tests/test_cost_rollup.py::test_three_merged_goals_two_hosts_match_the_hand_sum`
- AC-2: `tests/test_cost_rollup.py::test_phase_without_price_is_counted_and_in_no_total`, `tests/test_cost_rollup.py::test_a_start_without_an_end_is_one_unpriced_attempt`
- AC-3: `tests/test_cost_rollup.py::test_merged_goal_with_no_spend_reads_unavailable_not_zero`
- AC-4: `tests/test_cost_rollup.py::test_retention_and_orchestrator_lines_print_in_every_mode`
- AC-5: `tests/test_cost_rollup.py::test_retention_and_orchestrator_lines_print_in_every_mode`
- AC-6: `tests/test_cost_rollup.py::test_dir_goal_form_is_not_run_as_the_rollup`
- AC-7: UNTESTABLE: a process criterion; proven by the mutation log below, run by hand and reported in the PR.

## Reuse
- RU-1: (extend) the two-directory tolerant reader at `phase_report.py:2113-2157`, factored into `_journal_paths` used by both callers.
- RU-2: (reuse) `ledger.entries_from_text` parses every journal file.
- RU-3: (extend) `_flags` and `_VALUE_FLAGS`; `_cost_args` adds only the positional walk.
- RU-4: (new) `cost_rollup.py`; `goal_cost.py` reads the action log, a different source. The header says `journal` so the two are not confused.

| ID | Capability | Decision | Evidence | Reason |
| --- | --- | --- | --- | --- |
| RU-5 | parse an ISO timestamp for `--window` | reuse | skills/sigma-loop/scripts/ledger.py:669-688 | |
| RU-6 | one goal identity from a number or a path | reuse | skills/sigma-loop/scripts/work.py:1953-1957 | |
| RU-7 | sum journal spend per goal | new | - | `skills/sigma-loop/scripts/chain_spend.py:41-91` is not extended: it is the chain cap's gate, reading `events/` only, rounding floats up, failing closed on an unreadable file, with no attempt grouping or host; changing those would move the cap |

## Mutation controls
Break one clause, run the named test through the CLI, see it red, restore, see green. Record each red in the PR body.

| # | Clause broken | Test that must go red |
| --- | --- | --- |
| M1 | price regex replaced by `int()` in try | bad_cost_values |
| M2 | `unpriced_turns` exclusion removed | bad_cost_values |
| M3 | unmatched `phase` end not counted unpriced | phase_without_price |
| M4 | `state == "end"` filter removed (start rows read as ends) | phase_without_price |
| M5 | unpriced attempt's cents added anyway | bad_cost_values |
| M6 | id-less end no longer takes a spend row (every end unpriced) | without_attempt_id |
| M7 | id-less end with positive `unpriced_turns` allowed to take a row | host_reported_spend |
| M8 | exact-row dedupe removed | copies_count_once |
| M9 | `attempt_id` grouping removed (each row counted) | copies_count_once |
| M10 | legacy directory dropped; separately, local directory dropped | copies_count_once; hand_sum |
| M11 | `subject_kind == "goal"` removed | only_goal_merge |
| M12 | merged-only filter removed | only_goal_merge |
| M13 | goal `unavailable` replaced by `$0.00`; separately host; separately total | no_spend_reads_unavailable (one assert each) |
| M14 | incomplete goal kept in average; separately unavailable goal kept | leave_the_average |
| M15 | `claude-` family clause; separately `gpt-`; separately `codex-`; separately mixed-to-unknown; separately `unknown` counted as mixed | host_comes_from_model |
| M16 | `journal_on` gate removed | journal_off |
| M17 | retention line removed; separately the orchestrator, host, complete, average and host-reported lines | retention_and_orchestrator |
| M18 | window filter removed; separately applied to attempt rows; separately unparseable merge `ts` admitted | window |
| M19 | two-positionals-without-`--all` clause removed (falls to rollup); separately `--all a b` check | dir_goal_form; bad_arguments |
| M20 | each other `_cost_args` refusal and the directory check, one at a time | bad_arguments |
| M21 | unreadable counter removed | unreadable_file |
| M22 | `--by`/`--window` removed from `_VALUE_FLAGS` | by_selects; window |
| M23 | each alone: start rule removed; ends pair with any start regardless of order; starts-first tie order reversed; every end of one `attempt_id` closes a start; paired per goal, not per `(goal, phase)` | start_without_end |
| M24 | `work.stem` removed from `phase`/`spend` goals | path_named_goals |
| M25 | each alone: id-less spend beside a measured attempt not added; unpriced id-less row not counted | host_reported_spend |
| M26 | each rule 2 type guard removed, one field at a time (`phase`, `ts`, `unpriced_turns`, `cost_cents`) | malformed_field_types |

If a mutation stays green, fix the test before going on. A clause that no input can reach is deleted, not left unproved.

## Docs
- `CHANGELOG.md`, under `## Unreleased`: bold title "Cost per merged goal per host (#619)": the gesture, what unpriced (including a started phase that never ended) and unavailable mean, that incomplete goals are left out of the per-host average and why, host inferred from model (Codex rows unpriced until #1666), average over complete goals only, 30-day approximate retention, that a restating `loop.py spend` is counted twice, that a re-run `start` leaves a phantom unpriced attempt, that pruning can drop early attempts, needs `journal.enabled`, offline tests only, not run against a real journal, the measured 10k/100k timings. Ceiling: one linear scan holding all retained rows in memory.
- `docs/running-the-loop.md`: new short section "Cost per merged goal" with `python3 skills/sigma-loop/scripts/phase_report.py cost --all`, flags, D4, D5 (incomplete goals excluded from the average, and why), D6, the unavailable cases, rule 5's double count (a hand-reported `loop.py spend` restating a measured attempt is counted twice), rule 6 (a re-run `start` leaves a phantom unpriced attempt) and that pruning can drop early attempts. The PR body states the exclusion and its reason too.
- `docs/action-log-and-ledger.md`: two sentences: the rollup reads the journal (not the action log), so it can differ from `loop.py`'s action-log cost report.
- `README.md`: one sentence beside the `phase_report.py` paragraph (about line 347) linking the section.
- `phase_report.py` docstring: one paragraph on the `cost` verb.

## Definition of done
From the worktree, with any Python that has pytest (`~/.sigma-venv312` was not present when this plan was written):
1. `python -m pytest tests/test_cost_rollup.py`: all pass; the same file was seen all red on assertions at base.
2. `python -m pytest tests/test_phase_report.py tests/test_script_help.py tests/test_third_party_imports.py tests/test_import_boundary.py tests/test_documented_gestures.py tests/test_doc_claims.py tests/test_doc_links.py tests/test_changelog_release_layout.py tests/test_vocabulary_coverage.py tests/test_no_direct_gh.py tests/test_committed_test_deps_2404.py`: no failure that is absent from the baseline run.
3. `python3 skills/sigma-loop/scripts/phase_report.py cost --all <fixture .sdlc>` prints the sample output above.
4. Mutation table M1 to M26 each seen red, then restored.
5. AC-1 to AC-6 green, AC-7 log in the PR body; full `loop.py verify` for the goal passes.
