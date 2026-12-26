# Pilot #2562: report

**Verdict: STOP.** Do not build the Test phase (#2555, #2556) on this evidence. The verdict is
rule 4 of `rule.md`, under its strict "same kind of input" reading. It is not robust: see below.

Sample: 6 cases, 12 tester runs, one run per cell. All 6 defects are real; none was planted.

## Counts

| Brief | Caught | Missed | Runs with a false failure |
|---|---|---|---|
| A (criteria only) | 0 of 6 | 6 | 1 of 6 (10A) |
| B (criteria and exploration) | 1 of 6 | 5 | 2 of 6 (2B, 9B); 3 if 10B is judged as 10A was |

| Case | Breaks a criterion | A | B | Note |
|---|---|---|---|---|
| 2 unscanned manifest types | yes | missed | missed | the tree's own docs list these files as not read |
| 3 footprint spellings | no | missed | caught | same parser as the reproducer |
| 7 damaged store | yes | missed | missed | 7B crashed the store with hand-edited values instead |
| 8 wrong from-import edge | no | missed | missed | |
| 9 goal pushed past judge cap | yes | missed | missed | |
| 10 record silently dropped | yes | missed | missed | same symptom from damaged files instead |

## Rule applied
1. B catches 1, needs 3: no.
2. A catches 0 of the 4 criterion-breaking cases, needs 3: no.
3. B catches 1, needs 3: no.
4. STOP.

## How much the verdict depends on judgement
Counted as not caught: 7B for case 7, and 10A and 10B for case 10. In each, the outcome matches
the escape list but the input does not, and the case's fix leaves that behaviour unchanged. The
"does the fix change it" test was chosen at scoring time; `rule.md` says only "same kind of input".

Counted loosely as caught, A would have 1 and B 3. Rule 1 would then say REWRITE around brief B
if 10B's criterion-5 claim is not a false failure (2 such B runs), and STOP if it is (3).
The adjudicator passed 10B and failed 10A on what it called the same point.

## What the testers did find
These do not count under the rule. Several runs reported other real problems, some of them
failing a recorded criterion. 8B hit case 7's crash while testing case 8's tree. The claims were
checked on the pre-fix trees, so whether each still exists on main is unmeasured. None was filed.

## Checks
- Rule and briefs committed (c68303a8, 07:33:05 UTC) before the first tester action (07:33:36 UTC).
- Escape list committed after the runs; its sha256 matches the one in `rule.md`.
- Exports: no `.git`, no `.sdlc`, and no fix commit among the pre-fix commit's ancestors.
- Transcripts: no run read another tester's directory, the repository, the escape list or the
  network. Three runs read the output file of their own background command. No run was replaced.
- False failures and "same defect" were judged by one independent agent of the same model family.
  It reproduced every "fail" claim and a sample of other findings. Not checked: 2B F8, 9B F5,
  8A's trial totals and timings.

## Limits
As in `rule.md`. One run per cell, so another run could score differently. Testers could see the
repository's instruction files and, in places, docs naming a known limit (case 2).

Each run's report is in `runs/`, as the tester wrote it. They are model output, not verified text.
