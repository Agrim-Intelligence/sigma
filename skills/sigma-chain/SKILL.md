---
name: sigma-chain
description: "Solve one end goal and every open prerequisite it waits on, in order, with all decisions asked up front. Use for 'solve #N', 'do whatever #N needs' or /sigma-chain."
allowed-tools: Bash(python3 *)
---

## Codex path resolution

Codex has no `CLAUDE_SKILL_DIR`. In each command, replace `${CLAUDE_SKILL_DIR}` with the
absolute directory of this installed `SKILL.md` (shown in the skill catalog); never run an
empty path. Claude keeps its provided value.

# sigma-chain

Detailed selection triggers: [selection](references/selection.md). Full reference: [chain](../../docs/chain.md).

Arguments: `<N | issue URL of this repository>`, `--longest`, `--forecast`, `--as <login>`, `--dry-run`, `--cap-usd N`, `--parallel N`,
`--no-grow`, `--defaults`, `--autonomy step|checkpoint|unattended`, `status`, `resume`, `stop`. `C` below is
`python3 "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/chain.py"`; `D` is the repository's `.sdlc` directory.

1. **Identify.** With `--longest`, run `C plan D --longest` and offer its top three end goals. Otherwise
   `C plan D <N> --forecast` (read-only toward GitHub): relay its one line, "a run from <login> can finish K of N
   before it stops on <reason>", and the root of each stop; `--as <login>` asks for another runner. A refusal
   (cycle, over the member bound) is relayed as is. Then name the chain's page: `python3 "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/dag.py" html --goal <N> --sdlc D`
   writes `D/state/dag-html/chain-<N>.html` from the stored map (offline, no GitHub call; add `--titles <file>` for titles);
   that is the map's view and holds no wait written in prose, so the plan's own page comes after the sheet (step 2).
2. **Ask.** `C sheet D <N>` lists every decision at once. It opens with the forecast line (relay it), then the
   blocks in the order a person unblocks a run: ready and waiting, owner decisions, unconfirmed waits, checkpoints,
   paid gates. If it has an "Unconfirmed waits" block, put that block to the user whole: the plan already reads each
   as a wait, so for each that is real run `deps.py mark D <goal> <ref> <reason>`; for a wrong one, post the
   `backlog_check.py dismiss-text blocked-by <ref>` text with `loop.py note`; then `C plan D <N>` again. Put the
   decisions to the user in batches of up to four
   (`AskUserQuestion` where the host has it, a numbered text reply otherwise). After the sheet, open the page of
   the whole plan: `C html D <N> [--titles <file>]` writes `D/state/dag-html/chain-plan-<N>.html` from the stored
   plan (offline, no GitHub call): every member, deep ones too, every edge (a prose wait dashed) and every question
   numbered as the sheet numbers it, with a badge on the member it is about. Record the answers with
   `C answer D <N> --answers <file>`. `--defaults` skips asking: `C answer D <N> --defaults` takes each
   recommended option; the cap, a paid step (`irreversible:<n>`) and a follow-up waiting for its owner
   (`owner_gate:<n>`) have none, so they are still asked and never decided for the user. Then `C approve D <N>`.
   **One feature branch** (asked only when it applies): if the answer was "one feature branch for the set", after
   approval and before arm run `define.py open D --name chain-<N> --type feature`, then
   `define.py adopt D --unit chain-<N> --issues <members>`, with `define.py` in
   `${CLAUDE_SKILL_DIR}/../sigma-define/scripts/`. `arm` repeats both when a member still lacks the unit.
3. **Arm.** `C arm D <N> --dry-run` shows the writes; `C arm D <N>` makes them. With `--dry-run`, stop here.
4. **Solve.** Call `C run D <N>` again until it reports done. Exit 3 is capped or stuck, with one reason:
   relay it, never work around it. `C stop D <N>` and `C resume D <N> [--cap N]` change only the local record.
5. **Report.** Relay what `run` printed: claimed, added, closed, and why it stopped. With one feature branch, add
   the landing command `feature_land.py land chain-<N>` (needs `upkeep.enabled`, the git-local shell grant, `--merge`
   and consent).

**Control level** (`autonomy.skills.sigma-chain.level`; `--defaults` is `unattended` for decisions): ask `control_level.py gate` at points `decision` (step 2) and `launch` (step 3, `arm`), [control level](../sigma-loop/references/control-level.md). The cap, a paid step and an owner gate are asked at every level. None set: the steps above are unchanged.

Not available yet: `status` (use `C sheet D <N>` and the last `run` line), `--parallel`, `--no-grow`, and
`--cap-usd` as a flag (set `chain.max_usd` in config; see the reference). Say so; do not emulate them.
