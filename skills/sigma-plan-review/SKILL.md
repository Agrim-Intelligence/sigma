---
name: sigma-plan-review
description: Adversarially verify a plan against code and post-ship risks before implementation. Use in Plan-Review or /sigma-plan-review.
---

## Codex path resolution

Codex has no `CLAUDE_SKILL_DIR`. In each command, replace `${CLAUDE_SKILL_DIR}` with the
absolute directory of this installed `SKILL.md` (shown in the skill catalog); never run an
empty path. Claude keeps its provided value.

# sigma-plan-review

Detailed selection triggers: [selection](references/selection.md).

## Context-efficient inspection

Locate first: `rg --files` for paths, `rg -n` for symbols or claims. Read only the
relevant lines in a bounded range, widening only when the boundary is unclear; never
dump whole files or broad search output. Save bulky test or diagnostic output to a
scratch file and inspect its exit status and focused matches or a bounded tail. Do
not hide failures; keep secrets out of the scratch file. Guidance, not a measured savings claim.

The last gate before code. Review the active plan with two lenses; finish with one verdict. Check every `## Tests` bullet ending `pin: <reason>`: it owes no red, so the reason must show the test is green on the base and not new behaviour.

**The reviewer must not be the author** — and that is a property of how this review is RUN, not a
claim you can make about yourself. Resolve it before judging anything:

`python3 "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/reviewer.py" resolve .sdlc`

It prints one JSON object; branch on `mechanism`:
- **`subagent`** — assemble the brief with `review_context.py brief .sdlc "<goal>" --for plan-review
  [--artifact <path|PR#>]`, hand a FRESH subagent **only that**. You do not review.
- **`process`** / **`command`** — run the checked brief with `reviewer.py run` below. It invokes the
  resolved command in a fresh process and enforces `review.timeout_seconds`.
- **`inline`** — no mechanism is available. Review inline and say so in the verdict: you are not independent, and asserting otherwise does not make you so.

**If a resolved `process`/`command` FAILS** — unauthenticated, non-zero exit, timeout, empty output —
it is never an approval: park the goal (`--qkind reviewer_down`). Only the owner's `reviewer.py accept-inline`
(an audit trail, not an authority check) allows inline.

**If this brief already reached you, you ARE the resolved reviewer — do not re-resolve and do not
dispatch again.**

Whatever the mechanism, the brief is the reviewer's ONLY input. `brief` prints to stdout, so redirect
it and check the file, naming the scratch directory the maker can write:

```
python3 "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/review_context.py" brief .sdlc "<goal>" \
  --for plan-review > /tmp/brief-<goal>.md
python3 "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/reviewer.py" check /tmp/brief-<goal>.md \
  --scratch "$(pwd)/.sdlc/work/<goal>"
```

For **`process`** / **`command`** only, execute the checked brief. `run` repeats the leak check on
the exact text it sends, stops the process group on timeout, and rejects non-zero or empty output:

```
python3 "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/reviewer.py" run .sdlc /tmp/brief-<goal>.md \
  --scratch "$(pwd)/.sdlc/work/<goal>" --goal "<goal>" --phase plan_review
```

`check` and `run` exit non-zero if the brief NAMES a shared scratch path (`check` also if it cannot be read): a file the maker can write and the reviewer reads is a maker→reviewer channel. Implementation content is not flagged. A non-zero `check` blocks dispatch on every mechanism, `subagent` included: fix the brief, dispatch only after `check` exits 0.

## 1. Forensic verification
Every claim in the plan is a hypothesis. For each file path, function, line, or behavior it asserts, open the real code and classify it Correct / Partially correct / Incorrect, with a `file:line`.

## 2. Adversarial robustness (assume it ships and a bug surfaces in two weeks)
- **Caller sites (trace the blast radius across the WHOLE repo):** for every function/contract the plan changes, grep *all* callers — not just the files the plan names. A plan listing three files has a blast radius of every site that calls them: all handled, or a one-site patch with broken siblings?
- **Regression risk:** what working behavior could break? Name the test that would catch it, or flag the gap.
- **Negative scenarios:** empty/null input, stale/partial state, concurrent/out-of-order, boundary sizes. Which defeat the plan?
- **Loopholes:** where can invalid state enter without hitting the new guard (defaults, alternate code paths, deserialization, trust boundaries)?

## 3. Scope & fit
Does each step serve the goal? What's over-built (YAGNI)? An interface, factory, layer or indirection naming no force (a legacy sprout or wrap excepted) is over-built; the four forces: a second real variant in this goal, an unreliable dependency, a boundary crossing, a quality scenario goal-design names. Does it contradict the project's rules, conventions or direction? Quote the rule. Run
`python3 "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/zones.py" check --goal "<goal>" --plan <plan>`: FIX-FIRST on
`verdict: over`, quoting it. Each legacy row without `intent: yes` must be a seam edit (sprout or
wrap), else FIX-FIRST. A bare `verdict: unknown` never rejects.
Run `python3 "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/red_green.py" check-tests .sdlc "<goal>"`; exit 2 is FIX-FIRST.

**Design principles** ([canon](../sigma-plan/references/design-principles.md)), each FIX-FIRST quoting the step: over-split, a plan adding modules with no complexity of their own or builder→factory→wrapper chains (P1→P11); merging coincidentally-equal code, when the decision test answers "no" (P10 B); a third copy of known duplicated knowledge (P10 A); inheritance for reuse (P9); a weakened contract (P3); a fat interface (P4); self-instantiated infrastructure (P5); ask-then-act on shared state that needs one "tell" (P8, review axis 2). An extension point without a force stays under the over-built rule above.

## 4. Strategic & architectural alignment (vision-first projects)
**Never test for the file yourself.** `.sdlc/` is gitignored, so inside a goal worktree `.sdlc/context/north-star.md` does not exist even on a project that has one (#1778). Ask instead:

```
python3 "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/north_star.py"
```

One line, first token the verdict. Branch on it — the three are **not** interchangeable:

- **`present <path>`** — read THAT path and hold the plan to it on two axes:
  - **Strategy / Non-goals** — does it serve a stated priority? Does any step **advance a declared
    non-goal** or **contradict the strategy**?
  - **Architecture rules** — does any step **violate a numbered architecture rule** (layering,
    dependency direction, module boundaries, "where new code goes")?

  A plan that fights the north-star — its strategy, a non-goal, or an architecture rule — is
  **FIX-FIRST**; quote the line it violates.
- **`absent <path>`** — a genuine drop-in project: skip this check, it really is a no-op.
- **`unreachable <why>`** — never a silent skip. **Say in the verdict that strategic alignment was
  not judged, and why**, then judge correctness alone. `work.py record-plan-review` records
  `alignment: not-judged (<why>)`; doctor and session start flag it. A check that could not look reads ABSENT, never PASS.


## Verdict
Open with **how it was run** — `Reviewed by: dispatched subagent | fresh process (<host>) |
operator command | inline, author self-review`. Then one of: **SOUND** (implement as-is) /
**SOUND-WITH-REFINEMENTS** (list them) / **FIX-FIRST**
(blocking; Implement waits for a fresh approving verdict). If you didn't try to break
it, you didn't review it.

**Record it** — the site that dispatched this review does, never the dispatched reviewer; from the main checkout; before anything edits the plan. It READS the brief file written at dispatch above, never a rebuilt one (a rebuild hashes the edited plan, so the check could never fail):

```
python3 "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/work.py" record-plan-review .sdlc "<goal>" \
  --verdict SOUND|SOUND-WITH-REFINEMENTS|FIX-FIRST \
  --plan-sha256 "$(awk '/^Plan sha256: /{print $3; exit}' /tmp/brief-<goal>.md)" \
  [--agent-id <id>]
```

`--agent-id` (the reviewer's own id) is required on the `subagent` route only.

It records SOUND → `pass`, SOUND-WITH-REFINEMENTS → `warn`, FIX-FIRST → `block` (a FIX-FIRST is
recorded too), and it is the only emitter of the `plan_review` journal gate: do not also `loop.py
emit` one. It refuses, writing nothing, when the plan no longer hashes to that `Plan sha256:` line.
With `gates.plan_review.enabled`, `work.py pr` refuses to push unless an approving verdict (SOUND or
SOUND-WITH-REFINEMENTS) is recorded for the exact bytes of the plan on the branch.

**SOUND-WITH-REFINEMENTS:** record the verdict as returned, BEFORE editing the plan. Refinements carried into Implement without editing the plan file stay inside the approval (note each disposition with `loop.py note`); edit the plan FILE and run a fresh plan-review of it, recording that verdict.

The record is agent-written: it proves a verdict was recorded for these bytes, not that an independent reviewer produced it. Without a work record (`/sigma-goal` never runs `work.py start`) it keeps no file, mirrors the verdict to the journal, exits 0 and prints a note; with `gates.plan_review` on, `pr` then refuses unless it is recorded from the main checkout that ran `work.py start`.

## 5. Disposition — closing the loop on a FIX-FIRST
When the revised plan returns, **give every finding an explicit disposition**, or the loop swallows findings silently or obeys a wrong one. Each needs its own `file:line`; "the review seems right" is not evidence.

- **Accept** — the finding is real. Confirm it in the code first, then change the plan and cite what
  confirmed it.
- **Reject** — the finding is wrong or reads stale code. Confirm the *plan* was right, keep it
  unchanged, and record why with evidence.
- **Partially accept** — the concern is real but the suggested fix isn't. Adapt it; cite both the
  concern and why the adjusted approach is better.

**The review can also be wrong.** It is a hypothesis, as the plan was in §1: a finding that claims a file or function doesn't exist is checked against the filesystem before it is accepted.

**Structural over patchwork**, except in a legacy file without `intent: yes`, where the seam patch is the scope. If a finding proposes a one-site patch where a shared fix is feasible, reject the approach and propose the structural one; if patchwork is the right scope, leave a tracked item for the structural fix.

**Regen threshold.** If more than half the findings are substantive (not surface corrections like a stale line number), recommend regenerating the plan from the goal rather than patching.

Carry the dispositions with the revised plan. When a later round contradicts an earlier decision, re-read the code, pick one direction on the evidence, and record the reversal.

**Under `/sigma-loop`, a revision the current model tier cannot finish is escalated, not parked** —
token budget and tier size are not park reasons (#2828). Run
`python3 "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/loop.py" escalate .sdlc "$goal" <tier> --after plan-review`
and re-dispatch the plan revision at the tier its `ESCALATE <next>` names; on `CEILING`/`OFF` the
revision loop above continues at the current tier. Interactive runs have a human at each send-back.

Record the rejections in the goal's audit trail —
Run `python3 "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/loop.py" note .sdlc "<goal>" - <<'SIGMA_NOTE'` with body `plan-review: <what was rejected and why>` (stdin, quoted heredoc; #713).
— which comments the issue in github mode and appends to `.sdlc/journey/` locally. Write down a *rejected* finding: accepted ones show in the revised plan, the reasoning for overruling a reviewer exists nowhere else.

