# What is new in 1.0.42

This page summarises this release. The detailed entries are in the `1.0.42` section of the
[CHANGELOG](../CHANGELOG.md). Start with [Upgrading from 1.0.41](#upgrading-from-1041) if you only want to know what
changes for you.

Test selection covers more goals, safely. Sigma's own repository commits its test-to-file map, test files with no entry
in a map always run, a goal based on `main` can select tests, and a fresh clone's first goal no longer runs the whole
suite without telling you. Several fixes and clearer messages come with it.

## Test selection

- **Sigma commits its own test-to-file map.** `tools/test_deps.json` in the Sigma repository records which files each
  Sigma test reaches, so Sigma's own goals narrow their test runs with no setup; it is refreshed weekly from the
  `test-deps` artifact of Sigma's nightly CI. In your repository, affected-only reads `tools/test_deps.json` (or the
  file `verify.affected.map` names) when the repository commits a map in the same format, written by
  `python3 <installed-sigma>/tools/test_deps.py merge`. A map older than `verify.affected.map_max_age_days`
  (default 7) makes affected-only run the full suite and say why.
- **Test files with no map entry always run.** While a map is in use, every tracked `tests/**/test_*.py` that is not a
  key in it joins the selection, and verify's line says how many.
- **A goal based on `main` can select tests.** Set `verify.affected.enabled: true` and the before run of a goal based on
  `main` narrows like one based on a feature branch. Without that setting a `main` base still runs in full. Optional
  group files for a non-feature base live in `<sdlc>/affected/_base-<percent-encoded base>/`.
- **`## Test map` accepts backticked tests.** `tests/x.py::test_a` and `` `tests/x.py::test_a` `` name the same test.
- **A fresh clone's first goal is asked to start properly.** With `work.enabled` on and no work record for the goal,
  `before_run.py record` refuses and prints the `work.py start <sdlc> <goal>` command that creates the goal's worktree,
  instead of running the whole suite from the shared checkout.
- **The detected verify command skips fixture trees.** A root-level `fixtures`, `golden` or `testdata` directory, or a
  `golden` directory under a root-level directory, that holds test-named files is added as `--ignore=<tree>` when real
  tests exist elsewhere and no pytest configuration names `testpaths`, `norecursedirs` or `--ignore`.

## Fixes

- **`resource_lease.py wait` honours the `off` mode**: `SIGMA_RESOURCE_MODE=off` (or `resource.mode: off`) no longer
  holds on a busy machine.
- **`work.root` accepts only a real git worktree** of this repository at `.sdlc/work/<goal>`; anything else is refused
  with the reason and the `work.py start` command.
- **`work.py pr` names every missing branch file** (plan, research dossier, acceptance record) in one refusal.
- **A re-init leaves `.gitignore` alone** when git already ignores Sigma's directories, including through glob rules
  such as `.sdlc/*`.
- **Readiness no longer warns that `## Done when` is missing** once an acceptance record exists for the goal.
- **Clearer messages**: the test-first refusals say why a red cannot be met when the fix and the new test share a test
  file (put the new test in its own file); `/sigma-doctor` shows the worker count verify will really use; and
  `review.independent: false` is reported as reviews not proved independent.
- **Test fixes**: three lease-group tests no longer depend on the wall clock, and the dependency recorder test passes
  inside a git worktree.

## Upgrading from 1.0.41

1. **Restart sessions, and stop a running watcher** so it picks up the new code: `touch .sdlc/state/watch.stop`, then
   remove the file and start the watcher again.
2. **Affected-only reads `tools/test_deps.json`** when your repository commits one, and runs the full suite when the
   map is older than `verify.affected.map_max_age_days`.
3. **To narrow goals based on `main`**, set `verify.affected.enabled: true`. It is not set for you.
4. **If a before run refuses and prints a `work.py start` command**, run that command, then run the before run again.
