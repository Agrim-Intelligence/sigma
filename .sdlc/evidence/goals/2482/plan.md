# Plan: #2482 product decision records, one decision brief, required answers in every phase

Lane: large. Base: dcdd2df02b2ec1b1ee0d498ccb2cd69829809c80. Dossier `.sdlc/research/2482.md`; its ten design choices are
taken as written (the PR lists them), with the refinements under `## Decisions`.
All edits are in the goal worktree `.sdlc/work/2482`. No step commits or pushes. No paid model run, nothing sends data.

## Files

`zones.py classify` each path before editing and follow the rule it prints.

Created:
- `tests/test_decision_records.py`: record set, applicability, brief, answer check, lint.
- `tests/test_decision_gates.py`: each refusal through the documented command.

Modified (scripts under `skills/`):
- `sigma-loop/scripts/decisions.py`: the one home of the new rules. Owning actor: the person who owns decision records.
  It hides folders, ref resolution, applicability and answer grammar. No new module, no extension point.
- `sigma-init/scripts/architecture_doc.py`: the record-folder lint takes a folder and a `need_must_not` flag.
- `sigma-loop/scripts/phase_report.py`: print the brief at start; check and park at `end research`.
- `sigma-loop/scripts/phase_gate.py`: `start_refusal` for `plan` and `implement`.
- `sigma-loop/scripts/work.py`: record-plan-review, `pr()`, accepted-record refusal, gate registry, usage text.
- `sigma-loop/scripts/reuse.py`: `check_plan` adds the decision errors; `_section_lines` gains `every=False`.
- `sigma-loop/scripts/review_context.py`: reviewer briefs, only when records apply or cannot be read.
- `sigma-init/templates/config.json.tmpl`: `product.decisions_dir` and its `_` comment.
- `sigma-retro/SKILL.md`: "ADR" becomes "ADR or PDR" with an equal trim (no byte growth).
- `docs/architecture-doc.md`, `docs/configuration.md`, `docs/enforcement.md` (generated), `CHANGELOG.md`.

- `tests/test_decisions.py`: one parameter of one test changes (step 1).

Not touched: research, plan and plan-review skill prose (no budget), `loop.py`, `reviewer.py`, `infra_scan.py`.

## Contract (names the steps use, all in `decisions.py`)

- `record()` unchanged. `binding()` unchanged and ADR-only (infra gate).
- `pdr_folder(sdlc_dir)`: `product.decisions_dir`, default `docs/product/decisions`; absolute, `..` or an unreadable
  config raises `CannotTell`. A folder equal (normalised) to the ADR folder is `CannotTell`: "product.decisions_dir is
  the ADR folder <f>: point it at its own folder". Records from both folders are read by one helper factored out of
  `binding()`.
- `default_ref(repo_root, remote, ask, strict=False)` returns `(ref or None, note)`: the ONE resolver for every gate and
  CLI verb, in this order.
  1. No `.git` in the root or any parent, or `git remote` lists nothing: `(None, note)`, `ask` is not called.
  2. Remotes exist but `<remote>` is not one: `CannotTell` naming them, `work.remote` and `refs/remotes/<remote>/<ask()>`.
  3. One `git for-each-ref --format='%(objecttype) %(refname) %(symref)' refs/remotes/<remote>/`. A non-zero exit or
     ANY stderr is `CannotTell` (git 2.56 skips a broken ref with a warning and fails on a missing object).
     `_git` drops every inherited `GIT_TRACE*` variable and sets `GIT_TRACE2`, `GIT_TRACE2_PERF` and
     `GIT_TRACE2_EVENT` to `0` (overrides a `trace2.*` config target), so tracing is never read as a git problem.
  4. `head` = the listing's `<remote>/HEAD` target, `name` = `ask()` (`work._default_branch`). Settled when `name` and
     `head` agree, or only one is known (`strict`: only `name` counts), AND that ref is in the listing: return it.
     `strict` with a `name` whose ref is not in the listing is `CannotTell` naming it, with no probe.
  5. Otherwise (unnamed, not fetched, or `name` and `head` disagree) probe EVERY listed ref: one
     `git cat-file --batch-check` fed `<ref>:<folder>` for each ref and record folder (`cat-file` expands no `*`).
     Any hit: `CannotTell` saying why, with `git fetch <remote> <default>` and `git remote set-head <remote> --auto`.
     No hit (zero refs too): `(None, note)`; the note says the default branch was not read and why.
- `accepted(sdlc_dir, repo_root, ...)`: accepted ADRs and PDRs, each with `kind` and text. A stem in both folders is
  `CannotTell` naming both. A repository-URL `system_root` adds a note; PDRs are still read. A read with no records says
  which folders at which ref were read, so a folder pointed somewhere empty is visible.
- `applicable(records, unit, text, paths)`: items `everything`, `feature:<name>`, `path:<glob>`, `contract:<name>`,
  bare component. No items or an unknown prefix applies. An unreadable unit applies every `feature:` record; unreadable
  goal text applies every word-matched record. Every `## Governing decisions` section is removed from the matched text.
- Goal unit: `work._declared_unit`; for a goal that reads no declaration (`not work._reads_a_declaration`, local mode),
  `features.parse_body` of the goal file (its `Feature:` line). An exception, `read_ok` False or an unreadable goal file
  means unreadable.
- Answers: `## Governing decisions`, one bullet per id, `- <id>: complies|not relevant -- <reason>` or
  `- <id>: conflicts -- "<sentence>" <reason>`. Read with `reuse._section_lines(..., every=True)` / `_bullets`: EVERY
  section of that heading counts, in dossier, plan and reviewer text alike. A repeated id with any `conflicts` is a
  conflict. Errors: missing id, unknown verdict, empty reason, quote not in the record
  (whitespace-normalised). A conflict refuses even when its quote is wrong.
- `judge(sdlc_dir, goal, documents, extra_paths=(), ...)` returns `(applicable, errors, conflicts, note)` and turns every
  exception into one `could not read decisions: <why>` error. All gates call it; none re-implements it.
- CLI: `brief <goal>`, `check <goal> [--stage research|plan]`, `lint`; `--sdlc`, `--repo-root` as today. Exit 0 clean,
  1 findings, 2 usage or cannot tell. `brief` prints applicable records in full, one title line per other accepted
  record, the answer format and a north-star pointer; or `no decision records exist` / `could not read decisions: <why>`.
  `binding` and `check-design` call the same `default_ref`; a `None` ref stays their exit 2 (cannot tell).

## Steps

Each step: write the named failing tests, run them and see them fail for the stated reason, write the minimal code, run
green. Then break each listed clause ALONE, see a named test go red on the documented command, restore. Record each
break and failing test in the phase note. No test is skipped, xfailed or quarantined.

### Step 1: record set, applicability, brief and lint (`decisions.py`, `architecture_doc.py`)
Tests in `tests/test_decision_records.py` (temp bare origin with `origin/HEAD`, helpers as `tests/test_decisions.py`):
accepted-only, applicability table, brief output, unreadable cases, no-records cases, PDR lint; pin
`test_binding_stays_adr_only`. Resolver cases: default unnamed or unfetched with records only on a FETCHED FEATURE
BRANCH (`CannotTell`); the same with no records anywhere (passes, note); gh and `<remote>/HEAD` disagreeing;
`work.remote` mistyped; broken ref and missing object; local goal with a `Feature:` line; `decisions_dir` set to the
ADR folder. One existing test changes: in `tests/test_decisions.py` the `default=""` case of
`test_the_binding_verb_exits_2_and_never_says_none_when_it_cannot_tell` first runs `git remote set-head origin -d`,
because `binding` now falls back to `<remote>/HEAD` (git 2.56 sets it on fetch). `_record_findings(..., need_must_not)`; `_check_decisions` becomes a call to a
folder-taking function. An accepted PDR without `must_not` still binds (fail closed); lint reports it.
Breaks: default-ref read replaced by the working tree; `status == accepted` filter; each `applies_to` form; the
empty/unknown-prefix applies rule; unreadable unit; local `Feature:` parse; unreadable text; size cap; shared stem;
ADR-folder collision; each `default_ref` clause (missing remote, stderr or non-zero listing, agreement, only one of
gh and `<remote>/HEAD` known, fetched check, `strict`, `strict` named but absent, probe over every ref, probe hit);
the `GIT_TRACE*` strip and the `GIT_TRACE2*=0` setting; `.git`-ancestor rule; `must_not` requirement.
The strict, one-known and `strict`-absent cases sit in `test_unsettled_default_probes_every_fetched_ref`, the trace
cases in `test_no_records_says_so`, the single-branch and fetch-failure cases in
`test_pr_reads_the_fetched_default_branch_or_refuses`.
The one-known case: gh silent and a fetched `<remote>/HEAD` returns its records (break: require both known, red).
The trace case: a record-less repository passes with `GIT_TRACE=1` set, and with a `trace2.normalTarget=1` config.
Run: `python3 -m pytest tests/test_decision_records.py tests/test_decisions.py tests/test_adr_lint.py`.

### Step 2: answer check and research closure (`decisions.py`, `phase_report.py`, `phase_gate.py`)
- `cmd_start` (research, plan, plan_review, review) prints the brief after the banner lines, only when records apply or
  cannot be read; a crash prints `could not read decisions` and does not stop the start.
- `cmd_end` for `research`, after the boundary is recorded and printed: errors or conflicts give exit 2; a conflict first
  runs `loop.py record <sdlc> <goal> parked "<id>: \"<quote>\" <reason>" --qkind needs_decision` (subprocess). A failed
  park is printed and the exit stays 2. With no records: one stderr line `no decision records exist`, exit unchanged.
- `start_refusal`: before the existing branches, `plan` judges the dossier; `implement` judges dossier and plan. It
  returns text and never raises, and ignores `gates.phase_record`.
Tests (`tests/test_decision_gates.py`, real CLIs, local goals backlog, fixture PDR): the park with the sentence quoted;
start refusals; a `proposed` record and a branch or working-tree status flip do not bind; hostile answers (fence, id
prefix of another, missing reason, wrong quote, quote split over lines, a SECOND section saying conflicts).
Breaks: the park call; exit 2 on a failed park; missing-id, verdict, reason and quote checks; conflict refusal; fence
awareness; `every=True`; the plan branch and the implement branch of `start_refusal`; its exception-to-text wrapper.

### Step 3: plan completeness and plan-review approval (`reuse.py`, `work.py`)
- `check_plan` appends the plan's decision errors and conflicts outside the legacy return (`red_green check-tests`
  inherits them).
- `record_plan_review` gains `review_output=""` and the CLI `--review-output <file>`. New `_decision_review_refusal`,
  run for approving verdicts before `record_verdict`, independent of `verify.enforce` and legacy status: the plan answers
  every id, the reviewer answers every id, no conflict in dossier, plan or reviewer text, records readable. On a
  process/command route the reviewer text is the receipt `findings` and `--review-output` is refused; on subagent/inline
  it is the file, required when records apply. With none, print `no decision records exist` to stderr.
- An approval that passed with records applying writes `decisions_answered` (those ids) into the plan-review record.
Tests: plan omitting one id refused by both commands; complete plan with reviewer omitting an id refused; unreadable
records (corrupt ref, oversize) refuse approval and leave no record or log row; `FIX-FIRST` still records; no records
passes and says so.
Breaks: plan-side ids; reviewer-side ids; reviewer conflict; dossier conflict; the readable check; the route rule for
`--review-output`; the call's place before `record_verdict`; the `check_plan` append inside the legacy path.

### Step 4: `work.py pr` (`work.py`)
- `_adr_record_refusal` covers both folders; a URL `system_root` skips only the ADR folder.
- New `_decision_answer_refusal`, directly after it (before anything is pushed). First, with no `run` call: no `.git`
  at or above the worktree, or no remote (`decisions._git`), means no records, pass with no fetch. Otherwise
  `name = _default_branch(path, run)`; when named, `git fetch <remote> +refs/heads/<name>:refs/remotes/<remote>/<name>`
  through `run` (failure refuses; a bare `<name>` writes only `FETCH_HEAD` in a narrowed clone); then
  `default_ref(..., strict=True)`, which refuses a named default that is still absent. Rebuild with `git diff --name-only <remote>/<base>...HEAD` paths added, require each
  id in the dossier or the plan (`reuse.dossier_text`, `plan_copies`), refuse any conflict. Goal unit as in the
  Contract. Goal text: the local goal file, or `review_context._fetch_issue` (no new `gh` site). Refusal text carries
  the unattended lever, as `_adr_record_refusal`.
- Same function, only with `gates.plan_review` on and a recorded review: every id that applies WITHOUT the diff paths
  must be in the record's `decisions_answered`, else refuse with "run a fresh plan-review and record it (the plan need
  not change)". Diff paths are left out because the plan-review brief cannot list them, so a re-review could never pass.
- Register both new functions in `ENFORCEMENT_GATES`; regenerate
  `python3 skills/sigma-doctor/scripts/enforcement_table.py > docs/enforcement.md`.
Tests (real git worktree, fake `gh` as `tests/test_adr_pr_refusal.py`): record accepted on origin after research
refuses `pr` and nothing is pushed; answering it in the dossier passes; a record matched only by a diff path; fetch
failure; accepting or editing a PDR on the branch refused; a `--single-branch` clone of a non-default branch with the
accepted record only on the default refuses.
Breaks: the fetch; the fetch's destination refspec (bare `<name>` again: the single-branch test goes red on the
refusal text, which must name the record id); fetch failure refuses; diff paths; dossier-or-plan union (each side); conflict; PDR folder in the
accepted-record loop; the URL early return; the no-fetch early pass; `strict`; the `decisions_answered` check, its
gate-on condition and its exclusion of diff paths.
Run: `python3 -m pytest tests/test_decision_gates.py tests/test_adr_pr_refusal.py tests/test_work.py` (`test_work.py`
asserts exact `run` call lists; its non-git worktrees must see no new call).

### Step 5: reviewer brief (`review_context.py`)
`plan-review`, `code-review`, `pr-review`: when records apply, add the brief, and replace the opening sentence "State
findings first, then end with ..." with "State `## Governing decisions` first, answering every id, then findings, then
end with ..." (first, so the 32,768-byte findings cap keeps it). Unreadable: add the `could not read` line. None: the
brief is byte-identical to today.
Tests: section and reworded sentence present with records, unchanged without. Breaks: the records-present condition; the
phase list; the reworded sentence.

### Step 6: config, docs, ratchets
Config key; `docs/architecture-doc.md` (PDR format, `applies_to` forms, brief, answers, `check`/`lint`);
`docs/configuration.md`; retro wording; `CHANGELOG.md` `Unreleased` with a "before you upgrade" note (repos that already
hold accepted ADRs are gated on upgrade; lever: add the `## Governing decisions` section; no off switch; a `work.remote`
that names no configured remote now refuses where other remotes exist).
Run: `python3 -m pytest tests/test_enforcement_table.py tests/test_config_discoverability.py tests/test_docs.py
tests/test_no_private_names.py tests/test_no_network_in_core.py tests/test_no_direct_gh.py
tests/test_no_direct_gh_prose.py tests/test_bk_gate.py` and `python3 evals/phase_context_budget.py --table` (no row
over its ceiling). Then `.sdlc/affected/always.txt`, `reuse.py rerun`, the full suite against the baseline run.

## Definition of done

`python3 -m pytest tests/test_decision_records.py tests/test_decision_gates.py tests/test_decisions.py
tests/test_adr_lint.py tests/test_adr_pr_refusal.py tests/test_new_infra_gate.py tests/test_reuse_gate.py
tests/test_phase_record_gate.py tests/test_phase_report.py tests/test_work.py` passes; no new failure against the
baseline; every listed break was seen red; the five `done_when` criteria map below.

## Decisions

- One `judge` function for all gates; a crash is a refusal there, so TD-2's fail-open wrapper never sees an exception.
- A stem present in both folders is refused rather than kind-qualified.
- One resolver, one rule when the default cannot be settled: probe every fetched ref, refuse only if one holds records.
  So a record-less repository is never refused for an unnamed, unfetched or disagreeing default.
- Every section of the answer heading is read, rather than refusing duplicates.
- With `gates.plan_review` on, `pr` also needs the recorded reviewer answers. A record accepted after the review then
  needs a re-recorded review (same plan bytes) besides the maker's answer in the dossier.
- A directory with no `.git` in it or above has no default branch, so nothing binds (keeps non-git fixtures working);
  a present but broken repository is `CannotTell`.
- `--review-output` is maker-supplied on subagent/inline routes, the same trust as the verdict word there.

## Cost and limits

Per gate: a fixed number of git processes at any record or branch count (two per folder plus three for ref resolution)
and one `gh` default-branch read (an existing call); the ref listing, the probe input (refs x 2 lines), bytes read and
brief title lines grow linearly, so 100x records means a 100x longer title list; 1 MiB cap per record. `pr` adds one
fetch and one issue read. No lock, table or new write. Recovery is to rerun. A re-run `end research` with a standing conflict posts
a second park comment.
Unverified and to be stated in the PR: Cursor, Codex, a real process-route reviewer emitting the lines, model judgement
of conflicts. Limits, also for the PR:
- The local ref is as fresh as the last fetch outside `pr`. A default that is not fetched, with records on no fetched
  ref, passes with a note until `pr` fetches it. With no `gh` answer `pr` fetches nothing, so the same note passes there.
- Offline (no `gh` answer) the gates before `pr` trust the local `<remote>/HEAD`, which `git remote set-head` can move.
- `system_root` and `decisions_dir` come from agent-editable config, which is gitignored, so it cannot be read from the
  default branch. A folder pointed somewhere empty reads as no records; only the "read <folders> at <ref>" line shows it.
- Reviewer answers are enforced when `record-plan-review` runs. With `gates.plan_review` off, `pr` accepts maker answers
  alone; a record that applies only through a diff path never needs a reviewer answer.
- On subagent and inline routes `--review-output` is written by the maker.
- Merge and later pushes are not re-checked.

## Reuse
- RU-1: step 1 factors the folder reader out of `binding()` and keeps `record()` as the only parser.
- RU-2: new `applicable()` in step 1.
- RU-3: step 1 takes the goal unit from `work._declared_unit` (step 4 and the other gates share it through `judge`).
- RU-4: step 2 reads answers with `reuse._section_lines` (extended with `every`) and `reuse._bullets`, loaded inside the function.
- RU-5: step 1 parameterises `architecture_doc`'s record lint for PDRs.
- RU-6: step 4 extends `_adr_record_refusal`.
- RU-7: step 2 extends `phase_gate.start_refusal`.
- RU-8: step 3 adds the refusal beside `_plan_inputs_refusal`.
- RU-9: step 2 parks through `loop.py record`.
- RU-10: step 3 reads the receipt `findings` with `reviewer._read_receipt`.

## Tests
- `tests/test_decision_records.py::test_only_accepted_default_branch_records_of_both_kinds_are_listed`
- `tests/test_decision_records.py::test_each_applies_to_form_and_its_unreadable_fallback`
- `tests/test_decision_records.py::test_brief_prints_applicable_in_full_and_titles_of_the_rest`
- `tests/test_decision_records.py::test_unreadable_records_are_never_reported_as_none`
- `tests/test_decision_records.py::test_no_records_says_so`
- `tests/test_decision_records.py::test_pdr_lint_requires_must_not`
- `tests/test_decision_records.py::test_binding_stays_adr_only` pin: the infra gate must not accept a PDR
- `tests/test_decision_records.py::test_unsettled_default_probes_every_fetched_ref`
- `tests/test_decision_records.py::test_a_missing_configured_remote_is_cannot_tell`
- `tests/test_decision_records.py::test_a_local_goals_feature_line_selects_feature_records`
- `tests/test_decision_records.py::test_a_pdr_folder_equal_to_the_adr_folder_is_refused`
- `tests/test_decision_gates.py::test_conflict_parks_at_research_with_the_sentence_quoted`
- `tests/test_decision_gates.py::test_a_failed_park_and_a_wrong_quote_still_refuse`
- `tests/test_decision_gates.py::test_start_plan_and_implement_refuse_missing_or_conflicting_answers`
- `tests/test_decision_gates.py::test_hostile_answer_sections_do_not_count`
- `tests/test_decision_gates.py::test_plan_omitting_an_id_is_refused_by_check_plan_and_record`
- `tests/test_decision_gates.py::test_approval_needs_the_reviewers_own_answers`
- `tests/test_decision_gates.py::test_pr_refuses_a_newly_applicable_unanswered_record`
- `tests/test_decision_gates.py::test_pr_reads_the_fetched_default_branch_or_refuses`
- `tests/test_decision_gates.py::test_pr_requires_the_recorded_reviewer_answers_when_plan_review_is_on`
- `tests/test_decision_gates.py::test_pr_refuses_a_branch_that_accepts_or_edits_a_pdr`
- `tests/test_decision_gates.py::test_proposed_or_branch_edited_record_does_not_bind`
- `tests/test_decision_gates.py::test_unreadable_records_refuse_plan_approval`
- `tests/test_decision_gates.py::test_a_repository_with_no_records_passes_every_gate_and_says_so`
- `tests/test_decision_gates.py::test_reviewer_brief_carries_decisions_only_when_records_apply`

## Test map
- AC-1: `tests/test_decision_gates.py::test_conflict_parks_at_research_with_the_sentence_quoted`
- AC-2: `tests/test_decision_gates.py::test_plan_omitting_an_id_is_refused_by_check_plan_and_record`
- AC-3: `tests/test_decision_gates.py::test_pr_refuses_a_newly_applicable_unanswered_record`
- AC-4: `tests/test_decision_gates.py::test_proposed_or_branch_edited_record_does_not_bind`
- AC-5: `tests/test_decision_gates.py::test_unreadable_records_refuse_plan_approval`, `tests/test_decision_gates.py::test_a_repository_with_no_records_passes_every_gate_and_says_so`
