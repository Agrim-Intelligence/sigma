# #535 EARS-or-tagged acceptance criteria with ids: implementation plan

**Goal:** `acceptance.py record` stores every criterion as `AC-<n>: ...`, and refuses (exit 2, naming each one) a feature or bug criterion that is neither EARS nor `MEASURED:`/`DOC:`/`PROCESS:` tagged.
**Lane:** medium. **Risk:** contract (record bytes against issue text). **Worktree:** `.sdlc/work/535` (base dde49070). All paths below are relative to it; `.../` is `skills/sigma-loop/scripts/`.

## Rules (the specification)

**Goal type**, first hit wins, no new API call. `goal_type(issue, local)` where `local = str(goal).endswith('.md')` (the test `record` already uses):
1. local goal frontmatter `type:` (`bug|enhancement|feature|feat|fix` enforce; `documentation|docs|chore` warn; any other value is ignored)
2. labels (GitHub: the issue's labels only, the body is never read for them; local only: frontmatter `labels:` plus the body's last `Labels:` line, each in `[a, b]` or `a, b` form), exact names, case-insensitive: any of `bug|enhancement|feature` enforces; else any of `documentation|docs|chore` warns. `feature:<unit>` is not a type.
3. title prefix `^(feat|fix|docs|chore)(\([^)]*\))?!?:` (feat/fix enforce, docs/chore warn)
4. untyped: warn, saying to add label `bug` or `enhancement` (local: `type: bug` or `type: feature`)

**Ids** (every new record, any type):
- No bullet has an id: number `AC-1..AC-n` in order. All have `^AC-[1-9][0-9]*: \S`: keep them (gaps allowed).
- Refuse: mixed; duplicate; malformed (starts like an id but is not that form: `(?i)^[*_\x60\[(]*AC[-_ ]?\d+[*_\x60\])]*\s*(:|\.|\)| -)`, e.g. `AC1:`, `ac-1:`, `AC-01:`, `AC-1:x`, empty text).
- After building the record text, run `parse(text, file.stem)` before the comment and the write, so the 1024-char bound (with prefix) is refused, not written; the refusal says the limit counts the `AC-n: ` prefix.
- Existing records: the early return is untouched; never renumbered or linted.

**Lint:** on the id-stripped statement, pass iff `EARS.match` or `TAGGED.match`. Enforce: raise `ValueError` (CLI exit 2) listing every failing criterion, before the draft comment and the write. Warn/untyped: the same list on stderr, exit 0, recorded. No override flag, no model call.

Message shape (deterministic). The last lines depend on where the refused items came from:
```
2 criteria are neither EARS nor tagged (enforced: label enhancement); nothing recorded:
  AC-1: Improve the doctor output
    rewrite: AC-1: WHEN <trigger>, THE <component> SHALL <observable result of "Improve the doctor output">
    or, for a process, docs or measured check: AC-1: PROCESS: Improve the doctor output (or DOC: / MEASURED:)
[issue body or goal file]
Edit the `## Done when` lines in the issue (or goal file), then run `record` again. Do not change their meaning.
Unattended: python3 <loop.py> record <sdlc> <goal> parked 'acceptance refused: AC-1 AC-2 are neither EARS nor tagged' --qkind needs_decision
[--draft]
Edit your --draft file, then run `record` again.
```
The `Unattended:` line is one line that a shell can run as printed. `<loop.py>`, `<sdlc>` and `<goal>` are the real values, each `shlex.quote`d, as `_draft_hint` does (`<loop.py>` is the file beside `acceptance.py`). The park text is fixed text plus the failing `AC-n` ids only, `shlex.quote`d. No criterion text and no rewrite goes into any shell argument: criteria are issue-author text (quotes, backticks, `$()`), and the person reads them in the refusal and the issue.

`--draft` appears only when `drafted` is true: `record` reads it only when the body list is absent or invalid, so for a valid body list it is no remedy.

**Loop step on a lint refusal (one rule, written in `running.md` and `sigma-goal/SKILL.md`):** no one changes a criterion's meaning, drops one or re-tags it silently. Lines in the issue body or goal file: an unattended run runs the park command the refusal prints, unchanged (never one it builds from criterion text); an attended run edits `## Done when` with the person, then re-records. Lines the agent drafted itself (`--draft`, nothing recorded yet): it rewrites its own draft and re-runs. No code parks by itself.

## Files

- Modify `.../ears_patterns.py`: add `EXPLICIT_ID = re.compile(r"^(AC-\d+):\s*(.*)$")` and `strip_id(s)`; docstring now says `acceptance.py`, `breaker.py`, `review_tests.py` use it. The four existing patterns are unchanged.
- Modify `.../review_tests.py`: `_EXPLICIT_ID` comes from `_load("ears_patterns").EXPLICIT_ID` (one home, TD-2).
- Modify `.../acceptance.py`:
  - new `goal_type(issue, local) -> (mode, why)` with mode `enforce|warn|untyped`;
  - new `_with_ids(items) -> list` (rules above);
  - new `_lint(items) -> list[(statement, rewrite lines)]`, patterns from `_load('ears_patterns')` only;
  - `record`: after `items` is final (body or draft) run `_with_ids`, then `goal_type` + `_lint`; build `criteria_sha256` and text from the prefixed items; `parse` it, and add to its refusal that the 1024 limit counts the `AC-n: ` prefix;
  - `_norm_statement`: `strip_id` after removing the `(added: ...)` suffix, both sides of `issue_divergence`;
  - `_draft_hint` and the module docstring: name the accepted forms.
  - `criteria()`, `_section`, `criteria_hash`, `parse`, `prefix_check` are unchanged (shape-only readers must not lint; BR-10). `criteria_sha256` covers the prefixed text, so `parse`/`prefix_check` stay consistent.
- Modify `.../breaker.py`: `actionable` and `criterion_verdicts` judge `strip_id(text)` for both `_VAGUE` and `_CONCRETE`; reported `criterion` and messages keep the original text.
- Modify `.../sources.py`: `GitHubSource.fetch_title_body` adds `labels` (names) only when non-empty; `LocalSource.fetch_title_body` adds `labels` and `type` only when present. No new request.
- Modify `.../handoff.py` (480-485): prefix each of the six `_BLOCKING_CRITERIA` / `_TRACKED_CRITERIA` sentences with `PROCESS: `.
- Modify `skills/sigma-goal-design/scripts/goal_design.py` (476-477): prefix both `_DONE_WHEN_PAD` sentences with `PROCESS: `. The served criteria need no change: `check-requirements` already refuses a non-EARS FR sentence.
- Modify `.../backlog_check.py` (129-134): the fixed-section pattern takes an optional `(?:PROCESS: )?` per bullet and keeps the same six handoff sentences (the pads are not stripped today and stay so), so already-filed (old) and new bodies both strip.
- Modify `tests/test_ears_patterns.py`: docstring line only. New `tests/test_acceptance_ears.py`.
- Modify existing expectations (Task 4).
- Docs (Task 5): `contract/README.md`, `skills/sigma-goal/SKILL.md`, `skills/sigma-brainstorm/SKILL.md`, `skills/sigma-loop/references/running.md`, `skills/sigma-scope/SKILL.md`, `docs/enforcement.md`, `CHANGELOG.md`.

Zones: `zones.py classify` says `undeclared, existing` for acceptance, breaker and sources: follow the surrounding code. No new module, no new `gh` call site.

**Decisions D1-D7:** all hold against the code. D6 (`extend` stays unlinted and gets no ids): `review_tests.criteria` and the `## Test map` check number only the original block, so no consumer needs ids on added criteria. Say in the PR: `extend` is unlinted and un-numbered; file a follow-up.

**AC-4 limit, state in the PR:** the repo side is met. `prd_lint.py` lives at `~/.sigma-ops/prd/`, outside the repo; repointing it is an owner action. It is not vendored or imported.

## Tasks

Tests use plain `assert` on exit codes, files and return values (a `pytest.raises` "DID NOT RAISE" is not an assertion red), and reach new behaviour only through `record`, the CLI, `issue_divergence` and `breaker`, so each fails by assertion on the base.

### Task 1: write `tests/test_acceptance_ears.py`, see it red
- [ ] Write the tests named under `## Tests`. Parameters:
  - `..._gesture_refuses_vague_feature_criterion[local,github]`: `subprocess.run([python, acceptance.py, 'record', '.sdlc', goal], cwd=tmp_repo)`, the documented gesture. Criteria: "Improve the doctor output" plus two EARS lines. local: `type: feature` goal file. github: `discovery.source: github`, issue labelled `enhancement`, a fake `gh` script first on `PATH` (no network). Assert exit 2, stderr names `AC-1: Improve the doctor output` and a `rewrite:` line, no record file.
  - `..._enforcing_signal_refuses`: label bug, label `Bug`, label enhancement, label feature, title `feat:`, title `feat!:`, title `fix(x):`, local `type: bug`, local frontmatter `labels:`, local body `Labels:`.
  - `..._non_enforcing_goal_warns_and_records`: label documentation, label chore, label docs, title `docs:`, title `chore:`, untyped, label `feature:x` only. Assert exit 0, record exists, stderr has the warning (untyped: the how-to-type text).
  - `..._type_precedence`: `bug`+`documentation` enforces; `documentation` label over `feat:` title warns; local `type: docs` over body `Labels: bug` warns; `bug` label over `docs:` title enforces.
  - `..._bad_ids_refused`, goal labelled `chore` so only the id rule can refuse. Duplicate: all three bullets have valid ids, two equal. Mixed: one valid id, two without. Malformed (`AC1:`, `ac-1:`, `AC-01:`, `AC-1:x`, `AC-1:` with no text): one param each, the bad bullet plus two bullets with NO id, so with the malformed check removed the list is numbered and recorded (the mixed check cannot mask it).
  - `..._ears_or_tagged_is_recorded`: EARS, `MEASURED:`, `DOC:`, `PROCESS:` on a `bug` goal; assert stored ids.
  - `..._form_not_at_start_is_refused`, five params on a `bug` goal: `Then PROCESS: update the page`; `the doctor shall exit 2`; `**THE doctor SHALL exit 2**`; `` `PROCESS: update the page` ``; `process: x`.
  - `..._enforcing_signal_refuses` also has local frontmatter `labels: [bug, x]` and `labels: bug, x`, and local body `Labels: [bug, x]` and `Labels: bug, x` (the body line after a blank line, or `_section` refuses the list).
  - `..._non_enforcing_goal_warns_and_records[github_body_labels]`: GitHub goal, no type label, body line `Labels: bug`: warns untyped, records.
  - `..._overlong_with_prefix_is_refused_before_writing`: GitHub goal labelled `chore`, body with no `## Done when`, `--draft` file of 3 bullets (`criteria()` needs 3 to 7): two short `PROCESS:` lines and one of `PROCESS: ` plus 1011 characters (1020: `criteria()` accepts it, the prefixed 1026 does not). Assert stderr says the limit counts the `AC-n: ` prefix. Fake source records `note` calls. Assert exit 2, no record file, no comment posted.
  - `..._refusal_posts_nothing_and_writes_nothing`: drafted GitHub `bug` goal with a vague draft line.
  - `..._printed_park_command_is_safe_to_run`: local `type: feature` goal; one failing criterion holds a double quote, a single quote, a backtick command and `$(...)` (both commands `touch` a marker file), then two EARS lines. Take the stderr line that starts `Unattended: `. `shlex.split` it: assert it is exactly `python3`, the resolved `loop.py`, `record`, `.sdlc`, the goal, `parked`, the fixed text with `AC-1`, `--qkind`, `needs_decision`. Then run the line with `subprocess.run(line, shell=True, cwd=tmp_repo)`: exit 0, the goal is parked, neither marker exists.
  - `..._refusal_remedy_names_the_source_of_the_lines`: vague body list: exit 2, stderr has `--qkind needs_decision` and no `--draft`; vague draft (body without the section): stderr names `--draft`.
  - `..._sigma_writer_criteria_are_recorded`, params: `handoff.issue_body()`, `handoff._tracked_issue_body()` with and without `blocks_goal`, `goal_design.done_when_block()` for a one-requirement slice (both pads). Each through `record` on a `bug` goal; assert exit 0 and stored `AC-n:` ids.
  - `..._backlog_strips_old_and_new_writer_text`: `backlog_check._strip_known_templates` on two literal sections (without and with `PROCESS: `) leaves none of the six sentences.
- [ ] Run `python -m pytest tests/test_acceptance_ears.py`. Expect every unpinned test to fail on an `assert`; the two pins pass. Save the output of the two gesture nodes: it is AC-5's "seen red".

### Task 2: ids, lint and type (acceptance, ears_patterns, review_tests, sources)
- [ ] Implement as specified above. Run the new file: all green except the three breaker tests.

### Task 3: id-blind readers
- [ ] `_norm_statement` and `breaker.py` as above; new file fully green.
- [ ] `python -m pytest tests/test_breaker*.py tests/test_seal*.py tests/test_sources.py tests/test_ears_patterns.py`: green.

### Task 3b: Sigma's own writers
- [ ] Reword `handoff.py` and `goal_design.py` constants, widen the `backlog_check.py` pattern; the writer and strip tests go green.
- [ ] `python -m pytest tests/test_handoff.py tests/test_issue_body.py tests/test_backlog_check*.py tests/test_sdlc_goal_design_skill.py`: green.

### Task 4: update existing expectations (no skip, no disable, no weakening)
A scratch copy with only id assignment and id-blind divergence gave 19 failures, 1212 passed (acceptance, onboarding, add_slice, verify, breaker, seal, sources files):
- [ ] `test_acceptance.py` (2), `test_acceptance_criteria_alias.py` (4), `test_acceptance_extend.py` (1): exact-text asserts now expect the `AC-n: ` prefix.
- [ ] `test_acceptance_append_only.py` (4), `test_acceptance_gates_cli.py` (8): their tamper/append helpers rewrite the block from unprefixed `ORIG`. Make `ORIG` carry the ids the record now holds, so each test still fails for its original reason; assert the refusal text where a test only checks "refused".
- [ ] Run the FULL suite (`verify.command`): the experiment did not cover every file.

### Task 5: docs
- [ ] `contract/README.md` under Acceptance records: "Additive in #535" paragraph (ids, forms, type rule, existing records unchanged, record format and VERSION 1.5.0 unchanged; golden file stays as a valid pre-id record).
- [ ] `sigma-brainstorm/SKILL.md` and `sigma-scope/SKILL.md:77-79`: each criterion is EARS (`WHEN ..., THE x SHALL y`) or `MEASURED:`/`DOC:`/`PROCESS:` tagged; `record` refuses others on bug/feature goals.
- [ ] `running.md` (P1 paragraph, lines 113-121) and `sigma-goal/SKILL.md` (lines 64-73): the forms and the loop step above. **The budget gate leaves almost no room:** `goal-slot` (both files) is at its 12453-token ceiling exactly and `orchestrator` (has `running.md`) is 17 tokens (about 68 characters) under. So REWRITE these two paragraphs shorter, never append, and never raise a ceiling. Replacement for `running.md` lines 115-121 (after the command):
  > It takes 3–7 `## Done when` lines, each EARS or `MEASURED:`/`DOC:`/`PROCESS:`; if absent, draft them and add `--draft <file>` (posted to the issue). `--verify-command` is optional; no secrets. A refusal stops P1. Never reword a criterion's meaning (your own draft may be fixed): unattended, run the printed park command; attended, edit `## Done when` with the person. Keep `.sdlc/acceptance/<goal-stem>.md` unchanged; `work.py commit` copies it in; `pr` refuses a branch lacking it. This step applies to every phase executor.
  Use the same wording, shortened the same way, in `sigma-goal/SKILL.md` lines 66-73 (keep "copy it into the goal worktree and commit it" and "do not silently drop criteria").
- [ ] `python3 evals/phase_context_budget.py` and `python3 evals/skill_structure.py`: clean, `phase_context_budget.json` unchanged. (`sigma-goal` is about 4400 of 5000 tokens and `sigma-scope` about 3700, so only the phase budget binds.)
- [ ] `docs/enforcement.md`: row: Python gate, `acceptance.py record`, exit 2; limits: only at first record, type read once, `extend` unlinted, untyped only warns, a hand-written record bypasses it, a rewrite template pasted with its `<placeholders>` passes.
- [ ] `CHANGELOG.md` `## Unreleased`: bold-title bullet (#535) with "Before you upgrade: update the plugin on every machine that shares a repository"; say that an existing `bug`/`enhancement`/`feature`-labelled issue (or `feat`/`fix` title, or local typed goal) with free-text criteria and no record yet is now refused, and an unattended loop parks it `needs_decision`; this includes follow-ups Sigma filed with the old fixed wording, if so labelled; say a mislabelled or unlabelled goal only warns, mixed/duplicate/malformed ids now refuse for every type, `prd_lint.py` not repointed, not measured: live GitHub run, Cursor, Codex.
- [ ] `python -m pytest tests/test_docs*.py tests/test_doc_claims.py tests/test_documented_gestures.py tests/test_no_direct_gh.py tests/test_no_direct_gh_prose.py tests/test_skill_structure.py tests/test_phase_context_budget.py`: green.

### Task 6: break each clause on its own, see red, restore
| Break | Must go red (in `tests/test_acceptance_ears.py`) |
|---|---|
| drop `EARS.match` from the pass test; separately drop `TAGGED.match` | `test_ears_or_tagged_is_recorded` |
| compile `EARS` with `re.I`; separately `TAGGED` | `test_form_not_at_start_is_refused` (`the doctor shall`; `process: x`) |
| compare label names case-sensitively | `test_enforcing_signal_refuses` (`Bug`) |
| drop `!?` from the title rule | `test_enforcing_signal_refuses` (`feat!:`) |
| put criterion text or the rewrite in the park argument; separately replace `shlex.quote` with `"%s"` around that argument holding the criterion | `test_printed_park_command_is_safe_to_run` |
| strip leading markup (``^[\s*_`\[(]+``) before matching | `test_form_not_at_start_is_refused` (bold, backtick) |
| de-anchor: `re.search(P.pattern.lstrip('^'), s)` | `test_form_not_at_start_is_refused` (mid-line) |
| remove each enforce name (`bug`, `enhancement`, `feature`), the title rule, the `type:` rule, local frontmatter labels, the body `Labels:` line, one at a time | the matching `test_enforcing_signal_refuses` param |
| remove each warn name (`documentation`, `docs`, `chore`) | `test_non_enforcing_goal_warns_and_records` (assert the warning's stated reason) |
| swap: warn before enforce; title before labels; labels before `type:` | `test_type_precedence` |
| read body `Labels:` for a GitHub goal | `test_non_enforcing_goal_warns_and_records[github_body_labels]` |
| stop stripping `[ ]` from labels; split only the bracket form | `test_enforcing_signal_refuses` bracket / plain params |
| name `--draft` for body items; drop it for draft items | `test_refusal_remedy_names_the_source_of_the_lines` |
| drop `PROCESS: ` from each of the three writer constants, one at a time | `test_sigma_writer_criteria_are_recorded` |
| require the tag in the strip pattern; separately forbid it | `test_backlog_strips_old_and_new_writer_text` |
| enforce untyped | `test_non_enforcing_goal_warns_and_records[untyped]` |
| name only the first failure | `test_refusal_names_every_failing_criterion` |
| lint after the comment post or after the write | `test_refusal_posts_nothing_and_writes_nothing` |
| remove duplicate, mixed, malformed checks, one at a time | `test_bad_ids_refused` |
| remove the `parse` re-read; move it after the comment | `test_overlong_with_prefix_is_refused_before_writing` |
| remove `strip_id` in `_norm_statement` | `test_issue_divergence_ignores_ids` |
| make `_norm_statement` ignore text | same test (its changed-text assert) |
| remove `strip_id` in `actionable` for `_CONCRETE`; separately for `_VAGUE` | `test_breaker_actionable_ignores_id_digits`, `test_breaker_actionable_vague_opening_after_id` |
| remove it in `criterion_verdicts` | `test_breaker_verdicts_ignore_ids` (one assert per regex; break each) |
| give acceptance its own copy of a pattern | `test_lint_uses_the_shared_pattern_module` |

`test_lint_uses_the_shared_pattern_module` swaps `_load('ears_patterns')` for a module whose `TAGGED` is `^ZZ: ` and asserts `ZZ:` passes and `PROCESS:` is refused.

## Compatibility risk: older installed plugin
A new record holds `AC-n:` while the issue body usually does not. An older plugin's `issue_divergence` compares them literally, so its `work.py commit`/`pr`/`merge` on that goal reports divergence and **parks** it (inferred from the code, not run across two versions). Only goals recorded by the new code and then handled by an older one are hit: a second machine, or a stale plugin cache. No code here can fix the old reader; the CHANGELOG says to update all machines first. An older breaker also counts the id digit as observable (already true for hand-written ids). New code reading old records is unaffected.

## Other stated limits
- Ids are stripped on both sides of `issue_divergence`, so an issue edit that only renumbers ids reads `ok`.
- `seal_tests` names files `AC<position>`; with author ids that skip numbers, position and id differ. Unchanged here.
- Follow-ups already filed with the old fixed wording are refused if labelled bug/feature (the park rule covers them). An older installed `backlog_check.py` does not strip the new `PROCESS:` section, so it over-scores duplicates between new follow-ups until updated.
- `epic_host.py:238` writes one criterion, so it was already unrecordable (3 to 7); unchanged here, follow-up ticket.

## Definition of done
- `record` on a feature goal with "Improve the doctor output" exits 2, names it, suggests a rewrite, writes and posts nothing; red on base recorded.
- `python -m pytest tests/test_acceptance_ears.py` green; full suite green; no test skipped, disabled or quarantined.
- Every row of Task 6 seen red and restored.
- Sigma's handoff, follow-up and goal-design bodies record on a `bug` goal; budget and skill-structure gates clean with no ceiling raised.
- Docs and CHANGELOG updated; no new `gh` call site; PR text states D6, the AC-4 limit and the old-plugin risk.

## Tests

- `tests/test_acceptance_ears.py::test_documented_record_gesture_refuses_vague_feature_criterion`
- `tests/test_acceptance_ears.py::test_refusal_names_every_failing_criterion`
- `tests/test_acceptance_ears.py::test_enforcing_signal_refuses`
- `tests/test_acceptance_ears.py::test_non_enforcing_goal_warns_and_records`
- `tests/test_acceptance_ears.py::test_type_precedence`
- `tests/test_acceptance_ears.py::test_ears_or_tagged_is_recorded`
- `tests/test_acceptance_ears.py::test_form_not_at_start_is_refused`
- `tests/test_acceptance_ears.py::test_refusal_posts_nothing_and_writes_nothing`
- `tests/test_acceptance_ears.py::test_legacy_bullets_get_ids_in_order`
- `tests/test_acceptance_ears.py::test_bad_ids_refused`
- `tests/test_acceptance_ears.py::test_overlong_with_prefix_is_refused_before_writing`
- `tests/test_acceptance_ears.py::test_issue_divergence_ignores_ids`
- `tests/test_acceptance_ears.py::test_breaker_actionable_ignores_id_digits`
- `tests/test_acceptance_ears.py::test_breaker_actionable_vague_opening_after_id`
- `tests/test_acceptance_ears.py::test_breaker_verdicts_ignore_ids`
- `tests/test_acceptance_ears.py::test_lint_uses_the_shared_pattern_module`
- `tests/test_acceptance_ears.py::test_refusal_remedy_names_the_source_of_the_lines`
- `tests/test_acceptance_ears.py::test_printed_park_command_is_safe_to_run`
- `tests/test_acceptance_ears.py::test_sigma_writer_criteria_are_recorded`
- `tests/test_acceptance_ears.py::test_backlog_strips_old_and_new_writer_text`
- `tests/test_acceptance_ears.py::test_author_ids_are_kept` pin: base already stores bullet text verbatim
- `tests/test_acceptance_ears.py::test_existing_record_is_returned_unchanged` pin: base is already create-only

## Reuse

- RU-1: `ears_patterns.EARS` and `TAGGED` are the only patterns the new `_lint` uses.
- RU-2: `EXPLICIT_ID` and `strip_id` move into `ears_patterns.py`; `review_tests`, `breaker` and `acceptance` use them.
- RU-3: both `fetch_title_body` methods gain `labels` (local also `type`), only when present.
- RU-4: new `acceptance.goal_type`; no existing classifier.

## Test map

- AC-1: tests/test_acceptance_ears.py::test_enforcing_signal_refuses, tests/test_acceptance_ears.py::test_refusal_names_every_failing_criterion
- AC-2: tests/test_acceptance_ears.py::test_legacy_bullets_get_ids_in_order
- AC-3: tests/test_acceptance_ears.py::test_non_enforcing_goal_warns_and_records
- AC-4: tests/test_acceptance_ears.py::test_lint_uses_the_shared_pattern_module
- AC-5: tests/test_acceptance_ears.py::test_documented_record_gesture_refuses_vague_feature_criterion
