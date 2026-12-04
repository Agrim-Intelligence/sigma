# What is new in 1.0.39

This page summarises this release. The detailed entries are in the `1.0.39` section of the
[CHANGELOG](../CHANGELOG.md). Start with [Upgrading from 1.0.38](#upgrading-from-1038) if you only want to know what
changes for you.

Your project's verify command now runs on the unchanged code and is recorded before implementation starts. Affected-only verify is on by default on a feature branch. Goal evidence is saved on the goal branch.

## Upgrading from 1.0.38

1. **Restart sessions, and stop a running watcher** so it picks up the new code: `touch .sdlc/state/watch.stop`, then
   remove the file and start the watcher again.
2. **One extra verify per goal** runs before implementation.
3. **Affected-only verify is on by default** on a feature branch. Set `verify.affected.enabled: false` to turn it off.
4. **The finished-epic sweep is off** unless `epics.auto_close` is `flag` or `close`.
