# What is new in 1.0.44

This page summarises this release. The detailed entries are in the `1.0.44` section of the
[CHANGELOG](../CHANGELOG.md). Start with [Upgrading from 1.0.43](#upgrading-from-1043) if you only want to know what
changes for you.

## Plan review and sealed tests

- **Sealed tests can start on a Claude Code host.** `work.py seal-tests` has a `claude` breaker route: `claude -p` with
  no tools, CLAUDE.md, user hooks, plugins or MCP servers. It spends your Claude quota.
- **Plan-review verdicts are read, not restated.** On a `process` or `command` reviewer route (Codex, Cursor,
  `review.command`), `approve` from the reviewer's run is recorded as SOUND and `block` as FIX-FIRST.
  SOUND-WITH-REFINEMENTS is not available there. Code and plan reviews on Claude Code still go to a fresh subagent.
- **`/sigma-doctor` shows each route's share** of plan and code verdicts over the last 20 goals.

## Upgrading from 1.0.43

1. **Restart sessions, and stop a running watcher** so it picks up the new code: `touch .sdlc/state/watch.stop`, then
   remove the file and start the watcher again.
2. **Stop passing `--verdict` to `work.py record-plan-review`** if you review on a `process` or `command` route.
