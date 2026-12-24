# Plan: #2493 Give each phase its brief

Contract: risk (research). Inputs: `.sdlc/research/2493.md`, `.sdlc/acceptance/2493.md`, design sections 6 and 9.
No decision records apply (the repo has none), so there is no `## Governing decisions` section.

## Design

One new deep module, `skills/sigma-kg/scripts/graph_brief.py`, owned by the person running a phase.
Public surface: `brief(sdlc_dir, goal, phase, full=False) -> str` and a CLI
(`graph_brief.py <sdlc_dir> <goal> --phase <p> [--all]`). It hides resolving the checkout, file selection, one graph
assembly per brief, "not mentioned", the size cap and one-line sanitising. It returns "" when the switch is off and
raises `ValueError` only for an unknown phase; every other failure is one line. No new cache, store or process.

### Who receives it (only what the agent doing the phase runs itself)

| Phase | Command that already runs | Where the brief appears | Off | On but broken |
| --- | --- | --- | --- | --- |
| research | `reuse.py brief .sdlc "<goal>"` | stderr, after the unchanged stdout | stderr line | stderr line |
| plan | `reuse.py brief .sdlc "<goal>" plan` | same | stderr line | stderr line |
| plan review | `review_context.py brief ... --for plan-review` | a part of the reviewer brief | brief unchanged | line in the brief |
| code / PR review | `review_context.py brief ... --for code-review` or `pr-review` | same | brief unchanged | line in the brief |

stderr, because sigma-research tells the agent to write what `reuse.py brief` prints into the dossier; stdout stays
byte-identical. For plan_review and review, `phase_report.py start` prints one cheap stdout line
`graph brief: none (<reason>)` when off or unresolvable (no graph build there), so AC-3 is said when the reviewer
brief stays unchanged. No skill prose is added.

### Which checkout and which `.sdlc` (the #1778 pattern)

- Project files (config, plans, research, goals, work record): `sdlc_dir` if it holds `config.json`, else
  `north_star.project_root(Path(sdlc_dir).resolve().parent)` + `/.sdlc`. A goal worktree has no `config.json`, so
  the switch is read from the main checkout. A found but unreadable config is broken, not off. No config in either
  place is off, and the reason says `no config.json found`.
- Checkout to read: the `worktree` in `work.record_path(main_sdlc, goal)`, only if the directory exists and its
  HEAD branch is the record's `branch`. With no record and `work.enabled` not true, the main root. The `repo_root`
  argument of `review_context.brief` is not used for this.
- Either failure prints one line and nothing else: `graph brief: none (no project root: <why>)` or
  `graph brief: none (no usable worktree for goal <n>: no work record | directory gone | on branch X, not Y)`.
- `goal` may be a file path (local backlog): `work.stem(goal)` is used for the record, plan and `_goal_base`;
  goal text comes from `decisions.goal_text` with the main `.sdlc`.

### Choices

1. Switch: `knowledge_graph.briefs`, on only when the value is `true` itself; default off (design section 9,
   #2489). Separate from `knowledge_graph.enabled`, which gates graphify.
2. Phase names: `research`, `plan`, `plan-review`, `code-review`, `pr-review`, plus the two aliases
   `plan_review` -> `plan-review` and `review` -> `code-review`. Any other name raises `ValueError` naming it
   (CLI exit 2).
3. Files per phase:
   - research: tracked paths named in the goal text and, if a dossier exists, its `## Footprint`; none gives
     `no files named yet`.
   - plan: the plan's `## Files` if a plan exists, else the dossier's `## Footprint` (`footprint.parse_footprint`).
     Directories are skipped and counted.
   - plan-review: `zones._plan_paths(plan_file, worktree)`; `None` (no section) or a `Refusal` gives one line.
     Plan file: `review_context.phase_doc_file(main_sdlc, goal, "plans")`, none gives one line.
   - code-review, pr-review: in the worktree, the diff from the fork point (`zones._goal_base`, `_fork_point`) plus
     untracked, not ignored files. Base unknown gives one line.
4. Planned files with no graph node are listed on one line, `not in the graph (new or unread): ...`. A `## Files`
   span counts as a file only if it exists in the checkout or contains `/`, so symbol names are not listed.
5. Content: research: decisions on the files, earlier goals (`planned`/`reused`) and importers. plan: per file,
   importers, test files that import it, governing decisions. plan-review: the same, keeping only paths and record
   ids the plan text does not mention (whole-token match, after removing any pasted graph text, so a pasted brief
   does not count as mentioning). Linked records already in the required list appear there (every id must be
   answered) and are not repeated; all other linked, unmentioned records go under the suggestions heading.
   review: importers the diff leaves alone, and decisions on changed files.
6. Lookup: extract `_who`'s inner `incoming` into a module function `graph_query.incoming(graph, targets,
   relations, skip=())`; `_who` calls it, its output unchanged. No copy.
7. Limits, printed in every brief: "users" are files that import, not callers; "tests" are test files that import;
   loader calls not named in `knowledge_graph.loaders` are not followed. A `graph_query.grep`/`node_term` command
   sits beside each file. The recorded test map is not read (stale by age).
8. Size: at most 6000 characters in total. Lists are shortened first, then files; each cut is counted in a `cut:`
   line that ends with the command for the whole list: `python3 <graph_brief.py> .sdlc <n> --phase <p> --all`
   (no cap, same content, runs from the main checkout or the worktree). The plan-review text says the list above is
   incomplete and the command's output is the list to cover. Limits line and last heading survive the cut.
9. Time: a 60 s deadline for the build (research: 33.3 s cold), passed through `assemble`'s existing `peak`
   reading (returns over budget once the deadline passed). A stopped build is not `none`: the one line is
   `graph brief: partial build, stopped at the <time|memory> limit, covered N of M files; nothing is listed`.
   Git calls keep their own `GIT_TIMEOUT` and are outside the 60 s.
10. Shape and pasting: the block sits between `<!-- sigma:graph-brief -->` and `<!-- /sigma:graph-brief -->`, uses
    no backticks, no `## ` heading (only `###`), no table and no `blast_radius:` line, so `zones`, `footprint` and
    the reuse and test parsers do not read structure from a paste. `decisions.missing_blockers` reads design
    write-ups only, which get no brief. Suggestions: `### Also possibly relevant`, last in the block, each bullet
    `- graph-suggests: <id> ...` with its reason; superseded records left out; titles flattened to one line.
11. AC-2: new `decisions.without_graph_text(text)` drops (a) everything between a matched pair of markers, fenced
    or not, and (b) any `- graph-suggests: ` line and its indented continuation lines, fenced or not (a partial
    copy). `_without_answers` calls it first, so `applicable` never scans pasted graph text. An unmatched marker
    drops nothing, which can only require more.
12. The required list and every check stay as they are (`decisions.py brief` stays file-only).
13. Version: entry under `## Unreleased` in `CHANGELOG.md`; no version bump.

## Files

- `skills/sigma-kg/scripts/graph_brief.py` (new): builds the brief; CLI with `--all`.
- `skills/sigma-kg/scripts/graph_query.py`: extract `incoming` from `_who`.
- `skills/sigma-loop/scripts/reuse.py`: `_brief_main` writes the graph brief to stderr after its unchanged stdout;
  never changes the exit code.
- `skills/sigma-loop/scripts/review_context.py`: add it to `brief()` for plan-review, code-review, pr-review.
- `skills/sigma-loop/scripts/phase_report.py`: beside `print_decision_brief`, for plan_review and review, print the
  off or unresolvable line; never fatal.
- `skills/sigma-loop/scripts/decisions.py`: `without_graph_text`, called by `_without_answers`.
- `skills/sigma-init/templates/config.json.tmpl`: `"briefs": false` and its comment.
- `docs/knowledge-graph.md`, `docs/configuration.md`: switch, who receives it, content, limits, cost.
- `CHANGELOG.md`: Unreleased entry.
- `tests/test_graph_brief.py` (new), plus cases in `tests/test_reuse.py`, `tests/test_phase_report.py`,
  `tests/test_review_context.py`, `tests/test_decisions.py`.

Run `zones.py classify` on each source path before editing it. Do not touch any `SKILL.md`.

## Tasks

Each step: write the failing test, run it and see it fail, write the least code, run it green. Then break each guard
clause on its own and see its test go red. Tests run with `$HOME/.sigma-venv312/bin/python -m pytest`, from the worktree.
Fixtures are throwaway git repos with `.sdlc/config.json` (ignored by git), a plan, a work record, a linked
worktree, importers, tests and ADR/PDR files (follow `tests/test_graph_query.py`).

### T1 Switch, location, phase names, failure shell
- Tests: off (key absent, `false`, `"true"`) returns ""; from the worktree the main config and plan are read; each
  one-line case: unreadable config, no project root, no work record, worktree gone, wrong branch, assembly raising a
  multi-line message, findings, no `fcntl` (monkeypatched), time limit and memory limit with N of M; both aliases;
  unknown name raises; a goal given as a local goal file path.
- Code: gate, resolution, name map, deadline, one catch-all.
- Done: `pytest tests/test_graph_brief.py` passes.

### T2 File selection, content and omissions
- Tests: plan-review lists the unmentioned importer, test and decision and omits the mentioned ones; required and
  suggested together cover every linked unmentioned record; no `## Files`; traversal, spaced, backticked and
  look-alike paths (nothing outside the checkout read or echoed unquoted); no-node line; research, plan and review
  selection, including an untracked file in review; `reviewer.py check` accepts a brief carrying the block with the
  worktree `.sdlc` as scratch path.
- Code: choices 3 to 7; `graph.assemble(worktree, serialise=False)` once; extract `incoming`.
- Done: `pytest tests/test_graph_brief.py tests/test_graph_query.py` passes.

### T3 Size cap and the full list
- Test: 40 planned files, hundreds of importers, long paths: length at most 6000, `cut:` counts add up, heading
  intact, and the command taken from the printed `cut:` line, run from the main checkout and from the worktree,
  lists every expected importer, test and record that the plan omits.
- Code: `reuse._shrink` for the counts; own line builder (`reuse._rows` is for ids only); `--all`.
- Done: `pytest tests/test_graph_brief.py` passes.

### T4 Suggestions never bind
- Tests: the whole brief pasted into a plan and a dossier (plain, fenced, hard-wrapped at column 0) gives the same
  `decisions.brief` state and required ids as without it, with a record title containing a heading and a path; only
  the suggestions heading and bullets pasted, with indented wraps and fenced, likewise; a required record the graph
  omits stays required; a hand-written line under the heading is still read; an unmatched marker drops nothing; a
  paste inside `## Files` adds no path to `zones._plan_paths` and does not end the section; a paste adds nothing to
  `footprint.parse_footprint`.
- Code: `without_graph_text`.
- Done: `pytest tests/test_decisions.py tests/test_graph_brief.py` passes.

### T5 Delivery
- Tests, each as a subprocess with the documented command, run with cwd at the main checkout and at the worktree:
  `reuse.py brief .sdlc "<goal>"` and `... plan` put the brief or the reason on stderr, stdout and exit code
  unchanged (also when the build raises); `review_context.py brief .sdlc "<goal>" --for plan-review` and
  `--for code-review` contain the worktree's graph; reviewer brief unchanged when off; `phase_report.py start`
  prints the one line for plan_review and review when off, nothing on a refused start.
- Code: the three call sites.
- Done: `pytest tests/test_reuse.py tests/test_phase_report.py tests/test_review_context.py` passes. If an existing
  test asserts exact start output, update it only for the added line.

### T6 Docs, config, limits of the change
- Edit the template, both docs and the CHANGELOG. No `SKILL.md` or skill reference changes.
- Done: `python3 evals/phase_context_budget.py` prints `phase context budget: clean.`;
  `pytest tests/test_phase_context_budget.py tests/test_skill_structure.py tests/test_no_direct_gh.py` passes.
  No budget run with the switch on: ceilings have about 8 tokens free and a graph of the hello-sdlc fixture would
  cover this whole repository; AC-6 is about the skill files, which these two tests check.

### Done when
All of the above pass, and one end-to-end run on this repo with the switch on (temporary local config, then
restored) prints the plan-review brief of #2493 from the main checkout and from the worktree. Report wall time and
length as measured.

## Tests

- `tests/test_graph_brief.py`
- `tests/test_decisions.py::test_copied_graph_brief_makes_no_record_required`
- `tests/test_decisions.py::test_hand_written_text_under_suggestion_heading_is_still_read`
- `tests/test_reuse.py::test_brief_delivers_graph_brief_on_stderr_from_main_and_worktree`
- `tests/test_phase_report.py::test_start_says_in_one_line_why_there_is_no_graph_brief`
- `tests/test_review_context.py::test_graph_brief_absent_when_off_present_when_on`
- `tests/test_skill_structure.py::test_the_shipped_skills_pass_the_structural_gate` pin: existing limit, no skill file changes
- `tests/test_phase_context_budget.py::test_committed_budget_is_fresh_and_the_documented_command_prints_measurement_metadata` pin: existing ratchet, no skill file changes

## Test map

- AC-1: `tests/test_graph_brief.py`
- AC-2: `tests/test_decisions.py::test_copied_graph_brief_makes_no_record_required`
- AC-3: `tests/test_reuse.py::test_brief_delivers_graph_brief_on_stderr_from_main_and_worktree`
- AC-4: `tests/test_graph_brief.py`
- AC-5: `tests/test_graph_brief.py`
- AC-6: `tests/test_skill_structure.py::test_the_shipped_skills_pass_the_structural_gate`

## Reuse

- RU-1: T2 reads planned files with `zones._plan_paths`, which wraps `files_section_spans` and normalises paths.
- RU-2: T2 extends `graph_query` (extracted `incoming`, `grep`, `node_term`) for importers, tests and check commands.
- RU-3: T3 extends the `reuse.py` cap approach: `_shrink` as is, own cut lines for paths.
- RU-4: T2 and T4 take required and linked decisions from `decisions.py`; the list is unchanged.
- RU-5: T5 extends the phase start print point in `phase_report.py`.
- RU-6: T2 adds the new comparison of graph links with plan text.

## Risks and not covered

- Each producer builds the graph once: research measured 33.3 s cold, 4.8 s warm, 216 MiB peak, on this repo only.
  A repo too large for 60 s gets the partial line and no list; larger repos are unmeasured. Off by default.
- A build inside `reuse.py brief` adds up to 60 s plus git time to that command; a shorter tool timeout would lose
  the whole output, stdout included, unless it was already flushed: flush stdout before building.
- Importer-only links miss callers and tests that load modules by path.
- An author can hide a path from the decision check by writing the graph markers around it, as is possible today
  with a `## Governing decisions` heading. Pasted lines that are neither inside markers nor a `- graph-suggests:`
  bullet are read as ordinary text.
- A research brief for a goal that names no file and has no footprint yet says only `no files named yet`.
- Windows and Python below 3.10 cannot be run here; only simulated.
- Not covered: earlier goals' decisions for research (goal decisions are not record nodes in the graph); users of
  changed functions for code review (no call edges, file-level importers only); design/review/scope/intake briefs
  (#664, #2483); function candidates (#2492).
- Review phase should run `/sigma-contract-check` (new config key, `reuse.py brief` stderr, start output, reviewer
  brief text).
