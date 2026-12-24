# Plan 2503: flag pull requests that change agent or CI configuration

Source: `.sdlc/research/2503.md`, `.sdlc/acceptance/2503.md`. All paths relative to the goal worktree.

A `pull_request_target` workflow runs one stdlib script from the default branch. The script lists the PR's
files over the API, and on a hit posts or edits one comment naming them. The job stays green on a hit
(`work.py` parks on any failing check). Head code is never checked out or run.

## Files

- create `.github/workflows/sensitive-paths.yml`: trigger, permissions, one checkout, one run line.
- create `tools/sensitive_paths.py` (SPDX header): owns the path rules, the rendering and the comment.
  It hides the API paging behind `main()`; the `gh` call is passed in (`run=`) for tests. One module:
  one rule set, one reason to change.
- create `tests/test_sensitive_paths.py`
- modify `.github/smoke-tests.txt` (else the tests run only nightly)
- modify `tools/readiness/write_surface.py` (`_metadata` entries) and `docs/launch/write-surface.json`
- modify `docs/threat-model.md`, `CONTRIBUTING.md`, `CHANGELOG.md` (`## Unreleased`; no version bump)

## Contract

**Path rules** (`classify(path) -> str | None`; every segment casefolded):
- `name`: last segment in `agents.md`, `claude.md`, `gemini.md`, `.mcp.json`.
- `dir`: any segment, the last included, in `.claude`, `.cursor`, `.cursor-plugin`, `.codex`, `.gemini`,
  `.vscode`, `hooks`.
- `workflows`: the first two segments are `.github`, `workflows` (root only).

`.claude-plugin/` and `.codex-plugin/` are not in the issue's list and are NOT added; the docs name them.

**Which files:** every entry of `pulls/N/files`, whatever its `status`, checking `filename` and
`previous_filename`. This includes `removed` entries: a superset of the goal's "added, changed or renamed",
because removing a hook or workflow matters as much. The docs say so.

**API** (through `gh api`, `subprocess.run` with a timeout, no retry):
- GET `repos/{repo}/pulls/{n}` for `changed_files`.
- GET `repos/{repo}/pulls/{n}/files?per_page=100&page=k`, until a short page or page 30 (the API's 3000 files).
- GET `repos/{repo}/issues/{n}/comments?per_page=100&page=k`, ALL pages until a short one (or until the
  marker comment is found).
- Write with two calls whose argv holds the literals `"gh", "api", "--method", "POST"` and `..."PATCH"`
  (each in its own call, so the write-surface scanner sees them), body as JSON on stdin (`--input -`).
- Any non-zero exit, timeout or bad JSON: one line on stderr and a non-zero exit. Never "no flag".

**Comment:** first line `<!-- sigma-sensitive-paths -->`. "Ours" means body starts with the marker AND
`user.login == "github-actions[bot]"`. Cases:

| hits | listing | our comment | action | exit |
|---|---|---|---|---|
| some | complete | none / present | POST / PATCH if the body differs | 0 |
| none | complete | none | nothing | 0 |
| none | complete | present | PATCH "no listed paths remain" if the body differs | 0 |
| any | `len(listed) != changed_files` | any | POST or PATCH "incomplete, not fully checked" plus any hits | 1 |

**Hostile names:** `html.escape(name.encode("unicode_escape").decode("ascii"))`, inside `<pre>`, one entry
per line, a rename as `old -> new`. Each line is cut at 1000 characters; lines are added while the body is
under 60000 characters, then `and K more not shown`. The same body goes to `GITHUB_STEP_SUMMARY` when set.
Log lines are printed as `- <escaped>` with every `#` written as `\x23`: the runner trims leading
whitespace before `::` and matches `##[` anywhere, so indenting alone is not enough.

**Workflow:**
- `on: pull_request_target: types: [opened, synchronize, reopened, edited]` (`edited` covers a base change;
  it also fires on title or body edits, which costs a few API reads). No action filter.
- `permissions: {contents: read, pull-requests: write}`, top level only; `timeout-minutes: 5`; `ubuntu-latest`.
- `concurrency: group: sensitive-paths-${{ github.event.pull_request.number }}`, `cancel-in-progress: false`.
  This departs from research: `_check_verdict` in `work.py` reads a CANCELLED check as failing. Each run
  reads the live file list, so the last one to run is right.
- one step `uses:` the checkout pin copied from `ci.yml`, with
  `ref: ${{ github.event.repository.default_branch }}` and `persist-credentials: false`.
- one step `run: python3 -I tools/sensitive_paths.py`, env `GH_TOKEN: ${{ github.token }}` and
  `PR_NUMBER: ${{ github.event.pull_request.number }}`. No other action, no pip.

**Scale:** per run, 1 + ceil(files/100) (at most 30) + ceil(comments/100) reads and at most 1 write.
**Recovery:** no state outside the one comment; the next PR event or a re-run repairs it.

## Tasks

### Task 1: classifier and reporter
1. Write `tests/test_sensitive_paths.py` (module loaded by path from `tools/`). Expected names are literals
   in the test, never read from the module's constants, or removing a rule would remove its own case.
   - `test_each_listed_path_is_flagged`, parametrized with one case per name: 4 basenames (root and nested),
     7 directory segments (nested file, and the bare segment as last element), workflows. Each has a mixed
     case variant.
   - `test_look_alikes_are_not_flagged`: `docs/claude.md.bak`, `myhooks/x`, `hooks.md`,
     `a/.github/workflows/x`, `.github/ISSUE_TEMPLATE/x`, `.claude-plugin/plugin.json`,
     `.codex-plugin/plugin.json`.
   - `test_rename_is_checked_on_both_names` (old only, new only), `test_removed_file_is_flagged`.
   - `test_hit_posts_one_comment_naming_the_files`, `test_no_hit_posts_nothing`,
     `test_existing_comment_is_edited_not_repeated`, `test_hits_gone_edits_the_old_comment`,
     `test_marker_comment_on_page_two_is_found`, `test_marker_from_another_author_is_ignored`.
   - `test_files_are_read_across_pages` (only hit on page 2), `test_count_mismatch_fails_loudly`,
     `test_api_error_fails_loudly` (for a GET and for a write).
   - `test_hostile_names_are_escaped` (newline, `</pre>`, `@name`, the marker, `::warning`, `##[error]`,
     a lone surrogate; checked in body and log), `test_long_listing_stays_under_the_limit`.
   The fake `run` records each argv and input and answers by URL; an unexpected call raises.
2. Run `python -m pytest tests/test_sensitive_paths.py -q`; see it fail (module absent).
3. Write `tools/sensitive_paths.py` to the contract. Run again; green.
4. Controls, one at a time, each must turn a named test red, then restore: each of the 4 basenames and
   7 segments removed; the workflows clause removed; casefold removed; `previous_filename` ignored;
   `removed` entries skipped; the marker clause dropped; the author clause dropped; comment paging cut to
   page 1; file paging cut to page 1; the count check removed; API errors swallowed; `html.escape`
   removed; `unicode_escape` removed; the log `#` replacement removed; the length budget removed.

### Task 2: workflow and its safety rules
1. In the test file add `workflow_problems(text) -> list[str]` (text only, no PyYAML: the smoke job runs
   pytest before installing it) with these separate rules: trigger is `pull_request_target` with the four
   types; no `pull_request:` trigger; exactly one `permissions:` block with exactly those two entries;
   the only `uses:` is one checkout pinned to the same 40-hex SHA as in `ci.yml`; its `ref:` is the default
   branch; `persist-credentials: false`; the only `run:` line is exactly the script call; every `${{ }}`
   expression is in an allow-list (default_branch, pull_request.number, github.token); no `secrets.`;
   `cancel-in-progress: false`; a `timeout-minutes`.
   - `test_workflow_follows_the_safety_rules`: the real file has no problems.
   - `test_each_safety_rule_is_seen_red`: parametrized, one mutation of the real text per rule above (and
     head-SHA `ref:`, an added `run: git fetch`, a job-level `permissions:`, `run: |`). Each asserts the
     mutation changed the text and that the rule's own message is reported.
2. See it fail (no workflow), write the workflow, green.
3. Delete each rule from `workflow_problems` once; see its mutation case go red; restore.
4. Add `tests/test_sensitive_paths.py` to `.github/smoke-tests.txt`.

### Task 3: inventory and docs
1. Run `python3 tools/readiness/write_surface.py check . docs/launch/write-surface.json` with the new files
   `git`-visible to the scanner (it lists `git ls-files`: scan the file with `scan_paths(".", [...])`
   instead of staging). Expect new `gh-api-write` sites (and possibly `fs-write` for the summary). Add a
   `_metadata` entry per reported site (gate: only from the default-branch workflow; one sticky comment on
   the triggering PR; no retry; risk medium) and the matching rows in `docs/launch/write-surface.json`,
   in the scanner's sort order.
2. Add `test_threat_model_names_the_gaps`: the section names `direct push`, `.claude-plugin`,
   `.codex-plugin`. See it fail.
3. `docs/threat-model.md`, new prose section "Pull requests that change agent or CI configuration":
   what is flagged (removals included) and that it blocks nothing. Not covered: a direct push; a merge that
   ignores the comment; instruction content elsewhere (`@imports` from CLAUDE.md such as
   `docs/output-contract.md`, `skills/`, `.claude-plugin/`, `.codex-plugin/`, `.agents/`, symlink targets,
   scripts that hooks or workflows call, `.github/actions/`); look-alike names only some filesystems fold;
   another check or comment a PR adds to imitate this one. State that it has not been run on GitHub yet.
   No statements about repository settings or accounts.
4. One line in `CONTRIBUTING.md`; one `- **...** (#2503)` bullet in `CHANGELOG.md`.

## Tests

- `tests/test_sensitive_paths.py`

## Test map

- AC-1: tests/test_sensitive_paths.py::test_hit_posts_one_comment_naming_the_files
- AC-2: tests/test_sensitive_paths.py::test_no_hit_posts_nothing
- AC-3: tests/test_sensitive_paths.py::test_each_listed_path_is_flagged
- AC-4: tests/test_sensitive_paths.py::test_threat_model_names_the_gaps

## Definition of done

- [ ] `python -m pytest tests/test_sensitive_paths.py -q`: all pass, none skipped.
- [ ] Controls of Task 1 step 4 and Task 2 step 3 each seen red; the list goes in the PR text.
- [ ] `write_surface.py check` exits 0 (re-run after the files are tracked by `work.py commit`).
- [ ] `python3 evals/run.py`, `python3 evals/safety/check.py`, `python3 tools/rename_check.py` clean;
      `tests/test_ci_matrix.py`, `tests/test_no_skip_hooks.py`, `tests/test_write_surface.py` pass.
- [ ] No phase commits or stages; no GitHub writes.
- [ ] After merge (not part of this PR, and not claimed before it): a test PR, ideally from a fork, shows
      the comment on a hit and nothing otherwise. The adding PR cannot show this.
