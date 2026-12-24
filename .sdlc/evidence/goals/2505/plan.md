# #2505 plan: unreadable config or layout is refused, never reported as zero records

Goal worktree: `.sdlc/work/2505`. Research: `.sdlc/research/2505.md`. Python 3.9, stdlib.

## Decisions (where this differs from research)
- No `core.worktree` step. One walk-up with a same-common-dir check covers all three layouts.
- Every existing `.git`-named layout keeps its current answer (main checkout config, else `main/.sdlc` = default).
- No change to `records_folder`: `pdr_folder` already refuses an unreadable config first, and the gate's `scan` now does.
- A malformed `new_infra` override fails `check` and the review gate **with or without hits**. A broken `extend` with
  other, covered hits would otherwise still pass with exit 0, and one condition fewer is one control fewer.
  `detect` keeps warn-and-continue (advisory; pinned by `test_a_malformed_override_is_named_and_excludes_nothing`).
- A nested project's project-relative records are refused, not read (top-level-relative stays the contract).

## Files
- `skills/sigma-loop/scripts/decisions.py`: `owning_sdlc`, the nested-project refusal, its two CLI callers, COST text.
- `skills/sigma-loop/scripts/infra_scan.py`: strict overrides in `scan`; pass the start dir to `owning_sdlc`; docstrings.
- `tests/test_decisions.py`, `tests/test_new_infra_gate.py`, `tests/test_infra_scan.py`: new tests only.
- `docs/configuration.md` (the "named on stderr and ignored" line), `docs/architecture-doc.md`, `CHANGELOG.md`
  `## Unreleased` with a "Before you upgrade" note. No version bump.

## Task 1: find the owning `.sdlc` (cases 1a-1c, case 2 selection)
Write the tests (below), see red, then replace `decisions.owning_sdlc(start)`:

1. `rev-parse --git-dir --git-common-dir --show-toplevel` (via `_git`); paths joined to `start`, then `realpath`.
   On `CannotTell`: if `start` or any parent holds `.git`, re-raise; else return `start/.sdlc`.
2. `nearest(dir, root)`: first of `dir` .. `root` holding `.sdlc/config.json`.
3. Not linked (git-dir == common): `nearest(start, top)` or `top/.sdlc`.
4. Linked:
   a. common is named `.git`: `nearest(main/<start relative to top>, main)`, `main = dirname(common)`.
   b. else the first parent of `top` (never `top` itself) holding `.sdlc/config.json` whose git common dir equals
      ours (a candidate git cannot read is skipped).
   c. else common named `.git`: `main/.sdlc`.
   d. else `top/.sdlc` if it has `config.json` (bare-repo setups).
   e. else raise `CannotTell("cannot tell which checkout owns this worktree; pass --sdlc <project>/.sdlc")`.

Callers: `decisions.main` and `infra_scan._check`/`_detect` pass `--repo-root` or `os.getcwd()` as `start`
(record reads still use the top level). `--sdlc` still wins.

## Task 2: nested project, project-relative records (case 2 reading)
- `_prefix(sdlc_dir)`: `rev-parse --show-prefix` in `sdlc_dir`'s parent; `""` when no `.git` exists at or above it.
  Git failing otherwise is `CannotTell`.
- `_refuse_nested(repo_root, sdlc_dir, ref, folders)`: when the prefix is non-empty and `_probe` finds a record in
  `prefix + folder` at `ref`, raise `CannotTell` saying to set `system_root` / `product.decisions_dir` to the
  top-level path.
- Call it in `binding` (ADR folder) and `accepted` (both folders). In `default_ref`, add the prefixed folders to the
  list both `_probe` calls search, so the "nothing binds" exit raises instead of returning empty.

## Task 3: broken overrides refuse (case 3)
`_overrides` returns `(extend, exclude, problem)` without printing. `catalog` prints the existing warning when there
is a problem (keeps `detect`). `scan` raises `CannotTell(problem)` before diffing. A missing config is no problem.

## Task 4: coverage pins (AC-2, AC-3), then docs and CHANGELOG
Add the pinned tests; they are green on the base, so each is proven by the break listed for it.

## Controls (break each alone, see the named test fail, restore; record the result)
| Break | Test that must go red |
|---|---|
| treat every checkout as linked (step 3) | `test_a_separate_git_dir_main_checkout_without_config_reads_the_default` |
| treat none as linked | `test_every_layout_reads_the_owning_config_from_a_goal_worktree` |
| 4a: drop the `.git` name check | `test_a_worktree_outside_a_separate_git_dir_project_is_refused` (decoy config beside the git dir) |
| 4c: drop the `.git` name check | same test (no decoy part: exit 0 instead of 2) |
| 4a: ignore the relative path | `test_an_outside_worktree_of_a_nested_project_reads_its_config` |
| 4b: include `top` itself | `test_every_layout_reads_the_owning_config_from_a_goal_worktree` (worktree holds a decoy config) |
| 4b: drop the common-dir equality | `test_a_worktree_inside_an_unrelated_project_is_refused` |
| 4d removed | `test_a_bare_repository_worktree_reads_its_own_config` |
| 4e: return `top/.sdlc` | `test_a_worktree_outside_a_separate_git_dir_project_is_refused` |
| step 1: always fall back | `test_detect_refuses_when_git_fails_beside_a_git_entry` |
| step 1: fallback returns `".sdlc"` | `test_owning_sdlc_without_git_is_the_start_directory` |
| step 2: look at `top` only | `test_a_nested_project_with_project_relative_records_is_refused` (it asserts the extend hit) |
| `_refuse_nested` not called in `binding` | `test_a_nested_project_with_project_relative_records_is_refused` |
| not called in `accepted` | `test_brief_refuses_a_nested_projects_unread_records` |
| `default_ref` probe without the prefix | `test_an_unsettled_default_refuses_a_nested_projects_records` |
| `scan` ignores the problem | `test_check_refuses_a_malformed_override`, `test_the_gate_refuses_a_malformed_override` |
| drop `b"100755"` in `_read_folder` | `test_an_executable_record_binds` |
| drop `b"100755"` in `_tree_holds_record` | `test_an_executable_record_is_seen_by_the_probe` |

Also run case 3 on the documented gesture (`cd <worktree>; infra_scan.py check --base origin/main`) with the fix
reverted and applied, and the research table's six rows end to end.

Test notes: assert exit codes and output (subprocess), not `pytest.raises`, so a red is an assertion. The layout test
is parametrised over `--separate-git-dir`, submodule and symlinked `.git`, and checks both `decisions.py binding`
(lists the record) and `infra_scan.py check` (exit 1 on the `extend` name).

## Tests
- `tests/test_decisions.py::test_every_layout_reads_the_owning_config_from_a_goal_worktree`
- `tests/test_decisions.py::test_a_separate_git_dir_main_checkout_without_config_reads_the_default` pin: unchanged behaviour
- `tests/test_decisions.py::test_a_worktree_outside_a_separate_git_dir_project_is_refused`
- `tests/test_decisions.py::test_an_outside_worktree_of_a_nested_project_reads_its_config`
- `tests/test_decisions.py::test_a_worktree_inside_an_unrelated_project_is_refused`
- `tests/test_decisions.py::test_a_bare_repository_worktree_reads_its_own_config` pin: unchanged behaviour
- `tests/test_decisions.py::test_owning_sdlc_without_git_is_the_start_directory` pin: untested existing fallback
- `tests/test_decisions.py::test_a_nested_project_with_project_relative_records_is_refused`
- `tests/test_decisions.py::test_brief_refuses_a_nested_projects_unread_records`
- `tests/test_decisions.py::test_an_unsettled_default_refuses_a_nested_projects_records`
- `tests/test_decisions.py::test_an_executable_record_binds` pin: untested 100755 clause
- `tests/test_decisions.py::test_an_executable_record_is_seen_by_the_probe` pin: untested 100755 clause
- `tests/test_infra_scan.py::test_detect_refuses_when_git_fails_beside_a_git_entry`
- `tests/test_new_infra_gate.py::test_check_refuses_a_malformed_override`
- `tests/test_new_infra_gate.py::test_the_gate_refuses_a_malformed_override`
- `tests/test_new_infra_gate.py::test_check_applies_extend_and_exclude_from_a_goal_worktree` pin: AC-3 coverage of existing behaviour

## Test map
- AC-1: `tests/test_decisions.py`, `tests/test_new_infra_gate.py`, `tests/test_infra_scan.py`
- AC-2: `tests/test_decisions.py`
- AC-3: `tests/test_new_infra_gate.py`

## Done when
`$HOME/.sigma-venv312/bin/python -m pytest tests/test_decisions.py tests/test_decision_records.py
tests/test_new_infra_gate.py tests/test_infra_scan.py tests/test_decision_gates.py tests/test_adr_pr_refusal.py` is
green, every planned non-pin test was recorded assertion-red first, and every control above was seen red.
