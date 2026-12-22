# Research: record every decision, on by default, on GitHub
**Goal**: owner request, 2026-12-22 (no issue yet) · **Lane**: large · **Date**: 2026-12-22
**Risk**: sensitive

## Goal in one paragraph
Every decision, taken by a human or an agent, is recorded and reaches GitHub, with no setup step.

## Blast radius
**Queries (re-run these at Review):**
- `git grep -nE "decision_store|decision_record" -- skills tests`
- `git grep -nE "rulebook\.records|part_enabled\(\"records\"\)" -- skills docs tests`

| ID | Site | What it is | Why affected | Disposition |
| --- | --- | --- | --- | --- |
| BR-1 | skills/sigma-loop/scripts/decision_store.py:49-51 | gate: on only if `records.enabled` is true | default must be on | in-scope |
| BR-2 | skills/sigma-loop/scripts/decision_store.py:157-175 | writes `.sdlc/decisions/<id>.json` in the checkout | untracked files in root checkout | in-scope |
| BR-3 | skills/sigma-loop/scripts/decision_store.py:469-563 | publish: commits, never pushes | GitHub requirement | in-scope |
| BR-4 | skills/sigma-loop/scripts/decision_record.py:41-44 | fixed gesture list | no general "record a decision" gesture | in-scope |
| BR-5 | skills/sigma-loop/scripts/decision_record.py:127-130 | which records train autonomy | agent decisions must not train it | in-scope |
| BR-6 | skills/sigma-loop/scripts/rulebook_cfg.py:44-52 | repo visibility defaults to "private" | unsafe once on by default | in-scope |
| BR-7 | skills/sigma-loop/scripts/work.py:4873 | PR-time plan checks | seam for the plan's decision list | in-scope |
| BR-8 | 96 files under tests/ mention rulebook or the store | many assume "absent means off" | default flip | verify (count of failures unmeasured) |

## Tech debt in the radius
| ID | Debt | Evidence | Recommendation |
| --- | --- | --- | --- |
| TD-1 | one gate means both "store answers" and "may learn from them" | decision_store.py:49-51 | reconcile-now |

## Constraints & unknowns
- AGENTS.md, SAFETY: nothing sends data without the operator opting in. Pushing by default has to be squared with this; see plan OD-1.
- AGENTS.md: Sigma must not leave root-checkout files that block pull, checkout or work start.
- Unverified: how the owner's architect agent is launched. It is not defined in this repository.
- Unverified: whether any host lets code see a decision made only in chat or voice. None is assumed.

## Reuse
**Source:** grep (knowledge graph disabled)
**Searched at:** 9df626e7de11c759878a41020e1a1c984ddeaaf5
**Queries (re-run at Plan-Review and Review):**
- pattern: `def (append|publish_branch|scrub_record|redact|write_all)` paths: `skills/sigma-loop/scripts`
| ID | Capability | Decision | Evidence | Reason |
| --- | --- | --- | --- | --- |
| RU-1 | store, scrub, redact one record | extend | skills/sigma-loop/scripts/decision_store.py:112-175 | |
| RU-2 | commit records without touching the working tree | extend | skills/sigma-loop/scripts/decision_store.py:469-520 | |
| RU-3 | issue comment carrying the record id | reuse | skills/sigma-loop/scripts/decision_record.py:245-280 | |
| RU-4 | command an agent or person runs to record | new | — | no existing entry point |

## Lane rationale
A new source of truth (a records branch), a default change for every install, and many callers.
