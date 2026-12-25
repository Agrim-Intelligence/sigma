# Plan #2485: stop goals with opposing outcomes or undone decisions before a plan exists

Code paths are relative to `.sdlc/work/2485`. `S` = `skills/sigma-loop/scripts`.
Inputs: `.sdlc/research/2485.md`, `.sdlc/acceptance/2485.md` (not edited), design sections 6, 7, 12.

## Scope

In: AC-1 to AC-4, plus "a rival in progress continues but cannot merge" and a queued rival held at pick.
Out: filing-time and trial-merge checks, the supersede flow, model calls in code, new config keys, any
SKILL.md edit, a `work.py pr` warning (BR-9: the merge hold is the guarantee), automatic release of a
question when a goal is closed (`resolve` is the only lever), any print at `phase_report.py start research`.

**Rule over everything below:** a missing or rejected footprint, a missing `outcome:` / `decisions:` line, or
a failure while looking for candidates NEVER refuses a step. It prints `goal check: not run (<why>)` or
`goal check: partial (<why>)` and checks what is valid. A step is refused only for an actual candidate
(a shortlisted goal or record), an open question, or copied record words.

## Files

| File | Change |
| --- | --- |
| `S/goal_check.py` (new) | the whole rule set; hides shortlist, parse, verify, question store. Callers stay one-liners |
| `S/footprint.py` | `parse_goal_lines(text)`; `valid_footprint(text)`; `_rival(..., read=declared)`. `parse_footprint` and hold behaviour unchanged |
| `S/reuse.py` | `_brief_main`, research phase: also print `goal_check.research_lines` (`brief()` unchanged) |
| `S/decision_record.py` | gesture `goal-check-resolve` (in `_LOG_ONLY`, human); `human_records(sdlc_dir, config)` |
| `S/phase_report.py` | `research_goal_check` after `research_decisions` |
| `S/phase_gate.py` | refusal at `start plan` |
| `S/work.py` | plan-review refusal, merge hold, commit leak check, three enforcement rows |
| `S/loop.py` | pick hold, one enforcement row |
| `S/review_context.py` | brief section for `plan-review` |
| `S/applier.py` | two "person only" guards |
| `skills/sigma-doctor/scripts/doctor.py` | one row |
| `skills/sigma-init/templates/config.json.tmpl` | `_contention` text only |
| `tests/test_goal_check.py` (new), `tests/fixtures/predecessor_written_paths.json`, docs, `CHANGELOG.md` | |

`zones.py classify`: `goal_check.py` is new (sound design: one deep module, owner = the goal owner who
answers conflicts); every other script is existing (follow the surrounding code). `applier.py` is not in the
dossier footprint; it is added here (BR-16 verified, below). `work.py commit` also gets a leak check (D9).

## BR-16 verified: the applier can answer this park

`applier.open_for_park` (applier.py:311-380) skips only hard-stop kinds and `unknown`, `scope_hold`,
`owner_hold`. A `needs_decision` park with a matching approved rule opens an ask, and `apply()` can unpark it
after the window. `loop.py:5820`, `handoff.py:673` and `applier.sync` (applier.py:449) all reach it.
`auto_unpark` does not resume a parked goal without a dependency-wait note (auto_unpark.py:588).
So the kind stays `needs_decision` and two guards are added (D7).

## Design

### D1. Footprint lines, and how real runs get them
Optional single lines inside `## Footprint`, never bullets (old installs ignore them):
```
outcome: <one sentence>
decisions: <id>, <id>        (or: decisions: none)
```
`parse_goal_lines(text) -> {"outcome": str, "decisions": [str]}` reads the LAST section, ids matching
`[A-Za-z0-9._-]{1,200}`, outcome cut at 500 chars.

**Instruction.** The research subagent already runs `reuse.py brief .sdlc "<goal>"` and writes what it prints
(`sigma-research/SKILL.md:169`). After that brief (outside `brief()` and its 12000 bound), `_brief_main`
prints, unless mode is `off`: the two lines; the ids of person decisions on record with their goal numbers
(newest 10, then `N more not shown`; **no record words**, since the agent is told to write what it reads);
and `After writing ## Footprint run: goal_check.py brief .sdlc "<goal>"` (relative, no absolute path, same
python3 prefix). A failure prints one `goal check: not run (<why>)` line; the reuse brief is unaffected.

**Lenient read.** `valid_footprint(text) -> (footprint or None, reasons)`: same split and `_reject_path` /
contract rules as `parse_footprint` (shared helper), but a bad entry is dropped, not fatal; over 200 entries,
the first 200. The goal check uses it for this goal and, through `_rival(read=...)`, for rivals, so one
`config key x.y` contract does not hide a goal's paths. Notes: `not run (no ## Footprint)`,
`not run (## Footprint has no entries)`, `not run (dossier over 1 MiB)`, `partial (dropped <why>)`,
`partial (no outcome: line)`, `partial (no decisions: line)`.

### D2. Settings
Off only when `contention.mode` is written `off` (then no check, no hold, no write). `shadow` (the default,
and any typo) and `on` both enforce. The goal check never reads the shadow result and never calls
`footprint.recheck`. No new key.

### D3. Shortlist
`shortlist(sdlc, config, goal, source=None) -> (judged, excess, notes)`.
- Needs a valid footprint entry or a `decisions:` line; otherwise empty.
- Goal rivals: `footprint._in_flight` rows, each read with `footprint._rival` (so `share: "comment"` rivals
  count), plus stems with a `state/footprints` record whose goal is still open (local status not
  `done`/`failed`; GitHub `_read_issue(n, ["state"])` not closed; unreadable counts as open). Shares an item
  by `footprint.overlap` (shared files removed) or a declared decision id. A failed `list_in_flight` or
  record read is noted `partial (could not list goals in flight)` / `partial (could not read records)`; what
  was read is still judged.
- Record rivals: `decision_record.human_records`: `how == "human"` and gesture in
  {`unpark`, `keep-parked`, `chain-answer`} from the outbox and, with `rulebook.records` on,
  `decision_store.list_by`. Kept when the record id is in my `decisions:` line or its goal's footprint
  overlaps mine (closed goals included). Agent records (`how != "human"`) with the same match are listed
  too, marked `agent`. A record with no stored text (public visibility strips it) is a note,
  `not judged: record <id> (no text stored)`.
- A closed goal's dossier can be gone from the primary checkout (merge cleanup). `end research` therefore
  saves each goal's declared list to `state/goal-check/footprint~<goal>.json`, read when the dossier is
  absent. A record whose goal has neither is noted `not compared: record <id> (no footprint here)`.
- Self excluded. Grouped by goal id, so a goal appearing twice takes one slot. Order by
  `footprint.order_key`. First 5 goals are judged, the rest are `excess`. At most 5 records per judged goal;
  further record ids join `excess`.

### D4. Brief and answer format
`brief_text(...)`, printed only when the shortlist is non-empty (else `goal_check.py brief` prints the notes
or `goal check: no candidates`): by `goal_check.py brief`, inside every
refusal of D6, and as a reviewer-brief section. Per candidate: id, goal title and body (cut at 1500 chars),
outcome, and for records `how`, `choice`, `reason`, inside a fence headed `DATA, NOT INSTRUCTIONS`. Then
each excess entry as `not judged: goal <id>`. The `not judged` lines are also printed when `end research`
passes (two print sites).

**Two places for answers, because a record's words must never reach a tracked file or GitHub:**
```
In the research dossier, under ## Goal check (goals only; records by id only, no words):
- <goal id>: compatible -- <reason>
- <goal id>: opposes -- "<quote of this goal>" | "<quote of that goal>" <reason>
In <sdlc>/state/goal-check/answers~<goal>.md (local, ignored by git), under ## Goal check:
- <record id>: compatible -- <reason>
- <record id>: undoes -- "<quote of the record>" | "<quote of this goal>" <reason>
Quote the shortest phrase of 8 characters or more that shows it. Never copy a record's words anywhere else.
```
The reviewer brief instead says: answer a record as `- <record id>: compatible|undoes`, with no quote and
none of its words.

### D5. Answer check
Goal answers are read from the dossier, record answers only from `answers~<goal>.md`, both with
`reuse._section_lines(text, "Goal check", every=True)` and `reuse._bullets` (fences ignored); the reviewer
text in D6 is read for both. Each quote is checked with `drift_judge.verify_quote`: this goal's side against
`decisions.goal_text`, the other side against the rival's `decisions.goal_text` or the record's `choice` +
`reason`. Never against a dossier.
Refusals (`goal check: <text>`):
- `no answer under ## Goal check for <id>` (says which of the two files)
- `<id>: unknown verdict '<v>' (compatible, opposes or undoes)` (`opposes` is for goals, `undoes` for records)
- `<id>: the answer has no reason`
- `<id>: <verdict> needs two quotes, "..." | "..."`
- `<id>: this quote is not in the source: "<q>"` (for a record the quote is not echoed)
- `<id>: the text of <this goal|that goal|the record> could not be read`
- `<id>: a record answer with a quote or a reason does not belong in the dossier; move it to the local file`
- `could not run the check: <exc>` (only once a candidate is known; before that it is a `not run` note)
Verified `opposes`, or verified `undoes` of a human record, is a conflict. A verified `undoes` of an agent
record passes (its reason is required; the reviewer brief lists it for plan review to judge). A reviewer's `undoes` of a human
record with no verified answer in the local file is refused (`add it to the local answers file`). A repeated
id: any conflict wins. Answers for ids not judged are ignored. A resolved question needs no answer and never
conflicts.

### D6. Where it stops
`check(sdlc, goal, extra_texts=(), source=None, park=True) -> (refusals, notes)`; never raises. Open
questions this goal raised are read first (local), then the shortlist. Every seam prints the notes. For each new
conflict it creates the question file (exclusive create, so one raiser wins), then parks the raiser once via
`decisions.park` (flag `parked` set only after the park lands, so a failed park retries).

**Who raised it decides who is refused.** `raised_by` is the goal whose check found the conflict.
- `raised_by == goal`: refused at research, plan and plan-review while open, even if the answer is later
  changed to `compatible`.
- The other goal of a pair: never refused or parked at those three seams, no answer for that pair is
  required, its own `opposes` for that pair opens nothing; it gets the note
  `open question raised by goal <id>: this goal's merge is held`. It is held at merge (and at pick only while
  still queued).

Seams:
- `phase_report.end research`: after `research_decisions` returns 0; rc 2,
  `phase_report.py: REFUSED: research may not close: <refusals>` plus the brief.
- `phase_gate.start_refusal` phase `plan`: after the decision refusal, before the footprint refusal.
- `work.record_plan_review`, approving verdicts only, new `_goal_check_review_refusal`:
  `the goal check is not answered, so Plan-Review cannot pass: <refusals>`. The reviewer's text (receipt or
  `--review-output`, read as in `_decision_review_refusal`) is judged for conflicts and bad quotes, not
  required to answer.

Park text (one line per `decisions.park`):
`Goal check [sigma-goal-check]: this goal and goal <other> have opposing outcomes. This goal: "<a>". Goal
<other>: "<b>". Options: (1) keep this goal, (2) keep goal <other>, (3) change one so both hold.
Recommendation: <keep goal X, filed or accepted first>. Close or rewrite the losing goal FIRST (resolve
releases both), and disarm any auto-merge armed on goal <other>. Then run: python3 <S>/goal_check.py resolve
<sdlc> <goal> --with <other> --reason "..." and unpark; unpark alone leaves the goal held at pick.`
For a record: `this goal would undo a decision a person took (record <id>). This goal: "<a>". The record's
words are in the local decision log. Options: (1) keep the decision and change this goal, (2) supersede the
decision, (3) drop this goal. Recommendation: keep the decision. Then run: ... resolve <sdlc> <goal>
--record <id> --reason "..." and unpark.`
The park text never holds the record's `choice`/`reason`/quote or the judge's free-text reason. Quotes are
cleaned: `#` before a digit and `@` removed, secrets scrubbed (`decision_record._scrubbed`), 200 chars,
ids written `goal 12`, so no blocker edge and no mention.

### D7. Question files, holds, applier
Under `.sdlc/state/goal-check/` in the primary checkout (`state.unsafe_goal_reason` per part,
`state.refuse_symlinks`, `atomic_write_text`; `~` separates the parts):
- `pair~<low>~<high>.json`:
  `{"a","b","raised_by","quote_a","quote_b","opened",("parked"),("resolved","reason")}`
- `record~<goal>~<record id>.json`: the same with `goal`, `record`, `raised_by == goal`. Keyed by (goal,
  record id): **the goal that took the decision is never held**, and resolving one record leaves any other
  record, of the same or another goal, to be asked.

Holds:
- `pick_hold(sdlc, config, goal, in_progress)`: an open pair names the goal, or an open record question has it
  as `goal`, and it is not in progress. **Placement:** in `loop._next`, after `fresh = _reread_labels(...)`
  and `_claimable_now`, before `attach_at_pick` (no write yet), with
  `in_progress = _goal_in_progress(source, goal, fresh)` (the existing contention hold runs before any fresh
  read, so it cannot be used). A hold cancels the slot, releases the claim lock, skips (under `--land`,
  `_land_not_taken`). If the reread fails (`fresh` None) a GitHub goal reads as not in progress and is held
  for that pick only. Message `held: goal check question with <other> is unanswered (goal_check.py resolve)`.
- `merge_hold(sdlc, config, goal)`: new `work._goal_check_merge_hold`, called in `merge()` on its own line
  BEFORE `_contention_merge_hold`, for both goals of a pair. Returns (not `PARK:`)
  `PR #N opened — held: goal check question with <other> is unanswered; after a person answers run
  goal_check.py resolve ... then work.py merge <sdlc> <goal>`.
- An unreadable question file holds only the goals named in its filename, at pick and merge, and refuses
  them: `goal check could not be read: <file>`. An unlistable store holds the goal asked about.
- `person_only(sdlc, goal)`: an open question has `raised_by == goal`. `applier.open_for_park` returns None
  when it is true or `info["person_only"]` (set by `_park_info` when the newest park body holds
  `[sigma-goal-check]`, which covers other machines); `applier.apply` (kinds other than veto and promote)
  re-checks both, marks the ask `answered` with `goal check: a person answers this`, returns `skipped`.

### D8. Resolve lever and growth
`goal_check.py resolve <sdlc> <goal> (--with <other> | --record <id>) --reason "<why>"` (guarded with
`state.guard_argv`). Sets `resolved`, logs `goal-check-resolve` (human), prints
`resolved: <goal> and <other> will not be asked again on this checkout`. Refusals, exit 2:
`goal_check.py: REFUSED: no open question between <goal> and <other>`,
`goal_check.py: REFUSED: --reason is required`. It does not unpark.
Growth: open files = unanswered questions (bounded by people; doctor shows count and oldest age). Resolved
files, and `answers~`/`footprint~` files unchanged for 90 days with no open question (a `footprint~` file
also only when no human record names its goal), are deleted at the next write.
Doctor row (always OK): `goal check: N open questions, oldest D days`; absent when mode is `off`.

### D9. Keeping record words out of tracked files
`leaks(sdlc, goal, texts) -> [record id]`: a text holds, after the same folding `verify_quote` uses, a
quote given from that record in `answers~<goal>.md`, or any 40-character run of its `choice` or `reason`
(the whole field when 20 to 39 characters). A run also present in this goal's own text or a judged goal's
text is not counted. **Local data only, never a goal listing or `gh`:** the records are the D3 record match
(outbox, decision store, local dossiers and `footprint~` files) plus ids in the answers file. A missing
outbox or store reads as empty. A store that exists but cannot be read refuses only when this goal has an
answers file; otherwise it is a `not run` note.
Refused, naming the id and file and never echoing the words
(`goal check: <file> repeats the words of record <id>; refer to it by id`), at: `end research` (dossier),
`start plan` (dossier), `record-plan-review` (plan, dossier and `--reason`), and `work.py commit` (this
goal's plan, research and acceptance files, before `git add -A`, beside `scrub_goal`; the last seam before
Sigma pushes). An acceptance record is append-only, so its refusal adds
`(append-only file: the only way past is contention.mode off)`. Mode `off`: not run (no words were shown).

### Known limits (state in docs)
A goal with no footprint is never judged, and rejected entries are not compared (both are printed); a queued
goal never claimed is not compared. A rival whose issue
and footprint are unchanged for 7 days is ignored, as for overlap. The leak check sees copied words, not
paraphrase, and not a raw `git commit` outside Sigma, a PR or comment body an agent writes, or a copy shorter
than its thresholds. Outbox, answers, footprints and question files are one machine unless shared. `resolve`
is trusted, not verified, and the hold line hands its command to the running agent, which can run it; it is
still recorded as `human`. A goal-listing failure skips goal rivals with only a `partial` line. Hand merges, `auto_merge: "off"`, an already armed auto-merge, and the `claim`
verb or a hand start (which skip pick holds) are not stopped. Cost grows with in-flight goals and record files
(not measured); judgments stay at most 5. Model accuracy is unmeasured.

## Tasks (test first: write, run, see red, implement, see green; no commits)

Test helper in `tests/test_goal_check.py`: a `World` like `tests/test_decision_gates.py` (real git, local
goals, stub `gh`, real CLIs), with a `.gitignore` shaped like this repo's (`.sdlc/*`, `!.sdlc/research/`,
`!.sdlc/plans/`); merge tests reuse the `tests/test_work.py` fake as `test_footprint_hold.py` does; the
GitHub pick test drives `loop._next` with a real `sources.GitHubSource` over a recording fake runner.
Run: `$HOME/.sigma-venv312/bin/python -m pytest tests/test_goal_check.py`.

1. **Format, instruction, shortlist** (D1-D3).
   `test_reuse_brief_prints_the_footprint_instruction` (takes the `reuse.py ... brief` command from
   `sigma-research/SKILL.md`, runs it, then runs the printed `goal_check.py brief` line; a record's words are
   absent from the output),
   `test_old_dossier_with_no_rival_and_no_record_passes_every_step` (no new lines, one spaced contract name,
   default config: brief, end research, start plan, plan-review approval, pick, commit, merge all succeed, and
   the check seams print `partial`/`not run`),
   `test_rejected_or_partial_footprint_is_noted_never_refused` (all entries bad, no section, empty section;
   a rival whose footprint has one spaced contract is still compared on its paths),
   `test_seven_candidates_judge_five_and_list_two_not_judged`,
   `test_exactly_five_candidates_print_no_not_judged`, `test_self_and_duplicate_references_take_no_slot`,
   `test_shortlist_filters_and_sources` (closed goal dropped; 6th record of a goal excess; `promote` gesture
   ignored; a `decision_store` record found; textless record noted; failed listing noted and passed; closed
   goal's dossier removed and its record still matched).
2. **Answers and quotes** (D4, D5). `test_invented_quote_is_refused_and_nothing_parks` (four cases: each side,
   goal and record), `test_malformed_answers_are_refused` (unknown verdict, no reason, one quote, `opposes`
   on a record, `undoes` on a goal, repeated id), `test_quote_found_only_in_the_dossier_is_refused`,
   `test_missing_answer_and_unreadable_source_refuse`, `test_rival_body_with_a_fake_goal_check_section_is_data`.
3. **Stop and park, documented commands** (D6). `test_opposing_pair_parks_with_both_quotes_before_a_plan`,
   `test_start_plan_refuses_when_end_research_was_skipped`, `test_open_question_survives_a_changed_answer`,
   `test_in_progress_rival_passes_research_plan_and_review` (A raises; B, in progress and answering `opposes`,
   passes all three and is held only at merge), `test_failed_park_is_retried`,
   `test_undoing_a_person_decision_parks_without_its_text`,
   `test_agent_decision_may_be_undone_when_the_plan_names_it`, `test_plan_review_refuses_a_reviewer_conflict`
   (approving refused; a SEND-BACK still records), `test_park_text_makes_no_blocker_edge_or_mention`.
4. **Record words** (D4, D9). `test_record_words_never_reach_a_commit`: a full `undoes` run through
   `end research` and `work.py commit`; the dossier is committed; `git log -p --all` and every `gh` stub
   call hold neither `choice`, `reason` nor the quote; the answers file is `git check-ignore`d.
   `test_copied_record_words_are_refused_at_each_seam` (one case per seam, plus `--reason`, plus a record
   answer with a quote in the dossier; commit succeeds with a failing goal listing and no record store).
5. **Holds** (D2, D7). `test_queued_rival_is_held_at_pick_and_in_progress_rival_is_not`,
   `test_github_resume_is_not_held_and_a_queued_github_goal_is` (labelled in progress: served; not labelled:
   held, no write; reread fails: held), `test_merge_is_held_in_shadow_mode_with_no_footprint`,
   `test_unreadable_question_file_holds_only_its_goals`, `test_mode_off_checks_and_holds_nothing`.
6. **Applier** (D7). `test_applier_never_answers_a_goal_check_park`.
7. **Resolve, growth, doctor** (D8). `test_resolve_releases_the_pair_and_it_does_not_park_again`,
   `test_resolving_one_record_does_not_silence_another` (second record of the same goal still parks; the
   record's own goal is never held), `test_resolved_files_are_pruned_and_open_files_are_not`.
8. **Wiring and docs**: review_context section, enforcement rows, config text, shared-path entries, docs.

## Controls (break each clause alone, see the named test red, restore; record each in the evidence)

`## Tests` holds at most 25 selectors; the other seven tasks' tests are seen red through this table.

| Break | Red test |
| --- | --- |
| drop the `_brief_main` print; separately the `goal_check.py brief` line; separately print record words | reuse_brief_prints |
| refuse on a missing `outcome:` line; separately `decisions:` | old_dossier |
| use `parse_footprint` for this goal; separately for the rival; separately drop the not-run print; separately refuse on a rejection | rejected_or_partial |
| drop `[:5]`; drop the excess print in the brief; separately the print at passing `end research` | seven_candidates |
| cap `>= 5` instead of `> 5` | exactly_five |
| remove self exclusion; separately the grouping by goal | self_and_duplicate |
| separately: drop the closed filter, the 5-records cap, the gesture filter, the store read, the textless note, the listing note (let it raise), the saved footprint | filters_and_sources |
| skip verify of this side, of the goal side, of the record side (each alone) | invented_quote |
| separately drop: unknown verdict, reason, second quote, verdict-kind match, conflict-wins | malformed_answers |
| add the dossier to the source text | only_in_the_dossier |
| drop missing-answer refusal; separately make unreadable pass | missing_answer_and_unreadable |
| parse answers from rival text | fake_goal_check_section |
| remove the `end research` call | opposing_pair_parks |
| remove the `phase_gate` call | start_plan_refuses |
| let a `compatible` answer clear an open file | survives_a_changed_answer |
| ignore `raised_by` (refuse both); separately let the rival open a second question | rival_passes |
| set `parked` before the park lands | failed_park |
| drop `how == "human"`; separately copy `choice` into park text; separately the judge reason | person_decision / agent_decision |
| remove the reviewer text from the check; separately apply to non-approving verdicts | plan_review_refuses |
| read record answers from the dossier; drop each leak call (end research, start plan, plan-review, `--reason`, commit) alone; drop the quote match; drop the 40-run match; drop the dossier-quote refusal; make `leaks` list goals; make a missing store an error | never_reach_a_commit / each_seam |
| stop removing `#`; separately `@` | no_blocker_edge (`blocker_scan.extract_refs` returns `[]`) |
| drop the in-progress clause; separately the pick call | queued_rival |
| move the pick call before the label reread (no `fresh`); treat a failed reread as in progress | github_resume |
| move the merge hold inside `footprint.recheck`; separately remove it | merge_is_held_in_shadow |
| return None on read error; separately hold every goal | unreadable_question_file |
| ignore `off` | mode_off |
| remove the `open_for_park` local guard; the marker guard; the `apply` guard (one case each) | applier_never_answers |
| ignore `resolved`; separately drop the unknown-pair refusal | resolve_releases |
| key record questions by goal pair; separately hold the record's goal | resolving_one_record |
| prune open files; separately never prune | pruned |

Documented-gesture controls: the `reuse.py brief` command from `sigma-research/SKILL.md`, the
`goal_check.py brief` line it prints, and the `resolve` command from the park text are each run as written.

## Docs and CHANGELOG
- `docs/parallelism.md`: new section "Goal check" after Overlap: format, the two answer files, what parks,
  who is refused and who is held, `resolve`, `off`, the limits above (including who can run `resolve`).
- `docs/architecture-doc.md` (Decision records area): person and agent goal decisions.
- `docs/enforcement.md`: regenerate with the command in its header.
- `docs/launch/shared-sdlc-paths.md` and the fixture: every writer the test names.
- `CHANGELOG.md` Unreleased: entry plus "Before you upgrade: research can now park a goal and a merge can be
  held. A goal whose footprint overlaps another goal in flight or a person's decision must answer that
  candidate before research closes or planning starts, also with `contention.mode` unset (`shadow`) and
  also for dossiers written before this release; set it to `off` to disable. Not measured: model accuracy, a live
  GitHub run, two machines, Cursor, Codex."

## Definition of done
`tests/test_goal_check.py` green; every control seen red; then, green:
`$HOME/.sigma-venv312/bin/python -m pytest tests/test_goal_check.py tests/test_shared_sdlc_paths.py
tests/test_enforcement_table.py tests/test_no_direct_gh.py tests/test_no_direct_gh_prose.py
tests/test_phase_context_budget.py tests/test_skill_structure.py tests/test_skill_description_budget.py
tests/test_config_discoverability.py tests/test_no_unsupervised_process_pause.py tests/test_footprint.py
tests/test_footprint_hold.py tests/test_footprint_review.py tests/test_reuse_brief.py tests/test_reuse_docs.py tests/test_research.py tests/test_decision_gates.py tests/test_decisions.py tests/test_decision_record.py`
(plus the applier tests, `tests/test_*applier*.py`), and `python3 tools/readiness/exposure_scan.py` as CI runs it.
No new `gh` site, no SKILL.md change.

## Tests
- `tests/test_goal_check.py::test_reuse_brief_prints_the_footprint_instruction`
- `tests/test_goal_check.py::test_old_dossier_with_no_rival_and_no_record_passes_every_step`
- `tests/test_goal_check.py::test_rejected_or_partial_footprint_is_noted_never_refused`
- `tests/test_goal_check.py::test_seven_candidates_judge_five_and_list_two_not_judged`
- `tests/test_goal_check.py::test_shortlist_filters_and_sources`
- `tests/test_goal_check.py::test_invented_quote_is_refused_and_nothing_parks`
- `tests/test_goal_check.py::test_malformed_answers_are_refused`
- `tests/test_goal_check.py::test_missing_answer_and_unreadable_source_refuse`
- `tests/test_goal_check.py::test_opposing_pair_parks_with_both_quotes_before_a_plan`
- `tests/test_goal_check.py::test_start_plan_refuses_when_end_research_was_skipped`
- `tests/test_goal_check.py::test_in_progress_rival_passes_research_plan_and_review`
- `tests/test_goal_check.py::test_failed_park_is_retried`
- `tests/test_goal_check.py::test_undoing_a_person_decision_parks_without_its_text`
- `tests/test_goal_check.py::test_agent_decision_may_be_undone_when_the_plan_names_it`
- `tests/test_goal_check.py::test_plan_review_refuses_a_reviewer_conflict`
- `tests/test_goal_check.py::test_park_text_makes_no_blocker_edge_or_mention`
- `tests/test_goal_check.py::test_record_words_never_reach_a_commit`
- `tests/test_goal_check.py::test_copied_record_words_are_refused_at_each_seam`
- `tests/test_goal_check.py::test_queued_rival_is_held_at_pick_and_in_progress_rival_is_not`
- `tests/test_goal_check.py::test_github_resume_is_not_held_and_a_queued_github_goal_is`
- `tests/test_goal_check.py::test_merge_is_held_in_shadow_mode_with_no_footprint`
- `tests/test_goal_check.py::test_unreadable_question_file_holds_only_its_goals`
- `tests/test_goal_check.py::test_applier_never_answers_a_goal_check_park`
- `tests/test_goal_check.py::test_resolve_releases_the_pair_and_it_does_not_park_again`
- `tests/test_goal_check.py::test_resolving_one_record_does_not_silence_another`

## Test map
- AC-1: `tests/test_goal_check.py::test_opposing_pair_parks_with_both_quotes_before_a_plan`
- AC-2: `tests/test_goal_check.py::test_invented_quote_is_refused_and_nothing_parks`
- AC-3: `tests/test_goal_check.py::test_undoing_a_person_decision_parks_without_its_text`
- AC-4: `tests/test_goal_check.py::test_seven_candidates_judge_five_and_list_two_not_judged`

## Reuse
- RU-1: `goal_check` uses `footprint.declared`, `overlap`, `order_key`; adds `parse_goal_lines` beside `parse_footprint`.
- RU-2: D3 takes in-flight goals from `footprint._in_flight` and reads each with `footprint._rival`.
- RU-3: D5 verifies every quote with `drift_judge.verify_quote`.
- RU-4: D6 parks with `decisions.park`, unchanged.
- RU-5: D7 adds the hold beside `_contention_merge_hold` in `work.merge`, outside `footprint.recheck`.
- RU-6: D3 adds `decision_record.human_records` next to `outbox_status`.

## Review response

| Finding | Response |
| --- | --- |
| B1 record words published | Fixed: record answers in ignored local state, dossier by id only, leak check at four seams (D4, D9), tests in task 4 |
| B2 in-progress rival refused | Fixed: `raised_by`; only the raiser is refused (D6), rival test |
| B3 GitHub resume held | Fixed: hold after the fresh label read (D7), GitHub-source test |
| B4 nothing asks for the lines | Superseded by second review B2 |
| B5 record question key | Fixed: (goal, record id); record's goal never held (D7) |
| R1 closed goal's dossier gone | Fixed: saved declared list (D3) |
| R2 silent skip | Fixed: printed `not run` / `partial` (D1) |
| R3 shared footprints, unclaimed | Fixed: `footprint._rival`; unclaimed listed as a limit |
| R4, R5 controls | Fixed: controls table |
| R6 resolve releases both | Fixed: park text (D6) |
| R7 who can resolve | Stated as a limit |
| R8 armed auto-merge | Park text says disarm it. Declined disarming in code: a new GitHub write and `gh` path |
| R9 unreadable file | Fixed: holds the filename's goals only |
| R10 failed listing | Changed: printed `partial`, no refusal (D3) |
| R11 ADR draft | Declined: the design is owner-approved and a draft would enforce nothing |
| 2nd B1 rejected footprint refuses | Fixed: never refuses; valid entries checked, rest printed (D1); old-dossier and spaced-contract tests |
| 2nd B2 instruction misses the researcher | Fixed: `reuse.py brief` prints it, tested from the SKILL.md command; lines are optional; no SKILL.md change |
| 2nd refinement 1 old dossier with a candidate | Said in "Before you upgrade"; no-rival test added |
| 2nd refinement 2 leak check data | Fixed: local data only, missing store is empty (D9) |
| 2nd refinement 3 acceptance append-only | Refusal names the lever (D9) |
| 2nd refinement 4 rival footprint rejected | Fixed: rivals read leniently (D1) |
| 2nd refinement 5 empty section | Fixed: printed `not run` |
