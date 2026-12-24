# Plan: #2532 Goal workers keep a one-hour prompt cache while they wait

Worktree: `<repo>/.sdlc/work/2532` (branch `sdlc/2532`, HEAD 6ca178c). All paths below are
relative to it. No phase commits; only `work.py commit` does, at step 6.
Research: `.sdlc/research/2532.md` (addendum: a plugin-shipped definition with `experimental.cacheTtl: 1h`
did get one-hour writes on this host; one call per arm, subscription-style auth only).
No ADR or PDR records exist, so there is nothing to answer.

## Approach
One new agent definition, one small Python resolver that decides whether to use it, short prose.
**Opt-in, off by default:** `.sdlc/config.json` `goal_worker.enabled` must be the JSON boolean `true`
(AGENTS.md SAFETY: one-hour writes cost more, so nothing changes without the operator's say).
The mechanism is an accelerator only: when the resolver prints nothing, or the Agent tool does not offer
the type, the goal slot is dispatched exactly as today.

## Status of the acceptance criteria
- AC-1: verified before merge by a live session-record check (step 7).
- AC-2: verified by tests (steps 3 to 5): unsupported host, missing definition, and a Claude Code that is
  older than 2.1.248 or of unknown version all print nothing.
- **AC-3: OPEN. It cannot be measured before merge.** It is not waived or reworded. The PR is left
  **unmerged for the owner**, who decides whether to merge for measurement and must drop the change if
  cost does not fall. Procedure below. No file in this change claims a saving.

## Steps (test first: write the test, see it red, implement, see it green)

Test command: `python3 -m pytest <files> -q`.

### 1. Definition test, `tests/test_goal_worker_agent.py`
Parse the frontmatter of `agents/goal-worker.md` (text between the first two `---` lines). Separate tests:
- `name: goal-worker` and a non-empty `description`.
- the exact nested block `experimental:` / two spaces / `cacheTtl: 1h` (regex anchored on lines).
- no top-level `cacheTtl` line.
- no top-level `tools` or `disallowedTools` line (the slot needs Agent, Skill, Bash, edit tools).
- `model` is absent or `inherit`.
- no `hooks`, `mcpServers`, `permissionMode` keys (plugin agents ignore them).
- across `agents/*.md`, only `goal-worker.md` contains `cacheTtl: 1h`. Factor this into a helper taking
  the directory, and test the helper against a `tmp_path` with a planted `phase-x.md` carrying 1h
  (the permanent red control, since no phase definition exists today).

### 2. `agents/goal-worker.md` (new)
```
---
name: goal-worker
description: Internal to /sigma-loop goal slots. Use only when the loop's goal_worker.py resolver printed this type. Never delegate any other task to it.
model: inherit
experimental:
  cacheTtl: 1h
---
You run one software goal from start to finish in your own context. No person is watching.

Your dispatch prompt names the goal and the steps. Follow the sigma-loop skill and the reference files
it points to for those steps; load them rather than working from memory. Read the project's CLAUDE.md
and AGENTS.md rules.

Act on your own within those instructions. Run each phase the way they say, check results by running
things, and never report as done what you did not verify. Where they say to park, park; do not wait for
an answer. End with a short report: outcome, links, what was not verified.
```
Do not restate loop steps here.

### 3. Resolver test, `tests/test_goal_worker_resolver.py` (AC-2)
Load `skills/sigma-loop/scripts/goal_worker.py`; `resolve(sdlc_dir, env, root, run)` with `tmp_path` dirs.
Every env and file row below uses `{"goal_worker": {"enabled": true}}`. Unless a row says otherwise, `env`
also carries an absolute `CLAUDE_CODE_EXECPATH` and `run` is a fake returning code 0,
`2.1.248 (Claude Code)`.
| case | env | file | expect |
|---|---|---|---|
| Claude | `CLAUDECODE=1` | present | `sigmaloop:goal-worker` |
| Claude, session id only | `CLAUDE_CODE_SESSION_ID=x` | present | same |
| no marker (Cursor, unknown host) | `{}` | present | `""` |
| Codex | `CODEX_THREAD_ID=x` | present | `""` |
| forced Codex | `CLAUDECODE=1, SIGMA_HOST=codex` | present | `""` |
| both markers | `CLAUDECODE=1, CODEX_THREAD_ID=x` | present | `""`, no raise |
| bad override | `CLAUDECODE=1, SIGMA_HOST=zzz` | present | `""`, no raise |
| definition missing | `CLAUDECODE=1` | absent | `""` |
Config rows (`CLAUDECODE=1`, definition present), each expects `""` with no raise: no `config.json`;
`config.json` is a directory (unreadable); invalid JSON; non-UTF-8 bytes; top level `[]`; key absent `{}`;
`goal_worker: true` (not an object); `goal_worker: {}`; `enabled` set to `false`, `"true"`, `1`, `null`.
Plus: default `root` is the plugin root (the real checkout resolves to the name under `CLAUDECODE=1` with an
enabled tmp config); the CLI with no sdlc argument, or with a scrubbed env, exits 0 with empty stdout.

Version rows (`CLAUDECODE=1`, definition present, enabled):
| case | execpath / fake `run` | expect |
|---|---|---|
| minimum | `2.1.248 (Claude Code)` | name |
| newer (numeric, not string, order) | `2.1.1000 (Claude Code)`, `2.2.0 (Claude Code)`, `3.0.0 (Claude Code)` | name |
| old | `2.1.247 (Claude Code)`, `2.0.999 (Claude Code)`, `1.9.999 (Claude Code)` | `""` |
| unknown: no variable | unset, and empty; `CLAUDE_CODE_VERSION=9.9.9` also set | `""`, `run` not called |
| unknown: relative path | `claude` | `""`, `run` not called |
| unknown: missing binary | `run` raises `FileNotFoundError` | `""` |
| unknown: hang | `run` raises `subprocess.TimeoutExpired` | `""` |
| unknown: failure | returncode 1 with a new version on stdout | `""` |
| unparsable | `""`, `garbage`, `v22.1.0`, `2.1.300` (no suffix), `2.1 (Claude Code)` | `""` |

Also: the fake `run` asserts argv `[execpath, "--version"]` and `timeout=5`; with the key off, `run` is never
called (no subprocess for installs that did not opt in). One POSIX-only test uses the real `subprocess.run`
against an executable shell script in `tmp_path` printing `2.1.248 (Claude Code)`, then `2.1.247`.

### 4. `skills/sigma-loop/scripts/goal_worker.py` (new, read-only, stdlib)
`ROOT = pathlib.Path(__file__).resolve().parents[3]`. Load sibling `codex_runtime.py` the way other
scripts load siblings (importlib by path). `resolve(sdlc_dir, env=None, root=ROOT, run=subprocess.run)`. Logic, in order:
1. no `CLAUDECODE` and no `CLAUDE_CODE_SESSION_ID` -> `""` (needed because `detect_host` defaults to
   `claude` when there is no marker at all);
2. `detect_host(env) != "claude"` -> `""`;
3. `ValueError` from it -> `""`;
4. `root/agents/goal-worker.md` is not a file -> `""`;
5. `<sdlc_dir>/config.json` cannot be read or parsed (`OSError`, `ValueError`) -> `""`;
6. top level or `goal_worker` is not an object -> `""`;
7. `goal_worker.enabled is not True` -> `""` (identity test, so `"true"` and `1` stay off);
8. version unsupported or unknown -> `""`, checked last so only opted-in Claude sessions spawn a process:
   `exe = env.get("CLAUDE_CODE_EXECPATH")` must be absolute; `run([exe, "--version"], capture_output=True,
   text=True, timeout=5, stdin=subprocess.DEVNULL)`, catching `OSError`, `ValueError`,
   `subprocess.SubprocessError`; returncode 0; `re.match(r"(\d+)\.(\d+)\.(\d+) \(Claude Code\)", stdout)`;
   integer tuple `>= (2, 1, 248)`;
9. else `sigmaloop:goal-worker`.

Version source: `CLAUDE_CODE_EXECPATH` is the running Claude Code binary; here it prints
`2.1.358 (Claude Code)` in about 10 ms. Never read `CLAUDE_CODE_VERSION` (2.1.42 here, stale). A host that
sets no `CLAUDE_CODE_EXECPATH` gets today's behaviour.

`main` takes the sdlc dir as `argv[1]` (default `.sdlc`), prints the value only when non-empty and always
exits 0. It needs an `if __name__ == "__main__":` block and a module docstring with usage, printed for `-h`
and `--help` (`tests/test_script_help.py` goes red otherwise; seen on a scratch stub).

Red controls, one at a time, restoring after each; record which test failed:
remove clause 1 (no-marker case red); remove 2 (forced Codex red); remove the except in 3 (both-markers
red); remove 4 (definition-missing red); remove the `OSError` catch (no-file red) and the `ValueError`
catch (invalid-JSON red) separately; remove the top-level object test (`[]` red) and the `goal_worker`
object test (`true` red) separately; weaken 7 to truthiness (`"true"` and `1` red), then drop it (`false` red).
In clause 8: drop the whole check (old rows red); drop `isabs` (relative row red); drop each of the `OSError`
and `SubprocessError` catches (missing-binary, hang rows red); drop the returncode test (failure row red);
drop `(Claude Code)` from the regex (no-suffix row red); compare as strings (`2.1.1000` red); `>` for `>=`
(minimum red); drop `timeout=5` (argv test red); move the check above the key test (not-called test red).
`ValueError` from `run` (null byte in the path) gets its own row and control too.

### 5. Prose, plus its test
Add to `tests/test_goal_worker_resolver.py`:
- the 1a section of `references/picking.md` (slice from `**1a.` to the next `**Claim ownership`) contains the
  whole line ``Every goal-slot dispatch description is `#<N> goal-slot`.``, and it comes **before** the line
  starting `**Claude Code only:**` (so the convention is not conditional on host, key or resolver);
- the same section contains each of, asserted separately: `goal_worker.py`, `subagent_type`,
  `Claude Code only`, `is empty or the Agent tool does not offer that type`, `dispatch as before`;
- **documented gesture:** extract the backticked command containing `goal_worker.py` from picking.md,
  substitute `${CLAUDE_SKILL_DIR}`, run it with `bash -c` (POSIX only) from a tmp dir holding
  `.sdlc/config.json`, with `CLAUDE_CODE_EXECPATH` set to a fake executable: enabled with `CLAUDECODE=1`
  prints the name; a scrubbed env, the key false, and a fake printing `2.1.247` each print nothing.
Red control: delete or alter each asserted phrase once; delete the description line; move it below the
Claude Code only line. See each assertion fail.

**Exact prose change (only `references/picking.md`; `SKILL.md` is not edited).** Three edits, checked on a
scratch copy with a prototype resolver present:

Cut 1. Replace (3 lines, starting at `**1a. Dispatch every goal`)
```
(#2521, extends F10.5-3/#375's own batch shape to a
batch of one) — mirrors 3b's slice-wave shape one level up: instead of ONE goal's implementation
slices running concurrently, one or more WHOLE GOALS run — concurrently
```
with
```
(#2521) — one or more WHOLE GOALS run — concurrently
```

Cut 2. Replace
```
`actionlog.py` now requires `--model` for `--role goal-slot` unconditionally (#2514,
extended by #2544/#2555, consolidated alongside `phase`/`slice`'s own check — see that file's own
comments) — exactly as documented:
```
with
```
`actionlog.py` requires `--model` for `--role goal-slot` — exactly as documented:
```

Add. After the line ending "Claude receives the tier you just captured as its Task `model` value.":
```
Every goal-slot dispatch description is `#<N> goal-slot`.
**Claude Code only:** run `python3 "${CLAUDE_SKILL_DIR}/scripts/goal_worker.py" .sdlc`; pass its output as `subagent_type`.
If it is empty or the Agent tool does not offer that type, dispatch as before.
```

Measured result of `evals/phase_context_budget.py` on that copy: orchestrator **19206 words (cap 19527),
32383 est. tokens (cap 32422)**, goal-slot unchanged, `clean`; `evals/skill_structure.py` clean; the budget,
skill-structure, script-help, documented-gesture and picking/SKILL tests passed. Do not change any ceiling.
Do not add to `SKILL.md`: 23 added characters there turned
`test_the_verdict_survives_every_estimator` red on the same copy. Re-run the gate after editing; if the base
has moved and it fails, cut more prose.

A refill is a goal-slot dispatch, so these lines cover it. Phase dispatches, including escalation
re-dispatches, never use this type. `test_every_path_a_shipped_doc_names_ships` stays red while
`goal_worker.py` is untracked; `git add` is not a phase's job, so check it again after `work.py commit`.

### 5b. Config key: template and docs (test first, in `tests/test_goal_worker_resolver.py`)
Tests: `json.loads(config.json.tmpl)["goal_worker"] == {"enabled": False}`; `_goal_worker` names
`enabled`, `Claude Code` and the higher write price; `docs/configuration.md` has a table row starting
``| `goal_worker.enabled` `` whose default cell is `off`. See each red before adding it.
- `skills/sigma-init/templates/config.json.tmpl`: `"goal_worker": { "enabled": false }` plus
  `_goal_worker`: opt-in; on Claude Code, goal slots ask for a one-hour prompt cache; one-hour writes cost
  more than five-minute writes; no saving measured; only `true` enables; does not reach
  `/sigma-orchestrate --land`.
- `docs/configuration.md`: one row in "Feature flags at a glance" saying the same, default off.
- No word-ratchet effect: neither file is counted by `evals/phase_context_budget.py`.
- Existing repositories have no key and so stay off; no migration.

### 6. Cursor manifest and packaging
`tests/test_cursor_plugin_manifest.py::test_no_default_component_folder_brings_in_unintended_files` will
go **red** as soon as `agents/` exists (run it after step 2 and record the red; that is its control).
- `.cursor-plugin/plugin.json`: add `"agents": "./.cursor-plugin/agents/"`.
- new empty `.cursor-plugin/agents/.gitkeep`.
- new test there: `agents` is set, resolves inside the repo, is not `ROOT/agents`, is a directory, and
  holds no `*.md`/`*.mdc`/`*.markdown`. Break each once (point at `./agents/`; drop the key; plant a file).
- UNVERIFIED: that Cursor treats an explicit `agents` path as replacing default discovery
  (`cursor.com` is not reachable from this session). The hooks entry already relies on the same rule.
  State this in the PR.
- Codex: there is no Codex manifest; whether Codex reads `agents/` from the plugin is UNVERIFIED. The
  resolver returns empty on Codex either way.
- `.claude-plugin/plugin.json`: no change (`agents/` is the default location). No version bump.
- `tools/build_public_tree.py`: exports from `git ls-tree`, so no change expected; its tests confirm.
- `tests/test_skill_structure.py`: covers skills only; no change expected.

### 7. AC-1 live check (paid, about cents; after steps 1 to 5)
From an empty scratch directory outside the repo, with all of `FORCE_PROMPT_CACHING_5M`,
`ENABLE_PROMPT_CACHING_1H`, `CLAUDE_CODE_PROMPT_CACHE_TTL`, `CLAUDE_CODE_SUBAGENT_PROMPT_CACHE_TTL` unset,
no `promptCacheTtl`/`subagentPromptCacheTtl` setting, and `CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH=3` for
the child (this host sets 1, under which a slot cannot spawn a phase):
(This spawns the type directly, so it does not exercise the config key; steps 3 to 5 do.)
`claude -p --plugin-dir <worktree> --model haiku "Spawn one subagent of type sigmaloop:goal-worker, description '#0 goal-slot', asking it to spawn one general-purpose subagent that replies OK, then reply OK."`
Check no other installed `sigmaloop` shadows it (`agent-<id>.meta.json` `agentType`, and the body in the
child transcript). From the transcripts, dedupe by `message.id` and sum
`message.usage.cache_creation.ephemeral_1h_input_tokens` / `ephemeral_5m_input_tokens` per agent.
Pass: goal-worker 1h > 0 and 5m = 0; its child (`spawnDepth` 2) 5m > 0 and 1h = 0. Record session id and
numbers in the PR. If it fails or cannot run, report AC-1 as not met; do not infer it from the earlier probe.

### 8. CHANGELOG.md, under `## Unreleased`
One bullet: new opt-in `goal_worker.enabled` (default off). When `true`, on Claude Code, `/sigma-loop` goal
slots are dispatched as `sigmaloop:goal-worker`, which asks for a one-hour prompt cache; phase agents are
unchanged; its own short system prompt replaces the general-purpose one; one-hour writes are priced higher
than five-minute writes and **no saving has been measured**; off, on another host, or on an older or unknown
Claude Code version, dispatch is as before
(Cursor manifest change tested offline only); needs Claude Code 2.1.248 or later for the cache field;
`FORCE_PROMPT_CACHING_5M=1` or the `subagentPromptCacheTtl` setting overrides it (for every subagent);
`/sigma-orchestrate` `--land` sessions are not reached. The agent definition ships to every install, so a
model could delegate to it even when the key is off; its description discourages that (unmeasured).

### 9. Targeted run (not the full suite)
```
python3 -m pytest tests/test_goal_worker_agent.py tests/test_goal_worker_resolver.py \
  tests/test_cursor_plugin_manifest.py tests/test_phase_context_budget.py tests/test_skill_structure.py \
  tests/test_build_public_tree.py tests/test_script_help.py tests/test_documented_gestures.py \
  tests/test_import_boundary.py tests/test_no_direct_gh.py \
  tests/test_no_direct_gh_prose.py tests/test_config_discoverability.py tests/test_doc_claims.py -q
python3 evals/phase_context_budget.py && python3 evals/skill_structure.py
claude plugin validate .
```
`plugin validate` is a smoke check only: it passed a wrong `cacheTtl` in research, so it proves nothing
about the field. Also run any test `grep -rl "picking.md\|cursor-plugin\|config.json.tmpl\|configuration.md" tests` lists.

## AC-3 (OPEN): how to measure after the owner decides
- Arms: comparable goals (same lane and model tier), several per arm, on the same installed plugin.
  Before = `goal_worker.enabled` false or absent; after = `true`. It is a config toggle, so arms can be
  alternated; it needs a plugin that carries this change (installed from the branch, or merged). No cache env vars or settings in either. Confirm the
  arm from each slot's `meta.json` `agentType` and the usage TTL fields.
- Cost, per session, run soon after it (cloud transcripts vanish with the container):
  `python3 skills/sigma-loop/scripts/orchestrator_context_report.py report .sdlc --session <id> --detail --format json`
  `goals[]` has one row per goal-slot agent: sum every row of a goal, across sessions.
  Per goal = `goals[].subagent.cost_usd` + sum of `goals[].phases[].cost_usd`. Note any
  `unpriced_calls` or `"source": "unavailable"`; exclude those goals rather than count them as zero.
  Count merged goals only. `goal_cost.py report .sdlc` covers phase rows only and **misses the slot**, which
  is what changes, so it is not sufficient alone.
- Review rounds, per goal: in `.sdlc/state/log/<goal>.jsonl` count rows with `"kind": "phase"`,
  `"state": "start"`, `"phase": "plan_review"` (underscore) or `"review"` (needs `action_log.enabled`). #2520 would
  automate this; it is open.
- Decision: drop the change (not merely leave it off) if cost per merged goal does not fall; report review rounds beside it, since
  the system prompt changed too.

## Known limits, to state in the PR
1. The version is read from `CLAUDE_CODE_EXECPATH`. Where that is unset or unreadable the feature is off,
   even on a new enough Claude Code. If the binary is upgraded in place under a running session, the reported
   version can differ from the running one (UNVERIFIED).
1b. The agent definition **ships to every install**, so a model could delegate to `goal-worker` even when
   `goal_worker.enabled` is off, and would then ask for the pricier one-hour writes. The description says not
   to; whether that holds is unmeasured.
2. That the model follows the prose is not testable; AC-1's session record is the evidence.
3. `/sigma-orchestrate` `--land` sessions are main sessions and are not reached, although #2518 names them
   as the first focus.
4. API-key, usage-credit and cloud-provider accounts are unmeasured; the host ignores `1h` on usage credits.
5. Off by default, so no install gets the benefit or the cost until `goal_worker.enabled` is `true`. AC-1's
   live check proves the definition's cache field, not that a configured loop run dispatches it (nor the
   version clause).
6. Where spawn depth is 1 (this cloud host) a slot cannot dispatch phases; unchanged by this goal.

## Done criteria
- Steps 1 to 6 green, each guard clause seen red on its own and noted in the handoff.
- Step 7 result recorded with numbers, pass or fail.
- With the key off or absent, or an old or unknown version, the documented command prints nothing.
- Budget gate clean with ceilings untouched.
- CHANGELOG and PR claim no saving, state AC-3 as OPEN with the procedure, and list the known limits.
- Worktree left dirty by phases; PR opened and **not merged**.

## Tests
- `tests/test_goal_worker_agent.py`
- `tests/test_goal_worker_resolver.py`
- `tests/test_cursor_plugin_manifest.py::test_cursor_is_pointed_away_from_the_claude_code_agent_definitions`

## Related-tests selection (added after round 3)
The goal now targets `feature/token-optimization` and verify runs only related tests. `tools/test_deps.json` has no entry
for the new `goal_worker.py`, which would make the selection fall back to the full suite. So, after the new tests are
green: record their dependencies (`SIGMA_RECORD_TEST_DEPS=<scratch>/deps.json python3 -m pytest
tests/test_goal_worker_agent.py tests/test_goal_worker_resolver.py`, then `python3 tools/test_deps.py merge
<scratch>/deps.json`) and add only those two test files' entries to `tools/test_deps.json`, leaving `commit`,
`generated` and every other entry byte-unchanged, so the map's age is not reset.

## Test map
The AC-1 and AC-3 entries name the tests of the guards around those criteria. They do not measure them: AC-1 is measured by
the live check in the steps (reported as not met if it is not run) and AC-3 stays OPEN.

- AC-1: tests/test_goal_worker_agent.py
- AC-2: tests/test_goal_worker_resolver.py, tests/test_goal_worker_agent.py
- AC-3: tests/test_goal_worker_resolver.py

## Footprint
- tools/test_deps.json (two entries added)
- agents/goal-worker.md (new)
- skills/sigma-loop/scripts/goal_worker.py (new)
- skills/sigma-loop/references/picking.md
- skills/sigma-init/templates/config.json.tmpl
- docs/configuration.md
- .cursor-plugin/plugin.json
- .cursor-plugin/agents/.gitkeep (new)
- tests/test_goal_worker_agent.py (new)
- tests/test_goal_worker_resolver.py (new)
- tests/test_cursor_plugin_manifest.py
- CHANGELOG.md
