# One feature branch for a batch

Offer it once, on the go-ahead screen (step 5), only when the waves have dependencies, no goal has a unit and the
project's affected-test selection (`verify.affected`) is usable, and the repo can land the branch: `upkeep.enabled`
is true, `work.base` is set, `verify.command` is set, and `git config --local --type=bool sigma.allowRepositoryShellCommands` prints `true` (never set it
yourself). Never under `--yes` or at `unattended`.

On yes, after step 6 begins:

1. `python3 "${CLAUDE_SKILL_DIR}/../sigma-define/scripts/define.py" open "$S" --name <unit> --type feature`
2. `python3 "${CLAUDE_SKILL_DIR}/../sigma-define/scripts/define.py" adopt "$S" --unit <unit> --issues <in-scope numbers>`
3. Set each row's `base` in `goals.json` to `feature/<unit>`.

Each goal then verifies the affected tests only. At step 9 report the landing command,
`feature_land.py land <unit>`: the full verify runs then. It needs `upkeep.enabled`, the git-local shell grant,
`--merge` and consent. Merging the branch by hand skips that full verify.

Landing can still refuse on GitHub settings this offer does not read: a merge queue on the base, merge commits
disallowed, delete-branch-on-merge on, or a setting it cannot read.
