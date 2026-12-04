# What is new in 1.0.40

This page summarises this release. The detailed entries are in the `1.0.40` section of the
[CHANGELOG](../CHANGELOG.md). Start with [Upgrading from 1.0.39](#upgrading-from-1039) if you only want to know what
changes for you.

Fixes on top of 1.0.39. Saved goal evidence is scrubbed of machine-local paths. Review refuses to start when a plan that existed is missing. A red is owed by tests the goal added. Affected-only derives from more pytest commands and says why it ran in full. Clearer commands and messages, and `work.py commit -m` is honoured.

## Upgrading from 1.0.39

1. **Restart sessions, and stop a running watcher** so it picks up the new code: `touch .sdlc/state/watch.stop`, then
   remove the file and start the watcher again.
2. **Some goals may now owe a red they did not before**, for example when a test helper changed in the same file.
3. **There is no new config key.**
