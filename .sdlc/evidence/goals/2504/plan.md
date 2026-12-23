# Plan 2504: report allow rules that in practice allow arbitrary code or publishing (R6)

Base `dde4907`. Lane small. Work happens in `.sdlc/work/2504`; paths below are relative to it.

## Goal
`host_config_scan.py` gains report-only rule R6 (severity `medium`, name `broad-command`) for wildcard
`Bash` allow rules on the issue's list. Nothing new blocks, prompts or rewrites config. No config value
is printed or stored. No test is skipped or disabled.

## Files
- `skills/sigma-doctor/scripts/host_config_scan.py`: the rule, plus one shared allow-list reader.
- `tests/test_host_config_scan.py`: R6 tests.
- `skills/sigma-doctor/references/host-config.md` (new): what R6 reports and what it does not detect.
- `skills/sigma-doctor/SKILL.md`: one-sentence link to that file (the skill is about 250 estimated tokens
  under the structural gate's 5,000, so the list does not go inline).
- `docs/threat-model.md` (TM-15), `docs/running-unattended.md`, `CHANGELOG.md`.

Not changed: `doctor.py`, `loop.py` (both relay rows generically), R1, `_RUNNERS` (R3's list, a different
meaning), `site/policy.html` (its summary stays true), the version in the three manifests
(`docs/release.md` bumps them only in a release; a feature adds its entry under `## Unreleased`).

## Reuse
- RU-1: register R6 in `RULES` and `_CHECKS`; reporting and redaction are unchanged.
- RU-2: move R1's allow-list reading into `_allow(doc)` (stripped strings only) and use it from R1 and R6.
- RU-3: stdlib `re`, one pattern applied with `fullmatch`.

## Design

```python
_BROAD = ("node", "bash", "sh", "npx", "uv", "git", "git push", "gh", "gh api")
_BROAD_ALLOW = re.compile(r"Bash\((?:python[0-9.]*\*?|%s)(?::\*| \*|\*)\)" % "|".join(_BROAD))


def _allow(doc):
    perms = doc.get("permissions")
    allow = perms.get("allow") if isinstance(perms, dict) else None
    return [a.strip() for a in (allow if isinstance(allow, list) else []) if isinstance(a, str)]


def _r6(doc, _toml, _scrub_module):
    return any(_BROAD_ALLOW.fullmatch(a) for a in _allow(doc))
```

`RULES["R6"] = ("medium", "broad-command", ...)` with the fixed fix sentence
"narrow the wildcard rules on interpreters, package runners, `git`, `git push`, `gh` or `gh api` to the
exact commands the project needs". It names the classes, never the matched text.

Decisions:
- Spellings: ` *`, `:*`, and the no-space `cmd*`. The last is included: it is one alternative in the
  pattern and unambiguous, since it allows at least everything `cmd *` allows.
- Python: `python`, `python3`, `python3.12`, `python*`, each with any of the three spellings.
- The text before the wildcard must equal a listed name exactly, so `git status:*`, `gitk *` and
  `gh pr *` are silent and `git` cannot cover for a removed `git push`.
- A wildcard is required, so exact rules are silent. A name is required, so `Bash`, `Bash(*)` and
  `Bash(:*)` stay R1 only.
- One finding per rule per file, as for every rule.
- Cost: one linear match per allow entry, no nested quantifiers, file already capped at 1,000,000 bytes.
  Not timed for R6; the existing 100-rule smoke test still applies.

## Tasks

### Task 1: the rule
1. Write the tests below in `tests/test_host_config_scan.py`, add `R6` to `_plant` (project settings,
   `Bash(git push:*)`) and to the `test_each_rule_fires_alone` parameters. The list of names is a literal
   in the test, never read from the module, so removing a name cannot remove its own case.
   - `test_r6_reports_each_broad_rule`: 13 names (`python`, `python3`, `python3.12`, `python*`, `node`,
     `bash`, `sh`, `npx`, `uv`, `git`, `git push`, `gh`, `gh api`) times 3 spellings times 3 files (project
     `settings.json`, project `settings.local.json`, user `settings.json`). Each case plants one rule and
     asserts exactly one R6, severity `medium`, on that file.
   - `test_r6_narrow_rules_are_silent`, one case per rule: `Bash(git status:*)`, `Bash(git status *)`,
     `Bash(gh pr *)`, `Bash(gh api repos/o/r *)`, `Bash(python3 -c *)`, `Bash(python3 script.py)`,
     `Bash(python3)`, `Bash(git)`, `Bash(gitk *)`, `Bash(shellcheck *)`, `Bash(nodemon:*)`,
     `Bash(git pushx *)`, `Bash(python3-config *)`, `Bash(git *) x`, `NotBash(git *)`, `Read(git *)`.
   - `test_r6_skips_non_string_entry`: allow `[5, null, "  Bash(git *)  "]` gives R6 and `not_scanned == []`.
   - `test_r6_value_is_not_echoed`: plant `Bash(python3.12 *)`; the finding has only `file, rule,
     severity, fix`, `fix` equals `RULES["R6"][2]`, and `python3.12` is in neither the result nor the lines.
2. Run `python3 -m pytest tests/test_host_config_scan.py -q`; see the R6 cases fail.
3. Implement the design above and add the R6 line to the module docstring. Run green.

### Task 2: docs
1. Add `test_r6_is_documented`: the reference file has `R6` and a `Not detected` heading, `SKILL.md`
   links `references/host-config.md`, and `docs/running-unattended.md` names `R6`. Run it red.
2. `references/host-config.md`: what R6 reports (names, three spellings, project and user settings,
   report only), then `## Not detected`:
   - a wildcard before or inside the command (`git -C *`, `git * main`, `* --version`);
   - flags or subcommands before the wildcard (`python3 -c *`, `bash -lc *`, `uv run *`, `git push origin *`);
   - other programs and runners (`npm run`, `pnpm dlx`, `uvx`, `bunx`, `pipx`, `make`, `docker exec`,
     `ssh`, `env`, `pwsh`, `zsh`, `perl`, `ruby`);
   - paths to a listed program (`/usr/bin/python3`, `.venv/bin/python`) and other spellings (`**`, extra spaces);
   - `PowerShell` and `Monitor` rules, exact rules, skill `allowed-tools`, managed settings, Cursor and
     Codex command allow-lists;
   - whether an `ask` or `deny` rule, or auto mode, already neutralises a matched rule.
   State that the rule syntax was read from the host's documentation on 2026-12-23 and not run on a host.
3. `SKILL.md`: one sentence after the `host config` rows paragraph, linking the file.
4. `docs/running-unattended.md`, under the headless bullet: `/sigma-doctor` and `loop.py start` report
   these three rules as R6; it is a report, not a block.
5. `docs/threat-model.md` TM-15: add broad interpreter, runner, git and gh wildcard grants, with a link to
   the limits.
6. `CHANGELOG.md`, `## Unreleased`: one bullet for #2504, saying the headless recipe will now be reported.
7. Run `python3 evals/skill_structure.py` (expect `structural gate: clean.`) and the doc test green.

## Controls (break one at a time, see red, restore; record the results in the goal log)
| Break | Test that must go red |
| --- | --- |
| remove each of the 9 names in `_BROAD`, one at a time | `test_r6_reports_each_broad_rule` |
| `[0-9.]*` to `[0-9]*`; then removed | same (`python3.12`; then `python3`) |
| remove `\*?` after the python class | same (`python*` spellings) |
| remove the python alternative | same |
| remove `:\*`, then ` \*`, then `\*`, from the wildcard group | same (note: with ` \*` removed, ` *` cases must fail) |
| make the wildcard group optional | narrow test (`Bash(python3)`, `Bash(git)`) |
| make the name group optional | `test_each_rule_fires_alone[R1]` |
| `fullmatch` to `match`; to `search` | narrow test (`Bash(git *) x`; `NotBash(git *)`) |
| `Bash` to `\w+` | narrow test (`Read(git *)`) |
| drop the `isinstance(a, str)` guard; drop `.strip()` | non-string test |
| interpolate the matched rule into the fix | value test |
| drop `("R6", _r6)` from `_CHECKS` | `test_each_rule_fires_alone[R6]` |
| remove each of the four documented items the doc test asserts | `test_r6_is_documented` |

## Definition of done
- `python3 -m pytest tests/test_host_config_scan.py tests/test_skill_structure.py tests/test_threat_model.py tests/test_docs.py tests/test_no_direct_gh_prose.py -q` passes with no new skips.
- The configured verify command passes (`loop.py verify`).
- Every row of the controls table was seen red.
- Acceptance: the four `Done when` boxes, as mapped below.
- Review runs `/sigma-security-review`, narrowly (repository-supplied config, no value echoed), and re-runs
  the dossier's blast-radius queries.

## Tests
- `tests/test_host_config_scan.py::test_r6_reports_each_broad_rule`
- `tests/test_host_config_scan.py::test_r6_narrow_rules_are_silent` pin: silence already holds on base; its red comes from the controls table
- `tests/test_host_config_scan.py::test_r6_skips_non_string_entry`
- `tests/test_host_config_scan.py::test_r6_value_is_not_echoed`
- `tests/test_host_config_scan.py::test_r6_is_documented`

## Test map
- AC-1: `tests/test_host_config_scan.py::test_r6_reports_each_broad_rule`
- AC-2: `tests/test_host_config_scan.py::test_r6_narrow_rules_are_silent`
- AC-3: `tests/test_host_config_scan.py::test_r6_reports_each_broad_rule`
- AC-4: `tests/test_host_config_scan.py::test_r6_is_documented`

## Risks
- Host matching behaviour comes from documentation, not from a run.
- R6 reports Sigma's own headless recipe (`docs/running-unattended.md`), so those users get a new WARN row
  and a `loop.py start` line. Intended: report only, and documented.
- `uv run *` and path forms are common and not reported; listed as not detected, not silently covered.
