# What is new in 1.0.41

This page summarises this release. The detailed entries are in the `1.0.41` section of the
[CHANGELOG](../CHANGELOG.md). Start with [Upgrading from 1.0.40](#upgrading-from-1040) if you only want to know what
changes for you.

Test runs are faster and narrower. Workers are sized from memory, the heaviest tests start first, a recorded
test-to-file map narrows affected-only selection, and the nightly run refreshes that map. Two opt-in settings and a set of
fixes come with it.

## Test workers

- **`-n auto` sizes workers from memory.** The suite starts `min(CPU count, available MB // 2 // per-worker MB)` workers
  (at least one). Set `SIGMA_TEST_WORKER_MB` to change the per-worker figure; the default is 2,500 MB.
  `/sigma-doctor` prints the count `-n auto` will use. `docs/cloud-sessions.md` gives the value for Sigma's cloud containers.
- **Heaviest tests start first.** The suite orders tests longest first from `tools/test_durations.json` when that file
  exists, and CI uses work stealing (`--dist worksteal`).
- **Each worker has its own fake GraphQL budget**, so one worker's refusal no longer holds another's CLI.
- **The onboarding control runs in stages**, so no single test sets a long floor.
- **CI on macOS** runs 2 workers and prints a `ci_mem_sampler:` line with its memory peak.

## Affected-only selection

- **A recorded dependency map.** Run the suite with `SIGMA_RECORD_TEST_DEPS=<path>` to record which repository files each
  test file reaches, then `python3 <installed-sigma>/tools/test_deps.py merge <path>` to write `tools/test_deps.json`. With the map present,
  affected-only adds every changed test and every test that depends on a changed path.
- **Directory edges.** A test that reads most of a large directory, or the whole tree, is recorded under that directory
  and selected for any changed or added path in it. `python3 <installed-sigma>/tools/test_deps.py convert IN OUT` upgrades an older map.
- **It fails closed.** A changed production file under `skills/`, `hooks/` or `tools/` with no recorded dependent, a map
  older than `verify.affected.map_max_age_days` (default 7), or an unreadable or missing configured map runs the full
  suite, and the output says why.
- **An always-run set.** List test paths, one per line, in `<sdlc>/affected/always.txt` and they join every
  affected-only selection.
- **Nightly refresh.** The nightly CI run uploads a fresh map as the `test-deps` artifact.

## New opt-in settings

- **`verify.scope: goal`** lets a goal's own `verify_command` replace the repository command for that goal's verify.
  The default, `repo`, is unchanged. Evidence from a narrowed run is marked as such and is not the only evidence for done
  on `main`.
- **`work.review_status: true`** puts the post-PR review's verdict on the reviewed head as a `sigma/review` commit
  status, so a ruleset can require it. It is off by default.

## Other changes

- `work.auto_merge` holds a merge while the independent review of the PR's current head is pending or not approved.
- The watch tick lifts `sdlc:blocked` from goals whose blockers have all closed.
- `/sigma-doctor` warns when the hand-off threshold is at or below the session's measured first pick.
- `loop.py claim` finds the repository from `origin`; `exposure_scan.py` writes evidence only where asked; the plan
  gate and the Stop gate no longer deny when many plans are fresh.
- Test fixes: the dependency recorder works on Python 3.10, and the reattach tests no longer fail on a temp path that
  begins `-b`.

## Upgrading from 1.0.40

1. **Restart sessions, and stop a running watcher** so it picks up the new code: `touch .sdlc/state/watch.stop`, then
   remove the file and start the watcher again.
2. **Affected-only uses the dependency map** when `tools/test_deps.json` exists, and runs the full suite when the map is
   old or unreadable.
3. **`verify.scope` and `work.review_status` are off** until you set them.
