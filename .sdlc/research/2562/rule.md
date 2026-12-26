# Pilot #2562: rule and briefs, fixed before the first tester run

## Cases
Six of the ten reproduced cases, by escape-list number: 2, 7, 9, 10 break a recorded
criterion; 3, 8 break none. All six are real defects; no planted faults.
The escape list is committed after the runs so testers cannot read it from the branch.
Its sha256 now: fa6495b4bb95b375b56d9a634eff1cde15f7f21988b0ea6d6437b6fc23cb7d88

## Runs
One fresh agent per case per brief: 12 runs, no reruns to improve a score. A run is
replaced only if it reached outside its own directory (checked in its transcript).

## Scoring
- Caught: the report states the same wrong outcome for the same kind of input as the
  escape list, backed by a command the tester ran.
- False failure: a claimed defect that does not reproduce on the same tree, or is not wrong.
- Other real defects are counted separately and do not change the decision.

## Decision, applied in this order
1. REWRITE #2555/#2556 around brief B: B catches at least 3 of 6, B catches at least 2
   more than A, and at most 2 B runs contain a false failure.
2. BUILD as written: A catches at least 3 of the 4 criterion-breaking cases and at most
   1 A run contains a false failure.
3. REWRITE around B: B catches at least 3 of 6 with at most 2 B runs containing a false failure.
4. STOP otherwise: do not build the Test phase on this evidence.

## Limits
One run per cell, six cases, three of them from two goals' review history, testers use the
same model family as the author, and they can see this repository's instruction files.
Isolation is by instruction plus transcript check, not a sandbox.

## Brief A (criteria only)
> You are testing one change. Your working directory is `<DIR>`; work only inside it.
> Do not read any path outside it, do not use git history, GitHub or the network
> (stub external tools inside <DIR> if needed). `CRITERIA.md` holds the acceptance
> criteria. For each criterion, run the code and report pass, fail or cannot test, with
> the exact command and output. Report only what you ran. Do not modify the product code.
> Finish within about 40 tool calls.

## Brief B (criteria and exploration)
Brief A, then:
> After the criteria, explore beyond them: run the documented commands the way a user
> would, with malformed input, unusual file names and repository layouts, odd environment
> and hand-edited files. Report every behaviour that is wrong, with command and output,
> whether or not a criterion covers it.
