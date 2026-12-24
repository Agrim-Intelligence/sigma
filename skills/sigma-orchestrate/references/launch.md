# Launching goal sessions

## Launchers

Nothing here depends on one host or on a host-only trigger: a launcher is any way to start a fresh session that runs the
launch prompt below. Use the first one this host has, in this order, and say which on the go-ahead screen.
A launcher is a host capability, so what follows is what each host class offers, not something Sigma runs.

**The goal environment (cloud).** Every cloud goal launch passes `orchestrate.goal_environment_id` explicitly.
`launchers.py report` prints it. A start call with no environment inherits the caller's, so goal sessions would
get this session's settings, including a compaction limit lowered for the supervisor
([setting one up](../../../docs/orchestrate.md#a-supervisor-environment-that-compacts-early)). Unset: pass the project's
prepared environment (launcher 1); if that cannot be found and this is a supervisor environment with a lowered
compaction limit, stop and ask. A start the host refuses for the environment (a wrong id, a deleted environment) is a
failed launch like any other: report it and never retry without an environment.

**1. A session-start tool of the host.** Read its own schema first. What every launcher needs: a title
`Goal #<N> land run (<batch>)`, the prompt below, a fresh context (no copy of this session's history), and a
background note of facts only (at least a sentence: "One goal of Sigma batch <batch> in <o>/<r>; it runs
unattended and ends merged, parked or failed."). The session reads it, so it carries no rules.
- Where it can start a **cloud** session (`--where cloud`): pass `orchestrate.goal_environment_id`, or with it
  unset the project's prepared cloud environment (from the tool's target list, the project's docs or the person);
  either is what makes readiness check 2 hold. Start from a pushed branch that carries the project's Sigma config: the default branch, or this session's
  own branch only when it has no commits of its own. The `--land` run cuts its own goal branch from its
  base. If the tool takes no model, `--model`, `--max-opus` and Opus escalation have no effect, and the
  go-ahead screen says so. Cloud sessions started this way never report back.
- Where it can start a **local** session (`--where local`): ask for an isolated worktree and pass the model id
  where it is accepted. A model above this session's own may be ignored, so run the orchestrator on the
  strongest model any goal needs. Local sessions may report back when they end a turn; do not rely on it.

**2. A remote-session tool** (a cloud session that can create sibling sessions): read its schema first.
Typically it takes the cloud environment id (`orchestrate.goal_environment_id` when set), the repository URL as the source, `work.base` as the revision, the
title above, tags `["orchestrate", "<batch>"]` and the model if it accepts one. Not available for
`--where local`.

**3. A command-line agent in the background**: a headless run of the host's own CLI in a fresh worktree per goal,
started with the launch prompt as its task. It spends quota, so it is used only at the `unattended` control level
([control levels](../../../docs/control-levels.md)) and only while `orchestrate.background_cli.enabled` is not false
(it is true by default: the owner's decision of 16 Dec 2026, so the one switch is the level). It reaches LOCAL worktree
sessions only (`claude --environment` takes self-hosted `ccpool_` ids, nothing else), so it is a fallback, not the main
path: the main path for an unattended batch is a cloud supervisor starting cloud children (launcher 2). Never more than
the seat limit at once. How it is tried, and the guards: [fall-through](#fall-through-and-the-background-launcher).

**4. The person.** With no launcher at all, print one block per goal that is ready (title, the launch prompt in
a code fence, the environment facts, and for a cloud session the environment to pick,
`orchestrate.goal_environment_id` when set) and stop the pass. The person starts each session wherever their host
allows and runs `/sigma-orchestrate` again with the same `--name` to continue; the next pass reads GitHub, sees
which goals started and goes on. This is a full, supported mode: waves, merging and follow-up handling are the
same, only the start is manual. Nothing in the skill is load-bearing on a Claude-only feature.

Nothing to start sessions with and the person declines to start them: stop - "this host cannot start sessions".

Record one row per launch in `$T/launches.jsonl`: goal, session id or name, launcher, model and why, time,
and which launch of this goal it is (1st, 2nd). A refusal and a skip are rows too ([below](#fall-through-and-the-background-launcher)). A goal with a launch row and no recorded ending is
**running**, whatever its labels say ([run § refresh](run.md#refresh-state)).

## Fall-through and the background launcher

`python3 "${CLAUDE_SKILL_DIR}/scripts/launchers.py"` is the code path: `run_launch` tries the configured launchers once each,
in order, then the person. Settings, from `.sdlc/config.json` (`.sdlc/config.local.json` may override):

```json
"orchestrate": {
  "launchers": ["host-tool", "background-cli"],
  "launch_confirm_minutes": 5,
  "background_cli": {
    "enabled": true, "command": ["claude", "--bg"], "prompt_flag": "-p",
    "model": "sonnet", "effort": "medium", "permission_mode": "auto", "where": "local-worktree",
    "max_parallel": null, "stop_at_weekly_usage_pct": 80, "usage_command": null, "usage_max_age_s": 3600
  }
}
```

Absent block = exactly these defaults. The rules, in order:

1. **A refusal is not an error.** When a launcher refuses ("Start sessions only on the user's own words to you here" is the
   desktop app's text for an unattended turn), append `{goal, launcher, "refused: <text>", at}` to `$T/launches.jsonl`
   and go to the next launcher. A launcher is tried **once per goal per pass**: never retried in a loop, however it refused.
2. **None works:** record `manual`, print the ready goals for the person (launcher 4: `ready_block`) and stop the pass.
3. **The background launcher runs only at the `unattended` level.** Below it a refusal goes straight to launcher 4, as before
   this existed. `enabled: false` removes it at every level.
4. **One fresh session per goal**: `claude --bg -w goal-<N>-<batch> --model <m> --effort <e> --permission-mode <mode> -p
   "<launch prompt>"`, prompt `/sigma-goal <N> --land` plus facts, argv never a shell string. Record a `launched` row with
   launcher `background-cli`, the printed session id, model, effort and launch number. Progress is read from GitHub
   (labels, pull requests, comments), never from the process.
5. **Guards, in this order, each a refusal row and a fall-through** (none can be switched off):
   - *where*: only `local-worktree` runs; `cloud` is refused, because no flag that targets a cloud environment from the CLI was verified;
   - *seat limit*: running goals of any launcher below the seat limit (`--max-seats`, else `parallel.goals.max_concurrent`, else 3),
     background sessions below `min(max_parallel, seat limit)`; `max_parallel` null means the seat limit and can never exceed it;
   - *usage stop*: weekly usage below `stop_at_weekly_usage_pct` (null or invalid reads as 80). Read from env
     `SIGMA_WEEKLY_USAGE_PCT`, `.sdlc/state/weekly-usage.json` (`{"pct": n, "at": epoch}`, fresh) or `usage_command`; **none readable
     refuses**: no `claude` command that prints weekly usage was found;
   - *memory guard*: `resource_lease.admit("session")` with the mode forced to `enforce`, whatever `resource.mode` says; a hold,
     an error or an unsupported platform refuses.
6. **First use on a project** prints one line saying the fallback is active and what it will spend (`first_use_line`).
7. The project's rules still bind the sessions: they are ordinary `/sigma-goal --land` runs, so `CLAUDE.md`, "never edit
   `.sdlc/config.json` from a goal session" and branch protection apply to them as to any goal.

What is **not established** (kept behind the keys above): the exact output of `--bg -p`, how a headless session reports its end,
whether `--permission-mode auto` lets `gh`, git and the goal's tests run with nobody to answer a prompt (`--permission-prompts none`
would deny them), and cloud targeting. The first real batch measures them.

## The prompt

> **The prompt is `/sigma-goal <N> --land` and facts about the environment. Nothing else.**

Sigma's own burst guidance ([sigma-goal/cloud-burst.md](../../sigma-goal/references/cloud-burst.md)) found that every extra rule in a
launch prompt — a gate or config edit, an action on another PR, "stop on any refusal", a goal-specific
verify command — was refused or caused a needless park. Follow-ups need no prompt text: `handoff.py track` routes them in
code ([follow-ups](follow-ups.md)).

A project's approved known-flake exception is not a launch fact and never rides in the prompt: it is a
project setting, `verify.known_flakes` ([configuration](../../../docs/configuration.md#known-flake-exceptions-verifyknown_flakes)),
and the goal run reads it itself. Do not message a running session about it.

```
/sigma-goal <N> --land

Facts about this environment, not instructions to change anything:
- <one line per fact the run cannot read for itself: which services the setup starts, which token is
  absent, how the project's verify behaves on this launcher, the worktree bootstrap for local sessions>

```

Facts come from the project's docs and the person's notes for this launcher. A line that tells the run what
to do, rather than what is true, is not a fact: leave it out.

## Just before a launch

For a goal that lacks `sdlc:goal`:

```bash
python3 "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/promote.py" apply "$S" <N> --dry-run   # read what it would do
python3 "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/promote.py" apply "$S" <N>
```

- It refuses a goal with an open blocker and skips a parked, epic or unit-held goal, printing why: do not
  launch; record that line as `stopped: <line>` and put it on the needs-you list.
- A rate-limited result is not a refusal: try again next wake.

Dependency marks are not written here: by launch time every blocker is closed, and `deps.py mark` only marks
an open reference (step 6 writes them). A goal parked for a reason that is now resolved is released with
`unpark.py` ([run § unblocking](run.md#unblocking)), never by editing labels.

## Pace

There is no seat limit unless `--max-seats` (or `--where local`) sets one. What is limited is how fast
sessions start, because every session shares one GitHub account and its rate limits:

- launch at most 10 at a time; launch the next group once the previous group's goals carry
  `sdlc:in-progress` and no session reported a rate-limit or auth error (check every ~5 minutes while a
  group is starting);
- any rate-limit report pauses new launches until it resets;
- `waves.py ready` already puts a ready P0 first.

A goal is launched at most twice in one batch: once, plus either one Opus escalation or one relaunch after
a dead run ([run § stuck sessions](run.md#stuck-sessions)).

## Model

- `--model sonnet` or `--model opus`: every goal on that model, where the launcher lets you choose.
- `--model auto`: follow the project's model policy for goal sessions (its rules, or the person's notes for
  this project). With none, every goal runs on Sonnet. Never Haiku for a whole goal: Sigma already picks
  cheaper tiers per phase inside the run.
- `--max-opus N`: Opus goals beyond N wait their turn while Sonnet goals take the seats.
- **Escalation**: a Sonnet run that parks or exhausts its review cycles because the work is beyond it
  (repeated `sigma:block` on correctness or design, a plan-review that cannot converge) may be relaunched
  once on Opus. Never for a mechanical cause. Record the evidence in `launches.jsonl`.

Use the newest model ids the host offers.
