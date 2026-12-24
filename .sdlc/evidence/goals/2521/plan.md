# Plan: #2521 — instruction-size budget: real file sets and measured characters per token

**Status: approved** at review round 4, an extra round the owner allowed. Reviewer notes for the implementer:
- Haiku's 2.43 in Research came from a looser method; do not copy it into `token_ratios.json`.
- Require figure and date range only on measured entries.
- Measure early: the required Opus and Sonnet figures need session records, which a fresh cloud container will not have.
- `stopping.md` belongs on the `land-session` conditional list, as task 3 says.

## Research
- `evals/skill_structure.py`: `CHARS_PER_TOKEN = 4`, calibrated on OpenAI's `cl100k_base`. Used by the structural gate (5,000-token compaction cap per `SKILL.md`), by `evals/skills/smoke.py`, and by `evals/phase_context_budget.py`.
- `evals/phase_context_budget.py`: nine roles, no `--land` role. `goal-slot` counts `sigma-goal/SKILL.md`, its `selection.md`, and `running.md`.
- A `--land` session is told to follow `sigma-goal/references/land.md`, then steps 3 to 6 of `/sigma-loop` with `running.md`, `progress.md`, `filing.md`, `landing.md`.
- A goal slot is told to run steps 2 to 7 (`picking.md`), so `sigma-loop/SKILL.md`, `picking.md`, `running.md`, `progress.md`, `filing.md`, `landing.md`.
- Measured here from session records (tool results of 6,000+ characters; this session only): `claude-opus-5-6` 2.49 characters per token (12 samples), `claude-sonnet-5-6` 2.25 (9), `claude-haiku-5-5` 2.43 (3). Small and not specific to skill prose.
- At 4 characters per token, 0 of 46 skills exceed the compaction cap; at 3, 9 do; at 2.5, 14 do, including `sigma-loop`, `sigma-goal` and `sigma-orchestrate`. If the low ratio is right, those skills lose their tails after a compaction.

## Decision this plan takes
This goal measures, reports and fixes the phase budget. It does **not** change the structural gate's verdict: switching its ratio would turn 14 skills red at once and needs its own goal (shrink or waive), decided by the owner. The gate keeps 4 and prints an advisory list at the measured Claude ratio.

## Role file sets (exact tuples, asserted by test)
- `land-session`: `sigma-goal/SKILL.md`, `sigma-goal/references/land.md`, `sigma-loop/SKILL.md`, and loop references `picking.md`, `running.md`, `progress.md`, `filing.md`, `landing.md`. `picking.md` is included because step 3 of the loop sends the reader there for the pre-checks.
- `goal-slot`: `sigma-loop/SKILL.md` and loop references `picking.md`, `running.md`, `progress.md`, `filing.md`, `landing.md`, `stopping.md` (the slot is told to run steps 2 to 7). `sigma-goal/SKILL.md` and its `selection.md` are removed: no instruction in `sigma-loop/SKILL.md` or its references tells a slot to read them (searched 24 December 2026). The change says so.
- Conditional, listed as data with a reason and not counted: `verify-hold.md` (only on a held verify), `control-level.md` (only with `--autonomy`), `killed-merge.md` (only after a killed merge), `sigma-loop/references/selection.md` (skill selection, before the run), `sigma-orchestrate/references/follow-ups.md` (only when routing a follow-up in a batch).
- Further conditional entries: for `goal-slot`, `sigma-goal/references/land.md` (only on `--land`); for `land-session`, `sigma-goal/references/selection.md` (skill selection, before the run) and `sigma-goal/references/cloud-burst.md` (only before a cloud launch).
- Reading of AC-3: "instructed to read" means on every run of that role. Conditional reads are named, with their condition, so the omission is visible.

## Measurement method
For each model id, per interval between two assistant calls in one record: new tokens = (input + cache creation + cache read on call B) - (the same on call A) - (output of call A). Ratio = characters of the tool results in the interval / new tokens.
- The interval is every tool result between the **first** line of call A and the first line of call B: lines of one message id resume after results of parallel tool calls have appeared.
- Repeated usage snapshots of one id are merged as `phase_report.py` does (latest non-null value wins). An id counts once across all files.
- Scan session records recursively, including `subagents/*.jsonl`.
- Reject an interval that has an attachment, queued command, user text or snapshot, compaction, model switch, a tool result with any non-text block (image, document, tool reference), a non-positive delta, or fewer than 6,000 characters.
- A call with no usage rejects the interval that spans it; it is never bridged.
- No `.md`-only filter: such samples barely exist. Record as limits that samples are mixed tool output, not skill prose; that read output carries line-number prefixes; and that retained thinking can bias the subtraction.
- A "family" is the exact model id. `provisional` is true exactly when the sample count is under 20; provisional entries may drive the advisory, labelled as such. With no Claude entry, or no `token_ratios.json` under the given root, the second column prints `unmeasured`, never a fallback to 4.

## Files
- Create `evals/chars_per_token.py` (the method above; reads records on request; no network, no writes).
- Create `evals/token_ratios.json`: per model id the figure, sample count, date range, method and limits, or `unmeasured`.
- Modify `evals/skill_structure.py`: `estimate_tokens(text, chars_per_token=CHARS_PER_TOKEN)`; advisory list of skills over the cap and of gates falling past it at the measured ratio; correct the docstring (the verdict now depends on the estimator, and the largest passing skill is no longer 3,837 tokens).
- Modify `evals/phase_context_budget.py`, `evals/phase_context_budget.json`, `evals/README.md` (budget section), `docs/privacy.md` (what reads session records).
- Modify `tests/test_phase_context_budget.py` (the nine-role set assertion becomes ten), `tests/test_skill_structure.py`; create `tests/test_chars_per_token.py`.
- Modify `skills/sigma-goal/references/land.md` (the sentence about budgeted files); add an entry under `## Unreleased` in `CHANGELOG.md`.

## Tasks
1. **Ratio script.** Failing fixture tests with a hand-computed ratio: a clean interval is counted; parallel tool calls whose id lines resume after results are counted whole; one case per rejection rule including a non-text block and a call with no usage; a repeated id merges and counts once across two files. Then the script.
2. **Measure.** Run it, write `evals/token_ratios.json`. Failing test: the file has model entries not all `unmeasured`, including `claude-opus-5-6`, `claude-sonnet-5-6` and `claude-haiku-5-5`; each has figure, sample count, date range, method, limits and `provisional`, which is true exactly when the count is under 20. A model that could not be measured says `unmeasured`, and a model with no accepted sample says so. `claude-opus-5-6` and `claude-sonnet-5-6` must carry figures. `claude-haiku-5-5` may be `unmeasured`: under the rejection rules the reviewer found no accepted Haiku sample.
3. **Roles.** Failing tests asserting both exact tuples, and a derived check for each role: every `references/*.md` mention, markdown link or backticked path, in **every** counted file of the role, including bare sibling links such as `(verify-hold.md)`, is in the role's files or its conditional list. Resolve each mention against the file's folder, then the skill folder, then the repo root; a `references/` mention that resolves nowhere fails; any target under a `references/` folder counts. Add `stopping.md` to the `land-session` conditional list (a land session never takes step 7). Plant a skill-relative backticked mention inside a reference file as a control. Then change `PHASES`. Any further mention the check finds is added to one of the two lists with its reason.
4. **Second column.** Failing test that the table and `--json` carry both estimates, the second from the lowest recorded Claude ratio, and `unmeasured` when the file is absent. Ceilings stay on `words` and `est_tokens`.
5. **Advisory.** Failing test that the gate exits 0 on today's tree and prints both advisory lists.
6. **One ceiling reset.** First update the sentence in `sigma-goal/references/land.md` (lines 7-8) that says it is outside the budgeted files. Then set the `land-session` and new `goal-slot` ceilings at the measured values, note reason and date in `_comment`, leave the other ceilings unchanged.
7. **Controls.** Extend the planted-500-words test so `land-session` fails too (plant in `running.md`); drop `landing.md` from `goal-slot` and see the more-than-5% failure and the derived check fail; disable one rejection rule and see its test fail.

## Risks
- A ratio from one machine and two days may be wrong; it is advisory only here.
- Raising `goal-slot` looks like budget growth. It is a measurement correction; the comment and the pull request must say so.

## Follow-up to raise with the owner, not built here
Skills over the compaction cap at the measured ratio. Confirm with a count on the skill files themselves before shrinking anything.

## Tests
- `tests/test_chars_per_token.py`
- `tests/test_phase_context_budget.py`
- `tests/test_skill_structure.py`

## Test map
- AC-1: `tests/test_chars_per_token.py`
- AC-2: `tests/test_phase_context_budget.py`
- AC-3: `tests/test_phase_context_budget.py`
- AC-4: `tests/test_phase_context_budget.py`, `tests/test_skill_structure.py`

## Done when
All four criteria on the issue hold, the three test files and both eval commands pass, and each control was seen red.

## Amendments (implementation day)
Added 24 December 2026. The approved text above is unchanged.
1. **Files, add:** `tests/test_goal_land.py`. The docstrings at about lines 778-801 say `land.md` costs no phase budget, which is false once `land-session` counts it. Correct the wording; the assertions stay.
2. **Task 2, where records come from:** a fresh container has no `claude-opus-5-6` or `claude-haiku-5-5` session records. The orchestrating session produces them by running short subagents on those exact models that make sequential large file reads. `token_ratios.json` must state that those samples came from such measurement runs, not ordinary work. The rejection rules and `provisional` rule apply unchanged.
3. **Other drift checked (by reading, nothing run):** no other task changes.
   - `_double_context` in `evals/regression/mutators.py` will pad `skills/sigma-loop/SKILL.md` (first file of `goal-slot`) after task 3. Its tests assume no particular file, and the matrix pin does not hash the gate's content. No edit expected.
   - `tools/test_deps.json` and `tools/ci_shard_weights.json` need no hand-written entry for `tests/test_chars_per_token.py`: an unmapped test is always selected, and an unweighted one gets the median weight. Both files are generated.
