# Control level (shared by sigma-goal, sigma-chain, sigma-loop, sigma-orchestrate)

One word set for how much a person approves: `step`, `checkpoint`, `unattended`. Full page:
[control levels](../../../docs/control-levels.md). Set by `--autonomy <level>` on the run, else
`autonomy.skills.<skill>.level`, else `autonomy.level`, else nothing: **with none of them set, ignore this page and do
exactly what the skill says without it.** It is not the rulebook's trust ladder (`autonomy.py`).

Do not work the level out yourself. Ask the code, once per decision point, passing the run's own flags (`--yes`,
`--land`, `--defaults`, `--no-merge`, `--dry-run`, `--autonomy L`) as you were given them:

```bash
python3 "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/control_level.py" gate "$S" <skill> <point> [flags] [--approved] [--name <gate>] [--kind <k>]
```

It prints `ask <why>`, `proceed <why>`, `stop <why>` or `today <why>`, and exits 2 with one line on a bad flag.

| `point` | when | `ask` means | `today` means |
|---|---|---|---|
| `launch` | before a goal (or a batch or wave) starts | wait for a person's yes; at `checkpoint` ask once, then pass `--approved` | the skill's own start rule |
| `gate` | before a phase gate of one goal (`--name plan\|plan-review\|implement\|review\|retro`) | pause for the person; at `checkpoint` only `plan` asks | pause at every gate (sigma-goal) |
| `decision` | before a question is put or defaulted (`--kind cap\|irreversible\|owner_gate\|paid` always asks) | put it to the person | the skill's own rule |
| `merge` | before a pull request merges | leave it for a person | the project's own merge rules |

`proceed` at `merge` means no extra yes: the project's `work.auto_merge`, `work.require_review`, branch protection and the
skill's own merge checks still decide whether the merge may happen. No level removes the person's review of each
generated test (a project rule). `stop` is `--dry-run`: write nothing.

Per-skill extras live under `autonomy.skills.<skill>` beside `level` and never change these words.
