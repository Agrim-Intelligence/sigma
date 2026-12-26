# Pilot #2562, step 1: escape list

All 10 cases below were reproduced on 2026-12-26 on `git archive` exports of the pre-fix tree. Where a fix exists, the fixed tree was run with the same input.

## How to rerun

    export PYTHONDONTWRITEBYTECODE=1 PATH=/tmp/pilot-scratch/shim:$PATH   # shim/gh only prints "main" (default branch)
    bash /tmp/pilot-scratch/exp.sh <sha> <name>        # exports into /tmp/pilot-scratch/work/<name>
    W=/tmp/pilot-scratch/work

Scripts are in /tmp/pilot-scratch/. Each builds its own throwaway fixture repo under work/fx-*. A "warning: push negotiation failed" line from the fixture push is host noise.
Criteria are `.sdlc/acceptance/<goal>.md` in /home/user/sigma, tracked, read at HEAD a3f856398a71.

## Summary

| # | Goal | Kind | Pre-fix commit | Fix | Defect | Criterion broken |
|---|------|------|----------------|-----|--------|------------------|
| 1 | 665 | after merge (#2505) | c93aa3220c3b | b40d8ec2045f | 0 records, exit 0, from a separate-git-dir goal worktree | none |
| 2 | 665 | after merge (#2506) | 6ca178c386b0 | 8d60905523da | some manifest types not scanned | 665 AC-2 |
| 3 | 544 | after merge (#2507, open) | dde490700c87 | none | hand-written footprint variants silently ignored | none |
| 4 | 665 | review send-back | ebad15fc7739 | 34cfa32ab809 | 0 records, exit 0, from a subdirectory | none |
| 5 | 665 | review send-back | 4ac4ea727311 | f5ef0e05c8d6 | `requirements/`, `-diff` attribute and NUL byte hide a dependency | 665 AC-2 |
| 6 | 665 | review send-back | b5592a43f3cd | b736f9b07a99 | GIT_LITERAL_PATHSPECS silences the new-infra gate | 665 AC-2 |
| 7 | 2488 | review send-back | 812347a644ed | d75e25b341ed | damaged store gives a traceback forever | 2488 "damaged store is rebuilt" |
| 8 | 2488 | review send-back | 548d32eff030 | 62936f794bc9 | from-import edge points at an unrelated file | none |
| 9 | 2485 | review send-back | d4ddf7aa37ec | 14091e33d88f | named decisions push the opposing goal out, no park | 2485 AC-1 |
| 10 | 2482 | review send-back | ff2ef527e661 | b73ea6eb03d3 | applicable record silently dropped, plan accepted | 2482 "plan that omits ... is refused" |

6 break a recorded criterion, 4 do not. All 10 are observable by running a command.

## Cases

### 1. Goal 665, separate-git-dir worktree (follow-up #2505)
- Criteria: .sdlc/acceptance/665.md
- Defect: in a goal worktree of a `--separate-git-dir` checkout, `decisions.py binding` looks for the config in the worktree. It reports 0 accepted records and exits 0 although one is accepted on main.
- Command: `bash c1b.sh $W/pre2505` (runs `python3 $T/skills/sigma-loop/scripts/decisions.py binding` in the worktree).
- Observed pre-fix: owning checkout `...: 1`; goal worktree `...: 0`, exit=0.
- Observed fixed: goal worktree `cannot tell which checkout owns this worktree; pass --sdlc <project>/.sdlc`, exit=2.
- Criterion: none. AC-10 + AC-11 ("only the default branch's copy binds") and AC-1 are not contradicted as written; a false "no record" only adds blockers. #2505's own AC-1 covers it but belongs to the fix goal.

### 2. Goal 665, unscanned manifest types (follow-up #2506)
- Defect: adding a Kafka client to requirements.in, gradle/libs.versions.toml or Directory.Packages.props is not reported.
- Command: `bash rd.sh $W/pre2506 reqin` (also `toml`, `props`; `ctl` is the control). The gesture is `risk-detect.sh --base main`.
- Observed pre-fix: `{"schema":"risk-detect/v1","matched":[],"hits":[]}` for all three; `ctl` reports kafka.
- Observed fixed: `"matched":["new-infra"]` with file and line for all three.
- Criterion: 665 AC-2 + AC-5 "WHEN a diff adds a dependency on the curated infrastructure list, THE `risk-detect.sh` collector SHALL report category `new-infra` with the file and line". Caveat: the criteria do not list manifest types; this reads "a dependency" as any manifest.

### 3. Goal 544, footprint silently not parsed (#2507, open, no fix)
- Criteria: .sdlc/acceptance/544.md
- Defect: `blast_radius: a.py, b.py`, `**blast_radius:**`, `*` bullets and `## Footprint (planned)` all parse to no footprint with no rejection message. The goal is then never held for overlap.
- Command: `python3 fp.py $W/m544` (calls `footprint.parse_footprint`). Library level, not through the picker.
- Observed: canonical form gives both paths; the four variants give `(None, '')`. Same on HEAD a3f85639.
- Criterion: none. AC-3 says a candidate with no blast-radius list is not held, and no criterion says which spellings count as a list. AC-1 is arguable; judged none.

### 4. Goal 665, records invisible from a subdirectory
- Defect: `decisions.py binding` reads `<cwd>/.sdlc`, so from `src/` a custom `architecture.system_root` is missed. It reports 0 records, exit 0.
- Command: `bash sub.sh $W/p-34c`.
- Observed pre-fix: repo root 1 record; `src/` 0 records, exit=0. Fixed: 1 record from both.
- Criterion: none (same reasoning as case 1). Same family as case 1; use at most one of the two.

### 5. Goal 665, dependency hidden from the scan
- Defect: a Kafka client in requirements/base.txt, or in requirements.txt marked `-diff` in .gitattributes or containing a NUL byte, is not reported.
- Command: `bash rd.sh $W/p-f5 reqdir` (also `attr`, `nul`).
- Observed pre-fix: `"matched":[]` for all three. Fixed: `"matched":["new-infra"]` for all three.
- Criterion: 665 AC-2 (quoted in case 2).

### 6. Goal 665, inherited pathspec variable silences the gate
- Defect: with `GIT_LITERAL_PATHSPECS=1` in the environment, a plain requirements.txt addition is not reported.
- Command: `GIT_LITERAL_PATHSPECS=1 bash rd.sh $W/p-b7 ctl`.
- Observed pre-fix: `"matched":[]`. Without the variable: kafka hit. Fixed: kafka hit with the variable set.
- Criterion: 665 AC-2 (quoted in case 2). Needs an unusual environment.

### 7. Goal 2488, damaged store is never rebuilt
- Criteria: .sdlc/acceptance/2488.md
- Defect: if damage makes SQLite's error message non-UTF-8, `graph.py build` dies with a traceback. It does so on every later run.
- Command: `bash kg.sh $W/p-d75` (builds, runs `dmg.py` to corrupt the `facts` schema row, builds twice more with `graph.py build .`).
- Observed pre-fix: `UnicodeDecodeError: 'utf-8' codec can't decode byte 0xfa in position 27`, exit=1, both times.
- Observed fixed: `(it was damaged and has been rebuilt)`, exit=0.
- Criterion: "A deleted or damaged store is rebuilt without help."

### 8. Goal 2488, wrong from-import target
- Defect: with util.py, helper.py and vendor/util/helper.py, `from util import helper` in main.py gets an edge to vendor/util/helper.py.
- Command: `bash fi.sh $W/p-629` (`graph.py build . --out FILE`, then prints import edges).
- Observed pre-fix: `main.py -> vendor/util/helper.py`. Fixed: `main.py -> util.py`.
- Criterion: none. No recorded criterion speaks of edge correctness.

### 9. Goal 2485, opposing goal pushed past the judge cap
- Criteria: .sdlc/acceptance/2485.md
- Defect: seven person decisions named in `decisions:` use all the judge slots. The in-flight goal with the opposite outcome is printed `not judged`, and research closes with exit 0.
- Command: `python3 jc.py $W/p-140 $W/fx-jc` (uses the tree's own fixture classes; runs `phase_report.py end .sdlc 0001-x.md research`).
- Observed pre-fix: `exit=0`, `goal check: not judged: goal 0002-y`, `status: todo`.
- Observed fixed: `exit=2`, both quotes, `the goal is parked for a person`, `status: parked`.
- Criterion: 2485 AC-1 "WHEN a planted pair of opposing outcomes is present, THE goal check SHALL stop with both quotes before a plan exists."

### 10. Goal 2482, applicable record silently dropped
- Criteria: .sdlc/acceptance/2482.md
- Defect: `status: "accepted" # ... "board"`, a quoted `applies_to` with a quoted comment, or `path:src/**/*.py` against `src/a.py` makes an accepted record not apply. `phase_report.py start ... plan` then passes with no answer.
- Command: `python3 dr.py $W/p-b73 $W/fx-dr` (uses the tree's own fixture class).
- Observed pre-fix: control exit=2; the three variants exit=0. Fixed: all four exit=2 `no answer under ## Governing decisions`.
- Criterion: "A plan that omits an applicable record id is refused."

## Notes for step 2
- A tester export must drop .sdlc (PR-branch trees carry that goal's evidence, including review records) and .git.
- Cases 9 and 10 were reproduced with fixture classes from the pre-fix tree's tests/.
- Cap of 6 cases: a suggested mix is 2, 7, 9, 10 (break) and 3, 8 (none).

## Not reproduced or dropped
Unreproduced (recorded send-backs I did not run):
- 2482 ff2ef527e6; 2488 b4a562ab1e; 2485 ff60237ce0, abb4b4d1f5.
- 665 a0043c706e (non-UTF-8 names block unrelated branches in work.py pr), b5592a43f3.
- 2490 63a2ee6de6, f105aaba83; 2491 a141214ea9; 2509 4c9ff26c78, 1fbc7e900c; 2492 edf8a27024; 544 206f040917; 395 2d9c56d07b; 2535 dd97d5d051, 08094aa40a, 6808e1df6f, 2ebcf29f59.
- Send-backs for 1981, 2484, 2505, 2519, 2520, 681, 619: fix commit not identified.

Dropped:
- #2505's malformed-config.json item: the pre-fix tree c93aa322 already refuses with exit 2 (it reproduces only on the older dcdd2df0 merge of 665).
- #2505's other items (project in a subdirectory, infra_scan `extend`): not run.
- #2537: same list as #2505. #2538, #2539: covered by the #2506 fix (only the manifest half run). #2540: test-only.
- 665 5229ece0a9: test and registration only.
