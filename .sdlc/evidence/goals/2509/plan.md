# Plan: #2509 Stop a run that makes no progress on a goal

Sources: `.sdlc/research/2509.md`, `.sdlc/acceptance/2509.md`. Paths are under `skills/sigma-loop/scripts/` unless stated.

## Rules

A verify that **ran and was red** is an *attempt*. It continues the streak only if BOTH hold:

1. its failure signature equals the stored one;
2. its diff **before** the run equals the stored diff **after** the previous attempt (the agent changed nothing between them).

On the third consecutive attempt (constant 3, attended and unattended alike) `verify` parks the goal itself (`qkind="failing_check"`) and returns exit 7.

| Run | Streak |
|---|---|
| Red, finished, signature and diff readable | count (start at 1 on any mismatch) |
| Green, known-flake pass, flaky exit 5 | dropped |
| Red but signature or diff unreadable | dropped, one stderr line |
| Timeout, signal, 126/127 (`before_run.unfinished`) | count unchanged |
| Hold, shed, exit 2, 3, 4, 6 | nothing written |

**Run artifacts.** No path is ever excluded from the comparison. Comparing previous-after with current-before absorbs whatever a run wrote (coverage files, logs, even a formatter's rewrite), while every edit made between two runs still shows, including a later edit to a file the run itself writes. On an unfinished run, if its before equals the stored `after`, move `after` to its after (so its partial artifacts do not reset the count).

**Diff key.** Digest of `content["files"]` from the fingerprints verify already takes (an empty diff still has a key). With no base ref, take `content_fingerprint(root, "HEAD", <sdlc name>)` before and after and add the current `head` to the key, else a committed fix would read as "still empty". `files is None`: unreadable. A mode prefix (`base:` / `head:`) stops keys of the two modes matching.

**Signature.** Digest of exit code plus sorted `known_flakes.parse_failures` ids, only when `why` is None. Otherwise a digest of the last 20 non-blank lines of output plus `test_first["error"]`, with ANSI, repo root, temp paths, timestamps, durations, hex addresses and pids normalised. No output: unreadable.

**Selection (`verify.affected`).** No special handling. If selection differs between attempts and the failing set (or the tail's counts) differs, the streak restarts. This can only delay a park.

**Stored state.** A `repeat` key in `state/verify/<goal>.json`, omitted when there is no streak: `{v:1, signature, ids, after, count, attempts:[last 3 of {at, head, diff, exit}], parked}`. There is one evidence write site, so carrying it forward is one line. Anything unreadable or wrong-typed (bad JSON, old evidence, non-dict, bool count) is treated as no block and never raises.

**Park.** After evidence, ledger, actionlog and timing writes, inside the verify lock: `_record(sdlc_dir, sources.get_source(sdlc_dir, config), goal, "parked", detail, qkind="failing_check", config=config, park_failed=[])`, with its stdout redirected to stderr (verify's stdout is a contract).

- **Landed:** rewrite evidence with `parked: true` (the next attempt, after an unpark, starts at 1). Print `PARKED exit=7 evidence=<p>`. Stderr: `already recorded as parked; do NOT run loop.py record for this goal; take the next goal`.
- **Did not land** (`park_failed` non-empty, any exception from source construction or `_record`, or `local_goal_missing`): keep the count, print the usual `FAILED` line and return 1. Stderr names the reason and the manual `loop.py record ... parked "<reason>" --qkind failing_check`. The next identical attempt tries again.

**Park text and secrets.** Fixed opening `No progress: three identical verify failures with an unchanged diff.`, then signature, up to 10 ids (200 chars each), and three attempt lines. No output tail. The whole text goes through `scrub.scrub`. Ids are backtick-quoted with backticks and newlines stripped, so an `@name` cannot notify, and `sigma:` markers are defused with `sources._MARKER_TOKEN_RE`. The opening is the **first** `_REASON_CLASS_RULES` needle (`failing_check`), and a test asserts it survives `scrub`.

## Files

- Create `no_progress.py`: pure; owns "is this goal stuck". `signature(output, rc, root, note)`, `diff_key(files, head=None)`, `advance(prev, sig, before, after, attempt) -> (block, due)`, `carry(prev, before, after)`, `detail(block)`. No I/O beyond what callers pass in.
- Modify `loop.py`: in `_verify_goal_body` read the previous block (reuse the existing `prev` read), compute, write; add `_park_no_progress` (I/O); `_verify_result` gets `7: "PARKED"` and evidence for 7; the needle; docstring exit codes; a controls row "No-progress park" (function `_park_no_progress`, hosts all, always on).
- Modify `docs/enforcement.md` (matching row), `docs/running-the-loop.md`, `CHANGELOG.md` (Unreleased).
- Create `tests/test_no_progress_2509.py`.

No change to `work.py` (the controls row belongs in `loop.py`, whose function it names), to any `SKILL.md` or reference (context budget), or to `goal_state_prune.py`. No new `gh` call.

## Tasks

Fixture: a `tmp_path` git repo with `.sdlc` in local-goals mode, the git-local grant, and a verify command that is a Python script whose output is chosen by a mode file **outside** the repo. Attempts run `loop.py verify` as a subprocess, so every count crosses a restart. Park-failure tests run in process with a stub source. Every test asserts the stored `repeat.count`, so all are red on base.

1. **Rule module.** Write the signature, key and `advance` tests; see them red; write `no_progress.py`; green.
2. **Wiring and park.** Write the CLI tests; red; wire `loop.py`; green.
3. **Controls.** Apply each break below alone, see the named test red, restore. Keep the list and results for the PR body.
4. **Docs.** Controls row, enforcement row, running-the-loop, CHANGELOG; run `tests/test_docs.py` and `tests/test_doc_claims.py`.

| Break | Test that must go red |
|---|---|
| threshold 2, then 4 | `test_third_identical_failure_parks_not_second` |
| drop the signature compare | `test_different_failure_resets` |
| drop the before/after compare | `test_changed_diff_resets` |
| compare before with previous before | `test_run_artifacts_do_not_reset` |
| exclude run-written paths | `test_edit_to_run_written_file_resets` |
| "count matching attempts" instead of consecutive (A B A A) | `test_only_consecutive_attempts_count` |
| no reset on green; on flaky; on known-flake pass | `test_pass_resets` (parametrised) |
| count a timeout; drop the block on a timeout; skip `carry` | `test_unfinished_run_neither_counts_nor_resets` |
| write on hold or refusal | `test_hold_and_refusal_leave_state` |
| no head in no-base key | `test_commit_without_base_resets` |
| trust the stored block's types | `test_corrupt_evidence_starts_over` |
| clear the count on a failed park (returns False; raises) | `test_failed_park_keeps_count_and_retries` |
| do not set `parked` | `test_unpark_starts_at_zero` |
| drop `scrub`; drop quoting or defusing | `test_park_text_is_safe` |
| needle not first | `test_park_classifies_as_failing_check` |
| drop one of signature or the three attempts from text | `test_park_record_shows_signature_and_attempts` |
| no `7: "PARKED"` | `test_wait_call_reports_parked` |
| drop each normaliser | `test_signature_ignores_volatile_text` (one case each) |

Also covered: `test_base_ref_mode` (work record with `origin/main`: parks, and survives a commit and clean rebase of an unchanged change), `test_parked_stdout_is_one_line`, `test_unreadable_diff_or_output_drops_streak`.

## Definition of done

- `python -m pytest tests/test_no_progress_2509.py -q` passes; every row above was seen red.
- `python -m pytest` over the Test map files passes (compare with the baseline; no test skipped or changed to pass).
- Acceptance: AC-1 park tests; AC-2 reset tests; AC-3 subprocess attempts; AC-4 the break table.

## Tests

- `tests/test_no_progress_2509.py`

## Test map

- AC-1: `tests/test_no_progress_2509.py`, `tests/test_loop.py`
- AC-2: `tests/test_no_progress_2509.py`, `tests/test_known_flakes_2160.py`, `tests/test_resource_verify_1601.py`
- AC-3: `tests/test_no_progress_2509.py`, `tests/test_verify_freshness.py`, `tests/test_long_call_receipts.py`
- AC-4: `tests/test_no_progress_2509.py`, `tests/test_docs.py`, `tests/test_doc_claims.py`, `tests/test_no_direct_gh.py`

## Stated limits and accepted risks

- A second `loop.py record` after exit 7 is stopped by the message only. Harm: a duplicate park comment and ledger entry; no data loss.
- An edit made while a run is in progress is read as that run's artifact.
- Untracked, unignored output written **between** attempts (a manual pytest run) reads as a changed diff and restarts the count; so does a shed run's partial output. Edits to ignored files are invisible.
- Ids-only signature: a new assertion message in the same test, with no diff change, is the same failure.
- Repeated timeouts never park. A fresh container loses the count.
- A crash between the park and the `parked: true` write parks again on the first identical attempt after unpark.
- Not measured: real GitHub park from verify, Cursor, Codex, cost of the two extra fingerprints in no-base mode.
