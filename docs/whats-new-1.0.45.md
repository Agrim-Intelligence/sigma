# What is new in 1.0.45

This page summarises this release. The detailed entries are in the `1.0.45` section of the
[CHANGELOG](../CHANGELOG.md). Start with [Upgrading from 1.0.44](#upgrading-from-1044) if you only want to know what
changes for you.

## Highlights

- **You can see where tokens go per goal.** `phase_report.py cost` reports cost per phase, per goal and per host.
  Whether token cost falls is not yet measured; this release adds the figures to measure it.
- **Related tests per goal, one full verify at landing** for a set of goals on one `feature/` branch.
- **Goals are held to recorded decisions.** Accepted architecture and product decision records that apply to a goal
  must be answered.

## Upgrading from 1.0.44

1. **Update the plugin on every machine that shares a repository.** An older plugin reads the new `AC-<n>:` acceptance
   record as diverged and parks the goal.
2. **Feature and bug goals need checkable acceptance criteria**, or they are stopped.
3. **Decisions are recorded on your machine by default.** Set `decision_log.enabled` to `false` to write nothing.
4. **Research can park a goal and a merge can be held** when a goal overlaps other work in flight or a recorded
   decision. `contention.mode: "off"` disables it.
5. **The new-infrastructure review gate is on by default**, and a repository that already has accepted ADRs is gated at
   once.
6. **With `budget.max_tokens` set, a pick needs 75,000 tokens of headroom** by default.
7. **Three identical verify failures with no change between them park the goal.**

The CHANGELOG section lists further conditions under which a setup that passed before now stops. Read it before you
upgrade a shared repository.
