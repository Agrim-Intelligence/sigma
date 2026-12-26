# What is new in 1.0.45

This page summarises this release. The detailed entries are in the `1.0.45` section of the
[CHANGELOG](../CHANGELOG.md). Start with [Upgrading from 1.0.44](#upgrading-from-1044) if you only want to know what
changes for you.

## Highlights

- **You can see where tokens go per goal.** `phase_report.py cost` reports cost per phase, per goal and per host.
  Whether token cost falls is not yet measured; this release adds the figures to measure it.
- **Related tests per goal, one full verify at landing** for a set of goals on one `feature/` branch. Nothing changes
  until you set it up and approve it.
- **Goals are held to recorded decisions.** Accepted architecture and product decision records that apply to a goal
  must be answered. This gate has no off switch.

## Upgrading from 1.0.44

1. **Update the plugin on every machine that shares a repository.** An older plugin reads the new `AC-<n>:` acceptance
   record as diverged and parks the goal.
2. **Feature and bug goals need checkable acceptance criteria**, or they are stopped.
3. **Decisions are recorded on your machine by default.** Set `decision_log.enabled` to `false` to write nothing.
4. **Research can park a goal and a merge can be held** by the goal check and the file-overlap holds.
   `contention.mode: "off"` disables these two; it does not lift the decision-record gate.
5. **A repository that already has accepted ADRs is gated at once.** There is no off switch.
6. **The new-infrastructure review gate is on by default.** `architecture.new_infra.exclude` drops a name or a
   component from it.
7. **`work.py merge` now fetches the PR base** and parks the goal if that fails, even with no decision records.
8. **With `budget.max_tokens` set, a pick needs 75,000 tokens of headroom** by default (`0` turns this off), and budgets
   now count turns they used to skip, so a capped run can stop earlier.
9. **Three identical verify failures with no change between them park the goal.**
10. **`check-research --at-research` can refuse a report it used to pass**, when a `new` reuse row has a candidate that
    the report does not record.
11. **The commit secret gate is deliberately weaker for some shapes**, such as weak literals in tests, scripts and
    docs, which now only warn.

The CHANGELOG section lists further conditions under which a setup that passed before now stops. Read it before you
upgrade a shared repository.
