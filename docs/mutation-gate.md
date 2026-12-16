# Mutation gate (`mutation.py`, #1935, #2471, #568)

Diff-scoped mutation testing: it asks whether the tests would notice broken code, which coverage cannot.
**Off by default. Sigma never installs the tool.** A missing or unreadable tool is `absent`, never a pass.

## Turning it on

Create a throwaway virtualenv yourself, `pip install mutmut` in it, then set in `.sdlc/config.json`:

```json
"verify": {"mutation": {"enabled": true, "tool": "/path/to/venv/bin/mutmut",
                        "max_seconds": 300, "floor": 0.8, "tests": ["tests/"]}}
```

Run it at review: `python3 skills/sigma-loop/scripts/mutation.py review .sdlc --base <base-ref>`.
It prints one JSON object. Exit status: `0` verified, `1` unverified (below `floor`), `3` absent. `absent` is
not a pass; its `code` says why (`disabled`, `tool-missing`, `version-unknown`, `version-unsupported`,
`no-targets`, `no-covering-tests`, `no-mutants`, `timeout`, `crash`).

## Versions

| | mutmut 2.5.x | mutmut 3.x |
|---|---|---|
| Scope | changed files, `--use-coverage` | **changed functions** (name patterns `pkg.mod.x_func__mutmut_*`) |
| Config | flags | `[mutmut]` generated in a **scratch copy of the repo**; your own config is never touched |
| Tests | `runner` (`verify.mutation.runner`) | `tests` (`verify.mutation.tests`) |
| Survivors | `mutmut results` ids | names, returned as `survivors` |

Limits, measured on 3.10.0 and 2.5.1 (2026-12-15/16):

- The version is read from the tool's package metadata, not `mutmut --version`: 2.5.1 has no such option and 3.x
  crashes on it outside a configured project. An unknown major (not 2 or 3) is `absent` and the tool is not run.
- 3.x has **no line-level scoping**. A changed line selects its whole function. A change outside any function
  (a module constant) selects nothing and is `absent`.
- 3.x mutant names drop a leading `src/` and join class and method with `U+01C1`. Other layouts are unmeasured:
  a pattern that matches nothing yields no mutants and is `absent`, so a wrong guess fails closed.
- 3.x copies the repo (without `.git`, `.sdlc`, virtualenvs, caches) to a temp directory per run: disk cost is the
  repo's size, unmeasured on a large repo. Workers are `cpu_count // 2`, derived from the machine.
- 2.x writes `.coverage` and `.mutmut-cache` into the checkout (pre-existing behaviour).
- Mutants no test reaches (`no tests`) and type-checker catches are counted, not in the kill rate. A changed
  function with no covering test is `absent` / `no-covering-tests`, which is not a pass.

## Not done here (#568's remaining slices)

Recording the result in the evidence bundle, the per-module baseline, and refusing at `work.py pr` below it are
not built, and #568 is still blocked by #538. Choosing the tool from the codebase (a second backend such as
cosmic-ray) is the idea recorded on #2471 as "evaluate later"; the `run()` seam is where it would plug in.
