---
name: sigma-review
description: "The Review phase — a thorough code-quality review: a quantitative KPI pass, then a qualitative scan across eight axes (correctness & intent, concurrency & state, performance & resources, security, observability, structure & maintainability, intelligibility, test adequacy), with a diff-review mode for PRs and a counter-review mode that grades an external reviewer (Cursor / GPT / SonarQube). Use at Review, or when the user runs /sigma-review."
allowed-tools: Bash
---

## Codex path resolution

Codex has no `CLAUDE_SKILL_DIR`. In each command, replace `${CLAUDE_SKILL_DIR}` with the
absolute directory of this installed `SKILL.md` (shown in the skill catalog); never run an
empty path. Claude keeps its provided value.

# sigma-review

Detailed selection triggers: [selection](references/selection.md).

## Context-efficient inspection

Locate first: `rg --files` for paths, `rg -n` for symbols or claims. Read only the
relevant lines in a bounded range, widening only when the boundary is unclear; never
dump whole files or broad search output. Save bulky test or diagnostic output to a
scratch file and inspect its exit status and focused matches or a bounded tail. Do
not hide failures; keep secrets out of the scratch file. Guidance, not a measured savings claim.

**The reviewer must not be the author** — and that is a property of how this review is RUN, not a
claim you can make about yourself. Resolve it before judging anything:

`python3 "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/reviewer.py" resolve .sdlc`

It prints one JSON object; branch on `mechanism`:
- **`subagent`** — assemble the brief with `review_context.py brief .sdlc "<goal>" --for code-review
  [--artifact <path|PR#>]`, hand a FRESH subagent **only that**, and let it review. You do not. Sigma cannot prove who ran it; it binds the verdict to one PR, head and brief generation only.
- **`process`** / **`command`** — run the checked brief with `reviewer.py run` below. It invokes the
  resolved command in a fresh process and enforces `review.timeout_seconds`.
- **`inline`** — no mechanism is available. Review inline and say so in the verdict: you are not independent, and asserting otherwise does not make you so.

**If a resolved `process`/`command` FAILS** (unauthenticated, non-zero exit, timeout, empty output) it is never an approval: park the goal (`--qkind reviewer_down`). Only the owner's `reviewer.py accept-inline` (an audit trail, not an authority check; not the maker) then allows inline.

**If this brief already reached you, you ARE the resolved reviewer — do not re-resolve and do not
dispatch again.**

Whatever the mechanism, the brief is the reviewer's ONLY input. `brief` prints to stdout, so redirect
it and check the file, naming the scratch directory the maker can write:

```
python3 "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/review_context.py" brief .sdlc "<goal>" \
  --for code-review > /tmp/brief-<goal>.md
python3 "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/reviewer.py" check /tmp/brief-<goal>.md \
  --scratch "$(pwd)/.sdlc/work/<goal>"
```

For **`process`** / **`command`** only, execute the checked brief. `run` repeats the leak check on
the exact text it sends, stops the process group on timeout, and rejects non-zero or empty output:

```
python3 "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/reviewer.py" run .sdlc /tmp/brief-<goal>.md \
  --scratch "$(pwd)/.sdlc/work/<goal>" --goal "<goal>" --phase review
```

A non-zero `check` or `run` (the brief names a scratch path the maker can write, or cannot be read) blocks dispatch on every mechanism: fix the brief first.

**A diff-only review misses blast radius:** the diff is the *change*, the codebase the *impact surface*. Before judging, read the code around it and grep every caller. A `reuse.py rerun` hit new since Research that this diff duplicates is a Concern.

**Executor:** this skill is the review; the optional `/code-review` plugin pass never replaces it or satisfies its gates.

Pick the mode from the request:
- **Diff review** (default before a merge) — review the branch's changes vs base.
- **Whole-repo audit** — not this skill. A periodic sweep is
  `/sigma-audit`.
- **Counter-review** — the user pasted an external review (Cursor, GPT, SonarQube, another agent):
  see Counter-review below.

## 1. Quantitative pass (a KPI dashboard)
Run `python3 "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/quality_delta.py" <goal>` from the work record's `worktree` (default `.sdlc/work/<goal>`) and quote its stdout verbatim.
If it prints `no metrics configured` or `unmeasured`, or errors, never skip: run the repo's own tools (`ruff`, `mypy`, `pytest --cov`, `eslint`, `tsc`, `git log` churn × size hotspots); never invent numbers. A tool you ran that FAILS is reported with its number; do not approve while it fails unless the configured verification command demonstrably covers that same tool.

## 2. Qualitative scan — the eight axes
Every axis, every review, each finding with `file:line` evidence. An axis you skipped is a blind spot: say so rather than imply coverage you did not have. Name the specific fault; "this could be cleaner" is not a finding. Where an axis's boundary is unclear, decide by the harm it names. Canon: [axes](references/axes.md).

1. **Correctness & Intent** — *ships the wrong thing.* Walk the diff against the goal's acceptance
   criteria, not just against itself. Name the inputs that break it: null, empty, zero, negative, max,
   malformed, duplicate. Half-done paths, shipped TODOs, an error path that never returns.
2. **Concurrency & State** — *right alone, wrong together.* For every shared mutable value the change
   touches: what guards it? Every awaitable awaited, every task's exception surfaced. Then run it twice in your head — is it idempotent, and is a retry safe? Ask-then-act across an object boundary (P8) is check-then-act.
3. **Performance & Resources** — *degrades under load or over time.* A query inside a loop (N+1), blocking I/O on a hot path, superlinear work on user-controlled input, unbounded growth in a long-lived collection. Every acquired resource released on the FAILURE path too, every network call with a timeout and a way to cancel.
4. **Security** — *a hostile caller reaches something they should not.* Trace inputs -> validation -> persistence -> output: access control, injection (SQL / command / template / prompt), secrets in logs or errors, unpinned dependencies. On a real surface run `/sigma-security-review`.
5. **Observability** — *it breaks in production and nobody can tell why.* At each new failure point: does anything record it, with enough context to diagnose and nothing sensitive? A metric or span on a new surface.
6. **Structure & Maintainability** — *the next change is unsafe to make.* Name the smell: Long Method, Large Class, Long Parameter List, Primitive Obsession
   (cohesion) · Feature Envy, Inappropriate Intimacy, Message Chains, Middle Man (coupling) · Shotgun
   Surgery, Divergent Change (change amplification) · Dead Code, Duplicate Code,
   Speculative Generality (dispensables). And: does it break the rule `zones.py classify` prints per
   file (`unknown`, `unreachable` or could not run: follow the surrounding code)? On `verdict: over` from
   `python3 "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/zones.py" check --goal "<goal>" --diff`,
   report `unrequested legacy restructure`. In a new or modern-zone file, never a legacy one, a diff adding the
   third or later case to a conditional on a type or kind is `missing structure`: a follow-up Concern. Principle findings (P1, P3, P4, P5, P7, P9, P11, [canon](../sigma-plan/references/design-principles.md)) name the ID and the concrete harm; Duplicate Code only for the same knowledge (P10).
7. **Intelligibility** — *correct but unreadable, so the next change breaks it.* Do names say what the thing does and what it mutates? Do comments explain WHY, not WHAT? Is any comment, docstring or README now FALSE because of this diff.
8. **Test Adequacy** — *unverified, so the next change breaks it silently.* **Would it fail if the code were wrong?** A test asserting a mock or the implementation, or
   restating it (tautological), is not coverage. Boundaries tested, not only the happy path.

Two gates run alongside the axes:
- **Project-rule violations** — anything breaking the project's rules: the **north-star Architecture
  Rules** (numbered, binding in every zone) + governing **`CLAUDE.md`** conventions. Quote it. **Never open the north-star by its
  path** — `.sdlc/` is gitignored, so it is absent from the goal worktree.
  The brief either carries a north-star section or names it as a gap: **check which**.
  If it is a gap — or you are reviewing with no brief at all — resolve it yourself with
  `python3 "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/north_star.py"`, and branch: `present <path>` read it;
  `absent` is a drop-in project, so there are no such rules to break; `unreachable` means the verdict
  **states that project-rule conformance was not judged**, never that it passed. The approval is not
  held: `work.py record-review` records `project_rules: not-judged (<why>)`, and doctor and session
  start flag it.
- **Conditional-risk surfaces** — run `bash "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/risk-detect.sh"`
  (read-only, fail-open, secret-safe: location only, never a matched value) over the change.
  For each category in its `matched`, ALSO run the dedicated review it names — `migration` →
  `/sigma-migration-check`, `contract` → `/sigma-contract-check`, `sensitive` → `/sigma-security-review`.
  The detector names the risk; the skill judges it.
  **On a committed branch or PR add `--base <base-ref>`**: without it only uncommitted, staged and untracked files are read, so an empty `matched` clears nothing. If the base failed, decide each category from `git diff --name-only <base>...HEAD`.

## 3. Verdict + findings
Open with **how this review was run** — `Reviewed by: dispatched subagent | fresh process (<host>) |
operator command | inline, author self-review` — then an **overall verdict** (**APPROVE**, **SEND-BACK** or **BLOCK**: the words `work.py record-review` takes; as a PR review the caller maps APPROVE→`approve`, SEND-BACK or BLOCK→`block`; you return `unblock` only when clearing a prior loop block, never inferred from APPROVE; `post-review` refuses it with no earlier block), then findings by
category, most-severe first:
**Bug** (will misbehave) · **Concern** (design risk) · **Coverage** (untested behavior) · **Missing**
(a required piece absent) · **Good** (worth keeping) · **Minor / Nit** (style). Each: what, where
(`file:line`), why it matters, and the fix. Only the owners named in the repository's CODEOWNERS may waive a finding, of any class; you report it and never waive it. A waiver is their decision, recorded with their stated reason. Unattended, a finding that would need one parks for a human.

### Before you report it
**A finding is a claim in prose, and a claim in prose is not evidence** (north-star Standing Rule 1). Before reporting one, state its
**failing case**: the inputs or the sequence, and the wrong behaviour they produce. If you cannot
write that case it is no **Bug**, only a question — ask it as a **Concern**, or drop it.

A maker edit to a sealed test (the acceptance proof): **Bug**.

**Never report these.** Each costs a fix cycle:
- A problem that pre-dates the change and stays dormant — *unless this change puts it on a live path*.
  A latent bug the diff just made reachable is this review's finding, not the last one's.
- Anything a linter, type-checker or the test run will certainly stop — not a failure you saw in §1.
- A style preference not written down in `CLAUDE.md` or the north-star. Quote the rule, or drop it.
- A behaviour change that is the change's point, or a new file's difference from legacy neighbours.
- Something deliberately silenced in the code (a `noqa`, a documented waiver) — argue the waiver, not the line.
- A design-principle non-finding: a factory, builder or fluent chain (not Demeter, P8); a feature diff touching a logic class and its repository (not SRP, P1); equal-looking functions owned by different rules (not Duplicate Code, P10); a single-implementation interface where a plan-review force applies.

### Blocking, or follow-up
A blocking finding costs a full fix -> push -> re-review round, and `work.max_review_cycles` (default 3) **parks the goal** once they run out.
- **Blocking** — you wrote the failing case, and it is a **Bug** or **Missing**; a risk review
  returned `critical`/`high`; or a project-rule violation (quote the rule). With `review.test_review`
  on, a [test review](references/test-review.md) finding blocks too. Your reasons ARE the fix instructions: write them so the next pass can act.
- **Follow-up** — real, but the change is better landed than held: **Concern**, **Coverage**, **Nit**
  — or a **Missing** you could not write a failing case for (an absent piece, like missing
  observability, that resists a probeable check). File it with `--label sdlc:followup` instead of blocking. Where the project's `followups.mode` is `in-goal` (the default; `handoff.py followup-mode .sdlc` prints it), do not file it: record it in
  your report and let the goal keep it as a slice (`work.py add-slice`, see `skills/sigma-orchestrate/references/follow-ups.md`);
  `handoff.py track` refuses it in that mode unless it is another feature or past the cap.

Reporting a real finding as follow-up is a judgement you may make, except for a project-rule violation: that blocks unless the owners waive it. The failing-case rule binds this general review's findings; a dedicated risk review's `critical`/`high`
blocks without one. A **Missing** with no failing case is Follow-up, never dropped.

## Counter-review
For each finding of an external review: **accept** (correct), **downgrade / reframe** (overstated) or **reject** (wrong), with evidence; then add the **stronger findings it missed**. End with a one-line read on its overall signal.

## In the loop
Findings feed the Review phase; a real bug is a **SEND-BACK** (back to Implement). Verify any "fixed"
claim with `sigma-verify` before moving on.
