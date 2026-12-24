# #2506 Plan: scan the missing manifest types; refuse an accepted-record change at merge

All paths are relative to the worktree `.sdlc/work/2506` (base f276b17). Lane: medium. No commit step (`work.py commit` is the only one).

## Scope decisions

- Scan `requirements.in`-style files, `*.versions.toml`, `Directory.Packages.props`, `Containerfile`, UTF-16, and fix the BOM first-line miss.
- Kubernetes manifests stay not scanned, and the docs say so.
- `merge()` refuses an accepted-record change before the `auto_merge: off` return, on the vetted head, after fetching. It fails closed. `pr` behaviour is unchanged apart from sharing the fetch helper.
- No new config key, no new `gh issue|pr|project|label` site, no version bump.

## Files

- `skills/sigma-loop/scripts/infra_scan.py`: matcher, pathspecs, NUL and BOM handling, docstring.
- `skills/sigma-loop/scripts/risk-detect.sh`: untracked UTF-16 in the new-infra feed only.
- `skills/sigma-loop/scripts/work.py`: fetch helper, `_adr_record_refusal` merge mode, `merge()` call, gate table rows, docstrings.
- `tests/test_infra_scan.py`, `tests/test_adr_pr_refusal.py`: new tests.
- `tests/test_no_autonomous_feature_branch_deletion.py`, `tests/test_merge_runner_killed.py`: required updates.
- `docs/architecture-doc.md`, `docs/enforcement.md`, `docs/configuration.md`, `CHANGELOG.md`.

## Task 1: scan the added types and encodings (AC-1, AC-3)

1. Write the Task 1 tests in `tests/test_infra_scan.py`. Write fixtures as explicit bytes (`write_bytes`). Run them and see red (pins stay green).
2. `infra_scan.py`:
   - `_PYTHON` gains `*requirements*.in`, `constraints*.in`.
   - `_is_python` accepts `.in` as well as `.txt` under `requirements/`; `pathspecs()` gains `**/requirements/*.in`.
   - `_MANIFESTS` gains `*.versions.toml`, `Directory.Packages.props`.
   - `_IMAGE_FILES` gains `Containerfile*`, `*.Containerfile`, `*.containerfile`.
   - `_sections`: `text.replace("\0", "")` before `split("\n")`; strip leading `\ufeff` and `\ufffd` from the content of both added and removed lines.
3. `risk-detect.sh`: a flag set only inside `infra_hits` makes the untracked loop of `emit_combined_diff` (a) skip the `grep -Iq .` binary test and (b) feed `awk` from `tr -d '\000' < file`. The general content scan is unchanged. The tracked-diff pipe needs nothing, because it goes to Python with NULs intact.
4. Run green: `python -m pytest tests/test_infra_scan.py tests/test_new_infra_gate.py tests/test_risk_detect.py`.

Controls (break one at a time, see red, restore):

| Break | Test that goes red |
| --- | --- |
| each new glob in `_PYTHON`, `_MANIFESTS`, `_IMAGE_FILES` | its own case of `test_the_added_manifest_types_hit` (one case per glob, including `constraints.in`, `x.Containerfile`, `x.containerfile`) |
| `.in` in `_is_python` | the `requirements/base.in` case |
| `**/requirements/*.in` in `pathspecs()` | `test_the_added_types_are_found_through_real_git` |
| NUL strip | BOM-less UTF-16 cases of `test_utf16_manifests_are_read` |
| `\ufffd` strip | the UTF-16-with-BOM `Dockerfile` case (`FROM` on line 1; package tokens skip a BOM anyway, so a manifest case cannot catch this) |
| `\ufeff` strip | `test_a_utf8_bom_does_not_hide_the_first_line` |
| strip on removed lines only | `test_dropping_a_bom_is_not_a_new_dependency`: a `Dockerfile` whose BOM-prefixed `FROM redis:7` becomes `FROM redis:8` (must be an image file) |
| `tr -d` | `test_risk_detect_reads_an_untracked_utf16_manifest`. GNU awk keeps NULs and Python strips them, so this break may stay green on Linux. Then record `tr` as a BSD-awk-only guard, UNMEASURED on macOS, and do not claim it as proven |
| the `grep -Iq` skip | `test_risk_detect_reads_an_untracked_utf16_manifest` |

## Task 2: the merge refuses an accepted-record change (AC-2, AC-3)

Tests go in `tests/test_adr_pr_refusal.py`. They use the existing `_world` (real git, bare origin) and a new `_merge` helper: real `git` for every git call, `test_work`'s fake `gh` handlers for PR 7 (`_view(head=<real HEAD>)`, `_perm()`, protected base), `require_review: "off"`, and a call log. Assert on the returned line and on the absence of a merge PUT and of `gh pr merge`.

1. Write the tests; run; see red.
2. Add `_fetch_tracking(path, remote, branch, run)`: `git fetch <remote> +refs/heads/<b>:refs/remotes/<remote>/<b>`, retried once (parallel slots share the refs, so a ref-lock clash is expected and the fetch is idempotent); the second failure raises. Use it in `_decision_answer_refusal` too, keeping its refusal text.
   - Both halves are needed, measured with git 2.56.1: without `+` a force-pushed base is rejected (exit 1); without the destination a narrowed clone writes only `FETCH_HEAD`.
3. `_adr_record_refusal(sdlc_dir, rec, run, merge_head=None)`. With `merge_head=None` it behaves exactly as today. With a sha:
   - Fetch `rec["base"]` first, before the diff. This also happens when no record is touched.
   - Use `refs/remotes/<remote>/<base>` (full name, so a local branch called `origin/main` cannot shadow it) and `merge_head` in place of `HEAD` for the diff, merge-base and blob specs.
   - When a record is touched, fetch the default branch (skip if it equals the base) before `rev-parse --verify` and the blob reads.
   - Messages say `(nothing merged)`; the refusal says a person merges that PR, not `work.py merge`; cannot-tell says to re-run `work.py merge` once, then park.
4. `merge()`: directly after `if not rok: return ...` and before `ratchet_skipped` / `chosen == OFF`:
   - `head = (ci["head_sha"] or "").strip()`; empty returns `PARK: {_PARK_NO_REMOTE_HEAD}`.
   - `refused = _adr_record_refusal(sdlc_dir, rec, run, merge_head=head)`; if set, return `"PARK: " + refused`.
   - This one site covers all four outcomes: the off return, the CCR arm, the `--auto` arm and the REST merge. It runs after `gate()`/`_reconcile_behind`, so it sees the rebased head.
5. Required updates:
   - `test_no_autonomous_feature_branch_deletion.py`: the `("work.py", "_decision_answer_refusal", "colon_refspec")` row becomes `_fetch_tracking`. Comment: fetch only; the destination is a remote-tracking ref.
   - `test_merge_runner_killed.py`: its worktree is a `git init` with no remote, so the new fetch fails and the merge parks. Add a bare `origin` and push `main` in that fixture. Do not weaken the refusal.
6. Run green: `python -m pytest tests/test_adr_pr_refusal.py tests/test_decision_gates.py tests/test_work.py tests/test_merge_runner_killed.py tests/test_no_autonomous_feature_branch_deletion.py`.

A scratch copy with a minimal fetch-and-check in `merge()` ran the 52 merge-touching test files: 4654 passed, 3 skipped, 2 failed, and the 2 were exactly the files in step 5. The fixture fix then passed (20 tests). That run had no `_fetch_tracking` or `merge_head`, so re-run after implementing.

Controls (one at a time):

| Break | Test that goes red |
| --- | --- |
| delete the call in `merge()` | `test_merge_refuses_a_branch_that_accepts_a_record` (both cases) |
| move the call below the `OFF` return | its `off` case only |
| delete the base fetch | `test_merge_judges_the_base_fetched_now` |
| move the base fetch after the diff (order weakened to membership) | same test |
| delete the default fetch | `test_merge_judges_the_default_branch_fetched_now` |
| move the default fetch after the blob read | same test |
| drop `+` | `test_merge_accepts_a_force_pushed_base` |
| drop the refspec destination | `test_merge_updates_the_tracking_ref_in_a_narrowed_clone` |
| `head = "HEAD"` | `test_merge_judges_the_vetted_head_not_a_later_commit` |
| leave `HEAD` in merge-base only | same test, by its assertion that no diff or merge-base argv holds `HEAD` |
| short `<remote>/<base>` name | `test_merge_is_not_fooled_by_a_local_branch_named_like_the_tracking_ref` |
| swallow the fetch error | `test_merge_refuses_when_a_fetch_fails` (base and default cases) |
| remove the retry | `test_merge_retries_one_failed_fetch` |

Scenarios:

- **Stale base:** record accepted on origin's base; the goal merges that commit, then deletes the record; reset `refs/remotes/origin/main` to the older commit. A stale diff is empty.
- **Stale default:** feature base holds a proposed record; main accepts it from a second clone without a local fetch; the goal edits it.
- **Vetted head:** the branch accepts a record; the runner commits its removal at the first fetch, after `gate()` has read `HEAD`.

## Task 3: docs and tables (AC-1, AC-2)

- `docs/architecture-doc.md`:
  - Limits: list the new names as read, UTF-16 and BOM included.
  - Keep "Kubernetes manifests and Helm `templates/` are not read" and lockfiles. Delete the old "Also not read" sentence.
  - Note that a version alias such as `redis = "5"` in a versions TOML hits.
  - "Who accepts": `work.py pr` and `work.py merge` both refuse. Replace "Merge and later pushes are not re-checked" with the residuals below.
- `work.py` `ENFORCEMENT_GATES` and the mirrored `docs/enforcement.md` rows:
  - Record gate: covers `pr` and `merge()`; merge fetches, `pr` judges refs as of the last fetch; list what is not checked.
  - New-infra row: add Containerfiles.
- `docs/configuration.md` `architecture.system_root` row: add merge.
- `CHANGELOG.md` `## Unreleased`: one bullet, plus "Before you upgrade": `work.py merge` now runs `git fetch`, and parks when it fails, even in a repository with no records and with `auto_merge: off`.
- Docstrings of `infra_scan.py`, `_adr_record_refusal`, `merge()`.
- Run: `python -m pytest tests/test_enforcement_table.py tests/test_doc_claims.py tests/test_architecture_doc.py tests/test_write_surface.py tests/test_no_direct_gh.py tests/test_no_direct_gh_prose.py tests/test_script_help.py`.
- Control for the docs test: remove the Kubernetes sentence, then separately one new name; red each time.

## Definition of done

| AC | Proof |
| --- | --- |
| AC-1 | Task 1 tests green; `test_the_docs_name_what_is_read_and_not_read` green |
| AC-2 | Task 2 tests green: no merge, arm or "left for a human" line on a record change |
| AC-3 | every row of both control tables seen red (the `tr` row reported as observed), listed in the PR body |

Then run `verify.command` (the full suite) with no test skipped or disabled by this change. No paid model runs.

## Tests

- `tests/test_infra_scan.py::test_the_added_manifest_types_hit`
- `tests/test_infra_scan.py::test_the_added_types_are_found_through_real_git`
- `tests/test_infra_scan.py::test_utf16_manifests_are_read`
- `tests/test_infra_scan.py::test_a_utf8_bom_does_not_hide_the_first_line`
- `tests/test_infra_scan.py::test_dropping_a_bom_is_not_a_new_dependency`
- `tests/test_infra_scan.py::test_risk_detect_reads_an_untracked_utf16_manifest`
- `tests/test_infra_scan.py::test_the_docs_name_what_is_read_and_not_read`
- `tests/test_infra_scan.py::test_a_kubernetes_manifest_is_not_scanned` pin: the documented limit, already true on the base
- `tests/test_adr_pr_refusal.py::test_merge_refuses_a_branch_that_accepts_a_record`
- `tests/test_adr_pr_refusal.py::test_merge_judges_the_base_fetched_now`
- `tests/test_adr_pr_refusal.py::test_merge_judges_the_default_branch_fetched_now`
- `tests/test_adr_pr_refusal.py::test_merge_judges_the_vetted_head_not_a_later_commit`
- `tests/test_adr_pr_refusal.py::test_merge_is_not_fooled_by_a_local_branch_named_like_the_tracking_ref`
- `tests/test_adr_pr_refusal.py::test_merge_refuses_when_a_fetch_fails`
- `tests/test_adr_pr_refusal.py::test_merge_updates_the_tracking_ref_in_a_narrowed_clone`
- `tests/test_adr_pr_refusal.py::test_merge_accepts_a_force_pushed_base` pin: merge succeeds on the base, which fetches nothing
- `tests/test_adr_pr_refusal.py::test_merge_retries_one_failed_fetch` pin: merge succeeds on the base, which fetches nothing

## Test map

- AC-1: `tests/test_infra_scan.py::test_the_added_manifest_types_hit`, `tests/test_infra_scan.py::test_the_docs_name_what_is_read_and_not_read`, `tests/test_infra_scan.py::test_utf16_manifests_are_read`
- AC-2: `tests/test_adr_pr_refusal.py::test_merge_refuses_a_branch_that_accepts_a_record`, `tests/test_adr_pr_refusal.py::test_merge_judges_the_vetted_head_not_a_later_commit`
- AC-3: `tests/test_adr_pr_refusal.py::test_merge_judges_the_base_fetched_now`, `tests/test_infra_scan.py::test_the_added_types_are_found_through_real_git`

## Residuals (state in docs and the PR body)

- An armed auto-merge (`--auto` or CCR) stays armed through a later push by a writer, and that head is not re-checked. A record park does not disarm an earlier arm. GitHub's behaviour here is UNMEASURED. Branch protection or CI is the only stop.
- Not checked: `feature/<unit>` landing paths (`feature_land_merge`, `sigma-rebase/verify_merge`, Slack `--unsafe-merge`), and any merge by a person or host.
- `merge_design` is not changed. It accepts only the goal's two design files, but its file list carries only the new path of a rename, so a contrived record-to-design-file rename would pass.
- A PR retargeted on GitHub is judged against `rec["base"]`. A base or default that moves between the fetch and GitHub's merge is not seen.
- A repository-URL `system_root` skips ADRs (PDRs are still checked).
- A person accepting a record on a goal PR makes `merge` park; they merge by hand (intended).
- A fetch that prompts for credentials has no timeout, as with the other fetches in `work.py`.
- A shallow clone with no merge base refuses. A stale D/F tracking ref makes the fetch fail; `git remote prune <remote>` clears it.

## Recovery and scale

Every new refusal is cleared by fixing its cause and re-running `work.py merge`; no state is written. Cost is one `git fetch` per merge (two, plus one `gh` read, when a record is touched). It grows with the new objects on those branches, not with repository file count. Not timed. Scan cost still grows only with changed named files.
