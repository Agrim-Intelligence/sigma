# Decision records and goal contention: design proposal

Status: proposal, not approved, no code written. Date: 2026-12-22, against commit 480336b.
It replaces the draft plan `.sdlc/plans/record-every-decision.md` (version 3). Evidence and detail are in
the appendices. Short of time? Read sections 1, 6 and 12.

## 1. Recommendation

**Keep decisions as small files in git, make code check that every goal answered the ones that apply,
and add a contention check at four points in a goal's life. The knowledge graph reads these files. When it
is on it may suggest further decisions, but it never removes one and no check depends on it
([knowledge-graph.md](knowledge-graph.md)).**

1. **Three records.** Architecture decisions (ADR) and product decisions (PDR) are Markdown files on
   the default branch and bind every goal once a person accepts them. Decisions taken while a goal runs
   are recorded automatically; later goals must see them, but they do not bind by themselves.
2. **One brief.** One command lists the decisions that apply to a goal. Goal creation, research, plan,
   plan review, code review and retro all use that same list.
3. **Code checks the answers, a model checks the meaning.** Code refuses a plan or a pull request that
   leaves an applicable decision unanswered. The reviewer judges whether the answer is true.
4. **Contention.** Each goal states its *footprint*: files, contracts, intended outcome and the decisions
   it touches. Code compares footprints and shortlists collisions. Same files or contract: the later goal
   waits, automatically. Opposing outcomes or a broken decision: a person decides.
5. **Build on goals that exist.** Issue 665 already owns the ADR format and issue 544 already owns
   "hold goals whose files overlap". Both are amended, not refiled. Five new goals are proposed (section 9).

Main reasons:

- The failure was not a missing document alone. No phase was obliged to look for a product rule, so the
  agent filled the gap with a reasonable guess.
- Sigma today deliberately has no conflict check between separate goals (Appendix B).
- The graph is off by default and has no builder or query for this. A safety check cannot depend on it.

### The failure, replayed

Neutral example. A PDR says:

> Message templates are authored only in the **studio** environment, with every option switched on.
> **Delivery** environments only send them. **Must not:** author templates in a delivery environment, or
> create an authoring environment per customer.

An agent proposes the goal "Author customer-specific templates in delivery environment A".

| Point | What happens under this design |
| --- | --- |
| Goal creation | The brief shows the PDR. Goal review must answer it, finds the conflict and rejects the goal. |
| If the goal was filed by a script | It is marked "not judged". Research gets the same brief and must answer it. |
| Research | The answer is "conflicts", with the sentence quoted. The goal parks for the owner. |
| If research answers wrongly | Plan review, by a different agent, answers the same list again. |

The remaining risk is two model judgments both being wrong. Code guarantees that the question is asked
and answered, not that the answer is right.

## 2. What the research found

Sources, and which of them I could only see as search summaries, are in Appendix C.

- **Loading a rule does not enforce it.** Spec Kit calls its constitution non-negotiable, yet its gates are
  prompts and users report principles being overridden
  ([287](https://github.com/github/spec-kit/issues/287), [5632](https://github.com/github/spec-kit/issues/5632)).
  So demand an answer per rule and check it in code.
- **Comparing each change only with main misses contention.** OpenSpec users report two open changes that both
  validate while changing one requirement ([1669](https://github.com/Fission-AI/OpenSpec/issues/1669)). So compare
  open goals with each other.
- **Decisions need to say what they govern.** [adrkit](https://github.com/mbeacom/adrkit) adds an `affects` field,
  so a tool can answer "which decisions apply here?". Use the same idea.
- **Locks leak and advice is ignored.** So work a hold out from live state, and have the picker decline.
- **There is no recognised PDR standard.** Use the ADR format plus a "must not" line.

I found no product that checks open goals against each other for opposing *outcomes*. That is an absence
in a limited search, not proof that none exists.

## 3. Knowledge graph or separate files

| Option | For | Against |
| --- | --- | --- |
| A. Extend the graph: goals, code, ADRs, PDRs, PRDs and plans are nodes, and phases query it | One place. Good at "what is connected to this?" across several hops. | Off by default. The code-graph builder needs a model service; the system graph has a validator but no builder or query yet. Every install would need it before getting any protection. |
| B. Files only | Works on every host and clone. Reviewed by pull request. History is free. | Multi-hop questions are awkward. |
| **C. Files are the truth; a small index is derived from them; the graph may import them later (recommended)** | Everything in B, plus fast lookup. The graph can be added or deleted without losing a decision. | Two readers must agree, so both must use the same parser. |

The research on graphs versus plain search is mixed (Appendix C), and none of it measures drift from
decisions. The questions needed now are one hop: "which decisions apply to this feature, path or
contract?" and "which goals share one?" An index answers those.

It is rebuilt from source when missing or stale and never edited by hand. Issue 1981
already plans an intent layer with ADR nodes; add a PDR node there when that goal is built. **No gate may
read the graph.** When the graph is on, it may add suggestions under their own heading in the brief. It never removes
a decision from the required list. See [knowledge-graph.md](knowledge-graph.md).

## 4. The three records

| | ADR | PDR | Goal decision |
| --- | --- | --- | --- |
| Answers | How is it built? | How must the product behave, and what must a part never be used for? | What did this goal choose along the way? |
| Taken by | A person accepts | A person accepts | An agent or a person |
| Binding | Yes, once accepted | Yes, once accepted | No, but it cannot be undone silently (section 6) |
| Lives in | `decisions/` under the architecture folder, per issue 665 | `docs/product/decisions/`, configurable | Sigma's existing decision store |
| Recorded by | Pull request | Pull request | Sigma's code, on by default |

The PRD stays separate. A PRD says what we want to build. A PDR says what we decided and what that rules out.

**Format** for ADR and PDR: MADR, with file name `YYYY-MM-DD-<slug>.md` and status `proposed`, `accepted`,
`superseded` or `deprecated`. Four fields matter to Sigma:

- `statement`: one or two sentences.
- `must_not`: what this rules out. Required in a PDR.
- `applies_to`: `everything`, or a list of features, paths, contracts or named components.
- `revisit_when`: optional condition for looking again.

**Who can accept.** Agents may draft `proposed` records. Four mechanisms, in order of strength:

1. Only the copy on the remote default branch counts. A record edited in a goal's branch changes nothing.
2. `work.py pr` refuses a goal's pull request that accepts a record or changes an accepted one.
   Acceptance is its own pull request.
3. Sigma's merge step never merges a pull request that changes an accepted decision.
4. Branch protection with required code-owner review on the decision folders.

Only the fourth is a real guarantee, and only if the agent does not use the approver's login. Without it,
an agent holding a person's login can still merge by hand. Doctor reports which level a repository has.

## 5. How each phase is held to decisions

`decisions.py brief <goal>` prints the applicable ADRs and PDRs in full, then related goal decisions, then
a one-line title for every remaining accepted record so that a wrong `applies_to` can still be noticed.
Sigma's Python prints it when a phase starts, so it does not depend on a host's hooks. Issue 557 is
building that same delivery point for the project constitution; this uses it.

| Phase | Must do | Enforced by |
| --- | --- | --- |
| Goal creation | Answer each applicable record. Reject or reshape a goal that breaks one. | Goal review judges; code requires the answers. A goal filed by a script is marked "not judged". |
| **Research** | Write `## Governing decisions`: record id, `complies`, `conflicts` or `not relevant`, and a reason. A conflict needs a quote. Read the north star too. | Code refuses to close research with a missing id. A conflict parks the goal. |
| Plan | For each applicable id, say how the plan complies. List new choices in `## Decisions`. | Code, in the same place that already refuses an incomplete reuse section (`work.py:1918`). |
| Plan review | A second agent answers the list independently. | Code refuses an approval that skips an id. |
| Implement | Record choices as they are made. A new conflict stops the work. | Code records the known gestures; the rest depends on the agent. |
| Code review and pull request | Check the diff against the list. Rebuild the brief, because a decision may have been accepted meanwhile. | `work.py pr` refuses if a new applicable id has no answer. |
| Retro | Draft a `proposed` ADR or PDR for any choice that should bind later goals. | Issue 665 already asks this for ADRs; extend it to PDRs. |

If the records cannot be read, the check says "could not read decisions" and refuses plan approval. It does
not treat unreadable as empty. A repository with no records passes and prints "no decision records exist".

A hard-to-reverse decision may also be turned into a tested rule with `/sigma-decide`. That is the only
form where code itself detects a violation.

## 6. Contention between goals

### What counts

| Kind | Example | Found by | Result |
| --- | --- | --- | --- |
| Double pick | Two sessions claim one goal | Code | Second claim refused (issues 542, 845, 857) |
| Duplicate | Two goals ask for the same export button | Code shortlists, model confirms | Close or fold the later one, with proof |
| Same files | Both rewrite the billing calculator | Code | Later goal waits |
| Same contract | One renames an API field, another adds a caller of the old name | Code, from declared contracts | Later goal waits, then repeats research |
| Opposing outcome | "Remove guest checkout" and "Speed up guest checkout" | Code shortlists, model judges | Queued goals are held, one in progress cannot merge; a person chooses |
| Undoes a decision | A goal reverses a retry limit another goal chose | Code finds the record, model judges | See the rule below |

**Rule for earlier goal decisions.** If a person took the decision, only a person may undo it. If an agent
took it, a later goal may undo it only by naming it in the plan and giving a reason that plan review accepts.

### What Sigma does today, and the gap

Sigma already honours written blockers when it picks, finds duplicates by wording (optional, off by
default), prevents file clashes between slices of one goal and between goals in one orchestrated wave, and
prints other unmerged branches during research as information only. Its documentation says goals "carry no
file-conflict graph" and that overlap surfaces later as a rebase.

**The gap:** nothing stops two independently picked goals from changing the same files or contract, and
nothing anywhere compares outcomes or decisions. Issue 544 would cover files, but it is not started.

### When the check runs

A goal's true footprint is unknown until research, so one check at pick time is not enough.

| When | Compared with | Uses |
| --- | --- | --- |
| 1. Filing | All open goals | Wording, feature and decision ids. Cheap, no model call in code. |
| 2. Pick | Goals in progress | Footprint, if one exists. Otherwise the goal goes ahead to research. |
| 3. **After research, before the plan** | In-progress goals, and shortlisted queued goals | The real footprint. This is the main check. |
| 4. Before the pull request and before merge | Goals now in flight, and newly accepted decisions | The actual diff, plus git's own trial merge against other pushed goal branches. |

A goal counts as in flight from its claim until its pull request is merged or closed.

### How it works

1. **Footprint.** Research ends with a machine-read block: files, contracts, one-sentence outcome, decisions
   touched. It extends the `blast_radius` list of issue 544. After plan approval, a changed file outside the
   footprint must be added to it, which repeats the comparison.
2. **Code shortlists.** An index lookup returns only goals that share something.
3. **Frequently shared files do not cause a wait.** Changelog, configuration template and similar files are
   listed in configuration and left to git. Without this the check would be useless: in this repository's past
   research, 45.4% of goal pairs shared at least one file, 17.3% after removing the 5 most-shared files and
   5.9% after removing the top 20 (Appendix D).
4. **A model judges only the shortlist,** at most five goals, inside the research and plan-review steps that
   already run. There is no separate judging service. "Opposes" needs a quote from both goals, and code checks
   that the quotes exist. More than five are listed by name as not judged, never dropped silently.

### What happens to a conflicting goal

- **Wait (files or contract).** No label, lock or comment, as with the blocker hold. The picker prints
  `held: shares src/billing/total.py with #A` and takes another goal. A goal already researched keeps its
  research and gives up its claim. The hold is worked out afresh at each pick, so it ends when the other goal does.
- **Who goes first.** The goal whose footprint was accepted first; on a tie, the lower issue number. A written
  blocker always wins over this order. One fixed order means two goals cannot wait for each other. If a blocker
  and the order disagree, the pair goes to a person.
- **Decide (opposing outcome or decision).** The goal parks with both quotes, the options and a recommendation.
  A queued rival is held until the answer. A rival already in progress continues, but cannot merge. The answer is
  recorded as a decision, so the question is not asked again.
- **Supersede.** If the owner prefers the new direction, the old record is superseded first, by pull request.
  Then the goal resumes.

Failure behaviour (crashed sessions, unreadable footprints, long waits) is in Appendix E.

## 7. Code or model

| Guaranteed by code | Judged by a model | Decided by a person |
| --- | --- | --- |
| The brief is complete and from the default branch | Whether a plan truly complies | Accepting or superseding an ADR or PDR |
| Every applicable id has an answer | Whether two outcomes oppose each other | Which of two opposing goals wins |
| Quotes exist in the source | Whether two goals are duplicates | Undoing a person's decision |
| File and contract overlap, order and holds | Whether a footprint is honest, until the diff exists | Waiving a check |
| Known gestures are recorded | Whether an unrecorded choice was made | Sending records to GitHub |

What this cannot catch: a decision nobody wrote down; a call made in conversation and never recorded; two
goals that conflict only at run time with no shared file, contract or decision; and work done outside Sigma.

## 8. Is it working?

Nothing below has a baseline yet. The first contention slice records one before any hold is switched on.

| Question | Measure |
| --- | --- |
| Are goals drifting? | Goals stopped by a decision, by phase. Earlier is better. Conflicts found first at code review or after merge are misses. |
| Did drift ship? | Retro results marked "diverged", and reverts that name a decision (joins issue 564) |
| Is contention falling? | Goals parked for merge conflicts, per 100 goals (issue 544's own measure) |
| Is the hold too strict? | Share of holds where the finished diffs did not overlap, and hours spent waiting |
| Are records used? | Accepted decisions that no goal has cited in 90 days |
| Does the check itself work? | Planted conflicts, one of each kind, run through the documented commands. Each must be seen to fail with its check removed. |

**Rollout.** File and contract holds first run in shadow: they log what they would hold. Sigma did this for its
dependency map. Switch on after 7 days and 200 picks if a person has read every would-be hold and under 10% were
wrong. That threshold is my proposal. The decision checks are on at once, because a repository without records
is unaffected.

**At 10x and 100x** the code lookup holds and model judgment stays at five comparisons per goal or fewer. The first
ceiling is reading the footprints of in-progress goals from GitHub: at 100x that needs the ledger or one batched
read. Details are in Appendix E.

## 9. Existing goals, and slices in build order

- **Amend:** 665 (split so the ADR format lands first), 544 (add contracts, the shared-file list, the check after
  research and shadow mode), 2128 (create these folders, not its own shape), and later 1981 (PDR node).
- **Depends on:** 664, whose files slice 4 also edits; and 557, softly, for delivery into every phase.
- **Reuse as is:** 658, 661, 663, 670, 2124, 2125, 2126, 2130, 542, 845, 857, 564, 681, 686, 527, 526 and 2.
- **Superseded:** 2123, already replaced by 2124; and the draft plan, version 3.

The reason for each is in Appendix F. I found no existing PDR goal and no goal about opposing outcomes, by title and text search.

| # | Slice | Home | Done when |
| --- | --- | --- | --- |
| 1 | ADR format, location, file check, "accepted on the default branch" rule | 665, first half | A badly named or unapproved ADR is refused |
| 2 | PDR format, the brief, and answers required in research, plan, plan review and pull request | New | The section 1 example parks at research, and a plan missing an id is refused |
| 3 | Footprint, file and contract hold, shadow then on | 544 amended | Two goals on one file run one after the other; the hold ends by itself |
| 4 | Goal creation judged against decisions and likely duplicates; script-filed goals marked | New | The section 1 example is rejected before it becomes a goal |
| 5 | Goal decisions recorded by default, locally | New | Agent and human choices appear with no configuration; none changes autonomy levels |
| 6 | Opposing outcomes and undone decisions | New | A planted opposing pair stops, with both quotes, before a plan exists |
| 7 | Send goal decisions to GitHub | New | Records arrive or the failure is visible; a public repository sends no free text |
| Later | Rest of 665; PDR in the graph | 665, 1981 | As written there |

Slices 1 and 3 can run at the same time. Slice 2 needs 1; slices 4 and 5 need 2; slice 6 needs 2, 3 and 5;
slice 7 needs 5. Slices 1 to 3 give most of the protection. Nothing is described as working until one run on a scratch
GitHub repository with two machines.

## 10. Recording by default and sending to GitHub

The owner asked that every decision be recorded by default and go to GitHub. `AGENTS.md` says nothing sends
data unless the operator opts in. These conflict only for **sending**:

- **Recording is on by default.** It stays on the machine.
- **Sending needs one yes.** Setup asks once and recommends yes. An upgraded installation sends nothing until
  someone runs one command; doctor says so.
- **Public or unknown repositories send no free text.** Sigma must ask GitHub for the visibility and not trust
  local configuration. **This repository is an example:** GitHub reports it as public, while its local
  configuration says private.
- ADRs, PDRs, plans and research are ordinary commits, so their text is as public as the repository.

Records reuse the existing store and `sigma/records` branch; storage details are in Appendix E.

**Records never teach Sigma to act with more freedom.** Autonomy learning reads only records written by today's
human gestures. Every other record carries a marker that learning rejects, with a test for each reader.

## 11. Decision log

The owner decided: three kinds of record with the PRD separate; everything recorded, by agent or person, on by
default; research above all must read them; Sigma must not take up contending goals; build on the existing ADR goal.

I decided the rest, and any of it can be overturned: files over graph, the ADR format for PDRs, issue 665's folder,
only the default branch binds, four contention checks, holds without locks, and no separate judge. The full log with
rejected alternatives is in Appendix G.

## 12. Open questions

1. **May sending to GitHub need one yes?** Recommendation: yes, asked once at setup, off for upgrades until
   accepted. If you want it on for everyone, `AGENTS.md` must be changed first.
2. **Should this repository publish goal decisions, given that it is public?** Recommendation: codes and ids only,
   and correct the visibility setting.
3. **How do machines share footprints?** Recommendation: the team ledger when it is on; otherwise one marked
   comment per goal issue, holding paths and contract names only. Issue 544 says the *hold* writes no comment, and
   that stays true. With neither, protection covers one machine and Sigma says so.
4. **When two outcomes oppose, does the goal in progress stop?** Recommendation: it continues but cannot merge
   until you answer.
5. **Who accepts PDRs?** Recommendation: a named code owner, with an agent login that is not that person's.
6. **Which existing calls become the first PDRs?** Recommendation: you name five to ten; an agent drafts them and
   you accept. Until then there is nothing for a goal to be checked against.

---

## Appendix A. What was wrong with the draft plan

Kept: PDR and ADR on the default branch, one brief for all phases, refusal of missing ids, the learning wall,
the outbox in the main checkout, and no free text for public repositories.

| Problem in version 3 | Change |
| --- | --- |
| Says nothing about contention | Section 6 |
| Puts ADRs in `docs/decisions/adr/` with status `active`, and says 665 builds on it | 665 already defines another folder and `accepted`. Follow 665. |
| Adds a `sigma/decisions` branch beside `sigma/records` | Use the existing branch |
| "Only through a pull request a person approves", with no check | The four mechanisms in section 4 |
| Goals filed by Python are never judged until research | Marked "not judged" and shortlisted at filing |
| A goal with no feature receives every record | Full text only for matches; titles for the rest |
| A decision accepted while a goal runs is missed | The brief is rebuilt before the pull request |
| Sending is on by default, left as an open conflict | Section 10 |
| First slice covers format, brief, all phases and doctor | Split into slices 1, 2 and 4 |

## Appendix B. Evidence in this repository

Scripts are in `skills/sigma-loop/scripts/` unless another folder is given.

| Fact | Where |
| --- | --- |
| Goals have no file-conflict check, by design | `loop.py:3452`; `docs/parallelism.md:92`; `skills/sigma-loop/references/picking.md:152` |
| Blocker hold is on by default and can only decline a pick | `loop.py:2138` |
| Shadow comparison before switching a hold | `dag_pick.py:1` |
| Filing step that updates the dependency map and refuses a cycle; the model for the filing check | `dag_insert.py:1` |
| Duplicate check is optional, uses wording only and continues on error | `loop.py:5975`; `backlog_check.py:1` |
| Slice file overlap, within one goal | `slices.py:334` |
| Claims, including contracts, within one wave | `skills/sigma-orchestrate/scripts/waves.py:82` |
| Overlapping dependency chains are refused | `chain_parallel.py:195` |
| Other goals' unmerged branches shown during research, information only | `reuse.py:1427` |
| Code already refuses plan approval for an incomplete reuse section | `work.py:1918` |
| Start-time check that runs on every host | `work.py:4902` |
| No research or plan brief exists; project documents are the north star and `project.md` | `review_context.py:163` |
| Decision store is off unless enabled | `decision_store.py:50` |
| Records branch is local and never pushed | `decision_store.py:469` |
| A conflict counts only with a verified quote; shadow only today | `drift_judge.py:1`, `:124` |
| Git trial merge without touching the working tree is already used | `feature_rebase.py:2314` |
| One function creates issues through the API; an agent running `gh` by hand bypasses it | `sources.py:1655`; `gh_api.py:1044` |
| Claims expire after 12 hours by default | `ledger.py:564` |
| System graph checked with 1,000,000 edges in 15.2 to 16.6 s | `docs/system-graph.md:100` |

`.sdlc/decisions.json`, `.sdlc/config.json` and the north star are ignored by git here, so a fresh clone does not
receive them. That is why binding records cannot live there. Issue 557 addresses the constitution.

## Appendix C. Sources

"Read" means I opened the page. "Search only" means I saw a search summary, so treat it as a lead.

| Finding | Source | What it changes here |
| --- | --- | --- |
| The standard ADR template has status, options, consequences and a "Confirmation" section saying how compliance is checked. | [MADR template](https://github.com/adr/madr/blob/develop/template/adr-template.md), read | Use it, as issue 665 already plans. |
| Sequential ADR numbers cause merge trouble; an ADR's text is immutable and only its status changes. | [log4brains](https://github.com/thomvaill/log4brains), read | Date-and-slug names. A change is a new record that supersedes the old one. |
| Newer tools add an `affects` field so a tool can answer "which decisions govern this change?", and also serve rejected and superseded records. | [adrkit](https://github.com/mbeacom/adrkit), read | Add `applies_to`. adrkit's CI step only comments; Sigma should refuse a missing answer. |
| Some decisions compile to lint rules, for example "do not import library X". | [adr-kit](https://pypi.org/project/adr-kit/), read | Sigma has this already as `/sigma-decide`. Keep it for rules code can test. |
| There is no recognised PDR standard. Practice is a dated log, with a page for calls that are hard to reverse. | [Docmost guide](https://docmost.com/blog/how-to-document-product-decisions/), search only | Use the ADR format plus a "must not" line, not a second format. |
| Spec Kit calls its constitution non-negotiable, but its gates are prompts. Users report a "no testing" principle being overridden, and a test-first one being overridden too. | [spec](https://github.com/github/spec-kit/blob/main/spec-driven.md), [issue 287](https://github.com/github/spec-kit/issues/287), [issue 5632](https://github.com/github/spec-kit/issues/5632), read | Loading a rule is not enough. Demand an answer per rule and check it in code. |
| OpenSpec: two open changes can both validate while changing the same requirement. The clash shows only when one lands. | [issue 1669](https://github.com/Fission-AI/OpenSpec/issues/1669), [issue 1387](https://github.com/Fission-AI/OpenSpec/issues/1387), read | This is the owner's contention problem. Compare open goals with each other, not only with main. |
| MCP Agent Mail uses advisory file leases with expiry, and grants a lease even when it conflicts. | [README](https://github.com/Dicklesworthstone/mcp_agent_mail), read | Advisory is weak. Make the picker decline instead. |
| Beads has an atomic claim and `duplicates` and `supersedes` links between tasks. | [README](https://github.com/steveyegge/beads), read | Contention needs an atomic claim beneath it (issues 542, 845, 857). |
| Cursor reported locks held too long or never released, with 20 agents slowing to the speed of 1 to 3. | [Cursor](https://cursor.com/blog/scaling-agents), search only | No locks. Derive a hold from live state each time so it cannot leak. |
| Two pull requests can each pass and still break main together. Merge queues test the combination. | [bors](https://github.com/bors-ng/bors-ng), [GitHub merge queue source](https://github.com/github/docs/blob/main/content/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue.md), read | A good last net. It cannot see opposing intentions, and it acts after the work is paid for. |
| Agents may follow accepted but outdated ADRs stubbornly. | [O'Reilly Radar](https://oreilly.com/radar/coding-agents-love-decision-records/), search only | Superseding must be easy, and each record may carry a "revisit when" line. |
| Broad context files may raise cost without raising success. | [arXiv 2602.11988](https://arxiv.org/abs/2602.11988), search only | Send the few that apply, not the whole library. |

Further search-only leads:

- Graphs: [CodeCompass](https://arxiv.org/abs/2602.20048) reports gains on hidden dependencies, while
  [GrepRAG](https://arxiv.org/abs/2601.23254) reports simple text search beating graph methods on completion.
- Several agents: [2603.21489](https://arxiv.org/abs/2603.21489), a change can silently break an assumption
  another agent relies on; [CodeCRDT](https://arxiv.org/abs/2510.18893), 5 to 10% semantic conflicts, preliminary;
  [CoAgent](https://arxiv.org/abs/2606.15376), both locks and retry-on-conflict fit long agent work badly.
- [Merge conflicts in 208 Java projects](https://vtechworks.lib.vt.edu/items/23a15572-5738-4317-8c6b-6a6b00422aa1):
  build and test conflicts are rarer than textual ones but harder to handle.
- [Parallel agent conflicts](https://flaviocopes.com/parallel-agent-conflicts/): branches on separate files can
  still disagree about a contract.

Opened: GitHub's [code owners source](https://github.com/github/docs/blob/main/content/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-code-owners.md).
Owners are requested for review automatically, but approval is required only if an administrator turns that on.

## Appendix D. Measurements and what was not verified

**Measured on 2026-12-22.**

- File overlap: 279 research documents, of which 61 listed usable paths, giving 1,830 pairs. 830 shared a file
  (45.4%). Without the 5, 10 and 20 most-shared files: 17.3%, 10.2% and 5.9%. Product Python files only: 14.9%.
  Files per goal: median 8, 90th percentile 17, maximum 29. These are past goals, not goals that ran together,
  and paths were taken from prose by pattern, so this shows the need for a shared-file list, not a predicted hold rate.
- Lookup on synthetic goals, one run: 0.12 ms at 50, 0.59 ms at 500, 6.2 ms at 5,000.
- Git trial merge: median 2.5 ms, maximum 2.9 ms, over 20 pairs where one commit was an ancestor of the other.
  Diverged branches will cost more.
- Backlog: 485 open goals, 78 parked, 17 in progress, no open pull requests.

**Not verified.**

- How often Sigma goals really contend or drift. No baseline exists.
- How accurately a model spots opposing outcomes or decision conflicts, and the added tokens per goal.
- Whether agents declare honest footprints.
- Anything on Cursor or Codex, or with two machines.
- Pages on cursor.com, arxiv.org, martinfowler.com, docs.github.com and oreilly.com. The session's network
  settings blocked them, so those hosts must be allowed before the claims can be checked.
- Kiro, Tessl, Devin, Factory, Jules and Copilot: I found nothing reliable enough to cite about how they handle
  contending goals.

## Appendix E. Failure and scale

### When something fails

| Failure | Behaviour |
| --- | --- |
| No footprint at pick | Not held; printed as "not checked". It must exist before plan approval. |
| Another goal's footprint is unreadable | Pick continues and names it. Plan approval refuses until it is read or a person waives it. |
| A session dies while others wait on it | The hold ends when its claim expires (12 hours by default). |
| A goal waits too long | After 7 days, a proposed default, it is raised to the owner. |
| Two machines | Footprints must be shared. See open question 3. |

### Where goal decisions are stored

Records go in the store and `sigma/records` branch that exist. A second branch is not needed. Today that branch
is only ever local and the store is off, so slices 5 and 7 change real behaviour. Unsent records wait in the main
checkout's ignored state folder, not in a goal's worktree, so they survive its removal and never block `git pull`.
Doctor shows how many are waiting and how old the oldest is.

### Behaviour at scale

**At 10 and 100 times today's size** (now: 485 open goals and 17 in progress)

| Part | 10x | 100x |
| --- | --- | --- |
| Footprint lookup (measured at 5,000 synthetic goals: 6.2 ms, in memory, one run) | Fine | About 50,000 goals; probably fine, not measured |
| Reading footprints of in-progress goals | 170 reads; needs a cache | 1,700 reads per pick is too many. The ledger or a single batched read is required; this is the first ceiling. |
| Model judgment | At most 5 per goal | Still at most 5 per goal. Comparing all pairs is ruled out: 485 goals already make about 117,000. |
| Git trial merge (measured: about 2.5 ms on easy, already-related commits) | Hard cases not measured | Limit it to shortlisted branches |
| Decisions in one brief | Title list grows long | Group titles by feature and print counts. Doctor warns when one goal has more than 15 applicable records. |
| Goal decision records | About 1 KB each | The existing doctor warning starts at 5,000 files; needs yearly folders and an index |

## Appendix F. Existing issues in full

| Issue | State | Treatment |
| --- | --- | --- |
| **665** ADRs and new-infrastructure gate | Open, not started, blocker 661 is done | **Amend.** Owns ADR format and location. Split so the format lands first; the infrastructure gate follows unchanged. |
| **544** hold goals with overlapping files | Open, not started | **Amend.** Add contracts, the shared-file list, the check after research, the ordering rule and shadow mode. |
| 658 architecture epic, 661, 663 | Epic open; 661 and 663 done | Reuse as is |
| 664, and 670 behind it | Open, in design | Depends on: slice 4 edits the same goal-design and goal-review files, so it goes after 664 |
| 557 pinned constitution; 527 tracked policy | Open | Depends on, softly: use 557's delivery point if it lands first; otherwise slice 2 builds it and 557 reuses it |
| 2124, 2125, 2126, 2130 grounding owner questions | Open | Reuse as is. They improve the question put to an owner; this records the answer. |
| 2128 documents at setup | Open | Amend: create these two folders and this format, not its own "decision records" shape |
| 542, 845, 857 atomic claim | Open | Reuse as is; they own double picks |
| 564 follow-up after a diverged retro | Open | Reuse as is; supplies the drift measure |
| 1981 graph intent layer; 681 graph query | Open | Amend 1981 later with a PDR node; 681 unchanged |
| 686 many teams editing documents; 2 first tested rule; 526 PRD standard | Open | Reuse as is |
| 2123 | Replaced by 2124 | Do not build |
| Draft plan, version 3 | Not reviewed | **Superseded** by this document (Appendix A) |

## Appendix G. Full decision log

| # | Decision | By | Rejected alternative and why |
| --- | --- | --- | --- |
| 1 | Three kinds: ADR, PDR and goal decision; the PRD stays separate | Owner | |
| 2 | Every decision recorded, by agent or person, on by default | Owner | |
| 3 | Research above all must read them | Owner | |
| 4 | Sigma must not take up contending goals; this is a core requirement | Owner | |
| 5 | Build on the existing ADR goal | Owner | |
| 6 | Files are the truth, with a derived index; the graph is optional and later | Architect | Graph first: off by default and has no builder |
| 7 | PDR uses the ADR format plus `must_not` | Architect | A separate format: a second parser with no benefit |
| 8 | ADRs live where issue 665 says | Architect | The draft plan's own folder: would conflict with 665 |
| 9 | Only the default branch's copy binds | Architect | Status in the worktree: an agent could accept its own rule |
| 10 | Four contention checks, with the main one after research | Architect | Pick time only: the footprint is unknown then |
| 11 | Holds are worked out from live state | Architect | Locks or labels: they leak when a session dies |
| 12 | Existing review steps judge the shortlist | Architect | A separate judge: more cost and another thing to fail |
| 13 | Recording on by default; sending needs one yes | Architect, needs the owner | Sending by default: breaks the safety rule on upgrades |
