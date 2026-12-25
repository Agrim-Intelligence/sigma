# Plan — goal #2535: related tests per goal, one full verify for the set

Lane: large. Research: `.sdlc/research/2535.md`. Acceptance: `.sdlc/acceptance/2535.md` (unchanged).

## Goal
A dependency set on one feature branch runs only related tests per goal and the full `verify.command` once at
landing; where only an environment approval exists, an operator can approve the affected-only command shape.

## Trust model (what the operator approves)
- Under an environment approval, `verify.command` already runs repository code (tests, conftest). Running a
  subset of repository test files adds no new code. What is new: a second command string, and arguments chosen
  by repository content (Test map, recorded map, group files, always.txt).
- So the second approval hashes the exact template; only test paths with a metacharacter-free charset are
  appended, at the end; and the `verify.command` approval must ALSO hold (trust source `environment`).
- The approval does NOT cover which tests are picked. A subset green is weaker than a full one, is accepted
  only on a `feature/` base, and the docs must say both.

## Changes

### A1. `skills/sigma-loop/scripts/shell_policy.py`
- `TRUSTED_AFFECTED_ENV = "SIGMA_TRUSTED_AFFECTED_SHA256"`, `_AFFECTED_DOMAIN = "sigma-affected-approval/v1\n"`.
- `approval_value(identity, command, domain=_DOMAIN)`; `affected_approval_value(identity, template)`.
- Move `environment_approval`'s body into `_approval(path, commands, environ, roots, var, domain)`;
  `environment_approval` calls it with today's values (behaviour unchanged). No second copy of the clauses.
- `_names_variable` matches EITHER name (a tracked host file naming either refuses both approvals).
- `affected_refusal(path, template, environ=None, roots=()) -> str | None`: None only when the template has
  exactly one `{files}`, ends with `" {files}"`, has no CR/LF/NUL, and `_approval(... affected var/domain)` is
  `match`. Otherwise a sentence naming the variable and the state (unset, empty, malformed, mismatch, ...).
  Never the value, never the command. Total: any exception is a refusal.
- Module docstring: one paragraph for the second approval.

### A2. `skills/sigma-loop/scripts/affected_tests.py`
- `_APPENDABLE = re.compile(r"tests/(?:[A-Za-z0-9._-]+/)*test_[A-Za-z0-9._-]*\.py")`; `appendable(name)`:
  fullmatch and no `.`/`..` path segment.
- `environment_problem(template, files, approval) -> str | None`: `approval is None` or its refusal, then any
  file not `appendable` (FULL run, never silently dropped). One function, used by both callers.
- `select(..., approval=None)`: keep `git-local` as today. `trust == "environment"` and `approval` given:
  refusal -> `_full(reason)` early; after `files` is final, `environment_problem` -> `_full(reason)`.
  Any other trust, or environment with `approval=None`: today's refusal text (still contains "git-local").
- Module docstring: replace "the environment approval cannot cover the affected command".

### A3. `skills/sigma-loop/scripts/loop.py`
- `_affected_approval(root, sdlc_dir)` returns `lambda template: shell_policy.affected_refusal(root, template,
  roots=(<sdlc_dir>.resolve().parent,))`; pass it through `_affected_selection` to `select`, from both
  `verify_goal` and `before_run_proving`.
- `before_run_proving` compare path (stored file list): `trust.source` must be `git-local`, or `environment`
  with `environment_problem(...) is None`; otherwise raise as today. Existing per-file check stays.

### A4. `legacy.py` / `tests/test_legacy_compat.py`
Register the new variable beside `SIGMA_TRUSTED_VERIFY_SHA256` (read directly, no fallback spelling) and the
`sigma-affected-approval` domain prefix beside `sigma-verify-approval`.

### B. Command derivation: unchanged (left out). An explicit `verify.affected.command` covers it.

### C. `skills/sigma-doctor/scripts/doctor.py`
- Row `affected-only verify will select`, only when `verify.command` is set and `affected_tests.settings` is not
  None. Always `ok: True` (opt-in, not a readiness failure); gaps carry `level: "WARN"`. States: no usable
  command (the settings error); git-local grant -> yes for a `feature/` base; environment verify trust and
  affected approved -> yes, and landing's full verify still needs the git-local grant; environment trust but
  affected refused -> the refusal; no verify trust -> says so. Load policy/selector via `_load_loop_script`;
  a load failure yields a WARN "could not be checked", never "yes".
- `verify-approval`: after today's two lines, when the settings command passes the shape rule, print
  `SIGMA_TRUSTED_AFFECTED_SHA256=<value>` and one line: optional, covers the affected command shape, operator
  only. The command itself is still never printed.

### D. One feature branch for a set
- `define.py adopt <sdlc_dir> --unit U --issues 1,2`: for each ALREADY-FILED issue, stamp the body with
  `feature_stamp.stamp_body` (skip and report on any conflict/warning; write by appending the marker with
  `source.append_to_body`, as `deps.mark` does, and only when the body declares none), then `declare`.
  Idempotent. No new direct `gh` call site.
- `chain.py questions_of`: kind `feature_branch`, id `feature_branch:c<goal>`, options
  ["keep each goal on its own base", "one feature branch for the set"] (first = recommended). Asked only when
  `affected_tests.settings(config)` has a command, at least one wait edge joins two members, and no member
  declares a unit. Add to `chain_asks.UNGROUPED`.
- `chain.py arm`: if answered "one feature branch", before ANY write check every non-closed, non-checkpoint
  member declares unit `chain-<goal>` (current issue, `ld._unit`); else `ChainRefused` printing
  `define.py open <sdlc> --name chain-<goal> --type feature` and `define.py adopt ...`. Arm itself creates
  nothing new. `_writes` states this on the approval screen; also names `feature_land.py land chain-<goal>`.
- `skills/sigma-chain/SKILL.md`: the two commands after approval, before arm; the landing command at the end.
- `skills/sigma-orchestrate/SKILL.md` step 5/6: when waves have dependencies, no goal has a unit and affected
  selection is usable, offer it once on the go-ahead screen; on yes run open + adopt, set each row's base to
  `feature/<unit>`, and report the landing command at step 9. Not offered under `--yes`/unattended.
  Keep within the skill size limits (`tests/test_skill_structure.py`); move detail to references if needed.

### E. Docs
`docs/configuration.md` (affected section), `docs/cloud-sessions.md` (second variable, what it does not
cover, landing needs git-local), `docs/threat-model.md` (short entry), CHANGELOG `Unreleased` (the file
`tests/test_manifests.py` reads). No version bump. State the limitation plainly: `feature_land.py` runs
verify only under the git-local grant (`bounded_run.run_verify`), so in an environment-approval-only session
it refuses to land; a person with the grant (or CI) lands. Merging the feature branch by hand skips the full
verify.

## Plan-review dispositions (override anything above that conflicts)

1. Under environment trust only: run full when a selected file is excluded by an `--ignore`, `--ignore-glob` or
   `--deselect` argument of the approved `verify.command`, or when that command names positional paths and the file
   is under none of them, or when the command cannot be split. The claim "a subset adds no new code" is withdrawn;
   the threat model says so.
2. `doctor.py verify-approval` prints the affected value only with `--affected`, names where the template came from,
   and says to read it first. The documented plain gesture is unchanged.
3. `tests/test_verify_env_trust_prose.py` covers the new variable and pins the callers of the new check.
4. Both callers (verify and before-run compare) require verify trust `environment` AND the affected approval; a
   verify-domain value in the affected variable does not approve.
5. The chain question is asked only of records not yet approved.
6. An ambiguous unit declaration blocks. `adopt` skips on stamp warnings, requires a registered open unit and reads back.
7. The arm check is a printed instruction, not a refusal; it says landing needs `upkeep.enabled`, the git-local
   grant, `--merge` and consent.
8. Threat model states the residual risk: nothing forces a full verify before a hand merge to base.
9. Doctor words it "may still run full".

## Order (test first; see each new test fail before the code)
1. A1 tests in `tests/test_affected_env_approval_2535.py` -> A1, A4.
2. A2 tests -> A2. 3. A3 tests -> A3. 4. Doctor tests -> C. 5. AC-3 test, adopt and chain tests -> D.
6. Prose, E. Run only the files below plus `test_affected_tests_2321.py`, `test_verify_env*`,
   `test_upgrading_verify_trust.py`, `test_legacy_compat.py`, `test_doctor.py`, `test_chain_*.py`,
   `test_define*.py`, `test_skill_structure.py`, `test_no_direct_gh*.py`, `test_manifests.py`.

## Guards and their break controls (break one clause, see a named test go red, restore)
| # | Guard | Break |
|---|---|---|
| G1 | non-feature base refused (existing `_affected_selection` final + `state.done_refusal`) | remove each |
| G2 | environment needs approval callable | call selection allowed when `approval is None` |
| G3 | approval must `match` | accept `mismatch`; accept `unset` |
| G4 | distinct domain | use `_DOMAIN` for the affected value (verify-style hash then approves) |
| G5 | distinct variable | read TRUSTED_VERIFY_ENV for affected |
| G6 | verify trust must be `environment` | allow `trust is None` |
| G7 | exactly one `{files}` | drop the count clause |
| G8 | ends with `" {files}"` | drop the clause |
| G9 | no CR/LF/NUL | drop the clause (template `"x\n {files}"`) |
| G10 | appendable: `tests/` prefix, `test_` name, `.py`, charset, no dot segment | drop each, one test each |
| G11 | tripwire names both variables | match only the old name |
| G12 | inherited clauses (location var, veto, repository-sourced, identity) via `_approval` | one test each on the affected path |
| G13 | compare path re-checks approval and files | drop each |
| G14 | doctor never says "yes" when refused or unloadable | force yes |
| G15 | chain question: each of its three conditions; arm refuses before any write | drop each; move check after first write |
| G16 | adopt skips a conflicting body | drop the skip |
Record each break and the test that went red in the review note. No test sets an approval in the real
process environment: pass `environ=` or a subprocess env built for the test.

## Tests
- `tests/test_affected_env_approval_2535.py`
- `tests/test_feature_set_verify_2535.py`

## Test map
- AC-1: tests/test_affected_env_approval_2535.py, tests/test_affected_tests_2321.py
- AC-2: tests/test_affected_env_approval_2535.py
- AC-3: tests/test_feature_set_verify_2535.py
- AC-4: tests/test_affected_env_approval_2535.py, tests/test_feature_set_verify_2535.py

AC-3's test drives the real `verify` for two goals on a `feature/` base (evidence scope `affected`) and one
`feature_land.land(merge=True)` over `tests/test_feature_land_front.py`'s fake world, counting full-command
runs: exactly one. It does not prove a live run on GitHub.

## Done when
The four acceptance criteria; every row G1-G16 seen red; security review by a non-author finds no open
blocking issue. If it finds the environment path cannot be made safe, remove A1-A3 and ship C/D, saying so.

## Left out
Gap 2 (derivation from commands with paths or `-n`); landing under an environment approval; any measurement of
time or token savings; an end-to-end cloud or live GitHub run.
