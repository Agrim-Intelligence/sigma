# Probes before the go-ahead

Part of step 2 of [sigma-orchestrate](../SKILL.md). Both only read.

**Classification probe.** Before the go-ahead, run, for each number still in scope,
`python3 "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/promote.py" apply "$S" <N> --dry-run`. It only reads and prints what
promotion would do: a line such as "an upper tier (story), not a goal" or a refusal for a parked, blocked or
unit-held goal moves the issue to the matching row of step 2's table in [SKILL.md](../SKILL.md), with that line as the reason. "already carries `sdlc:goal` — nothing to do"
is not a refusal, and "names a blocker that is not confirmed CLOSED" is not one either when that blocker is in the
batch (the goal is in scope, waiting until it lands). This is the same command [launch](launch.md#just-before-a-launch)
runs again right before a launch; running it here keeps a story out of the plan and off the go-ahead screen.

**Open pull requests.** An open pull request with no `sdlc:in-progress` label and no claim file still means the
work is in flight, on any branch name. For each in-scope issue read
`gh api repos/<o>/<r>/issues/N/timeline --paginate --jq '.[] | select(.event=="cross-referenced") | select(.source.issue.pull_request != null and .source.issue.state=="open") | .source.issue.number'`,
then read each of those pull requests' bodies and keep the ones with a closing reference to the issue
(`closes`, `fixes` or `resolves`, with an optional colon, then `#N` or the issue's URL). A match is held by
another run: excluded, or, when the person keeps it in the batch, put into the goal's `open_prs` in `goals.json` so
`waves.py` holds it and everything waiting on it. A mere mention is not a link.
