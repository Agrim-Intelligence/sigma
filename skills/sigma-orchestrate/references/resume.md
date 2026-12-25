# Resume before starting a new batch

Part of step 1 of [sigma-orchestrate](../SKILL.md).

**Resume first.** Before naming a new batch, look for `.sdlc/state/orchestrate/*/goals.json` and for
`orchestrate:*` labels on the requested goals. A batch that overlaps the request and still has unfinished
goals is resumed, not restarted (say so): rebuild from its tracker, the issues carrying its label, the open
PRs on its goal branches and the session list, then go to step 7. Never relabel or relaunch a goal another
open batch holds.
After the fetch or rebuild, run
`python3 "${CLAUDE_SKILL_DIR}/scripts/batch_state.py" supervisor "$T"` so `cost --batch` counts this session.
