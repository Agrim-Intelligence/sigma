# #2511: shared .sdlc path guard is green and runs on PRs and pushes

Lane: small. All paths are relative to the worktree `.sdlc/work/2511`. No change to the writers,
`tools/readiness/shared_paths.py`, or `tests/test_shared_sdlc_paths.py`; no test skipped or weakened.

Verified at plan time (Linux, Python 3.13.18): `python3 tools/readiness/shared_paths.py check --sigma .
--fixture tests/fixtures/predecessor_written_paths.json` exits 2 with exactly two refusals
(`mutation.py::main` on `.sdlc/config.json`, `launchers.py::announce_once` on `.sdlc/state`), 68 s.
`mutation.py::main` opens config.json for reading only; `announce_once` creates `state/` and writes
`state/orchestrate-bg-announced`.

## Files
- `tests/fixtures/predecessor_written_paths.json` (modify)
- `tests/test_ci_matrix.py` (modify)
- `.github/workflows/ci.yml` (modify)
- `CHANGELOG.md` (modify)

## Task 1: wiring test first
In `tests/test_ci_matrix.py` (chosen over `tests/test_ci_tiers.py`: it is in `.github/smoke-tests.txt`, so a
PR that removes the job fails the required check; `test_ci_tiers.py` is not and would report it only nightly).
Add `import re`, `validate_shared_paths_job(text)` and these clauses, each with its own assert message:

1. top-level `on:` block has `pull_request:`
2. top-level `on:` block has `push:` with `branches: [main]`
3. job `shared-paths` exists (its block ends at the next two-space job key)
4. job `if:` contains `github.event_name == 'pull_request'`
5. job `if:` contains `github.event_name == 'push'`
6. job `if:` has no `&&` (nothing narrows it)
7. exact line `      - run: python -m pytest tests/test_shared_sdlc_paths.py -q -rs` (anchored: no `-k`,
   `--deselect`, `|| true`)
8. exactly one `if:` in the block (no step-level condition)
9. no `continue-on-error`
10. no `needs:`
11. `timeout-minutes:` present

Tests: `test_ci_runs_the_shared_path_guard_on_pull_requests_and_pushes` and a parametrized
`test_control_shared_path_job_break_is_rejected`, one break per clause, each with `match=` on that clause's
message and `assert broken != text`. The `if:` line is identical in `resource-controls`, so the helper must
replace inside the `shared-paths` block (or inside the `on:` block for clauses 1-2), never the first
occurrence in the file.

Run `python3 -m pytest tests/test_ci_matrix.py -q`: the new main test fails with "shared-paths job missing"
(the job does not exist yet). That is the first red node. The controls are red-owed for the same reason.

## Task 2: CI job
`.github/workflows/ci.yml`, new job placed directly after `resource-controls`, before `onboarding-control`:

```yaml
  shared-paths:
    # #2511: the guard of #347 ran only in the weekly `full` tier (nightly ignores it for cost, see SLOW), so a
    # break landed green. Its own job so the required job does not grow; not a required check until the owner
    # adds it. Runtime on a GitHub runner is unmeasured (about 4 to 5 minutes serial on a 4-CPU Linux box).
    if: ${{ github.event_name == 'pull_request' || github.event_name == 'push' }}
    runs-on: ubuntu-latest
    timeout-minutes: 15
    steps:
      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262 # v4
      - uses: actions/setup-python@a26af69be951a213d495a4c3e4e4022e16d87065 # v5
        with:
          python-version: "3.12"
      - run: python -m pip install --upgrade pip pytest pytest-xdist
      - run: python -m pytest tests/test_shared_sdlc_paths.py -q -rs
```

Constraints checked:
- `tests/test_regression_ci.py::job` slices from `regression-control` to `onboarding-control`, so the new
  job's non-comment lines are inside it: they must not contain `gh ` (note "through " matches), `claude `,
  `secrets.`, `ANTHROPIC`, `--record`, `--strict`, or `push` before that slice's first `steps:` (the slice's
  first `steps:` is regression-control's, so the new `if:` is safe).
- `test_repo_settings_doc.py`: the only required check stays `test`. Permissions stay the workflow's
  `contents: read`. Actions reuse the pins already in the file. No `ci_shard.py` line, no `- os:` entry.
- xdist is installed because `tests/conftest.py` defines an xdist hook; the run is serial (each worker would
  repeat the 68 s scan).

In the `nightly` job, above `env:` (NOT inside the folded `SLOW: >-` value):
```yaml
    # tests/test_shared_sdlc_paths.py is in SLOW for cost only; it runs on every PR and push in job
    # `shared-paths` and weekly in `full`. (#2511)
```
Also add one line to the header tier list: `shared-paths -- PRs and pushes; the shared .sdlc path guard. Not a
required check.`

Then `python3 -m pytest tests/test_ci_matrix.py tests/test_ci_tiers.py tests/test_regression_ci.py
tests/test_ci_macos_workers.py tests/test_heaviest_first_2372.py tests/test_launch_ci_cells.py
tests/test_repo_settings_doc.py tests/test_coverage_record.py tests/test_golden_verify.py
tests/test_sensitive_paths.py tests/test_cloud_setup_script.py -q`: all pass.

## Task 3: registry entries
`tests/fixtures/predecessor_written_paths.json` (edit so `json.dumps(indent=1)` formatting is preserved):
- entry `.sdlc/config.json`: insert `skills/sigma-loop/scripts/mutation.py::main` in `vetted_writers`
  (before `resource_guard.py::_record`, sorted); append to `reason`: "Vetted #2511: mutation.py::main only
  READS config.json (open for reading, then json.load); the literal backstop flags the open call. It does not
  write config.json."
- entry `.sdlc/state`: insert `skills/sigma-orchestrate/scripts/launchers.py::announce_once` in
  `vetted_writers` (sorted position); append to `reason`: "Vetted #2511: launchers.py::announce_once makes
  the state directory and writes only .sdlc/state/orchestrate-bg-announced (a once-per-project marker), a file
  the predecessor never writes."

Red before (already, on the base tree): `python3 -m pytest
"tests/test_shared_sdlc_paths.py::test_guard_passes_on_this_repository" -q` fails with the two refusals.
Green after: `python3 -m pytest tests/test_shared_sdlc_paths.py -q -rs` gives 26 passed, 0 skipped.

Controls on the documented gesture (`docs/launch/shared-sdlc-paths.md`), about 70 s each, restoring the
fixture after each:
- remove only the `mutation.py::main` line: exit 2, exactly that one refusal;
- remove only the `announce_once` line: exit 2, exactly that one refusal;
- both present: exit 0.

## Task 4: CHANGELOG
Bullet under `## Unreleased`: "**The shared `.sdlc` path guard passes again and runs on pull requests
(#2511)**: two writers vetted (one read-only, one Sigma-only marker); new CI job `shared-paths`, not a
required check." No version bump.

## Alternatives weighed for AC-3
- Smoke set: would be required at once, but adds about 4 minutes to a job targeting 5-10 (measured about 7).
- Dropping the `SLOW` ignore: nightly only, not PRs; forces matching edits to `tools/cloud/setup.sh`, its
  README and test (six ignores), and changes the verify approval hash.
- A step in `resource-controls`: shares a 15-minute limit and mislabels the failure.
- Path filter: needs per-job diff logic; the guard scans all of `skills/` and `hooks/`.
- Comment only next to the ignore: AC-3 allows it only when the file cannot run; it can.

## Tests
- `tests/test_ci_matrix.py::test_ci_runs_the_shared_path_guard_on_pull_requests_and_pushes`
- `tests/test_ci_matrix.py::test_control_shared_path_job_break_is_rejected`

## Test map
- `tests/fixtures/predecessor_written_paths.json`: `tests/test_shared_sdlc_paths.py`
- `.github/workflows/ci.yml`: `tests/test_ci_matrix.py`, `tests/test_ci_tiers.py`, `tests/test_regression_ci.py`, `tests/test_ci_macos_workers.py`, `tests/test_heaviest_first_2372.py`, `tests/test_launch_ci_cells.py`

## Definition of done
- AC-1: `python3 -m pytest tests/test_shared_sdlc_paths.py -q -rs` gives 26 passed, 0 skipped; `git diff`
  shows that file unchanged. "On main" is confirmed only after merge (the PR's merge commit run of
  `shared-paths`, then the push run).
- AC-2: the documented gesture exits 0; both per-line controls seen red.
- AC-3: job `shared-paths` present, comment beside `SLOW`, wiring test green and every one of its 11 clause
  breaks red for its own message (also delete each assert once, or confirm by `match=`, so no clause is
  carried by another). The PR's `shared-paths` run is observed green and its duration recorded; until then
  "runs in CI" is not measured.

## Risks
- `shared-paths` can be red without blocking a merge until the owner makes it required.
- Scan time grows with the repo; the control tests run two scans and the weekly tier has a 300 s per-test
  limit (about 134 s here).
- A `ci.yml` edit will be flagged by the sensitive-paths comment (#2503); expected.
- The weekly run has another failure (`test_readiness_exposure_scan.py`), outside this goal.
