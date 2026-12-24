# Plan: #2484 record every goal decision by default, locally

Design slice 5. Dossier `.sdlc/research/2484.md`, acceptance `.sdlc/acceptance/2484.md`. Code goes in the goal worktree
`.sdlc/work/2484` (branch `sdlc/2484`). Nothing here sends anything. No step commits; `work.py commit` is the only commit.

## Shape
One local write path: `decision_record.note(sdlc_dir, record) -> {"id": str|None, "error": str|None}`, fed by the existing
`decision_record.build`. It writes one exclusive file `<primary>/.sdlc/state/decision-outbox/<id>.json` with `learn: false`.
No comment, commit, ledger pointer, lock, network or `gh`. It never raises.

`note` clauses (each broken on its own and seen red):
1. `<primary>` comes from `_primary(sdlc_dir)`, never from `decisions.owning_sdlc` (it returns the worktree's own
   `.sdlc` when git fails or the common dir is not named `.git`). `basename` not `.sdlc`, or no `.git` entry in its
   parent, or `.git` a directory -> `sdlc_dir` (no subprocess). `.git` a file -> `decisions._git rev-parse --git-dir
   --git-common-dir`: both the same (submodule, separate git dir) -> `sdlc_dir`; else linked worktree, common dir
   named `.git` -> `<its parent>/.sdlc`; git failure or any other common dir -> write nothing, return an error.
   `outbox_status` uses the same function.
2. `<primary>` is not a directory: write nothing (never create `.sdlc` in an uninitialised folder).
3. Switch, read by `note` itself from `<primary>/config.json` (callers pass no config, so none can override it):
   file absent -> on; unreadable or invalid JSON -> off; not an object -> off; no `decision_log` -> on;
   `decision_log` not an object -> off; object without `enabled` -> on; `enabled` is `true` -> on; anything else -> off.
4. `state` or `state/decision-outbox` is a symlink: refuse, return the error.
5. `decision_store.validate`, then `scrub_record`, then scrub a string `issue` too (`scrub_record` skips that key), then add `id`, `time`, `learn: false`, then exclusive create.
6. Any exception -> `{"id": None, "error": "decision not logged: ..."}`.

Learning rejection, at the two read choke points only: `decision_store.list_by` and `get` drop (in `get`, on both return paths, record file and archive) any record where
`"learn" in r and r["learn"] is not True` (records without the key are today's and still count; a non-boolean marker
is rejected). This is what stops slice 7 merging the outbox into the store from teaching.

With `rulebook.records` on, the five existing gestures write exactly as today (no outbox copy). With it off they call
`note`. Every other choice calls `note` in both modes, at its choke point, only after the choice took effect.

## Files
Paths under `skills/sigma-loop/scripts/` unless stated. `design.zones` is not declared: follow the surrounding code.

Modified:
- `decision_store.py`: split the exclusive write out of `append` into `write_new(folder, rid, body)`; marker filter in `list_by` and `get`.
- `decision_record.py`: `note`, `outbox_status(sdlc_dir) -> (on, count, oldest_days)`, and `GESTURES` entries `park`, `failed`,
  `waive`, `agent`, `rule-auto-approve` (autonomous) and `chain-answer`, `chain-approve`, `chain-arm`, `chain-resume`,
  `chain-stop`, `quality-waive`, `accept-inline`, `rule-approve`, `rule-retire`, `rule-reject`, `land-approve`,
  `spend-approve` (human). Every new kind joins `NOT_PARK_ANSWERS`.
- `unpark.py` `_comment_decision` (BR-1): build the record once; records closed -> `note` after the comment; append any error to the returned detail. When the label swap fails (the
  typed answers are kept as comment and body block, no store record), `note` the same record with reason "label write
  did not land", in both modes.
- `promote.py` (BR-2): `else` branch of `dr.enabled(config)` -> `note`; error appended to `detail`.
- `handoff.py` `_record_ack` (BR-3): closed -> `note`, print any error to stderr (stdout line unchanged).
- `label_drain.py` `answer.record` (BR-4): move the gate below the `build`; closed and not `dry_run` -> `note`.
- `auto_unpark.py` (BR-5): closed -> `note`, then the existing comment path.
- `loop.py`: `_record` for `parked` or `failed` (BR-8, every park incl. the loop's own and `decisions.park`, BR-10),
  placed beside the terminal ledger append; `waive-phases` after `waive` succeeds, one record naming the phases.
  A `note` error prints to stderr; exit codes unchanged.
- `chain.py` (BR-9): `answer` notes, after the atomic write, only results whose outcome is `recorded` (`resolved` is
  already covered by `unpark`). `approve` notes when `approved_at` is newly set, not on a state flip: `answer` already
  sets `state="approved"` without `approved_at`. `arm` notes when a non-dry-run newly stamps `armed_at`; `resume`
  after its save; `stop` after its save.
- `work.py` `quality_waive` (BR-11): `note` after the create-only write succeeds (`finish` deletes these files).
- `reviewer.py` `accept_inline`: `note` after the receipt is written (`finish` deletes receipts).
- `rulebook.py` (BR-7): `approve` (`auto` -> `rule-auto-approve`) and `retire` (`only_proposed` -> `rule-reject`),
  after the file write; `issue` is None, choice names the rule id. `rule_draft` reaches both through these.
- `feature_land_approval.py` `approve`: `note` after the approval record is written; choice names unit and head.
- `spend_approval.py` `_check` (BR-11): `note` only on the `APPROVED` return; reason is the sanitised action.
- Direct `source.park` callers, which bypass `loop._record`: `gate_hold.park_for_gate` and
  `hard_stop_guard.park_issue` (`sdlc_dir` from `source.sdlc_dir`; absent -> one stderr "not logged" line),
  `handoff._triage_finish`'s `_park`. Each notes `park` after a park that did not raise or return False.
- All non-`loop` sites print a `note` error to stderr; no return value, stdout line or exit code changes.
- `decisions.py`: verb `record <goal> --choice <text> [--reason <text>] [--sdlc D] [--repo-root R]`. Missing or blank
  `--choice` -> usage, exit 2. A `note` error -> stderr, exit 1. Switch off -> says so, exit 0.
- `skills/sigma-plan/SKILL.md`, `skills/sigma-implement/SKILL.md`: one sentence each: record a choice not already in the
  plan with `decisions.py record` (skill-dir relative path, as neighbouring commands are written).
- `skills/sigma-doctor/scripts/doctor.py`: one features row: on/off, unsent count, oldest age, warning above 5,000.
- `skills/sigma-init/templates/config.json.tmpl`: `"decision_log": {"enabled": true}` and `_decision_log`.
- `docs/configuration.md`, `docs/decision-rulebook.md`, `docs/enforcement.md`, `CHANGELOG.md` (Unreleased, with a
  "Before you upgrade" line: recording is on by default, local only).

Created: `tests/test_decision_log.py`, `tests/test_decision_log_learning.py`.

No change (verified in research or here): `applier.answer` needs records on and is reached from gestures that already
record (BR-6); `decision_import`
(BR-12); `goal_state_prune` removes only the paths its docstring lists (BR-15); `sigma/records` publish (BR-17).

## Tasks
### 1. Write path and switch
1. Add a no-op `note` and `outbox_status` stub so the reds below are assertion failures, not `AttributeError`.
2. Write the AC-4, AC-3, scrub, symlink and failure tests; run; record red. Include: worktree with git failing and
   worktree of a bare or separate-git-dir repository (error returned, nothing written under the worktree), submodule
   checkout (records in itself), secret-shaped `issue`. Every "writes nothing" test first asserts
   the switch-on control writes, so none is green on the stub.
3. Implement `write_new` and `note`; green. Break `note` clauses 1-4 and 6 and each switch sub-clause one at a time;
   each must turn a named test red (for clause 1 also: restore
   the `owning_sdlc` call; the git-failure test goes red). Run `tests/test_decision_store.py`.

### 2. Learning rejection
1. Write `tests/test_decision_log_learning.py`, one test per reader R-1..R-12 (`autonomy.level`/`readout`, `_evidence`,
   `veto`, `_would_pick`, `answered_park`, `rule_draft._human`, `list_patterns`/`skipped`, `auto_approve`, `suggest`,
   `rulebook.acceptance`, label `_history`/`_recommend`/`_recorded`, `kind_summary` and doctor). Each hand-places
   marked records in the store folder, enough to change that reader's result if counted, and has a positive control
   (the same records unmarked do change it). Each also calls `note` and asserts no change. Record red.
2. Add the two filters; green. Controls: remove the `list_by` filter (all but `veto` red); remove the `get` filter
   (`veto` red, with one test for a live marked record and one for an archived one; filter only the file path and the
   archived test is red); drop the `"learn" in r` clause (controls red); weaken `is not True` to `is False` (a string-marker case red).

### 3. Gestures
1. Write one test per gesture through its real function with a fake source that records comments: empty config and
   records off -> one outbox record with the right `gesture`/`how`, comment bytes and count unchanged; switch off ->
   none; records on -> store record, no outbox file. Record red.
2. Wire every site listed under Files; green. Delete each call
   once and see its test red. Also break separately: `dry_run` guard in label_drain, the `recorded`-only guard, the `approved_at`
   guard (weaken to a state flip: the answer-then-approve test goes red), the `armed_at` guard, and the failed-swap call.
   `test_chain_answer_and_approve_are_logged` runs answer then approve and expects the approval record.
   `test_owner_waivers_and_approvals_are_logged` covers quality waive, accept-inline, rule approve, retire, reject and
   auto-approve, feature-land approval and spend approval, one case each.
3. Run the existing suites below. A test that asserts "records off writes nothing" sets `decision_log.enabled: false`
   in its fixture; no assertion is weakened and nothing is skipped.

### 4. CLI, doctor, template, docs
1. Red tests for the verb (subprocess, from a worktree), the doctor row and the skill prose; implement; green.
2. Template and docs. Docs state: the switch governs the default local record only, not `rulebook.records`; records
   are never sent by this change; the folder is not pruned; label and chain answers may be logged again on a re-run.
3. Run the focused list, then `tools/readiness/write_surface.py` via `tests/test_write_surface.py` (update the inventory
   the way it prints) and `tests/test_committed_test_deps_2404.py`.

## Scale
One `git rev-parse` and one file of about 1 KB per choice; no lock, no directory listing on write (cost per choice not
measured). No reader of levels lists the outbox. Doctor lists it once, O(n) in file names. Ceiling: nothing prunes the
folder until slice 7; 10x and 100x only grow it; doctor warns above 5,000 files (not measured at that size).

## Recovery
A failed or partial write loses that one record and says so; the gesture stands. A truncated file is skipped by readers.
Retrying a gesture makes a new uniquely named file (a duplicate, never an overwrite).

## Decisions
- D-1: new key `decision_log.enabled`, default on, fail closed; `rulebook.records.enabled` default unchanged.
- D-2: outbox under `.sdlc/state/`, not `.sdlc/decisions/` (this repository re-includes that folder in git).
- D-3: `note` lives in `decision_record.py` (no new module) and reads the switch itself.
- D-4: the marker is `learn: false`, rejected in `list_by` and `get`.
- D-5: outbox text is secret-scrubbed but not visibility-redacted; slice 7 must apply `decision_store.redact` and a
  real visibility read before sending.
- D-6: an absent `config.json` in an existing `.sdlc` records; an unparseable one does not.
- D-7: `brief` does not list goal decisions (follow-up). D-8: no pruning now (slice 7, needs a ticket).
- D-9: AC-1 covers gestures too. Rules, spend, waivers and approvals keep their own audit trails and also get an
  outbox record. Re-approving a chain whose `approved_at` is already set logs nothing new (its new answers are logged).

For the PR body, as open for the owner: D-1, D-5, D-7, D-8, D-9.

## Reuse
- RU-1: `decision_store` `new_id`, `validate`, `scrub_record` and the exclusive write (as `write_new`), used by `note`.
- RU-2: `decision_record.build` builds every record passed to `note`.
- RU-3: `decisions.owning_sdlc`'s common-dir rule and its `_git` runner are reused in `_primary`; its silent
  fallback to the worktree is not.
- RU-4: `decision_store.list_by` and `get` gain the marker filter.

## Definition of done
All four criteria mapped below are green, each listed test was recorded assertion-red first, the controls above were
seen red, and this exits 0 (from the worktree):

`$HOME/.sigma-venv312/bin/python -m pytest tests/test_decision_log.py tests/test_decision_log_learning.py tests/test_decision_store.py tests/test_decision_record.py tests/test_decision_record_area.py tests/test_decision_publish.py tests/test_decision_scrub_1558.py tests/test_decision_pointer_writers.py tests/test_decisions.py tests/test_autonomy*.py tests/test_rule_draft*.py tests/test_rulebook*.py tests/test_applier*.py tests/test_label_*.py tests/test_unpark*.py tests/test_auto_unpark*.py tests/test_promote*.py tests/test_handoff*.py tests/test_chain_*.py tests/test_phase_record*.py tests/test_quality*.py tests/test_reviewer*.py tests/test_feature_land*.py tests/test_spend_approval*.py tests/test_gate_hold*.py tests/test_hard_stop*.py tests/test_config_discoverability.py tests/test_public_gitignore.py tests/test_sdlc_init.py tests/test_shared_sdlc_paths.py tests/test_write_surface*.py tests/test_no_direct_gh.py tests/test_no_direct_gh_prose.py tests/test_committed_test_deps_2404.py`

A glob that matches nothing is dropped from the command, not ignored silently. Cursor, Codex and a live GitHub run are not measured.

## Tests
- `tests/test_decision_log.py::test_default_config_records_locally_with_the_marker`
- `tests/test_decision_log.py::test_switch_off_or_unreadable_config_writes_nothing`
- `tests/test_decision_log.py::test_secrets_are_scrubbed_and_a_hostile_goal_ref_stays_a_field`
- `tests/test_decision_log.py::test_symlinked_state_or_outbox_is_refused`
- `tests/test_decision_log.py::test_unwritable_outbox_reports_and_the_gesture_succeeds`
- `tests/test_decision_log.py::test_worktree_record_survives_removal_and_the_root_pulls`
- `tests/test_decision_log.py::test_unpark_and_keep_parked_are_logged`
- `tests/test_decision_log.py::test_promote_and_demote_are_logged`
- `tests/test_decision_log.py::test_ack_is_logged`
- `tests/test_decision_log.py::test_label_answer_is_logged`
- `tests/test_decision_log.py::test_sweep_unpark_is_logged`
- `tests/test_decision_log.py::test_park_fail_and_waive_are_logged`
- `tests/test_decision_log.py::test_chain_answer_and_approve_are_logged`
- `tests/test_decision_log.py::test_records_on_keeps_the_store_record_and_logs_new_kinds`
- `tests/test_decision_log.py::test_switch_off_every_gesture_writes_nothing`
- `tests/test_decision_log.py::test_record_verb_logs_from_a_worktree`
- `tests/test_decision_log.py::test_doctor_row_shows_count_age_and_ceiling`
- `tests/test_decision_log.py::test_plan_and_implement_skills_name_the_record_verb`
- `tests/test_decision_log.py::test_owning_checkout_that_cannot_be_resolved_writes_nothing`
- `tests/test_decision_log.py::test_chain_arm_resume_and_stop_are_logged`
- `tests/test_decision_log.py::test_failed_label_swap_logs_the_typed_answers`
- `tests/test_decision_log.py::test_owner_waivers_and_approvals_are_logged`
- `tests/test_decision_log.py::test_direct_park_callers_are_logged`
- `tests/test_decision_log.py::test_new_gesture_kinds_are_not_park_answers`
- `tests/test_decision_log_learning.py`

## Test map
- AC-1: `tests/test_decision_log.py::test_default_config_records_locally_with_the_marker`, `tests/test_decision_log.py::test_unpark_and_keep_parked_are_logged`, `tests/test_decision_log.py::test_promote_and_demote_are_logged`, `tests/test_decision_log.py::test_ack_is_logged`, `tests/test_decision_log.py::test_label_answer_is_logged`, `tests/test_decision_log.py::test_sweep_unpark_is_logged`, `tests/test_decision_log.py::test_park_fail_and_waive_are_logged`, `tests/test_decision_log.py::test_chain_answer_and_approve_are_logged`, `tests/test_decision_log.py::test_record_verb_logs_from_a_worktree`, `tests/test_decision_log.py::test_chain_arm_resume_and_stop_are_logged`, `tests/test_decision_log.py::test_failed_label_swap_logs_the_typed_answers`, `tests/test_decision_log.py::test_owner_waivers_and_approvals_are_logged`, `tests/test_decision_log.py::test_direct_park_callers_are_logged`, `tests/test_decision_log.py::test_new_gesture_kinds_are_not_park_answers`
- AC-2: `tests/test_decision_log_learning.py`
- AC-3: `tests/test_decision_log.py::test_worktree_record_survives_removal_and_the_root_pulls`, `tests/test_decision_log.py::test_owning_checkout_that_cannot_be_resolved_writes_nothing`
- AC-4: `tests/test_decision_log.py::test_switch_off_or_unreadable_config_writes_nothing`, `tests/test_decision_log.py::test_switch_off_every_gesture_writes_nothing`
