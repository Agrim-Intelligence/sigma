# What is new in 1.0.38

This page lists every change in this release. The same entries are in the `1.0.38` section of the
[CHANGELOG](../CHANGELOG.md). Start with [Upgrading from 1.0.37](#upgrading-from-1037) if you only want to know what
changes for you.

Reuse, test design and security are decided before the plan is fixed. [Reuse and test design](reuse-and-test-design.md)
describes what Research and Plan now write, the `reuse.py` commands that check it, where the check is enforced, and
what it does not guarantee.

## Upgrading from 1.0.37

1. **Restart sessions, and stop a running watcher** so it picks up the new code: `touch .sdlc/state/watch.stop`, then
   remove the file and start the watcher again.
2. **Goals already in flight are not refused.** A goal whose research has no `## Reuse` section gets a warning and
   passes.
3. **There is no new config key.** Nothing has to be done to upgrade.
