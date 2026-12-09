# Plan: #2429 test_dep_recorder assumes .git is a directory; fails in a git worktree

Inputs: issue #2429, `.sdlc/research/2429.md` (BR-1..BR-3), `.sdlc/acceptance/2429.md`. Lane: small.

## Files
- `tests/test_dep_recorder_worktree.py` (new): the worktree test, in its own file because the test-first gate binds red to whole-file bytes and the fix edits `test_dep_recorder.py`.
- `tests/test_dep_recorder.py` (modify): resolve the git directory with `git rev-parse --absolute-git-dir` before opening `HEAD`; 
- `CHANGELOG.md` (modify): one line under `## Unreleased`.

## Behaviour
1. In a normal clone the test reads `<git-dir>/HEAD` and the edge list is still `["CHANGELOG.md"]`.
2. In a linked worktree, where `<root>/.git` is a file, the same test passes.
3. The new test builds its own throwaway repository under `tmp_path` (never the checkout's), commits the two recorder test files into it, adds a linked worktree, runs the one test there in a clean environment, and removes the worktree.

## Tasks
1. Write `test_the_git_ignored_read_test_passes_in_a_linked_worktree` first; run it against the unfixed test file and watch it fail with `NotADirectoryError`.
2. Replace `root / '.git/HEAD'` with the resolved git dir in the probe action; run both tests green.
3. Changelog line.

## Definition of done
- `python -m pytest tests/test_dep_recorder.py -q` is green in the checkout.
- Reverting the probe-action change turns only the new worktree test red.

## Tests
- `tests/test_dep_recorder_worktree.py::test_the_git_ignored_read_test_passes_in_a_linked_worktree`
- `tests/test_dep_recorder.py::test_writes_outside_paths_temp_and_git_are_ignored`

## Test map
- AC-1: tests/test_dep_recorder_worktree.py::test_the_git_ignored_read_test_passes_in_a_linked_worktree
- AC-2: tests/test_dep_recorder_worktree.py::test_the_git_ignored_read_test_passes_in_a_linked_worktree
- AC-3: tests/test_dep_recorder.py::test_writes_outside_paths_temp_and_git_are_ignored
- AC-4: tests/test_dep_recorder.py::test_writes_outside_paths_temp_and_git_are_ignored

## Reuse
- RU-1: `git rev-parse --absolute-git-dir` through `subprocess` (stdlib), used in the probe action at `tests/test_dep_recorder.py:105`.

## Risks
- Plan-review round 1 refinements carried in: stub CHANGELOG.md in the throwaway repo; GIT_* variables stripped and identity/gpgsign set; the test asserts `.git` is a file and prints the inner stderr; the git dir is resolved in the outer test with `git -C <ROOT> rev-parse --absolute-git-dir` and interpolated into the probe action.
- Revision after the first red: the existing test is NOT pinned. `loop.py red` runs in the goal worktree, where the existing test fails on the base (that is the bug), so a pin is refused (`a pinned test did not pass`).
- In a worktree the resolved git dir lies outside the repository, so the read is dropped by the outside-repository rule, not by `_SKIP_PARTS`; the test then proves less about `.git` skipping there. The clone case still proves it.
- The worktree test needs `git` on PATH; it fails loudly when absent rather than skipping.
- Revision after the first verify: `work.py pr` refused (red bound to whole-file bytes, and the fix is in the same file as the new test), so the new test moved to its own file.
