# What is new in 1.0.43

This page summarises this release. The detailed entries are in the `1.0.43` section of the
[CHANGELOG](../CHANGELOG.md). Start with [Upgrading from 1.0.42](#upgrading-from-1042) if you only want to know what
changes for you.

The four goal-running skills now share one control level, so a project chooses how much a person approves, and
unattended is only one choice. Nothing changes until a project sets a level.

## Control levels

- **Three levels, the same words in every skill.** `step` asks a person before each goal and each merge,
  `checkpoint` asks once per batch or wave and leaves merges to a person, `unattended` asks nothing extra while the
  project's own merge rules still bind. The final human review of each generated test stays at every level.
- **Set it where it fits.** `--autonomy` on a run beats `autonomy.skills.<skill>.level`, which beats `autonomy.level`;
  with none set each skill does what it did before. `--yes`, `--land`, `--defaults`, `--no-merge` and `--dry-run` map
  onto the levels. See [control levels](control-levels.md).
- **`/sigma-doctor` shows the active level** of each skill, what it allows, and the orchestrator's launcher state.

## Unattended orchestration (only at `unattended`)

- `/sigma-orchestrate` warns when a local desktop session supervises an unattended batch and recommends a cloud
  supervisor, re-arms its own next check every cycle, keeps batch state on a pushed `sigma-batch-state` branch, counts a
  launch as running only when GitHub shows it, builds the goal list with `deps.py` and refuses a plan whose blockers
  differ, and falls through from a refused host start to a guarded background `claude --bg` launcher.
- **Not measured:** no real unattended batch has been run. Not established: `claude --bg -p` end to end, headless
  permissions under `--permission-mode auto`, cloud targeting, and any weekly-usage source (the usage stop refuses until
  one is fed).

## Fixes

- The mutation gate supports mutmut 2.x and 3.x and has a review entry point.
- A CLI scenario test no longer depends on the GraphQL bucket's refill clock.

## Upgrading from 1.0.42

1. **Restart sessions, and stop a running watcher** so it picks up the new code: `touch .sdlc/state/watch.stop`, then
   remove the file and start the watcher again.
2. **Nothing changes by default.** To choose a level, set `autonomy.level` or pass `--autonomy`.
3. **The background launcher is on for the orchestrator but only acts at `unattended`.** Switch it off with
   `orchestrate.background_cli.enabled: false`.
