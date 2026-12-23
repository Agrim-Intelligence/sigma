# Plan 2497: made-up fixture path turns the tracked exposure scan red (small lane)

Goal: the tracked exposure scan of this tree exits 0 again, with the allowlist unchanged and the fixture still
testing that `command_label` drops the install path.

## Files
- modify `tests/test_provable_route.py`, line 102 only: the program path in the fixture.
- not changed: `skills/sigma-loop/scripts/run_receipt.py` (edited only during the control, then restored), the
  exposure allowlist, `tools/readiness/exposure_scan.py`, `CHANGELOG.md`, version files.

## Steps
All commands run from the goal worktree root.

1. Before any edit, run the planned node and see it fail:
   `python3 -m pytest tests/test_readiness_exposure_scan.py::test_the_tracked_scan_of_this_tree_exits_0_with_no_stale_allowlist_entry`
   Expected: 1 failed, the one finding being rule `absolute-home-path` in `tests/test_provable_route.py` line 102.
2. Record that red with `loop.py red <sdlc> 2497`.
3. On line 102, replace the program path (the first element of `command`) with `/opt/someone/bin/codex`. Keep the
   arguments `exec -` and both assertions.
4. Re-run the node from step 1. Expected: 1 passed.
5. Run `python3 -m pytest tests/test_provable_route.py`. Expected: 17 passed, none skipped.
6. Control (the fixture still tests what it tested):
   - In `command_label`, temporarily replace `os.path.basename(str(command[0]))` with `str(command[0])`.
   - Run `python3 -m pytest tests/test_provable_route.py::test_a_process_route_is_named_by_its_argv_without_the_install_path`.
     Expected: 1 failed on the first assertion, the label showing the full `/opt/...` path.
   - Restore the line, run `git diff --exit-code -- skills/sigma-loop/scripts/run_receipt.py` (expected: exit 0), and
     run the same test again (expected: 1 passed).
7. Run `git status --short` and `git diff --stat`. Expected: the only source change is one line in
   `tests/test_provable_route.py`. No commit or stage here; `work.py commit` is the orchestrator's.

## Changelog and version
None planned. The release script `tools/release_notes.py` reads `CHANGELOG.md` only when a release is cut, the
changelog tests found pin existing entries, and no rule requiring an entry or a bump for a test-only change was
found in `CONTRIBUTING.md`, `AGENTS.md`, `docs/agent-rules-detail.md` or `tools/`.

## Definition of done
- The planned node was seen failing before the change and passes after it.
- `tests/test_provable_route.py` gives 17 passed, and the step 6 control went red, then green after restoring.
- No test is skipped, disabled or quarantined; the exposure allowlist and `run_receipt.py` have no diff.

## Tests
- `tests/test_readiness_exposure_scan.py::test_the_tracked_scan_of_this_tree_exits_0_with_no_stale_allowlist_entry`

## Test map
- AC-1: `tests/test_readiness_exposure_scan.py::test_the_tracked_scan_of_this_tree_exits_0_with_no_stale_allowlist_entry`
- AC-2: `tests/test_readiness_exposure_scan.py::test_the_tracked_scan_of_this_tree_exits_0_with_no_stale_allowlist_entry`
- AC-3: `tests/test_readiness_exposure_scan.py::test_the_tracked_scan_of_this_tree_exits_0_with_no_stale_allowlist_entry`
