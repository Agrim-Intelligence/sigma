# Knowledge graph: audit and design proposal

Status: proposal, not approved, no product code written. Date: 2026-12-22, against commit 21c417b.
Companion to [decision-records.md](decision-records.md). Sections 1 to 8 and 10 are the design. Section 9 is the
goal list for whoever files the work. Evidence is in the appendices. Short of time? Read sections 1, 2 and 10.

## 1. Verdict

**No, the graph is not built the right way today. Keep the evidence rules and the schema. Replace how the graph
is built, refreshed and read.**

Five findings decide this. All were measured on this repository (Appendix B).

1. **It does not contain what matters.** Nothing in Sigma puts decisions, plans, research, goals or their links into
   a graph. I gave the builder an ADR that named the files it governs. The result was two nodes joined only to each
   other: an orphan. Its status and its list of files were lost.
2. **On this repository it cannot see how the code connects.** Sigma's scripts load each other with
   `_load("name")`. The builder found 11 of 1,005 such links between production files. It said a module that nine production
   files load has no importers. On ordinary Python packages the same builder found 465 of 471, so the tool is sound;
   it does not know this loading style.
3. **Turning it on can make research worse.** Once the graph is fresh, `reuse.py` refuses a report that says it
   searched with grep (`reuse.py:665`). Here that means leaving the search that works for the one that misses 99%.
4. **Automatic refresh does not work with the default scope.** The default is `scope: full`. Refresh refuses that
   scope by name, at every goal. With `scope: research` it needs a paid model service.
5. **It is read once, at the start.** No plan, plan-review, implement, review or debug step reads it.

**What I propose instead:** a small graph that Sigma builds itself from files already in git. It needs no model, no
network and no background process. Facts are stored under the content hash of each file, so the graph cannot be out of date
for tracked files. A throwaway prototype took 15 seconds to build this repository the first time and 0.3 seconds
after that.

**One caution.** Published evidence that code graphs help coding agents is mixed, and mine shows only better
retrieval, not better code. So the graph advises and never gates, plain search stays beside it, and section 7 says what result would make
us stop.

## 2. Was a richer ontology already planned?

**Yes. It was designed and never built.**

| Piece | Issue | State |
| --- | --- | --- |
| Schema and validator: 11 node types, 11 edge types, evidence on every edge | 663 | Built. `sysgraph.py validate`. Nothing produces or reads a graph in this format. |
| Intent layer: requirements, quality scenarios, ADR attributes | 1981 | Open, not started |
| Query with citations | 681 | Open, blocked by 678, which waits for 673, which waits for 669 |
| Extract from code; merge many repositories | 673, 678 | Open, not started |
| Cost plan, refresh triggers, a floor without the graph | 2127, 2132, 2131 | Open, designed |

The order is the problem. The useful query waits behind the largest pieces, which exist for organisations with many
repositories. A single repository needs none of them. This proposal takes the query out from behind that queue.

I searched issues, plans, research, design files and git history. The history here is shallow (79 commits),
and the design files for 663 and 2124 are not in this checkout, so I read their issues instead.

## 3. What goes in the graph

The test for each type is one question: **which phase asks for this, and what goes wrong without it?** You said the
list of sources was a suggestion, so some are left out.

### Nodes

| Node | From | Used to answer |
| --- | --- | --- |
| **ADR**, **PDR**, **GoalDecision** | Decision files, via the parser of issue 2482 | Which decisions apply here? What replaced this one? |
| **Goal** | Plan and research file names; GitHub issue title, state and links | What was tried here before? What is open here now? |
| **File** | Git's file list | The meeting point: decisions, goals and code all name files |
| **Function** (and class) | Parsing: name, arguments, first line of its description | Does something already do this? Who uses it? |
| **Feature** | The `Feature:` line in issues | Which decisions and goals share this area? |
| **Repo** | One node | What decisions with `applies_to: everything` attach to |

### Edges

| Edge | Meaning | How it is known |
| --- | --- | --- |
| `governs` | Decision to file, function, feature or repository | Declared by a person in `applies_to` |
| `supersedes` | Decision to older decision | Declared |
| `decided_in` | Goal decision to its goal | Recorded by Sigma's code |
| `planned` | Goal to file | The plan's `## Files` section |
| `changed` | Goal to file | The merged commit |
| `reused` | Goal to function or file, with the words used for the capability | The research report's reuse table |
| `part_of`, `blocked_by` | Goal to goal or feature | Fixed lines in the issue |
| `imports`, `calls`, `contains` | Code to code | Parsing |
| `tested_by` | Function or file to test | The recorded test map where one exists, else parsing |

**No model writes any edge.** Every edge comes from parsing, from a declared field or from Sigma's own records. Each
carries its source, file, line and one of two confidence values: `exact` (stated directly) or `resolved` (worked out by a
rule, such as turning `_load("scrub")` into a file). Similarity is worked out when asked and never stored as fact.

### Left out, and why

| Left out | Why |
| --- | --- |
| Full text of plans and research | 1,047 files here. The goal node points to them, and an agent opens one when it needs it. |
| PRD text | Sigma's PRDs are stored outside the repository. Goals already link to their epic. Add `Requirement` nodes once goal-design writes numbered requirements in fixed form (issue 1981). |
| Web research captures | They describe the outside world, attach to no file or goal, and grow without limit. They stay as searchable files. |
| Acceptance criteria | They matter while one goal runs, and its own file already holds them. |
| Issue comments | Long, personal and rarely structured. A decision inside one belongs in a decision record. |
| Model-written summaries and topic clusters | Cost money, go stale, and cannot be cited. |
| Services, endpoints, topics | Needed for many repositories. The schema already has them; issues 673 and 678 add them. |

## 4. Building it from scratch

`/sigma-kg` runs one command, `graph.py build`. Four steps:

1. **List** every tracked file with the content hash git already keeps.
2. **Parse** only hashes not seen before. Decisions, plans and research use fixed-format parsers. Python uses the
   standard library.
3. **Connect.** Turn names into links. Whatever cannot be resolved is counted and listed, never guessed.
4. **Check**, then print counts, what was unresolved and which languages were skipped.

GitHub goals come from the reading Sigma's dependency map already does when that is switched on. Without GitHub, goals
still appear from their plan and research files, without title or state.

**Other languages.** File, goal and decision nodes work for any language. Functions and imports need a parser. Graphify's
code-only mode needs no model and handles many languages, so it stays as an optional parser. Without one, the output
says "functions not indexed for .go files" and the agent uses plain search.

**Project-specific loading.** A repository can declare its loader function names. Sigma's own declaration recovers
the links in finding 2.

### The rule: no decision left out, none left loose

`graph.py check` fails if any of these is true:

1. A decision file exists with no node. This is worse than an orphan, because nobody would see it.
2. A decision node has no link to a file, function, feature, goal or the repository.
3. An `applies_to` entry names something that no longer exists.
4. A decision marked superseded has no successor, or the reverse.

A decision that fails clause 2 or 3 still enters the graph, attached to the repository node and marked `unplaced`, so
it is seen and not lost. The check runs where decision files are already checked (issue 665), so a bad link is refused in
the pull request that adds it. If a later rename breaks a link, the check names the decision and does not block the
unrelated goal.

I ran clauses 1 and 2 on four sample records. Each was seen to fail on a planted fault and pass once repaired.

## 5. Keeping it up to date

**Recommendation: refresh when read, plus a warm-up when a goal ends. No schedule, no merge trigger, no watcher.**

Because facts are stored by content hash, "refresh" means "parse the files whose hash is new". After editing one file
the whole step took 0.66 seconds. So every read can check first.

| Strategy | Verdict | Reason |
| --- | --- | --- |
| **On read** | **Use** | Correct by construction. Works on every host, and a missed trigger costs a little time, never accuracy. |
| **End of each goal** | **Use as warm-up** | `loop.py record` already runs then on every host. If it fails, the next read does the work. |
| On merge | No | Merges also happen on GitHub, where no local code runs. |
| Every N merges, or daily | No | Makes sense only when a refresh costs money. Between runs the graph would be wrong. |
| Background watcher | No | Another process to keep alive, for no gain. |

| Situation | Behaviour |
| --- | --- |
| Several worktrees at different commits | They share stored facts; each view is assembled from its own files. No worktree sees another's code. |
| Several sessions building at once | My first prototype failed here: 3 of 4 stopped with "database is locked". With short writes and a wait, 4 of 4 finished with an intact store. This must be a test. |
| Damaged or missing store | Delete and rebuild. Nothing in it is original. |
| Store cannot be written | Build in memory for this call and say so |
| A file does not parse | Listed by name; the rest continues |
| GitHub unreachable | Last known goals, with their age printed |
| Build takes too long | Stop at a time limit, say how much is covered, continue on the next call |

**What leaves the machine:** nothing. GitHub is read, never written.

## 6. Using it at the right points

Three rules. **Push little, let agents pull the rest:** each automatic brief has a size limit and says what it cut.
**Ask narrow questions:** "what uses this file", not "tell me about this goal". **Show the plain-search command beside
each answer,** so a gap in the graph can be found.

| Phase | What it gets | How |
| --- | --- | --- |
| Goal creation and design | Decisions for the feature; similar open and past goals | Pushed |
| **Research** | Decisions that may apply; earlier goals on the same files and what they decided; existing functions for each capability; what depends on the likely files | Pushed at start, then pulled |
| Plan | For each file to be changed: its users, its tests, its decisions | Pushed once files are named |
| **Plan review** | **What the plan does not mention:** users, tests and decisions linked to its files but missing from it | Pushed. Worked out by code, so the reviewer does not depend on the author's search. |
| Implement | "Does this exist?" before adding a function; "who uses this?" before changing one | Pulled only |
| **Code review** | New functions that resemble existing ones; users of changed functions that the diff leaves alone; decisions on changed files | Pushed |
| Debug | Recent goals and decisions on the failing file | Pulled |
| Retro | Nothing read. Checks that this goal's decisions are attached. | Automatic |

If I could build only two, they would be research and the plan-review "not mentioned" list. The second uses the graph
where it is strongest: noticing an omission.

**Decisions.** The decision brief of issue 2482 stays the required list, worked out from files alone. The graph adds a
separate heading, "Also possibly relevant", with its reason, for example "governs a file that your file imports". An
agent need not answer these, and no check reads them. If the graph is off or broken, only that heading disappears.

### Helping with DRY

Sigma already has two parts. `design-principles.md` defines DRY as one home per piece of *knowledge*, and warns
against merging code that only looks alike. `reuse.py` makes research record, for each capability, whether it reuses,
extends or writes new code, and makes the plan cite each answer.

**The gap:** `reuse.py` checks that a search was recorded and that cited files exist. It cannot tell whether the search was
any good, because the same agent chooses the search words. Someone who searches "retry" never finds `backoff`.

The graph adds three things:

1. **Candidates before the decision.** For each capability, up to ten existing functions, one line each: name,
   arguments, purpose, place. "New" still needs a reason, now with the candidates in view.
2. **Words that improve with use.** Each time a goal reuses a function, its description of the capability is linked to
   that function. The next goal can find it by either wording.
3. **A second look at review.** New functions that resemble existing ones are listed. A person or model applies the
   test "if one changes, must the other?". Code only lists, because it cannot judge that.

**How well does this work?** I tested it on 57 past reuse decisions, asking whether the right file appears in the top results:

| Method | Top 5 | Top 10 |
| --- | --- | --- |
| Function list (proposed) | 37% | 54% |
| Function list plus wording from other goals | 61% | 68% |
| Plain word search | 30% | 49% |
| Graphify query | 37% | 37% |

Read this with care. The sample is small, and all seven reports belong to one epic about one area, which flatters the
second row. It supports trying the idea, not claiming that it works.

## 7. How we will know it helps

**Stage 1, no model cost.** Replay past goals. Build the graph from the commit *before* each goal so it cannot see
the answer. Measure how often the files, tests and reused functions of the real change appear, against plain search.

**Stage 2, needs your approval to spend.** Run about 20 past goals with and without the graph, three times each, same model
and starting commit, order randomised. Measure:

- files and tests that the real change needed and the plan missed;
- planted decisions that were broken;
- existing functions reused, and near-duplicates written;
- tokens, time and cost.

**Stop rule, proposed.** If stage 1 does not beat plain search by at least 10 points in the top 10, do not push function
candidates. On the small sample in section 6 the plain function list beats search by only 5 points, so today it would
fail this rule; the recorded wording is what might pass it. If stage 2 shows no fewer missed files or broken decisions, or costs over 10% more for no gain, turn the briefs off
and keep only the decision links and the check. Agree these numbers before running, so the result cannot choose them.

## 8. Cost at 10x and 100x

| | This repository, measured | 10x, measured on copied files | 100x, estimated |
| --- | --- | --- | --- |
| Files | 3,539 | 32,190 | 320,000 |
| First build | 14 to 16 s | 208 s, of which about 60 s was a fault in my test setup | 25 min or more |
| Each later read | about 0.3 s | 3.3 to 4.1 s | 30 s or more: too slow |
| Memory | not measured | 704 MB | about 7 GB: too much |
| Store on disk | 7.7 MB | 77 MB | 770 MB |

**The first ceiling is assembling the whole graph in memory at each read,** somewhat above 10x. Past it, a query must load only
the part it needs. The prototype does not do this, so goal 2 below sets a memory limit derived from the machine. Old facts are removed
once the store is four times the size of the current view.

For comparison, building the current graph from only the plans, research and design files would send about 2.0 million
input tokens to a model. I measured that against a stand-in on this machine; nothing was sent.

## 9. Goals to file

Build order. "New" means file it; "Amend" means change the existing issue. Nothing has been filed.

### Goal 1. New: Stop the graph from replacing a working search
When the graph is on, research is told to use it and a report that used grep is refused. On repositories with unusual
loading this hides most links. Make the graph an addition. Also make the default refresh setting usable or refused when
it is set, not at the end of every goal.
- [ ] With a fresh graph, a research report whose source is grep passes `reuse.py check-research --at-research`.
- [ ] With a fresh graph, `reuse.py brief` asks for graph results and a plain search.
- [ ] Setting `auto_refresh: true` with `scope: full` is reported by doctor at once, with the fix.
- [ ] `docs/reuse-and-test-design.md` and `docs/knowledge-graph.md` say the same as the code.
- [ ] Each new check is seen red with its clause removed.

Depends on: nothing. Do this first.

### Goal 2. New: Build a local graph from git content, with no model
`graph.py build` and `status`. Facts are stored by content hash in the main checkout's ignored state folder. Covers files,
Python functions, imports, declared loader names, plans, research and reuse tables.
- [ ] A build makes no network or model call, proved with the network blocked.
- [ ] After one file changes, only that file is parsed, and two builds of one tree give the same graph.
- [ ] Four builds started together all finish and the store passes its integrity check.
- [ ] A deleted or damaged store is rebuilt without help. An unwritable one falls back to memory and says so.
- [ ] Two worktrees at different commits each see only their own code.
- [ ] Unresolved links and languages without a parser are counted in the output.
- [ ] MEASURED: time and peak memory here and at 10x, with a memory limit derived from the machine.

Depends on: 1981 as amended.

### Goal 3. New: Every decision is in the graph and attached
Read ADRs, PDRs and goal decisions with the parser from 2482. `graph.py check` applies the four clauses in section 4.
- [ ] Each clause fails on its own planted fault and names the decision.
- [ ] An unplaced decision is still in the graph, marked, and listed by `graph.py status`.
- [ ] Renaming a governed file makes the check name the decision without blocking an unrelated goal.
- [ ] The number of decision files equals the number of decision nodes, tested by hiding one from the parser.
- [ ] A repository with no decisions passes and says so.

Depends on: goal 2, 665, 2482. Goal decisions join when 2484 lands; ADRs and PDRs do not wait for it.

### Goal 4. New: Goals and what they changed
Add goal title, state, epic, blockers and feature from the dependency map's existing reading, and `changed` links from
merged commits.
- [ ] Refreshing goals makes no GitHub call beyond those the dependency map already makes, by counted calls.
- [ ] With GitHub unreachable, the last known goals are used and their age is printed.
- [ ] A commit naming both a goal and a pull request links to the goal, not the pull request.
- [ ] Titles pass through `scrub.py` before storage; bodies and comments are not stored.
- [ ] A shallow clone says its change history is partial.

Depends on: goal 2.

### Goal 5. Amend 681: Ask the graph narrow questions
Remove "Blocked by 678" and answer from the local graph: `graph.py find`, `who`, `why` and `history`. Multi-repository
answers arrive when 678 does. Keep its existing criteria on limits, repeatability and logging gaps. Drop AC-5 (Graphify joins). Add:
- [ ] Every line of an answer carries a file and line, or an issue number, and its confidence.
- [ ] An answer over its size limit says how many items were cut.
- [ ] Each answer prints the plain-search command that checks it.
- [ ] `who` on `decision_store.py` lists all nine production files that load it through a literal name.

Depends on: goal 2. The `why` command also needs goal 3, and `history` needs goal 4.

### Goal 6. New: Give each phase its brief
Python prints the briefs in section 6 for research, plan, plan review and code review, on every host.
- [ ] Plan review lists every user, test and decision linked to the plan's files that the plan does not mention.
- [ ] Graph suggestions for decisions appear under their own heading, and no check reads them.
- [ ] With the graph off or broken, every phase finishes, and one line says why there is no brief.
- [ ] A required decision stays required when the graph does not suggest it.
- [ ] Each brief stays within its size limit on this repository's largest goal.
- [ ] Phase skill files stay within their existing word limits.

Depends on: goals 3, 4 and 5, and 2482. The goal-design part also waits for 664 and 2483, which edit the same files.

### Goal 7. New: Show existing functions before new ones are written
The DRY part of section 6: candidates in `reuse.py brief`, capability wording linked to functions, resemblance list at review.
- [ ] For each capability, research sees up to ten existing functions with place and purpose.
- [ ] A capability recorded as reused is found later by its recorded wording.
- [ ] A planted near-copy is listed at review. A pair that looks alike but follows different rules is listed, not refused.
- [ ] "New" with candidates shown needs a reason that names the closest one.
- [ ] MEASURED: top 5 and top 10 against plain search, on goals from at least five areas.

Depends on: goals 1 and 5.

### Goal 8. New: Measure whether the graph helps
Section 7. Stage 1 runs before goal 6 is on by default.
- [ ] Stage 1 uses only commits from before each goal, checked by a planted leak that must be caught.
- [ ] The stop rule is written in the repository before the first run.
- [ ] Stage 2 does not start without a recorded approval and a spending limit.
- [ ] Results, including poor ones, are published with sample size and spread.

Depends on: goal 5 for stage 1, goals 6 and 7 for stage 2.

### Goal 9. New: Switch on by default and retire what it replaces
- [ ] Pushed briefs are on by default only if stage 1 passed; one setting turns them off. The decision check runs
      either way.
- [ ] No phase reads the Graphify graph. It stays available by hand and as an optional code parser.
- [ ] `/sigma-kg`, doctor and the docs describe one graph, not two.
- [ ] A real run from an installed plugin is recorded on Claude Code and one other host.

Depends on: goals 6 and 8.

### Existing issues to change

| Issue | Change |
| --- | --- |
| **1981** schema | **Amend, do first.** Add `PDR`, `GoalDecision`, `Goal`, `File` and the edges in section 3. Allow a git content hash as evidence. Move `Requirement` and the quality types to a later minor version, because nothing produces them yet. |
| **681** query | **Amend.** Goal 5. |
| **2132** refresh triggers | **Amend.** Replace the triggers with refresh on read. Keep the age display, and keep spending caps only for the optional model build. |
| **2127** cost plan | **Amend.** Limit it to the optional model build. Add: refuse unless the operator names the provider. Today the builder picks one from whatever is set, even `AWS_REGION`. |
| **2131** floor without the graph | **Amend.** The floor becomes the local graph plus plain search. |
| **680** feature catalogue | **Amend.** Its git-history links move to goal 4. |
| **669** measure code-graph tools | **Amend.** Add links made through loader functions to the measurement. |
| 665, 2482, 2484 | No change. Goal 3 reads their files with their parser. |
| 544 | No change. Its footprint can use `who` as a hint. The hold never reads the graph. |
| 2485 | No change. The graph may add to its shortlist, never shorten it. |
| 2483, 2486, 664 | No change. 664 and 2483 come before the goal-design part of goal 6. |
| 673, 678, 682 | No change. Still right for many repositories, later. |
| 27, 132 | Check whether they still apply. Doctor already reports the version mismatch (`doctor.py:4992`) and the last failed refresh. |

**Order:** 1 and the 1981 change; then 2; then 3, 4 and 5 together; then stage 1 of 8; then 6 and 7; then 9.
Goal 1 is useful by itself. If you stop after goal 5, you have attached decisions and a working query.

## 10. Open questions

1. **May the local graph be on by default?** Recommendation: the decision links and check at once, the pushed briefs
   after stage 1 passes. It sends nothing, spends
   nothing and runs no background process, so the opt-in rule in `AGENTS.md` does not apply to it.
2. **Should Graphify remain?** Recommendation: yes, but only by hand and as an optional parser for other languages.
   This changes the default in epic 658, where Graphify stays the builder for documents.
3. **What may stage 2 spend?** Recommendation: decide after stage 1. I have no measured cost for it.
4. **Should an unanswered graph suggestion ever block?** Recommendation: no, never. You asked that it may only add.
5. **Which repositories should the experiment use?** Recommendation: this one and at least one ordinary application.
   Sigma's loading style makes it a poor stand-in for your users' code.

---

## Appendix A. What exists today

"Built" means code exists. "Text" means only a skill or document says it.

| Part | State | Where |
| --- | --- | --- |
| Configuration; off by default, scope `full`, automatic refresh off | Built | `kg.py:13` |
| Material handed to the builder: `.sdlc/knowledge/` only. Plans, research, design and decisions are outside it. | Built | `kg.py:30`, `:476` |
| Web search capture into that folder | Built | `hooks/research_capture.py` |
| Note per finished goal | The model writes it; code warns if missing | `sigma-retro/SKILL.md:100`, `kg.py:877` |
| Automatic refresh at goal end | Built, `scope: research` only | `loop.py:5142`, `kg.py:422` |
| Automatic refresh with `scope: full` | **Refused by name** | `kg.py:470` |
| Joining the code graph and the notes graph | **Text only**, no command given | `sigma-kg/SKILL.md:34` |
| Decisions, plans or goals as nodes | **Does not exist** | |
| System graph: validate a file | Built | `sysgraph.py` |
| System graph: build, merge, query | **Does not exist**; the page says "later goals do" | `docs/system-graph.md` |
| Dependency map of goals and blockers | Built, separate, stores no titles | `dag_store.py:1` |
| Recorded map of tests to files | Built, separate | `tools/test_deps.json`, `affected_tests.py` |
| Live server for agents | Text only; a separate program that Sigma does not start | `docs/knowledge-graph.md` |

**Where the graph is read**

| Phase | Reads it? | Where |
| --- | --- | --- |
| Before a goal | If on, the model is told to run `sigma-context` | `sigma-goal/SKILL.md:34`, `sigma-loop/SKILL.md:79`, `references/running.md:17` |
| Research | If on, uses that brief; `reuse.py` also chooses graph or grep | `sigma-research/SKILL.md:41`, `reuse.py:583` |
| Goal design, plan, plan review, implement, code review, debug | **No** | searched each skill and its references |
| Retro | Writes a note; does not read | `sigma-retro/SKILL.md:100` |

**Freshness.** Two unrelated tests exist. The daily warning and doctor compare file times against the notes folder, so changed code
never counts as stale. `reuse.py` compares commits and accepts a graph up to 500 files behind.

**Failure.** Failures never block a goal, which is right. A disabled graph is skipped silently. A failed refresh is
recorded and reported once a day.

**What leaves the machine.** With a model service configured, the text of every document in scope goes to it. The builder picks the
service from the environment, in order: Gemini, Kimi, Claude, OpenAI, DeepSeek, Azure, then Bedrock if `AWS_PROFILE`,
`AWS_REGION` or `AWS_DEFAULT_REGION` is set, then Ollama. Sigma's documentation does not mention Azure or Bedrock. A
code-only build sends nothing.

## Appendix B. What I ran

Linux, 4 cores, 15 GB memory, Python 3.13, graphify 0.9.132 from PyPI. Everything ran in a scratch folder on clones.
Graph builds and queries ran with `unshare -rn`, which removes the network. Single runs unless stated.

### The current graph

| Command | Result |
| --- | --- |
| `graphify extract repo --code-only` | 62.6 s, 58,785 nodes, 140,262 edges, 63.5 MB. 1,963 documents skipped. |
| `graphify update` on code and documents, no model | 62.8 s, 70,221 nodes, 166,001 edges |
| The same after a one-line change | 15.4 s |
| `kg.py refresh`, `scope: research`, no model service | Failed: "no LLM API key found". Exit 1. |
| `kg.py refresh`, `scope: full` | Failed: "scope: full auto-refresh is not implemented". Exit 1. |
| `kg.py freshness` with the code graph in place | Correct commit, 0 files behind |
| `reuse.py source` with the code graph in place | `mode: graph` |
| `graphify extract` on plans, research and design with a local stand-in for the model | 1,052 documents, 34 chunks, 2,007,405 input tokens by its own count. The stand-in returned empty answers, so chunks were retried: 102 requests. No quality or output cost was measured. |

### Real queries on the current graph

| Query | Answer | Correct? Useful? |
| --- | --- | --- |
| `query "where does Sigma refuse a plan whose Reuse section is incomplete"` | `_plan_reuse_errors()` in `reuse.py` first; 65 of 273 nodes shown | Correct and useful, with unrelated nodes mixed in |
| `query "Which code decides whether a goal is held because a blocker is still open"` | `gh_quota.py`, `feature_labels.py`, then `blockers.py` | Partly. The picker's hold in `loop.py` was not in the answer. |
| `def premise_eligible` | `sysgraph.py:308` | Correct |
| `callers retain_web` | Two calls in the same file, then 13 calls found only by its text-search fallback | The graph alone is wrong; the fallback saves it |
| `tests premise_eligible` | "no tests found" | **Wrong.** `tests/test_sysgraph.py:341` tests it. |
| `importers .../decision_store.py` | "no importers recorded" | **Wrong.** Nine production files load it. |
| `query "what decisions govern the knowledge graph"` | Functions with "decision" or "graph" in their names | Not useful |
| `query "what decisions govern loop.py"`, with a sample ADR governing it | The ADR was not among the 58 nodes shown (1,908 matched) | Not useful |
| `query "why does the graph refresh run as a subprocess"`, same ADR | The ADR's title node first, by word match | Found, but with no link to the code it governs |

Queries took 0.8 to 4.5 seconds each.

### How many code links the graph holds

| Set | True links | In graphify's graph |
| --- | --- | --- |
| Sigma production files, literal loader calls | 1,005 | 11 |
| Sigma tests to production, literal loader calls | 431 | 2 |
| Flask, Werkzeug, Jinja2 and Click, ordinary imports | 471 | 465 |

"True" comes from my own parser: a loader-like function whose first argument is the literal name of exactly one
production module. I read 28 random samples and all were real. This is not every dependency.

**A check that does not rely on my parser.** The repository records which files each test really touched. For 695 tests,
following links from the test:

| Links from | Recorded files reached | Share of reached files that were recorded |
| --- | --- | --- |
| Graphify | 0.1% | 24% |
| Prototype, first version | 20% | 21% |
| Prototype, also reading script names such as `"work.py"` | 70% | 17% |

Of the direct links from tests in the last version, 84% (1,073 of 1,272) were confirmed by the recording. Two lessons follow.
Parsing alone is not enough here, so `tested_by` uses the recorded map where one exists. Following links many steps reaches far too
much, so answers stay at one or two steps. The recording dates from an earlier commit (2026-12-09).

### The prototype

About 150 lines, standard library only, not kept. The graph held 46,174 nodes and 49,252 edges: 40,719 functions, 3,539
files, 1,889 goals, 26 features. Links: 3,116 calls, 1,575 planned files, 1,561 part-of, 1,493 imports, 764 blockers, 24
reuses. 88 loader calls stayed unresolved. 258 goals linked to at least one planned file, and 21 earlier goals linked to
`work.py`. GitHub goals: 25 read-only calls, 26 seconds, 18 MB.

- One changed file: 0.66 s in total, one file parsed. Finding the decisions for a file: 2.8 ms.
- It has no `changed`, `tested_by` or feature-level `governs` links, and matches functions by name only.
- 10x: ten copies of each file with altered content. Later reads took 0.8 s to check hashes and 2.5 to 3.3 s to assemble.
  In copies most loader names are ambiguous, so that run tests size, not accuracy.
- In the capability test the seven reports were written at earlier commits, the labels are other agents' choices, and I
  chose the scoring for the "wording" row without tuning it on separate data.

### Not verified

- Any effect on an agent's work. No model was run.
- Graph quality with a real model service, or its real price.
- Cursor, Codex, macOS or Windows; any run from an installed plugin.
- What happens when notes and code graphs are both built. Both use `graphify-out/graph.json`.
- Repositories other than this one and the four packages above.

## Appendix C. Outside evidence

"Read" means I opened the page. "Search only" means I saw a search summary: treat it as a lead. arxiv.org, aider.chat and
w3.org were blocked in this session, so every paper below is search only.

| Finding | Source | Effect here |
| --- | --- | --- |
| Agents with CodeGraph made 42 to 44% fewer tool calls in its later version. Success rates did not change beyond noise, and cost was between 0.6% lower and 6.3% higher. A separate replication measured 6.6% higher cost, not significant; telling the agent to use the graph first raised cost by 47.7%. | [CodeGraph issue 3650](https://github.com/colbymchenry/codegraph/issues/3650), read, self-reported | Small answers. Never "use the graph first". |
| On repositories up to about 25,000 nodes a graph did not save tokens with Claude models. A smaller model answered structural questions better with it (12 of 12 against 8 of 12). Plain search was always right on exact strings. | [code-graph-vs-grep](https://github.com/nefayran/code-graph-vs-grep), read, self-reported | Use it for structure, keep search for text |
| Aider ranks functions by how often others use them and sends names and signatures within a budget, about 1,000 tokens by default. | [Aider repo map](https://github.com/Aider-AI/aider/blob/main/aider/website/docs/repomap.md), read | One line per function, strict limit |
| codebase-memory-mcp parses without a model, updates through a watcher, and says a missing result is not proof of absence. | [README](https://github.com/DeusData/codebase-memory-mcp), first two thirds read | Report coverage. No watcher needed here. |
| GraphRAG warns that indexing can be expensive, and is now in maintenance mode. | [README](https://github.com/microsoft/graphrag), read | No model-built graph by default |
| adrkit links decisions to paths, answers "what governs this file", and keeps superseded records queryable. All its warnings are advisory. | [README](https://github.com/mbeacom/adrkit), read | Same link, plus a check that can fail |
| SCIP is a shared format for precise code indexes, produced per language. | [SCIP](https://github.com/sourcegraph/scip), read | A possible later input |
| A 30-task pilot gave agents lists of reusable functions. Reuse did not improve. | [reuse-aware-agent](https://github.com/squid-beast/reuse-aware-agent), read, small sample | Goal 7 must be measured |
| Listing earlier functions' interfaces raised reuse from 30.0% to 67.8%; giving full source did not (29.2%). | [2609.35357](https://arxiv.org/abs/2609.35357v1), search only | Send signatures, not source. Conflicts with the row above. |
| A structural index helped most on changes over three or more files, and did not harm. | [2606.22417](https://arxiv.org/pdf/2606.22417), search only | Test by size of change |
| Small models gained little from graph tools on harder tasks. | [2610.33958](https://arxiv.org/html/2610.33958v1), search only | Do not assume a gain |
| Decision ontologies treat a decision as an item with status, author, reasons and typed links. W3C PROV records where a fact came from, but not design reasons. | Search only: [traceability chapter](https://files.core.ac.uk/download/pdf/24065693.pdf), [PROV-O](https://www.w3.org/TR/prov-o/) | Decisions are nodes; evidence sits on edges. No need to adopt a formal ontology language. |

## Appendix D. Decision log

| # | Decision | By | Rejected alternative |
| --- | --- | --- | --- |
| 1 | The graph may suggest decisions, never remove one or be the only check | Owner | |
| 2 | Every decision record is in the graph and attached | Owner | |
| 3 | What else belongs is the architect's choice, judged by use | Owner | |
| 4 | Sigma builds the graph itself, without a model | Architect | Keep Graphify as builder: needs a paid model for documents, and loses decision links without one |
| 5 | Facts stored by content hash, assembled on read | Architect | One graph file per repository: wrong for all worktrees but one |
| 6 | Refresh on read | Architect | Timers or merge triggers: always late, and need something running |
| 7 | No model-written edges stored | Architect | Inferred edges marked low confidence: nothing in section 6 needs them |
| 8 | Three decision node types | Architect | One type with a `kind` field: the schema already has `ADR`, and ids carry the type |
| 9 | Extend the existing schema | Architect | A second vocabulary: two contracts for one graph |
| 10 | Graph and plain search together | Architect | Graph first: cost more outside and misses links here |
