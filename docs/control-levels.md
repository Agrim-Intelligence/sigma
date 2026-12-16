# Control levels: how much a person approves

One setting, three words, the same in `/sigma-goal`, `/sigma-chain`, `/sigma-loop` and `/sigma-orchestrate`. People choose how
much they approve; unattended is only one choice. (This is not the rulebook's trust ladder, `rulebook.autonomy` and
`autonomy.py`, which derives how far a *rule* may answer a question. Different mechanism, different keys.)

| Level | Before each goal launches | Before each phase gate (`/sigma-goal`) | Before each merge |
|---|---|---|---|
| `step` | a person says yes, for each goal | a person approves every gate | a person approves |
| `checkpoint` | one go-ahead per batch or wave | one go-ahead, at the plan | a person approves |
| `unattended` | no yes needed: the project owner has reviewed the goals | no pauses | no extra yes; the project's merge rules still decide |

**At every level** the final human review of each generated test stays. That is a project rule, not a Sigma setting, and no level removes
it. A level also never relaxes `work.auto_merge`, `work.require_review` or branch protection (`unattended` means no *extra* yes, not
"merge anyway"), and never decides a cap, a paid step or an owner gate for the person (`sigma-chain` asks those at every level).

## Choosing a level

Precedence, first match wins:

1. **The run flag** `--autonomy step|checkpoint|unattended`, or a skill's own flag that maps to a level (table below).
2. **`autonomy.skills.<skill>.level`** in `.sdlc/config.json`, for example `autonomy.skills.sigma-loop.level`.
3. **`autonomy.level`**, the project default.
4. **Today's behaviour** of that skill. With no `autonomy` block and no flag, nothing changes: upgrading changes nothing until a
   project sets a level.

```json
"autonomy": {
  "level": "checkpoint",
  "skills": {
    "sigma-loop":  { "level": "unattended" },
    "sigma-chain": { "level": "checkpoint" }
  }
}
```

Here the loop runs unattended while chain stays at checkpoints and goal and the orchestrator follow the project default. A value that is
not a level reads as unset (and `/sigma-doctor` names the key); a bad `--autonomy` flag is refused with one line. `.sdlc/config.local.json`
may override the `autonomy` and `orchestrate` blocks for one machine. Each skill may carry its own extra keys under
`autonomy.skills.<skill>` beside `level`; they never change the three words (`control_level.extras` reads them).

## What each skill has today, and how its flags map

Read from the four `SKILL.md` files on 16 Dec 2026; `tests/test_control_level.py` pins this table (`control_level.TODAY`).

| Skill | With no level set | Existing flags and settings, mapped |
|---|---|---|
| `/sigma-goal` | asks at every gate; launch is the person's own request; merge by the project's rules | `--land` is `unattended` (no gate pauses, ends merged, parked or failed) |
| `/sigma-chain` | all decisions asked up front on one sheet, then `approve` and `arm`; merge by the project's rules | `--defaults` is `unattended` for decisions (the cap, `irreversible` and `owner_gate` are still asked); `--dry-run` stops before `arm`; `--cap-usd` and `--parallel` are limits, not levels |
| `/sigma-loop` | no person approves between goals; merge by the project's rules | `work.require_review` and `work.auto_merge` are merge rules and stay; new: at `step` it asks before each goal, at `checkpoint` once per run |
| `/sigma-orchestrate` | one go-ahead per batch; merges by the orchestrator | `--yes` is `unattended`; `--no-merge` leaves every merge with a person at any level; `--dry-run` stops at the go-ahead |

An explicit flag beats configuration, so `--yes` on a project whose level is `step` runs that batch unattended.

## The decision is code

Each skill asks `python3 skills/sigma-loop/scripts/control_level.py gate <sdlc dir> <skill> <launch|gate|decision|merge> [flags]`, which prints
`ask`, `proceed`, `stop` (a `--dry-run`) or `today` (no level set: the skill's own rule). `resolve` prints the level and where it came
from, `report` prints the `/sigma-doctor` lines. The words for the skills are in
[`skills/sigma-loop/references/control-level.md`](../skills/sigma-loop/references/control-level.md). `/sigma-doctor` prints the active level of
each skill and what it allows.

## Unattended orchestration (only at `unattended`)

An unattended batch needs more than the absence of a yes. The orchestrator's machinery below switches on at this level and nowhere else;
the other three skills do not read the `orchestrate` block and do not use any of it (`tests/test_control_level_scope.py`).

Why it exists: on 16 Dec 2026 a *local desktop* orchestrator started one local session per goal. The desktop app accepts a session start only
from a turn the user typed, so after the first batch nothing launched overnight. What worked: a **cloud supervisor** that starts **cloud
child sessions** and wakes itself.

1. **Placement check** at the go-ahead screen (`launchers.py placement|report`): a local desktop supervisor running an unattended batch is
   warned and pointed at a cloud supervisor (launcher 2: a cloud session that creates sibling sessions). No wake-up tool, or no way to start
   sessions unattended: the screen says "unattended mode is not possible here", and the batch runs at `checkpoint`.
2. **Mandatory self-wake**: every cycle re-arms the next check with the host's own tool (cloud `send_later`, a scheduled task or a loop),
   records `next_wake` in `state.json` and runs `launchers.py wake-check`. A child's note is never the wake-up.
3. **Portable state**: `goals.json`, `state.json`, `launches.jsonl`, `decisions.json` and `tracker.md` go to the ops branch `sigma-batch-state`
   (`batch_state.py publish|fetch`, git plumbing, never forced, nothing written in the root checkout), or are rebuilt from the
   `orchestrate:<batch>` labels (`batch_state.py rebuild`), so a cloud supervisor and a handoff supervisor can read them.
4. **Launch confirmation**: a launch counts as running only when GitHub shows `sdlc:in-progress`, a branch or a pull request within
   `orchestrate.launch_confirm_minutes` (5); otherwise it is relaunched once, then flagged in the tracker (`launchers.py confirm`).
5. **Goal-list builder**: `goal_list.py build` derives blockers with `deps.py`; `waves.py plan --facts` (or `goal_list.py plan`) refuses a goal
   file whose blockers differ from the parse. A hand-written parser had dropped the blockers of 48 goals and started three goals too early.
6. **Launcher fall-through**: a host session-start refusal is recorded in `launches.jsonl` and the next launcher is tried, once each, never in
   a loop; the background command-line agent (`claude --bg`, local worktrees only) is on by default for the orchestrator, behind the seat
   limit, the weekly-usage stop and the memory guard, none of which can be switched off. It is a fallback, not the main path.
   Settings and the guards: [launch.md](../skills/sigma-orchestrate/references/launch.md#fall-through-and-the-background-launcher).

The owner's decision of 16 Dec 2026 (voice call) that the fallback is on by default sits in one place: `orchestrate.background_cli.enabled`
defaults to true. AGENTS.md's safety rule that nothing consumes quota "without the operator opting in" is met by the level: nothing
launches in the background unless the run is `unattended`, which is the operator's own choice (`--yes`, `--autonomy unattended` or the config
key). `/sigma-doctor` shows both.

## Not measured

No real unattended batch has been run end to end. Not established, and so behind config keys: what `claude --bg -p` prints and whether the two
flags combine, how a headless goal session reports its end (GitHub is the record), whether `--permission-mode auto` lets `gh`, git and a goal's
tests run with nobody to answer a prompt, any CLI flag that targets a cloud environment (`--environment` takes self-hosted `ccpool_` ids), and
any `claude` command that prints weekly usage (so the usage stop **refuses** until the project feeds a reading). The memory guard checks
admission at launch only. Tests use a fake host; `tests/test_control_level.py`, `test_orchestrate_launchers.py`, `test_orchestrate_goal_list.py`,
`test_orchestrate_batch_state.py` and `test_control_level_scope.py` carry the controls.
