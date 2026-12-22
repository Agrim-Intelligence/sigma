# Plan: keep ADRs, product decisions and execution decisions, and make each phase obey them
Research: .sdlc/research/record-every-decision.md. Version 3. Two earlier versions were blocked by
plan review; this one is not yet reviewed.

## Three records
| Record | What it holds | Who makes it binding | Where it lives |
| --- | --- | --- | --- |
| PDR (product decision) | how the product must work | a person | `docs/decisions/product/` on main |
| ADR (architecture decision) | how it is built | a person | `docs/decisions/adr/` on main, or configured existing paths |
| Execution decision | any choice made while running a goal, by agent or human | recorded, not binding | `sigma/decisions` branch on GitHub |

Example PDR: "Only the ingest service writes to the primary store. Workers read. No goal may give a
worker a write path." A PDR states what each part is for and what it must never be used for.
The PRD stays as it is.

PDRs and ADRs are Markdown with: id, title, feature (or all), statement, must-not, reason, status
(proposed, active, superseded), supersedes. An agent may draft one as `proposed`. It becomes `active`
only through a pull request a person approves. Limit: an agent holding that person's login can
approve too; only branch protection with a separate reviewer identity stops it.

## Which phase reads what
| Phase | Reads | Must do |
| --- | --- | --- |
| Goal creation (dossier, goal-design, goal-review, scope, PRD intake) | PDR, ADR | not propose a goal that breaks one; goal-review blocks it |
| Research | PDR, ADR, past execution decisions of the feature | write `## Governing decisions`; a conflict parks the goal for the owner |
| Plan | PDR, ADR | one line per applicable id: how the plan complies |
| Plan review, code review | the same | a contradiction is a blocking finding |
| Implement, review | | record each decision taken |
| Retro | execution decisions of the goal | draft a `proposed` PDR or ADR for any that should bind later work |

One command, `decisions.py brief <goal>`, gives every phase the same list: repository-wide records
plus the goal's feature; a goal with no feature gets all. Nothing is dropped silently when long.
Code refuses a plan or PR (`record-plan-review`, `work.py pr`) that leaves an applicable id out.
Limits: whether the work really obeys a record is the reviewer's judgment. Issues filed by Python are
not judged when filed, only at research and plan review. A goal run with no plan and no `work.py`
is not checked.

## Execution decisions
- On by default: `decisions: {record, push}`; absent means true, only where `.sdlc/config.json` exists.
  A wrong type turns it off and doctor shows red.
- Captured from: unpark, promote, demote, ack, sweep, applier, label drain, rule approval, chain `arm`,
  waivers (`--no-tests`, `accept-inline`), plan `## Decisions`, and `decisions.py record` for the
  architect, supervisor, product manager and chat answers. A spoken decision nobody records is missed.
- They never train autonomy unless written by today's gesture writers with `rulebook.records.enabled`
  true. Each learning reader checks this itself.
- Written to an outbox in the main checkout (not the goal worktree), then to the orphan branch through
  a temporary index, and pushed. Flushed after a record and at goal end, from Sigma's Python.
  A lock serialises slots; no force; bounded retries; unpushed count and age in doctor.
- Public or unknown repository: no free text is published. Redaction happens at publish, so the local
  copy stays whole. Imported records are never published.
- PDR and ADR text is public if the repository is: committing one is the author's act.

## Slices, each its own goal and PR, tests first and seen red
1. **PDR and ADR, and the phases that obey them.** File format, `decisions.py brief`, research and
   plan sections, plan and PR refusal, review and goal-creation briefs, skill text, doctor.
   This is first because it prevents drift and needs no push.
2. **Record execution decisions, on by default.** Writers listed above, outbox, learning gate,
   write-surface ratchet. First measure which existing tests the default flip breaks.
3. **Publish to GitHub.** Branch, redaction, retry, index, privacy.md, AGENTS.md SAFETY text.
Then one real run on a scratch GitHub repository before anything is called working.

## Acceptance criteria (recorded once the owner approves)
- AC-1 A goal that uses a component for what an active PDR forbids is blocked at goal or plan review.
- AC-2 A plan cannot pass without addressing every applicable PDR and ADR.
- AC-3 With no configuration, human and agent execution decisions are recorded.
- AC-4 They reach GitHub without a manual step, or the failure is visible and retried.
- AC-5 A public or unknown repository publishes no free text from execution decisions.

## Open decisions for the owner
- **OD-1** Push on by default also applies to upgraded installs: their records start going to GitHub
  without a separate yes, against AGENTS.md's SAFETY rule. Alternative: one command turns it on there.
- **OD-2** PDR and ADR as files approved by pull request (recommended), or on the records branch.
- **OD-3** Public repositories: no free text from execution decisions (recommended).

## Relation to what exists
`/sigma-decide` (`.sdlc/decisions.json`) stays for rules code can check. Issue 665 (ADRs for new
infrastructure) builds on slice 1's ADR format.

## Out of scope
Converting existing Markdown decision files; host hooks that capture chat.

## Decisions
- D1 | by: agent | chose: PDR and ADR on main | over: records branch | why: every checkout has them and a person approves them
- D2 | by: agent | chose: PDR slice first | over: recording first | why: the owner's failure was a goal breaking a product call

## Product decisions
none apply: no product decision record exists yet

## Reuse
- RU-1: extend the store's append, scrub and redact.
- RU-2: extend `publish_branch`'s temporary-index method; the file staging is new.
- RU-3: reuse the issue comment in `write_all`.
- RU-4: new `decisions.py`; no entry point exists.

## Tests
- `tests/test_product_decisions.py`
- `tests/test_decide.py`
- `tests/test_decision_publish_github.py`

## Test map
none: acceptance criteria are recorded after owner approval
