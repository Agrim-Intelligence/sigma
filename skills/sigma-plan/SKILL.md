---
name: sigma-plan
description: Write a bite-sized implementation plan with files, tests, and done criteria before edits. Use in Plan or /sigma-plan.
---

## Codex path resolution

Codex has no `CLAUDE_SKILL_DIR`. In each command, replace `${CLAUDE_SKILL_DIR}` with the
absolute directory of this installed `SKILL.md` (shown in the skill catalog); never run an
empty path. Claude keeps its provided value.

# sigma-plan

Detailed selection triggers: [selection](references/selection.md).

## Context-efficient inspection

Locate first: `rg --files` for paths, `rg -n` for symbols or claims. Read only the
relevant lines in a bounded range, widening only when the boundary is unclear; never
dump whole files or broad search output. Save bulky test or diagnostic output to a
scratch file and inspect its exit status and focused matches or a bounded tail. Do
not hide failures; keep secrets out of the scratch file. Guidance, not a measured savings claim.

## 1. Scope check
If the spec spans multiple independent subsystems, split it into **separate plans**, each producing working, testable software on its own.

## 2. File structure (decide decomposition first)
Map which files are **created / modified** and each one's single responsibility; files that change together live together (split by responsibility, not by layer). List them under `## Files`; follow the rule `python3 "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/zones.py" classify <path>` prints for each (`unknown`,
`unreachable` or could not run: follow the surrounding code). Never restructure an existing file
unilaterally (legacy: only on `intent: yes`, a non-drafted acceptance criterion naming it, else
extend it by sprout or wrap at one seam, sending dropped improvements to retro's `Deferred roots`).

State these when a plan creates or reshapes a module ([design principles](references/design-principles.md), [sources](references/design-principles-sources.md)): each new module's owning actor, split no finer (P1); one deep module over a thin chain, naming what it hides; role-shaped interfaces business code declares and receives by constructor, never instantiating DB/HTTP/LLM clients (P5, P4); retry/cache/logging as wrappers, not subclasses (P9); "tell" methods, not getters (P8); an extension point only for a recorded real variant or plan-review force (P2); one named home per new rule; a merge says why duplicates are one piece of knowledge (P10).

## 3. Tasks — right-sized + bite-sized
- A **task** is the smallest unit with its own test cycle worth a reviewer's gate, ending in an **independently testable deliverable**. Fold setup/config/docs into the task that needs them; split only where a reviewer could reject one and approve its neighbor.
- Each **step** is one action (~2–5 min): *write the failing test → run it, watch it fail → minimal code to pass → run, green.* Steps never end in a literal commit: `sigma-loop` step 6's `work.py commit` is the ONLY commit for this goal, made once by the orchestrator, and a step that runs `git commit` defeats its secret scan (`sigma-loop`'s no-phase-commits rule); leave the worktree uncommitted.

## 4. Definition of done
State each task's proof: command, expected output, the goal's `done_when`.

Write `## Tests`: 1–25 backticked pytest selectors (or `runner: path > suite > test`), one per bullet, or `none: <reason>` (docs-only).

A file selector covers every collected test. Else `work.py pr --no-tests <reason>`.

Write `## Test map`, or affected-only verify runs the full suite: one `- AC-<n>: <test file>::<test>` bullet per criterion. `python3 "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/reuse.py" brief .sdlc "<goal>" plan` prints the skeleton.

After step 5, run `python3 "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/red_green.py" check-tests .sdlc "<goal>"`: exit 2 fails Plan; fix what it names.

## 5. Write it to disk — `.sdlc/plans/<goal-stem>.md`
The plan is an **artifact**, not a message: save it under `.sdlc/plans/`, named for the goal. Downstream reads the file:

- **`sigma-plan-review` is asked to run author-blind** (`review.independent`): a fresh reviewer opens the plan from disk; code cannot prove it did.
- **The hard plan-gate** (`gates.hard_plan_gate`) refuses unplanned source twice. On Claude Code the `PreToolUse` hook denies the EDIT unless a plan under `.sdlc/plans/` is fresher than `plan_freshness_hours`. On **every** host `work.py pr` refuses the PUSH unless **this goal** has a plan there. With `work.enabled` off only the hook applies (`/sigma-doctor` says so).
- **The PR reviewer** checks the change against it, so the plan must reach the goal's BRANCH too (`work.py pr` refuses a push missing it — #1548).

## Hand off
The finished plan goes to **`sigma-plan-review`** (never skipped) before any edit: it verifies each claim against real code and stress-tests what breaks after it ships.
