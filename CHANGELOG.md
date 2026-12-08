# Changelog

All notable changes to Sigma are recorded here, newest first.

## Unreleased

- **The reattach tests no longer fail on a run whose temp base begins `-b` (#2420)**: six `tests/test_work.py` tests decided "was this the reattach, without `-b`?" with `"-b" not in <whole recorded line>`, and that line carries the worktree path, which starts at the run's temp base `sigma-pytest-<8 random characters>`; a base whose random part began with `b` (1 run in 37) made the whole group fail together, and two negative `not any(...)` checks passed vacuously. The check is now `_reattached(run)`, which reads the argument right after `worktree add`. Product code unchanged. Measured: the group fails on a forced base `sigma-pytest-bq` and passes on all 37 possible first characters; each clause of the helper broken alone and seen red.
- **Nightly on the drain branch: the exposure scan and the unattended-isolation registry are green again**: `tests/test_planned_proof_1764.py` built a source string containing a newline escape directly before a decorator `@`, and the scan's email rule read that pair as an address (a false positive, no allowlist entry added, scanner unchanged), so the literal is now split; `GATED_CALLERS` names the one `bounded_run` load in `loop.py` (`_known_flakes_verdict`, behind its existing gates) at its new line.
- **The skip judge no longer empties a `test*` function the node calls or one that writes a module global (#2413)**: `red_green.skip_added_judge` compared the module with other tests' bodies emptied when they never say `skip`, so a helper flipping a global that an existing `skip` gate reads, or a called `test_*` helper using `getattr(pytest, 'sk'+'ip')`, read as "not added" and the node as neutral. Those two bodies now stay in the comparison, so editing them reads as a possible added skip. Still not seen, and now listed in the docstring: state changed through a route that is neither a call by name nor a `global` (for example `sys.modules[__name__].FLAG = ...`, an alias, a callback or a fixture). Measured: `tests/test_planned_proof_1764.py`, each clause broken alone and seen red.
- **`work.review_status: true` puts the post-PR review's verdict on the reviewed head as a `sigma/review` commit status, so a ruleset can require it (#2122)**: `post_review` sets `success` on `approve`/`unblock` and `failure` on `block` and on the over-cap park, on the exact head the evidence names, over REST (`POST statuses/{sha}`, no GraphQL); `work.py pr` sets `pending` on the head it pushes (never over a verdict already on that head); and `work.py merge` sets `success` on the current head, before the gate reads the PR, when a trusted human `sigma:approve` or `sigma:unblock` is what the review gate acts on and neither the review gate nor #2049's independent-review hold stops the merge. A status post that is not confirmed is never success: `post-review` and `merge` park naming it, and re-running `post-review` retries only the status (the comment is not re-sent). `/sigma-doctor` warns when a ruleset on the base requires `sigma/review` and the setting is off. Off by default and only a real `true` turns it on. A push leaves the new head without `success` (intended); anyone with write access can set a status by hand, so this stops accidental and early merges, not a deliberate bypass (#1195). **UNMEASURED:** whether a cloud session's token may post commit statuses (no real `--land` run yet), and the ruleset's required-check behaviour against these posts.
- **`verify.scope: goal` lets a goal's own `verify_command` replace the repository command for that goal's verify (#2047)**: opt-in (default `repo` unchanged, an unknown value refused); a narrowed run's evidence says `scope: "goal"` and `state.done_refusal` refuses it off a `feature/` base like affected-only evidence, so it is never the only evidence for done on `main`. CI's non-pytest steps are not added to verify here (follow-up). Tested with a control per clause; a real long suite is unmeasured.
- **Nightly on the drain branch: the merge hold is a registered gate, `SIGMA_TEST_WORKER_MB` is a known name, the plan fallback text is back (#2409)**: `_independent_review_hold` is listed in `ENFORCEMENT_GATES` and `docs/enforcement.md` regenerated; the legacy helper lists `SIGMA_TEST_WORKER_MB` as a post-rename name read directly; `sigma-plan` names the classify fallback again (`unknown`, `unreachable` or could not run), paid for by dropping a cross-reference parenthetical no test pins.
- **The suite's temp retention, dependency recorder and one supervisor test no longer trip the nightly tier**: `tests/conftest.py` defined `pytest_configure` with base-temp logic and `pytest_runtest_protocol` (both refused by `tests/test_no_skip_hooks.py`); the per-run base temp now comes from `pytest_sessionstart`, the recorder's current file from the `pytest_runtest_logstart`/`logfinish` log hooks, and `pytest_configure` registers marker names only. A passed test's temp directory is removed in `pytest_runtest_logfinish`, after its fixtures are undone, because pytest's own removal ran while a test still had `os.open`/`os.unlink` patched and errored `tests/test_parity_resources.py` and `tests/test_upkeep_landing.py` (the doctor never wrote). `tests/test_supervise.py::test_daemon_relaunch_end_to_end_passes_scope` compared macOS's space-padded `wc -l` output to `1` in its fake script; the test is fixed, the supervisor code was right (#2411)
- **The planned-test proof names its interpreter and counts a platform skip as neutral (#1764)**: `red_green.observe` records the `interpreter` that ran the planned tests (the one `loop.py` resolved for the goal, never a bare `python3` chosen again), and a pytest node SKIPPED with a platform or missing-tool reason (`pytest.skip("... linux only")`, `skipif` on `sys.platform`, a module or CLI the host lacks) is listed in `neutral_nodes` instead of failing the proof, so a plan that names a whole file holding one such skip can earn it. A skip the goal itself added or changed (the module's AST differs from the base apart from the bodies of other tests that never mention `skip`, so fixtures, `setup_*` and decorators count, or a `conftest.py` differs; a skip in an imported helper or base class in another file, or a changed `pytest.ini`, is not seen), an unreadable base, a non-platform reason, or a run where no planned test passed stays "not passing"; with no judge the old rule holds. `sigma-plan` now says `## Tests` lists only the new tests the goal adds. Not done, left for a follow-up: a planned-only `loop.py verify` mode. Measured: the new test file for this issue drives a real pytest on Linux; no macOS host and no real `.venv` build were run.
- **`loop.py meter` reads the session heartbeat's `first_pick` when `--baseline` is absent (#2045)**: the current host session's heartbeat context block (matched on its transcript id, newest wins) supplies the baseline and the output says `derived from heartbeat first_pick`; `--baseline` still overrides, and with no matching heartbeat the output is the old `threshold=none (no baseline)`. Each clause was broken once and seen red. Not measured: a real orchestrator session.
- **`/sigma-doctor` warns when the hand-off threshold is at or below the session's measured first pick (#2044)**: one row, naming both numbers and the `handoff.after_context_tokens` line to change, for an explicit key or the derived window cap (the Codex cap on a large repository), using `loop.py`'s own threshold function. It only sees the heartbeat of the session the doctor itself runs in (matched on its session id), and is silent when the session id, heartbeat, first pick or threshold is unknown, or hand-off is off. Not measured: a real Codex session on a large repository.
- **The one-goal land test models the head its review covered (#2398)**: after #2049's merge hold, `tests/test_goal_land.py::test_one_goal_lands_over_rest_with_every_graphql_call_refused` parked because its fake PR reported a fixed head while the review it published was bound to the worktree's real head, which the hold correctly reads as an approval of an older head. The test world now reports the reviewed head (and no longer rewrites the approval comment to fit), and a control shows a head that moves after the review parks and never merges. Tests only; the hold is unchanged.
- **Affected-only uses the recorded dependency map and fails closed (#2399)**: with `tools/test_deps.json` (or `verify.affected.map`) present, `affected_tests.select` adds every changed test file and every test whose recorded dependencies include a changed path to the Test map, group and `always.txt` selection, and `describe()` says how many files came from the map. A changed production file under `skills/`, `hooks/` or `tools/` with no recorded dependent, a map older than `verify.affected.map_max_age_days` (default 7), an unreadable map, or a configured map that is missing each run the full suite with the reason (a dependent deleted from disk does not count as a dependent). With no map the selection is unchanged. Each clause was broken once and seen red. Not measured: the share of a real suite selected, any speedup.
- **The test-first judge reads `argvalues=` (#2346)**: a `pytest.mark.parametrize` whose values come by keyword is judged like the positional form (a literal is old, anything else owes a red), and a call with `*args` or `**kwargs` is not judged. Run against the unit tests only.
- **The nightly CI run refreshes the test dependency map as an artifact, and `tools/ci_shard.py` warns when its weights are old (#2400)**: each nightly shard runs pytest with `SIGMA_RECORD_TEST_DEPS` set and uploads its parts (`test-deps-part-shard<N>`, even when pytest failed); a new `test-deps-merge` job (nightly tiers only, after the shards, runs when a shard failed) downloads them, runs `tools/test_deps.py merge tools/test_deps.json` and uploads the result as the artifact `test-deps`. Nothing is committed from CI. `tools/ci_shard.py` prints a warning on stderr when the `"_generated"` date in `tools/ci_shard_weights.json` (new, 2026-11-19, the file's last refresh) is more than 14 days old or unreadable; the deal is unchanged. `tests/test_ci_tiers.py` pins each workflow clause and `tests/test_ci_shard.py` the warning, each clause broken once and seen red. Not measured: a real nightly run, the recorder's overhead on macOS; the pinned `actions/download-artifact` commit was checked against the action's v4.3.0 tag by the reviewer.
- **`SIGMA_RECORD_TEST_DEPS=<path>` records which repository files each test file really reaches (#2373)**: opt-in, and a no-op when unset. `tests/_dep_recorder.py` (installed from `tests/conftest.py`) wraps `importlib.util.spec_from_file_location`, `subprocess.Popen.__init__` (so `run`, `check_output` and `Popen`) and `open`/`io.open` (so `Path.read_text`/`read_bytes`), and notes each repository path reached, attributed to the module being collected and then the test file running; temp, outside-repo, `.git` and bytecode paths are ignored. Each xdist worker writes `<path>.part.<worker>`; `python3 tools/test_deps.py merge <path>` unions them into `{"version":1,"commit","generated","files":{test: [paths]}}`. The full-suite map is not generated here.
- **Two tests no longer depend on the machine they run on (#2391)**: `tests/test_cloud_setup_script.py` linked the "real" `rm` from `shutil.which`, which in a Claude Code cloud container is a guard shim that refuses deletions, so the script's removal of an untrusted PPA keyring did nothing and three `test_trusts_the_ppa_only_with_the_pinned_key_alone` cases failed; it now takes system tools from `/usr/bin`, `/bin`, `/usr/local/bin` first. `tests/test_claim_repo_2350.py` failed under load because it patched the process-wide `time.sleep` and counted other threads' 1 ms sleeps as retries; it (and two tests in `tests/test_goal_land.py` and `tests/test_sources.py`) now records only the sleeps of `sources.py` through a shared test helper, and it clears `GIT_DIR`, `GIT_WORK_TREE`, `GIT_COMMON_DIR` and `GIT_INDEX_FILE` so an exported checkout's `origin` cannot answer for a repository built with none. Tests only; no behaviour change.
- **The before run no longer tells you to discard a file you may have edited (#2332)**: the advice for `touched` files (and the refusal text) now says to check `git diff -- <file>` and run `git checkout -- <file>` only if you did not edit the file, names the files the run changed, and lists separately the files already modified before the run. Which files are `touched`, and how, is unchanged.
- **Before run: a verify exit code above 128 is refused with its reading, not just "did not run to completion" (#2333)**: `before_run.py` now says why. A negative code is reported as `killed by signal N`; a code from 129 up to 128+NSIG-1 is reported as `exited N, which is above 128`, naming that a shell reports a killed child as 128+N and that the runner cannot tell that from a normal `exit N` or a failure count, with what to do (rerun, make the runner exit 1 on failures, or `--cannot-run`); 126/127 keep their old text. The row records `exit_reading` (`signal`, `signal-or-exit`, `not-run`). Which codes count as unfinished is unchanged. Measured on Linux only; a negative code is covered by a faked runner result because `sh -c` turns a signal into 128+N here.
- **Affected-only list readers no longer select a path outside the repository (#2390)**: the plan's `## Test map`, the group files and `always.txt` share one check (`listed_problem`): a listed path is used only when `resolve()` keeps it inside the repository root and it is a regular file, so a `..` path that climbs out, an absolute path or a symlink pointing out is left out (counted in `omitted`, with its reason in `omitted_why`) and never selected; a Test map entry that fails it keeps that reader's existing full-suite fallback. A missing file listed twice, or in both the group and `always.txt`, now counts once. Each clause was broken once and seen red. Not measured: any speedup, Windows symlink behaviour.
- **The onboarding control runs in stages, so no single test sets a 6-minute floor (#2375)**: `tools/onboarding_control.py` states its stage list in `planned_stages()` (what `--mode`/`--variant` select, and what the flagless gesture runs together), and `tests/test_onboarding_control.py` runs one stage per subprocess and one stage per planted-regression test instead of the whole walk-through per test. Measured in the development container, serial: the longest test went from 429 s to 92 s; the file's total is unchanged. Every planted case is still run and still goes red where it did; the CI `onboarding-control` job's gestures are unchanged.
- **`-n auto` in the test suite sizes workers from a measured figure (#2359)**: `tests/conftest.py` gives `max(1, min(cpu_count, available_MB // 2 // per))` with `per` defaulting to 2500 MB (was a quarter of memory at 2000 MB, which gave one worker in a 4 CPU / 16 GB container). Measured on 8 Dec 2026: a whole-suite run at 4 workers in that container peaked at 2,456 MB for the worst worker (tree RSS) and 6,337 MB in total; half of memory means every worker can peak at once and still fit. `SIGMA_TEST_WORKER_MB` and the `PYTEST_XDIST_AUTO_NUM_WORKERS` ceiling are unchanged, and `/sigma-doctor`'s row uses the same arithmetic. Not measured: PSS, a run at the new default, any other machine.
- **`chain.py run` no longer reports a finished chain stuck when the REST list lags (#1897)**: before a cycle with an empty pick ends stuck on open members, it reads each open-looking member's own issue (one GET each, at most 8 per cycle, lowest number first) and counts one read closed as closed in that same cycle, so a chain whose last member closed moments earlier reports `done`, exit 0, not `stuck(claimed)`. A member that reads open, or fails to read, stays open. Pinned with a fake whose list lags its item read; each clause (the read, the bound, the open-set update, the closed report) was broken once and seen red. Not measured: a real repository whose list lags.
- **Affected-only: an always-run guard set (#2374)**: `<sdlc>/affected/always.txt` (one test path per line, `#` comments) lists inventory and ratchet tests that join every affected-only selection. A listed file missing on disk is reported as left out and never causes a full-suite run; the verify line says how many files came from it. Sigma only reads the file; this repository's own is not created here. Not measured: any speedup.
- **The test suite starts its heaviest tests first and CI uses work stealing (#2372)**: `tests/conftest.py` sorts collected tests longest first from `tools/test_durations.json` (tests over 1 s, written by a small generator script under `tools/` from JUnit files), keeps the original order for unrecorded tests, and changes nothing when the file is absent or unreadable; the nightly and full jobs pass `--dist worksteal` (not `loadfile`). Not measured: the wall-clock gain, and `tools/test_durations.json` is not committed yet (the artifact host is unreachable from this environment), so the order is unchanged until it is generated.
- **A test selector listed both plain and as `pin:` is refused (#2376)**: a `## Tests` plan that lists one selector as a plain bullet and again with ` pin: <reason>` (either order) is refused with the selector named, instead of the pin silently winning and the plain bullet losing its red. The same selector twice with the same form is still accepted.
- **`before_run` compare and the red-gate refusal print a notice when they restore from the goal branch (#2377)**: each restore of a missing journal or record now writes the one `sigma: restored from the goal branch` stderr line (names only, no path), as the phase start already did; silent when nothing was restored.
- **The affected-only reason no longer calls an option's value a trailing argument (#2378)**: for `pytest -k foo` the message now says `foo` is a word that is not a flag, either a path pytest would run alone or an option's value, and that it runs in full. Selection is unchanged.
- **`work.py commit` then `work.py pr` is tested without mocks (#2379)**: one test runs both against a real local bare remote and the real runner, with only an executable `gh` stand-in on PATH, and reads the pushed branch back from the remote. Not covered: a real `gh` or GitHub.
- **The evidence scrub rewrites the login in `pytest-of-<user>` temp paths (#2380)**: `/tmp/pytest-of-<login>/pytest-3/...` is saved as `/tmp/pytest-of-[user]/pytest-3/...` (and a bare `pytest-of-<login>` likewise), through the same scrub every committed evidence file and the push-time leak check already use; the placeholder is not itself a match. Prose that only mentions the pattern is left alone.
- **The supervisor's relaunch keeps the run's `--feature`/`--label` (#2042)**: `loop.py next`/`next-batch` record an accepted scope in `.sdlc/state/run-scope.json` (one file, keyed by the supervisor's run id, replaced atomically; a bare refill `next` leaves it alone), and `supervise_daemon.py` appends it to the `/sigma-loop` prompt token on each relaunch, each value shell-quoted into that one token (no shell is involved). A custom `SIGMA_CLAUDE_CMD` that does not end in a `/sigma-loop` prompt is not rewritten; the first launch is whatever the operator's command says. Not measured: a real `claude` relaunch.
- **The watch tick lifts `sdlc:blocked` from goals whose blockers have all closed (#2140)**: one more timed call after the resource step (`auto_unpark.py tick`, under `SIGMA_WATCH_CALL_TIMEOUT`), so a freed goal no longer waits for a pick or a chain cycle. It honours `discovery.auto_unpark.mode` and the REST reserve, does exactly a pick's unpark (swap to `sdlc:goal`, one audit comment, missing labels ensured) and nothing more (no `sdlc:blocking` writes, no re-arm, no rank raise), leaves the pick's interval gate alone, and a REST failure changes no label. Not measured: a real watcher on a real repository.
- **`work.auto_merge` holds a merge while the independent review of the PR's current head is pending or not approved (#2049)**: `merge()` reads the goal's review-manifest pointers and review results from `.sdlc/state` (so a relaunch holds the same way) and parks with the reason when the latest review generation for the PR's current head has no verdict yet, is a block, or when only an older head was reviewed (a push voids an earlier approval, including the force-push of `merge()`'s own BEHIND rebase, so a rebased PR needs a fresh approved review); an approve or unblock of the same head lets the merge go on. A PR with no published review generation is not held by this check. Not covered: a review that was never published as a generation; not run against a real PR.
- **A passed test's temp directory is removed, including read-only planted files (#2046)**: `tests/conftest.py` sets pytest's retention policy to `failed`, makes `tmp_path` writable again at teardown so a planted read-only directory or mode-000 file no longer defeats pytest's silent removal, removes the suite's `sigma-test-resource-*` folder at session end, and a clean run removes its whole base. A failed test's directory is kept and named in the summary; `SIGMA_TEST_KEEP_TMP=1` keeps everything. A failed or interrupted run's base is removed by a later run once it is a week old. Not measured: a full-suite run on a nearly full disk; the read-only control needs a non-root user (root ignores modes).
- **Each test run has its own base temp directory (#1868)**: the suite no longer uses the shared `pytest-of-<user>` root, so no run's numbered-directory pruning can reach another's; an explicit `--basetemp` is kept. The pruning hypothesis was not reproduced: six concurrent runs with retention 1 against the old shared root lost no directory (pytest's lock files protect a live base), so the cause of the one vanished directory is unconfirmed; what is pinned is that runs no longer share a root.
- **`/sigma-doctor` prints the test worker count `-n auto` will use (#2360)**: where `tests/conftest.py` sizes `-n auto`, one informational row gives the CPU count, the memory the conftest reads (`MemAvailable`, else physical) and the resulting worker count under `SIGMA_TEST_WORKER_MB` and `PYTEST_XDIST_AUTO_NUM_WORKERS`. The doctor copies the arithmetic and a test pins it to the conftest's answer. Not measured: a machine other than the one it ran on.
- **Affected-only accepts backticked Test map paths (#2358)**: a `## Test map` entry written as `` `tests/x.py::name` `` had its backticks read as part of the path, so the on-disk check failed and the run fell back to the full suite; surrounding backticks and spaces are now stripped before parsing and the check. A backticked path that is not on disk still falls back, with the same reason. Replayed on two real goal plans, both now select. Not measured: any speedup.
- **The plan gate and the Stop gate no longer deny when many plans are fresh (#2348)**: `hooks/plan_gate.sh` and `hooks/completion_gate.sh` checked freshness with `find ... | grep -q .` under `set -o pipefail`; with many fresh plans (any fresh clone) `grep -q` closed the pipe, `find` died of SIGPIPE (141) and every source edit was denied. `find`'s output is now captured without a pipe (`-quit` is not POSIX). The prompt classifier in `sigma_gate.sh` had the same `printf | grep -q` shape on a prompt larger than the pipe buffer and now reads it with here-strings. The new tests use 3,000 fresh plans (and a 600 KB prompt) and fail on the old lines. Not measured: a real cloud clone, macOS; the first-line `asky` here-string change has no test that fails without it (grep reads a whole line before it can match).
- **The red-gate refusal names the unrecorded test again**: a plan selector that names a whole file or class no longer folds its distinct tests into one `(N cases)` entry in `loop.py red` PARTIAL and the green refusal; only the parametrize cases of one test collapse. Four tests that the 1.0.40 follow-ups left stale (the observed record's `passed_nodes`, a CHANGELOG path example, the no-repository oracle on a checkout with a GitHub `origin`) are updated to pin the new behaviour.
- **A plan can mark a regression pin that owes no red, and `loop.py red` names plan selectors (#2349)**: a `## Tests` bullet may end ` pin: <reason>`. A pin is still run and held to green, owes no assertion red, and is named with its reason in the red classification line and in plan review's brief. The gate stays as strong for new behaviour: the reason is required, a plan of only pins is refused, a pin cannot be the new test that lets other existing tests skip their red, a pin that covers another unpinned bullet is refused, and `loop.py red` refuses a pinned test that does not pass. The PARTIAL and classification lines now show `tests/x.py::test_a (3 cases)` instead of every collected parametrize id. Not measured: a real downstream suite.
- **`loop.py claim` finds the repository from `origin` and does not retry a configuration error (#2350)**: with `discovery.github.repo` unset and `gh repo view` unable to answer, the owner and name come from a github.com `origin` URL (https, scp-like or ssh form; a credential in it is ignored and never printed). An unidentifiable repository is not retried, and the claim escalation says it was not retried instead of reporting "7 attempts over ~63s". Not measured: a real REST-only cloud session.
- **Affected-only names the real reason it ran in full (#2351)**: `python -m pytest <path> -q` now reads "has a trailing path or other argument (`<path>`) ... it runs in full" instead of "not a plain pytest run (flags only)"; the other causes (not pytest, a missing option value, several lines) each have their own text. Selection itself is unchanged.
- **`exposure_scan.py` writes evidence only where asked (#2352)**: without `--json PATH` it writes nothing, instead of `docs/launch/evidence/<mode>-<sha>.{json,md}` into the scanned checkout, which left untracked files in a goal worktree or the root checkout. With `--json` both files are written as before. Not covered: the five reports already committed there.
- **A phase start says what it restored from the goal branch (#2353)**: `phase_report.py start review` (and the other gate reads) print one stderr line naming the restored files (for example `witness.jsonl`) when a plan, journal or record came back from the branch; silent when nothing was restored. No path or value is printed.
- **`loop.py red` and the other goal-state verbs refuse a goal worktree's `.sdlc` (#2354)**: `red`, `note`, `log`, `emit`, `agent-beat` and `waive-phases` now refuse (exit 2) when the `.sdlc` is inside a linked worktree and has no `config.json` (`red` refuses a linked worktree whatever it holds), naming the main checkout's path, and `red` also refuses a directory with no `config.json`, as `verify` does. Before, `red` from a worktree printed "recorded" into a journal review never reads. `sigma-implement` says to run from the main checkout. Not measured: a real cloud container run
- **`work.py pr` refuses to push evidence older than the local journals (#2355)**: when the local red journal or before run holds rows the committed evidence copy lacks, `pr` stops before the push and names `work.py commit <sdlc> <goal>`. A copy holding more than the local journal, or no local journal, does not refuse. Not measured: a real cloud relaunch
- **Tests run the SessionStart hook on a closed stdin (#2043)**: The upkeep-session test passed no `stdin` to the hook, which waits up to 2 s on an open pipe; it now passes `stdin=DEVNULL` (that test file, run with `-s` and an open stdin pipe: 17.75 s to 4.37 s), and a new guard test fails any test that runs the hook without `stdin` or `input`. The hook is unchanged. Not measured: whether Claude Code closes the hook's stdin in a live session.
- **Fixture repositories start with git background maintenance off (#1765)**: the test conftest sets `maintenance.auto=false` and `gc.auto=0` for the whole test process through `GIT_CONFIG_COUNT`/`KEY_n`/`VALUE_n` (helper `git_maintenance_support`), so a fixture's `git commit` cannot start maintenance whose lock races a tree snapshot; a new test checks a fresh repository reports both. Not covered: a child started with an explicit `env=` that drops the variables. The flake rate before and after is not measured.
- **On Sundays the weekly full run no longer cancels the nightly run (#2361)**: the CI concurrency group now includes `github.event.schedule`, so the `17 5 * * *` and `47 5 * * 0` runs are in different groups, while two runs of the same schedule still cancel each other. `tests/test_ci_tiers.py` resolves the group for both crons and fails when they match. Not measured: a real Sunday run.

## 1.0.40 — 2026-12-05 — no local paths in saved evidence, a missing plan refuses review, red only for added tests

Fixes on top of 1.0.39. Saved goal evidence is scrubbed of machine-local paths. Review refuses to start when a plan that existed is missing. A red is owed by tests the goal added. Affected-only derives from more pytest commands and says why it ran in full. Clearer commands and messages, and `work.py commit -m` is honoured.

Not measured: any speedup from affected-only runs; a real container restart. Known gap: parametrised cases fed through `argvalues=` from outside the test file may not owe a red.

- **Saved goal evidence carries no machine-local path (#2341)**: `work.py commit` now passes every file it copies into `.sdlc/evidence/goals/<goal>/` (phase log, red journal, before run, plan) through the same scrub as plans and research, so a home directory, this checkout's root or the goal worktree's root is never committed. A reviewed plan that holds one is not copied (rewriting would void its review) and the commit says so. The before run compares recorded and declared verify commands after the same scrub, so a restored copy is still accepted; two commands that differ only in such a path now count as the same. Not measured: a real cloud relaunch

- **A goal's plan can no longer go missing without review noticing, and only tests the goal added owe a red (#2333)**: the plan now travels with the other goal evidence, and `phase_report.py start review` refuses when the plan is absent but the phase record, red journal, evidence manifest or tracked files on the goal branch show the goal had one (a goal that never had a plan is not held up). A planned node owes an assertion red only if it did not exist on the base, judged from the base's file text; a parametrised id, class member, imported or decorated name, or an unreadable base is not judged and owes red, and `loop.py red` no longer calls an existing file "new". Not measured: a real cloud relaunch

- **The gate fixes above fail closed where review found they did not (#2333, #2341)**: a planned test is held to green only when the file's test-defining structure (its syntax tree without test function bodies) is unchanged; for a named top-level test, newly added plain imports and unmarked or `pytest.mark`-only functions are also allowed, anything else owes a red; in a test file whose text is unchanged, class, `pytest.mark` and literal-parametrised nodes stay green only. Paths after `file://` and editor URLs, colour codes, `-F` and `-isystem` are scrubbed too. JSON evidence is scrubbed in its decoded strings, and paths after `\n`, `:` or `-I` are caught. `work.py commit` and `work.py pr` refuse an evidence copy that still holds a local path or cannot be checked. A goal branch git cannot read refuses instead of reading as absent. A plan restored scrubbed no longer reads as changed since the before run. Not measured: a real cloud relaunch

- **Affected-only derives a selection command from common pytest options, and the planning skill says to write the `## Test map` (#2336)**: `-p <plugin>` and `-n <auto|logical|N>` (and the `{workers}` placeholder) now derive; any other separate flag value, a missing value or a trailing path still runs the full command. The trust rule is unchanged (still only the git-local grant). The plan skill's text was trimmed elsewhere (two clauses in the inspection and task paragraphs) to stay under the plan phase ceiling; no ceiling was raised. Not measured: any speedup, or a run on a real downstream suite.
- **The before run says why it ran the full suite (#2337)**: `before_run.py record` prints `BEFORE-RUN ran the full verify command, not a selection: <reason>` and stores `selection_reason` in the row, for a goal off a feature base, with affected-only off, or where the selector fell back (no Test map and so on). Rows written before this change have no reason.
- **The implement refusal prints a before_run command that runs as printed (#2338)**: it names the script's absolute path, quoted, instead of an unresolved `${CLAUDE_SKILL_DIR}`. Run through a shell from the project root in the test; not tried on a host that moves the skill directory afterwards.
- **A one-sentence Done when is refused with the next command (#2339)**: `acceptance.py record` names the exact `acceptance.py record <sdlc> <goal> --draft draft.md` command, says a drafted record is marked drafted, and invents no criterion; the operator still writes the draft file.
- **`work.py commit -m` uses the message (#2340)**: `-m` is accepted as `--message`; either with no text, or both with different text, is refused with exit 2 and nothing is committed (`-m ""` is now refused instead of using the default message).

## 1.0.39 — 2026-12-04 — proof before building, affected-only tests by default, goal evidence that survives a relaunch

Your project's verify command now runs on the unchanged code and is recorded before implementation starts. Affected-only verify is on by default on a feature branch. Goal evidence is saved on the goal branch.

Before you upgrade: each goal runs one extra verify before implementation; a repository with a declared verify command and no trust grant is refused at implement. Not measured: any speedup from affected-only runs; a real cloud relaunch; the finished-epic sweep with `--apply` on a real repository. The full test suite was not rerun after the last fixes.

<!-- release-notes:end -->

- **Affected-only verify on a feature branch is on by default (#2321)**: only `verify.affected.enabled: false` turns it off. With no `verify.affected.command`, one is derived only from a `pytest` or `python -m pytest` `verify.command` with self-contained flags; anything else runs the full command and says why. No trust is widened: a selection still needs the git-local grant, so **cloud runs with only the environment approval still run in full**. The full command still runs when the feature lands, and **the speedup is unmeasured**. The before run selects the same way, and `before_run.py compare` now re-runs a full before run in full instead of picking a new selection. See docs/upgrading.md. What it runs: on a goal based on `feature/<unit>`, only the plan's `## Test map` files plus the unit's per-goal group, printing what it selected, what it left out and the time; the evidence carries `scope: "affected"`, which `state.done_refusal` refuses off a feature base. The selection is the declared map, not computed from imports.
- **The "before" run is recorded before implement starts (#2320)**: with `gates.phase_record` and `action_log.enabled` on, `phase_report.py start … implement` now refuses until `before_run.py record <sdlc> <goal>` has run the project's verify command on the unchanged code, and prints that command. It runs what `loop.py verify` runs (the declared command or the `verify.affected` selection), under the same trust (git-local grant, or the operator's environment approval of exactly those commands: **the approval now also covers this run; no new approval and no other command**), resource guard and timeout, and records base commit, exit status and readable failing ids; a red run is a valid baseline. A run is rejected when, before it starts, anything but `.sdlc/`, `.gitignore`, documentation or newly added test files differs from the base; files the run itself rewrites are listed in the record as `touched` (**with work off the base is HEAD, so a run taken after a change was committed is accepted**; an earlier goal's uncommitted work refuses the run until committed). Typed reasons: `no-git`, `no-verify-command`, `run-failed` (only when the run did not finish). `before_run.py compare` re-runs it and exits 1 on a new failure, 3 when it cannot tell; it is not a gate. `work.py commit` carries the record on the goal branch beside the red journal; a goal whose implement already started (local log or the goal branch's digest-checked phase log) is not asked again. **Behaviour change**: a repository with the gate on pays one more full verify per goal before implement, and a repository that declares a verify command but holds no trust grant is now refused at implement start (see docs/upgrading.md). Limits: unlike verify it does not rebase a stale worktree first, keeps no `wait-call` receipt, and has no timeout when the resource guard is off; `phase_report.py end … implement` without a start is not checked; nothing was run against a real cloud relaunch

- **The test-first gate holds only files the goal added to an assertion red (#2313)**: `work.py pr`, `loop.py red` and the review-start check now require a recorded assertion red only for planned nodes in test files the goal added (committed since the merge base, staged or untracked); nodes in existing files are held to the green verify, and `loop.py red` and the refusal print which files fall on which side. If the diff cannot be read, or no planned file is new, every planned node still owes a red as before. A goal with no red journal at all now refuses with `red_record_lost` (naming why restore found nothing, and warning against recreating reds by editing production code) instead of listing every node. Tests added to a file that already existed are not held to red, and the plan cannot yet mark a node test-first by hand; neither the `loop.py red` output nor the review-start wiring has a test of its own, and nothing ran against a real downstream project's plan


- **A verify that ignores the worker grant no longer poisons the cost ring or holds later verifies forever (#2297)**: the verify meter now records how many sizeable processes ran at once, so a script that starts more workers than were granted is recorded per worker rather than as one worker, and the run prints and logs `WORKER-GRANT-IGNORED` naming the command; a verify held longer than `hold_alert_minutes` (default 10) on a learned cost the machine can never satisfy (cost plus reserve above the share cap) falls back once to the cold estimate, whose run starts teaching the ring (a ring that is mostly poisoned values stays high until it turns over, so `reset --kind verify` is the faster lever); the whole-run cap on workers now allows twice the worker count of each recorded run, so a machine that learned from one-worker runs grows back to parallel (a ring written before this change keeps the old cap); `resource_lease.py reset --kind verify` drops the verify rings; the `RESOURCE-HOLD` reason now names the reserve; `/sigma-doctor` flags a verify command that neither carries `{workers}` nor names `SIGMA_VERIFY_WORKERS` (itself or in the script it runs). Measured on a faked 16 GiB machine only; the real 8 GB laptop is unmeasured. The 20% default reserve is unchanged: lowering it needs a measurement, so it is left to a follow-up. Nothing is paused or signalled that the guard did not start.
- **Goal evidence now survives a container relaunch (#2294)**: `work.py commit` copies the goal's red (witness) journal and phase record into `.sdlc/evidence/goals/<goal>/` with a sha256 `MANIFEST.json`, so the goal branch carries them; the review-start red check, the phase-record gate (which `work.py merge` runs) and the `work.py pr` red check restore a file from the goal branch only when the local file is absent or empty, after verifying every digest, and never overwrite a local record. A missing copy, a mismatched digest or an `.sdlc` inside a linked worktree (reason `worktree_sdlc`) restores or writes nothing, so a gate refuses exactly as before. If a repository git-ignores `.sdlc/evidence/`, commit says `NOT DURABLE`. Not done here: a file that already holds even one local row is not restored (no line merge); the `phase_gate.refusal`, `red_green.refusal` and `work.commit` call sites have no test of their own; the acceptance append-only guard (clauses B and T) already runs inside `work.py commit`; its deadlock variant was not reproduced. Run only against local git repos in tests, not a real cloud relaunch; per-goal directories are not pruned (`git rm -r .sdlc/evidence/goals/<goal>`)

- **One design-principles canon, wired into the phases that own each part**: `skills/sigma-plan/references/design-principles.md` holds P1–P11 (SOLID, coupling and cohesion, Law of Demeter and tell-don't-ask, composition over inheritance, DRY in both directions with its decision test, KISS, YAGNI, deep modules), each with its rule, intent, common misreading, violation, fix and review signal, a table of where each is cheapest to get right and where the author is blind to it, the legacy-zone and precision rules, and an *Appending a block* section so later blocks add P12 onward without restructuring; `design-principles-sources.md` lists the works. Each phase carries one checklist line of principle IDs and a link, no principle text: Goal in `sigma-brainstorm` and `sigma-goal-design` (the skills that write the goal and design; `sigma-goal` only sequences the phases), `sigma-research` §3, `sigma-plan` §2, `sigma-plan-review` §3, `sigma-implement` ("Write it in shape"), `sigma-review` axes 2 and 6 and its never-report list, `sigma-retro` §1. `axes.md` axis 6 gains the DRY caveat and the principle-level findings, axis 2 names ask-then-act as check-then-act, and the "Absorbs …" source attributions moved to `axes-sources.md`. `tests/test_design_principles_canon.py` (10 tests) pins the P1–P11 headings, the examples, every phase's link and ID checklist, the sources and the axes additions; each was run red by breaking it alone. No phase budget ceiling rose: the additions were paid for by cuts in the same files (measured words / approximate tokens after: research 1912 / 3007, plan 740 / 1246, plan-review 2181 / 3658, implement 1891 / 3069, review 3837 / 6231 pre-PR and 3873 / 6309 post-PR, retro 2445 / 3917), and the plan ceiling was lowered to 745 / 1250 to stay within five percent of its measurement. Whether agents now apply the principles better is unmeasured; the tests check structure, not attention

- **The epic sweep: open epics whose sub-issues are all closed are checked against their done-when, then closed or flagged** (#2274): `epic_sweep.py` takes an epic (label `epic` or one in `epics.labels`) only when it has at least one sub-issue and all are closed, and skips one with an open child or child epic or the `sigma:keep-open` marker or label. Every `#N` the body names is read (one still open, including one re-parented elsewhere, or unreadable is a gap), and a done-when judge using the `review.independent` mechanism sees the body, each child and how it closed. `epics.auto_close` is `off`, `flag` (comment only) or `close` (closes as `completed` and files one follow-up per untracked gap, parented to the epic); an unknown value reads as `off`, and nothing runs unless it is `flag` or `close`. One gap comment per changed gap set; a reopened or already sweep-closed epic is never closed; the epic's parent and `Originates from Story #N` are not gaps; `#12/#13` reads as two references; state markers count only from the loop's own account. `epic_sweep.py sweep` is a dry run unless `--apply`, there is a `brief` verb, and the run from `loop.py next` and `next-batch` is time-bounded, starts no reviewer and files nothing. Not verified: no `--apply` run against a real repository, no real reviewer run on an epic, cost at scale.

## 1.0.38 — 2026-11-28 — reuse, test design and security decided before the plan is fixed

Research now records what the goal can reuse, how it will be tested and what its risk is, and Plan must cite those decisions; goals already in flight are warned and pass.

- **Release 1.0.38**: the three plugin manifests, the README and upgrading links, the releases page and the new `docs/whats-new-1.0.38.md` move from 1.0.37 to 1.0.38; the release adds no new config key and nothing has to be done to upgrade (#2291)

- **One docs page now covers Reuse, Test design and the Test map**: `docs/reuse-and-test-design.md` describes what Research and Plan write, the graph-or-plain-search rule with its eight reasons, the six `reuse.py` commands with their pasted usage text, where the plan check is enforced, the legacy rule, and what the checks do not guarantee; it is linked from `docs/features.md` and `docs/running-the-loop.md`, and `tests/test_reuse_docs.py` checks the links, that every command the page names exists, and that the limits section keeps its required statements (#2290)

- **The Research skill now directs the agent to run `reuse.py brief`**: one line added under `## Output` in `skills/sigma-research/SKILL.md` (`**Reuse, test design:** run `python3 "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/reuse.py" brief .sdlc "<goal>"` and write what it prints.`), paid for by two cuts in the same file (the `Store the queries verbatim` constraint, which section 2 already says, and `for tidiness` in the `Exhaustive over neat` bullet); `test_research_directs_the_agent_to_the_reuse_brief` pins the line and runs its command with `${CLAUDE_SKILL_DIR}` substituted. The research phase budget measures 1939 words / 3011 approximate tokens against ceilings 1958 / 3012 (1945 / 3008 before), clean, no ceiling raised (#2288)

- **`reuse.py brief` prints the Research and Plan instructions and skeletons**: `reuse.py brief <sdlc_dir> <goal> [plan]` prints text only (it writes nothing) for the research dossier (the `**Risk**:` rule, the exact `**Source:**` and `**Searched at:**` lines, the graph delta files, a decision ladder generated from `DECISIONS`, the `## Reuse` and `## Test design` skeletons, the in-flight lines and the `check-research --at-research` command) or, with `plan`, the plan `## Reuse` and `## Test map` skeletons filled with the research row ids and criterion ids; the text is identical for identical inputs, holds no absolute path of its own and is cut to 12,000 characters (delta list first, then criterion rows, then in-flight lines, each with a count line), covered by 17 tests; the 120-second cost ceiling inherited from `inflight` is unmeasured and in-flight lines quoted from other branches can hold a path (#2285)

- **The Review skill now classifies a `reuse.py rerun` hit new since Research that the diff duplicates as a Concern**: one sentence appended to the blast-radius paragraph of `skills/sigma-review/SKILL.md`, pinned by `test_review_classifies_a_duplicate_new_since_research_as_a_concern`; a Concern, not a Bug, because the author can fix it by calling the merged helper and Review reserves blocking for findings with a failing case. Both review phase budgets stay clean at the measured counts (3853 words / 6217 tokens pre-PR, 3889 / 6295 post-PR), no ceiling raised (#2287)
- **The Plan skill no longer says `check-tests` exit 2 is only about `## Tests`**: `skills/sigma-plan/SKILL.md` now reads `exit 2 fails Plan; fix what it names.`, because the check also runs the plan input check and its stderr names whichever section failed; `tests/test_land_no_tests_2116.py` pins the wording and its absence of the old `## Tests`-only tail. Prose only, no gate behaviour changed (#2289)

- **`red_green.py check-tests` and `work.py record-plan-review` now run the plan input check**: `check-tests` runs `reuse.check_plan` after the `## Tests` check on every run and exits 2 with its errors on stderr (a legacy goal's warning goes to stderr, stdout stays the one success line, now `## Tests and plan inputs in <plan> are usable by `work.py pr``); `record-plan-review` refuses an approving verdict and writes nothing when the reviewed plan copy fails the check and `verify.enforce` is on; a crash in the check is a refusal message, never a pass. Legacy goals are unchanged, and the check is listed in `docs/enforcement.md`. Gate cost and a run in a real goal worktree were not measured (#2286)

- **The review brief now prints the `reuse.py rerun` command when the goal's research dossier is in the new Reuse format**: plan review gets `reuse.py rerun .sdlc <goal>` and the FIX-FIRST rule for a contradicted `new` decision; code review and pull request review get the same command with `--new-since-research`; a legacy or absent dossier, or any other review kind, leaves the brief byte-identical, and the builder only names the command, it never runs it (#2284)

- **`reuse.py inflight <sdlc_dir> <goal> [--remote N] [--base R]` searches other goals' unmerged branches for the goal's recorded research queries, and `check-research --at-research` now prints its result**: it greps only the files each remote `sdlc/*` branch changed since its merge base (newest 50 branches, never the goal's own, nothing under `.sdlc/`) for the dossier's queries and prints `INFLIGHT <branch> Q<i> <file>:<line>: <text>`, lists the `extend`, `dependency-new` and `new` rows of those branches' research and plan `## Reuse` tables as `DECLARED <branch> <id> <decision>: <capability>`, and always ends with `searched <k> of <n> goal branch(es)` and how long ago the remote refs were fetched. It never fetches or writes, stops after 120 seconds, and exits 0 for every informational case; with no other goal branch it prints one line. `check-research --at-research` prints `In-flight work:` and those lines on stdout after its own output without changing its exit code, so that gesture can now take up to about 120 seconds where it was near-instant; the cost at the 50-branch cap is a stated ceiling, not a measurement (#2283)

- **`reuse.py check-plan <sdlc_dir> <goal>` checks a plan's `## Reuse` citations and its `## Test map`**: it first reports every error `check-research` reports for the goal's dossier, then requires a `## Reuse` section with one `- RU-<n>: <text>` bullet for every research row id (an optional table is judged by the dossier's row rules and may not reuse a research id) and a `## Test map` section with exactly one `- AC-<n>: <value>` bullet for every acceptance criterion id, each value tests the plan's `## Tests` covers (an exact entry, or a file entry followed by `::`; a runner bullet only exactly) or `UNTESTABLE: <why>`; `NONE` is refused, and a docs-only plan may map `none: <reason>`. A goal with no dossier or a legacy one is a warning and exit 0; with no acceptance record it refuses when `verify.enforce` is on and warns and skips the map when it is off. `check_plan(sdlc_dir, goal, plan=None)` returns `(errors, warnings)`. Nothing calls it from a gate yet. (#2282)

- **`reuse.py source <sdlc_dir>` says whether the reuse search uses the knowledge graph or `git grep`, and `check-research` checks the dossier's `**Source:**` line**: `source` prints one JSON line (`mode`, `graph_commit`, `reason`, `delta_files`); the graph is used only when `kg.py freshness` (run as a subprocess) says it is enabled, built, holds code, stamped with a build commit that is an ancestor of HEAD and at most 500 files behind (a judgement, not a measurement), and then the files changed since the build are listed so a stale graph cannot hide new code; anything else, including a helper that fails, times out or prints garbage, gives grep with the reason. `check-research` refuses a new-format dossier whose `**Source:**` is not `graph@<7 to 64 hex>` or `grep` with an optional `(<why>)` on every run, and with `--at-research` also requires a `graph@<commit>` to be an ancestor of the searched-at commit (never HEAD) and the line to agree with the live mode. Cost: one extra Python subprocess per `--at-research` check (graph path not timed against a built graph) (#2280)

- **`reuse.py rerun <sdlc_dir> <goal> [--ref R] [--new-since-research] [--base B]` re-runs a goal's recorded research queries at a commit and can show only the hits new since Research ran**: each query runs as an argument list through `git grep` (never a shell, `--literal-pathspecs`, `-z`), every ref is resolved to a commit id behind `--end-of-options` first and a ref that does not resolve is refused in one line, and with no `--ref` the tip of the remote-tracking base ref is searched, never HEAD. `--new-since-research` compares the base tip with the dossier's `**Searched at:**` commit by file and text, never by line number, and names both commits and how long ago the remote refs were fetched. Each query is capped at 30 seconds and the run at 120 seconds (the remaining time bounds a running query too); 200 hits per query, 1,000 output lines and 8 MiB read per `git grep` are judgement caps, not measured. It never fetches, reads HEAD, or writes, and exits 0 for every informational case, 2 only for usage (#2281)

- **`reuse.py check-research` also checks the research dossier's `**Risk**:` line and its `## Test design` table**: a new-format dossier needs `**Risk**:` above its first `## ` heading with values from none, sensitive, contract, migration (none alone), and one `| Criterion | Behaviour | Failure path | Hostile input | Helpers |` row per acceptance criterion id, with a behaviour, a failure path that is a case or `none:` and three words or more, and, under sensitive, at least one Hostile input that is a case. With no acceptance record it refuses when `verify.enforce` is on and warns otherwise. Legacy dossiers are still only warned about. The success line now reads `## Reuse and ## Test design for goal <goal> are well formed (<n> rows, <m> queries, <k> criteria)` (#2279)

- **`reuse.py check-research <sdlc_dir> <goal> [--at-research]` checks the `## Reuse` section of a goal's research dossier**: the `**Searched at:**` commit (40 or 64 lowercase hexadecimal characters, passed to `git rev-parse` only then and only after `--end-of-options`; missing from this machine is a warning, or an error with `--at-research`), 1 to 25 recorded queries with safe paths, and the RU table, whose six decisions each have an evidence rule. A dossier with no section, or a bare `## Reuse` heading without a `**Source:**` or `**Searched at:**` line, is legacy and only warned about. Evidence over 4,096 characters is no file; the command line prints the first 50 errors and a count of the rest. Reads files, writes none (#2278)

- **`kg.py freshness <sdlc_dir> [repo_root]` reports the commit the knowledge graph was built from and how far HEAD has moved since**: one JSON line with `enabled`, `built`, `holds_code`, `built_at_commit`, `ancestor`, `commits_behind` and `changed_files`, exit 0, every unknown as null. It reads only the last 64 KiB of `graph.json` for the commit and the first 1 MiB for a code node, never the whole file; the commit reaches git only when it is 40 or 64 hex characters and only after `--end-of-options` (#2277)

- The nightly CI job runs as 3 shards with the 300 s per-test limit (#2272): unsharded it took 108 minutes and was cancelled at its 120-minute limit the day before. `tools/ci_shard.py` takes `--ignore=PATH` so the heavy files are dropped before the deal. `docs/platform-support.md` now says the sharded full suite runs weekly (Sundays), not nightly.

## 1.0.37 — 2026-11-19 — the full CI tier passes, host pages say plainly that Sigma works with all four hosts, and docs match the code

- The full CI tier is green on main: three doc tests pinned sentences the host-page rewrite had moved (the Codex model resolver line, the coverage figure, one site word), and the 20-run readiness drill test gets a 900 s limit because it takes 220-286 s and the 300 s default killed its worker on slower runners.
- The six shared-paths tests quarantined by #2255 run again (#2267): four new `.sdlc` writers (`loop.py::_record_awaiting_merge`, `work.py::checkpoint`, `release_dependents.py::write_state`, `setup_wizard.py::_wizard_status`) are vetted in `tests/fixtures/predecessor_written_paths.json`; each only calls writers already vetted or writes a file the predecessor never writes. The quarantine list is empty.
- The full CI tier finishes and names its failures (#2255): the whole suite runs as 6 shards per leg (`tools/ci_shard.py`, weights in `tools/ci_shard_weights.json`), every test has a 300 s limit that fails a hang by name (`pytest-timeout`), a summary step lists failed tests even on cancel, a JUnit artifact is kept, and known reds are listed once in `tests/quarantine.txt`.
- **Host pages state support plainly (#2265).** The site, README and the `/sigma-init --antigravity` message say Sigma works with Claude Code, Codex, Cursor and Antigravity, with the install and init flag for each, and no longer show run evidence; `docs/platform-support.md` stays the engineering record.
- **Docs and template mismatches fixed (#2259).** `/sigma-setup` no longer documented as turning the ledger on (GitHub mode asks `--ledger yes|no`, `--yes` writes `false`); the config template now puts `chain.max_members` and `gh_quota.rest_reserve_percent` at the top level where the code reads them; managed settings lock a review level, not a branch; the decision store path, `project.enabled`, `archive_done`, priority-source notes, the `config.json` commit advice, the GitHub-only unpark note and the site update page's stop files now match the code.
- The nightly `onboarding-control` job passes again: its fake `origin` is now a bare repository whose path ends in the configured `acme/onboarding-demo`, so the `work.py pr` repository check no longer refuses the control's own github legs (#2260).

## 1.0.36 — 2026-11-18 — a Cursor plugin package, the real public repository name in the install commands, and a larger public docs site

- The README, the issue template, the onboarding docs and the launch definition name the public repository `Agrim-Intelligence/sigma` instead of `Agrim-Intelligence/sigmaloop`, which does not exist, and a test holds every README repository URL to `public_repo` (#2248).
- **A Cursor plugin package, `.cursor-plugin/` (plugin.json, marketplace.json, an empty hooks file, manifest tests) (#2237).** Contributed by a teammate. Its version is pinned equal to the Claude manifest. Not measured: the package was never installed or run in Cursor by this release.
- **The public docs site grew: a one-host-at-a-time Get started, an "On this page" list on every page, and ten new pages (#2244).** Your first goal; Upgrading and uninstalling; Troubleshooting and FAQ; All settings; Parallel and scheduled runs; The project board; Dependencies and chains; Org policy and security; Autonomy and the rulebook; Quality and design aids; the team and units pages are expanded. Cursor and Antigravity facts follow what was measured on 18 Nov 2026: Cursor setup, doctor and one real goal to a merged PR; Antigravity plugin install from the public URL (46 skills, 4 hook groups converted) and `/sigma-init --antigravity` inside `agy`. Not measured: an Antigravity goal, hooks firing, a headless run or the reviewer; the commands on the new pages were not run live.
- **`/sigma-init --antigravity` no longer calls Antigravity experimental, and the research and plan skill text is back under its size ceilings (#2252).**
- **Known: the on-demand full CI tier is cancelled at its 90-minute limit on every leg (#2255), so the whole suite has not passed in CI for this release.** Only the smoke tier and the required checks ran.

## 1.0.35 — 2026-11-18 — an opt-in merge when branch protection is unreadable, absolute local paths kept out of goal PRs, a subagent-transcript lookup fix, and the public docs site source

- **Public docs site source: a static `site/` with a black-and-white design, shared nav and a phone menu, landing, Get started, Hosts, orchestrate and cloud-sessions pages, a Pages workflow and site checks (#2244).** One stylesheet, no external assets. The site is live at the repository's GitHub Pages address (23 pages answered 200 when checked; it was not rendered in a real browser by this release's author). Site wording was also trimmed in #2253.
- **A subagent transcript is found under every Claude project slug that holds the session (#2238).** This matters for Claude Code cloud sessions, where the session's files can sit under more than one project slug; `phase_report.py` now looks in each instead of one. Contributed in PR #2238. Not measured: a real cloud session.
- **Absolute home-directory paths are kept out of a goal's plan, research and acceptance files at every Sigma choke point (#2243).** `work.py commit` rewrites them to repo-relative or `[path]` (refusing on the acceptance record or a reviewed plan); `work.py pr`, `work.py checkpoint` and the three pushes of `work.py rebase` refuse when the branch's committed artifacts hold one; the plan's durable copy on the issue is scrubbed first. Stops new leaks only. Not covered: a raw `git commit` followed by a push outside Sigma, published history, a path with a space (ends at the space), `.slices.json`; no live loop run after the change, Windows paths by fixture only. The on-demand full run found and fixed the phase-context budget regression from this change before release (#2252).
- **`work.protection_unreadable: "allow"` lets `auto_merge: "always"` merge when every protection read is refused with HTTP 403 and the branch's own `protected` flag reads false (#2242).** Opt-in, default `"hold"` (unchanged); never under `"protected"`; a timeout, 5xx, rate limit, 404 or malformed answer still holds; `/sigma-doctor` shows a row while it is on. The read shape was measured by hand on a free-plan private repository; a real merge through the new path is not measured.
- **A Cursor plugin package ships (`.cursor-plugin/`).** `plugin.json` exposes Sigma's skills under the `sigmaloop` id and points `hooks` at an empty Cursor hooks file, so Cursor never parses the Claude Code `hooks/hooks.json`; `marketplace.json` lists the plugin from the root. `tests/test_cursor_plugin_manifest.py` pins both to the keys Cursor's published schemas accept and to the Claude Code manifest's id, version, licence and description; each clause was broken once and seen red.
  - **Not measured.** The package has not been installed or run in Cursor (desktop or CLI); the README's Cursor install steps are unchanged until it has.

## 1.0.34 — 2026-11-18 — `/sigma-init --antigravity` writes the managed AGENTS.md block, and the Cursor hooks wording is corrected

- **`/sigma-init --antigravity` writes the managed `AGENTS.md` block, and the Cursor hooks wording is corrected (#2239).** Opt-in, skip-if-exists, the same block `--codex` writes, no config change, no `.agents/skills` link or copy. Cursor documents a hooks system; Sigma uses none and no hook is load-bearing. Never run in Antigravity or Cursor; hooks, MCP, workflows, headless `agy` and subagents there are unmeasured.

## 1.0.33 — 2026-11-15 — acceptance criteria are append-only, closing a goal releases its dependents, and follow-ups join their goal as slices

- **Follow-ups join their goal as slices by default; a separate goal is filed only for another feature or past the slice limit (#2224, #2228).** `followups.mode` now defaults to `in-goal`; only the exact value `file` opts out, and an unknown or mistyped value reads `in-goal` with one stderr line naming it. Found work that belongs to the goal's own feature is added to its plan with `work.py add-slice`, which appends the slice's criteria through `acceptance.py extend`, in the open and never by editing existing ones. `handoff.py track` files a separate goal only for `different-feature` or `slice-cap` (`followups.max_added_slices`, default 10), and records which. A `--kind child` filing is exempt only when the parent has a code-recorded decomposition decision; no flag, environment variable or config key bypasses it. `prerequisite`, `cleanup` and `--blocks yes` stay routed. The decompose prose that told an agent to set `followups.mode: file` repo-wide is removed. #2228 fixes two `tests/test_resource_lease.py` tests that failed on a clean main in some containers (a fake pid beside a real `pid_start`).
  - **Upgrade effects.** A project that relied on the old default (a new goal per follow-up) now gets slices; set `followups.mode: file` to keep the old behaviour.
  - **Not measured.** The GitHub comment `extend` posts for a GitHub goal was never exercised against a real issue; no real decompose has run through the exemption; the slice and child caps are machine-local; the decompose exemption's GitHub-text legs are forgeable by an agent holding `gh`. Six tests that fail at base by a non-assertion (`DID NOT RAISE`, `JSONDecodeError`) took the `--no-tests` exception. #2228's passing in a second container was not shown.

- **A closed goal's dependents are released by code, not by the next full sweep (#2223).** New `release_dependents.py <sdlc> <goal>... [--all] [--apply] [--cap N]` (dry run unless `--apply`): for each closed goal it finds the open `sdlc:blocked` goals that name it, re-runs the sweep's own decision code, and removes only `sdlc:blocked` from those whose every dependency is closed. It never adds a label, never touches `sdlc:in-progress`, never resumes an `sdlc:parked` goal, honours `sigma:keep-parked`, reads comments through the strict reader, and any failed read releases nothing for that goal; it also strips `sdlc:blocking` from the closed goal. `compute_unpark_actions` gains `use_map=True` (default unchanged; the release passes False because a fresh map still stores the closed goal as open). It runs from the `record done` tail (last, fail-open), from the watcher tick (a duty inside `reconcile_tick`, shared tick deadline, state file `state/release-dependents.last.json`), from the `reconcile-merges` CLI and from the orchestrate wave end; `/sigma-doctor` gains two rows (blocked goals waiting only on closed goals with the oldest wait, and the duty's age/`starved_ticks`). `land.md` and `docs/running-the-loop.md` gain a fourth `--land` exception. No new config key. **Measured:** offline, fakes only; each guard clause broken alone and seen red (the list is in the pull request description). **Not measured:** no real repository, no real cloud container (the REST label-swap fallback is read, never run), no REST call counts; the listing ceiling of 100 drops the OLDEST blocked goals first.

- **Every test that failed in the `sigma-cloud` container's full verify is fixed at its cause (#2225).** Measured: the baseline run at `524d533`, `28 failed, 25043 passed, 5 errors` in 1:01:02, and a first run on the fix branch, `1 failed, 25094 passed` in 59:52 (the one failure was a version scan of the new README, fixed with five reasoned `VERSION_ALLOW` entries). Not measured in this entry: the final whole-suite run on the merged tree, whose summary line is on the pull request. Its baseline at `524d533` failed 28 tests and
  errored 5: 14 because of facts of this container and 19 because merged changes left fixtures, inventories and prose budgets behind, which fails on any machine; each cause is now traced and fixed in the repository, none in the image.
  Permission-denial tests do the denied read as an unprivileged user when the suite runs as root (`tests/unprivileged.py`,
  loud when it cannot drop); process checks read a zombie as gone (`alive()`), since PID 1 there reaps orphans on a
  ~2 s poll; the no-`fcntl` tests hide a built-in `fcntl` through `without_module()`; `hermetic()` drops git config
  the environment injects (`GIT_CONFIG_COUNT`/`KEY_<n>`/`VALUE_<n>`, `GIT_CONFIG_PARAMETERS`); a descriptor test's
  fakes answer only for their own descriptor, because pytest 9.2's capture calls `os.fstat` too. One product fix: a
  signing park quoted git 2.56's `Could not apply <sha>...` line instead of the signer, and `commit_signing` now skips
  it. Merged drift in fixtures, inventories and prose budgets caught up, with no ceiling, skip or known flake added.
  `tools/cloud/README.md` records the container's facts and how to diagnose a verify that fails only there.
- **Acceptance criteria and agent-ready goals are built-in behaviour, and the criteria are append-only (#2222).**
  - **What changed.** (1) `acceptance.py record` reads `## Acceptance criteria` as an alias of `## Done when` (the canonical heading wins wherever it sits) and stores one canonical `## Done when` plus `criteria_sha256` (the sha256 of the original block, first record only). (2) The criteria can only grow: `work.py commit`, `work.py pr`, `merge()` and the `work.py rebase` force-push refuse, with `verify.enforce` on or off and with no override of any kind, an edited, removed, weakened, reordered, deleted or re-recorded criterion, and an added one without a slice and reason; the record as last committed on the goal branch (remote and local tip) must also be an ordered prefix, added rows with slice and reason included, so a committed added criterion cannot be deleted or rewritten; an append-only refusal at `commit` or `pr` parks the goal for a person (a read failure does not, and says retry); new `acceptance.py check` reads the guard, new `acceptance.py extend --slice --reason --criterion` is the only verb that adds (at most 10 per goal, one issue comment per criterion, `work.py pr` requires that comment); a GitHub goal whose issue `## Done when` no longer matches the record (in order) is refused at `commit` and `pr` and parked for a person by that refusal unless already parked, and parked by `merge()` (whatever the record's `drafted` flag or hash line say); `work.py pr` refuses a GitHub goal with no record while its issue has a valid criteria section. (3) `reviewer.independent_run_refusal` refuses an approving `review` verdict while an added criterion lacks its reason, and the review brief lists every added criterion. (4) New shared `issue_body.py` renders and checks the `## Done when` section; `handoff.py`, `compile_plan.py` (items need `criteria` or a `## Done when` body, else the plan is refused before anything is created) and goal-design slices (`goal_design.py served --done-when`) use it; the hand-off body's old `**Done when:**` prose line is now a `## Done when` section. (5) New `goal_readiness` setting (`off` | `warn` | `require`, default `warn`) checked at `/sigma-promote`, at the pick pre-check (`loop.py readiness-check`) and in Python at `work.py start`, where `require` parks the goal it refuses (an invalid mode releases the claim). (6) `/sigma-init --github` scaffolds `ISSUE_TEMPLATE/goal.md` (never overwritten) and `/sigma-doctor` reports the mode, counts open goals lacking criteria (one REST list of at most 50 bodies per run) and flags a gitignored `.sdlc/acceptance`.
  - **Upgrade effects.** Existing records have no `criteria_sha256` and are unchanged: they pass the append-only clauses (legacy), but the issue-divergence check runs for them too, so an in-flight GitHub goal whose issue `## Done when` was edited after its record was taken is refused and parked at its next `commit`, `pr` or merge. That includes a record drafted earlier because its issue used `## Acceptance criteria`, which was not read before the alias: the issue's list is now read and compared, and if it differs the goal parks at its next `commit` or `pr` with the same lever. The agent never edits the record and `/sigma-unpark` has no acceptance path: a person restores the issue's `## Done when` to match the record and then unparks it, or, to change the criteria, closes the goal and files a new one. With the default `warn`, `/sigma-promote` output and `work.py start` print a note for a goal body without `## Done when`; set `goal_readiness.mode` to `off` to silence it. A plan given to `compile_plan.py` whose items carry neither `criteria` nor a `## Done when` body is now refused. Existing pins updated: the `Done when:` hand-off prose assertion, three promote detail equalities, one `work.py commit` test that made every module load fail, and five `work.py pr` PR-body tests now given an issue fake (`pr` reads a GitHub goal's issue when it has no record).
  - **Residuals.** Tamper-evident, not tamper-proof: before the first `work.py commit` the local clauses check a hashed record by that hash alone and a legacy one not at all, and the issue-divergence check is the only witness, so a record rewritten then (hash recomputed or deleted, or `drafted` flipped) passes for a local-file goal, for a GitHub goal whose issue has no valid criteria section, when the issue is unreadable at `commit`, or when the issue is edited to match, and becomes the baseline; a legacy record accepts reasonless criteria appended inside its `## Done when`; the baseline is the first add on the remote goal branch (else local, else base) by ancestry, never by commit date, so a local rewrite before the first push replaces it and a force-push defeats it (host branch protection is the only stop); the `work.py rebase` force-push checks HEAD's record and its first add before pushing, but the checkpoint push and a no-force rebase are not guarded; `commit` with no record anywhere passes (only `pr` refuses it, GitHub goals only); the extend comment can be fabricated by anyone who can comment; only the criteria lists are compared, so wording outside them can soften a record without changing a criterion (review sees the record verbatim); `merge()` judges the copy on disk, not the PR head; the issue template's Verification command counts as present while only a comment, and its `goal` label is not a Sigma label. A wrong criterion is never corrected in place: re-recording after the first commit is refused, so a person closes the goal and files a new one. See `docs/cloud-sessions.md`.
  - **Measured / not measured.** Offline only: every guard clause was broken on its own and its test seen red (see the PR evidence list). Not measured: any run against a real GitHub repository, the guard's added time per call, and `git log --diff-filter=A` on a very large history.

## 1.0.32 — 2026-11-13 — the in-goal follow-up limit is a setting, followups.max_added_slices, default 10

- **In-goal follow-ups: the added-slice limit is a setting, `followups.max_added_slices`, default 10 (#2178).** Under `followups.mode: in-goal` a goal could add follow-ups to its own plan as new slices only up to a fixed 2 written into prose and code. The limit is now a whole number of at least 1, default 10; a missing key, a wrong type, a boolean, zero, a negative, a fraction or a numeric string reads 10, never unlimited. `handoff.py` reads it with one helper (`max_added_slices`) next to `followup_mode`; the rule text `track` prints in its refusal carries the configured number; `handoff.py followup-mode` still prints the mode on line 1 and now prints `max_added_slices <n>` on line 2, which the `/sigma-orchestrate` launch prompt reads instead of prose. The config template, `docs/configuration.md`, `docs/orchestrate.md` and the orchestrate references say "the configured limit (default 10)". **Measured:** offline, `tests/test_followup_mode.py`, one test per clause, each seen red with its clause broken. **Not measured:** how a real phase subagent behaves at a limit other than the old 2; no real orchestrate batch.

## 1.0.31 — 2026-11-13 — a goal run reads a project's recorded known-flake exception, a --land run's work survives its container, and work.py pr names the repository it opens against

- **A `--land` run's work survives its container: the goal branch is pushed before the full verify, and the next pick resumes from it (#2161).**
  - **What changed.** No push in this change is forced. (1) New `work.py checkpoint <sdlc> <goal>`: pushes the goal branch without a PR, through the gates `pr`'s push is behind plus a path scan and a content scan of everything the branch adds. A refusal pushes nothing; a rejection because the remote branch moved prints a distinct `WARN` naming the fix; any other failure prints `WARN`; the run continues in both. Optional `work.checkpoint_prefix` (default empty: the goal branch) keeps checkpoints off the branches push-triggered workflows run on. In an issue-backed goal it also leaves the plan's durable copy on the issue. (2) `work.py start <sdlc> <goal> --land` finds the checkpoint branch on the remote: one with commits the base lacks, whose pull request did not merge, is resumed (cut from it, the base merged in, plan checked against the issue's durable copy, first open phase named, plan-review, review and verify evidence not carried over). Otherwise (merge conflict, plan mismatch, merged or unreadable pull request state, a leftover branch it cannot account for) the old branch is left untouched and the work goes on `<branch>-2` (`-3`, ... the first name absent on the remote), recorded as the goal's branch so `pr` opens from it, with a note on the issue naming both. A start without `--land` makes no extra call. (3) `loop.py release` names the checkpoint branch(es) and last commit in its audit comment (not the ledger entry), built from the goal number so it works from another machine than the one that died; its one `git ls-remote` is bounded (20 s) and says `could not read the remote for a checkpoint branch` on failure. The auto-reclaim sweep releases each stale claim through it, so on an unreachable remote a sweep of N claims can wait up to N x 20 s; it only runs where `work` is on and the backlog is GitHub. `sigma-goal/references/land.md` and `docs/configuration.md` describe it.
  - **Measured:** offline, `tests/test_work_checkpoint_2161.py` against a real local bare remote: one test per clause (checkpoint before any PR, refused path, refused content, unreadable scan, dirty tree, transport failure versus a moved branch, prefix, resume at the open phase, base merged in with the old tip an ancestor, plan mismatch / merge conflict / unreadable copy / squash-merged / unreadable merged state / leftover branch each falling back to a fresh name with the old branch untouched, the first absent name, a prefixed ref, a `pr` that fails after its push then retries with a new commit, the release audit with and without the record, with a prefix, on failure and on timeout); each changed clause was broken on its own and its test seen red.
  - **Not measured / not done:** no real cloud container, no real issue comment or merged-pull-request read (both are test seams), no real `--land` run end to end. The resume's phase re-entry reads this checkout's action log, which a new container does not have, so it re-enters at P5 IMPLEMENT there. Commit signing is not re-checked at push time. The lean-goals resume (per-slice PRs) is not built; this is the single-PR step. An old branch left behind is never cleaned up.

- **`setup_wizard.py` and `deferred.py` answer `--help` and `-h` with exit 0 and a usage text on stdout (#2175).** Both exited 2 with a usage line on stderr, so `tests/test_script_help.py` failed two tests on main (it is not in `.github/smoke-tests.txt`, so the required check did not run it). The stale "library, no CLI" allowlist entry for `setup_wizard` is removed now that it has a `__main__` block; every existing subcommand behaves as before. **Measured:** both tests red on main, green after; see the pull request for the other test files checked.

- **The `sigma-loop` eval card lists `known_flakes.py`, so the per-skill smoke check passes again.** The known-flake change added the script without a card entry and merged with that check red; this adds the entry. No behaviour change.

- **A project's recorded known-flake exception is read by the goal run itself, not passed in a launch prompt (#2160).**
  - **What changed.** New setting `verify.known_flakes` (entries with `test`, `tracking`, `approved_by`, `record`, `expires`, `bases`), documented in `docs/configuration.md`. When a full `loop.py verify` fails and every failing test matches an unexpired entry covering the goal's recorded base, each is re-run alone on the same head; if all pass, the evidence is the distinct state `passed-with-known-flakes` (`exit` stays nonzero) with the ids, matched entries and solo output. `work.py pr` writes that into the PR body; `pr` and `merge` accept it only for the covered base, re-reading the setting; the post-PR review must judge it (`KNOWN-FLAKES: accept|reject`); `/sigma-doctor` lists entries and warns about expired ones; `/sigma-orchestrate` no longer carries the exception as a launch fact. It fails closed on a malformed setting, an unmatched failure, an expired or non-covering entry, a failing, erroring or timed-out solo re-run, and an unreadable failure list; it never skips or loosens a test and never adds an entry. New: `skills/sigma-loop/scripts/known_flakes.py`.
  - **Measured:** offline, `tests/test_known_flakes_2160.py` (91), including an end-to-end `loop.py verify` against real pytest solo re-runs; each clause was broken on its own and went red (a mutation sweep; redundant guards were removed or given their own message test). The related state, work, review, merge, land, red-green and enforcement-table tests pass.
  - **Review fixes.** With `work.base` unset the goal's own base and the remote default branch count as the integration branch (only an entry naming one exactly covers it); every declared verify command must have run and the output must end with pytest's final count line (the bare `-q` form is read); a solo re-run must report the test passed (a skip is red); a review echoing the `<why>` template is not a judgment.
  - **Not measured / not done:** no real cloud batch or live pull request; ids are read from pytest's summary only, so another runner stays red; how reliably a reviewer follows the `KNOWN-FLAKES` line is untested; a stale PR-body section is not removed when a later clean verify replaces the evidence.

- **The `work.py pr` test fakes answer the push remote and gh's default repository, as a real checkout does (#2172).** Since #2165 `work.py pr` refuses before pushing unless the push remote's URL and `gh`'s default repository both name the configured repository, and it opens the PR against `repos/<owner>/<name>/...` rather than the `{owner}/{repo}` placeholder. Sixteen tests whose fake runners answered neither failed (`tests/test_land_no_tests_2116.py` 9, `tests/test_test_first_gate.py` 3, `tests/test_pr_title_1014.py` 2, `tests/test_commit_signing.py` 2); only the fakes changed, the production refusal is untouched. **Measured:** all 16 red on main, green after. They were not seen on the required PR check because none of the four files is in `.github/smoke-tests.txt`, so only the nightly and weekly tiers run them (a separate selection ceiling, not changed here).
- **`record review` redaction covers more path shapes and uses placeholders that render (#2164).**
  - **What changed.** `_redact_detail` now also redacts `file://` URLs, UNC-style `//server/share` paths, single-segment absolute paths for well-known roots (`/etc`, `/tmp`, `/home` and similar), `~user/...`, `$HOME`/`${HOME}`/`$USER`-style references with their remainder, and `%USERPROFILE%`-style references. The placeholders are now `[path]` and `[mention]` instead of `<path>` and `<mention>`, which GitHub markdown reads as HTML tags and hides. Redaction still runs before the 400-character cap. Prose, version numbers, fractions such as 1/2, `https://` URLs, slash words, repo-relative markdown links, `~5` and `$5` are left alone (tests pin each).
  - **Measured:** offline, 7 new tests in `tests/test_record_review_detail_2150_2151.py`; each new clause was broken on its own and its own test went red.
  - **Not measured:** a single-segment path outside the listed roots is not redacted (a bare `/word` is indistinguishable from prose); a leading-slash path inside a markdown link target is redacted like any other; no live issue post was made.

- **`work.py pr` names the repository it opens against and refuses before pushing when it cannot (#2165).**
  - **What changed.** Every PR call (find, create, body update, receipt read) now carries the configured `owner/name` (`discovery.github.repo`, else the push remote's URL) instead of `gh`'s `{owner}/{repo}` placeholders. Before the push it refuses, naming the cause, when that repository cannot be worked out, when the push remote's URL names a different one, or when `gh`'s own default repository (readable over REST, which a fork can capture) is not the configured one or cannot be read; the remedy named is `gh repo set-default`.
  - **Measured:** offline, 5 new tests in `tests/test_work.py` (one per clause plus the explicit-slug check), each seen red against the old code or with its clause broken.
  - **Not measured:** a real fork-default checkout; the extra REST read adds one call per `work.py pr`.

- **The session-start notice no longer says an ignored setup-critical entry is "still asked about" in a cloud session (#2163).** `committed_dismissal_notice()` now words it for a cloud session (no question is asked there; `/sigma-doctor` still reports it); a repeated "Not measured" clause in `docs/cloud-sessions.md` is removed. Measured: offline unit tests, both wordings. Not measured: a real cloud session.

- **`/sigma-orchestrate`: a wrongly typed `open_prs` is refused, the deferred-items parser lists lines it used to skip, and the doc shows the current follow-up command (#2162).**
  - **What changed.** `waves.py` refuses an `open_prs` that is not a list of positive integers (a string, a number, a boolean, a float, a nested list, zero or a negative) with a one-line message and exit 2 instead of a traceback, and no longer reads a numeric string as a PR number. `deferred.py` lists a list-shaped line after the marker that sits inside a code fence or a `>` quote as rejected with a reason (it is still not read as an item), so `check` exits 1 for it; no new bullet glyph is accepted (the glyphs it names as rejected are the numbered, `+`, glued-`[`, bare `[area:` and unicode-dot shapes). `docs/orchestrate.md` shows `handoff.py followup-mode "$S"` and states both rules.
  - **Measured:** offline, 3 new waves tests (13 wrong values) and 3 new deferred tests (plus parametrized cases); each clause was broken on its own and its test seen red (notes at the bottom of both files).
  - **Not measured:** a real batch; a comment that came back from the live API with fences or quotes.

## 1.0.30 — 2026-11-13 — the loop passes the merge stop line and redacts it, a committed list cannot silence setup-critical checks, follow-ups become a setting, and /sigma-orchestrate survives a real dry run

- **`/sigma-orchestrate`: the dry-run path no longer lets in-flight or non-goal issues into the plan, and its commands work from a worktree (#2157).**
  - **What changed.** (1) Every kit-script call in the skill and its references spells the sdlc argument as the path variable `"$S"` (positional for `deps.py`, `promote.py`, `goal_cost.py`, `loop.py`, `unpark.py`, `handoff.py`; `--sdlc "$S"` for `dag.py`), and the preflight says `S` is the main checkout's `.sdlc` when run from a worktree, because `.sdlc/*` is git-ignored. (2) "Held by another run" also covers an open pull request that links the issue by a closing reference on any branch name; `waves.py` accepts `open_prs` on a goal row and holds it (and what waits on it) with the pull request numbers in the reason; absent or empty, nothing changes. (3) Step 2 classifies upper-tier (`story`, `epic`, `dossier`, `spec`) and not-goal issues before the go-ahead with `promote.py apply --dry-run` as a read-only probe, and defines agent-ready. (4) The claim fallback says what to do with no CODEOWNERS area mapping and no single-writer list (the goal's own file mentions, else `*`, said on the go-ahead screen) and names the hot shared files a project may list. (5) The cost line says "no data for these goals" when the report has none for the batch; the read-only claim states that the kit's call counter file is still appended. (6) `references/run.md` says the last marker line of the latest trusted approve, as `work.py` reads it. (7) `deferred.py` lists a list-shaped line that is not a `- ` or `* ` bullet (a numbered item, `+ [area:...]`, `-[area:...]`, a bare `[area:...]`, a unicode-dot bullet) as rejected with a reason instead of skipping it, so `check` exits 1 for it; the docstring and docs agree.
  - **Measured:** offline, 6 new waves tests, 14 new deferred tests and 9 new structural doc tests; each clause of the new code and each sentence the doc tests pin was broken on its own and its own test went red (notes at the bottom of the test files). The dry-run path (steps 1 to 5, read-only) was re-run from a worktree on a batch of this repository's open issues plus a closed one, and the three defects it found were gone (see the pull request).
  - **Not measured / not done:** launch, merge checks, the wake loop, the follow-up filing path, cloud-burst checks and a multi-wave plan from real data are still not run; a real batch is still not done. The open-pull-request lookup is prose (timeline plus body check), not a script, so how reliably an agent follows it is untested.
- **`/sigma-orchestrate`: the follow-up decision is a setting, an approve can name its head, and the deferred-items comment is parsed (#2153).**
  - **What changed.** (1) New setting `followups.mode` (`"file"`, the default and today's behaviour, or `"in-goal"`; only that exact string turns it on), documented in `docs/configuration.md` and scaffolded by `/sigma-init`. `handoff.py followup-mode .sdlc` prints it, which is what `/sigma-orchestrate` reads; under `in-goal` `handoff.py track` refuses a non-blocking follow-up (exit 3, nothing filed) and prints the rule, while a blocker (`--blocks yes`) and work marked with the new optional `--kind prerequisite|cleanup|child` are filed as before, and the sigma-review, filing and land prose point at the setting. At the default nothing routes differently. (2) `sigma:approve` may be followed by a commit id (full, or a prefix of at least 7 hex digits); when named it must be the PR's current head or that approve does not count, in `work.py`'s trusted-approve read and in the orchestrator's merge check; a malformed or ambiguous id, or an unreadable head, fails closed, and an unnamed marker behaves exactly as before. `post-review` now writes `sigma:approve <head>`. (3) `deferred.py` (standard library only) parses the deferred-items comment, trusting only OWNER, MEMBER or COLLABORATOR comments, and lists every line it cannot read instead of dropping it; it is registered in the skill's evals card.
  - **Measured:** `tests/test_followup_mode.py` (29), `tests/test_approve_names_head.py` (55) and `test_orchestrate_deferred.py` (58) pass, and every clause of each was broken on its own and seen red (a note at the bottom of each file); breaking the head-lowercasing and the line-length clauses first stayed green and each got its own test. The existing work, review, merge, landing and handoff suites were run on the changed code; the landing test's fake GitHub now serves the approve naming the head its fixed pull request reports.
  - **Not measured / not done:** no real batch, no live pull request and no real phase subagent was run, so how reliably a session obeys the in-goal refusal is untested; an approve with no id still compares times. A reason that opens with a word made only of hex digits (`added`) reads as a malformed id and does not count as an approve.
- **A committed `setup_wizard.dismissed` can no longer silence a setup-critical check, and session start says how many checks it declined (#2152).**
  - **What changed.** New `setup_wizard.SETUP_CRITICAL` (`project layer`, `gh installed`, `gh auth`, `verify command present (enforce is on)`): a committed entry for one is ignored, the question still shows, and `wizard_status()` returns `ignored_committed` naming it (the hook prints it). `gh project scope`, the two board-state rows and `graphify installed` stay declinable; the per-user state-file dismissal is unchanged. `committed_dismissal_notice()` (also `python3 skills/sigma-init/scripts/setup_wizard.py notice .sdlc`) gives one line when a committed list declined at least one check or had an entry ignored, and nothing otherwise; `hooks/session_start.sh` only relays it, also in a cloud session. Docs: `docs/configuration.md`, `docs/cloud-sessions.md`, the `sigma-wizard` skill.
  - **Measured:** offline, unit tests plus the real hook run as a process; each clause (each critical name, the state-file path, the ignored key, each half of the notice, the empty case, the hook tier and its ignored line) was broken on its own and seen red.
  - **Not measured:** a real cloud session; a live repo with a committed list.

- **The loop skill's routing rule passes the merge stop line to `record review`, and the detail is redacted before it is posted (#2150, #2151).**
  - **What changed.** `skills/sigma-loop/SKILL.md` now says `record review "<that line>"`, the stop line as its detail, in the routing rule itself, not only in `landing.md` and `land.md`. `loop.py record review` redacts the detail (after the whitespace collapse, before the 400-character cap) for the issue note, the ledger entry and the action log: an absolute path (a drive or UNC path, `~/...`, or a path of two or more segments) becomes `<path>`, an `@name` or `@org/team` mention becomes `<mention>`, and the trigger phrase of anything `blocker_scan._BLOCK_RE` matches becomes an ellipsis, so it cannot create a dependency edge. The blocker clause reuses that pattern; there is no second regex.
  - **Measured:** offline, `tests/test_record_review_detail_2150_2151.py` drives the documented `loop.py record <sdlc> <goal> review "<line>"` gesture. Each clause (path, mention, blocker, the ledger and action-log redaction, the redact-before-cap order, the SKILL.md rule and its detail wording) was broken on its own and its own test went red, then green again.
  - **Not measured / not covered:** a live goal ending awaiting a merge with a real agent following the new rule; the path pattern is a heuristic (a single-segment path such as a bare `/tmp` is left alone); the stop line's other free text is not otherwise filtered.

## 1.0.29 — 2026-11-13 — a cloud session no longer gets the setup wizard question, a protection 403 falls back to the branch flag, and /sigma-orchestrate plans a batch in waves

- **`/sigma-orchestrate` runs a batch of goals as parallel `--land` sessions in dependency waves (#2145).**
  - **What changed.** A new skill, `skills/sigma-orchestrate/`, with `references/launch.md`, `run.md`, `follow-ups.md` and `selection.md`, and the page `docs/orchestrate.md`. It resolves a list, a GitHub search or a description into goals, reads each goal's priority, base, blockers and file claims, plans waves, shows one go-ahead screen (`--dry-run` stops there with no write), then starts one `/sigma-goal <N> --land` session per goal as soon as its blockers have merged into its own base, a seat is free and its claims are free, merges approved PRs through REST pinned to the head sha, unblocks dependents through `unpark.py`, and reports. `skills/sigma-orchestrate/scripts/waves.py` is the deterministic planner and ready-set picker (standard library only, no network, no writes). Follow-ups stay inside their goal: before the first green full verify they join the goal as at most 2 slices, later ones are deferred onto the goal and grouped into one clean-up goal per unit and area when a wave ends. The launcher is chosen per host (a session-start tool, a remote-session tool, an opted-in background command-line agent, or the person from a printed list); nothing depends on a hook.
  - **Measured:** offline, `tests/test_orchestrate_waves.py` (38 tests) covers chains, independent goals, shared-file splits, directory-prefix and glob claims, unknown claims running alone, dependents of a moved goal, outside blockers and cycles held with their dependents, rank order, seat limits, a PR awaiting merge holding its claims but no seat, base-ancestry readiness and claim reservation. Every clause of the wave-grouping condition (the dependency floor, the claim bump, each branch of the claim-overlap test) and of the ready picker was broken on its own and seen red; the one clause that stayed green (a running goal relaunched) got its own test.
  - **Not measured / not done:** no real batch has run with this skill, and the launchers, the merge checks and the wake loop have not run on a live repository. The follow-up decision still rides in the launch prompt (no config key yet, so `filing.md`, `sigma-review` and the landing repair path still route follow-ups to `handoff.py track`); the `sigma:approve` comment does not yet name the head commit it approved, so the merge check compares times; the deferred-items comment format and the clean-up filing are agent instructions, not enforced by a script.

- **A cloud session's 403 on the classic protection read no longer stops `work.auto_merge: always` on every base, and the awaiting-merge note says why the loop did not merge (#2144).**
  - **What changed.** `protection()` now falls back to `GET branches/<base>` (its `protected` flag) when the classic read is a permission 403. The base reads as unprotected only when ALL THREE hold: the classic read was a permission 403, the rulesets read answered a list with nothing counted, and the flag is the boolean `false`. Every other case, a missing, true or non-boolean flag, an unreadable flag, a failed rules read, a 404, 5xx, rate limit or transport failure on the classic read, still raises `ProtectionUndetermined` and fails closed. `loop.py record review` given the merge line as its detail adds `Why the loop did not merge it: <line>` (one line, at most 400 characters) to the issue note; with no detail the note is unchanged. `docs/cloud-sessions.md`, `skills/sigma-goal/references/land.md` and `skills/sigma-loop/references/landing.md` say so.
  - **Measured:** offline, `tests/test_protection_cloud_403_2144.py` and one test in `tests/test_merge_reconcile.py`, with a stubbed `api`. Each clause was broken alone (classic must be exactly the permission 403, rules must have answered, flag must be exactly false in two weakened forms and removed) and its own tests went red, then green again. The 403/`[]` reads are the issue reporter's measurement from two cloud sessions.
  - **Not measured:** a live cloud `--land` run through the fallback to a merged PR; whether `protected: false` is reliable for a base enforced only by a ruleset (the rules read covers it); the agent actually passing the stop line as `record review`'s detail (the docs now say to).
  - **Measured live (13 Nov):** in a real Claude Code cloud container, the classic branch-protection read answered 403 with the cloud credential while the rulesets read answered; the fallback path itself was not reached live because the repository has no unprotected base.

- **A cloud session no longer gets the setup wizard's question, and a repo can decline a check in committed config (#2143).**
  - **What changed.** `hooks/session_start.sh` skips the wizard when `CLAUDE_CODE_REMOTE` is `true` or `1` (new `setup_wizard.is_cloud_session()`), the same fall-through as a supervised run: silent, or the policy brief if enabled. `/sigma-doctor` still lists every item. `.sdlc/config.json` takes `setup_wizard.dismissed`, a list of wizard check names, read alongside the gitignored state file by `wizard_status()` (new `read_committed_dismissed()`); a malformed value dismisses nothing. Docs: `docs/cloud-sessions.md`, `docs/configuration.md`, the `sigma-wizard` skill.
  - **Measured:** offline, the real hook run as a process with and without the variable (control: the same fixture asks without it); the cloud skip, the committed list (with and without the state file) and the unit parsers were each broken on their own and seen red.
  - **Not measured:** a real cloud session started as `/sigma-goal <N> --land`. **Not covered:** the other SessionStart tiers gated on `SIGMA_RUN_ID` do not read `CLAUDE_CODE_REMOTE`.
  - **Measured live (13 Nov):** in a real Claude Code cloud container, a hook run from the PR branch printed nothing with `CLAUDE_CODE_REMOTE=true` and printed the wizard text with the variable unset.

## 1.0.28 — 2026-11-05 — a blocked goal is freed once its explicit blockers close and a chain asks about it, and a commit-signing outage is reported once in plain words

- **A blocked goal leaves `sdlc:blocked` once its explicit blockers close, and a chain asks about, frees and names a blocked member instead of stopping `claimed` (#2139).**
  - **What changed.** The auto-unpark sweep holds a goal that carries `sdlc:blocked` (not parked) and names at least one explicit blocker on its explicit findings only: a weak word (`needs`, `after`, `requires`, `waiting on`) naming an unrelated open issue in its title, body or comments no longer keeps it blocked once every explicit blocker has closed. A goal naming only weak references is still held while one is open, and the parked path is unchanged. The sweep's `resolved` list, its audit comment and the decision-record text name only the references that closed. `chain.py plan` checks, read-only, each member that carries the blocked label with no wait the chain explains (no open wait, no prerequisite outside the chain, not in progress, armed or assigned elsewhere; at most 20 per plan, the rest listed on the sheet) with the sweep's own function: one the sweep would lift is `ready now` in the forecast and nothing is asked; one it would not lift (or whose read failed) is asked up front as `blocked:<n>`, `keep it blocked` (recommended; the run stops before it and never claims it) or `release it` (enacted at `arm` through the unpark gesture, unless the member no longer carries the blocked label, parked since, say). A run cycle whose sweep freed a member is `running`, exit 0, naming it, and the next cycle can claim it; a sweep the interval skipped is forced once per member per run for a blocked member with no open wait, not in progress and not held by an answer; a root held by the label alone stops on `decision` naming `/sigma-unpark #N`, in the run and the forecast alike (a member an answer already holds keeps that answer's stop in both: a paid step answered `do not` is `held-gate`, one kept waiting says so), after one re-read past the cycle's read cache (a label the pick's own sweep already lifted counts as freed, once per member, without moving the heartbeat). No config key, no record schema change (a record planned earlier asks nothing new and stops on the label-held `decision`), no new module. Docs: `docs/chain.md`, `docs/label-model.md`, `docs/backlog.md`.
  - **Measured:** offline, five new test files (`tests/test_auto_unpark_explicit_2139.py`, `tests/test_chain_blocked_member_2139.py`, `tests/test_chain_run_freed_2139.py`, `tests/test_chain_real_pick_2139.py`, driving the real `loop.py next-batch` pick in-process over the fake `gh`, and `tests/test_chain_label_held_2139.py`), red by assertion before the change and green after; every guard clause was broken on its own and seen red (not the fail-open paths around a sweep that raises, nor the plural wording of the freed line), the documented gestures included (`chain.py sheet`, `chain.py run` exiting 0 on a freed cycle and 3 on a label-held root, `chain.py run --session-pid` with the real pick, `chain.py status`, `auto_unpark.py sweep --apply`). The plan-time check, counted on the fake: one issue GET, the member's comment pages (none to two) and one GET per distinct blocker not already read; 22 hand-labelled members cost 20 GETs; a plan with no blocked member makes no added call (the 10, 30 and 50 member call counts are unchanged).
  - **Not measured:** a live repository and a real `gh` (real headers, pagination, the label listing's lag after a sweep write); the check's and the forced sweep's calls on a real repository; a run at width past 1 with a blocked member; a kept-blocked member that is also taken over.
  - **Not covered:** the `sdlc:blocking` sync still counts weak references (and raises the blocker's rank from them); a blocked member held only by map ledger edges or by prose the sweep does not read; the chain's sweep and the pick's own sweep keep different interval session keys, so one cycle can sweep twice; `/sigma-unpark` still lists a weak open reference as a blocker; a member that joins a running chain is not asked the blocked question; and the sweep running only on a pick, split out as #2140.

- **A commit-signing outage is recognised and reported once, in plain words, and never worked around (#2135).**
  - **What changed.** A new library, `commit_signing.py`, owns the wording and the classifier. When a `git commit` fails with git's `failed to write commit object` line while signing is in effect (`commit.gpgsign` true, or `-S` in the argv) and no line names an object-store write failure (`No space left`, `unable to create temporary file`, `insufficient permission`, a `Permission denied` line naming the object store), `work.py commit` returns `PARK: Commit signing is unavailable on this machine ...` plus the signer's own last line and a closing "record this goal as parked" instruction (the loop's instruction files sit at their context-budget ceiling, so the verb carries the lever), exits 4, makes no commit and emits no risk gate, and the text is registered in `MECHANICAL_PARK_PREFIXES` so the park classifies as infrastructure. `sync.py` runs every commit through one `_commit` (the init scaffold, which used to swallow the failure, the knowledge publish, the ledger publish, the receipt commit with `-S`, the post-rebase amend) and returns the same text unwrapped instead of `publish deferred:` / `receipt pending:`; a signing failure during the main publish path's rebase replay is classified the same way and aborts the rebase (the receipt path's replay is not classified and still reads "receipt pending"); `publish_entry` shows it unclipped with a "will publish once that is cleared" tail; a receipt left staged by a failed signed commit is unstaged; `work.py pr` parks with the same text. No path retries the commit, adds a config override or passes `--no-gpg-sign`, and a structural test pins it. The wording speaks only for the commit and publish steps: the unattended rebase engine keeps its own deliberate, pinned unsigned path.
  - **Measured:** offline, real git 2.49 against a real bare origin, with a `gpg.ssh.program` helper that prints `signer down` and exits 1 (and a counting variant that signs the first commit(s) then fails); the signer is called once per failed commit; the documented `work.py commit` and `sync.py publish` gestures were run as processes. Every clause of the classifier, each `sync.py` call site, each added `except`, the exit-4 mapping and the structural guards was broken on its own and seen red. The rebase replay re-signs the local commit and git reports `error: failed to write commit object` from `git rebase` itself, so it is classified.
  - **Follow-up fixes.** A down signer at the scaffold commit of a ledger worktree the loop creates for itself no longer skips the loop's bookkeeping: the self-created marker and the status exclusion are still written (so the next trigger does not start the background watcher), the re-root is skipped, and the caller still gets the plain message with nothing committed. The classifier now reads git's stderr with the runner's argv prefix removed, so words in a commit message (`failed to write commit object`, `No space left`) cannot decide the verdict.
  - **Not measured:** the real cloud signer, Windows git, a real ssh or gpg agent, a real receipt-sharing run (that feature is off by default). A residual false positive remains for an object-store failure worded outside the four listed markers while signing is on.
  - **Not covered:** a pre-flight probe (a `sigma-doctor` row or a `loop.py next` check), a dedicated question kind for the park, the unattended rebase engine, `work.py`'s own signing `git merge` and `git rebase`, and the commit sites in `release_manifest.py`, `decision_store.py` and `sigma-define`. The merge-time receipt site only prints the text to stderr (the merge has already happened), so it cannot park. The watch tick retries at its existing interval and fails the same way until the signer is back.

## 1.0.27 — 2026-10-31 — the first cloud `--land` wave's fixes: a goal with no runner that can record red proceeds with a reasoned `--no-tests`, markers survive a container restart, a resume replays only its own commits, and a cloud burst has a guide and a readiness check

- **`--land` takes `--no-tests` on its own when no runner can record red, and `## Tests` is validated before Implement (#2116).**
  - **What changed.** Under `--land`, `work.py pr` takes a `--no-tests <reason>` exception, naming which case applied (no pytest selectors, an unconfigured runner, or a runner the active trust does not cover) and writing it to the PR body, instead of parking. The post-PR review brief must explicitly accept or reject the exception, and a rejection is an ordinary `sigma:block`. The `## Tests` section is checked with the parser `work.py pr` uses, at the end of Plan (`red_green.py check-tests`) and in Plan-Review (when `verify.enforce` is on and the verdict approves). Implement runs `loop.py red` right after the failing tests are written, and Review refuses to start without a red record for a plan with pytest selectors. Outside `--land` the behaviour is unchanged.
  - **Measured:** offline, `tests/test_land_no_tests_2116.py` and the updated `tests/test_work.py`; 19 of 30 new tests failed before the change, and 19 individual clauses were each broken once and seen red.
  - **Not measured:** a real cloud container, a real vitest run, or a real reviewer reliably emitting the `TEST-FIRST-EXCEPTION` line (only its presence is enforced). An unconfigured runner now fails Plan-Review through the parser; the `--land` exception is the backstop when plan review was bypassed.
- **An agent marker and a push-refusal marker no longer outlive what they describe, issue #2117.**
  - **What changed.** `agent-start` now records the process start time (`/proc/<pid>/stat` field 22) and the boot id beside the pid, and `loop.agent_alive` (so `agent-reclaim`, the worker check, the pruners and `agent_watch`) reads a marker as alive only while all three match; a pid a container restart handed to another process reads dead at once instead of holding the goal until the 12h lease. Where `/proc` is unreadable (not Linux) the marker stays a bare pid judged by the pid probe, and `/sigma-doctor` prints `agent marker identity: unreadable here, pid probe only`. A clause with nothing recorded or nothing readable now fails toward alive. A push-refusal marker now records the lossy head the refused replay left (`rebased_head`) and is cleared by the next `push_refused` check when no rebase is running in the worktree and that head is no longer in HEAD's history; markers written before this change have no `rebased_head` and keep refusing until HEAD is back at `pre_head` or the file is deleted.
  - **Measured:** offline, `tests/test_agent_marker_identity.py` (a built `/proc` tree and the real reader) and `tests/test_push_refused_marker_clears.py` (real git); every clause (pid, start time, boot id, the field-22 split, rebase-merge, rebase-apply, the lossy-head ancestry, the legacy marker, the branch match, a vanished commit) was broken on its own and seen red.
  - **Not measured:** a real container restart, a real Linux `/proc` (the development machine is macOS, so the reader ran against a built tree), a real in-progress `git rebase` (a `rebase-merge`/`rebase-apply` directory stands in).
- **A goal that resumes on a moved base replays only its own commits, merges before it parks, and never force-pushes a pushed branch (#2118).**
  - **What changed.** `work.py`'s `--onto <base> <cut tip>` replay now uses an upstream that also excludes what the new base reaches, so a commit that came from the base is not replayed onto a base that already has it. A replay that still conflicts is aborted and the base is merged instead; only a conflicting merge parks, naming the files. `ensure_fresh` (the resume and verify gate) pushes plain: a pushed branch keeps the replayed tree as a merge commit over what was pushed, so the push is a fast-forward. The merge-BEHIND path keeps its lease push.
  - **Measured:** `tests/test_resume_replay_2118.py`, real git against a local bare remote, each clause broken once and seen red.
  - **UNMEASURED:** no cloud run; how the base commit reached the goal branch in the field case is still unverified (the fix does not depend on it).
- **A cloud burst has a guide and a per-repository readiness check, and `/sigma-doctor` reports two informational rows (#2119).**
  - **What changed.** `skills/sigma-goal/references/cloud-burst.md` (new, linked from `land.md` and the goal skill) states the launch-prompt rule (only `/sigma-goal N --land` plus facts about the environment: no gate or config edits, no actions on other PRs, no "stop on any refusal", no goal-level verify command) and the four readiness checks. Doctor adds two `[INFO]` rows, never a failure: a dependency-bot config with version updates enabled while `work.ci_required` is true and no recent verify exists, and the base's last recorded verify. Neither makes a network call.
  - **Measured:** offline, `tests/test_cloud_burst_guide_2119.py` and `tests/test_doctor_cloud_burst_rows_2119.py` (including the documented `doctor.py check` gesture run as a subprocess and a paused fixture that prints nothing).
  - **Not measured:** a real consumer repository or cloud container. "No recent CI run" is a local proxy (no verify recorded in 14 days); CI runs are never read. The "last recorded verify" is the newest on this checkout, not a run of the base branch.

## 1.0.26 — 2026-10-29 — the resource guard after the cloud-run release: a held verify keeps its measurement, a cold verify gets more than one worker, Sigma's own suite honours the worker grant, and a hold mid-goal has an instruction

- **A verify that holds mid-goal has an instruction: wait, verify again, never a code fix or a review cycle, park after 6 holds in a row (#2109).**
  - **What changed.** `loop.py verify` can exit 5 with `RESOURCE-HOLD` on stderr at any point in a goal, but the skills only said what to do with a hold at the pick. `skills/sigma-loop/references/verify-hold.md` (new) is the one shared instruction: tell the hold from `UNVERIFIED` by the stderr prefix, run `resource_lease.py wait --kind verify --max <retry_after, else 540>`, verify again, never edit code or call `post-review` for it, never count it against `work.max_review_cycles`, and at 6 holds in a row `record parked ... --qkind no_evidence`. `land.md` (step 3 and the Not endings list), `landing.md` and the loop's `SKILL.md` point at it; `docs/configuration.md` and `docs/parallelism.md` link it. No `loop.py` change, so a hold still returns exit 5 and an agent still has to read stderr.
  - **Not built:** a waiting mode in `loop.py verify` itself (the issue's second proposal); a hold-specific park kind (`no_evidence` is the nearest existing one).
  - **Measured:** `tests/test_verify_hold_instruction.py`, a doc test that also re-derives what the prose cites (the prefix from `loop.py`, the park kind from `qkind.py`, the one write site of `review_cycles` in `work.py`) and runs the documented wait command once against an empty temp state folder; each clause was broken on its own and seen red. The phase-context budget stays green (the pointers are paid for by trimming the same files).
  - **UNMEASURED:** no real hold, wait or park was observed end to end, and no agent was seen obeying the instruction. The bound of 6 is PROVISIONAL (owner to ratify), not derived from a measured hold duration.
- **A verify held for a literal `-n N` no longer records `loop.py`'s own footprint as its cost, issue #2106.**
  - **What changed.** `resource_verify.run` held a literal count that a measured cost said did not fit, then left through its `finally`, which called `lease.release`; `release` measured the lease's pid (the caller, a few MiB) into the `verify` ring and `verify_run`. After two holds that value was the ring's median, the real measurement became the outlier `learned_cost` drops, and the third attempt ran the held count. A new `resource_lease.discard(lease_id)` removes the lease under the lock without measuring it and logs a `discard` event; the literal-hold path uses it, and every path where a command ran (a normal run, a failure, a shed) still uses `release`. A hold now leaves `observed.json` byte for byte unchanged and no lease file behind; the waiting record (#1768) is kept.
  - **Docs.** `docs/configuration.md` (the hold sentence), `docs/parallelism.md` and the write-surface inventory (`discard` is one new `fs-remove` site). No config key, no contract-vocabulary change, no version bump, no new CLI verb.
  - **Measured:** offline, `tests/test_resource_verify_2106.py`: the issue's reproduction (six holds of `echo ran -n 2` on a faked 15.7 GiB machine with 15.2 GiB available, ring seeded with one 5632 MiB entry) was seen red before the change (the ring grew by the pytest process's footprint, the third attempt ran) and green after; each clause (release on hold, `discard` recording a peak, no unlink, no event, true for an unknown lease, discard on the ran path, dropped `note_waiting`) was broken on its own and seen red.
  - **Not measured:** a real two-worker pytest run on a real machine (the machine is faked through the lease's sample seam); a crash between admit and discard still leaves the lease until its ttl or the stale reclaim, which records it as `reclaimed` (unchanged, out of scope).
- **Sigma's own `tests/conftest.py` honours `PYTEST_XDIST_AUTO_NUM_WORKERS` as a ceiling on `-n auto` — #2107.** The conftest implements xdist's `pytest_xdist_auto_num_workers` hook and answers first (xdist's own reader of the variable is `trylast`), so the grant `loop.py verify` exports never reached Sigma's suite and the guard could reserve memory for fewer workers than ran. The hook now returns the smaller of its memory answer and the variable when that is a positive integer; unset, empty, zero, negative or non-numeric changes nothing, and the variable never raises the count. The 2000 MB per-worker figure is unchanged. `docs/parallelism.md`'s verify-workers bullet says a project conftest that implements the hook overrides the variable unless it reads it. This does not speed up `sigma-cloud` (its memory answer is already 1; its literal `-n 2` stays). **Measured:** offline only, `tests/test_conftest_xdist_ceiling_2107.py` (faked memory, CPUs and environment), each clause (the `min`, the `>= 1` test, the parse guard, the variable read) broken on its own and seen red, and a real `-n auto` run of that file at a cap of 1, a cap of 2 and none. **Not measured:** a full `loop.py verify` of this suite under a real grant, any machine but one developer Mac, a second admission being refused because of the corrected reservation.

- **`sigma-cloud`'s verify runs on two workers and names failing tests last in pytest's summary (`-rsEf -q -n 2`, #2090).** The first `sigma-cloud` verify (2026-10-29, `6df8c2b`, 4 vCPUs, 15.2 GiB available) ran the 1.0.25 `-n auto` string on one worker for 2h16m, because this suite's `tests/conftest.py` answers `-n auto` itself with a quarter of available memory at 2000 MB a worker; the guard's grant never reaches it (#2107). A literal count is what neither that hook nor the guard's cold ring lowers. Two, not three: a later verify in the same container is admitted at its literal count only if the first run's whole peak fits the guard's room (about 9.4 GiB there), and one worker peaked at 3.9 GiB; otherwise it holds, briefly (#2106). `-r` replaces pytest's default `fE`, so `-rs` listed skips only; `-rsEf` prints failures last, inside the five lines Sigma keeps as evidence. The operator sets a new `SIGMA_TRUSTED_VERIFY_SHA256` and re-loads the script (`tools/cloud/README.md`). That run also failed 18 tests, not yet diagnosed. `tests/test_resource_verify_1601.py` now covers the cold-ring path a literal count relies on. **Measured once (2026-10-29):** setup's config, the environment approval and the test tools reach the session. **Not measured:** two workers' time and peak.
- **A cold cost ring admits a verify at more than one worker (#2108).**
  - **What changed.** With no `verify` observation (every Claude Code cloud session's first verify), the guard admitted one worker, so doctor's `-n {workers}` ran the suite on one. A cold `verify` is now granted the room above the reserve divided by a cold per-worker estimate, at most the cpu-derived count and `resource.max_verify_workers`, never fewer than one; no room above the reserve still holds, and a second verify still waits for the first. The estimate is the new `resource.verify_cold_mb` or, derived, one eighth of total memory; the lease reserves it until the run teaches the ring. A literal `-n N` on a cold ring still runs N. Every other kind, and the session bound, are unchanged.
  - **Fail open / closed.** Open: room for two or more estimates, or a smaller `verify_cold_mb`. Closed: one worker with room for less than two, a hold with none, a bad `verify_cold_mb` read as derived with a note. A too-low estimate is caught only by the shed.
  - **Docs.** `docs/configuration.md`, `docs/parallelism.md`, the doctor's `resource verify workers` advice and the config template.
  - **UNMEASURED:** the per-worker memory of this suite on `sigma-cloud` or any real machine; one eighth is an uncalibrated policy ratio, and the 2h16m one-worker figure is the issue's, not re-measured here. Tests fake the machine through the lease module's seams.

## 1.0.25 — 2026-10-29 — runner-aware planned tests for non-pytest goals, an opt-in merge through the ruleset bypass, goals run their tests with the project's Python, failed branch deletes are announced and leftovers swept, cloud runs land with less hand-holding, and an unreadable branch-protection answer no longer reads as "not protected"

- **Opt-in merge through the account's ruleset bypass: `work.merge_bypass: "ruleset"` (#2092).**
  - **What changed.** A repository whose ruleset reports every pull request `BLOCKED` (the `basic` ruleset's "Restrict updates", #2090) left every `--land` run parked, awaiting a maintainer's click. With `work.merge_bypass` set to the exact string `"ruleset"` (default off: absent, another value, case or spacing leaves today's park byte for byte), `work.py merge` may merge a BLOCKED pull request with nothing failing or pending when four conditions hold, each read over REST: every required check passed on the exact head; every rule on the base comes from a ruleset whose `current_user_can_bypass` is `always` for the merging account and no classic protection applies; the review gate passed (and `work.require_review` is not `off` where a ruleset requires reviews); the PR is mergeable and not behind where a strict check rule needs the head to contain the base. It merges with `PUT pulls/N/merge` carrying the vetted head sha; the merge line, the ledger/journal `why` and one PR comment name the bypassed rules. Anything unreadable parks and names the failed condition.
  - **Never bypassed:** classic branch protection, a failing, pending or missing required check, a ruleset the account cannot always bypass, a merge-queue rule, a stale head, a conflict, a BEHIND branch.
  - **Docs.** `docs/configuration.md` (the key), `docs/cloud-sessions.md` and `tools/cloud/README.md` (the conditions, what it trusts), `docs/threat-model.md` (the trust list and residual risks), `docs/enforcement.md` regenerated. No contract-vocabulary change, no version bump, nothing sets the key (not the template, not `tools/cloud/setup.sh`).
  - **UNMEASURED:** whether GitHub's REST merge honours a ruleset bypass for any token, the cloud proxy's included; #2092's AC-5 (one real `--land` run in `sigma-cloud` ending merged) is open, so this entry is `Refs #2092`, not a closure.
  - **Measured:** offline only, `tests/test_work_merge_bypass.py` against a fake GitHub behind a runner that knows no real repository; every clause of the four conditions and of `merge()`'s wiring was broken on its own and seen red, except the `review_ok` argument `merge()` passes through, which cannot be false at that call site (the unit test of `_ruleset_bypass` covers the clause itself). The documented config gesture was driven through `state.load_config`.
- **A goal's planned tests run with the project's Python, not the first `python3` on `PATH` (#2079).** `loop.py red`, verify's planned-test proof, its flake pass and its kill control picked `python3` by name; in a Claude Code cloud container that is a system interpreter with no pytest, and an interpreter that has pytest but not the project's dependencies could make `diff_revert` credit an import failure as a STRONG kill. A new `goal_python.py` chooses, once per process and worktree and only after the trust gate: the worktree's `.venv` (with a `pyvenv.cfg`); else, when nothing is at `.venv`, there is a `uv.lock` and `pyproject.toml`, `uv` is on `PATH`, `UV_PROJECT_ENVIRONMENT` is unset and no enclosing `[tool.uv.workspace]` exists, a venv built once with `uv run --frozen --project <worktree>` (pinned to `<worktree>/.venv`, own process group, `verify.timeout_minutes` budget, pytest never under uv, `uv.lock` never rewritten); else `python3`. Every chosen interpreter is probed with `import pytest`; when it cannot run, `loop.py red` exits 2 and verify records no planned-test proof, each naming the interpreter and how it was chosen, with no fallback. A failed uv build removes the venv it made and is not retried in the process; a build cut short by a kill is cleaned up by the next run through a marker and lock in the git directory. `red_green`, `flake_check` and `diff_revert` take a `python` argument that defaults to `"python3"`. No setting chooses the executable; `shell_policy.verify_decision` and `SIGMA_TRUSTED_VERIFY_SHA256` are unchanged. **Not done:** the venv's `bin` is not put on the tests' `PATH`; the kill control can import unreverted code from an editable or `src`-layout install (a false survivor, not a false kill); the sealed-acceptance runner is unchanged. **Not measured:** a real `uv` build, a real cloud container, two processes racing on one worktree; the tests use fake interpreters and a fake `uv`. See [configuration](docs/configuration.md#which-python-runs-a-goals-planned-tests-2079).

- **A failed delete of a merged goal branch is announced, and leftover goal branches are found and deleted again (#1682).**
  - **Announced.** `_delete_remote_branch` stays best-effort, but a failed delete now prints one stderr line naming the branch and the error and writes a `gate` action-log entry (verdict `failed`), as a refused one always did. GitHub's `Reference does not exist` counts as already deleted and stays quiet; any other error, a bare `Not Found` included, is a failure. In a cloud session (`CLAUDE_CODE_REMOTE`) the line adds that the branch needs a sweep from a host that can delete, naming the branch and its head.
  - **Reconciled.** After a confirmed merge, `work.py finish` lists `sdlc/*` branches whose remote ref is still at the head a merged PR of this repository was merged from (no open PR on it or based on it) and retries the delete of up to 10, through the same guards (prefix, base, `origin/HEAD`) plus a new explicit never-`feature/` clause, pinned to the listed head. New verb `work.py branches <dir> [--sweep]` lists them read-only, or sweeps. The pass stops after the first delete the remote rejects (a branch that moved or that a guard refuses is listed and the next is tried), skips a branch whose goal has a worktree on this machine, and costs at most 8 REST reads plus one per 100 refs under the prefix plus 2 per attempted delete (at most 10); it runs on every `finish`. `work.py branches` exits 1 when the pass could not do its job, including an empty `work.branch_prefix`. `/sigma-status` is not changed: a live GitHub read does not belong on its one-line summary.
  - **Not built (out of scope):** sweeping branches Sigma did not cut; recording a cloud run's merged head for a later sweep (a PROVISIONAL idea on the issue). **Ceilings:** a leftover older than the newest 300 closed PRs is not found; REST has no conditional delete, so the lease is a read just before the delete and the gap between the two calls is unmeasured.
  - **Measured:** offline, against local bare repositories and a stand-in `gh` that refuses any repository outside the temp root; every guard clause (prefix, empty prefix, base configured and resolved, `origin/HEAD`, `main`/`master`, `feature/`), the lease (compare, unreadable, and a ref that moves between the listing and the delete) and each reconcile clause was broken on its own by hand and seen red, and so was the documented `branches --sweep` gesture. **Not measured:** a real GitHub, a real token without `contents:write`, a rate limit, a real cloud container or proxy.
- **A merge runner killed mid-merge no longer reads as a bare `FAILED`: `wait-call` reports the PR's state and the recovery (#2086).**
  - **What changed.** When `loop.py wait-call <dir> <goal> merge` finds the runner's pid gone, it reads the goal's PR once (REST, no GraphQL, cut off after 10 s) and adds one line under `FAILED`. An open, unmerged PR whose runner is provably gone gets the two gestures: `loop.py agent-start <dir> <goal> --pid "$PPID"`, then `work.py merge <dir> <goal>`, and "do not record the goal failed". A merged PR points at `record done`; a closed or unreadable one names itself and gives no re-run advice; a receipt that ended for another reason (a deadline, a malformed receipt, a runner that raised) names the PR but gives none either, because the runner may be alive. The exit code (1) and the receipt are unchanged.
  - **Docs.** `references/killed-merge.md` (new) holds the recovery; `landing.md`, `land.md` and `docs/cloud-sessions.md` point at it.
  - **Not built:** binding the agent marker to the session id instead of a pid (the issue's third proposal, a design change; PROVISIONAL, owner to ratify).
  - **Measured:** offline. A real `work.py merge` process is SIGKILLed while it polls a pending required check against a fake GitHub behind a real `gh` executable on PATH; the documented gestures then land the PR with one merge PUT and one issue-close request (counted in the fake's own call log); each clause of the new guard was broken on its own by hand and seen red (the table is in the pull request). **Not measured:** a real Claude Code cloud container, a real worker restart, a real GitHub, a kill that falls inside the merge call itself (the line names that window; the read cannot close it).
- **Cloud `--land`: the pending-check wait is `work.merge_pending_wait_s`, and without GraphQL a pending set the base itself requires is armed through the cloud CCR route (#2083).** The wait defaults to 450 s (45..7200 s) and `/sigma-doctor` shows it. In a cloud session, a check still pending after that wait is armed through `PUT pulls/N/ccr/auto_merge` only when every pending check is required by the base, GitHub reports BLOCKED and the repo allows auto-merge, and `auto-merge armed` is printed only after a REST read of the PR confirms the arm on the vetted head; anything else disarms and parks. A pending set that does not qualify parks with one instruction landing.md repeats. The GraphQL path is unchanged. **UNCONFIRMED:** no real cloud container has armed through the CCR route; tests drive fake replies only.

- **A `## Tests` bullet can name a configured runner (`vitest: path > suite > test`), so a non-pytest goal gets red/green proof instead of `--no-tests` (#2084).** `tests.runners.<name>` is a command template with `{file}` and `{name}` (or `{"command", "red_pattern"}`). Green is exit 0; red is a nonzero exit, confirmed by `red_pattern` when set and otherwise recorded as a weaker `planned-runner-exit-v1`. The runner runs only under the git-local grant (refused under the environment approval, naming the gesture), in a process group under the verify timeout, and the red binds the rendered command's hash, so editing the template voids it. An unknown runner names its config key. **Not measured against a real vitest** (a shell stub only); a `-t` filter that matches nothing can read as green.
- **`tools/cloud/`: the setup script and operator steps of `sigma-cloud`, the cloud environment Sigma's own goals run in with `/sigma-goal <N> --land` (#2090).** A fresh clone of this repository has no `.sdlc/config.json` (`.sdlc/*` is git-ignored), so the script builds one from the installed Sigma's template: the GitHub backlog assigned to `@me`, board and ledger off, `auto_merge: protected`, `require_review: approval`, and a verify of the suite minus CI's six slow files on `-n auto` with a 240-minute limit. It also installs a git newer than the image's 2.43 (PPA key pinned by fingerprint), pytest, pytest-xdist and PyYAML in every `python3` on PATH, and Sigma itself. Here a run ends parked, awaiting merge: this repository's ruleset makes GitHub report every PR blocked, and Sigma never merges a blocked PR (#2092 tracks an opt-in merge through the account's bypass). Nothing in the shipped skills changes. `tests/test_cloud_setup_script.py`, now in the PR smoke set, keeps the verify string, CI's slow list and the README in step, and runs the script offline with every tool failing and again with a real config step. **Not measured:** the script has not yet run in a real container; verify's wall time there (about 2 hours expected from CI's nightly) is the first diagnostic session's to record on #2090.
- **A cloud run's reviewed plan survives the container (#2087).**
  - **A durable copy of the plan.** In a cloud session (`CLAUDE_CODE_REMOTE` true or 1), when `record done` finds a GitHub-issue goal's plan untracked and absent from `<remote>/<base>`, `work.py finish` posts the plan as a comment on the goal's issue before cleanup and prints the comment's URL in the `kept` line (a repository that ignores `.sdlc/plans/` on purpose could not follow the old advice, "commit it"). **PROVISIONAL (owner to ratify):** the issue comment was chosen over a PR-body section and a ledger-branch file because it adds the fewest write surfaces (one inventory row, an existing REST writer). Secret-shaped strings are redacted, a long plan is split into at most 3 comments and a longer one is cut with a `Truncated` line, a retried `finish` reuses a copy already posted (marker with the plan's sha256, trusted commenters only), and a failed post keeps the old warning with `; durable copy FAILED: <why>`. Outside a cloud session, and for a local goal file, the output is byte-for-byte what it was.
  - **A doctor warning.** `/sigma-doctor` prints a `[WARN]` row when git ignores `.sdlc/plans/` and cloud runs look configured: `CLAUDE_CODE_REMOTE` is true or 1 in the doctor's own environment, or `SIGMA_TRUSTED_VERIFY_SHA256` is set. A laptop's doctor cannot see a cloud environment's settings and stays silent there.
  - **Measured / not measured:** offline against real local git and a fake issue, each clause of both guards broken on its own and seen red. No real cloud container, no real GitHub comment at the size limit.

- **A protection read that could not be completed no longer reads as "not protected" (#984).**
  - **Cause:** `work.py`'s `protection()` swallowed every failure of its two reads (the classic branch-protection API and the base's rulesets) and, when neither produced a requirement, reported "nothing is enforced on merge". A 403, a 5xx, a socket error or an unrecognised 404 therefore read as an unprotected base, and under `auto_merge: "always"` the merge went ahead with a WARNING.
  - **Fix:** each source now ends as a requirement, an answer of nothing, or unreadable. "Nothing is enforced" is reported only when both answered nothing: the classic read is HTTP 404 whose message is exactly `Branch not protected` (or a readable object that requires nothing), and the rules read is a JSON list with no counted requirement. When a source could not be read and no requirement was found, `protection()` raises `ProtectionUndetermined` and `merge()` stops under `protected` and `always` alike, before any arm or merge call, with `PR #N <verdict>, but protection could not be determined for <base> (<source>: read failed (<kind>)); ... merging it is yours to make (auto_merge: "<policy>")`. That ending already routes to `record review`. A requirement found from either source still reports `enforces`: the other source failing only undercounts.
  - **What changes for you:** `always` no longer merges when a protection read fails; it stops until the token can read both sources. The line names the source, its failure kind (`not_found`, `permission`, `rate_limit`, `server`, `transport`, never the failure text) and the lever: re-run `work.py merge` (a retry merges nothing until protection can be read; it does re-enter the gate, so a BEHIND branch can still be rebased and force-pushed, and once protection reads it merges), give the token read access to branch protection and rulesets (the line adds, only for a classic 404 that is not the `Branch not protected` answer, that a 404 `Not Found` was the classic answer for every token without admin rights measured), or merge by hand. Under `protected` the stop already happened, now with the honest reason. An empty classic reply, which used to read as an empty protection object (`or "{}"`), and a non-object one (`null`, `[]`, `42`), which used to read as not protected, are now unreadable. A classic 404 that is not the exact `Branch not protected` answer says so in the line (`read failed (not_found, HTTP 404; not the "Branch not protected" answer)`). `auto_merge: "off"` is unchanged and still makes no protection call.
  - **Measured (2026-10-28, read-only GETs):** the three classic 404 bodies on one endpoint (`Branch not protected`, `Branch not found`, `Not Found`) are told apart by message only; `rules/branches/<b>` answers `200 []` for a public repository with no rulesets. Two reads per merge, as before. (a) Reproduced on 2026-10-28 on a public sample repository, with a token whose permissions there were `admin: false, push: false, pull: true`: `GET branches/<b>/protection` answered HTTP 404 with the body `{"message":"Not Found",...}` (not `Branch not protected`), `GET rules/branches/<b>?per_page=100` answered `200 []`, and `GET branches/<b>` showed `"protected": false`. That shows what the endpoints answer to a token without admin rights; that token class is itself stopped earlier, by `merge_rights`. (b) Measured once and NOT reproduced, with a write-level token lacking admin rights on two private repositories on a plan without rulesets (names deliberately withheld): the classic read answered 404 `Not Found`, the rules read answered 403 with the text 'Upgrade to GitHub Pro or make this repository public to enable this feature.', and `GET branches/<b>` showed `.protected` false.
  - **Which tokens this stops under `always`:** `merge()` calls `merge_rights` first, so a READ or TRIAGE token ends at `PR #N opened — read access on this repo — a maintainer merges` (`triage access` for TRIAGE) and never reaches `protection()`; the token in (a) is stopped there, not here. What does reach `protection()` and now stops under `auto_merge: "always"`, instead of merging with a WARNING, is expected to be a WRITE- or MAINTAIN-level token without admin rights, and any token on a repository whose plan has no rulesets, because for them the classic read is not an answer (and on such a plan the rules read is refused too, as in (b)). On a repository whose plan has no rulesets, every PR under `always` now ends at the routed stop, and the only lever that works there is merging by hand: a plan limit cannot be fixed by token access. Under `protected` nothing new happens: that policy already declined to merge where nothing was shown to be enforced.
  - **Owner-reversible default:** the `always` stop is a policy choice and can be narrowed to `protected` only. In `merge()`'s `except ProtectionUndetermined` block, return the stop line only when the policy is `protected`; otherwise fall through with the guarded flag false and the exception text as the detail. That is a three-line change, after which `always` merges with the WARNING again, naming the unreadable source in the line. The tests that pin the `always` stop would change with it.
  - **Not measured:** maintain-level tokens; a write-level token on a plan that has rulesets (expected to read as (b), not seen); GitHub Enterprise Server; GitHub App and fine-grained tokens; the private free-plan CLASSIC 403 body (the 404 in (b) is what was seen), so how many installs `always` now stops on is unknown; the rules reply through a cloud session's proxy; a stopped merge's routing by a live orchestrator (the table in `skills/sigma-loop/references/landing.md` now lists both the `"protected"` and `"always"` spellings of the ending; `record done` refuses an unmerged PR in code either way).
  - **Not fixed here:** other readers of the classic API alone still mis-describe a ruleset-protected repository (`/sigma-doctor`'s no-branch-protection warning, the merge-queue strictness check, the public-tree and readiness tools). A rules list that was read but not understood (a recognised rule type with missing or unparseable parameters; uncounted types such as merge queue, required signatures, workflows) still counts as an answer of nothing, and a rules reply of exactly 100 items may be truncated (`per_page=100`, no paging).

- **A goal's own `verify_command` no longer silently voids the one-time verify approval (#2085).**
  - **Refused up front.** When the environment approval covers the repository's `verify.command` alone, `acceptance.py record` refuses a `--verify-command` (or a goal-file `verify_command:` line) it cannot cover, before it builds, posts or writes anything, and names the reason and the fixes. Nothing spawns when the variable is unset. The check reads the recording process, so it can wrongly accept (a shell without the variable); `loop.py verify` stays the authority.
  - **A named reason and the fix first.** `loop.py verify` and `loop.py red` report the new reason `goal-command` and lead with the clear gesture for a command the record holds (or the goal-file edit for a command the goal file declares), ahead of the git-local route. The text for every other reason, and for an unset variable, is unchanged byte for byte.
  - **`acceptance.py set-verify-command <sdlc> <goal> (--verify-command CMD | --clear)`.** Rewrites the one `verify_command` line of an existing record, atomically, only while no verify evidence exists; it refuses after a verify, and the operator's lever is removing `.sdlc/state/verify/<goal>.json`, rerunning the verb, then verifying. A byte-identical copy in the goal worktree is kept in step; a differing one is left alone with the `cp` line printed, and a rerun that changes nothing checks the copy the same way (never writing it), which is how a copy a crash left stale is found. A root record that git tracks is still rewritten, with one line naming the `git -C <root> checkout -- <path>` that clears it. One `note` row of hashes, never the command, is logged when the action log is on.
  - **A rewrite changes the record's sha256.** The ledger `acceptance` event keeps the old one and is not re-paired; verify evidence written afterwards carries the new one. `contract/README.md` keeps "format and version unchanged": no contract version bump.
  - **Measured on fixtures only; the run in a real cloud environment is unmeasured.**

## 1.0.24 — 2026-10-29 — the ledger publish path after the cloud-run release: one publisher at a time, an exit flush, a container id that ignores TMPDIR

- **The ledger publish path after #2076: one publisher at a time, a flush for processes that never go through `loop.py main`, a container id that ignores `TMPDIR`, and a retry pause that obeys the deadline (#2081).**
  - **One publisher at a time per checkout.** Every path that rebases, resets, aborts or creates the ledger worktree (`publish`, `pull`, `publish_receipt`, the re-root and `publish_entry`) takes one kernel `flock`, `.sdlc/state/ledger-sync.lock`. The loop's flush waits for it, inside its existing 90 s; the watcher's ticks, the Slack listener, `dag_lease` and `bootstrap` do not wait and report a deferral. A publisher no longer aborts another process's live rebase. The lock file names its holder (pid, verb, age) so a waiter can say who holds it; the kernel drops the lock with a killed process. The lock file is never written through a symlink (#708): a symlink at it, or a symlinked `state/`, makes every locked verb defer and nothing outside `.sdlc` is created or emptied. Where the lock cannot be made (no `fcntl`, as on Windows, or a filesystem whose `flock` is unsupported) it REFUSES by default: the publish verbs defer with a line that names the lever, and `SIGMA_LEDGER_ALLOW_UNSERIALISED=1` (or `true`, `yes`) lets them publish unserialised instead, with one stderr line saying so; the older locks in `sync.py` and `loop.py` still fail open there and are not changed here. A stale rebase that `git rebase --abort` cannot clear is now reported as NOT published, naming the rebase, instead of being published over. **Cost:** a waiter now queues behind tick callers that have no deadline of their own, so a hung git there holds every flush in that checkout until its 90 s ends.
  - **Entries recorded outside `loop.py main` are published as the process exits.** The first mark in a loaded copy of `loop.py` (normally one per command) arms one `atexit` hook that flushes every directory still marked, through the same gates as `main`'s flush (`work.py start`'s stale-resume, `/sigma-scope` assign, the liveness-prune CLI). The flush shares one deadline across all directories. SIGKILL, SIGTERM (what container teardown sends), SIGHUP and `os._exit` (the Slack listener's signal handler) run no exit hook (SIGINT does), so the flush does not cover a torn-down container: the entry is on disk and the next flush or watcher tick carries it. Marks are capped at 64 per directory, and the exit holds for about 135 s per loaded copy at most, arithmetic and not a measurement. Other entries-stream writers (hand-offs, cross-repo notes, spend approval and the like) still ride the next publish.
  - **The container id ignores `TMPDIR` (POSIX).** The id file now lives in `/tmp`, then `/var/tmp`, and every candidate is read before one is written. A non-POSIX platform keeps its temporary directory. **One-time token change on upgrade:** a container whose id file was in a `TMPDIR` other than `/tmp` reads its own earlier claim as another machine's until the lease TTL (default 12 h) lapses, or until `python3 loop.py release <sdlc_dir> <goal>` ends it. A file at that name that is not a regular file of this OS user holding 32 hex digits (a symlink, a FIFO, another user's file, bytes that are not text) is ignored, never read through or waited on. One token per container is not promised where a sandboxed shell can write neither directory (ticket T4).
  - **The retry pause obeys the deadline.** `publish_entry` no longer sleeps a jittered pause past its own deadline.
  - **Residuals, not closed:** a second append from one process while another's rebase runs can print `NOT published`, and after a publisher was killed mid-rebase the next publish's `git rebase --abort` discards an uncommitted entry in an already-tracked entries file (measured, git 2.46.2); a SIGKILLed holder can leave a live orphan `git`; `bootstrap`'s `init` is not under the lock; `publish_receipt` does not wait for the lock, so while another publisher holds it (an exit flush, up to 90 s) a receipt is deferred and the next run retries it (a bounded wait is a possible follow-up, not built); a platform that refuses the lock reads live (a fresh heartbeat) while nothing publishes, so look in `.sdlc/state/watch.log` and set `SIGMA_LEDGER_ALLOW_UNSERIALISED=1` or move the checkout to a filesystem with `flock`.
  - **Measured:** offline, real git, a local bare origin, macOS under load, and each guard was seen failing on the documented four-file command before its fix: a live rebase aborted by a second publisher; 15 of 18 processes saying `NOT published` for an entry that had landed; nothing on origin from a fresh process calling `_release`, `_record(..., "done")` or `work.py`'s stale-resume; four id paths for four `TMPDIR`s; a 2 s step ending 9 s late on a forced 10 s pause. **Not measured:** a real Claude Code cloud container, `flock` on its filesystem, whether its sandbox can write `/tmp` or `/var/tmp`, a real remote, Windows, the exit flush from a real `work.py start`.
## 1.0.23 — 2026-10-27 — a cloud run's claim, keep-alive and outcome reach the team ledger, and no machine releases a claim it cannot confirm is dead

- **A cloud run's claim, keep-alive and outcome reach the team ledger, and no machine releases a claim it cannot confirm is dead (#2076).**
  - **Publishing without a daemon.** With `ledger.enabled`, the loop publishes its own entries at the claim, at each lease renewal and at the outcome (`done`, `parked`, `failed`, the awaiting-merge hold, `release`). A fresh container with no `.sdlc/ledger` worktree gets one from origin through `sync.py init`, kept out of the code checkout's status; HEAD, index and working tree are not touched. The verbs only mark an entry and the outermost `loop.py` call publishes once after the verb returns, so no lock is held across the network. Every git call shares one wall-time limit (`SIGMA_LEDGER_PUBLISH_DEADLINE`, default 90 s) and a refused or timed-out push prints `ledger: NOT published (...)` and the run continues. `ledger.publish_on_write: false` keeps the old behaviour. A cloud session (`CLAUDE_CODE_REMOTE` true or 1) never starts the ledger watcher, and a worktree the loop made for itself starts none on a laptop either; `sync.py bootstrap .sdlc` is the enrolment.
  - **A keep-alive.** While a run holds a claim, `note`, `agent-start`, `agent-beat` and `verify` write a `lease-renew` entry at most once per a third of the lease TTL. The ledger reader extends a lease only for a renewal by the holder: the same actor, the same machine and a compatible run; a renewal dated more than 15 minutes ahead of the reader's clock is ignored. An older Sigma ignores `lease-renew` and keeps reaping, so upgrade readers first.
  - **Contract 1.5.0 (MINOR, approved on #393).** `lease-renew` is the twelfth entries kind. Rollout order: a consumer that validates entries against 1.4 must accept 1.5 before a writer on 1.5 reaches its ledger.
  - **A writer identity per container.** In a cloud session the host token is salted with an id that is the container's own, so two containers with one hostname and one pid are two writers. A laptop's token is unchanged.
  - **A reclaim needs origin's word.** `_auto_reclaim_stale_claims` releases a claim written on another machine only after a fresh, read-only fetch of origin's ledger branch still shows it expired, and then releases the claim origin shows. A failed read releases nothing. Origin is asked at most once per sweep and once per 5 minutes per checkout.
  - **Retries under contention.** Real-git publishes pause with full-jitter backoff between attempts; stub-driven callers never sleep.
  - **Measured:** offline, real git against a local bare origin. 16 clones publishing 3 rounds at once land every entry; the old retry lost 25 to 27 of 48 in the same race. **Not measured:** no controlled run has pushed the ledger branch from a real Claude Code cloud container; see [cloud sessions](docs/cloud-sessions.md#the-team-ledger-from-a-cloud-container-2076).

## 1.0.22 — 2026-10-27 — the phase-context budget is green again: the --land detail moved out of the files every goal loads

- **The phase-context budget is green again after 1.0.21 (#2075).**
  - **Cause:** `/sigma-goal --land`'s contract and picker detail had been copied into `skills/sigma-goal/SKILL.md` and the loop's `references/picking.md`, which the orchestrator and goal-slot contexts load by default. That pushed the goal-slot and orchestrator instruction bills over their committed ceilings, and `regression-control` refused the red baseline.
  - **Fix:** the detail now lives in `skills/sigma-goal/references/land.md`, which only a `--land` run reads. Each of the two files keeps a one-line pointer.
  - **Measured:** the ceilings are unchanged; goal-slot is 12436 of 12437 tokens and orchestrator 32386 of 32422.
  - **Two tests that were red on `main` since 1.0.21:** the context-trigger doc test read the wrong column of the run-modes table once `--land` added a column, and a link in the #2075 plan file pointed at the wrong relative path. A review file also named a retired internal prefix; it is reworded. All three are fixed; no shipped behaviour changed.

## 1.0.21 — 2026-10-27 — unattended runs that cost less and fail loudly: counted GitHub calls, a rate-limited read says DEGRADED, a resource guard that keeps killed verifies leased, host-config checks, /sigma-goal --land and one-time cloud verify approval

- **Approve the verify command once per environment, not once per checkout (#2066).** A fresh cloud container never has the git-local verify trust, so its goal stopped at `loop.py verify`.
  - The operator now sets `SIGMA_TRUSTED_VERIFY_SHA256` once in the environment's own settings, to the value `doctor.py verify-approval .sdlc` prints: a hash of the repository's `origin` `owner/name` and the exact `verify.command`.
  - It grants `loop.py verify` and `loop.py red` only, and only while every command they are about to run is the approved one. A goal that adds its own `verify_command` is still refused, and every other repository command still needs the git-local grant, which is unchanged.
  - Each of these refuses and is named on stderr and by `/sigma-doctor`, without printing the value: an empty, malformed or multiple value; another command or repository; a git-local `false`; a git location variable; a tracked host env-config file (such as `.claude/settings.json`) that names the variable.
  - Verify evidence records which source granted the run (`"trust"`).
  - Only the operator sets it: Sigma cannot tell who exported it, and no skill names it. Measured on fixtures only; the run in a real cloud environment is unmeasured. See [cloud environment setup](docs/cloud-sessions.md#cloud-environment-setup).

- **`/sigma-goal <N> --land` takes one named issue to a merged PR with nobody in the loop (#2065).**
  - **Selection** is the loop's own picker scoped to N: `loop.py next --land N`. N is taken only when `/sigma-loop` would take it. The rules, the per-issue filter, holds, lease, claim lock and board lane apply; the pick reads one REST issue, not the backlog list.
  - **No other goal is touched.** The pick runs none of the sweeps that write to other goals. The two overlay-clearing sweeps run for N alone. The one named exception is the ledger watcher, when the ledger is on.
  - **The run** then follows `/sigma-loop`'s own per-goal steps and landing path, by reference rather than as a copy. It has no gate pauses, and Plan-Review, review and verify still bind.
  - **Endings:** exactly one of merged, parked (reason on the issue) or failed (reason given), named in the final message.
  - **Refused up front** (exit 2): `--feature` or `--label` beside it, `next-batch`, a local-goals backlog, `work.enabled` off, and `work.auto_merge: off`.
  - **Picker messages:** a goal not taken ends with a `--land #N not taken (not started): <why>` line on stderr; a failed or rate-limited read of N is `DEGRADED <epoch>`, never `DONE`.
  - **Docs:** `docs/cloud-sessions.md` no longer says `require_review: approval` always parks in a cloud session; a trusted `sigma:approve` comment meets it (#1398).
  - **Measured on fakes only:** the scoped pick, and the landing gestures from PR open to `record done` with every GraphQL-shaped call refused. Unmeasured in a real cloud container.

- **A goal diff that removes or disables a monitor is flagged for the reviewer, advisory only (#1999).** `tamper_scan.monitor_changes` reads diff text already in hand and flags deleted files and net-removed lines on `MONITOR_PATHS` (hooks, CI workflows, the watcher and its timeout wrapper, the doctor, the two direct-`gh` ratchet baselines); `work.py merge` records a `monitor_touch` gate event (`pass`/`warn`, never `block`, fails open) beside `test_trust`, and the code-review and pr-review briefs list the touched paths. New `docs/threat-model.md` row TM-16: with branch protection off, CODEOWNERS is advisory. Measured: 13 new tests in `tests/test_tamper_scan.py` and `tests/test_work.py`, each clause seen red alone; scan cost on a large diff is not measured.

- **A rate-limited or incomplete backlog read now prints `DEGRADED <reset-epoch>`, never `DONE`; the loop waits once; a REST core reserve defers the background sweeps (#2023).** `next` and `next-batch` print `DEGRADED <epoch>` on stdout (the epoch is gh_quota's recorded refusal reset, else now plus its bounded primary default) and exit as `DONE` did; a genuinely empty backlog is still `DONE`. Every consumer of the token handles it: `run_loop` waits once via the new bounded verb `loop.py wait-degraded <epoch>` then picks again, and a second `DEGRADED` stops with `stopped: degraded`; `supervise_classify` sleeps until the epoch (30 to 1800 seconds); `chain.py` treats it as a `rate-limit` stuck pick, not an empty pick; `tools/onboarding_control.py` goes red with the reason; `SKILL.md`, `references/picking.md` and `references/stopping.md` say so. `gh_quota.py` records `remaining`, `limit` and `reset` per resource from the headers `conditional_get` already receives (no new GitHub call; unknown until a header is seen, and unknown defers nothing). Below a reserve of `gh_quota.rest_reserve_percent` of the reported limit, the auto-unpark sweep and the reconcile sweep defer and log the reason with the reset time. `/sigma-doctor` prints the recorded REST core and GraphQL allowance and reset ("not recorded yet" otherwise). PROVISIONAL defaults, owner to ratify: reserve 10 percent, wait cap 30 minutes. The merge-gating poll back-off (D-5) is not done; its cost is not measured. Saving or cost of the new path: only fake-runner counts in `tests/test_pick_degraded.py` and `tests/test_gh_quota_rest_reserve.py`; live saving not measured.

- **`/sigma-doctor` and `/sigma-loop` start report risky agent host configuration, read-only (#2032).** New `skills/sigma-doctor/scripts/host_config_scan.py` reads the project, user and installed-plugin configs of Claude Code, Codex and Cursor and reports one row per finding (file with the home shown as `~`, rule id, severity, fixed fix sentence) and one `not scanned` row per config it cannot read or parse; a host with no config has no row, never "clean". Rules, each its own function: R1 an allow rule granting a whole tool, R2 a hook or MCP command that pipes a download into a shell or runs from a world-writable path, R3 an MCP server from an unpinned package, R4 a literal credential in an `env` block (the commit gate's own secret rules, imported), R5 sandbox and approvals off (Codex both off, Claude Code `bypassPermissions`). Files are opened read-only and capped at 1 MB; no network, no subprocess, and no config value is ever printed or stored. Report only: it never blocks and never parks; `loop.py start` prints the findings once on stderr and continues. `docs/threat-model.md` gains TM-15. The rule set is provisional. Measured with `time.perf_counter`, median of 20 on this machine: 0.22 ms on this repository (empty injected home), 0.34 ms on a synthetic config with 100 permission rules and 20 MCP servers; not measured on a real user home or on Linux. `.cursor/rules` and `AGENTS.md` are presence only: reported as scanned (present), their content is not read. A config with a wrong-typed block (for example `mcpServers` as a list) yields no finding from that block and a `not scanned: unexpected structure` row, never an exception and never an echoed value; other files' findings are kept. More than 50 installed-plugin hook files add a `not scanned` row with the count beyond the cap; a scanner fault is one `scanner error` UNKNOWN row; `mcpServers` and `mcp_servers` are each checked.

- **A pick lists the backlog once per call, and asks GitHub whether it changed across calls (#2022).** `next` and `next-batch` run inside `GitHubSource.read_once`: each distinct backlog list (and the board read) is requested once and every held or skipped candidate filters that payload; a label write other than the claim's own drops it, an empty list is never reused by a retry (the #447 guard re-reads), and the claim now ALWAYS re-reads the chosen issue's labels (one single-issue GET per claimed goal) and skips it unless it still carries the goal label and none of in-progress / blocked / parked, so a goal another machine claimed or parked after the batch's one list is not claimed. Across calls each list page is requested through `gh_api.conditional_get` with its own stored ETag (`state/pick-backlog-etags.json`, at most 8 queries, atomic, any trouble reads unconditionally) and a 304 reuses the stored page; board (GraphQL) mode keeps only the within-call hoist. Pick order is unchanged (replay test, order captured before the change). Measured on a fake runner, 12 fixture issues: list requests 8 -> 4 for one `next` with 3 declined candidates, 24 -> 10 for a 4-slot batch; the claim re-read adds one single-issue GET per claimed goal (1 -> 2 for that `next`, 4 -> 8 for the 4-slot batch, the second read being `attach_at_pick`'s own); against the real repository: not measured.
- **The auto-unpark sweep stops re-reading comments it already has, and runs at most once per interval (#2021).** Each parked issue's comments are read once per sweep (the unpark, blocking and filing-cap passes shared three reads), and are kept in `.sdlc/state/auto-unpark-cache.json` keyed by the issue's `updated_at`: any change, including a new comment, forces a re-read. An empty read is never kept, because a failed read also comes back empty. The cache is pruned to the current parked set and capped at 500 entries; a corrupt or unwritable cache or stamp just means a re-read. An applying sweep (the loop's pick and `chain.py`'s direct call) now runs on the first pick of a session and then at most once per `discovery.auto_unpark.interval_minutes` (default 10, provisional pending the owner; `0` sweeps every pick); a dry run and the `auto_unpark.py sweep` verb are never gated. Measured on a fake runner only: a 20-parked-issue sweep went from 86 requests (40 of them comment pages) to 46 (20), and an unchanged second sweep from 85 to 5 (0 comment pages); not measured against a real repository. The config note that claimed two list calls per pick is corrected.

- **Reviewer phases never resolve below a floor tier under `model_selection: auto` (#2020).** `predict.py resolve-phase <phase> <tier>` floors plan-review, review and pr-review at `model_selection_reviewer_floor` (default `sonnet`) via one seam, `phase_tier`; signals can raise a reviewer, never lower it, and `model_selection_max_tier` still wins. `off` or an absent key is unchanged. The init template now ships `model_selection: auto` for new installs only; existing configs are untouched. Saving: not measured.

- **A verify whose wrapper is killed keeps its lease while its command runs (#1917).** Measured first: after `kill -9` of the wrapper, a second verify WAS admitted while the command's child was still alive (the lease followed the dead wrapper pid alone), by `tests/test_resource_lease_group.py`. `bounded_run.run_group` takes an optional `on_group(pgid)` callback, `resource_verify.run` uses it to record `group` in the lease, and `resource_lease._stale` keeps a lease while that group has a live member (signal-0 probe only), reclaims it when the group is empty, and always reclaims at the ttl. A lease without a group keeps the old pid rule. Measured on macOS with a real wrapper and child; not on Linux.

- **The resource guard records who held the memory when the machine went critical (#1914).** On the sample that turns `critical` after a non-critical one (not on every critical sample), and when a verify is shed, it writes `incidents/<utc-stamp>-<n>.json` in the resource state folder by tmp file and atomic rename: the largest processes by resident bytes with pid, parent pid, age, working folder and a command line cut at 200 characters after the existing scrubber. No environment is read or written. A file is capped at 64 KB (the process list is trimmed and `truncated` says so), the folder keeps the 20 newest, a shed incident names the lease id, and a failed write is swallowed. `log.py slots` appends `incident <age> ago: <path>` for the newest file under an hour old. Measured only against a faked 600-process table, not on a loaded real machine.

- **`/sigma-doctor` reports the plugin install scopes and whether the resource guard is present (#1913).** One `plugin scope: <scope> <version> (<path>)` row per install record; two scopes at different versions WARN naming both and the `claude plugin update sigmaloop@sigmaloop --scope <older>` command (compared as version numbers, so 1.0.9 is older than 1.0.10); no readable install registry is UNKNOWN, never OK. `resource guard present` FAILs, naming 1.0.16 as the first release that ships it, when the plugin root doctor runs from has no `resource_guard.py`; `hooks/session_start.sh` adds one line pointing at `/sigma-doctor` in that case (an accelerator; the doctor row is the check on every host). Doctor rows may now carry a `level` word (`WARN`, `UNKNOWN`, `FAIL`) printed in place of `MISSING`. Measured on fixtures and on a copy of the plugin root without the guard.

- **GitHub calls are counted by component, and cost is readable per goal and per lane (#2019).** Each `gh` call Sigma spawns is counted at the runners (`sources._run_gh`, `gh_api._default_run`, `run_gh`, `bounded_runner`), failures included, under the innermost `gh_calls.component(...)`, else `SIGMA_GH_COMPONENT`, else the script name; the auto-unpark sweep is attributed to `auto_unpark` even on its `run=None` path. Only counts per hour, component and class (`rest`, `graphql`, `search`) are written, to `.sdlc/state/gh-calls.jsonl` (rotates at 1 MB, write failures swallowed). `loop.py gh-calls-report <dir> [--hours N]` and `loop.py cost-report <dir>` are read-only; the cost report sums the `phase` end rows already in the action log per goal and per `lane:`, and says `not measured` where no phase was priced. No baseline is claimed: it stays not measured until a one-hour 5-slot run exists.

- **A release on an issue Sigma claimed is no longer a hard stop, and the hard-stop park is typed (#2063).** With `rulebook.hard_stops.enabled`, releasing a claim on a human-filed issue that still carried only Sigma's in-progress or blocked label parked it as "an issue Sigma did not create or label", and the park had no `sigma-qkind` line, so it counted as `unknown` and the not-ready gate stopped the run. `release` now treats Sigma's own claim or block label as Sigma's own (no other write does), and the guard's park states its question, points at `/sigma-unpark` and carries `sigma-qkind: needs_decision`. The applier already opens no ask for kind `unknown`. Measured on fixtures only.

- **A filing-cap re-arm the counter cannot record is put back, and the same pick no longer starts a re-armed goal (#2058).** With `ai_filed.on_cap: "defer"`, the auto-unpark sweep used to arm a park and then ignore whether the counter recorded it, so a counter that could not be written let later passes arm past `max_per_goal` and `max_per_run` without a word. Such a re-arm is now put back to `sdlc:parked` (its card to Parked), reported as a failed `count` action, and the rest of the pass is skipped; if putting it back fails too, its ledger entry says it is not counted. `result["unparked"]` now includes the re-armed goals, so `loop.py`'s pick holds them back for one call like any other unpark. A raise in the re-arm step costs that pass only. Measured on fixtures only.

- **A unit view of the dependency map (#2056).** `dag.py report --feature <unit>` (markdown or `--json`) and `dag.py html --feature <unit>` show one unit's open members, each with its open blockers, and every open blocker outside the unit as labelled outside context; an unknown unit exits 2 with one line naming the known units, and `/sigma-dag` gains `--feature` and an `argument-hint`. Measured on fixtures only.

- **A filing park caused only by the count cap can wait for the counter, not a person (#2040).** New park kind `filing_cap` for a per-goal or per-run count park (depth, deny-list and unreadable-counter parks keep their kinds), with a `sigma-filing-goal:` line so the sweep can re-count it. `ai_filed.on_cap` accepts `defer` (default stays `park`, PROVISIONAL, owner to ratify): the auto-unpark sweep then re-arms such parks highest priority first within the room the counter has, bounded by `max_per_run`, each re-arm counted, ledgered and commented once. The unpark review asks to arm it instead of asking about a blocker. Measured on fixtures only.

- **A filing-cap park now names the limit and the count, or the unreadable counter and its lever (#2039).** `Parked at filing:` says `per-goal cap: N of M` with `ai_filed.max_per_goal`, or `per-run cap: N of M` with `ai_filed.max_per_run`; an unreadable counter parks with its own reason naming the counter path relative to `.sdlc` and the lever (repair or remove that one file), and `bump` still never overwrites it. A lowest-priority eviction names the per-goal cap that caused it, and the `/sigma-doctor` row for an unreadable counter uses the same words. Measured on fixtures only (five-filing goal, two-filing run, a corrupt counter file), not against a live run.

## 1.0.20 — 2026-10-22 — the dependency map's pages show assignees and the work that waits; one-run rebuild, titles without a hand-made file, deps review sheets, unmark and a direction-aware two-way flag

- **A dag page says why the assignee filter is not applied, truthfully (#1997).** A page is drawn for no runner, so the map-life note now says so when the members' nodes do carry assignees, and keeps the no-assignees reason only when none does. Measured on fixtures only.
- **The map keeps the assignees, priority and life of an open outside issue (#1994).** An issue named by an edge but carrying none of the five list labels (a checkpoint issue, say) was drawn with an unknown assignee, no priority and no life, although its one read already held them; `dag_collect._outside` now keeps them from that payload, so the index's assignee filter shows it under its real assignee. Zero extra calls (a rebuild makes the same reads); a closed or merged outside node gains no field. Measured on fixtures only.
- **A chain plan read from the map now applies the assignee filter from the map's node assignees (#1993).** The forecast no longer says the map holds no assignees: with a filter configured it filters by each node's stored assignees; a member whose node has none (an outside node, or a map older than assignees) is read as not the runner's and counted in a note; a map with no assignees on any member keeps a note with the true reason (and a chain small enough for the live read is still planned live then). The live path's output is unchanged. Measured on fixtures only.
- **`deps.py report` tells a misread dependent from a two-way wait (#1995).** The other issue's own text now decides the direction: a weak ref whose text says it waits on the goal gets `likely-dependent: true` (the sheet says it probably waits on this goal and the weak read is likely the wrong way round) instead of `reverse`, an edge keeps `reverse`, a closed ref is not reverse-read and is counted in `reverse_skipped_closed`, and the reverse read alone counts `prerequisite` phrasings; the edge parser is unchanged. Measured read-only on one private backlog's 63 P0 and P1 goals: the four refs #1990 had flagged `reverse` read `likely-dependent`, nothing is flagged two-way wrongly, and closed refs are skipped.
- **`deps.py report` takes `--label` more than once and `--sheet` prints a review sheet (#1991).** The labels give the union of open members once, ordered by number; the sheet lists per goal its non-edge refs (comment-edge, then weak, then mention) with snippets and a tally of the edges, says it is a review aid and that only `mark` writes. Without `--sheet` the JSON lines are unchanged. Measured read-only on one private backlog: 63 open P0 and P1 goals in one command, 257 s.
- **`deps.py report` flags a two-way wait and a quoted marker (#1990).** Each blocking ref is read once more and gets `reverse: true` when that issue also names the goal with a blocking phrase (at most 10 extra reads per goal, the rest listed in `reverse_unchecked`), and an explicit body edge whose sentence names a slice or `#M` as carrying the marker gets `quoted: true`. Advisory only; `mark` is unchanged. Measured on fixtures only.
- **`dag.py titles` gives the HTML pages titles without a hand-made file (#1987).** It lists open issue titles over REST (one call per 100 issues, at most 50) and atomically writes `.sdlc/state/dag-titles.json`, keeping only map members and carrying a closed member's title over; `dag.py html` reads that file, still makes no GitHub call, lets `--titles` win, and names the file on the page when it is older than the map. The skill card runs `titles` before `html`. Titles are never stored in the map. Measured read-only on one private backlog: 399 open titles in 5 calls, 6 s.
- **`deps.py unmark` takes a wrong `Blocked by` line back (#1989).** It removes the canonical `**Blocked by:** #N` line(s) from the goal's body (an edge written in prose is reported and left alone), drops the edge from the stored map and leaves a note with the reason; `ABSENT` writes nothing, and a foreign issue is refused like `mark`. Measured on fixtures only.
- **`dag.py html --goal N` also draws the work that waits on N (#1986).** The page adds N's open dependents, transitive, to the right of N and muted, edges tagged as waiting on N, with the count of open issues waiting in the heading; at most 40 are drawn and the left-out count is written on the page. The prerequisite half is unchanged. Measured read-only on one private backlog: a stuck root's page says 19 open issues wait on it, matching `dag.py stuck`.
- **`dag.py rebuild` reads every outside number up to a hard cap (#1988).** It reads up to 500 by default, `--outside-max N` sets the number, and anything over the 2,000 hard cap is clamped and said so; the periodic refresh keeps 25. The report prints `unread N` and, when N is not 0, the exact `dag.py rebuild --outside-max` to run. Measured read-only on one private backlog: `unread 0` after one rebuild (83 outside reads, 64 s), where 1.0.19 needed four runs.
- **The goal-review feature-ification stamp runs inside the filing scope (#1992).** The snippet's `append_to_body` loop is wrapped in `filing_park`, so with hard stops on an epic-only ticket (not Sigma-owned by label) is stamped instead of raising; a foreign issue is still refused. Tested with a fake source; the end-to-end run is unmeasured.
- **`deps.py mark` on an issue Sigma did not create or label now prints REFUSED and writes nothing (#1984).** It asks the read-only Sigma-issue check before any write, so there is no body line and no park; the reason names the two ways forward (write the `Blocked by:` line by hand, or give the issue a Sigma label first). `append_to_body` is guarded like `note`. Measured on fixtures only.
- **dag html shows assignees; the index sorts and filters (#1982).** The stored map keeps each member's assignees from the listings the refresh already reads (an old map reads as unknown, never unassigned); chain pages show them in the node and the panel; the index shows each chain's top priority and assignee set and sorts and filters by inline script. A login is scrubbed text, never a link. Measured read-only on one private backlog: every listed issue (399 of 482 nodes) carries its assignees, and the index sorts and filters its 36 chains.
- **`define.py open` creates and lists the unit label on the configured repository (#1983).** Both `gh label list` and `gh label create` now carry `-R` with `discovery.github.repo` instead of gh's default repository, and the label step refuses, naming that key, when it is unset; `--remote` still chooses only where the branch is cut.
- **goal-review runs the quality check and rejects on it (#1781).** Step 1 runs `goal_design.py quality` on the design and reports its lines verbatim; a failed check is a REJECT ground naming the category; an `open: D-n` row is bucketed through its Doubt id. Prose only: the REJECT depends on the reviewing model following it, `mark-designed` does not refuse, and the end-to-end review is unmeasured.

## 1.0.19 — 2026-10-21 — fixes from rolling 1.0.18 out: verify on vitest 2.x, stranded ledger entries, a per-account GraphQL budget and Chain read fixes; /sigma-dag and one team map on the ledger branch; upkeep host login; the loop session's own model

- **Upkeep host login is proven with a real model, and runs in the CLI's restricted mode (#1979).** Host mode builds no OS wall (on macOS the wall denies the keychain that holds the CLI's login); every session no wall confines runs with `--restricted`, `--tools Read,Edit,Write,Glob,Grep`, `--strict-mcp-config`, an empty `--setting-sources` and `--disable-slash-commands`. Measured with the real CLI: `--allowedTools` alone removed no tool (an unwalled session ran a shell and read and wrote outside its copy); with the restricted set it logged in on its own login, had no shell, touched nothing outside its copy and loaded no instruction file. The dropped-line check no longer refuses an edit/edit conflict's merged line: a line a side wrote where the other side changed the same base lines is kept when every word it introduced survives. One real-model run on a throwaway repository resolved, proved, reviewed and pushed a two-sided conflict and released the parked issue (`docs/launch/evidence/upkeep-host-login-run.md`). The doctor probes host mode without a wall and names restricted mode; the pass note names the level that resolved.
- **A docs-only goal inside a unit is still docs-only (#1970).** The unit registry under `.sdlc/features/`, which every unit goal now commits, counts as documentation for the `none:` test-first exception, so such a goal reaches `work.py pr` without `--no-tests`. Found by the release validation on a throwaway repository.
- **A listed file's union keeps each side's new lines where that side put them.** `upkeep.conflicts.union_paths` used to append the other side's additions after the end of the file, which broke a list such as a registry of codes; additions now stay in the gap of the base where each side wrote them (ours first in a shared gap). Found by the release validation.
- **Sealed tests: the `pytest --version` probe overrides the repository's `addopts`.** pytest 8.4 parses `addopts` even for `--version`, so a repository whose `addopts` names a flag the runner lacks made the seal refuse as runner-unusable before its own `-o addopts=` override applied.
- **The doctor's `dag map` row and `dag.py report` say where the map came from, how old the shared snapshot is and who refreshes it (#1959).** With the ledger on they add `source ledger|local, snapshot 5m old built by <token>, lease held by <writer> for 12m (this machine refreshes)`; the row also fails, with the `refresh --force` fix, when the snapshot is over three TTLs old, no unexpired lease exists and the loop or watcher is live. Read-only, local files only; a slow but live holder is not failed (provisional, owner to ratify). MEASURED: offline real-git fixtures only.
- **Upkeep can union named files, and a same-day heading added by both sides stays one heading (#1968).** New optional `upkeep.conflicts.union_paths` (a list of repo-relative file names, default empty; a wrong type turns the upkeep block off like every other key): a listed file whose two sides only add lines is unioned line by line (base order kept, ours then theirs, duplicates collapsed), while a listed file with an edited or removed line, and any unlisted file outside the recognised append-only shapes, still parks. When both sides add the same new `## YYYY-MM-DD ...` heading with different bullets, the merged section now holds one heading with both bullet sets.
- **Only one machine per repository reads the dependency map from GitHub per TTL (#1957).** With the ledger on and `discovery.dag.mode` not `off`, a due refresh first takes a lease (`dag/lease/<writer>.json` on the ledger branch, TTL plus a margin of 5 minutes or 10 percent) or folds the snapshot in with no GitHub call when another machine holds it or the snapshot is younger than the TTL; a dead holder's lease lapses and the next machine takes over, and `dag.py refresh --force` and `dag.py rebuild` still read and take the lease. `sync.py publish` pushes a lease-only change. With the ledger off nothing changes. Margin is provisional for the owner. MEASURED: on the test scenario (two machines, 60 minute TTL, two hours) 4 collections before and 2 after; NOT measured: the live number across real machines.
- A map save names its history cut by file sizes (`stat` only), not by reading the whole ledger history, and a reader applying entries after the cut no longer skips a record published late with an older stamp; add, remove, add of one edge under an unmoved `updated_at` keeps all three records (#1967).
- Upkeep's mechanical level also unions two-sided additions under `## YYYY-MM-DD ...` headings (a decision-record index), keeping both sides in date order; any edit or removal still parks (#1949). The optional `union_paths` key followed in #1968.
- **Every map history record has an identity, so a change two machines both saw is counted once (#1958).** Records now carry `u` (the source issue's `updated_at`) and `id` (a short hash of the event, its numbers and `u`; an old record without them gets the same id computed on read, from its own stamp when it has no `u`). `dag_history.read_all` and `dag.py history --all` apply each id once; the ledger snapshot `dag/map.json` records `history_through`, the newest id it includes, and `read_all(root, after=...)` applies only later entries. DAG.md was already unchanged by duplicates (edges are a map, completions a set). MEASURED: offline fake writers and a real local ledger only; no multi-machine run.
- Upkeep level 2 keeps the resolver's refusal reason whole up to 240 characters, so the macOS host-login fix command (`claude setup-token`) is no longer cut mid-word in the report.
- **The PR `work.py pr` opens is titled after the goal, not the last fix-up commit (#1014).** The title is the subject of the branch's first commit that is not a work-in-progress, merge or fixup commit, with `(#N)` added when the goal reference is missing so the squash template keeps it. It is chosen once at PR creation; an existing PR is never retitled. History already on `main` is not rewritten. MEASURED: tests on a real git fixture branch and the fake-gh seam only.
- **Upkeep host login can log in on macOS (#1963).** Host mode now passes `USER` and `LOGNAME` (without `USER` a logged-in CLI reads as logged out) and hands the walled session the CLI's `CLAUDE_CODE_OAUTH_TOKEN` when the watcher has it, so `~/Library/Keychains` and the gh configuration stay denied. A unit with no login parks naming `claude setup-token`; the doctor probe already runs inside the wall. MEASURED: fake-CLI tests only. NOT measured: a real `claude auth status` inside the wall on macOS (owner-run).
- **The applier's heartbeat and sync cursor no longer appear in `git status` (#1938).** `applier-heartbeat.json` and `sync-cursor.json` are written to `.sdlc/state/autonomy/` (git-ignored) instead of `.sdlc/autonomy/`; asks and the spot counter stay where they were. The cursor falls back once to the old file when the new one is absent; the heartbeat has no fallback, so the doctor reads a tick as dead until the next tick writes the new file (provisional for the owner). MEASURED: temp-repo tests only.
- **The effort axis applies the tier axis's safeguards for `high` (#1950).** A title hit still wins on one occurrence; a body-only hit needs two or more; a match inside a code span or a path-shaped token never counts; the `low` rules are unchanged. `predict.py why` prints a second line `effort=<e> in=<title|body> hits=<n> signal=<s>`; the first line is byte-identical. MEASURED before the change, on two private repositories: 56 of 179 goals in one operator's week resolved to high effort and 34 of those (61%, 19% of all goals) only through one body word or a code span, which now resolve medium. NOT measured: live reasoning spend after the change.
- **The dependency map rides the ledger branch as a snapshot, and `DAG.md` is built from it (#1956).** With the ledger on and `discovery.dag.mode` not `off`, every map save also writes `dag/map.json` (the same closed-vocabulary fields plus one host token) in the ledger worktree, `sync.py publish` pushes it even when it is the only change, and `DAG.md` takes its chains, stuck roots, cycles and counts from it, with `Built by` and `Snapshot age` lines ("Completed this month" still comes from history). A missing, damaged or older local map now loads the newer ledger snapshot; `dag_store.load_with_source` names which one. With the ledger off nothing changes. MEASURED: offline fake and real-git tests only; no run across real machines.
- **`label_drain.py plan` no longer trusts a listing that may lag a label write (#1943).** When the label listing is empty, or its newest issue was updated under 60 seconds ago, `plan` pauses `SIGMA_LABEL_LAG_WAIT` seconds (default 3, 0 allowed) and reads the listing once more, merging both reads by issue number; the plan gains a `lag` field and a note line when this applied. Older listings are read once with no wait. MEASURED: offline fake-transport tests only; the real listing delay is not measured.
- **`/sigma-dag` and `dag.py report` read the dependency map in one report (#1954).** `dag.py report [--goal N] [--md|--json]` prints the stored map's state, the doctor's freshness and shadow lines, stuck chains (most freeing first), active chains, cycles, chains completed this month and where the files live, from local files only (no network, nothing written); with mode off, an unwritten `discovery.dag.mode`, no map or a stale map it prints one line with the exact fix. `--goal N` is the chain behind N; the skill also runs `dag.py html`. MEASURED: the new tests run the report with every subprocess call made to fail and compare the file tree before and after.
- **The loop session's model is chosen, shown and checked (#1951).** New config key `loop.session_model`: the supervisor passes it as `--model` when `SIGMA_CLAUDE_CMD` is not set (default `sonnet` under `model_selection: auto`, no flag otherwise; an explicit command is never rewritten; an invalid value exits 2). `/sigma-doctor` gains a `loop session model` row and session start a warning line when the session's observed model is priced above every dispatched tier; a host with no transcript says so. Docs: `docs/running-the-loop.md`. MEASURED: temp-dir tests with fixture transcripts only.
- **The watcher honours `watch.stop` within seconds, not a whole interval (#1937).** `watch_daemon.py` now looks for `state/watch.stop` every 5 seconds while it sleeps between ticks, so a stop exits within about 5 seconds plus any tick already running (each call capped by `SIGMA_WATCH_CALL_TIMEOUT`); before, a stop raised mid-sleep waited out the remaining interval (570 s seen). MEASURED: fake-clock tests only; not run against a live watcher.
- **A docs-only plan reaches `work.py pr` without `--no-tests` (#1942).** The plan phase always writes `## Tests`: pytest selectors, or the single line `none: <reason>`. With `verify.enforce`, `none:` is accepted only when every changed file is documentation (`docs/`, `.sdlc/`, `.md`, `.txt`, images) and the reason is published in the PR body; a code change, an empty diff, or a mixed section is still refused. MEASURED: fake-gh tests only.
- **`deps.py report` reads a whole label or chain in one process (#1944).** `deps.py report <sdlc_dir> --label <label>` and `--chain <N>` print one single-goal report line per member, ordered by issue number, taking members from the label drain's scope check and REST listing and from `chain._resolve` (no second walk, no chain record written). An unreadable member prints an `error` line and the exit code is 2. The listing carries no comments, so each member is still one in-process `_read_issue`: one process, not one read. MEASURED: process count by fake-source tests only; no timing claimed.
- **A landed goal's registry update rides the goal's own commit; the root checkout stays clean (#1941).** `work.py start` now makes the pick-time membership write in the goal's worktree instead of the root checkout, so `git pull --ff-only` in the root works and a goal that never lands writes nothing shared. A shard conflict between two goals of one unit is rescued by taking upstream's shard and re-recording the goal (registry paths only; any other conflict aborts as before). A root already dirty from an earlier version still needs the `docs/branching-model.md` section 15 gesture. MEASURED: real-git fixture tests only.
- **An epic-shaped issue with no upper-tier label is no longer armed as a goal (#1948).** New `promote.epic_shaped(title, body)` flags a title that starts with `EPIC` or a body with a Slices / Children / Child issues / Sub-issues heading over a list naming at least two issues; `promote.py apply` and `migrate-confirmation` refuse such an issue (no label write) and name the way out (add the `epic` label, or reword), `label_drain` reports it as `upper-tier`, and `/sigma-doctor` warns with up to 10 numbers and a count of the rest from one capped list read. The `epic_label` config key is deferred and provisional for the owner. MEASURED: offline fakes only; the doctor row reads at most 200 newest open issues and says so when capped.
- **Recorded decisions no longer commit onto the default branch (#1947).** `decision_store.publish` now returns `reason: default-branch` and the one command instead of committing on the default branch (origin's `HEAD`, else `main`/`master`), so `git pull --ff-only` keeps working; `decision_store.py publish <state-folder> --branch` writes the evidence paths onto the local branch `sigma/records` without moving HEAD, the index or the working tree, and never pushes. The branch choice is provisional for the owner. MEASURED: temp-repo tests with a local bare origin only.
- **Chain's `@me` login lookup sends an explicit GET (#1934).** Both `gh api user` call sites now pass `--method GET`, so the read-only guard accepts them and the assignee filter resolves. MEASURED: fake-gh tests only.
- **Chain reads three more dependency wordings (#1940).** `chain_waits.py` now reads slice-code chains (`S2a, S2b and S2c must precede S2d`, only when every code has its `(#N)` in the same text) and `S4b on S4a (#N)`, `waiting on #N` and `#N gates #M` in trusted comments, and `the story #N waits on` at a clause end, each as an unconfirmed wait that the sheet asks about, never an edge; a slice code with no issue number and a ruling named in words stay documented limits (`docs/chain.md`).
- **Chain plans in one session share a short-lived on-disk read cache (#1936).** New `chain_read_cache.py` keeps each member's body and newest comments in `.sdlc/state/chain-reads.json`, keyed by issue number and the issue's exact `updated_at` (from the issue the live closure holds, or the stored map's node); a hit needs equal non-empty stamps and an entry at most 900 seconds old, so an edited or newly commented issue is read again. Bounded at 400 entries and 8 MiB, written atomically, fail-open (a missing, corrupt, wrong-version or unwritable file reads as empty and never fails a plan); `chain.plan` loads and saves it once, and the optional `disk` argument of `chain_waits.collect`/`attach` leaves behaviour unchanged when absent. MEASURED: on the offline scratch scenario a second plan is 7 GitHub calls against 9 (the fake's call log). NOT measured: the saving on a live repository.
- **`take it over` assigns the runner named by `plan --forecast --as`, not the login that planned (#1935).** The record keeps `runner` (the `--as` login) and `planner` (the planning login, only when different); `arm` assigns the runner and each elsewhere question says who planned for whom. MEASURED: the fake-gh tests only; not run against GitHub.
- **An empty backlog builds a usable, empty dependency map (#1933).** When every label list reads fine and all come back empty, the refresh now publishes a map with 0 nodes and no `last_error` instead of keeping the old file with `EmptyResult`; a failed list still keeps the old map, and an empty goal list beside non-empty others is still `EmptyList`. `dag.py show` and `chain.py plan --longest` say "nothing to plan" (exit 0) for it, and the doctor map row is OK. A mistyped repo or label that returns nothing now replaces the previous map, which is the stated behaviour.
- **Upkeep agent level can run on the host login: `upkeep.conflicts.agent.login: "host"` (#1946).** Default `"scrubbed"` is byte-identical to before. In host mode the resolver, the reviewer and the logged-in preflight use the watcher's own `HOME` and `CLAUDE_CONFIG_DIR`; every other wall stays (edit-only allowlist, network prefix, timeout, caps, no git/gh/ssh credentials). `model` and `reviewer.model` are now capped at the repo's `model_selection_max_tier`. The doctor rows read "host login: logged in as <account type>" and print no credential. New "turn on agent resolution" section in `docs/upkeep.md` and `docs/upkeep-part-b.md`; the recorded real-model run is owner-run after landing.
- **Verify exports `VITEST_MAX_FORKS` and `VITEST_MAX_THREADS` only to vitest 3.x or later (#1931).** vitest 2.x collects no tests when either variable is set, so a verify on a 2.x install failed for every goal. `resource_verify.vitest_accepts_grant` reads `node_modules/vitest/package.json` at or above the verify root: major 3 or later gets the grant; 2.x, absent, unreadable or unparsable gets neither variable. The pytest grant is unchanged. MEASURED: the stub-install tests only; vitest 2.1.9 aborting is taken from the issue's observation, not re-run here.
- **GraphQL quota is budgeted per account, a wait reads the refused response, and the label check is REST (#1939).** A new `gh_quota.py` keeps one shared bucket file (`gh-graphql-bucket.json`, in the user state folder, outside every repository): one point per 2 seconds up to a burst of 20, plus a hold written from the last refusal so every watcher on the machine stops together. A wait is read from the refused response's `X-RateLimit-Remaining`, `X-RateLimit-Reset` or `Retry-After`, never from `/rate_limit`, and a secondary limit is named as one (the doctor board row says "secondary limit" and when to retry). `GitHubSource.label_exists`, and so the pick and `label_drain plan`, now asks one REST `GET labels/{name}` and succeeds with GraphQL refused. Unmeasured against a live secondary limit; the tests use fakes. See `docs/label-drain.md` section "GraphQL budget".
- **A stopped writer's ledger entries file is published and no longer defers a pull (#1932).** `sync.py publish` now also stages entries files named `<actor>-<host>.<pid>.jsonl` with this machine's host token and a dead pid (never a live pid, another host's file or a legacy pid-only name), and the watcher runs one bounded `sync.py publish` as it stops. MEASURED on real git fixtures: the dirty dead-pid file blocked `pull` before and `pull` succeeds after; each clause (live-pid, host, sweep-in-the-early-return, shutdown publish) was broken alone and its test seen red. UNMEASURED: a kill -9 of a real watcher (covered only by the next publish's sweep), and fleets with many stale files.
- **Design artifacts carry a `Quality requirements` section, with the rules, the lane paragraph and pinning tests (#1780).** Slice 2 of the epic whose slice 1 added the `nfr-bank` and `quality` verbs (#1779). Both skeletons list the heading after `Functional requirements`, the artifact reference states the row forms, lane rule, evidence form and STRIDE table, the in-brief rules gain a quality-targets line, and new tests fail if the two skeletons or the engine's heading list differ. This is prose and contract only: a failed `quality` check becomes a REJECT only because the reviewing model follows review prose that a later slice writes, the check is form, not truth, and the token cost of answering is unmeasured.
- **Sealed-test controls, suite-growth ceiling and a retire lever: `work.py seal-retire` (#855, slice 5 of #558).** `seal-retire <sdlc> <goal> --reason "<why>"` writes a tombstone `state/sealed/<goal>.retired.json` (reason, time, last file hashes) and then deletes the live seal record, so a maker can fold the sealed tests into the owner test file and commit it; a crash between the two leaves the goal sealed and the verb re-runnable. It works with `gates.sealed_acceptance.enabled` off, appends an action-log row, exits 0 / 2 (usage) / 4 (refused), and never touches the test files. It is the same record-delete disarm as the D-11 ceiling, now recorded: the sealed agent can run it too, so it is evidence, not prevention. `goal_state_prune` now prunes the tombstone with its goal. `docs/sealed-tests-controls` records each guard clause broken alone and the test seen red (29 rows; row 29 NOT CLAIMED), new tests for six clauses that had none, and a derived bound of at most 14 files per sealed goal. MEASURED: the red-by-clause runs, on a hand-built seal record. UNMEASURED: PC-10 (extra agent runs and cost per goal) and the end-to-end seal, because `seal-tests` refuses on this host (no `claude` breaker route, #537); real per-goal suite growth and verify-time, because zero sealed goals exist.
- **`work.py seal-tests`: an author-blind breaker writes the acceptance tests (#853, slice 4A of #558).** Off by default (`gates.sealed_acceptance.enabled`, inert and exit 0 with it off). After an approving plan-review it builds the breaker brief from the acceptance record in the main checkout, runs the breaker in an empty temporary directory in a process group that is killed whole on timeout (`review.timeout_seconds`), validates the file blocks it prints (AST parse, paths confined to `tests/acceptance/<goal>/`, names `test_acc_<goal>_AC<n>_*.py`), writes them from Python into the goal worktree and seals them through `sealed_tests.seal` (each test must fail on the base commit). It refuses with a named clause: a host with no breaker route (a Claude Code host: there is no `claude` entry, #537 is not built), a non-pytest or undeclared verify command, a missing or stale plan-review, a non-actionable criterion (reported by name), a fourth breaker run (cap 2 re-seals), a re-seal once implement has started, an unattended first run without a recorded spend approval (one approval covers up to 3 runs, and only the first run is consulted: an attended first run means later unattended re-seals are not), and a test that passes on the base commit. Exit codes: 3 for a precondition checked before any spawn; 4 for re-seal-after-implement, no route, the cap and an unreadable attempts counter (all also checked before any spawn, nothing spent) and for the spend, runner and seal clauses at spawn time (the counter has advanced). The re-seal-after-implement guard is blind when the action log is off or unreadable. Concurrent runs for one goal are not serialized, so the cap can be exceeded by the number of concurrent runs. A nonzero breaker exit now carries a bounded tail of its stderr in the refusal. New: `reviewer.resolve_breaker` and a separate breaker host table, `breaker_run.py`, `seal_tests.py`, the attempts counter `state/seal-attempts/<goal>.attempt` (pruned with the goal), an `ENFORCEMENT_GATES` row. NOT delivered here, and the story is not closed: returning a non-actionable goal to plan (AC-5), `--no-seal`, the phase-gate step, the record-required check (deleting the seal record still disarms the commit and PR gates), skill prose; per-criterion coverage waits on #535 (only the `AC<n>` file-name rule is checked). The empty directory does not stop a host CLI reading the worktree by absolute path, and the breaker keeps your `HOME`. UNMEASURED: any run against a real host (only a fake CLI has run), the cursor argv sending the brief on stdin, cost and time per seal, the false-refuse rate of the pytest check.
- **The doctor `resolver configured` row names the model after the repo ceiling cap, and the host-login account type comes from an allowlist (#1953).** The row and its placeholder check used the configured tier even when `model_selection_max_tier` lowers it at launch. An account type off the allowlist now reads as unknown.
- **The loop-session model check reads a bounded, current set of dispatched tiers, and an empty `SIGMA_CLAUDE_CMD` stays empty (#1961).** The check reads the newest 50 files and the last 256 KiB of each of the action log and the events stream (where the pick-time record goes), so an old dispatch no longer silences the warning for ever; a tier dispatched before that window does not count. The supervisor adds `--model` only when `SIGMA_CLAUDE_CMD` is unset, not when it is empty.
- **The chain reads "in progress" from a live holder, not the label alone (#1945).** A member whose in-progress label has no live worker marker and no unexpired ledger claim is planned as stale instead of held by someone else, and the sheet names it with the `loop.py release` gesture; with the ledger off and no marker it stays in progress. MEASURED: fake-gh and local ledger fixtures only; no multi-machine run.

## 1.0.18 — 2026-10-20 — Sigma Chain asks every question up front and enacts each answer; a page per chain; one priority label per issue
- **An issue carries exactly one priority label (#1920).** Triage `enact` used to add the plan's priority beside an existing one (the add-only ruling) and leave a notice, so a picked issue could end with two priority labels and every reader took the better rank. It now replaces any other `priority:` label in one swap, cleans up a double the issue already carries on the next apply, and does nothing when the one label is already right; `model:*` labels stay add-only. `handoff.create_tracked_issue` drops a caller's extra priority label and files the decided one alone, with a warning. The doctor gains a warn-only row listing open issues that carry two priority labels (one bounded list per priority value, says when a list hit its cap). Measured on a private scratch repository: the old code reproduced the double, the new code swapped, healed, left a single label alone and was idempotent on a second apply.
- **`chain.py html` draws the whole stored plan with every question on it, and the map page gets three fixes (#1924).** New verb `chain.py html <sdlc_dir> <chain> [--out DIR] [--titles FILE]` renders the plan record (not the map): every member, deep ones read from prose included, done prerequisites behind the toggle, externals, every edge (an `unconfirmed` wait dashed), and a distinct colour and legend entry for checkpoint, not-a-goal, awaiting-owner, paid-gate and parked members. The questions are read out of the sheet's own text (`chain.render_sheet`), so the number and wording are the sheet's: a panel "N questions before anything is armed", a numbered badge on the member each is about, click either to highlight the other, an answered one shows its answer. No record: refused (exit 2) naming `chain.py plan`. `sheet` stays a reading and writes nothing; it prints a last line naming the command and path. Map page (`dag.py html`): says in one line that prose waits are not in the map and names `chain.py html`; the marker now has a space after the number, the "closed" tag clears the title (node height 78), and a page opens fitted to the viewport instead of clipped on the right. UNMEASURED: a live repository; checked on a private simulation (fake `gh`) for three chains of 2, 19 and 13 members and 2, 13 and 5 questions, members and questions equal to the record and the sheet; very deep chains open small. The map page itself, new in this release: `dag.py html` draws one offline page per chain from the stored map. `--goal N` writes the page of a goal and its open prerequisites, `--all` a page per end goal and an index (end goal, members, depth, what holds it, decisions, how far a run can get); a chain is exactly the members `chain.py plan N` reads from the map (the closure code is now `chain.map_closure`, shared, not copied), never a whole connected group. Layered layout computed in Python (blockers left, one column per depth, a barycentre sweep to cut crossings), inline SVG, light and dark themes, a click panel (number, title, state, waits on, frees, why held), zoom and pan, no library and no network. States use the plan's markers, edges are solid, dotted or dashed by source; titles come only from an optional `--titles FILE` since the map holds none; no issue body is read. Default output `.sdlc/state/dag-html/`; an `--out` inside a git checkout that does not ignore it is refused. Readable to 80 open members, a larger chain is written with a notice. UNMEASURED: a live repository; the layout was checked by eye on one private repository's map (largest chain 12 open members).
- **A chain asks every question up front, deep members included, and every answer is enacted.** The sheet used to leave four things to the run, which then stopped on them with nothing asked: a parked member (a 13-option "which kind is this?" whose answer was "recorded here only"), a wait read only from prose (listed with commands to run by hand), a member somebody else holds, and a paid step marked only by a label. Now: `park:<n>` says why a member is parked (its recorded park question, else the first line of its note or body, cut short; withheld when the decision records are keys-only) and asks release or keep; `wait:<a>-<b>` asks confirm or dismiss for a prose wait whose blocker is open and which the explicit edges do not already imply; `elsewhere:<n>` asks wait or take over (only wait for a member in progress); `irreversible:<n>` is also asked for a member carrying a label in the new opt-in `chain.paid_labels` (default none). `chain.py answer` and `approve` write nothing to GitHub; `arm` enacts the answers first (the unpark gesture, the marker `deps.py mark` writes or the dismissal marker, an assignee swap through the new `gh_api.remove_assignees`), idempotently, and a failed step leaves the chain unarmed until `arm` is run again. The cap answer and a cross-unit `stop here` are now enforced (they were recorded only); the sheet's forecast is computed from the answers, `approve` prints it, and it equals the run. A free-text question never prints "answer with a positive whole number" (only the cap does). The cross-unit question named its two issues the wrong way round; it now reads "#dependent waits on #blocker". The record gains one cut-short `park_why` line per parked member and `run.cap_in_force`. A sheet over 25 questions never folds a park, wait, held-elsewhere, spend, closed-prerequisite or unit-boundary question into a group (a group prints a count, not what is being decided); a member in progress is always asked (wait only), whoever it is assigned to; a parked member that is also somebody else's is asked about both; and a member that waits only on a member left out of the chain is no longer named as what holds the chain (the left-out member is). Offline replay only; not measured on a live repository.
- **Chain unblock: a run picks what can move, the forecast equals the run, a stop names what holds the chain, and a cycle reads each issue once.** (1) `chain_waits.find` no longer reads a sentence that says a goal does NOT wait ("does not wait for #N", "no longer waits for #N", "is not blocked by #N": a negation within two words before the trigger), which had parked a goal that could run and pulled unrelated goals into the chain; it reads six more wording classes (`waits for`, `this|it waits on`, `once|as soon as #N has merged`, `#N and #M land before this`, `this sits behind` followed by a list, and a longer window for `only once ... , ... #N`), and a body is read to GitHub's own 65,536-character limit instead of being cut at 20,000. (2) A member that carries the blocked label because of waits on other members of the chain is classified by those waits (the sweep clears the label as they close), so the forecast no longer stops at the first one. (3) The stop line names the members nothing else in the chain waits behind (`chain_forecast.roots_of`), not the first parked member. (4) New `chain_reads.py`: one `chain.run` call serves a repeated GET of one issue or one comment page from a bounded in-memory store (400 entries, 16 MB) that any write drops, covering the in-process sweep that opens the cycle; the pick stays a separate process. Measured on an offline replay of a tangled 81-issue backlog with a counting fake `gh`: about 560 to 680 calls per run cycle, against about 800 to 1,130 before; NOT measured on a live repository. The sheet's forecast before a closed-prerequisite question is answered reads the recommended answer and says so; a follow-up is no longer asked to wait for itself; a plan with an assignee filter and a chain that fits the live read no longer comes from the map (which holds no assignees); a stopped run prints every other member that holds the chain on its own line, and `chain.py status` repeats it. Not read, said so: a dependency written only as a slice label ("S2a", "built in S7") without an issue number.
- **The sheet opens with the forecast and groups what a person can act on (#1908).** `chain.py sheet` prints the header, the `Forecast:` line, then one block each for ready and waiting, owner decisions, unconfirmed waits, checkpoints and paid gates (in that order, each only when it has members, a member in exactly one), then the decisions. `answer --defaults` no longer decides the fate of a follow-up waiting for its owner (`owner_gate:<n>` has no recommended answer, like a paid step and the cap). A run now honours the answers: a paid step answered anything but "go ahead" is never claimed and stops the run as `held-gate`, a dependent kept waiting on a closed prerequisite's open follow-up is skipped and named, a member left out of the chain that work waits on stops the run as `decision`, and the forecast reads the same answers.
- **Waits written in prose or a comment are read as edges by Chain's plan, and listed (#1902).** New `chain_waits.py` reads each member's body and newest comments (GET only): a directional phrasing in a body, or an explicit or loose form in a comment by the assignee or an owner, member or collaborator, becomes an edge tagged `unconfirmed`, the live closure follows it to the issue it names, and the sheet lists it with the two commands that settle it (`deps.py mark`, or the dismissal marker). The gate, the map and the label drain are unchanged. `run` holds back a member whose recorded blocker is not confirmed closed. The stored map holds no prose, so a map plan that finds a wait reads live. Follow-up wording stays an advisory weak mention.
- **A blocking-only issue is not a goal (#1903), a checkpoint is never worked (#1904), a follow-up awaiting its owner is never armed by approve (#1905), and a closed prerequisite with something still open is flagged (#1906).** New verdicts `not-a-goal`, `checkpoint` and `awaiting-owner`, the reserved label `sdlc:checkpoint`, `chain_checkpoint.py` (met by local git ancestry or a close) and `chain_closed.py` (an open `sdlc:followup` child or an unanswered owner question, up to `chain.max_closed_checks`, default 10). New sheet questions `not_goal:<n>`, `owner_gate:<n>` and `closed_gate:<n>`; `arm` never touches a member the person did not promote.
- **`chain.py plan --forecast` and the sheet say how far a run will really get (#1907).** Every member is marked `ready now`, `after #N`, `needs decision`, `someone else's`, `checkpoint` or `not workable`, and one line reads "a run from <login> can finish K of N before it stops on <reason>", naming the root of each stop; `--as <login>` asks for another runner. New `chain_forecast.py` holds the claim rule and the stuck rule that `run` also calls (not a copy), and the assignee clause is now `label_drain.assignee_gate`, shared with the judge. The plan also resolves `@me` with an explicit GET (the read-only gate used to refuse it, so a plan never saw the assignee filter a run applies), and the record keeps assignee logins. A width-2 cycle with goals in flight and only unclaimable members unblocked now waits instead of reporting stuck. UNMEASURED: a forecast against a live repository; it assumes every claimed goal merges and does not model the cap.
- **A public regression scenario for Chain on a tangled backlog (#1909).** `tests/e2e/test_chain_regression.py` with a 20-issue synthetic fixture and a reference answer (`tests/fixtures/chain_regression/`): comment-only and loosely phrased waits, a blocking-only checkpoint, follow-ups awaiting the owner, a closed prerequisite with an open follow-up, a paid step and goals of two logins, driven through the documented gesture by a scripted owner and scripted goal sessions for two end goals. It is written for the intended behaviour and is RED on 1.0.17 (nothing is marked xfail; the forecast check is skipped until `plan --forecast` exists). See `docs/chain.md`.

- **The verify worker grant now reaches vitest (`VITEST_MAX_FORKS`, `VITEST_MAX_THREADS`).** `loop.py verify` exported the granted count only as `SIGMA_VERIFY_WORKERS` and `PYTEST_XDIST_AUTO_NUM_WORKERS`, so a verify command that runs vitest (omega's `bash scripts/verify.sh` does) started cpus-1 workers whatever the guard granted. Found after the 2026-10-19 hard reboot, where the pre-reboot memory report showed ten omega `node` processes at 2.2-2.9 GB each (about 25 GB on a 24 GB Mac) while the loop ran Sigma 1.0.15, which has no resource guard. A caller's own positive cap below the grant is kept. MEASURED: vitest 3.2.7 reads both variables; NOT measured: what made those ten workers balloon (a full-width run of omega's UI tests peaked at 3.1 GB in 17 s and did not reproduce it).
- **The seal is enforced at `work.py commit` and `work.py pr` (#850, slice 3 of #558).** For a goal with a seal record, `commit` refuses (exit 4, `SEALED REFUSED:`) when a file under `tests/acceptance/<goal>/` is added, modified, deleted or replaced, and resets the staged paths; `pr` re-checks the committed tree at HEAD and the working tree, needs the operator's shell-policy opt-in, and refuses unless the sealed tests pass, naming each failing test. A goal with no seal record behaves as before. `check()` now reports an executable bit as `differs` (git mode must be 100644), and `seal()` refuses an executable sealed file; on a filesystem that reports every file as executable `chmod 644` cannot clear it. Deleting the record disarms the gates (slice C closes that). `/sigma-doctor` gains a read-only `sealed tests` row. Unmeasured: run time and memory of a real green run.
- **`/sigma-init --architecture-doc` scaffolds the architecture document (#1784).** Opt-in, exclusive create at `architecture.system_root`: an existing file, symlink or directory is kept, never overwritten; a URL, `..`, absolute, backslash, `.`, `.git` or `.sdlc` root is refused with exit 2 and nothing written. `sdlc_init.py` and `init_flow.py` both accept the flag. Tested on macOS only; Windows is unmeasured.
- **Plan-review asks which force an abstraction answers; review reports `missing structure` (#1543).** An interface, factory, layer or indirection naming no force is over-built (a legacy sprout or wrap excepted), and a new or modern-zone diff adding a third or later case to a type conditional is a follow-up Concern. The effect on model behaviour is UNMEASURED; #1544 is the deferred baseline.
- **Sealed-test record and red-on-base proof (#847, slice 2 of #558).** `sealed_tests.py` seals `tests/acceptance/<goal>/` against the base commit (`sealed-pytest-v1`: any test-body failure is red, a collection error is refused, a pass needs a recorded reason) and `check()` re-hashes the sealed files read-only. Library only; no verb or gate yet.

## 1.0.17 — 2026-10-18 — the stored dependency map and Sigma Chain: a map of what waits on what, a longest-chain plan, an approved and capped chain run; plus the 1.0.16 follow-ups to the resource guard and label drains
- **The gate and the stored map read `blocked on|until #N` and the follow-up forms as edges, and `deps.py` reads the whole ticket (#1885).** `blocker_scan.EXPLICIT_TRIGGERS` gains `blocked on`, `blocked until` and `follow-up to|of|on|from #N` / `follows up #N` / `following up on #N` (tight: only spaces or `issue` before `#N`); confidence is decided by `blocker_scan.is_explicit`, a match at the same position, not by the captured phrase. Measured: 83 follow-up hits in 57 of the last 1000 issues, all in the right direction; 1 in 2,944 recent comments. New `deps.py report|mark`: every `#N` in title, body and comments with its classification, and a guarded `**Blocked by:** #N` writer; the loop skill runs it before the pre-checks.
- **A resource-guard hold is no longer recorded as UNVERIFIED in the final receipt (#1875).** Exit 5 is shared by the guard's hold (no evidence written) and the flake UNVERIFIED verdict; the receipt printed a hold as `UNVERIFIED exit=5 evidence=<path>`. `_CallGuard` now carries a hold flag set in the hold branch and `_verify_result` honours it. An autouse fixture in `tests/conftest.py` restores `sys.modules` between tests, so the resource tests no longer fail when the verify tests run first in a process.
- **The resource-guard tests leave `sys.modules` as they found it (#1833).** `tests/test_resource_verify_1601.py` popped and reloaded four guard modules and never put them back, so `test_resource_hold` and the picker rows failed when they ran after it (or after the shed file) in one process; the `env` fixture and an autouse restore now put each name back, and a test pins the restore.
- **The label history line test now fails without its kind guard (#1798).** `test_history_is_for_the_label_set_question_only` records a member-level answer on the same label and asserts that question shows no history line, so removing the guard turns it red.
- The doctor's observe wording, the `start` hold case and the doctor resource-row condition are now guarded by tests and the configuration page (#1799).
- The controls runner now covers every row of the resource guard controls table (#1797): one exact-text break per remaining row, each making its named test red, and no row says "not run".
- **The chain has an offline end-to-end scenario test with four guard controls (#1595).** `tests/e2e/test_chain_scenario.py` drives plan, sheet, answer, approve, arm, run and status through `chain.py` argv on a stateful fake host, and `docs/chain.md` records what it measured and what it did not (no live run). The false "status verb not available" sentence is corrected.

- chain run: the `max_reasks` stop releases the parallel pool lock, and a prerequisite answered `leave it out` is reported as declined, not as waiting (#1866).
- **`chain.py status` edge cases (#1864).** `--rebuild` on a running or armed chain now refuses unless `--force` is given; a planned, never-armed chain is no longer listed as a leftover; `--json` reports unreadable or malformed records as `{file, state: unreadable}`; a record with a malformed member list prints the unreadable line instead of raising. The flag name `--force` is provisional (owner to ratify); a resumed chain's heartbeat is not refreshed here.
- **The chain agent-file block ships with init and is checked by doctor (#1593).** The block from `docs/chain.md` is now in this repo's `AGENTS.md`, the `project.md` template and the Cursor `sdlc.mdc` rule (byte-pinned by `tests/test_chain_docs.py`); init never edits an existing agent file, and a re-run adds no second copy. `/sigma-doctor` adds a read-only row `chain block in an agent file` (AGENTS.md, CLAUDE.md or a Cursor rule; absent names the paste), shown only when `.sdlc` exists.
- **A chain run can claim independent members in parallel, and one chain at a time holds a pool (#1590).** New `chain_parallel.py`; `chain.parallel` (a whole number of 2 or more, off by default) widens a `chain.py run` cycle, never above `parallel.goals.max_concurrent` and only with goal parallelism on, and refuses to widen past the remaining `chain.max_usd` at the p90 cost; `.sdlc/state/chain-active.json` refuses a second chain on an intersecting pool or past `chain.max_active` (default 1) and reclaims an entry only when its pid is dead and its heartbeat is stale (900 s, provisional). `loop.py next-batch` gains an optional `--max-concurrent N`, clamped to the configured cap; absent, nothing changes.
- **`chain.py status`: closed chain states, age of last progress, STALE, one root-cause line, `--rebuild`, `--leftovers` and a doctor row (#1594).** New `chain_status.py` reads only the local chain records. States: planned, approved, running, stuck(reason), paused(decision), capped, done, stopped. A running chain whose heartbeat is older than `chain.stale_minutes` (default 30) prints `running STALE`; no other state is ever stale. A stopped or stuck chain adds one line such as `#2, #3 wait on #4's decision; /sigma-unpark #4`. `--rebuild <chain>` regenerates the record from the plan and the recorded answers (approval stamps and the run block are not regenerated; provisional until the owner ratifies that the recorded answers are the only Q&A store). `--leftovers` lists chain labels with no open member, read only. Doctor adds `chain: #N <state> (<age>)`, absent when no chain record exists. Not measured: the 30-minute default and a rebuild against a live repository.
- **The dependency map has its own page, `docs/dag.md`, and a test that keeps it true (#1627).** It says what the map is and is not, every `discovery.dag.*` key, the chain query contract, stuck chains, cycles, the shadow-to-on criterion and how to read the doctor row, privacy, the measured refresh numbers (and what is not measured) and the limits; `tests/test_dag_docs_1627.py` checks the keys, verbs and paths it names against the code.
- **The map-backed blocker repair reaches every legacy-labelled corpus blocker, not only ten a pass (#1859).** On the map path the corpus blockers are read stalest first (a read stamp in `state/blocker-inside-read.json`, bounded to 500, written by apply passes only; a write failure costs only the order) and keep at least half of the 10-read cap when there are that many, so n legacy-labelled blockers are all stripped within ceil(n/slots) passes, as on the old path; outside blockers take the rest, as before. A parked issue, even one carrying the goal label, is not in the map corpus and is never raised or stripped (provisional, owner to ratify). The `blockers` preview row says other-repository notes are not counted when the map answered; the old path's output is unchanged. Not measured against a real board.
- **The blocker-priority repair reads the stored dependency map when it is usable (#1626).** New `dag_repair.py`; with `discovery.dag.mode` written exactly `on`, a usable map and a change check inside ten minutes, `repair_blocker_ranks` takes the corpus, the blocking edges, the ranks and each outside blocker's open or closed state from the map: zero list reads and no outside read for state (one read per open blocker, at most 10 a pass, for the legacy-label check and its live rank; a raise target not read is read when written). Writers, the 10-write, 200-edge and 10-read caps and the preview are unchanged; any other gate state, or an unusable map, takes today's path untouched. Only body edges and the ledger count (not timeline or comment edges), so the raised, stripped and unmarked sets match the old path on the golden graph; the other-repository notes are not produced on the map path (the map holds no text). `discovery.blocker_required_ranks` is now iterative (identical results, cycles and tie rule), so a 5,000-deep chain no longer overflows the interpreter's recursion limit. Not measured against a real board.
- **The `sigma-chain` skill and `docs/chain.md` (#1592).** A thin skill over `chain.py plan|sheet|answer|approve|arm|run|stop|resume`, with an eval card, and a reference that lists every `chain.*` key the engine reads with its default (`tests/test_chain_docs.py` keeps the list and the code equal; `chain.auto_longest` is documented as reserved). Not available yet, and said so: a `status` verb, `--parallel`, `--no-grow`, and a `--cap-usd` flag (use `chain.max_usd`). The docs also carry the agent-file block "Solving a whole dependency chain".
- **Chain run, stop and resume: `chain.py run|stop|resume` (#1588).** A foreground driver with no daemon, no loop and no model call: `run <sdlc_dir> <chain> [--session-pid P]` is one cycle, called again until it reports done. It refuses (exit 2, nothing written, no process started) unless the chain is approved and armed (`approve` and a finished `arm` now stamp `approved_at` and `armed_at`) and not stopped. A cycle runs the auto-unpark sweep, checks the spend cap before any claim (`capped` claims nothing), reports members added to and closed in the label since the last cycle, then makes one pick: the loop's own `loop.py next-batch --label chain:<root> --session-pid P`, the only process it starts, so nothing outside the label is claimed. A claim is recorded by number with a heartbeat (exit 0). An empty pick is `done` only when every member is confirmed closed by reading the issue; otherwise it is stuck (exit 3) with one reason: decision, held-gate, claimed, external, rate-limit or degraded-read. `stop` and `resume [--cap N]` change only the local record's `run` block. Not measured: a run against a live repository, the cost of a cycle's reads, and two drivers on one chain (the record has no lock; run one).
- **A batch reads the stored dependency map once and sweeps auto-unpark once, not once per slot (#1621).** `next_batch` passes a batch dict to `_next`/`_next_untraced`: the map is loaded once and shared by the order term and the pick-time hold, the auto-unpark sweep runs on the first slot call only and its goals are skipped by every slot, and `ChainRanks.mark_in_flight` drops a claimed goal's edges from the order view. Without the dict (the `next` verb, refills) nothing changes. Not measured against a real board.
- **A generated `DAG.md` at the root of the ledger branch, `dag.py history --all` and a doctor row (#1624).** `dag_render.render` is a pure function of every writer's `dag/YYYY-MM/*.jsonl` records (latest edge observation wins; sections: stuck chains most freeing first, active chains, cycles, completed this month, counts; ticket numbers only). `sync.publish` and the post-rebase regeneration rewrite it, only when `ledger.enabled` and `discovery.dag.mode` is not `off` and a record exists. `dag.py history --all` reads every writer's files and skips corrupt lines; doctor adds `dag ledger: N writers, newest record <age>`. Provisional: with no parked state in history, "stuck" means an unresolved node holding other unresolved nodes with no unresolved blocker of its own.
- **Biggest chain first on both pick queues, from the stored dependency map (#1620).** New `dag_order.py`; `loop.py` sets `dag_chain_ranks` on a GitHub source per pick and `sources.py` adds `(-open dependents, -depth)` right after the unit rank in `_pick_key` and the board sort. Ties: dependents, then depth, then the existing key; never crosses a tier or the blocking split; unchanged with `discovery.dag.order: off`, no usable map or `discovery.order: created`. See `docs/configuration.md`.
- **The dag shadow counts distinct compared picks, and the map hold can name a blocker's phrase (#1857).** `dag_pick.shadow_stats` reports `compared` as distinct (goal, minute) pairs, so ten records for one goal in one minute are one pick, and the flip criterion's 200 picks are distinct picks; disagreements and causes still count per record. `hold_text(numbers, phrases=None)` prints a per-blocker phrase from the scanner's own vocabulary and falls back to `blocked by`; the stored map keeps no phrase text, so today every map hold still reads `blocked by`.
- **The pick can hold a goal from the stored dependency map, and compares it with the board mirror first (#1619).** New `dag_pick.py`; `loop.py` gains `_map_dependency_hold`, called where the pick called `_pick_dependency_hold`, which is unchanged. With `discovery.dag.mode` `off` (or a source other than GitHub) nothing new is loaded. In the `shadow` default (a typo reads shadow) the old decision is still the one returned, and each compared candidate appends one numbers-only line to `.sdlc/state/dag-shadow.jsonl` (class agree-hold, agree-free, map-only or old-only; per differing blocker the cause pr, comment-only, cross-repo or unknown), rotated at 1 MiB to `dag-shadow.jsonl.1`, with `dag-shadow.meta.json` holding the first-record time. Written `on`, a usable map with a change check inside ten minutes that knows the goal decides, with zero mirror and zero live reads when nothing is held; every unusable clause prints one stderr line per call and takes the old path. A pull request blocker holds until merged (a closed-unmerged one never landed, so it holds). New `dag shadow` doctor row (compared picks, disagreements by cause, days in shadow, flip criterion: 7 days, 200 picks, 0 unknown; always OK) and an `ENFORCEMENT_GATES` row. Not measured against a real board: the disagreement rate is what the shadow measures.
- **The dependency map's history is published on the ledger branch as `dag/YYYY-MM/<writer>.jsonl` (#1623).** Only when `ledger.enabled` and the ledger worktree exists; numbers only, one file per writing process named like an entries file (host alias and salt apply). `sync.publish` stages the actor's own dag files and no longer answers "nothing to publish" when the change is only there; `.gitattributes` gains `dag/**/*.jsonl merge=union` additively.
- **Offline harness for the dependency map's pick-time miss test and fresh-child timing run, `tools/dag_miss_test.py` (#1618).** R1 applies six mutations at P0 to P3 for 40 or more rounds and compares the map after `dag_check` with a fresh full read; R2 times a fresh child per mode; `--strategy wide` is the fallback. It refuses (exit 2) a clone whose remote is not the one configured repository, a public repository, or a run without `--confirm`, and closes every ticket it created. Proven only against an in-memory fake; the live runs on a private clone are owner-gated and not yet taken, so no timing or miss rate is stated.
- **A DAG refresh keeps the unchecked pairs recorded while it ran (#1847).** `dag_refresh` reads `state/dag-unchecked.json` before collecting and, after a saved refresh, drops only those pairs (`dag_insert.drop_unchecked`); a pair recorded mid-refresh stays for the next one instead of being taken and discarded. A kept refresh drops nothing.
- **`chain.py plan <sdlc_dir> --longest [--by freeing] [--json]` offers the top three end goals to work on first (#1591).** From the stored dependency map only: an end goal is an unresolved issue nothing unresolved waits on; the order is priority tier, deeper chain, more members, oldest `updated_at` of any member (the map stores no creation time; provisional, a node without one sorts last), then number, and `--by freeing` puts the member count first. An end in or behind a dependency cycle is listed as excluded with the cycle. It writes no file and calls no GitHub; mode `off` or an unusable map is refused with exit 2. `chain.auto_longest` is documented (default off, nothing reads it yet, the watcher does not honour it). `chain.py plan <sdlc_dir> <N>` is unchanged.
- **The write-surface scan sees `state.atomic_write_text`, so `chain.py::answer` is listed (#1842).** The scanner only matched `os.makedirs`-style calls, which is why `chain.py plan` was listed and `answer` was not; `atomic_write_text` is now an fs-write rule, the inventory gains `answer` (its gate names the GitHub reach through the unpark resolve path) and nine other local-record writers the scan had missed, and the `plan` gate no longer says the scanner cannot see `answer`. Local scan only; no behaviour change.
- **Chain spend: fractional cents round up, an invalid `chain.max_added` is refused, and the estimate counts only completed goals (#1846).** `chain_spend.py` truncated a fractional `cost_cents` (0.9 counted as 0), fell back silently on a bad `chain.max_added`, and averaged every goal that had any spend; the sentence for fewer than 3 measured goals now says a goal counts once its retro or merge is recorded.
- **The dependency-map insert no longer reads an unknown node as "no cycle", and the unchecked list is locked (#1844).** `closing_members` over a usable stored map now answers undecided (`None`, so the live walk or the unchecked record follows) when the blocker or the goal is missing from it, never `[]`. `record_unchecked` and `take_unchecked` run under their own lock file `state/dag-unchecked.lock` (not the refresh lock), so concurrent records keep both pairs and a pair recorded during a take is not lost. Without `fcntl` the refresh lock yields `open` and `insert` has no mutual exclusion: stated in the module docstring, and two interleaved inserts leave a valid map (the later save may drop the earlier node until the next refresh).
- **The dependency map keeps a local history, `dag_history.py` (#1622).** Every saved map appends what changed since the one it replaced (edge added or removed, node resolved or deleted, chain completed, chain superseded by a merge or split) to `.sdlc/state/dag-history/YYYY-MM.jsonl`: numbers, event names and timestamps only, append-only, never pruned or deleted by Sigma, nothing when mode is `off`, and a history failure never fails the save. `dag.py history --month YYYY-MM` prints one month and opens no other file; the doctor adds a `dag history` row and warns above 1 MB in one month. Sized at about 100 bytes a record (50 changes a day for a year is about 1.8 MB); the 30,000-node diff time is measured by the test. A map cut short by a read cap (`partial`) records no removal, deletion or chain change, since it proves none, and a map that follows one records no edge as added.
- **`chain.py plan` rejects a non-ASCII digit goal argument with the usage line, exit 2 (#1838).** It used to pass the `isdigit()` guard and raise a traceback from `int()`.
- **A filed goal enters the stored dependency map at once, and a `Blocked by` that would close a cycle is refused, `dag_insert.py` (#1616).** `GitHubSource.create_dependency` inserts the new issue and the edges of its body; `append_to_body` of a `Blocked by #N` marker first asks whether the edge closes a cycle (stored map, else a live walk of at most 25 reads), raises `CycleRefused` naming every member and writes nothing; over the cap the write is allowed and the pair is kept in `state/dag-unchecked.json` (numbers only, at most 200) until the next saved refresh clears it. A busy lock, a missing map or an insertion error is a quiet skip or one stderr line and never fails the filing; mode `off` loads and touches nothing. Not measured against a live repository; the read counts are arithmetic.
- **Dependency cycles are reported and held, `dag_cycles.py` (#1615).** Two goals that block each other were held but the pick summary said they "become pickable by themselves"; with a stored map holding the cycle it now says the cycle never releases by itself and prints one `dependency cycle: #A, #B` line per distinct cycle, `/sigma-status` adds a segment per cycle and the doctor a `dag cycles` row. After a refresh that saved the map, one comment per distinct cycle is posted on its lowest-numbered open member (numbers and a fixed instruction only, a marker stops a repeat, at most 20 cycles per refresh); `discovery.dag.cycle_comment: false` and mode `off` post nothing. Members are never claimed and no label is written.
- **Chain cost estimate and spend cap, library `chain_spend.py` (#1586).** `estimate` gives p50 and p90 cost per goal (cents) from the `spend` events of earlier non-member goals, or `no estimate: only <n> measured goals` and no number under 3. `spent` sums member goals' `spend` events since the approval stamp, by goal number. `admit` checks `chain.max_usd`, `chain.max_goals` (default members plus `chain.max_added`, 5) and `chain.max_minutes` (unset); fail closed on an unreadable ledger with a cap set, an unpriced phase counts at the per-phase p90, and no p90 with a cap set refuses. The cap is checked before each claim and can be overshot by the cost of the goals in flight. Library only; nothing calls it yet. Measured: one `spent` scan took 1.5 ms on 1,000 records and 13.9 ms on 10,000 (local, one run). A spend or phase event of a member goal whose stamp cannot be parsed counts toward the cap, so an undatable record cannot hide spend.
- **Root-cause lines for stuck chains in the pick, `status` and the doctor row (#1614).** New `dag_stuck.py` renders one line per decision root from the stored dependency map, most freeing first: `#X, #Y wait on #R's decision; /sigma-unpark #R` (first five numbers, then `and N more`; an unarmed root says `/sigma-promote #R`, a pull-request root `PR #R is open`, a cycle `#a, #b wait on each other`). A pick that finds nothing pickable prints these lines instead of "They become pickable by themselves" only when every held goal waits on a person's decision or a cycle; otherwise the old text stays. `status` adds `stuck chains: N` with the top five, and the `dag map` doctor row adds the stuck-root count when it is not zero. Local file only, no `gh` call; mode `off` or an unusable map prints exactly what it printed before. `dag_chain.stuck` entries gain `kind` (and `cycle` for a cycle). Not measured against a real repository here.
- **Chain approval and arming: `chain.py approve <sdlc_dir> <N>` and `chain.py arm <sdlc_dir> <N> [--dry-run]` (#1587).** `approve` marks a fully answered, complete chain approved (local only). `arm` refuses unless the chain is approved, with no `gh` call before that check, so no GitHub write exists in any earlier state. After approval it creates the label `chain:<N>` if it is missing, adds it to every open member, and arms each unarmed, armable member through the label drain's arm with its recorded defaults (an existing priority is kept, otherwise P2; no body is rewritten; the assignee is set only when empty; spend approval is never defaulted). An upper-tier member is labelled but never armed, and one comment per armed member names issue numbers only. The goal label is written last per member, so a crash mid-arm leaves that member unarmed and the re-run finishes it without a second label or comment; a second `arm` computes zero actions. `--dry-run` prints exactly the writes the sheet listed. New `gh_api.create_label`. Not run against a real repository here.
- **The chain decision sheet: `chain.py sheet <sdlc_dir> <chain>` and `chain.py answer <sdlc_dir> <chain> --answers <file>|--defaults` (#1585).** `sheet` reads only the local chain record and prints every decision the chain needs together: end goal, open members, depth, units, source and age, order, done prerequisites, what the chain runs ahead of, cross-unit edges, the numbered questions with the recommended answer first, the exact writes that follow approval, then `Nothing has been changed yet.` It makes no GitHub call. The questions are the label drain's own list over the member set plus three chain-only ones (a cross-unit edge, an end goal that cannot be armed, and the cap, which has no default yet); a question the data already answers is not asked, and more than 25 are grouped by kind (`group:<kind>`). `answer` records answers in the chain record and hands a parked member's answer to the unpark resolve path, so the issue gets the same recorded Q&A block as `/sigma-unpark`; answers are bank options (the cap a whole number), never free text, so nothing a person typed is posted. `--defaults` accepts every recommended answer except a question with none (the cap, a spend question); the state becomes `approved` only when no blocking question is open and the plan is complete. `--partial` is refused for now. `chain.py plan` now also records `planned_at`, each member's unit, spend flag and `answered`, and keeps earlier answers on a re-plan.
- **The chain plan: `chain.py plan <sdlc_dir> <N> [--json]` (#1584).** Lists every open prerequisite behind one goal, deepest first, from the stored dependency map in one local read, or, when the map is off, stale or lacks the goal, from the label drain's seed closure with one REST read per unknown reference (bound `chain.max_members`, default 100 from the map, at most 50 live; over the bound is refused with the count, a cycle is refused naming every member). Each member carries the label drain's verdict (from the map only the life is known, so only armed, unarmed, parked and unknown) and a parked member its kind; the report adds explicit or ledger edges, depth, cross-unit edges, external prerequisites (other repository, third-party issue, pull request), closed prerequisites as done, priority inversions and the number of higher-priority goals it runs ahead of (reported, never written), and the weak needs/after mentions ignored (not knowable from the map). GET-only toward GitHub; the one write is the local record `.sdlc/state/chains/c<N>.json`, numbers and labels only. Measured with a counting fake: a live plan of K members uses K single GETs plus one list read, a map plan none; local wall time only, network wall time was not measured.
- **Cheap change check for the stored dependency map, `dag_check.py` and `gh_api.conditional_get` (#1617).** Once at the start of a pick, when `discovery.dag.mode` is not `off` and a map exists, one `issues?state=all&since=<cursor>` request goes out with the stored ETag (`gh api -i`; a 304 exits 1 and means not modified, no quota used, `checked_at` advances). A 200 applies each changed issue or pull request to the map in place (state, life, priority, body edges, merged flag, new issue, outside references under the existing cap) and equals a full read of the same final state; more than 500 changed asks for a full refresh instead; any failure leaves the map untouched, prints one stderr line and the pick takes today's path. Known gaps, left to the hourly full read: a priority changed only on the board field, and a deleted or transferred issue. Fixtures are real captured output; the direct-call ratchet baseline is unchanged. Not measured against a real repository here.
- **The chain query: `dag.py chain|chains|stuck` and `dag_chain.py`, schema `dag-chain/1` (#1613).** `dag.py chain GOAL [--json] [--verify] [--include-resolved]` lists every unresolved transitive blocker of one goal from the stored map, blockers first and the goal last, ties by priority rank then number, with waves, a decision (parked, unarmed, unmanaged, cross-repo, unknown, cycle) and its hint for each member that needs a person, and a `closure_id` that changes when a member is added, resolved or changes life. `--verify` re-reads up to 50 open members live through the REST helper; past the cap the answer says so and is marked incomplete. `chains` lists the connected groups of two or more open members and `stuck` names each decision root with what waits on it. Read-only; exit 0 answered, 2 goal unknown, 3 map unusable, 4 mode off.
- **The stored dependency map expires each outside node on its own read time, and an empty goal list never replaces a good map (#1829).** Every node read outside the lists carries `read_at`; the seven-day cache honours that stamp instead of the header's `last_ok_at` (a node with no stamp is read again once), and a refresh whose goal list is empty while another list is not keeps the old file with `last_error` `EmptyList` (provisional rule, owner to ratify).
- **The native-relations note names the map store's real edge sources (#1827).** Section 5 listed `ledger`, which the store does not have; it now lists `body`, `comment`, `timeline` and `other` and says an unlisted `native` would be stored as `other`. A test keeps the note and the store's list in step.
- **Dependency map refresh policy, liveness and an age line (#1612).** New `dag_refresh.py`: `refresh_if_due` refreshes the stored map after `discovery.dag.ttl_minutes` plus a stable per-clone offset of up to 10 percent, within a call cap and time budget derived from `SIGMA_WATCH_CALL_TIMEOUT`, from three triggers (a duty inside the reconcile tick, so `TICK_CALLS` stays at eight; the first pick of a process; `dag.py refresh [--force]`). Doctor row `dag map` fails after three TTLs with a live loop or watcher, or after two refreshes in a row errored; `dag.py line` and the session-start hook print the age and size with no network call. The automatic parts run only when `discovery.dag.mode` is written as `shadow` or `on`; mode `off` is unchanged. Not measured against a real repository here.
- **Research note on the host's native blocked-by relations as a read-only edge source (#1628).** `docs/dag-native-relations.md` records the read-only endpoints, measured cost and conditional-request behaviour, the conflict rule and a recommendation (do not build yet); no product code.
- **A pick trace failure never replaces a pick's result (#1815).** `Recorder.end` and the call-count hook now drop any exception, so a failure building or serialising the trace line cannot replace what `loop._next` returns; the duplicated counter line in the source's runner seam is removed, and the write-surface inventory lists the stored map's two writes.
- **The full read for the stored dependency map: `dag_collect.py` and `dag.py rebuild` (#1611).** Five open-issue lists (goal, blocked, blocking, parked, follow-up) through the shared REST fetch with no assignee filter and a 2,000 cap per list (a hit marks the map `partial`, which `usable` refuses), life from `blockers.classify`, priority from the repository's aliases and prefix, edges from the core extractor plus outstanding ledger hand-offs. References outside the lists are read newest first, 25 per refresh, resolved ones cached seven days, the rest reported `unread`; a merged pull request resolves, a closed-unmerged one does not. A failed list or an empty answer leaves the old file byte-identical. Nothing reads the map yet; the private-clone call count and wall time are owner-gated and not yet taken.
- **The stored dependency map: file, schema and off switch, `dag_store.py` and `dag.py show` (#1610).** `.sdlc/state/dag.json` (schema `dag/1`) is published atomically and holds numbers and codes only, no titles; `load` names a missing, truncated, corrupt or other-schema file and never raises; one refresher at a time through a non-blocking lock that fails open without `fcntl`; `usable` has separate schema, built, partial and age clauses. New keys `discovery.dag.mode` (default `shadow`; `off` reads and writes nothing), `ttl_minutes`, `order` and `cycle_comment`. Nothing reads the map yet.
- **A pure dependency-graph core, `dag_core.py` (#1609).** One standard-library, no-I/O module builds the blocker graph as an object: unresolved closure, blocker-first order and waves, each blocking cycle reported once whichever node a walk starts at, depth, open dependents, components and leaves. Every walk is iterative, so a 5,000-deep chain needs no recursion limit; output is byte-identical for any input order. A merged pull request resolves, a closed-unmerged one does not, and an unknown state never resolves. A library module with no command yet; nothing calls it.
- **Opt-in pick trace: where a pick's `gh` calls and seconds go (#1607).** `SIGMA_PICK_TRACE=1` or `loop.py next --trace` appends one JSON line per pick to `.sdlc/state/pick-trace.jsonl` (rotated at 1 MB) with per-stage call counts by class (list, read, write, graphql, project) and seconds, counted once at the single runner seam; `loop.py pick-trace-report <dir>` prints per-stage median and p90. Off by default: no file and no extra call. The private-clone measurement is owner-gated and not yet taken.
- **The stored dependency map skips other-repository references (#1608).** `blocker_scan.extract_refs` now calls `is_cross_repo` for every match, so `owner/repo#N` and `repo#N` are no longer stored as local blocker edges; the board mirror schema is `board-mirror/v3`, so an existing mirror is refetched once.
- **A verify lease no longer reserves a multiple of its measured peak (#1858).** The ring stored the whole-run peak divided by the lease's workers, and admission multiplied it by workers again, so a workers 1 lease over a multi-process pytest run reserved about five times what the run used (9 GB against 1.77 GB). The ring unit is now bytes per sizeable process of the run, and a verify admission is bounded by 1.5 times the largest whole-run peak (ring `verify_run`); `docs/parallelism.md` states both.
- **The zone classifier reads a gitlink with a missing target as existing (#1853).** On git 2.49 the batched object check prints `missing` for a gitlink whose target commit is not in the object store, so the gitlink path read `new` and a path under it read `new` instead of `unknown`; the classifier now asks the tree (`ls-tree`, one call per 200 missing paths) which of the missing paths are gitlinks. `docs/change-zones.md` carries the new process count and timings.
- **The `label-held` stop lists goals filed after the drain began under the documented gesture too (#1832).** With no `start-run` the window start was 0 and, after #1809, the line never printed. The start check now records `label_checked_at` (first pass for that label, cleared by `start-run`), used as the window start when no run start exists; `docs/label-drain.md` describes the window.
- **The `unassigned` verdict is pinned (#1824).** `label_drain.py pull` is tested to label, comment on and assign an outside armed blocker with no assignee (and to leave one assigned to someone else alone), the `next --label` readiness refusal now counts unassigned members beside the unarmed ones, and the 1.0.16 whats-new page lists the verdict.
- **`loop.py start-run` clears the recorded `label_checked` (#1823).** It survived a new run, so after `start-run` and an unscoped pick `next --label A` skipped the readiness check although no check had passed in that run. The line is now removed; every other `state/STATE.md` line is unchanged.
- **`feature_rebase.py preview` says when an `upkeep.units.include` entry matches no registered unit (#1812).** It printed `"units": []` and no note, so a branch the person asked the sweep to keep current read as "nothing to do". One note per such entry now names any remote `feature/*` branch it matches and says to register it with `/sigma-define`; output with every entry matched is unchanged.
- **The changelog layout duplicate-control test seeds its own repeated entry (#1828).** It no longer depends on the live Unreleased entries naming one issue.
- **A `## Done when` list acceptance refuses is warned by the label plan and no longer blocks `--draft` (#1811).** `label_drain.py plan` warned only on a missing section, so a one-item or multi-line list was picked and then could not be verified; it now warns `no valid Done when`. `acceptance.py record --draft` records a valid draft when the issue body's list is invalid, and without a draft the refusal names the issue body. The landed acceptance record for #1823 no longer names a test file that does not exist.
- **The `label-held` stop no longer lists goals filed before the drain as filed during it (#1809).** With no recorded run start the window began at the epoch, so every armed goal outside the label matched; with no start the line is now skipped.
- **A held verify never advertises a retry sooner than the picker's 30 s floor, and the 1.0.16 whats-new sentence about the label-drain keys is corrected (#1813).** `RESOURCE-HOLD` printed `retry_after=4s` while `next` printed ~30 s; both now use `HOLD_RETRY_FLOOR`. The `label_drain` block ships with its defaults in the init template, so it is no longer listed as absent.
- **The doctor's deny-list park row stops flagging machine parks (#1810).** `_mis_kinded_hardstop_parks` now ignores fenced blocks, parks declared a machine kind (merge conflict, failing check, ...) and `Rebase parked:` titles, and the row text reads as a check ("review each; declare `irreversible` only if it really is") instead of an unconditional instruction.
- **An armed run-label member with no assignee is its own verdict, `unassigned`, and `arm --apply` assigns it (#1807).** It was reported `assigned-elsewhere`, never asked about, refused by `arm`, and the label read `ready: true` while the drain stopped on it. The arming question now unblocks it, `ready` stays false until that answer is recorded, `arm` adds only the configured assignee (no label change, nothing when no assignee is configured), and `assigned-elsewhere` is kept for an issue assigned to someone else.
- **`log.py slots` says `admission HELD` when nothing is claimed or renderable (#1808).** The admission clause is now on every `slots` answer (nothing logged, 0 active goals, none renderable), and when `hold.json` is absent it reads a held `last.json`, the same rule as the doctor row.
- **`next --label` re-checks readiness for every label, not only the checkout's first (#1805).** The start check was skipped whenever the checkout's `run_iteration` was above 0, so a second label picked unchecked after any earlier pick. A passed check now records its label (`label_checked` in `state/STATE.md`) and later picks skip `plan` only inside that label's started run; `next-batch --label` follows the same rule, and a refusal still claims and writes nothing.

- Resource guard: on a cold ring several model sessions are admitted up to the derived room, and a session lease is measured over its process tree, excluding a verify that holds its own lease (#1816).
- **Answering "which kind" in a label drain now declares the kind (#1806).** The question was built with kind `undeclared` while `answer` dispatched on `kind`, so the answer was only recorded; now `answer` declares the kind (`--dry-run` prints `would declare kind <k> on #N`) and the next `plan` asks the member's own question. The park reason shown by `plan` and the `label-held` stop no longer falls back to a Sigma answer or declaration comment.
- **`loop.py verify` admission follows the one resource-mode resolver (#1804).** `SIGMA_RESOURCE_MODE=observe` now logs `would_hold` and admits with no config key, and `enforce` in the environment holds (exit 5) even when the config says `observe`.
- **A goal held behind a dependency cycle is told about it too (#1841).** `dag_cycles.holding` returns the stored cycles a goal is in or waits behind, so the pick summary no longer promises self-release to a goal that sits behind a cycle without being in it; the module docstring now states the two-clone double-comment window and the shared call cap, and two tests pin that a cap-exhausted refresh posts nothing and the next saved refresh posts the cycles it missed.
- **The auto-unpark sweep reads the stored dependency map first and skips an `sdlc:blocked` issue it shows still waiting (#1625).** Only when `discovery.dag.mode` is written exactly `on`, the map is usable and fresh, and the goal has an open explicit blocker: that issue gets no comment read and no state read. Shadow, off, a typo, a missing, stale or corrupt map, an unknown goal or a free goal leave today's full check unchanged (keep-parked marker, dismissal comments, gate-hold kinds, comment-only blockers); parked issues are never resumed. The map only ever skips. In the 25-issue test fixture the sweep goes from 25 comment fetches and 25 state reads to 0 and 0.
- **A running chain grows within bounds, and asks about the rest with a delta sheet (#1589).** Each `chain.py run` cycle re-reads the end goal's open closure (read-only; a failed read is no growth). A new open prerequisite that needs no decision joins through `label_drain.pull`, one printed line, up to `chain.max_added` (default 5) and `chain.max_goals`; the root number never changes. One that needs a decision, is over a bound, or arrives under `--no-grow` or `chain.freeze: true` is not pulled: it is held in `run.paused` with its dependents (the pick skips only those; other branches go on), and a delta sheet with only the new questions is printed, answered with `chain.py answer` (`grow:<n>`: leave it out, or add it) and cleared by `chain.py resume`. A fourth delta sheet (`chain.max_reasks`, default 3) ends the run stuck, reason decision. Follow-ups filed from a member never join and are listed as "filed, not in the chain". Measured with fakes only; not run against a live repository. Provisional, owner to ratify: the default source of follow-ups is empty (no new GitHub search), and a resume keeps the pause count.
- Docs: `docs/chain.md` now documents `chain.parallel`, `chain.max_active` and the active-chain lock with its stale rule and manual recovery (#1865).
- **The architecture document standard and its linter (#1783).** Adds a dependency-free architecture_doc.py (lint, resolve, headings), the architecture.system_root config key, and the standard page; the linter names missing headings, unparseable diagrams, containers with no inventory row and a bad system root. Read-only; the scaffold is a later slice.

## 1.0.16 — 2026-10-17 — the resource guard: machine-derived limits, admission for verify and model sessions, a lease table, holds and shedding, calibrated on macOS and Linux; label drains with blockers and up-front questions; Rulebook learning by label kind; and the filing-triage and upkeep fixes
- **The verify shed follows the one resource-mode resolver (#1794).** `SIGMA_RESOURCE_MODE=observe` no longer lets a critical machine stop a verify, and `enforce` in the environment arms the shed even when the config says `off`.
- **Spend triage recognises a nationality before "dollars" (#1795).** `40 US dollars`, `40 Canadian dollars` and `forty US dollars` next to a compute word now park as a spend phrase; without a compute word, or inside a fenced block, they still arm.
- **The resource guard is calibrated on a real macOS host and in a 2 GiB Linux container (#1772).** Both evidence records are measured. The runs found two Linux gaps, fixed here: a container's total memory is its cgroup limit (the host's memory made every verify wait forever), and the footprint meter reads `/proc` when `ps` is not installed. The five defaults stay uncalibrated.
- **Doctor shows the resource rows on a default install (#1786).** The rows appear whenever the resolved resource mode is not `off` (an empty config resolves to `enforce`), instead of only when a mode was named or parallel goals were on.
- The controls runner matches a FAILED line on the full test node id, so a test whose name is a prefix of another's can no longer pass for it (#1787).
- **Spend triage recognises a dollar sign and more currency codes after the number (#1756).** `40$`, `40 $`, `40 AUD`, `500 JPY` and similar three-letter codes next to a compute word now park as a spend phrase; non-money units such as `40 MB` and amounts inside a fenced block still arm.
- **The lease CLI reads the `resource` config block (#1733).** `resource_lease.py admit|release|status|wait` takes its mode, ttl and limits from the project's `resource` block, like the other resource callers, instead of its built-in defaults only.
- **The session lease is renewed while its session runs (#1740).** `resource_guard.session_lease` starts a daemon renewer thread (default every ttl/3, stopped before the release), so a long session is no longer reclaimed as expired.
- **The autowatch drive now takes a `session` lease (#1758).** A driven `claude -p` session asks for admission like the other model-session spawns; a hold records a `deferred` note, starts nothing and does not count a hop. The spawn ratchet also matches string commands such as `claude -p`. Off unless `resource.mode` or `SIGMA_RESOURCE_MODE` is `observe` or `enforce`.
- **`resource.shed_after` and a controls runner (#1769).** The number of critical samples before a verify run is shed is now configurable (default 3, unchanged when unset; a bad value reads as 3 with a note), and `tools/resource_controls.py` applies each listed resource-guard break to a temp copy in CI and requires its test to fail (five breaks, run once locally; the CI run is unmeasured).
- **Label drain page carries a measured real run (#1761).** `docs/label-drain.md` now holds call counts and wall times from one run on a throwaway private repository (plan, arm, answer, one pick with and without `--label`), names what was not measured, and a docs test keeps the table consistent.
- **Verify admission has one total deadline and records a literal-workers hold as waiting (#1768).** A command list now shares the single `timeout` budget (each command gets what is left; none left is a timeout outcome), and a verify held because a literal `-n N` cannot fit is written to the waiting table so new goal starts do not take its memory.
- **One resource mode resolver for every surface (#1759).** `resource_guard.resolve_mode` (environment, then `resource.mode`, then `enforce`) now serves the picker, verify, sessions, watcher, doctor and log; model-session spawns, verify and the watcher sample step, which defaulted to off, now follow the `enforce` default, and the docs state it.
- **A quoted deny word now holds the filing unless the word before it is descriptive (#1755).** Lead-ins such as later, maybe, yes, go ahead, instead, let us, I'd and we'd before a quoted dangerous command park; a naming verb, a noun head such as command or word, a negation, a determiner or a copula still reads as description.
- **Label drains are documented and measured (#1582).** `docs/label-drain.md` covers the run label from arming to the stop, `--label` appears in the loop and goal skills with one pinned guarantee sentence, and the page's GitHub call counts come from a counting fake transport (the real scratch-repository run is unmeasured).
- **The advisory reviewer spawn (cursor, codex, `review.command`) now takes a `session` lease first (#1738).** `reviewer.py run` uses `resource_guard.session_lease` like the other model-session sites; a hold records the existing failed run (`failure: held`), starts nothing and prints no verdict, so a hold can never read as an approval. Off unless `resource.mode` or `SIGMA_RESOURCE_MODE` is `observe` or `enforce`; off writes nothing.
- **Label drain honours recorded decisions (#1732).** `label_drain.py plan` drops questions that already have a recorded answer and recomputes `ready`, so it agrees with `answer`; `loop.py next|next-batch --label` counts the plan's real open questions and no longer refuses on unarmed members once a `leave them` decision is recorded. With no recorded decision the output is unchanged.
- **Delete-resolution follow-ups (#1741).** The dropped-by-delete list marks where it was cut (`...` on a clipped line, `... (N more lines)` on the record), trimmed lines under 4 characters never count as moved elsewhere, a file under a symlinked parent directory is refused, and a path deleted at one stop that a later stop touches parks as `deleted-path-touched-again`.
- **A quoted deny word after a first-person or adverb lead-in now holds the filing too (#1726).** Lead-ins such as let's, I'll, afterwards and ok before a quoted dangerous command park like the unquoted form.
- **Label spend-cap test and doc note (#1744).** The spend cap is asserted at exactly level 2 and the spend answer path is shown never to raise the level; the Rulebook doc says earlier `repo`-area arming answers no longer count toward a label-kind pair.
- **A recovered run-label answer now records a goal (#1725).** When the arming effect landed before the record, the rebuilt question had no members, so the record had no issue and its decision comment was not posted; the lowest open member now carries it.
- **A recovered run-label answer with no open member left now records without a comment (#1751).** The record is stored with no issue, one line says why, and no comment is attempted, so no comment error text appears.
- **Label recommendation also needs the records gate (#1743).** With records closed and rules open the run-label plan is now byte-identical to the old output, and the history line is only for the label-set question.
- **Run labels learn by kind (#1581).** `label_drain.py plan` and `answer` record the arming question under `label-kind:<kind>` (kind from the label prefix or `label_drain.kinds`), show an approved rule's option first as recommended and add a history line per question when records are on; the answer record carries `rule_id`, `shown` and `accepted`, public repositories hash the label name, and the doctor lists answers, level and rule coverage per label kind. With the gates closed the output is unchanged.
- **The resource guard reports its own liveness (#1604).** `log.py slots` appends `admission HELD 12m: memory` while `hold.json` is held; the watcher tick makes one more bounded call, `resource_guard.py sample --record`, only when `resource.mode` is `enforce` or `observe` (it refreshes `last.json` and `hold.json` and reclaims stale leases); `/sigma-doctor` gains seven `resource` rows (platform, mode, admission with the "held with 0 leases: other software" wording, sample age against the watcher bound, stale leases, `max_concurrent` against the derived cap, a `-n` pin against the derived workers), shown only when `parallel.goals.enabled` or a `resource.mode` is set; with `ledger.enabled` a hold start and end each write one note, at most one per `hold_alert_minutes` (default 10, uncalibrated).
- **`loop.py next-batch|next` can answer `HOLD` when the machine has no room (#1600).** Before any claim the picker takes one resource sample: slots become the lesser of `parallel.goals.max_concurrent` and how many goal-cost units the headroom admits, and with none it prints `HOLD` on stdout and `HOLD (reason; retry ~Ns; held since ...)` on stderr, exit 0, claiming nothing and spending no budget. `resource.mode: observe` logs the would-be hold and admits; `off` skips the check; an unsupported platform or a guard error under `enforce` admits one goal with a one-line notice. The supervisor reads `HOLD` as a clamped sleep (30 to 900 seconds) that does not consume attempts. `SIGMA_RESOURCE_MODE` overrides the mode (the test suite sets `off`). The programmatic `run_loop` driver is not gated. Thresholds are uncalibrated.
- **The supervisor session lease now lasts 24h, not the 6h default (#1737).** A live supervised session longer than 6h was reclaimed as expired, freeing its slot while it still ran; both supervisor call sites now pass the ttl, and a dead pid is still reclaimed at once.
- **Every Sigma-spawned model session now takes a `session` lease first (#1603).** The judge, the supervisor (Claude and Codex) and the upkeep launcher share `resource_guard.session_lease`, which releases on exit, exception or timeout; a hold becomes each site's own refusal, pause-and-relaunch or deferral. Off unless `resource.mode` (upkeep config) or `SIGMA_RESOURCE_MODE` is `observe` or `enforce`; off writes nothing. A ratchet test fails on a new host-CLI spawn that is not gated or listed.
- **`resource_lease.py` follow-ups (#1722).** Reclaiming a lease whose pid was reused no longer measures the foreign process into the cost ring; Linux process start is in seconds (ticks divided by the clock rate) so the 2 s tolerance means seconds on both platforms; `wait` applies the same pressure and `max_goals` gates as `admit`; a lease record without a goal no longer raises.
- The resource guard keeps a hold's original start on repeat ticks, reads an empty history as open, writes `hold.json` through a per-process temp name removed on failure, and reads a `cpu_reserve_cores` at or above the core count as derived plus a note (#1714).
- **`resource_lease.py` lease-table fixes (#1715).** A lease whose pid was reused by another process (start time differs from the one recorded at admit) is reclaimed as stale; `wait --kind goal` holds while a started goal's verify is waiting, matching `admit`; releasing a lease file with no id no longer raises KeyError; `wait --max` rejects nan and negative values with a usage error (exit 2).
- **Session upkeep resolves a delete when no line is lost without a record (#1716).** When the integration side deleted a file the unit changed and the session keeps the delete, every unit-added line must be elsewhere in the resolved tree or listed in `dropped-by-delete.txt` and approved by the independent review; the list goes in the stamped commit message and the upkeep record. When the unit deleted a file the integration side changed, every integration-added line must be elsewhere, and no list can save it. Resolutions with no delete are unchanged.
- Filing triage now parks euro and pound amounts (symbol, code or word) near a compute noun as spend, like dollar amounts; fenced blocks and amounts with no compute noun still arm (#1710).
- **A quoted or backticked deny word after an action verb now holds the filing (#1704).** A command in quotes after a verb, a hand-off word or a purpose clause (redact X to nuke Y) parks again; quoted mentions after a noun head or a naming verb still arm.
- The Decision Rulebook doc's migration section no longer says rebase upkeep findings still get the legacy confirmation label while triage is on; it names the triage-off exception, and a docs-claim test pins it (#1709).
- **A label drain pulls open blockers, refuses to start on open questions and stops as `label-held` (#1579).** Under `--label` only: a held-on ref outside the label is armed and pulled in (once per ref, cap 50), `next` prints the `label_drain.py` verb to run when members are unarmed or questions are open, and a run with open but unpickable members stops `label-held` instead of `backlog-empty`. Unscoped and `--feature` runs are unchanged.
- **The upkeep confinement docs list what the macOS wall does not cover (#1712).** The profile allows everything by default, so the keychain and mach services stay reachable, reads outside the listed credential directories stay open, and writes to the temp areas stay open. The dead `SESSION_ARGV` constant is removed; the doctor flag check now reads `session_argv(True)`.
- **The applier now says when evidence behind the default branch holds it (#1699).** A real tick and `--dry-run` print `applier: held - <reason>` instead of nothing or `would behind`, and the doctor applier row adds `HELD: <reason>` until a later tick runs; pull to clear. Output with current evidence is unchanged.
- **`resource_lease.py admit|release|status|wait` keeps a lease table over the resource guard (#1599).** Under an `fcntl.flock` lock each admit reclaims stale leases (dead pid or past ttl), counts the unmaterialised remainder of every lease, and grants the largest fitting count or holds with a retry time (exit 10); costs are the p90 of the last 32 measured footprints per kind, outliers above 4x the median excluded and logged, and a verify gets at least one worker when one fits. State is in the XDG state folder beside `hold.json`; admission is paused, never a process. Not called by anything yet (operator-run); POSIX only.
- **The upkeep docs say what the agent conflict level does with no spend key set (#1694).** It runs with no spend limit; set `max_budget_usd_per_unit` (and optionally `spend_ceiling_usd_per_day`) to cap it. The doctor row `resolver flags` no longer fails while the only unverified flag is `--bare`, which the resolver never requests.
- **The resolver and reviewer can now authenticate (#1691).** New key `upkeep.conflicts.agent.credential_var` (default null) names one environment variable holding the model login; it is the only credential forwarded (never `GH_TOKEN`, `GITHUB_TOKEN`, `SSH_AUTH_SOCK` or `GIT_*`). A launch runs a bounded `claude auth status` in the scrubbed environment first and parks with "resolver cli is not logged in in the scrubbed environment" when logged out; the doctor gains a `resolver auth` row. Not run against a real CLI: the live run is owner-gated (Awaiting).
- The resource guard is documented in `docs/parallelism.md` with its controls table and the macOS and Linux calibration records, where the macOS record is a partial run (one guarded verify, held by the memory gate on an already loaded host, no footprint measured) and the Linux record stays NOT RUN, so the defaults stay uncalibrated (#1605).
- **`label_drain.py answer <sdlc_dir> <label> --answers <file.json> [--dry-run]` applies a person's answers to the up-front questions (#1580).** The file maps question ids from `plan` to options; an unknown id or an option outside the bank refuses the whole file (exit 2, no write). Per answer the effect comes first (`arm` for the arming route, `unpark.py resolve` for a parked member, the single-use `sigma:spend-approved=<token>` marker only on approver-authored paid members for `go ahead`, the others named), then one decision record with scope `label:<name>`; a failed effect writes no record. Questions left out stay open, `plan` is re-run to print what is open and `ready`, and a repeated answer records once.
- **`label_drain.py arm <sdlc_dir> <label> [--apply]` arms the unarmed members of a run label and pulls in their open blockers (#1577).** Dry run by default; with `--apply` each unarmed issue gets the goal label (parked and blocked labels dropped in one swap), a priority label only if it has none (`label_drain.default_priority`, default P2) and the configured assignee only if it has none, via the triage action pair. A pulled blocker also gets the run label and one comment (`label_drain.arm_pulled_blockers`, default true). Upper-tier, parked, gate-held and other-assignee issues are refused with a reason; no body is edited, no label created or removed.
- **The upkeep resolver session is confined, or has no Bash (#1693).** Where `sandbox-exec` exists (macOS) the launch is wrapped in a profile that denies reads of credential directories and writes outside the session, and limits network to port 443 (not filtered by host); where no wall exists the session runs without the Bash tool. The doctor row `resolver session confinement` is computed from the same function and says which. PROVISIONAL: no live run yet (owner-gated); this corrects the #1573 entry's claim of a wall.
- **`label_drain.py plan|status <sdlc_dir> <label>` shows what a run label would drain, read-only (#1576).** It lists the open members with a verdict each (armed, unarmed, parked with its kind and question, upper-tier, assigned-elsewhere, held-by-gate), pulls their open blockers transitively (depth 8, at most 50 reads; a pull request, another repository or an unreadable ref counts as unresolved, never satisfied), warns on cross-unit edges, cycles, a missing `## Done when` and a declared paid step, prints the number of calls made, and refuses more than 200 members. It never writes and never removes the label.
- **The applier no longer applies silently when the ask's gesture does not match the rule option's gesture (#1362).** At level 4 such an apply now comments (and is not counted by the spot check); matching applies and a closed gate are unchanged.
- **Retiring an auto-approved rule now sticks for its pair (#1696).** `rulebook.retire` of a rule with `auto: true` (while `rulebook.rules.auto_approve` is on) records the pair in a `retired_pairs` list in the rulebook file, and `rule_draft.auto_approve` no longer redrafts it; a hand `draft` or `approve` of the pair clears the record. With the gate off, or for a hand-approved rule, the file is written exactly as before.
- The newest-parked-label-event read now follows event pages (at most 10 pages of 100) instead of giving up on a full first page, so a label-only re-park on an issue with 100 or more events is no longer resumed by the sweep; a timeline longer than the cap still reads as no signal (#1639).
- **The applier tick prints only actions taken on issues (#1564).** It reports `applier: N applied` and `applier: N vetoed` on separate lines, each only when N is above zero; ask bookkeeping (opened, armed) no longer counts as applied and prints only with the new `--verbose` flag (the `sync` verb still prints its opened count).
- `loop.py next` and `next-batch` take `--label NAME` (#1575): the run is confined to goals carrying both the goal label and that label, across units, and each goal is still based on its own unit branch; a missing, reserved, unknown, or `--feature`-combined label is refused with exit 2 before any backlog read.
- The upkeep sweep skips its backup prune when the sweep cap is already spent, and touches the sweep beat before every git call during the prune, so a slow remote does not make it look dead; the prune also gets the sweep's remaining cap as a deadline, so no git call starts once it is spent and the default runner's call is cut at it, recorded as outcome timeout and retried by the next sweep (#1632, #1700).
- **The upkeep auth probe runs under the session wall, and the docs say the default parks (#1713).** `auth_status` takes the wall's argv prefix; the launcher preflight and the doctor `resolver auth` row run `claude auth status` inside the same confinement as the session where one exists (macOS), plain elsewhere. `docs/upkeep-part-b.md` and the doctor fix text now state that with `credential_var` unset every agent-level launch parks until it is set. The no-login end-to-end test now checks the logged-out state and the untouched branch tip for real. The wall stays unverified against a live session.
- A quota reset time read back from a park comment is now bounded like the parser's (#1641): one more than 7 days after the park counts as unknown, so the ordinary window applies.
- A park re-applied by label only (no Sigma park comment) after a waiting note is no longer resumed by the sweep when its blocker closes; the signal is the newest `sdlc:parked` label event, and an unreadable event keeps the old behaviour (provisional, owner to ratify) (#1630).
- A quota park that names a reset time or retry-after now records `reset_at` on the park and the ask, and the ask is held until then; when no reset is named it waits the ordinary window (`window_minutes`), replacing the fixed 24 hours (#1563).
- **Upkeep's agent level resolves in one scratch session per unit (#1573).** One history-less, remote-less copy re-entered at each conflicted commit, with base/ours/theirs, commit messages and earlier stops as context, edit/build/test allowed, a network wall where the platform has one (the doctor says which), a whole-session wall clock, and the same write-back and proof gates; the plain export remains for plans without `session`.
- **A verify that runs into sustained critical pressure is stopped, not failed (#1602).** With `resource.shed` at its default `verify`, three critical samples in a row stop the verify process group Sigma started (TERM, a grace, then KILL); the result is `RESOURCE-HOLD (shed)`, exit 5, with no evidence and the goal not failed. No session is signalled and nothing is paused.
- **`unpark.py report <sdlc_dir>` shows what the applier would do (#1561).** Read-only: every parked or blocked issue with its declared or suggested kind, area, matching rule and gesture, the pair's level, and whether the applier would act now, later (window) or never (and why), then one total per outcome; `--json` for tools.
- **The applier reads stuck pending asks at most once a window (#1360).** A pending ask older than twice its window is read for an owner `no` once per window instead of every tick, recording `veto_read_at` on the ask; younger and applied asks are read every tick as before (provisional, owner to ratify: a `no` on a stuck ask can be honoured up to one window late).
- **The `ai_filed` per-goal cap parks the lowest priority, and `handoff.py open --priority` is forwarded (#1697).** Below `ai_filed.cap_bypass_priority`, a filing that hits `ai_filed.max_per_goal` parks the goal's lowest-priority filing (newest among equals), which can be an armed one that then gets the parked-at-filing comment; equal priorities still park the last filed. `open --priority P1` now bypasses the per-goal cap like `track`; `ai_filed.max_per_run` still parks it. Counter entries gain `issue` and `prio`.
- A secret straddling the 300-character cut of a decision record's choice or reason is now scrubbed before the cut, so no fragment survives, and the import summary still counts it (#1631).
- **Bulk-declare park kinds, and a suggester that reads clauses (#1562).** `unpark.py declare <dir> --from-suggestions [--kind K] [--dry-run]` declares every undeclared park whose suggested kind is confident, one `[declared]` or `[skipped]` line each; `irreversible` and `unknown` are never bulk-declared. The suggester counts `delete`, `drop table`, `force push` and `destructive` only in action position (the #1519 clause rule), so a park that merely mentions the word is no longer suggested irreversible.
- **Upkeep's agent level can launch (#1554, slice 1).** The probed resolver flags are confirmed (only `--bare` stays refused), the model catalog holds real ids, and `conflicts.agent.max_budget_usd_per_unit` / `spend_ceiling_usd_per_day` are optional: null means no limit (no `--max-budget-usd`, no ceiling check; a set cap or ceiling is enforced as before). The doctor names the mode. Tested against a stand-in command only; the live run with a real model is owner-gated and not done.
- A `keep-parked` on a quota park answered "wait it out" no longer posts the sweep opt-out marker, like a dependency "wait for it", but the sweep does not resume a quota park; every other route still does (provisional, owner to ratify) (#1547).
- The upkeep sweep now prunes backup refs past `backup.keep_days` by itself, keeping the newest `backup.keep_last` per unit, once per sweep and bounded; a failed prune never fails the sweep and is retried next time, and `/sigma-doctor` shows the backup count and last prune (#1557).
- **The rulebook can approve its own learned rules (#1555).** `rulebook.rules.auto_approve` (default false) lets the watcher tick, `rule_draft.py list` and `suggest` draft and approve a rule for every learned pair with a majority option, as the first configured owner, at any level; the applier applies it after the window, an owner `no` holds it until reconfirmed, hard-stop kinds are never touched, and the doctor warns while it is on.
- `rule_draft.py rules <dir>` lists every approved rule (id, kind, area, option, action, last confirmed), and the doctor's rulebook row counts approved rules per action and names the verb (#1546).

- Decision records scrub secret shapes (the leak scan's set) from their free text before the file is written, and the import summary prints how many values were scrubbed (#1558).
- **`applier.py --dry-run` shows the plan with the applier off (#1695).** With `rulebook.autonomy.applier.enabled` not true it prints the off line and then the same `would ...` lines the enabled applier would, planning with that one gate treated as open and writing nothing (no heartbeat, prune, ask write or GitHub write); output with the applier on is unchanged.
- **`applier.py --dry-run` says when the applier is off (#1545).** With `rulebook.autonomy.applier.enabled` not true it prints one line saying the applier is off and exits 0, instead of printing nothing; output with the applier on is unchanged.
- **The land verb measures the sibling half of a pair itself (#1552).** `feature_land` used to pass no landed measurement, so any unit with a second repository was always refused as "nothing was supplied to measure". It now reads the sibling's pull requests and proceeds only when one merged; an unmerged or unreadable answer still refuses, and the refusal names the goal recorded for that repository and the remedy.
- An AI-filed issue whose requested priority (`--priority`) is P0 or P1 is armed (at its bucket priority) past a reached per-goal `ai_filed` cap while the counter is readable (key `ai_filed.cap_bypass_priority`, default P1, invalid reads as P1); lower requested priorities and the per-run cap still park, with a reason naming `ai_filed.max_per_goal` / `max_per_run` (#1553).
- **`reconcile.py blockers <sdlc_dir>` previews the blocker priority repair (#1560).** Read-only and mode-independent: it lists each blocker the repair would raise (current and new priority, the goal it blocks), the blocking cycles and the outside or unreadable blockers, and writes nothing; `GitHubSource.repair_blocker_ranks` gains `preview=False` for it.
- **`feature_rebase.py preview` is a sweep-level dry run (#1559).** It lists every unit the sweep would consider (`upkeep.units.include`/`exclude` applied) with a predicted outcome (current, fast-forward, clean rebase, conflict with its files, or refused with the reason), from the remote-tracking refs, with `--fetch` as the only network step. It moves no ref, pushes nothing, makes no worktree and works with the upkeep gate closed; the conflict answer is a merge probe, so a rebase may still differ.

- **A dependency park kept parked by a "wait for it" decision is resumed when its last blocker closes (#1549).** The decision (a person's answer or an applied rule) now posts a waiting note; the sweep resumes only a park carrying it, as an autonomous unpark, and the keep-parked opt-out marker still wins.

- **`resource_guard.py sample [--json]` reads the machine's memory, swap, pressure and CPU (#1597).** New stdlib-only readers (ctypes on macOS; /proc and cgroup v2 on Linux) return a typed `Sample` plus a per-process `footprint(pid)`; any other platform or an unreadable total raises `Unsupported` and the command exits 3. Nothing calls it yet; no process is spawned and no file written.

- **Session-mode upkeep resolves every conflict shape a person could (#1692).** In session mode the protected-path, structural, merge-stop and count refusals no longer apply (the proofs and `timeout_minutes` are the gate), add/add and delete/modify stops are given to the session and applied as `git add` or `git rm`, a refused proof is fed back to the same session before parking and the park names why the last try failed, and the attempt record is keyed by unit tip + base tip so a moved base starts fresh and a run cut off by the sweep cap is not counted. Legacy mode is unchanged.
- **`resource_guard.py` derives limits from the machine (#1598).** `derive` and `decide` turn a reading into a memory reserve, share cap and CPU reserve as ratios of the machine, hold on the lowest of three samples and resume on the higher of the lowest two, and `hold.json` is written by atomic rename; the new `resource` config block is all-null (derived) and documented in `docs/configuration.md`.
- **`loop.py verify` runs under admission when `resource.mode` is `enforce` or `observe` (#1601).** The proving command runs in its own process group with a lifeline and the `verify.timeout_minutes` budget, output kept to a 64 KiB tail, a `{workers}` token (integer only) plus `SIGMA_VERIFY_WORKERS` and `PYTEST_XDIST_AUTO_NUM_WORKERS` carry the granted worker count, and the tree's peak footprint per worker is recorded as the learned cost; a hold exits 5 with `RESOURCE-HOLD` on stderr, writes no evidence and runs nothing. Unset or `off` is unchanged. The xdist variable was checked against pytest-xdist 3.8 only.
- **The import model classifier scrubs the question and option labels before sending them (#1698).** `build_request` runs both through the secret-shape scrub before the 300-character clip, so a key in a past question never leaves the machine, not even as a clipped fragment; the cache key and ordinary prompts are unchanged.
- **The applier reads pending asks that cannot apply at most once a window (#1702).** An ask with no matching rule, a level below 3, a hard-stop kind or the daily cap reached is throttled like a stuck one, from its first tick rather than after two windows; an ask that could apply is still read every tick, and an owner `no` on a throttled ask lands within one window.
- Blocker priority repair no longer re-reads the same ten newest outside blockers every tick: a blocker read and found at its rank (or raised) is skipped for ten minutes, so older ones are reached; unread blockers are counted in the repair state and the doctor row (#1706).
- **`label_drain.py plan` asks every up-front question in one pass (#1578).** `plan` now returns `questions` and `ready` (and a numbered section in text): each parked member's own question (an undeclared park first gets "which kind"), members no gate can classify, pulled blockers a person must decide on, the arming route once per label (new closed-list kind `label_set`, with a bank entry whose options none unpark), and a spend question only for a paid step the hard-stop net recognises, printed with the single-use, no-dollar-cap sentence. Every text comes from the question bank; `plan` stays read-only and exits 0 either way.
- The blocker repair preview applies the same ownership test as the repair: with hard stops on, a blocker Sigma does not own is listed as skipped, not as to raise, and the doctor row names the refusal instead of blaming label permissions (#1707).
- A filing or migration leftover that asks a person to decide now parks instead of arming: `ai_filed.triage.question_patterns` (title regexes, `[]` disables) and `handoff.py track --needs-person <kind>` declare a question, and `promote.py migrate-confirmation` parks them too (#1703).
- **Filing triage reads a currency sign after the number and hyphenated hard-stop words (#1734).** "Spend 40€ on cloud credits" and "30£ of GPU time" (also CHF, ¥, CAD, INR, yen, quid) now park as spend like the sign-first forms; the compute-noun and fenced-block rules are unchanged. "force-push" and "force_push" now match the "force push" hard-stop word, and the parked text still quotes the original clause.
- **The doctor now reports an unreadable AI-filed counter even when the config has no `ai_filed` block (#1731).** A missing or non-object `ai_filed` counts as empty for the "AI-filed counter is readable" and "AI-filed triage config is valid" rows, so a corrupt counter file no longer hides behind a default config; JSON-false triage stays silent.
- **Phase rules defer to change zones, and `zones.py check --plan` never prints `over` (#1542).** Plan, research, plan-review, implement and review follow the rule `zones.py classify` prints and restructure an existing legacy file only with `intent: yes`; plan-review runs `check --plan` and rejects on `verdict: over` or a plan that restructures a legacy file without intent, never on a bare `verdict: unknown`; review reports `unrequested legacy restructure` on `check --diff` `verdict: over`. Semantics change: plan mode only names the legacy files (`within` with a dated record (one with a `drafted` line), else `unknown`), and size is measured at review by `--diff` (`docs/change-zones.md`). The effect on model behaviour is UNMEASURED (#1544 is the deferred baseline).
- **Legacy change and refactor intent (#1541).** The read-only `zones.py check --goal N (--diff | --plan FILE)` measures how many lines of existing legacy files the working tree changes (or a plan names) against `design.restructure_lines` (default 40) and whether the goal's acceptance record declared that intent, printing one row per legacy file and `verdict: over|within|unknown` (`docs/change-zones.md`). Acceptance records now carry `drafted: true|false` (contract 1.4.0, additive: older records stay valid and read as intent unknown, and with no usable record `check` prints `intent: unknown` and the verdict is `unknown`, never `within`).
- **goal-design numbers its functional requirements and traces each to a slice (#659).** The design artifact gains `## Functional requirements` (`- **FR-n.** <EARS sentence>`, or `- None.`) after `## Premise check`, and the slice table gains a `Requirements` column. `goal_design.py requirements <artifact> [--plan <plan.json>]` checks the structure, EARS form, ids and trace (exit 2 naming each offender) and `goal_design.py served <artifact> --slice <n>` prints the `## Requirements served` block goal-review pastes into each child. The EARS patterns live in one importable module, `ears_patterns.py`. goal-review reports the violations; that its verdict becomes REJECT rests on the reviewing model following the prose, and nothing enforces it. Pre-#659 designs are not rewritten.
- **`sysgraph.py validate <file>` checks a system graph fragment, with evidence on every edge (#663).** New `skills/sigma-kg/schema/sysgraph.v1.json` (11 node types, 11 edge types, per-source evidence rules, in Sigma's own format, not JSON Schema) and a read-only, stdlib-only validator that names each edge without evidence, each unknown type, and refuses an unknown major version. Structural, not truthful; model-sourced evidence is never premise-eligible. See `docs/system-graph.md`.
- **Change zones (#1540).** `design.zones` in `.sdlc/config.json` (absent by default, owner-declared, last matching glob wins) and the read-only `skills/sigma-loop/scripts/zones.py classify <path>...`, which prints each file's zone, whether it is new at the branch's fork point, and the one rule that applies (`docs/change-zones.md`). `/sigma-vision` may suggest candidate legacy paths but never writes the key.
- **`quality_delta.py <goal>` measures each configured quality metric at the merge-base and at the head (#1635, PRD-0008 R-01).** Opt-in `quality.metrics` (absent by default), read from the config as committed at the merge-base; each command runs once per side in a scratch worktree, one at a time, as an argv with no shell, in its own process group (killed whole on timeout) and with credential-shaped variables removed, behind a memory probe derived from the host. Prints base, head, delta and `better`/`same`/`worse`/`unmeasured`; a failed or timed-out command or uncommitted work is `unmeasured`, never `same`. See `docs/quality-delta.md`.
- **`outcomes.py report` counts reverts and quick fixes per merged goal (#1636).** A read-only `sigma-log` verb that reads the action log and one `git log` pass and prints, for each mature goal, the reverts and `fix`-subject commits touching its files within 14 days. Its first line says it is a proxy, it prints no rate, and it prints `unmeasured` with the reason below 10 mature goals, with the log off, in a shallow clone or for a window of 14 days or less; the window is capped at the action-log retention. Shared files (a fixed list plus any file in over a fifth of the commits) attribute nothing. It writes no file and uses no network.

## 1.0.15 — 2026-10-16 — the Rulebook learns and acts: declared question kinds, live comparisons, applier asks and vetoes, importance-ranked rule suggestions, upkeep union merge and agent conflict level, claim release, and ledger host privacy
- The applier opens no ask for a park a person already answered (keep-parked, unpark or promote), so a sync after a rule is approved never turns an earlier human decision into a rule action (found by the acceptance run).
- The goal-replay conflict cause probe now has a per-pass time budget (three guard timeouts, after which findings keep the original wording), and the rebase's reported text in the finding is sanitised and capped; a probe/replay disagreement is documented as unknown (#1537).
- **Upkeep's agent level is hardened (#1536).** A sweep child that finds its sweep counter missing, inactive or from another run now fails closed (the single-unit pass is unchanged), a resolver result that drops a line the integration side added is refused as `base-line-dropped` naming a few lines, and the doctor's `resolver configured` row fails while the model still resolves to the placeholder id.
- The goal-replay conflict finding now says whether the upkeep pass caused it: a read-only `git merge-tree` of the goal tip against the unit's previous tip reports it as pre-existing (with the previous tip, backup ref and conflicted paths), introduced by the pass, or unknown, and only the introduced case says the pass brought the conflict forward (#1494).
- The upkeep sweep note now ends `:units=<n>` (units that ran, `0` for an empty sweep), the doctor upkeep units row skips branches named in `upkeep.units.exclude` and its remedy names that list, and a test pins that a unit differing from its branch only in case is registered (#1535).
- **A live session can no longer sit on claimed goals it never starts (#1531).** On a GitHub source, any session's pick releases a goal another live session has held longer than `session_release.hold_minutes` (default 30, `0` = off) with no work record and no agent marker, with a `claimed but not started` comment; started goals and goals inside the hold are kept. `next-batch` limits its picks to the session's free slots.
- **Upkeep's agent conflict level is fed from configuration (#1516).** `upkeep.conflicts.agent` adds model, per-unit budget, daily spend ceiling, timeout, sweep unit limit and reviewer keys; the level behaves as off until both spend keys are set, a reached ceiling parks the unit as `spend ceiling reached`, a resolver result that drops a unit line is refused with the attempt in the finding, and the doctor reports configuration, spend today and the last resolution. The launcher's unverified flags and placeholder model catalog are unchanged, so a real run is still refused until the owner-gated probe.
- The upkeep sweep now says what it cannot see: the job record gains `units_listed`, `unregistered` (remote `feature/*` branches with no registry record) and the registry reader's `notes`, and the doctor shows an upkeep units row naming each unmaintained remote feature branch, also when no `.sdlc/features/` exists (#1493).
- Upkeep findings are now filed at the lowest AI bucket priority (P4 by default) instead of the human default P1; a triage park writes that priority too, and `promote.py migrate-confirmation` swaps a followup's priority label for the bucket priority when it arms it (#1484).
- The upkeep engine now records the per-unit state file (`.sdlc/state/upkeep/units/<unit>.json`) at its single exit on every pass, under the unit lock, and the job no longer records the same outcome a second time (#1492).
- With triage on, a rebase-upkeep finding (goal-branch conflict, parked conflict, direct commits, would-drop refusal) is now filed parked with a declared question kind (`merge_conflict` or `needs_decision`), a park event and the lowest triage priority instead of P1, and no longer carries the legacy confirmation label, so the doctor no longer reports it as a leftover; with triage off nothing changes (#1490).
- **`rule_draft.py suggest` ranks which question kind and area pairs deserve a rule (#1513).** It scores each pair from parks, hours parked, goals blocked and answer agreement, names the majority option and whether one any-area rule covers it, never lists hard-stop or unknown kinds, and `--propose N` drafts the top N as proposals (never approved); the doctor's rulebook row lists the top uncovered pairs when rules are on.
- The source-error downgrade-to-park declares `quota` for a quota or budget failure and `needs_decision` otherwise, and the stale-worktree escalation park declares `needs_decision` (#1524).
- Filing triage holds a deny word only in an action clause: a clause that describes redaction, detection, gating or documentation before the deny word no longer parks, and the park reason now quotes the matched clause. Secret-shaped text and spend amounts still hold (#1519).
- **Upkeep's mechanical level resolves two append-only shapes (#1515).** A dated `## YYYY-MM` log and a bullet-list file that both sides only added to are unioned (per section in date order; base order then the unit's new items); an edit or removal on either side still parks.
- A config that sets `discovery.blocker_promotion.mode` to `"smart"` now gets a one-time skip line from the reconcile tick and a not-OK "blocker priority rule inactive" doctor row naming the one-word fix to `"always"`; what smart, always and off do is unchanged (#1489).
- `board_migrate.py --apply` now snapshots every card by project item id (issues, pull requests, drafts), fails if any card's Status changed during the option write, and prints counts that add up to the board (moved cards shown as a subset); an existing lane prints no kept-their-Status claim (#1491).
- **Ledger entry file names can use an alias or a per-repository salted host token, and the doctor warns about raw host names on a public repository (#1514).** `ledger.host_alias` and `ledger.salt_host_token` (both off by default, which changes no file name) replace or salt the hash of the host name in `entries/<actor>-<host>.<pid>.jsonl`; older files stay read and attributed, and the doctor's `ledger entries carry no raw host name` row reads the local copy of the ledger branch.
- An unstamped legacy answers block is no longer counted for a newer stamped park, and a quota wait-it-out ask is applied only after its recorded reset time (#1522).

- **The doctor row for `blocking_priority_override` describes the within-tier order (#1509).** It said a blocking goal sorts ahead of every other issue regardless of priority tier; it now says a blocking goal goes first within its own tier and a blocker is raised to the tier of what it blocks.
- **Session end and dead sessions now release goals they claimed but never started (#1529).** On a GitHub source, `loop.py session-end` hands back each goal in its own session marker that has no work record and no agent marker, through the same release as the over-capacity path (comment `claimed but not started: session ended`, ledger `release`, action-log `released`); a dead session's entry does the same on the next pick or start after `session_release.grace_minutes` (default 15). Started and live-session goals, a mismatched generation, and the local source are untouched.

- A needs_decision closing answer is now normalised through the bank (case, spacing, a trailing recommended marker) into the stored `answer`; other text is `free` and never learnable (#1521).

- **The applier now asks for parks that already exist, never asks twice for one park, and counts its window from when a rule became eligible (#1499).** `applier.py` runs a bounded sync (20 reads per tick) before each tick, an ask in any state covers its park, a new park or an unpark supersedes or closes the old ask (superseded asks are pruned after two days), an ask opened below level 3 is armed with one notice comment and a fresh window, the applied record carries its gesture and answer, and `applier.py <dir> --dry-run` prints the plan and writes nothing. Closed, nothing changes.
- The upkeep session line now says `window open, retry after HH:MM (last attempt HH:MM)` when a recent attempt stamp holds an open window; the line and the trigger share one decision function, `feature_upkeep_window.decide` (#1507).
- A merge parked for a missing approval now says the PR is not approved and how to approve it, instead of blaming GraphQL; the failed-read (budget) park keeps its wording (#1506).

- `promote.py migrate-confirmation` now arms an item whose only hold is an open blocker (`sdlc:goal` plus the `sdlc:blocked` overlay, reason `armed (held by #N)`) instead of parking it; the pick-time dependency hold and auto-unpark take it from there (#1518).

- **The confirmation migration no longer arms upper-tier items (#1517).** `promote.py migrate-confirmation` removes the retired label from an item labelled epic, story, dossier or spec and reports `upper tier: label removed, not armed` (no goal label, no park); `promote.py apply` refuses such an item with one line.
- **Rulebook levels pool machines, survive retention and recover from vetoes (#1500).** A pair's comparisons count together across machines (a machine with too few comparisons no longer caps it, a disagreeing one with enough still does), the ladder reads the newest `l4_min_answers` comparisons whatever their age and pruning keeps them, a veto's one-level drop wears off after `veto_recover_after` agreeing answers, and a missing area reads `repo`.
- **Blocker repair no longer writes to merged pull requests, builds edges from prose, or lets the dry pass change the cache (#1475).** The four blocker-priority writers drop any blocker that is not OPEN (MERGED and CLOSED resolve) and never raise a pull request, whole-body scans use only blocked by / depends on / depends upon, the dry pass writes nothing, and outside blockers beyond the 10-read cap are reported on stderr and in the result (`unread`).
- **The import `folders read:` line lists only folders actually found (#1523).** A project folder skipped as not found under any profile no longer appears in the line; it stays in the `skipped:` note.
- **An optional shared weekly and monthly spend cap covers every paid model call (#1502).** `rulebook.spend.weekly_usd` and `rulebook.spend.monthly_usd` (both unset by default, which changes nothing) cap the real cost of the import classifier and the drift judge together over a rolling 7 and 30 days; a call that would run past a cap is refused with one line, counted in `.sdlc/state/spend-cap.jsonl`, and shown by the doctor with the reset time.
- **Import docs show a project-folder form that works in bash and zsh, and a scan prints the folders it read (#1503).** The rulebook import section and the `--project-dir` help say one folder per flag (or a quoted array), and `scan`, `plan` and `apply` print a `folders read:` line on stderr.
- **Import calls a missing project folder "skipped", and plan and apply print scan notices (#1488).** A `--project-dir` found under none of the given profiles now reads `skipped: ... the other folders were read` instead of `refused`; `plan` and `apply` print the scan notices on stderr, and `apply` adds a `partial import: N files not read` line when a time budget, size cap or candidate cap cut the import short.
- **A hand-typed blocker on a third-party issue is reported, not raised, when hard stops are on (#1468).** The blocker-priority writer checks ownership before any write, so a foreign issue gets no priority label, no park and no comment, one stderr line names it, and the reconcile count leaves it out; `note()` returns False on a guard refusal, and a Sigma follow-up label now counts as Sigma's own.
- **The drift judge records which documents it did not see (#1481).** A document past the `max_total_chars` budget is no longer passed on empty and listed as read: it is named in `documents_clipped_out`, a cut-short one in `documents_truncated`, the prompt carries no empty block, and the doctor warns when the documents exceed the budget.
- **Headless judge calls no longer read the caller's project (#1472).** The import classifier, drift judge and unit assigner/validator now run `claude -p` in a fresh empty temporary directory (refused under an instruction-file ancestor), without `CLAUDE_PROJECT_DIR`, and with `--setting-sources user`, `--strict-mcp-config` and `--no-session-persistence` when the installed CLI lists them; the privacy and rulebook docs state what each call sends.
- **Imported decisions name their origin, count per folder, can be filtered by working directory, and one folder's import can be removed (#1477).** Each imported record and watch comparison carries an `origin` (hashed on a public repository), `plan` and `apply` print per-folder counts with extra folders flagged, `--only-in-repo` or `rulebook.import.require_repo_cwd` keeps only answers whose cwd is inside the repository, and `decision_import.py remove --project-dir DIR [--apply]` deletes that folder's imports (dry run by default; records without an origin are counted, never deleted).
- **The model import classifier charges a cut-off call its real cost and stops at the first budget cut-off (#1471).** The CLI checks `--max-budget-usd` only after a turn, so the default 0.05 cut off every call yet billed about 3 times the charge; a failed call now costs its envelope cost, the first cut-off stops the run with a message naming `rulebook.import.max_budget_usd_per_call`, the drift judge charges known cost on an invalid verdict, and the default is 0.50.
- **A goal cut from a unit while another pass rewrites it no longer carries the old unit commits (#1483).** The cut tip is now read from the new worktree's own HEAD and recorded for every unit goal, with the upkeep opt-in off too, so the goal's first rebase replays only its own commits; when the pick-time pass finds the unit's rebase lock held, the start re-checks the unit tip right after the cut, moves the still-empty goal branch onto it if it moved, and says so on the pick line (no wait; provisional). The busy wording, the lock-timeout comment and `docs/upkeep.md` now describe this.
- **The acceptance record now reaches the goal branch, and landed root copies are cleaned up (#1474).** `work.py commit` copies the root acceptance record into the worktree, `work.py pr` refuses a branch missing it, a confirmed merge removes untracked root plan, research and acceptance files byte-identical to what landed (differing or unlanded ones are reported, never removed), and doctor reports old untracked records and modified registry files.
- **`define.py open` cuts the unit branch from the remote base and records the owner (#1504).** The branch is now cut from `<remote>/<base>` after a fetch (the rule `work.py start` uses) instead of the local base ref, so a checkout whose local base is behind no longer opens the unit on stale code; a base missing on the remote is refused with one line, the output names the commit, and the unit record carries the active login as owner plus one repository entry (branch, owner). If the login cannot be read the owner stays empty and one line says so.
- **`migrate-confirmation` parks a rebase upkeep finding instead of arming it (#1473).** The finding now carries a `<!-- sigma:upkeep-finding -->` body marker, the migration classes it as its own `upkeep_finding` population (the marker, or the older body line) and parks it as `merge_conflict` or `needs_decision`, so it no longer gains `sdlc:goal`.
- **A rate-limited GitHub read no longer turns the doctor's `gh auth`, `gh project scope` and pinned-board rows MISSING (#1485).** `gh auth status` failing now retries once and asks REST before saying "not logged in" (only a REST 401 does), and a bare "unknown owner type" is confirmed over REST before the board is called gone; both read "(cannot verify)" with wait-for-the-reset advice and no `gh auth login` or create-a-board command.
- **Rulebook learning uses one comparison key, and every option declares its meaning (#1495).** Answers, rules, comparisons and drafts now share the route answer, so ruled pairs can reach level 2; each bank option says unpark, keep parked or only recommend; a re-park is asked again and one park counts once; `autonomy.py rekey` and `rule_draft.py show` are new.
- **`migrate-confirmation --apply` no longer reports complete when an armed card stayed off the Ready lane (#1469).** The card move's result was dropped, so a spent GraphQL budget left cards in Backlog under a green run; each such row now carries a note, the summary counts and names them, a board-queue repo exits non-zero, and a migrated park moves its card to Parked (falling back to Blocked).
- **The two automatic blocker writers read explicit edges only (#1467).** The reconcile-tick repair and the board-pass promotion took edges from the broad pattern, so a sentence like "after #N lands" or "needs #N" raised an unrelated issue, wrote a board field and a comment on it, and stripped its legacy confirmation label. They now read only "blocked by", "depends on" and "depends upon" (unpark Q&A text excluded) plus ledger hand-offs; weak-word mentions are reported on stderr and never written.
- **Filing triage holds a plain money amount for compute as spend (#1511).** A body that names a dollar amount near GPU, instance, cluster, credits, compute, pod or run time (in digits or words, either order) parks with the spend class; amounts inside fenced blocks stay a miss, and an empty `triage.spend_phrases` still disables the check.
- **A merge or empty commit's direct-commits ack survives the upkeep replay (#1470).** It has no patch-id, so the ack now also stores a rewrite-stable `rewrite_key` (author, author date, message, parent count), matched after `--rebase-merges` re-creates the commit, and a clean rewrite carries acks forward in both passes.
- **A follow-up is no longer folded into a duplicate that belongs to a different unit (#1505).** The file-time duplicate search keeps such a match as related and names it in the new issue's body; same-unit duplicates still become a comment.
- **An approved rule is shown as the recommendation, and agreement is explained (#1496).** `unpark.py brief` adds `recommendation` and `pair` (only with the rules part open and the option on offer), `resolve` records `rule_id`, `shown` and `accepted`, the autonomy row adds `misses` and `majority_share` with shown and not-shown agreement apart (level 3 judges the not-shown), `rule_draft.py list --why` and `due` and the doctor explain skipped pairs and per-rule acceptance, and the applier needs a rule's own live comparisons at level 3. Closed gates leave output unchanged.
- **Every park declares a kind, and deny-list filings are hard stops (#1498).** Sigma's own park sites pass an explicit kind and `loop.py record parked` without `--qkind` stays undeclared (one stderr line suggests a kind; it never guesses from free text). One resolver, `qkind.resolve`, reads the newest kind line from a Sigma park comment or a later OWNER/MEMBER/COLLABORATOR declaration and ignores the rest; new `unpark.py declare`, `list --undeclared` and `resolve --qkind`. Filing triage declares the first hard-stop kind for deny-word, spend, secret and class matches and writes `sigma-hardstop: <class>` on the park, which the decision record copies into `hardstop_class`.
- **Docs state that a merged goal branch is deleted on the remote (#1512).** The branch-shape section of the branching model now names the delete after `work.py merge`, the guards that refuse it, and that it cannot be turned off.
- The ledger docs now say that changing `ledger.host_alias` or `ledger.salt_host_token` re-roots this machine (one-time; shared aliases unsupported), and doctor warns when `salt_host_token` is true but `discovery.github.repo` is unset (#1528).
- The Rulebook and upkeep enable steps now say to remove a leftover `.sdlc/state/watch.stop` before starting the watcher, and doctor adds a "no leftover watcher stop file" row only when that file exists and no watcher is running; with the file absent doctor output is unchanged (#1510).
- Switching `discovery.blocker_promotion.mode` from `"smart"` to `"always"` no longer lets the smart skip marker swallow the one-time first-run preview, and the doctor row reads "first repair has not run" until the first always tick runs instead of a zero count; always-from-fresh and smart are unchanged (#1526).
- `gh auth` no longer reads "not logged in" when both `gh auth status` attempts and the REST fallback fail on the network (timeout, connection error); the doctor row now says cannot verify, names the network failure and offers no interactive login (#1527).
- `board_migrate.py --apply` no longer raises when a seeded card is deleted before the final snapshot: it prints a failure, asks the operator to run the migration again and exits 1, and cards with null content are counted as `other` so the board breakdown adds up (#1525).
- The per-unit upkeep record is now written even when the base tip cannot be read (the base tip is stored as null), and a `current` pass whose report has no usable tip refreshes the stored unit tip from the checkout; the landed-unit skip is documented as the only writer on its path (#1532).
- The `archive_after_days` template note, the record-ceiling warning and the write-surface gate no longer tell a reader to run an archive verb that does not exist; they say `archive` is a library function nothing calls automatically (#1508).

## 1.0.14 — 2026-10-15 — the Decision Rulebook and upkeep documented, a 12-hour upkeep window, the blocker priority rule, and the fixes from the third validation pass

- **A person's free-text answer stays out of the applier ask file on a public repository (#1429).** The ask file kept the answer verbatim and the autonomy folder is published with the records; with `repo_visibility` public it now stores `recorded privately`, a private repository is unchanged.
- **A raised blocker's board Priority field is written on the block-recording path too (#1431).** The card lookup ran before the board was resolved (`project item-list None`), so the label was raised and the field never; the board is now resolved first (`sync=False`, one card), and a board that cannot be resolved still leaves label and comment.
- **`work.base` written with the remote's name works in the upkeep pass, the job child, the scheduler and landing (#1425).** `origin/main` already meant `main` in `work.py`; the pass now strips the configured remote the same way, through one `feature_rebase.base_of` helper, instead of fetching the missing ref `origin/origin/main`.
- **A refused board back-fill holds off the next ticks (#1426).** The #1402 counter lived on one source object and every watcher tick builds a new one, so it never fired and each tick still spent the full retry ladder on the refused `gh project` call. A refusal is now remembered in `state/backfill-refused.json`; back-fill makes no project call for `project.backfill_pause_minutes` (default 30) or until a project call is answered.
- **The manual upkeep command runs with no goal when none is given (#1427).** `feature_rebase.py upkeep <sdlc_dir> <unit>` passed the placeholder `-` as the goal, so a finding was filed through a bogus issue `#-` (failed park, label and board steps, a 404 and "from goal `-`" in the duplicate comment). It now passes no goal, which takes the existing explicit-unit filing path.
- **The reconcile tick no longer re-reads the same ten closed issues forever (#1428).** Blockers outside the goal set are read newest first, a ref seen closed is remembered for seven days (a small state file, bounded) and costs no read on later passes, so a newer legacy-labelled or low-ranked blocker is reached; the cap of ten reads per pass is unchanged and the rule off is untouched.
- **Published decisions are never committed onto a `feature/` branch, bound or not (#1424).** The unit-branch guard matched only a branch named in the unit record, and `define open` writes the record with empty `repos`, so a decision made on a freshly opened unit's branch was committed there; any `feature/` branch is now skipped with the existing `unit-branch` reason.
- **Upkeep runs on a 12-hour window instead of a per-unit poll (#1387).** Only a COMPLETED sweep closes the window; a sweep that was killed, cut off before its first unit, found busy or failed to spawn leaves an attempt stamp that holds off a re-trigger for `upkeep.retry_minutes` (default 60, a whole number from 1 to 10080) only. New `upkeep.window_hours` (default 12, a whole number from 1 to 8760; a wrong type closes the block loudly). When the window has passed, the first session start on a machine (a detached sweep, never waited for) or the watcher tick starts ONE bounded sweep of every unit behind its base through the existing per-unit engine; a unit already current costs nothing, a second sweep backs off as a refusal, a refused or parked unit does not stop the rest, and units over the total cap are listed as unreached. A closed window is one small file read, with no git or GitHub call. The session-start line and `/sigma-doctor` show the last sweep and the next window (a warning after two windows without a sweep). The `triggers.*` and `auto.*` keys stay readable for one release but no longer schedule. With `upkeep.enabled` false or no machine opt-in nothing changes.
- **A sweep where every unit failed is an attempt (#1418).** It leaves an attempt stamp and the 12-hour window stays open; a sweep with some units refused or parked still closes it.
- **A future-dated upkeep stamp no longer bypasses the retry window (#1419).** A completed-sweep time dated ahead counts as none and is not carried into an attempt stamp, so a recent attempt still holds off `upkeep.retry_minutes`.
- **A unit branch can be declared the integration base (#1389).** `work.integration_base` names a unit branch that is also `work.base`, so upkeep accepts it instead of refusing it as a unit base; undeclared unit bases are still refused.
- **Opening a unit on a fresh clone works (#1397).** When no local branch has the base's name, the unit branch is cut from the remote-tracking ref instead of failing with a missing source ref; a present local base pushes exactly as before.
- **A unit opened by define-open is no longer closed by the next registry sync (#1396).** The closed rule now also requires that the unit's own `feature/<name>` branch is absent from the remote, so a unit whose record holds no branch but whose branch exists stays open and its record is not rewritten.
- **Hard stops no longer refuse the rebase and landing pass on a unit branch whose record exists only on the default branch (#1393).** With hard stops on, the pass declares its own branch instead of being stopped; undeclared force-pushes still stop.
- **The applier builds its board source once per tick (#1392).** Each ask in a tick built its own source, so a board that refused the project read was retried per ask; the tick now builds one and shares it, and a refused build still fails each ask as before. A closed gate is unchanged.
- **Applier stamps each applied ask when its own gesture lands (#1390).** The applied time was the tick's start for every ask, so in a long tick an owner `no` posted soon after the applied comment could fall outside the veto window and be missed; each ask is now stamped from a clock that advances through the tick, and the veto window runs from that moment. A closed gate is unchanged.
- **The applier no longer acts on an issue that is no longer parked (#1395).** Before applying, it reads the issue's labels; if the parked label is gone it closes the ask as answered with a fixed "already unparked" text and applies nothing, and a failed read leaves the ask pending for the next tick. PROVISIONAL: reusing the answered state for this closed ask is a stand-in until the owner ratifies the encoding. A closed gate is unchanged.
- **Publishing recorded decisions now skips a registered unit branch (#1391).** The unit-branch check read a top-level branch key that real unit records do not have, so it never matched and a decision commit could land on a unit branch; it now reads the branch of every repo in the unit record, and one unreadable record no longer hides the rest.
- **A blocker's priority is never below what it blocks (#1406).** One shared rule raises a blocker to the most urgent thing it blocks, through chains, reports a cycle once and reads an unknown priority as lowest; it is on by default (`discovery.blocker_promotion.mode` now defaults to `always`, an explicit `off` is unchanged). A goal awaiting confirmation is never a blocker, a non-goal blocker is read with one bounded read, and an unwritable or unreadable blocker is reported rather than skipped.
- **A blocker is filed at the blocked goal's priority and never keeps the confirmation label (#1408).** Filing a blocker raises its priority to the blocked goal's (never lowers it; an unreadable goal files as before), the blocker sweeps remove a leftover legacy confirmation label with one comment, and `/sigma-doctor` names an open blocker that still carries the label or has no priority. Mode `off` changes nothing.
- **The blocker rank is applied where the blocked and blocking marks are written (#1407).** `GitHubSource.raise_blocker_priority` raises one blocker to the rank of the goal it was just made to block (raise-only, idempotent, one comment, a read failure reported and skipped); the auto-unpark sweep, blocker resolution (including the precheck park path) and hand-off filing call it in the same batch. `discovery.blocker_promotion.mode: off` makes no call at all.
- **The reconcile tick repairs blockers ranked below what they block (#1410).** `GitHubSource.repair_blocker_ranks` reads open goal and blocked-goal issues through REST, finds every blocking edge (explicit phrases plus the ledger) whose blocker ranks below what it blocks, raises it (raise-only, idempotent, one comment), strips a legacy confirmation label from a blocker and removes the blocking mark from a closed blocker or one that blocks nothing; bounded to 10 writes and 200 edges per tick (provisional), the board field write is skipped when GraphQL budget is low, a cross-repository blocker is reported. The first run prints a dry count; the count and last repair time are kept in `.sdlc/state/blocker-repair.meta.json` and doctor shows one row. `discovery.blocker_promotion.mode: off` makes no call and writes no state.
- **The picker orders by the blocking graph (#1409).** Tier first, then a blocking-labelled goal ahead of its tier peers, on both the label and board paths; a blocker no longer jumps a higher tier, since blockers are raised to the tier they block. With `blocking_priority_override` off the order is unchanged.
- **Blocker priority rule follow-ups (#1415).** A blocking cycle now raises every member that transitively blocks something more urgent, whichever member the walk enters through; filing a blocker and recording a block now also strip the legacy confirmation label from the open blocker (an ownership-held filing no longer keeps it). Membership still follows the existing verdict rules. With the mode off nothing changes.
- **The blocker priority rule is documented and proven end to end (#1411).** Scenario tests drive every worked case through the real writers, repair, filing, picker and reconcile tick; the backlog guide, label model and config template now describe the rule as on by default with an explicit `off`, the one-way ratchet and the one-time rollout line.
- **Claim, define open and the merge review read fall back to REST when GraphQL is refused (#1398).** A label swap whose GraphQL id lookup fails now writes through the existing REST label helpers (no retry ladder), `define` open lists labels through REST when `gh label list` fails and names a rate limit instead of the login when that is the cause, and under `require_review: approval` an unreadable review decision no longer parks a PR that carries a `sigma:approve` comment (provisional; no directive still parks). Healthy GraphQL paths are unchanged.
- **A refused owner lookup names the GraphQL rate limit (#1400).** A bare `unknown owner type` from a `gh project` call now says it is usually the GraphQL rate limit (check `gh api rate_limit`, wait for the reset, retry) and keeps the phrase the doctor matches; the rate-limit wording and other errors are unchanged.
- **Back-fill stops after a refused project call (#1402).** The watcher tick skips the board back-fill once a `gh project` call was refused (including the rate-limited "unknown owner type"), even when the REST counter reads plenty, until a project call is answered; `project.backfill_max_refusals` (default 1) sets the threshold.
- **Ten small wiring fixes (#1403).** A park no longer prints a failed-label line when the REST fallback landed it; failed applier asks are named; the comment scan honours its time budget; landing refusals keep the reason; ack --all acks only the listed commits; work.base accepts a remote-prefixed name; the board dry run shows the apply order; a rebased outcome drops conflict text; the reconcile tick limit scales with the watcher interval.
- **Release on a never-claimed goal is a no-op (#1394).** `GitHubSource.release` now returns False and writes nothing (no label call, no comment, no board move) when the state read succeeded and the issue does not carry the in-progress label; a failed read still falls through to the old release behaviour.
- **`ack --all` acks only what the filed issue listed (#1412).** The listed shas are now written only when the direct-commits issue is actually filed, so a commit landing after the filing is not swept in by a later pass; when every listed sha is gone, `ack --all` says so and writes nothing.
- **Wording after the REST fallbacks (#1413).** The release no-op message now says the goal may never have been claimed, and the review gate docstring and comment describe the unreadable-decision case with an approve directive. The duplicate #1398 line is removed.
- **A goal whose open blocker the board mirror cannot see is held at pick (#1420).** A declared prerequisite missing from the mirror (other owner, no goal label, aged out) is now read live, once per pick; open holds the goal, closed releases it, and an unreadable one still fails open. The precheck reports such a ref as `blocker_unresolved:<n>` instead of skipping it.
- **The pick-time dependency hold docstring describes the live blocker read (#1421).** It no longer says an unknown prerequisite is always claimed: a ref the mirror lacks is read live first, and only an unreadable one is claimed.
- **The precheck no longer reports a closed blocker as unresolved (#1422).** A declared prerequisite the board mirror does not carry is read live when a transport is supplied; a closed one is dropped from `blocker_unresolved`, while an open or unreadable one is still reported.
- **A project board no longer turns a gh login blip into a login instruction (#1399).** When the session-start check cannot confirm the login and the board scope row fails with it, it now retries once and shows the short could-not-confirm step instead of advising a fresh login; scope alone, or any other failing row, behaves as before.
- **Doctor reads repository visibility through a real owner/name (#1401).** The public-records check now uses `discovery.github.repo`, else the slug parsed from the origin remote (host aliases included), instead of a placeholder `gh` could not expand; the old call remains the last fallback.

## 1.0.13 — 2026-10-14 — upkeep and Rulebook hardening from the two stress-test passes: backups, applier, landing, board back-fill, session start

- **Level-4 spot check is a counter, not a hash sample (#1337).** With the applier on and a silent-allowed kind at level 4, every `spot_check_one_in`-th silent-eligible apply per kind and area now comments (a count kept in the autonomy folder, advanced only by applies that landed, never by a dry run); before, a hash of the ask id decided, so a run of silent applies could go unobserved for long. A closed gate is unchanged.
- **A wrong-typed Rulebook value now closes the hard-stop net too (#1345).** `hard_stop_guard.enabled` follows the Rulebook reader's whole-block close, so a mistyped `enabled` on any part no longer leaves the net on; a force push to a registered unit branch was already carved out and is now pinned by tests, and `docs/configuration.md` gains rollout notes on the per-run spend ceiling and `require_review: "approval"` without GraphQL.
- **Public records keep free text out of issue text (#1342).** With `rulebook.records` on and `repo_visibility` public, the unpark answer block records each answer as `recorded privately` (keys and question text stay), the keep-parked marker drops its reason, and the applier tick comment omits the rule option; the doctor rulebook row warns when records are on in a public repository. A closed gate or private visibility is byte-identical to before.
- **Four loop wordings and plumbing fixes (#1346).** The engine-route landing question no longer says verification passed before anything ran (the closed path is unchanged), the managed-block regeneration message no longer asserts an edit, `record-subagent-review` writes a missing resolution file inside the state dir from the resolver (never overwriting one), and `work.py pr --no-tests` with no reason prints usage and exits 2.
- **Imported past decisions agree on a normalised shape, not on free-text labels (#1307).** `decision_import.py` replay compares resume-or-keep, accepted-recommended and option role when a decision has options, falling back to the exact choice otherwise, so a pair can reach level 2; stored imported records gain an enumerated `shape`, and a closed rulebook gate is unchanged.
- **A classifier timeout in `decision_import.py` is no longer stored as unknown (#1310).** A row the model classifier gave no answer for is skipped, so a re-run retries it, and `apply` reports the count (`timed_out`); the per-call limit is `rulebook.import.timeout_s` (default 60, longer allowed), and a timeout now kills the whole process group, not only the direct child. The closed gate is unchanged.
- **Doctor ledger rows say join, not create, when the remote ledger branch is already known (#1318).** Local tracking-ref probe, no network; when it cannot tell, the wording is unchanged.
- **Landing a cross-repository unit is refused before the upkeep pass, any push or any PR (#1339).** `feature_land` now asks the sibling guard up front and, when the other half cannot be measured as landed, refuses with `sibling` and says to land the other half first or each half by hand; the check inside the back half stays, a supplied landed measurement passes as before, and a closed upkeep gate changes nothing.
- **A person's `no` inside the applier window is honoured (#1332).** An owner's exact `no` on a pending ask now cancels it before the applier acts, and a veto `no` is judged by the comment's own time, so a tick that runs late (up to `stale_after_intervals` watch intervals past the veto period) still records it; a `no` made after the period is ignored.
- **A drift-judge timeout is no longer read as a verdict (#1336).** A call that returns no valid kind (timeout, killed) now yields `not_judged` (`call_failed`), is charged the per-call budget against the daily ceiling, and is not stored, so the next park judges again; when the ceiling is reached the doctor rulebook row says `drift judge paused: daily ceiling reached at HH:MM`. Off by default; no change with the drift gate closed.
- **A failed merge call no longer blocks a unit's next landing (#1333).** `land` now settles an earlier landing record through the read-back and refuses only while one is still pending or unconfirmed; a refused or merged-with-warning record passes, stale records are pruned, and the doctor row names the real outcome and the exact `land .sdlc feature/<unit>` gesture and ignores settled records. A closed upkeep gate changes nothing.
- **`decision_import.py` keeps the kind of comment-sourced decisions and one resume answer (#1309).** An unpark answer now takes the kind from the issue's `sigma-qkind` line instead of `unknown`, and `start it again now` is stored as `start it again`; with `rulebook.import.comments` off nothing changes.
- **`decision_import.py` now reads issue comments from the command line (#1308).** With `rulebook.import.comments` on, scan, plan and apply list the goal-labelled issues and pass them to the scan; with it off nothing is fetched.
- **The autonomy readout and the question-list learning line use the category thresholds in force (#1317).** When `.sdlc/categories.json` has a category covering a pair, "level N needs X answers" and "of X answers" now show that category's numbers instead of the global ones; with no categories file every line is unchanged.
- **Landing a unit no longer hands the unit name to upkeep as a goal (#1340).** `feature_land` now passes no goal to the rebase pass, and the pass reports and files a finding with no goal instead of reading `issues/<unit>` or failing on `int()`; with the upkeep gate closed nothing changes.
- **The unpark skill names the rule approve step (#1326).** One sentence now says `rule_draft.py draft` then `rule_draft.py approve <state-folder> <rule id>`, so an agent can find the approval verb.
- **Upkeep shows why a unit-branch base is refused and also refuses remote-qualified spellings (#1327).** The scheduler's drift note and the job record now say "base is a unit branch" instead of reading like an empty base, and `origin/feature/x` or `refs/heads/feature/x` as `work.base` is refused like `feature/x`; default-branch bases are unchanged.
- **`define.py open` no longer commits the unit record on a feature branch (#1325).** When a unit branch is checked out, or the branch cannot be read, the record is still written but left uncommitted and the one-line note names the exact `git add` and `git commit` commands; any other branch commits as before.
- **`/sigma-doctor` warns when a running watcher started from an older build than the installed plugin (#1315).** The watcher now records its plugin version in `state/watch.build` at startup (removed with its pid on exit; the pid and heartbeat formats are unchanged); a live watcher with an older or missing build gets a row naming both builds. After updating the plugin, stop running watchers (`touch .sdlc/state/watch.stop`); the next trigger restarts them on the new build.
- **Upkeep refuses a unit branch as `work.base` (#1311).** The scheduler offers no unit, the older pass ends `no-base`, and the unit pass is skipped, with the reason "base is a unit branch; upkeep needs the default branch"; default-branch bases and a closed gate are unchanged.
- **The upkeep job's unit push keeps a backup and stops after a refusal (#1300).** The rewritten unit now goes through the atomic backup push, so the replaced tip is kept under `refs/sigma/backup/`; and when the older pass reports direct-commits or any other failure outcome, the unit pass is skipped (`unit_pass` reads `skipped`) while the job record keeps the older pass's real outcome. A closed gate changes nothing.
- **`rule_draft.py approve` turns a proposed rule into an approved one (#1306).** An owner runs `approve <sdlc_dir> <rule_id>`; it refuses with one line for an unknown id, an already approved rule, a non-owner, an unresolved login or a closed gate, and stores no login.
- **A failed board card move no longer fails an applied unpark or veto re-park (#1302).** The label swap is the gating step; once it lands the ask is marked applied and the record and comment are written once, with `board_failed` kept on the ask so the failure stays visible.
- **Human decisions and the rulebook file are published by a local commit (#1313).** With `records.publish` on, a person-run unpark or rule approval commits (never pushes) the records folder, the autonomy folder and the rulebook file, and skips goal worktrees, unit branches and a detached HEAD.
- **The applier carries out the rule's option (#1301).** A rule whose option reads as leaving the issue parked now leaves labels and the board card alone and still writes the record and the comment; other options unpark as before.
- **`/sigma-doctor` warns when the configured repo or project owner differs from origin (#1314).** A `discovery.github.repo` or `project.owner` that names another repo than the origin remote gets a row naming both; a match, an unset value or an unreadable origin adds nothing.
- **A person's no after an applied ask reaches the veto through the real verbs (#1189).** Keep-parked and demote on an issue whose ask was applied inside its window record the veto; a failure never blocks the gesture.

- **A vetoed applied ask moves the board card back to Parked (#1201).** On a board-active repo the veto re-park now moves the card as well as the labels.
- **A follow-up matching only a mid-score closed issue is now filed (#1217).** Closed matches fold a follow-up away only at `dedup.closed_duplicate_threshold` (default 0.8); weaker ones are reported as related. Open-issue folding is unchanged.
- **`define.py open` commits the unit record; doctor flags records other machines cannot see (#1312).** Open writes the unit's record when it has none, then commits just that path on the current branch (never a push); if it cannot write or commit, it prints the exact command. A new doctor row warns on an untracked record or a remote `feature/*` branch with no record, and appears only where `.sdlc/features/` exists.
- **A park whose label write fails no longer exits 0 and leaves the issue pickable (#1303).** `loop.py record <N> parked` now falls back to REST label writes when the GraphQL swap fails, and exits non-zero with one clear message if the label still cannot be applied; other transitions are unchanged.
- **Rebase-upkeep findings are no longer armed as goals (#1331).** The parked-conflict and direct-commit issues now file as proposals that need confirmation even when filing triage is on (new default-off `upkeep_finding` keyword on `create_tracked_issue`), the direct-commit issue is closed by a later pass that finds no unacknowledged direct commits, and its body no longer cites a tracker issue number.
- **The unit pass no longer runs after an upkeep engine that refused or did not look (#1330).** `run_engine` now hands over to the unit pass only after `current` or `no-branch`; `disabled`, `busy`, `remote-unreadable`, `no-base`, `no-unit`, `not-adopted` and every failure word report `unit_pass: skipped`, so a unit is no longer force-pushed lease-only with no backup behind a refusal.
- **Unpark records a decision only for a gesture that landed (#1304).** A failed label write no longer writes the decision record, and `keep-parked` or `unpark` on an issue that is not parked is refused with nothing recorded.
- **A verb about one issue no longer back-fills the whole board (#1305).** It cards only its own issue; the watcher tick back-fills up to `project.backfill_cap` (default 20) cards per tick and skips when GraphQL remaining is under `project.backfill_min_graphql` (default 1000).
- **`loop.py verify` refuses before running when `verify.enforce` and `work.enabled` are on and the goal has no acceptance record (#1338).** It exits 4 and names `acceptance.py record`, the same gate `work.py pr` applies, so recording the acceptance after verifying no longer invalidates the evidence and forces a re-run; with enforce off nothing changes.
- **Session start is bounded, cheap, and honest about a failed gh login check (#1334).** The SessionStart hook now has a 20 s timeout; its wizard check no longer runs the ~30 issue-list hygiene scans (those stay in `/sigma-doctor`); a failed `gh auth` check is retried once, cached for 2 minutes, and reported as "could not confirm the gh login" instead of "run gh auth login". Measured with a stubbed runner on a github-mode config: 33 gh/git calls before, 4 after (not measured against a live large repo).
- **Pick-time upkeep now honours `upkeep.units.include` / `exclude` (#1335).** An excluded unit is no longer fast-forwarded (or given a backup ref) when a goal in it is picked; defaults still admit every unit.
- **Doctor flags a config with no `gates.phase_record` key (#1343).** An absent key means the gate is off, so a repo adopted before the gate merges without phase records; the new "phase-record gate configured" row fails until the key is set (any value, including an explicit off, passes) and names the config line to add.
- **Five small upkeep fixes (#1344).** Docs state that outside merges wait for the next watcher tick; the job run directly on Windows refuses with a non-zero exit; a lease refusal in the unit push is recorded as `lease-refused`, not `failed`; `conflicts.resolve: agent` is documented and shown by the doctor as not available yet; a pure fast-forward push keeps the lease but writes no backup ref.
- **Landing a unit branch warns when its tree has upkeep off but the base has it on (#1341).** `verify_merge.py land` reads the remote base's `.sdlc/config.json` read-only and prints one stderr warning naming the disagreement; the route is unchanged, an unreadable base config is silent, and with the gate on in the tree or off in both nothing changes.
- **Each unpark answer takes its own park's kind (#1354).** The comments import now stamps an answer with the nearest preceding `sigma-qkind` line instead of the issue's last one (an answer with none before it keeps the old last-line fallback), and the model classifier keeps a kind the comment declared instead of overwriting it; with `rulebook.import.comments` closed nothing changes.
- **The past-decision comment import also reads parked issues, and a lister failure is reported (#1355).** With `rulebook.import.comments` on, the issue lister adds a second list for the configured parked label (unpark answers live on parked issues); a lister failure prints one line to stderr, stdout unchanged, and gate closed is unchanged.
- **The doctor's upkeep readiness row no longer claims the machine lacks the opt-in (#1316).** The row reads the variable from the doctor's own shell and the watcher records no environment, so a missing variable now reads as a check of this shell only, not as a statement about the watcher.
- **A board migration puts Ready before Parked, a rate limit is named as one, and doctor shows progress (#1319).** `board_migrate.py` now inserts the Ready lane ahead of a Parked lane (appended when there is none); a rate-limited `gh project` call fails with one rate-limit message instead of "unknown owner type"; `doctor.py check` prints one stderr line per slow check group only on a tty or with `--progress`, so captured output is unchanged. Provisional; park and tick progress lines are a follow-up.
- **The classifier timeout kill no longer hangs on the pipe read or ignores an interrupt (#1353).** After the group kill the read of the child's output now has its own 5-second bound and gives up on the partial output, and an interrupt during the call kills the child's process group before re-raising. The pidfile test polls for the file instead of failing on a slow machine.
- **Doctor reads the real repository visibility for the public-records warning (#1363).** With records on, `/sigma-doctor features` makes one REST read of the repository's private flag and warns when it is public whatever `repo_visibility` says; without gh or on a failed read it uses the configured value and says so. The session wizard makes no extra read.
- **The level-4 spot-check slot is decided per action at apply time (#1361).** The applier used to plan comment-versus-silent for the whole batch as if every apply landed, so after a mid-batch failure with `spot_check_one_in` 2 several silent applies could run in a row; each action now reads the landed count just before it applies, and a failed apply no longer shifts the later slots. A dry run still shows the planned slots and a closed gate is unchanged.

## 1.0.12 — 2026-10-13 — rulebook categories file, cold-start visibility, past-decision import, upkeep trigger and session report, drift judge in shadow, hard-stop net, and the confirmation-queue migration

- **The upkeep scheduler's drift measurement works with its default git runner (#1258).** The scheduler handed the drift module a runner that prepended `git` to arguments that already began with `git`, so every real measurement failed as `git-failed` and the watch tick, session-start report and merge trigger never found a due unit; one adapter now reconciles the two conventions. The pick-time pass is unchanged.
- **The model classifier no longer caches an error or timeout as `unknown` (#1249).** A call that raises or returns nothing is neither cached nor stored, so the next `apply` retries that candidate; an answer outside the closed lists is still cached as `unknown`, and a failed call still counts the per-call ceiling.
- **`decision_import.py` can classify past decisions with a small model, opt-in (#1243).** `decision_rubric.import.classifier` is `"table"` (default, unchanged) or `"model"`; with `"model"` and the records gate open, `apply` sends only the clipped question and option labels, accepts only a listed kind and area (else `unknown`), caches by fingerprint so a second run calls nothing, and stops at a per-call and per-run dollar ceiling (PROVISIONAL, reported). `plan` sends nothing.
- **`decision_import.py --project-dir` takes a dash-leading folder name in two words (#1244).** `--project-dir -srv-demo-work-repo` now works for `scan`, `plan` and `apply`, which build one shared option set; a real option after the flag is still not swallowed.
- **The guard's park now logs the original action text (#1240).** Where the guard has the action text (a verdict from `guard()`), its `permission_use` entry carries that exact text instead of the verdict reason, so a refused-then-parked action no longer blocks `record done`; a park with no action text (the issue-write chokepoint) keeps the reason text. A closed gate changes nothing.
- **`promote.py migrate-confirmation` no longer reports a correct run as FAILED when the label list read lags (#1268).** Each of the run's own issues the verify list still shows as labelled is read directly by number, and counts as remaining only if that read still shows the retired label; one extra read per apparently remaining issue, no extra writes. PROVISIONAL: issues outside the slice are listed as read, not re-read.
- **Imported records of kind `unknown` no longer feed rule drafts (#1239).** `rule_draft` skips records marked `how: imported` whose kind is `unknown` when collecting evidence, so many agreeing keyword-table misses give no draft and no list row; live `unknown` records and imported records of a known kind behave as before, and a closed gate changes nothing.
- **Wiring follow-ups from review notes (#1238).** `promote.py migrate-confirmation --unit` matches case-insensitively; an empty `--unit` or a `--unit`/`--only` slice that matches no issue exits non-zero with one clear line; `--limit` counts only open issues. A transient drift-judge failure (call failed, lock or spend file unusable, ceiling reached) is no longer stored as a final verdict, so the next park judges again, and the drift store write takes the decision store's file lock. The `decision_import.py` scan checks its deadline after a set number of bytes as well as lines (`CHECK_BYTES`, PROVISIONAL 8 MB).
- **`decision_import.py plan` and `apply` turn past decisions into records (#1226).** `plan` prints per kind and area what would be written, how many are unknown and the level the evidence alone reaches (capped at 2); `apply` writes records marked `how: imported` (source fingerprint, original time) through the real store plus replayed watch comparisons, idempotently, and writes nothing while the records part is closed. Imported evidence counts toward levels 1 and 2 and `rule_draft` (a draft is still PROPOSED), never above level 2; the doctor and cold-start lines show `N imported`; `sigma init` mentions the import as an optional, never-run task when records are enabled. PROVISIONAL, owner to ratify: kinds come from a fixed keyword table in code, not a model, so the classifier opt-in, budget ceilings and cache of the issue text are not built; public visibility writes no comparisons.
- **`loop.py log` takes two new kinds, `action` and `permission_use`, each with a required `--action` text (#1228).** The record-done hard-stop net had no entry carrying text to read; now an `action` entry that classifies to a hard-stop class refuses `record done` (exit 4) until a `permission_use` or park entry carries the same text, and the guard's own park writes one `permission_use` entry. A closed `decision_rubric.hard_stops.enabled` gate changes nothing. PROVISIONAL: entries exist only with `action_log.enabled` true; with it off the net reads nothing.
- **The drift judge now runs in shadow mode when a question is parked with a declared kind (#1229, story #988).** With `decision_rubric.drift.enabled` true it reads the reference documents named in `decision_rubric.drift.documents` (repository-relative, escapes and unreadable paths reported as unreachable, text clipped), judges once per issue and park through the existing call path and ceilings, and stores the verdict (conflict with quote and document, consistent, or not judged with a typed reason) in the state folder. It never parks, blocks or changes a label; a hard-stop or undeclared kind is not judged; a closed gate changes nothing. PROVISIONAL, owner to ratify: the verdict lives in a state file, not a comment.
- **`promote.py migrate-confirmation` is safe to run over a whole board in slices (#1227).** New `--unit NAME`, `--only N,N` and `--limit K` filters; the dry run prints each issue's destination, population and reason; issue writes are paced (`ai_filed.migration.max_writes_per_minute`, default 30) and a rate-limit answer pauses and resumes; an apply re-reads the labelled set and fails if an open issue in the slice still carries the retired label; an already-parked issue stays parked. The doctor row now counts the leftovers and names the verb. PROVISIONAL: pacing counts a swap, a comment and a card move as one write each.
- **`decision_import.py scan` now reads long transcripts: streaming, pre-filtered, time-budgeted, with `--project-dir` (#1237).** The per-file cap defaults to 500000000 bytes and the real bound is a total `time_budget_s` (default 60) under `decision_rubric.import`; a file the budget cuts short is reported as partially read with its size and the line it reached, lines are tested by substring before any JSON is parsed, the report totals bytes read, and a repeatable `--project-dir` scans extra project folders (an unknown one is reported). PROVISIONAL, owner to ratify: the 500 MB ceiling and the 60 s budget.
- **`decision_import.py scan` reports past decisions for a later import (#1223).** Read-only: pairs a Claude Code `AskUserQuestion` call with its answer from transcript files (no other tool result is read) and, when `decision_rubric.import.comments` is true, reads `sigma:unpark-qa` answers and decision-record lines from issue comments. Stable ids, reversals marked `superseded`, malformed input skipped and counted, file-size and candidate caps from `decision_rubric.import` with a plain refusal. Writes nothing; no gate involved.
- **Merge now triggers one upkeep due-check on the machine that merged (#1225).** After `work.py merge` lands a PR, and only with `upkeep.enabled` true, it runs `feature_upkeep_sched.py decision` once through `run_with_timeout.py`; a unit that is due starts the existing upkeep job under the same cooldown, claim and lock. A closed gate makes no call and no output; a failure or timeout is logged once and never changes the merge result. The doctor shows `upkeep last start` (trigger, tick or pick). PROVISIONAL, owner to ratify: no pick path calls the scheduler today, so `pick` is reserved; a trigger pass does not rewrite the tick status file.
- **The exported tree's skip-pin test no longer fails on the export's own explicit skips (#1203, #1220).** In the exported tree `tests/test_no_skip_hooks.py` failed deterministically: the pin walked the whole definition of each guard test, so the `mark.skip(...)` CALL of the exact decorator the export transform writes into five named tests counted as a skip call in the body. The pin now judges decorators and bodies separately, matches the transform's decorator by EXACT text (reason included), and a new test runs the pin's own check on the real transform's output for each of the five tests (green) and on variations (a different reason, an extra marker, a skip call or early return in the body, a `pytestmark`: each red). Not covered, and now stated: the owner's pattern-file scan (`leak_refs.py --patterns`) does not join a name wrapped over a line break; only the derived source-name scan does (two wrapped forms passed the pattern-file scan in the end-to-end verification). Measured: exported tree red before (1 failed), green after; the full exported suite is re-run separately by the verifier.
- **PR `test` job timeout 45 -> 60 minutes (CI).** The macOS `test` job took 29-35 minutes on earlier PR runs and was cancelled at the 45-minute cap on #1212's PR run (annotation: "exceeded the maximum execution time of 45m0s"; started 06:52 UTC, cancelled 07:37 UTC), a docs-only change, so the margin was gone. The owner chose 60 on 2026-10-12; the new figure is a margin, not a measurement. Trimming the PR subset (a parallel job for the slowest files) is the follow-up, not done here. The `full` job's 90-minute cap is unchanged.
- **Measured results, published (docs only).** `docs/launch/evidence/measured-results.md` gathers the
  maintainers' measurements (live-drill cost, validation sessions, reviews, mutation, flake census, gates,
  coverage, drills, nightly CI, export rehearsal) with each figure's source and date, and says "not measured"
  where it was not. It makes no comparative claim. The README links it and gains a "Known limits" list:
  unattended use runs on your host account, and budgets are per clone, so supervisor relaunches each start with
  a fresh budget.
- **Local verification evidence for the public export at `de188d1fb5dd`.** Added
  `docs/launch/evidence/export-verify-de188d1fb5dd.md`: two identical VERIFIED builds (1235 files), the
  plain whole-suite pytest run on the exported tree on macOS (1 failed, 16870 passed, 30 skipped), and the
  planted-fake controls. It finds one failing guard test in the export and a line-wrap gap in the private
  pattern scan; the failing guard test was fixed in #1236 and a second section records the re-run on
  `ba7a420a` (16682 passed, 0 failed, with the `test` job's own steps). The pattern-scan gap is not fixed here.
  Local runs only, not GitHub CI.

- **The ledger retries a failed push on the next tick, not on the next entry (#1210).**
  - **What was wrong.** When a push failed, `sync.py publish` kept the commit locally. Every later tick then
    reported `nothing to publish` until some new entry was staged, so the "will retry next tick" it had
    printed was false.
  - **What publish does now.** For an actor that owns an entries file, it pushes whenever the ledger
    branch is ahead of its remote-tracking ref. It also pushes when that ref is absent on a configured
    remote name, which happens when the first push after a bootstrap failed.
  - **What has not changed.**
    - A caught-up clone still makes no push or fetch.
    - A clone with no remote configured, or with a path or URL where a remote name belongs, keeps today's
      behaviour: it pushes only alongside a new commit, because no tracking ref can ever exist there.
  - **The cost.** While a commit stays stranded, every idle tick now does work it previously skipped while
    falsely reporting `nothing to publish`:
    - against a server that rejects every push: 5 pushes, 4 fetches and 4 rebases (the bound
      `PUSH_ATTEMPTS` already set for ticks with a new entry);
    - against an unreachable remote: 1 push attempt and 1 fetch attempt;
    - against a remote branch that was deleted and recreated with unrelated history: 1 push and 1 fetch,
      and the tick now says `publish refused: … shares no history`.
  - **Other fixes in this change.**
    - A failing `git add` or `git diff --cached` (a held `index.lock`, say) now returns `publish deferred: …`
      instead of raising, as the commit already did (#2449).
    - Two existing hints are now true: `/sigma-doctor`'s "`sync.py publish .sdlc` publishes now", and a
      hand-typed write's "`sync.py publish .sdlc` will retry it".

## 1.0.11 — 2026-10-12 — an owner's "no" reply vetoes an auto-applied answer, copyright holder, and a Python 3.10 diagnose fix

- **The public export's own suite and gates pass on the exported tree (#1203).** The default export left out `.sdlc/` but shipped tests and inventories that read it: 8 tests failed on every platform, `write_surface.py check` and `exposure_scan.py tracked` exited 1, so a fresh public repository's CI would have been red on day one. The builder now rewrites a few exported files itself (`export_transforms`, listed in the report under `export.transforms`): stale rows leave the shipped write-surface inventory and exposure allowlist, and five tests carry an explicit skip in the exported copy only. The source holds no switch (a first design with a marker file was forgeable and was dropped): the skip set is pinned in `tests/test_export_transforms.py`, and a hand-written marker changes nothing in the private tree. Measured and not measured: see the PR body.
- **Copyright holder is now "Agrim Intelligence Private Limited" everywhere it is stated.** `LICENSE`, `NOTICE`, and the `author` / `owner` of `.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json` (were an individual's name). `docs/launch/evidence/legal.md` records, as owner decisions made without counsel on 2026-10-12, the entity name and that there are no obligations to predecessor users; the name cells stay OPEN (owner chose to hold the name until the German register entry is looked at). No version bump. Not legal advice; nothing measured beyond the tests.
- **The documented `invocation.py diagnose .sdlc <id>` gesture no longer says `refused` on Python 3.10 and 3.11.** `run_adapter` built the adapter's private run directory from the sdlc path as given, so a relative `.sdlc` gave a relative executable path, which Python 3.10/3.11 resolve against the child's `cwd` (the run directory) and not the caller's, so the spawn failed `FileNotFoundError`; 3.12 and later resolve it from the caller. The path is now absolute. Cause found by reproducing in `python:3.10` and `python:3.11`; `tests/test_invocation.py::test_the_documented_install_and_diagnose_gesture_works_as_written` was red there before and is green after. The same code path serves `authorize` with a relative sdlc dir.
- **The public export no longer names the private source repository, and a build is REJECTED if it does (#1204).** The rehearsal found the source's own `OWNER/NAME` in 13 exported files that no scan flagged: the patterns file never held that name. `tools/build_public_tree.py` now derives the names (`--repo` and every remote's GitHub URL) and adds the builder rule `source-slug` over every exported file and path. Closed: the name in any file type or path, in any case; the bare repo name when it is 8+ characters with a `-`, `_`, `.` or digit; any non-alphanumeric neighbour (`x-NAME`, `NAME_y`, `a.OWNER/NAME`); text is read after NFKC with zero-width, soft-hyphen and bidi characters dropped and `\/`, `%2F`, `&#47;`, `&#x2F;`, `&sol;`, `\x2f`, `\u002f` read as `/`; a line break between two adjacent lines is dropped, next to the slash or inside the name; a remote of another owner than `public_repo`'s is refused `source-slug-owner-mismatch` unless `--repo` names the source; a build with no derivable name is refused `source-slug-unknown`; the output belt redacts the name; a report directory inside `OUT`/`OUT.rejected` is refused `report-dir-inside-out`; a build that derived the name from a remote alone prints a WARNING (a real export always passes `--repo`, now in the documented gesture). A sibling or team handle that is legitimate is dispositioned by exact reviewed line (4 shipped files today: the maintainers team handle and three evidence files naming throwaway drill repositories); a path hit has no line and cannot be. The 13 files were fixed in the source (examples say `OWNER/NAME`; fixtures use a made-up name); `docs/launch/evidence/330-control.md` and `flake-*.json` are REDACTED EVIDENCE (a pasted assertion output and a run URL that no longer resolves). Not covered: base64, hex or double-encoded text, look-alike letters from other scripts, a name spread over three or more lines, a short plain bare repo name, a fork under the same owner when `--repo` is left out, a `--sdlc include` tree (its `.sdlc` records name the source and the build is REJECTED until dispositioned). Measured: the new tests are red on the old builder (22 of 27 cases at the previous head), mutation of the join is red, the builder on the fixed tree is VERIFIED with 0 hits. Also pinned: no conftest hook can skip by rule and no skip/xfail marker may sit on the guard tests (`tests/test_no_skip_hooks.py`; ordinary skips are not pinned). Not measured: a real go-public build with `pr-merged` review (every export built so far used `--review-level clean`).
- **Public-snapshot rehearsal evidence for f92a7528a26b (#397, #473, part of #471).** `docs/launch/evidence/rehearsal-f92a7528a26b.md` records a local-only rehearsal: two builds give the identical tree and export commit, all scans 0, a planted fake reference is REJECTED, the export pushed as one orphan commit to a private throwaway, the install control GREEN. It also records that the default export's own suite is red on all five Docker legs and on macOS (#1203) and that the export names the private source slug in 13 files (#1204). GitHub CI legs: not run, spend decision pending.

- **An owner's `no` comment now vetoes an applied answer (#1200, story #988).** The applier tick reads the comments of each applied ask inside its window (`read_vetoes`); a comment newer than the apply, from an `autonomy.owners` login, that is `no` (trimmed, any case) calls `applier.answer`, and the veto action now also parks the issue again with a comment, once. Reads nothing while the applier gate is closed or in a dry run. PROVISIONAL, owner to ratify: the veto period is the ask's own window. Cost: up to 3 requests per applied ask per tick, bounded by the window and the daily cap.
- **#300 live run with the marketplace-installed plugin: demo goal and a filed goal both `done` in one `/sigma-loop` session.** Third dated subsection of `docs/launch/evidence/live-onboarding-2026-10-12.md` and `docs/onboarding-control.md`. The owner's normal profile and auth, no `--plugin-dir`; the session's init event reported plugin `sigmaloop` 1.0.9 (the installed copy, not main at 1.0.10). Measured: init 25 s ($0.148), loop 240 s ($1.873 host-reported list-price estimate), 14 captured `phase_report.py end` lines (sum $0.76), two `record done` refusals recovered by the model (#1206, #1199). The second goal was hand-written. Not measured: the marketplace install from empty in a live session, 1.0.10, Linux, Codex, Cursor, outside people. Evidence only, no product change.

- **Legal fact sheet records owner decisions made without counsel (#343, D13).** On 2026-10-12 the owner decided to go public
  without counsel; `docs/launch/evidence/legal.md` now reads `OWNER DECISION (no counsel consulted)` with the accepted risk where
  the owner's statements decide a cell, and `OPEN:` where they do not (legal entity name for the copyright line, the public name after a first-pass register search that found a live word mark in Germany, Codex and Cursor catalogue terms, vendor brand guidelines). `NOTICE` is now a plain third-party-notices file,
  `README.md` carries a non-affiliation paragraph, and `CONTRIBUTING.md` says a DCO sign-off will be required when contributions
  open. Not legal advice.
- **The commit gate stops refusing non-literal `credential-assignment` values (#961).** `work.py commit`
  refused any 4+ character run after a credential-named key, so a call, an env read, a type annotation
  and a boolean parked green goals at their last step. A gate-only filter (`scrub.commit_secret_findings`)
  now passes a whole boolean or null word and Sigma's own redaction markers in every file, and an
  expression or (after `:`) a closed-set type name only in a code file (`scrub.COMMIT_CODE_SUFFIXES`,
  case-sensitive). A quoted value, a bare identifier or number as the whole value, an assigning `=`
  later on the line that starts a quoted literal, any secret-like token after the separator, and a key
  line whose statement continues onto the next line (an opener or a quoted literal left open, or a
  trailing `\`, `=`, `??`, `||`, `&&`, `?:`, `+`, `or`, `and` and the like, so a formatter's wrapped
  call keeps the old refusal) stay refused; only the first word is judged as the value, so a number can
  still pass as a code file's annotated default. Measured, of the lines this filter would otherwise
  pass, the continuation check refuses 0 of 30 in this repository, 2 of 91 in the Python standard
  library and 23 of 1,442 in a `site-packages` tree, each refused before #961 too. A quoted literal is
  reported once, not twice. The rule table, `scrub()`, the publish leak gate and the exposure
  scanner are unchanged. New `work.allow_secret_content`: an OPERATOR ruling that clears only
  `credential-assignment`, by exact line hash (`work.py line-hash <file> <line>` prints it without
  showing the line) or by exact path (wide: it clears future literals in that file too); a reason is
  required and a malformed entry is ignored and counted. The refusal tells the agent to remove the
  literal or park, names the allowlist as the operator's, and no longer offers a hand commit.
  Residual misses, tracked by #978 and listed in the threat model: a quoted literal with no
  secret-like token that no assigning `=` starts passes at any length anywhere later on the line once
  the first word is a code file's expression or type name (a call argument, a getenv default, a
  fallback after `||`, `??` or `or`, a `+` concatenation, a ternary branch, a block default) and, in
  any file, a boolean or null word or a redaction marker (the check judges tokens, so the 24-character
  bound holds only for an unbroken letter/digit run; measured, 2,000 draws per shape: passphrases joined
  by spaces or hyphens passed 100%, no-digit values with symbols 99.8%); so do a number or identifier
  as a code file's annotated default, and a literal on the next line under a key line that looks
  complete (a leading `?:`, `or` or `.` on that next line, a key line ending in `.`, or a YAML
  continuation: one line cannot show it, and the old gate refused such a key line only because it
  refused every value).

## 1.0.10 — 2026-10-12 — rubric wiring, upkeep deletion guard fix, applier asks
- **Live onboarding drills recorded (#300, #301).** `docs/launch/evidence/live-onboarding-2026-10-12.md` and a dated section of `docs/onboarding-control.md`: one headless live-model run on Claude Code in local-goals mode and one in github mode against a throwaway private repository, with host-reported tokens and cost, all 20 `phase_report.py end` lines and every refusal verbatim. Evidence only, no product change. Measured: filed goal `done` locally in 286 s ($2.018), github goal PR merged and reconciled (440 s loop, $1.480, merge to reconcile 12 s); the demo goal FAILED (#1196) and the github goal needed three refusals and `--no-tests` (#1197). Not measured: Linux, Codex, Cursor, marketplace install in a live session, outside people.
- **Live onboarding drills recorded (#300, #301).** `docs/launch/evidence/live-onboarding-2026-10-12.md` and a dated section of `docs/onboarding-control.md`: one headless live-model run on Claude Code in local-goals mode and one in github mode against a throwaway private repository, with host-reported tokens and cost, all 20 `phase_report.py end` lines and every refusal verbatim. Evidence only, no product change. Measured: filed goal `done` locally in 286 s ($2.018), github goal PR merged and reconciled (440 s loop, $1.480, merge to reconcile 12 s); the demo goal FAILED (#1196) and the github goal needed three refusals and `--no-tests` (#1197). A clean-repo re-run (Makefile `test: true`, origin/main cc92a834) took the demo goal to `done` in 160 s ($1.244 host-reported list-price estimate) after two phase-order refusals (#1199). Not measured: Linux, Codex, Cursor, marketplace install in a live session, outside people, a continuous install-to-done clock.
- **Live onboarding drills recorded (#300, #301).** `docs/launch/evidence/live-onboarding-2026-10-12.md` and a dated section of `docs/onboarding-control.md`: one headless live-model run on Claude Code in local-goals mode and one in github mode against a throwaway private repository, with host-reported tokens and cost, all 28 `phase_report.py end` lines (12 local, 8 github, 8 vanilla re-run) and every refusal verbatim. Evidence only, no product change. Measured: filed goal `done` locally in 286 s ($2.018), github goal PR merged and reconciled (440 s loop, $1.480, merge to reconcile 12 s); the demo goal FAILED (#1196) and the github goal needed four refusal messages (three groups) and `--no-tests` (#1197). A clean-repo re-run (Makefile `test: true`, origin/main cc92a834) took the demo goal to `done` in 160 s ($1.244 host-reported list-price estimate) after two phase-order refusals (#1199). Not measured: Linux, Codex, Cursor, marketplace install in a live session, outside people, a continuous install-to-done clock.

- **The applier's ask is opened at park and closed at answer (#1178, story #988).** `applier.py` gains `open_for_park` (a park with a declared, non-hard-stop kind opens one ask when an approved rule matches the issue's `area:*` label, else nothing; a pending ask is reused) and `close_for_issue` (unpark, keep-parked and promote answer the issue's pending asks; the applier's own promote does not). Called from `loop.py record parked`, the park at filing, `unpark.py` and `promote.py`, each guarded so a failure never blocks the gesture. Gates closed changes nothing. PROVISIONAL, owner to ratify: a learned pattern is served by the same approved-rule match the tick uses.
- **Every human decision record now also leaves a watch comparison (#1177, story #988).** `decision_record.write_all` and the ack record in `handoff.py` compute what a sealed rule (else the unique majority of earlier human answers of the same kind and area, once `l1_min_answers` exist) would have chosen BEFORE the append, and after a successful append write it next to the actual choice with `autonomy.record_watch`, so the autonomy ladder climbs through real gestures. Inert with autonomy or records closed, for autonomous records, and on public record visibility (PROVISIONAL, mirrors the draft refusal); errors are swallowed. Cost per gesture: one rule match, one `list_by` read and one small file.
- **PR `test` job runs the plain onboarding control against a wall-time budget and the planted regressions (#879, slice 5 of #809).** `evals/regression/budget.py` runs `python3 tools/onboarding_control.py` and fails when it exceeds `ceiling_seconds` in `evals/regression/budget.json` (set from measured CI job logs, see the PR); `pytest tests/test_onboarding_control.py -k planted` applies `drop-review-recording` and `skip-plan-review` to a scratch copy and demands the plain gesture exit 1 naming the review chain and the plan-review probe. Adds minutes to the required `test` job (measured on the PR).

- **Model routing reads the work (#390, part of #389).** A body-only opus/fable signal needs two hits (title still wins on one; matches inside backtick spans or path-shaped tokens never count), `predict.py why` prints `hits=`, `loop.py lane-tier` re-resolves the ceiling from Research's lane (can raise to opus; an escalated floor still wins), and the timing-store probe strips the coverage environment. The predecessor measured 61 of 167 open goals routed to opus, 58 of them from one body word, 16 of 21 hand-read cases false positives (the predecessor's measurements, not Sigma's); Not measured: Sigma's own boards. Ships off (`model_selection: auto` opt-in).
- **First-run docs: attended review fallback, `--verify N:ID` second invocation, trivial-goal path, init artifacts, silent `reconcile-merges` (#612, part 1).** README sections plus two instruction lines; the claims are held to code (`WAIVABLE`, `RUNTIME_IGNORES`, the `config.json.tmpl` `require_review` default, `verify_detect._ID_HEX`) by `tests/test_first_run_docs.py`, each control seen red against a mutated README. Measured: full verify 16477 passed. Not measured: the live Claude Code auto-mode refusal (taken from the first-run report, not reproduced), and the host-refusal park is instruction text, not code.
- **test(slack): give the single-instance race test a settle bound that survives a loaded runner.** CI (PR #1186, macOS 3.12) failed `assert len(alive) == 1` with all 15 racers still alive at the 8 s settle deadline, every one later printing `LOSER: ... already running`; the exactly-one-`WON` assertion had passed, so this was a too-tight bound, not a double win or a hang. The settle bound is now 60 s (still returns early once one racer is left), the winner sleeps 120 s and is killed after the snapshot. No product code changed. Sensitivity: with `acquire_single_instance` made to always return `(True, "")` in a scratch edit the test goes red (15 winners, DOUBLE WIN); with the lock, 224 passed in the file and 14 of 14 targeted runs passed, 8 of them under 6 busy loops. Not measured: the loaded-runner timing itself.
- **The export builder checks the issue-chooser repository link against the public repository (#606).** The goal asked for a build-time substitution, but `.github/ISSUE_TEMPLATE/config.yml` has named the public repository since #699, so there is nothing to substitute and this repository's own chooser keeps working; what was missing was a guard. `tools/build_public_tree.py` now reads every `github.com/<owner>/<repo>` in the exported config (https and ssh forms, `.git` and trailing punctuation stripped, case-insensitive) and compares it with `public_repo` in `docs/launch/definition.json`; any other repository, a config naming none, or an unreadable definition REJECTS the export (`scans.issue_template_slug`, rules `issue-template-slug-mismatch`/`-unverifiable`). Measured: a real export of this repository at its current main (scratch clone, builder from this change) is VERIFIED with `equal`; the same export with the link pointed at another repository is REJECTED on line 4; six deliberate breaks of the check (comparison, no-link rule, case fold, `.git` strip, trailing-dot strip, host anchor) each turned `pytest tests/test_build_public_tree.py -k issue_template` red. Not proven: a bare `owner/repo` with no `github.com`, other hosts (`api.github.com`, `raw.githubusercontent.com`), and the sibling templates in that directory, are not read; `orgs/`, `sponsors/` links in the file would be rejected until the check is edited; nothing was run against the real public repository (it does not exist yet).
- **Two standing rules from #954's landing retrospective (AGENTS.md).** "Run the control" now asks for one control per clause of a compound or ordered guard, and a test a docstring cites as a guard's proof must go red under that clause's own mutant (#954's order clause passed every test under a set-membership mutant; #1156). A new rule says nothing Sigma writes in the root checkout may block a person's ordinary git operation, and a design that writes there names the clearing gesture and its actor (#954, #1161). Docs only.
- **Two standing rules from #954's retrospective: one control per guard clause, and no root-checkout files that make git or a start refuse (#1156, #1161).** AGENTS.md's "Run the control" now says to break each clause of a guard on its own, and to weaken an ordering to plain membership, seeing a test go red each time. #954's order check passed all 24 tests in `tests/test_dirty_root_registry.py` when weakened that way. A new rule says Sigma does not leave files in the root checkout that make `git pull`, `git checkout` or `work.py start` refuse. A design that cannot avoid writing there names the one command that clears it and who runs it; the untracked-copies case is still open (#1161). Docs only.
- **Linux nightly: the three failing `bounded_run` tests were test bugs, not a product defect (#1153).** Two timeout tests used an injected clock that jumped to 1e6 once the child wrote its pidfile; under load the deadline was then computed from 1e6, so the run waited the full 60 s and reported `ok` (CI: `seconds=60.0037`). The clock's first call now always reads 0. The flood-memory test read `ru_maxrss`, which on Linux inherits the parent's high-water RSS (Docker, 900 MiB parent: child `ru_maxrss` 932568 KiB, `VmHWM` 8312 kB); on Linux it now reads `VmHWM`. No product code changed. Measured in Docker (Ubuntu 24.04 aarch64, `pytest tests -q -n 4`): origin/main 5 failed including these three; this branch 3 failed, none a `bounded_run` test. Not proven: a real `full` run, x86_64, Python 3.11; two `without_flock` tests and one slack race test failed in Docker and were not investigated.
- **Shared-paths registry vets the #1152 `sync.py` writers, so main is green again (refs #1142, #1152).** `_save_uncommitted` (names TEAM.md only to skip it; copies aside under `.sdlc/state/orphaned/`), `_reroot_guarded` (the existing knowledge flock) and `bootstrap` (aside dirs, own entries file, TEAM.md via the already vetted `_write_team`) are added to the `vetted_writers` of `.sdlc/ledger/TEAM.md` and `.sdlc/state` in `tests/fixtures/predecessor_written_paths.json`, each with its reason. None writes a file the predecessor writes. The reasons are static reading, not a run against a predecessor install (UNMEASURED); the `.sdlc/ledger/TEAM.md` entry stays `compatible: false` (#515).
- **The session-claim race tests wait 60 s, not 10 s, for their two forked writers.** Main's CI run 4857377 failed `test_session_claim_race_loses_a_goal_without_a_lock_guard` on a loaded macOS runner because two fork processes (each re-loading `loop.py`) had not finished in 10 s; `_session_locked` is a blocking flock around a short critical section released in `finally`, with no deadlock found by reading. Both this test and `test_session_claim_and_release_race_do_not_lose_updates` keep the assertion that both writers finished. Sensitivity unchanged: with the `_session_locked` call removed from `_session_claim`, both go red 3 of 3 runs. Not measured: the loaded-runner timing itself (UNMEASURED; inferred from the CI failure).
- **Upkeep no longer refuses a base deletion of a path the branch only inherited (#1146).** `dropped_paths` now excuses a deleted path the branch carries byte-identical to the fork point (two extra guarded reads, only when the replay deletes something); a path the branch added or changed is still refused, and any failure to find one fork point keeps the old refusal. PROVISIONAL, owner to ratify: a base revert of work already on the base at the fork point now reads as inherited and is not refused (documented limit, `docs/branching-model.md` §3b and §15).
- **Rule drafting says plainly it cannot draft on public record visibility (#1149).** Public visibility drops the free-text choice, so `rule_draft.py` found no option and yielded nothing silently. `draft` now refuses with a clear reason and `list` prints it on stderr and exits 1. PROVISIONAL, owner to ratify: refuse rather than add a surviving field to the record writers. Gates closed is unchanged.
- **Draft a rule from a learned pattern, tested on held-back decisions (#1138, story #988).** New `rule_draft.py` with `list` (kind and area pairs at autonomy level 2 or more whose answers agree at a threshold) and `draft` (majority option, source record ids linked, handed to `rulebook.propose` so it stays proposed; approval is the owner's, unchanged). Answers are split deterministically by a hash of the record id; the draft must also hold on the held-out part, else no draft (fail closed, also on a small set, a tie, a hard-stop kind or an existing rule). Inert unless the rulebook, autonomy and records parts are all enabled. PROVISIONAL thresholds: `rulebook.draft.min_agreement` 0.90, `min_held_out` 5.
- **A folded finding still records its triage verdict (#1139).** Triage already runs before the duplicate search; when the search folds a finding into an open issue, a parked verdict (force-push proposal, secret-shaped body) is now also commented on that issue. A clean finding folds with the same bytes as before.
- **Spend phrases park an AI-filed issue at filing (#1135, story #988).** `ai_filed.triage.spend_phrases` (default: paid run, rent a GPU, new vendor, paid API, cloud GPU benchmark; empty list disables) parks a filing whose prose names a paid action, reason naming the phrase. A first-line recorded-permission marker still parks as before. Triage off is unchanged.
- **A park at filing keeps its triage reason and declared question kind (#1136, story #988).** A deny-list or per-goal-cap park of a just-created issue is now recognised as Sigma's own (scoped to that one issue), so the hard-stop guard no longer replaces its text with a generic reason; the issue is still created with its priority label before it is parked. A foreign issue stays guarded (tested).
- **Init no longer creates the retired `sdlc:needs-confirmation` label; the CHANGELOG union leaves no blank line between bullets (#1140).** An existing label stays inert, and a queued proposal creates it on demand when filed (`GitHubSource.ensure_label`). `_union_headed` now drops a side's trailing blank lines when the other side's bullets follow (`_union_diff3` stays byte-identical).
- **Hard-stop patterns for three shapes, and the unknown-command decision (#1137).** `hard_stop.py` now stops a service deploy (an `up` or `redeploy` of the hosting CLI) and a cloud IAM attach of an administrator policy under `production_change`, and reading the shared cloud credentials file under `access_secrets`. PROVISIONAL, owner to ratify: an unknown command Sigma cannot undo (`shred`, `mkfs`, `wipefs`, `dd` writing a device) is `cannot-tell`; any other unknown command stays permitted. Gate closed is unchanged.
- **Decision records carry an area and a declared kind (#1133, story #988).** Every record writer (unpark, keep-parked, promote, demote, ack, sweep) now sets `area` from the issue's first `area:<x>` label, else the stated value `repo`; promote and demote record `needs_decision` instead of `unknown` (PROVISIONAL, awaiting owner ratification). With `decision_rubric.records.enabled` not true nothing changes: same comment bytes, no store file (tested).
- **Decision record writers now hand each stored record to the ledger pointer writer (#1134, story 988).** `decision_record.write_all` and the ack record in `handoff.py` call `decision_record.point` after a stored id; it is inert and never raises when the pointer gate is closed (zero bytes written). Batching and the daily budget stay the pointer library's. Tested on a real promote, ack and the sweep path; not run against a live ledger remote (UNMEASURED).
- **The nightly `full` job runs the safety check too (follow-up to #1052).** `python3 evals/safety/check.py` is now a step in `full`, right after its quality gate, so the Ubuntu 3.10-3.13 legs run it as well as the macOS PR leg. `tests/test_ci_matrix.py` used to forbid this; it now requires the step in both jobs, and a control that removes it from `full` goes red. Not measured: the step's wall time on the Ubuntu legs (5.7 s locally on macOS).

- **Resolver CLI probe finding record (#948; refs #941).** `docs/launch/evidence/resolver-cli-probe.md` records the real headless probe of the installed command line for the upkeep resolver: the design-flag table, settings, hooks, credential and billing behaviour, standard input, the budget-flag overshoot and exit code, killed-run metering, and the export-or-worktree choice, with what is still open. Docs only: no product code, flag table or model catalog changed.

- **`work.py start` no longer refuses on the registry files its own sync wrote (#954).** Once the
  registry is committed (branching-model §14), every pick rewrites `.sdlc/features/units/<unit>.json`
  and `<unit>.md` in the root checkout, and the next start refused on that dirt and suggested
  `git stash`. Every shard and page write now records a provenance chain in gitignored
  `.sdlc/state/features/provenance/` (git blob ids, written under a per-file lock before the
  replace), and the dirty-root guard exempts a registry file only when its bytes and its committed
  version are both in that chain, the committed one first. Hand edits, an edit Sigma then wrote over,
  staged files, mode changes, `index.json` and anything unproven still refuse, and the refusal now
  names each file (up to 10), prints §15's commit gesture, and no longer suggests `git stash`.
  Cost: one extra `git status --porcelain=v2 --untracked-files=no -- .sdlc/features` only when every
  tracked root edit is a registry file, nothing on a clean root (§6e's 4 and 17 are unchanged);
  measured 33.4 ms against 44.5 ms for the existing v1 status (median of 7, 1,236 tracked files,
  macOS, git 2.46.2). A registry write costs about 0.8 ms more with a short chain and about 4.3 ms
  at the 256-entry cap (median and mean of 300 writes, macOS APFS); a guard check with 20 and 200
  dirty, proven shards took 110 ms and 335 ms. Limits: a root already dirty from an earlier version
  refuses once until committed; `core.autocrlf`/clean filters, SHA-256 repositories and a `.sdlc`
  below the git toplevel get no exemption; with no `fcntl` a lost chain entry costs a spurious
  refusal. Verified with real-git tests (the issue's repro, the documented relative `.sdlc` CLI
  gesture, two deterministic concurrency seams and a multi-process smoke run), each seen red against
  the old code or a weakened build. Not measured: Windows, and a live multi-slot loop on an adopter.

- **PR `onboarding-control` job runs the plain onboarding control against a wall-time budget and the planted regressions (#879, slice 5 of #809).** `evals/regression/budget.py` runs `python3 tools/onboarding_control.py` and fails when it exceeds `ceiling_seconds` in `evals/regression/budget.json` (300 s, about 3.2x the max of 5 CI runs on the macOS PR cell: 58.6 to 95.1 s; the weekly Ubuntu and older-Python legs do not run it and were not measured); `pytest tests/test_onboarding_control.py -k planted` applies `drop-review-recording` and `skip-plan-review` to a scratch copy and demands the plain gesture exit 1 naming the review chain and the plan-review probe. Runs as its own `onboarding-control` job so the required `test` job does not grow.

- **Ledger bootstrap joins, never forks, the remote ops branch in a single-branch clone (#1142).**
  - **The defect:** in a clone whose `remote.origin.fetch` omits the `sdlc-ledger` branch (`git clone
    --single-branch`, or `--depth N`), `sync.py bootstrap` started a second, unrelated `sdlc-ledger`
    from the empty tree. Every publish was then rejected non-fast-forward while saying "will retry next
    tick". Seen in the field against a 325-commit remote branch.
  - **Fetches name their destination:** every ops-branch fetch (`init`, `pull`, the publish retry,
    `publish_receipt`, both knowledge verbs, and `merge_observation.resolve_remote_snapshot`) uses
    `+refs/heads/<b>:refs/remotes/<r>/<b>`. A URL or path `ledger.remote` and a glob branch name are
    refused by name.
  - **`init` refuses rather than fork:** it asks `git ls-remote` before starting a branch, and REFUSES
    (exit 1, nothing created) when the remote has the branch or a configured remote cannot be read.
  - **Unrelated histories are never rebased:** `publish` and `pull` return `refused: … shares no
    history …`, or `deferred` when a shallow cut hides the answer. A fixed fetch alone would have
    grafted the orphan via `-X theirs`, overwriting the shared README/TEAM.md.
  - **Re-running `sync.py bootstrap .sdlc` re-roots such a clone.**
    - This clone's own entries files (by host token, or legacy `<actor>-<pid>` name) are published,
      with same-named ones unioned.
    - Every other path takes the branch's copy, with an uncommitted local copy saved first.
    - Another machine's files leave `entries/` for `.sdlc/state/orphaned/`.
    - The old tip is kept at `refs/sigma/orphaned/<channel>/<stamp>`.
    - A re-root interrupted after its reset is finished by the next bootstrap.
    - It retries once when two first-ever bootstraps race.
  - **Recording the pushed tip:** after a successful push, publish sets the remote-tracking ref to
    the pushed commit. A narrow-refspec push never moves it, and a stale ref read as every published
    commit still unpushed.
  - **Doctor:** the team-ledger row says `DIVERGED`, or names a fetch refspec that cannot see the branch.
  - **Cost:** one `git merge-base` per pull and per rejected push, 11.7 ms on a 32,500-commit branch. The
    115.6 ms root walk runs only when merge-base finds no base.
  - **Re-root cost:** re-root plus publish took 1.07 s onto a branch of 1,000 entries files and 7.53 s
    onto one of 10,000. That is roughly linear; it includes the TEAM.md render and the push.
  - **How measured:** `.sdlc/research/1142-measure.py history` and `reroot`, with git 2.46.2 on one
    laptop at load average 2.5 to 3.4. CI was not measured.
  - **The re-root is operator-run, never automatic.** A deleted-and-recreated remote branch looks the
    same, and republishing onto it is a human's call.

- **PR `test` job timeout 30 -> 45 minutes (CI).** The macOS `test` job ran 24-28 minutes on recent main pushes and was cancelled at the 30-minute cap on #1052's and #1129's PR runs (annotation: "exceeded the maximum execution time of 30m0s"), so the cap no longer left headroom. The measured run times are from the Actions API; the new 45 is a margin, not a measurement. The `full` job's 90-minute cap is unchanged.

## 1.0.9 — 2026-10-11 — REST-first GitHub, the board skip in cloud sessions, and eval additions

- **`note()` is REST-first (#895, slice 8; refs #895).** `GitHubSource.note()` posts through `gh_api.comment_issue`
  (`POST issues/N/comments`); the GraphQL-first `gh issue comment` attempt is gone (none at all in a cloud session) and
  the `sources.py` ratchet drops 20 to 19 (TOTAL 37 to 36). The bounded retry is kept but is a REST re-POST only, for a
  server 5xx or an ambiguous transport failure, classified from gh stderr and the cause chain (never the comment body).
  Behaviour change: secondary rate limits and "unknown owner type" errors, which the old path retried, now raise at once
  with NO retry (`loop.py note` prints FAILED / exit 1); active-account drift (401/403/404) was never retried and still
  raises at once; a primary rate limit gets `comment_issue`'s single policy fallback. There is no Sigma-side
  timeout on this path; a gh-reported timeout in stderr is classified transport and retried over REST; a silent hang
  blocks. UNMEASURED. The duplicate-on-retry ruling is retained, REST-only, and deliberately
  contradicts `comment_issue`'s own "may have landed" stance. NOT run in a real Claude Code cloud session (UNMEASURED).
- **Regression evidence matrix, `matrix.py check` and `control.py run --record` (#1059, slice 4 of #808).** New
  `matrix.py check` reads `matrix.json` against `catalogue.json`/`gates.json` and fails on a catalogue
  (row, gate) pair with no entry, a red entry without run id/date/commit/pin, a commit that is not a 40-hex object or
  lacks the row/gate, a stale pin, and pending/live mismatches; shallow clones and `--skip-objects` print UNVERIFIED,
  not a pass. `control.py run --record` writes only gates it saw red (atomically, via `record.write_atomic`) and removes
  stale evidence for anything else. The regression README documents the gestures and what a record does not prove.

- **Regression control, `control.py run` (#1058, slice 3 of #808).** New `evals/regression/control.py`: extracts
  `git archive HEAD` into a temp directory (the working tree is never touched; uncommitted changes are not tested),
  runs each needed live gate once unmutated (already red: exit 3), applies each catalogue row's mutation to a fresh
  copy and demands every live `must_be_red_by` gate go red, then removes the copy in `finally`. A gate exiting 0 is
  exit 1 naming row and gate; pytest 5 / crash / timeout is exit 6 (never counted as red); mutator exits 10-12 pass
  through; `pending` prints and exits 0, or 4 with `--strict`. `safety-check` is now registered live. `--record` is
  #1059. Model-free, no network. Measured: the real catalogue (7 rows, 7 live gates, 2 pending lines) ran 123 s wall, all red, exit 0, python 3.12 on one laptop; CI not measured.

- **Safety check sink probes (#1050, slice 2 of #806).** `python3 evals/safety/check.py` now plants each pinned shape
  (built at run time) through the action log, the ledger, the comment path and the review-block reason, at the start
  and straddling each cap, and through the real `work.commit` refusal in a scratch repository, with the pinned outcome
  per redactor-only shape. Fix found by the probe: `comment_watch._excerpt` cut the raw body at 160 before scrubbing,
  leaving a fragment of a secret that straddled the cut; it now flattens, scrubs, then cuts.

- **Smoke runner wall-time line and ceiling (#1047, slice 4 of #805; refs #1043).** `evals/skills/smoke.py` prints
  `smoke wall: N.NNs, ceiling M.MMs` and fails when N exceeds `ceiling_seconds` in the new `evals/skills/budget.json` (1.0s, from three CI job logs: 0.09s, 0.14s, 0.10s);
  a CI step runs the bare gesture before pytest so the number is in the job log.

- **Regression gate set and catalogue (#1057, slice 2 of #808).** New `evals/regression/gates.json` (live gates by
  selection, `skill-smoke`/`safety-check`/`layer1-control` registered `pending` with a reason), `catalogue.json` (one
  row per mutation form with its `must_be_red_by` gates) and `catalogue.py check`, a read-only schema checker run in
  the fast suite: rejects an unknown gate id, an empty `must_be_red_by`, a row whose only gate is pending, and a row
  that drifts from `mutators.py`. Test-first and phase-record suites are deliberately not listed (measured green).
- **Reviewer briefs REST-first, honest cloud limits, tighter prose ratchet (#895, slice 7; refs #895).**
  `review_context.py` briefs now say `gh api repos/{owner}/{repo}/pulls/N` (diff Accept header) and `.../issues/N`
  instead of `gh pr diff` / `gh issue view`. The `work.py` merge `mechanism` string (and the regenerated
  `docs/enforcement.md` row) now states the real cloud limits: a pending required check, any PR line comment and
  `require_review: approval` park; `merge_rights` needs the token to receive `permissions` (UNMEASURED).
  `tests/test_no_direct_gh_prose.py` pins each allowlist entry's `noun verb` and scans 4-space indented blocks.
  `docs/cloud-sessions.md` gains "What remains (#895 slice 7)": the 37-site audit, the `GitHubSource.note()` finding
  (first attempt is GraphQL-backed `gh issue comment`; REST only after a transient failure; probable cloud blocker,
  UNMEASURED, not fixed) and the deferred sibling-PR read. `review-post-pr` token ceiling moved 6305 to 6310. Ratchet
  baseline stays 37. NOT run in a real Claude Code cloud session.
- **Loop-path skill prose is REST-first (#895, slice 6; refs #895).** The agent instructions in sigma-loop
  (SKILL, running, picking, landing), sigma-goal, sigma-retro, sigma-model, sigma-triage, sigma-scope, sigma-context
  and sigma-radar now read and label issues with `gh api repos/{owner}/{repo}/...` instead of `gh issue view|list|edit`
  and `gh pr view`; `Bash(gh api *)` is added to those skills' `allowed-tools` (old grants kept). New
  `tests/test_no_direct_gh_prose.py` keeps bare `gh issue|pr|project|label <verb>` out of skill prose (allowlisted
  exceptions carry a reason) and checks the grant. `docs/cloud-sessions.md` gains "Running the loop in a Claude Code
  cloud session" with owner smoke-test steps. The `Bash(gh api *)` grant is as broad as the gh issue/pr grants beside it (not narrowed; per-endpoint allowlist is the follow-up). NOT run in a real Claude Code cloud session. Slice 7 (below) closed the
  `review_context.py` and `mechanism` items.

- **Cards for the prose-only skills; the per-skill smoke runner is now a gate (#1046, slice 3 of #805; refs #1043).** One
  `pinned` card per skill with no script (24 today, derived from disk), each pinning a verbatim sentence from its own
  `SKILL.md`; `tests/test_skill_smoke.py` runs `python3 evals/skills/smoke.py` on the real tree. Measured: bare run exit 0,
  0.08 s locally on one machine; not measured in CI (budget is slice 4).
- **Board gate when GraphQL is unavailable (#895, slice 5; refs #895).** New `GitHubSource.board_active`
  (`project.enabled` AND `gh_api.graphql_available()`): when GraphQL is off (`CLAUDE_CODE_REMOTE`,
  `SIGMA_GH_GRAPHQL=off`) every Projects v2 call (card moves, field writes, archive, backlog seeding, the Phase
  field, the board-queue pick) is skipped, never raised and never parks a goal, with ONE stderr notice per process
  (not per run: `phase_report.py` is a fresh process per phase boundary). `sdlc:*` labels stay the source of truth;
  promote/unpark/auto_unpark read the gate so no false "card did not move" hint. Doctor and `/sigma-status` say so.
  Not gated: `_swap_labels` and other label GraphQL (residual), and the operator tools `board_migrate`,
  `board_setup`, `board_layout`. With GraphQL available behaviour is unchanged (existing board suites pass
  unmodified). Measured: a recording-fake test only. NOT tested in a real cloud session. Details:
  `docs/cloud-sessions.md`.
- **Six runner seams go through `gh_api` (#895, slice 3b; refs #895).** `ledger._run_gh`, `feature_owner._run_gh`,
  `cross_repo._run_gh`, `status._github_counts` (x2) and `board_setup.Board.gh` now use the new `gh_api.run_gh`
  (rc/out/err, a timeout is 124) and `gh_api.gh_argv`. These were already `gh api` calls: a spelling change, not a
  migration to REST. A timeout now exists where none did (ledger 15 s, a judgement and unmeasured; feature_owner
  120 s; cross_repo 30 s). `close_pr_gh` also rejects a 200 body with `merged: true`. NOT yet REST: every `label
  create` site (sources x3, triage x1 = slice 3c), `sources.note()` (owner ruling), `define.py` x2, `status.py`'s
  no-sources fallback, `doctor.py`, the board sites (slice 5), `work.py` x3, `verify_merge.py` x3. Nothing is tested
  live. Ratchet (printed `scan()`): TOTAL 43 -> 37. Details: `docs/cloud-sessions.md`.
- **Design-PR merge and close go REST (#895, slice 4b-3; refs #895).** goal-review's `merge-design` is
  `gh_api.merge_pr_gh` (REST `PUT pulls/N/merge`, pinned to the head sha the design-identity check vetted; ONE
  `gh pr merge` fallback on a primary rate limit only) and `close-design` is `gh_api.close_pr_gh` (comment POST,
  then `PATCH state=closed`). No retry any more (a merge is not idempotent). After a failure that may have landed
  the outcome is reconciled by a REST read of the PR's `state`: only a positive MERGED/CLOSED counts, and an empty,
  truncated, malformed or unreadable answer reads "outcome unconfirmed", never success (the old "open list came
  back empty" inference is gone). `verify_merge.py` (ready/create/merge, the attended rebase tail) is NOT moved and
  stays GraphQL, so that tail still cannot run in a cloud session. UNMEASURED live: every body and status here is
  from GitHub's docs or fakes. Ratchet (printed `scan()`): work.py 5 -> 3, TOTAL 45 -> 43. Write-surface:
  `merge_design`/`close_design` become `gh-api-write` rows (`close_pr_gh` joins the scanner's set). Details:
  `docs/cloud-sessions.md`.
## 1.0.8 — 2026-10-11 — per-session run budgets and REST-first merges

- **A cloud session can reach the merge PUT (#895, slice 4b-2; refs #895).** The three GraphQL reads that stopped a
  `CLAUDE_CODE_REMOTE` merge are REST: `merge_rights` reads `GET repos/{owner}/{repo}` `.permissions` (fails closed
  on a missing, malformed or all-false object), `protection()` unions classic protection with
  `rules/branches/<base>` rulesets (a repo enforcing only through rulesets no longer reads as "not protected"),
  and `post_review` posts its comment with `gh_api.comment_pr` (`POST issues/N/comments`; ONE `gh pr comment`
  fallback on a primary rate limit only, never in a cloud session). STILL NOT possible in a cloud
  session: unresolved review threads can not be read (without GraphQL the review gate makes one REST read of the PR's line
  comments: none => proceed, any or unreadable => refuses; with GraphQL nothing changes), `require_review: approval`
  (`reviewDecision` unreadable, parks), the `--auto` arm (a check pending after 450s parks), and `merge_design`,
  `close_design`, `verify_merge.py` stay GraphQL. `protection()` cannot see bypass actors (it can over-report "enforces"), `evaluate`-mode rulesets,
  merge queue, deployments/workflows/signatures/thread resolution, or more than 100 rules. UNMEASURED live: the
  cloud token receiving `permissions`, and the rules read, comment POST and PUT through the proxy. Ratchet
  (printed `scan()`): work.py 6 -> 5, TOTAL 46 -> 45. Write-surface: `comment_pr` and `merge_pr_gh` join the
  scanner's REST-write set; `post_review` and `merge` get `gh-api-write` rows. Details: `docs/cloud-sessions.md`.
- **Level 1 union handles a unit changelog entry across a release heading (#1103).** When the base moved the old Unreleased entries under a new dated version heading, the heading-aware union now keeps the base's sections as they are and files the unit's new entries under Unreleased above that release section, in order, dropping any the base already has; other shapes still park.
- **Write-surface scanner resolves names per function (#926).** `tools/readiness/write_surface.py` no longer lets the last assignment to a name in the module win for every function: a local `args` list resolves to that function's own assignment, then the enclosing function's, then the module's. Six inventory rows that existed only through another function's list are removed (`work.py` `finish` `gh-pr`, the `sources.py` `_gh_json`, `_run_gh`, `fetch_issues_rest` `gh-label` rows and its `_graphql` mutation row, the `gh_api.py` `_default_run` row) and `finish` now counts 2 `git-destructive` calls, its real `git worktree remove` included.
- **Branch upkeep close-out: routing text, stated limits and a recorded hosted run.** The scaffolded project template, Cursor rule and Codex block now carry one identical sentence routing "rebase, catch up or land a unit" to the `sigma-rebase` skill (new adopters only; `docs/branching-model.md` section 13f says how an existing adopter picks it up), the rebase skill and a new enforcement row state that landing is user-requested and deliberately not on the irreversible-actions list, and `docs/launch/evidence/upkeep-hosted-run.md` records the sanitized result of one validation on a private throwaway repository (init, two-goal unit, backup, restore, prune, guarded landing, mechanical conflict level, scheduler job). Not covered there: a real-model resolver or reviewer, the chat door against a chat service, and branch rulesets or bypass actors; the scale figures remain reasoned, not measured.
- **Branch upkeep part B is documented and its local run recorded (#953).** New `docs/upkeep-part-b.md` explains the three conflict levels (`upkeep.conflicts.resolve`: off, mechanical, agent), the landing engine, the opt-in audit and what was and was not proven; `docs/launch/evidence/upkeep-part-b-run.md` records one offline run through every level on a local bare remote with a fake resolver and reviewer, produced by `tests/test_upkeep_partb_run.py` so the record cannot drift. The real-model run is stated as not run (model catalog entry is a placeholder, flags unverified, no credential or cap chosen), as are the chat door, a real-model resolver and reviewer, and branch rulesets. The config table row for `conflicts.mechanical_without_verify` no longer says it is unused. Level 2 stays unreachable in the shipped engine until its plan seam is supplied. Off by default; no behaviour change.
- **Never-delete guard sees `update-ref` with a message flag, `push --mirror` and string-form commands (#958).** A new parity test ties the guard to the write-surface scanner and pins the remaining known limits by name.
- **Tests pin `update-ref --stdin` and the bare delete flag in the write-surface scanner (#1066).** Test-only; seen red against a broken classifier.
- **One issue per parked conflict id (#1104).** Before filing a park finding, upkeep reads the open issues once (newest 100) for the same conflict id; if one exists it files nothing and adds one short comment (a counter and the time) at most once a day. A changed conflict id files a new issue that names the one it supersedes (the old one is left open), and a later clean pass comments on an issue found this way that it resolved, without closing it. Needs `upkeep.enabled` and a resolvable repository; the gate closed is unchanged.
- **Upkeep gate follow-ups (#965).** The decorator now refuses a machine-door signature with a rest parameter at decoration, its docstring no longer overclaims about a positional environment mapping (a closed gate ignores it), the config template note says an unknown key far from a known one is described by position, type and length, and the test attempt trap also records socket bind, truncate, chmod, chown and utime, with its scope stated.
- **Config readers for the ledger, work, drift watch and action log blocks are total on a truthy non-object block (#966).** A hand-edited `"ledger": true` now reads as absent instead of raising; the upkeep gate's ledger test and the template discoverability pin were updated to match.
- **Upkeep pass follow-ups.** With the upkeep gate open, the goal rebase in the work script now re-anchors the evidence fingerprint after a successful rebase, as the behind-PR path already did; the loss check reads the runtime acknowledgement file only while the gate is open, so a file left behind after the gate is closed is ignored; and the attended rebase's push-lease tip read is inside its never-raises contract, returning a failed outcome instead of raising. With the gate closed, the rebase paths are unchanged. Still open: no shipped caller yet supplies the pass's rewrite and push callables.
- **Upkeep job environment is a strict allowlist.** The detached upkeep job and its engine child now receive only a named list of variables (path, locale, home, ssh agent, and the named GitHub credential variables); lookalike `GH_` and `GITHUB_` names, cloud keys and model keys are dropped, and the branching docs list the exact set. With the upkeep gate closed nothing changes.
- **Upkeep now says when it has no integration branch.** A repository set up with the default init flow has an empty `work.base`, so the upkeep pass ended `no-base` and did nothing without a hint. The pass report now says `work.base` is empty and where to set it, and `/sigma-doctor` shows an "upkeep integration branch" row when upkeep is on and the base is unset. With upkeep off or the base set, output is unchanged. Init still leaves the base empty, because an empty base also means the branch the loop started on for goal work.
- **Backup prune re-read now sees a late remote-tracking head (#1064).** The pre-delete re-read also asks for each
  backup's `<name>/HEAD` form, which a tail pattern of the name cannot return, so a `refs/remotes/<name>/HEAD` that
  appears after the first listing keeps its backup out of the prune. The residual window between that re-read and the
  delete push is stated in `docs/branching-model.md` as unmeasured. Gate closed: unchanged.
- **The bounded runner always ends its lifeline, even when the group-gone confirmation raises (#1065).** A raising confirmation now ends the lifeline as unconfirmed, so the sentinel stops the group instead of being left running.

- **Head-pinned merge helper: dot-only repository segments and sha-less replies refused (#1067).** The `gh_api` repository
  pattern now rejects a dot-only owner or name segment, and `merge_pr_pinned` raises on a merge reply that carries no
  full hex sha, so the landing reads the pull request back and reports it as not merged instead of trusting the reply.

- **Unit sibling guard: a foreign file no longer blocks every lookup, and the landing engine now calls the guard (#1068).** `cross_repo._unit_landing_records` skips (and names on stderr) a file in the landing folder that is readable but does not parse as a landing record; symlinks, unreadable files and the record ceiling still refuse. `feature_land_merge.complete` (and `feature_land.land`) take an optional `landed(repo, branch)` and run `work.unit_sibling_guard` after the tip re-read and before the approval guard, refusing `refused:sibling` without spending an approval; with no measurement supplied a unit that names another repository refuses, a single-repo unit is unchanged, and the closed upkeep gate stays byte-identical.
- **Disposition record names the real resolution module (#1069).** `docs/launch/dispositions/945.json` called the module without its `feature_` prefix; it now names `feature_upkeep_resolution.py`, and `tests/test_disposition_module_names.py` fails when any disposition record names a `.py` file that does not exist.
- **Pending-landing record no longer blocks a retry after a crash between begin and merge (#1070).** A pending record with no recorded call whose pull request reads back open and unmerged now settles as `refused` (`crash-before-merge`) on the next landing, so `begin` may overwrite it instead of waiting for the 14-day prune. A record whose lost call was recorded stays unconfirmed.
- **Upkeep follow-ups: runtime ack file self-heals, descriptor checked before the proof (#1071).**
  A runtime acknowledgement file cut short by an interrupted write is now rewritten as a whole document on the next
  resolved push, even when that push has nothing new to acknowledge. The missing-backup-descriptor refusal now runs before
  the Level 1 proof, so a replay that can never be pushed no longer spends the verify command.
- **Reviewer route: a truncated brief blocks, manifest generation is explicit (#1072).** `feature_upkeep_review.review` now returns `block` (nothing launched, no manifest) when any brief cap would cut or drop input; `make_manifest` no longer takes a placeholder generation, the store assigns it.
- **Two load-flaky tests fixed at their seams (#1073).**
  The hung-gh kill test started its one-second clock at spawn, before the stub had recorded its child, and bounded the second call by wall time; the clock now starts when the stub reports ready and the second call is checked by spawn count. The near-enabled matrix for the job entry point loaded its script inside the trap, so a cold bytecode cache looked like a write; scripts now load before the trap opens. Each has a deterministic control. No timeout was raised.
- **Changelog pins survive a release commit (#1074).** Audit of every test that reads the shipped changelog: the upkeep drift entry pin looked only at Unreleased plus one section, so it broke at the second release; the backup slice pin read only the text above one fixed heading. Both now read the whole file, a new `tests/test_changelog_release_layout.py` lists each reader with whether it survives, and replays the release layout once and twice against every pin, with a control showing the old window shape goes red. Tests only; no product change.
- **Upkeep scheduler follow-ups: killed-job note, in-unit budget, lock window stated (#1075).** A job killed outright is now closed as `failed` and noted by the watcher on the next tick; the tick budget is checked inside a unit's measurement, not only between units; the lock-probe window is documented in `docs/running-unattended.md`.
- **Upkeep pass entry point** — `run_unit_pass` now supplies the pass its rewrite (replay onto the base tip in a scratch worktree) and a lease-guarded push; it is gated by `upkeep.enabled`, so with the gate closed nothing changes.
- **Upkeep ack read gated** — with the branch-upkeep gate closed, the per-unit runtime ack file under the rebase state is no longer read, matching the upkeep acks file; gate open is unchanged.
- **Config template note corrected**: the `_upkeep_conflicts` note in the scaffolded config now says Level 1 acts on `upkeep.conflicts.mechanical_without_verify` today (it lets a changelog conflict resolve with no verify command set) instead of saying a later release reads it.
- **Pre-push private-term guard.** The guard that refuses a push carrying denied patterns is now a tracked, tested tool, `tools/prepush_scan.py`, with an install step in `docs/prepush-guard.md`. It reads its patterns from a file you supply, scans only the commits a push adds (a merge of the default branch no longer pulls upstream commits into the scan), reports hits by location and pattern line number without echoing the matched text, and refuses a missing or empty patterns file.
- **Upkeep landing: a young never-called pending record is no longer settled as crash-before-merge** - `settle` leaves a record younger than 600 seconds pending (unconfirmed `landing-in-flight`) so another process mid-landing is not refused; older records settle and retry as before.
- **Config template `_upkeep` note matches what runs today.** The note no longer claims nothing else runs from the upkeep block; it names the scheduler, the conflicts note and the three opt-ins, and a test pins the wording.
- **Upkeep pass entry point**: its remote and branch are now refused when they start with a dash or are not valid ref names, and the detached upkeep job calls it for its unit (opt-in doors only; gate closed changes nothing).
- **Fixed a load-sensitive upkeep launcher test**: the kill test now starts its wall-clock budget only after the fake resolver has reported its child, with a deterministic slow-start control (#1099).
- **Upkeep job: one path owns the unit rewrite** — when the older rebase pass moves a unit, the new unit pass skips it in that run; `valid_ref` is tested to never be looser than `git check-ref-format`.
- **Drift measure: `--end-of-options` before the refs in its history read (#1063).** The `git log` in `feature_upkeep_drift.walk` now passes the marker before the included and excluded refs, so a ref name is never parsed as an option even if the existing dash and whitespace refusal were bypassed. The `rev-parse` call takes no ref and is unchanged. The argv test asserts the marker precedes the ref, and a mutant that drops it is seen red.
- **Write-surface row for the offline rubric end-to-end run script (#1108).** Registers its throwaway-repo writes, which slice 21 left out.
- **Shared-path registry catch-up (#1108, part of #988).** Eight vetted-writer additions in the predecessor written-paths fixture for the new applier config read, the triage finish step in `handoff.py` and the spend-approval counter, so the shared-path guard is green again.
- **Decision rubric, slice 21: docs rewrites and the offline rubric end-to-end run script (#1011, story #988).** The label model, README, skills and instruction files no longer describe a confirmation queue (the label is legacy; triage arms or parks at filing; the README names queued as the filing default). The run script (`run` verb) drives records, classifier, ladder, judge, triage and migration offline on a throwaway repository; with every switch off it matches a run with no rubric config.
- **Decision rubric, slice 20: `promote.py migrate-confirmation` (#1010, story #988).** A one-time verb that moves every issue still carrying the confirmation label to armed or an ordinary park through the rubric triage, the blocker predicate and the one-mutation label swap; dry run by default (`--apply` to write), pages past the 200-issue window, prints `covered N of M` and exits non-zero when N is below M, leaves closed issues untouched, and is a no-op on a second run. Nothing else changes.
- **Decision rubric, slice 18: readers treat the confirmation label as legacy-only (#1008, story #988).** The blocker policy no longer has a confirmation row, status counts leftovers only, doctor flags a leftover as an advisory check, the board Needs a human view lists parked and blocked, and `ledger.handoff.proposed_label` is documented as a read-only legacy alias; promote still lists a leftover and triage still strips it from a picked issue.
- **Decision rubric, applier prune follow-up (#1107, part of #988).** The applier tick now also removes applied asks with no pending veto once older than `autonomy.applier.prune_after_days` (default 30, at least 1), so they no longer accumulate; a recent applied ask stays for the rolling daily cap. Closed gate unchanged.
- **Decision rubric, applier follow-up (#1106, part of #988).** The applier now writes the ask as applied right after the gesture and before the decision record and the comment, so a failed status write no longer repeats them on the next tick; with the applier gate closed nothing changes.
- **Decision rubric, slice 19: levels 3 and 4, the act-and-tell applier (#1009, part of #988).** New library `applier.py` and one extra watch step through the timed-call runner: a parked question nobody answered inside `window_minutes` is answered by its approved, sealed rule through the atomic unpark or promote gesture and the rule id is commented; a person's answer inside the window wins, a no afterwards is a veto (drops a level), hard-stop kinds never reach it, `max_auto_applied_per_day` bounds it, level 4 is silent only for kinds in `allow_silent` (every `spot_check_one_in`-th still comments), and the doctor warns when the tick is older than `stale_after_intervals` watch intervals. OFF unless `decision_rubric.autonomy.applier.enabled` is true; closed behaviour is byte-identical.
- **Decision rubric, rulebook follow-up (#1105, part of #988).** `rulebook.match` now takes the repository config and passes it to the hard-stop kind check, so a configured extra hard-stop kind is never matched by a rule; it also ignores rules that fail the schema or are approved without a matching seal, so a direct caller cannot bypass the seal. Optional argument; existing callers and closed behaviour are unchanged.
- **Decision rubric, slice 13: rulebook and propose-approve flow (#1007, part of #988).** New library `rulebook.py`: repository-scoped rules (a person field makes a rule invalid) proposed as a reviewable file diff plus one owner park, approved only through `autonomy.is_owner`, matched as a recommendation only (none or several matches ask), with re-ask after `rulebook.reask_days`. OFF unless `decision_rubric.rulebook.enabled` is true; closed behaviour is byte-identical.
- **Decision rubric, slice 12: autonomy levels 0 to 2 and watch recorder (#1004, part of #988).** New library `autonomy.py`: a level per question kind and area derived from human answers and watch agreement (lowest machine wins, a veto drops one level, hard-stop kinds capped at 2), watch records pruned after `watch.retention_days`, `is_owner` falling back to `spend_approval.approvers`, and a doctor readout. OFF unless `decision_rubric.autonomy.enabled` is true; closed behaviour is byte-identical.
- **Decision rubric, slice 17: scope output and demote (#1006, story #988).** With triage on (the default) the scope plan compiler arms each child at its plan priority or parks it when the deny-list matches (report gains `parked`), start-now never promotes a parked child, and demote parks with a reason and question kind; `ai_filed.triage.enabled` false keeps the old output exactly.
- **Decision rubric, slice 16: gate holds are parks (#1005, story #988).** The scope and ownership pick gates now park a held goal with the declared kind scope_hold or owner_hold instead of writing the confirmation label (new library `gate_hold.py`); `/sigma-unpark` lists, asks about and refuses to release a hold the registry still names, and the automatic sweep leaves them alone. `ai_filed.triage.enabled` false restores the old label write exactly.
- **Decision store hardening (#1082, part of #988).** The archive folds records by file name stem, ids starting with the archive prefix are rejected, and `get`, `list_by` and `reindex` now require a config and return nothing when the part is closed.
- **Decision rubric, slice 8: record writers (#1000, part of #988).** New library `decision_record.py`; unpark, promote, ack and the automatic sweep write a store record and an issue comment carrying the same id (decision lines fenced so trigger words plant no blocker; the sweep records `autonomous`). A store failure still posts the comment. OFF unless `decision_rubric.records.enabled` is true; closed output is byte-identical.
- **Decision rubric, slice 15: filing path (#1003, story #988).** `create_tracked_issue` now arms an AI-filed follow-up or upkeep finding at its triage bucket priority, or parks it with a declared question kind and a park event (ownership-refused filings park as owner_hold; no needs-confirmation label), with per-goal, per-run and depth caps backed by the new bounded `ai_filed_counter.py`; set `ai_filed.triage.enabled` to false for the old output exactly.
- **Decision rubric, slice 14: file triage core, pure and unwired (#999, story #988).** New library `file_triage.py`: `decide` returns arm, park or queue (never a blocking priority; login-free), a deny-list can only park, `validate_buckets` rejects any bucket at or above the human default; new `ai_filed` template block (triage on by default, buckets P2, P3, P4). Nothing calls it yet.
- **Decision rubric, slice 9: ledger pointer (#1001, part of #988).** New library `ledger_pointer.py`: an unaddressed ledger note (reserved ref `decision-pointer`) carrying only record id, question kind and how, batched to `records.pointer.max_writes_per_day` per writer per UTC day with the rest queued, a `compact_pointers` verb that folds only this writer's own old pointer lines into one rollup file, `pointer_file_count`, and a doctor readout. OFF unless `records.pointer.enabled` is true (and records and the ledger are on); closed writes zero bytes.
- **Decision rubric, slice 10: hard-stop classifier wired at Sigma's own chokepoints (#1002, part of #988).** New library `hard_stop_guard.py` with `guard`, `is_own`, `guard_issue_write` and `record_done_net`, called at the head of work commit, pr and rebase pushes, the unit-branch upkeep push, the issue release, complete, park and note writes, and `loop.py record done`; a matched class or a cannot-tell parks, a `sdlc/` or registered unit lease push and Sigma's own merge are never classified, `gates.irreversible_actions` becomes the legacy alias of the class toggles, and with `decision_rubric.hard_stops.enabled` closed (the default) every step makes exactly the calls it made before.
- **Decision rubric, slice 5: decisions store (#996, part of #988).** New library `decision_store.py`: one exclusive id-named file per recorded decision in a committed records folder, public-visibility redaction of free text, a rebuildable uncommitted index under a bounded-wait lock, a person-run archive verb, and doctor warnings above the file ceiling and for old untracked records. OFF unless `decision_rubric.records.enabled` is true; repository-based, never person-specific.
- **Hard-stop classifier: close pattern gaps (#1079, follow-up to #995).** An owned-branch push no longer hides a second class in the same command; split-flag `rm`, remote branch deletion, `git branch -D` and `find -delete` classify as destroy; quotes also redact `KEY=val` prefixes and `-p` arguments.
- **Decision rubric, slice 7: class-bound recorded permission and marker scrub (#997, story #988).** `spend_approval.check` takes `hardstop_class`: only spend is honoured (config `spend_approval.classes`, default spend, can only narrow) and any other class is DENIED with a reason; the marker may carry an optional action digest, each use is counted in `.sdlc/state/spend-approval-used.json` so a deleted audit comment cannot re-arm it, and `scrub_marker` quotes a first-line marker. No class given: output unchanged.
- **Decision rubric, slice 11: drift judge in shadow mode (#998, story #988).** New library `skills/sigma-loop/scripts/drift_judge.py` (`judge`, `verify_quote`, `ceiling_ok`) taking an injected model call; off by default, no call without a configured model and daily ceiling, fail-closed lock, own spend file, nonce-delimited documents, conflicts only with a verified quote. Cost of a real run is not yet measured.
- **Reference documents key for the reviewer brief: `context.documents` and `context.inline_max_bytes` (#993, decision rubric slice 3).** Extra repo-relative documents join the brief with a per-document present, absent or unreachable state, parent-escaping paths are refused with a reason, oversize bodies become pointers, and an explicit empty list says no documents were named. Absent key: brief byte-identical.
- **Decision rubric, slice 2: config skeleton (#992, part of #988).** New total reader `decision_rubric_cfg.py` (`load`, `visibility`, `public_repo_warning`), an OFF-by-default `decision_rubric` template block with `records.repo_visibility`, and a doctor features row; a wrong-typed value closes the whole block with a named reason.
- **Decision rubric, slice 1: measure and pin, read-only (#991).** New `skills/sigma-loop/scripts/park_mix.py` counts park events and park comments by reason class and censuses needs-confirmation issues by population (gate holds are never counted as AI-filed); `park_mix.py report <sdlc_dir>` writes nothing. Tests pin the current filing label sets. No behaviour change.
- **Decision rubric, slice 6: hard-stop classifier core, pure and unwired (#995, story #988).** New library `skills/sigma-loop/scripts/hard_stop.py`: closed classes with per-class toggles, a class registry (`register_class`), raise-only `raise_to`, `cannot-tell` on any error, own-branch carve-out (`is_own`), `is_hardstop_kind`, and scrubbed quotes. Off unless `hard_stops.enabled` is true; nothing calls it yet.
- **Decision rubric, slice 4: question-kind declaration (#994, refs #988).** New `qkind.py` (closed `QKINDS` list incl. `scope_hold` and `owner_hold`); `loop.py record <dir> <goal> parked "<text>" --qkind <kind>` appends a `sigma-qkind: <kind>` machine line to the park comment (unknown kind: exit 2, nothing recorded) and the unpark brief prefers the declared kind. Without the flag nothing changes.
- **The code-goal merge goes REST first (#895, slice 4b-1; refs #895).** `work.merge()`'s direct merge is now
  `gh_api.merge_pr_gh`: REST `PUT pulls/N/merge` with `merge_method` and the vetted head as `sha` (was `gh pr merge
  N --<m> --match-head-commit SHA`), with ONE `gh pr merge` fallback on a primary rate limit only, and only while
  GraphQL is available; never a retry. Success is ONLY a reply carrying `merged: true`: an empty, `null`,
  non-object or `merged: false` 2xx is an UNKNOWN outcome, never a landing. An unknown outcome (5xx, timeout,
  secondary rate limit, malformed 2xx, a fallback failure with no `HTTP nnn`) is never re-sent and never sent via
  GraphQL: it is read back with up to 3 REST `pulls/N` reads (5s apart, bounded 10s); MERGED lands normally
  (line gains `(outcome reconciled: ...)`), CLOSED parks, still OPEN/UNKNOWN returns `merge outcome unknown for
  PR #N (...)`, routed to `record review` (awaiting merge: the merge-reconcile pass records done if it landed,
  doctor's 3-day stuck-merge alarm if not). A definite refusal (409 head moved, 405, 401/403/404/422, a primary
  rate limit without GraphQL) parks as before, with no read. Without GraphQL (`SIGMA_GH_GRAPHQL=off` or
  `CLAUDE_CODE_REMOTE`) a required check still pending after gate()'s own 450s REST wait is NOT armed (`--auto` is
  GraphQL): `PARK: required checks still pending after 450s and auto-merge cannot be armed without GraphQL`; no
  extra wait, so the documented 22.5-minute worst case is unchanged. GraphQL available: the arm path is
  unchanged. HONESTY: D2/D3 are reachable today only where GraphQL works (`SIGMA_GH_GRAPHQL=off` exercises the
  `graphql_available()` branches); a real `CLAUDE_CODE_REMOTE` session still stops earlier, at `merge_rights`'
  GraphQL `viewerPermission` read (`PR #N opened -- could not determine merge rights`), so a cloud session
  cannot merge yet. Host cut mid-PUT: nothing is recorded locally; the lever is `loop.py record review` (a re-run
  of `work.py merge` against a PR that did merge is NOT measured and may park it). Ratchet (printed `scan()`): work.py 7 -> 6,
  TOTAL 47 -> 46. Deferred to slice 4b-2: the `merge_rights` permission read, `protection()`'s `nameWithOwner`
  read, `post_review`'s `gh pr comment`, `merge_design`'s `gh pr merge`, `close_design`'s `gh pr close`,
  `verify_merge.py` (ready/create/merge); `reviewDecision` stays GraphQL by decision; R5 `pr list --head`.
  UNMEASURED: the REST merge was never run against real GitHub or in a real cloud session; the PUT 2xx body,
  405/409 statuses and bodies, the 429 body, CLI `--match-head-commit` vs REST `sha` equivalence, merge-queue
  behaviour of the CLI fallback and real merge latency all come from GitHub docs or fakes. Measured: the new
  tests in `tests/test_gh_api.py` and `tests/test_work.py`; no timing claim made.

- **A second session's `loop.py start` no longer re-anchors a live session's run (#955).** Every
  start used to reset the one checkout-wide STATE.md run cursor, so session B's `start` voided
  session A's passing verify (`record done` exit 4, "verify evidence predates this run"), restarted
  A's `max_minutes` clock, zeroed A's `max_tokens`/`max_codex_raw_tokens` spend or handed it to B,
  dropped A's in-flight phase from every budget, and let A emit a duplicate `run_stop`. Measured
  before the fix (origin/main 66b1f1b): the 15 new tests in `test_run_cursor_955.py` failed by
  assertion; on 5f25b99 the issue's own CLI gestures printed a goal path where A had spent 1100 of
  `max_tokens 1000`, then `record done` exited 4. Now each start (`loop.begin_run`: CLI `start`,
  `run_loop`, `assign._start_drain`) also stamps a `run` block in its own session marker with the
  same instant; budget gates and the `run_stop` dedupe read the caller's own block, verify freshness
  anchors to the goal's live holder(s), and phase/spend credits go to the holders (spend naming no
  goal, or a goal no live session holds, to every live session). STATE.md is still written byte for
  byte as before, so a single loop, a goal no live session holds, and a dead session's goals behave
  as they did. `start-run` takes `--session-pid` (bare: the only live session, or none with a stderr
  line when several are live). Budgets are per session, so **N concurrent sessions may together
  spend N x each ceiling**, as N sequential runs could. Marker writers now keep every key they do not
  pass (D-1), and a credit never refreshes a marker's mtime (the lease-TTL liveness backstop).
  Measured 2026-10-10 on an Apple M1, synthetic markers, this code: a marker is 4.1 KB at 141
  credited Claude attempts and 112 KB at the 4096-attempt cap (256 KB when a Codex map is full too;
  today's markers are 42-111 bytes); one credit 0.9 ms at 141 attempts, 3.9 ms at the cap (11 ms with
  both maps full); a live-session scan (once per `done_refusal` and per credit) 0.2 / 2.2 / 10.6 ms
  for 1 / 10 / 100 sessions at 140 attempts and 1.0 / 7.4 / 70 ms at the cap; a `spend` naming no
  goal 10 / 105 ms with 10 / 100 live sessions at 140 attempts and 48 / 706 ms at the cap. Past 4096
  attempts a holder's credit refuses loudly. Not measured: a network filesystem, Linux.
  Residuals: (R1) a dead holder whose pid is reused reads live until the lease TTL (12 h default) and
  its run start keeps anchoring that goal, bounded by #498's run id and #1897's fingerprint; (R2) a
  goal in no live `in_flight` (`/sigma-goal`'s arming path, a goal after `record review`) keeps the
  checkout anchor, so a concurrent start still voids its evidence, as before; (R3) `/sigma-doctor`'s
  budget row still windows events from the checkout's latest start; (R4) crashed sessions'
  heartbeat files are still unpruned; (R5) a bare `start-run` with one live session resets that
  session even when the caller is not it, as before.

## 1.0.7 — 2026-10-11 — doctor preflight checks and small fixes

- **Doctor preflight: missing verify interpreter and branch-creation rulesets (#974).** `/sigma-doctor` now adds a
  MISSING row when the first word of `verify.command` is not on PATH (or an absolute interpreter path is not an
  executable file), and, with `work.enabled` and `gh` present, one MISSING row per ruleset that restricts creating or
  updating `<branch_prefix>*` branches while `current_user_can_bypass` is neither `always` nor `exempt` for the running account, naming the
  ruleset. Both are silent when fine; an unreadable or malformed GitHub reply gives one advisory "could not check" row.
  New `landing_preflight.py` library, plus read-only `gh_api.ruleset` and `gh_api.org_ruleset`. Commands starting with
  `cd`, variables, `~`, command substitution or shell wrappers are never checked. **Not seen live:** the real GitHub
  reply shape is faked in tests from the documented fields.
- **Per-skill smoke cards for the script-bearing skills (#1045, slice 2 of #1043).** New `evals/skills/cards/<skill>.json`
  for every skill with a `scripts/*.py|sh` file; `library` stems across them equal `test_script_help.LIBRARY_ONLY`. Only
  skills whose every gesture has a passing read-only fixture are `exercised`; the rest are `pinned` (a verbatim
  `SKILL.md` gate) and artifact producers are an existing script or `agent`. The bare `python3 evals/skills/smoke.py`
  stays red for prose-only skills until slice 3 and is not a test gate.
- **Regression mutation engine (#1056, slice 1 of #808).** New `evals/regression/mutators.py` (stdlib only):
  `python3 evals/regression/mutators.py apply <regression> --form <form> --root <dir>` breaks one named function body
  or table entry in a COPY of the tree, resolved with `ast` and never by line number. Regressions: `skip-plan-review`
  and `drop-review-recording` (form `code`), `disable-secret-scan` (`drop-pattern`, `drop-redactor-only`,
  `whole-table`, `commit-noop`), `double-context` (`words`, appends the measured words so
  `python3 evals/phase_context_budget.py` exits 1). Exit 10 anchor missing, 11 ambiguous, 12 mutation changed
  nothing, each named on stderr; `anchors` lists every anchor. Reading `drop-redactor-only` as dropping the
  `authorization-header` entry of `_SECRET_PATTERN_SPECS` is an open point for #806. One new write-surface
  inventory row (`_write_text`). Not measured: Windows, Python 3.10.

- **Live regression entrypoint, slice 1: refusal ladder, NOT RUN rows, credential-safe logging (#884, refs #810).**
  New `evals/regression/live.py` (stdlib only). Run bare it exits 2 with one `live.py: REFUSED [no-credential]: ...`
  line on stderr, nothing on stdout, and one `sigma.regression-result/v1` NOT RUN row under
  `<repo root>/.sdlc/eval/results/` (anchored to the repo root, not the cwd; `--results-dir` overrides). The
  ladder is `no-credential`, `no-opt-in` (`SIGMA_REGRESSION_LIVE` in 1/true/yes/on), `no-cap` (dollars, from
  `--cap-usd`/`SIGMA_REGRESSION_CAP_USD`, optional `--belt-usd`), `unsupported-platform`, `pull-request-event`,
  `subscription-in-gated-mode` (gated = `CI`, `GITHUB_ACTIONS` or `--release-gate`); a run that passes all of them
  ends in the terminal `REFUSED [not-implemented]`, exit 2, never a silent exit 0. **The module starts no model in
  this slice** (AST tests ban process-spawning imports and calls; a fake `claude` on `PATH` is never run). Held
  credentials are redacted by exact value (raw, quoted, url-quoted, base64; values under 8 characters are not)
  before the shared scrubber. Deviation from the #810 design's "every log line through the scrubber": the
  scrubber is not run over a whole line because its `credential-assignment-suffix` rule rewrites the fixed
  `[no-credential]:` prefix; lines are fixed text plus a processed variable part. Row schema is a contract for
  #819/#820; on a NOT RUN row `cost` is null and `representative` is false, and a reader summing spend must skip
  null-cost rows, never count them as zero. Not exercised: Windows and the real hosted-runner behaviour.
  Measured: the 119 cases in `tests/test_regression_live.py` pass on Python 3.9; no timing claim made.
- **`github/process` variant in the onboarding control (#878, slice 4 of #809).** `tools/onboarding_control.py`
  drives Sigma's own writers end to end (phase boundaries, plan-review, a negative probe that must be
  refused with no PR in the fake store, a test-first red-then-green leg, the review chain with `post-review`,
  merge, done), builds a record with `evals/regression/record.py` and judges it with `check.py`: GREEN, or
  `RED at assert:<first failing property id>`. It is in the default `--variant all`; `--mode local --variant
  process` exits 2; it requires `python3 -m pytest` and exits 2 with `precondition missing` without it.
  `record.py` now records the plan-review gate's `pass`/`warn` as `approve` (`block` and unknown words verbatim;
  owner ruling 2026-10-10). The fake gh now models a field-only `POST` to issue comments. Measured on one macOS machine:
  the variant alone about 35 s, the whole plain gesture about 125 s; no CI figure.

## 1.0.6 — 2026-10-10 — branch upkeep (opt-in; off by default)

- **Upkeep part B, slice 10: Level 2 end to end against a fake (#951).** A new library, `feature_upkeep_level2.py`, runs eligibility and limits (protected paths, structural and merge-commit stops, file, hunk, line, stop and attempt limits), a plain export of the stopped tree, the capped resolver through the launcher, an engine-side write-back that refuses leftover markers, the level-2 stamp, the existing proof gate, the reviewer, and the existing atomic backup push; attempts and charges are recorded. Off by default and reachable only with the upkeep gate open, `conflicts.resolve` set to `agent` and a plan factory the shipped engine does not set, so with the gate closed every existing path is unchanged. The chat `--rebase` prompt and unit-lock bound change under the gate only (provisional). No real model call was made: every test drives a fake executable, the model flags beyond the confirmed table stay UNVERIFIED, and the limits are provisional and unmeasured.
- Upkeep part C, slice 10: chat `--unsafe-merge` routes through the landing engine and the unit approval when unit upkeep is on, records the requester and maps every engine outcome to a reply; closed gate unchanged; threat-model row TM-14 rewritten (#939).
- **Upkeep part B, slice 9: the independent reviewer route (#950).** A new library, `feature_upkeep_review.py`, with no caller yet and off by default. It runs a second headless session through the resolver launcher with a brief of base, ours, theirs and resolved contents and no resolver transcript, refuses the inline and subagent mechanisms, accepts only a strict verdict object (anything else, an unreadable reply and a timeout are block), neutralises the reasons, runs the leak gate over the brief, writes a write-once manifest under its own unit-keyed store with a pruner, and rejects a verdict when the tree moved. It can only add a refusal. The route is labelled verified false; it was run only against a fake command, never the real one.
- **Upkeep part B, slice 8: the resolver launcher (#949).** A new library, `feature_upkeep_launcher.py`, with no caller yet and off by default. It runs one capped headless session with an environment built from nothing, the prompt on stdin, only confirmed flags (the rest are labelled UNVERIFIED and refused), a group kill at the wall clock, a before-and-after hash of the directory, and charging: a normal run its metered cost, a killed or unmetered run the full per-run cap. Tested only against a fake executable; no real model call was made. `bounded_run.run_group` gains an optional `stdin_path`; the model SDK module joins the no-network list.
- Upkeep part A, slice 6 wiring: the pass re-reads tips, uses the engine runner and hooks policy, writes acks, limits re-anchoring, skips deleted goal branches and writes the ledger note (#1016).
- Upkeep part A, slice 8: user documentation and config reference for the scheduler, backups, restore and prune, the opt-in audit across every entry point, and one recorded local end-to-end run on a scratch bare remote (#924).
- Upkeep part A, slice 7: the scheduler, the detached bounded job, outcome notes and the doctor rows (#923).
- Upkeep part C, slice 5: read-back classifier and pending-landing record (#936).
- Upkeep part C, slice 8: the landing engine's front half, `feature_land.py land <unit>`, ends in a rehearsal and never merges (#937).
- Upkeep part C, slice 8: `feature_land_approval.peek` checks a unit approval without consuming it (#937).
- Upkeep part C, slice 8: the PR-creating writer and the scratch-worktree removal are registered in the write surface (#937).
- Upkeep part C, slice 9: the landing engine's back half, `feature_land_merge.py`, behind the upkeep gate and the explicit `--merge` flag: the guard as the last gate, a pending record before the call, a head-pinned merge, a read-back, record once and a branch-existence check; `verify_merge.py` maps engine outcomes only while the gate is open (#938).
- **Upkeep part B, slice 5: a changelog-only unit conflict is resolved by the heading-aware union (#947).** Behind the
  existing upkeep opt-in and `conflicts.resolve` set to `mechanical` or `agent` only, and with no model call. A unit rebase
  that stops on a conflict in the changelog alone is resolved, checked (no edit outside the file, no new marker or
  whitespace finding, every original commit accounted for, then the verify command), stamped with the original author kept,
  continued with repository hooks pointed away, and pushed only through the one atomic backup push; any refused check parks the
  unit instead, and a resolved replay is never pushed without a backup ref. After the push the acks of the original commits
  are recomputed for the replayed ones into a per-machine runtime file the ack reader unions in (the tracked store is never
  edited), the resolution record and ledger note are written, and a prior finding gets the record before it is closed. The
  guard budget refusal now names `SIGMA_WATCH_CALL_TIMEOUT` and its current value as the operator's lever. With the opt-in
  closed every existing path is unchanged.

- **Upkeep part B, slice 6: unit conflicts are parked, with one capped finding per conflict (#946).** Behind the
  existing upkeep opt-in only. A unit rebase that stops on a conflict nobody resolves now ends with the new `parked`
  outcome: nothing is pushed, a capped brief (files, commits, bytes and time; no network call; marker strings and kit paths
  neutralised) is rendered before the scratch worktree is dropped, and one finding is filed per conflict rather than per
  branch tip. The filing helper gains a no-goal path with a scoped idempotency key that looks up no unit from a goal, makes
  no metered classification, writes an unaddressed ledger note and tells no owner. The filed store keeps park slots as a
  record with issue number and a reused flag, a later clean pass comments then closes the finding through `gh_api`
  (never a reused one, never one a live slot still points at), and the doctor shows an age row from the park's own marker.
  With the opt-in closed every existing path is unchanged.

- Upkeep part C, slice 3: test substrate for REST merges (#935).
- **Upkeep part A, slice 6: the pass under the opt-in (#922).** Behind `upkeep.enabled` only; closed means
  every path is unchanged. The pass module gains the engine runner settings (no prompt, no editor, no ref
  updates by rebase, no signing, per-verb timeouts), the hooks policy (off for replays and clean pushes, on
  after a resolved conflict), the tip re-read with at most two restarts, the per-machine acks file, the
  re-anchor limit, the skip reason for a goal branch deleted after its pull request merged, and unaddressed
  ledger notes written in-process. A goal cut from a unit branch records the tip it was cut from, and a goal
  rebase replays with `--onto` from that tip (goals without a record replay the old way). The attended
  rebase door takes the unit lock in its caller and pushes with a lease on the exact tip it saw. With the
  gate open, picking such a goal makes one extra read.
- **Upkeep part C, slice 7: cross-repo unit check (#934).** A unit-keyed sibling lookup
  (`cross_repo.unit_sibling_check`) and its guard (`work.unit_sibling_guard`, registered in the
  enforcement table). It refuses a landing while another repository's half of the unit has not landed,
  and when the lookup cannot answer. Read-only, inert while the upkeep gate is closed, and nothing
  calls it yet.
- **Upkeep part B, slice 3: the proof gate's checks (#944).** A new library, `conflict_proof.py`, holds the checks that
  decide whether a machine-resolved unit rebase can be trusted, as pure functions that each return named refusals:
  a scoped conflict-marker and whitespace scan, a stage-0 baseline and per-path line-multiset comparison, commit
  pairing by stop record and authorship key that parks on ambiguity, and a fail-closed Python test counter. Nothing
  calls it yet, so nothing changes while the upkeep gate is closed.
- **Upkeep part B, slice 4: the stamp and the resolution record (#945).** A new library,
  `feature_upkeep_resolution.py`, with no caller yet. The stamp is one lowercase body trailer
  (`sigma-resolution: <level> <run id>`) built after a blank line so the pull-request arrival
  classifier still reads the title, and it carries no number, no closing keyword and no registered
  marker. The stamping commit is made at the stop with the original author name, email and date
  kept (a plain commit loses them; an authorship comparison refuses it), and `rebase --continue`
  keeps it unchanged. Measured: the continuation runs only two commit hooks and never signs, and
  the engine commit runs the same two. The record store is atomic, refuses symlinks and is pruned
  by age; one unaddressed ledger note and an optional finding comment follow. Off by default.
- **Upkeep part B, slice 2: a heading-aware CHANGELOG union, off by default (#943).** `work.py` gains
  `_union_headed`, a sibling of `_union_diff3` (left byte-identical): on a conflict where both sides
  only inserted, an entry added under `## Unreleased` stays under it when the base side cut a version
  heading at the same point, instead of landing under the version just cut. Every other shape (a
  bracketed or unknown heading, a link footer, a heading on the unit's side) parks as before.
  `work.rebase` reads the upkeep gate and passes the sibling to `_union_rescue` only while
  `upkeep.enabled` is true and `conflicts.resolve` is `mechanical` or `agent`; with the gate closed the
  in-pass goal replay, `ensure_fresh` and the merge gate's BEHIND remedy behave exactly as before.
- **Upkeep part A, slice 3: drift measure, per-unit state and the due rule (#919).** Two new
  library modules, `feature_upkeep_drift.py` and `feature_upkeep_state.py`. The first counts
  pull-request arrivals on a base branch and on a feature branch by author date over a bounded
  first-parent walk, derives the drift threshold from the window and burst rates and clamps it, and
  answers UNKNOWN, never zero, when the walk cap is hit, git fails, the repository is shallow or
  commits exist but none classify. The second keeps one atomically written state file per unit
  (unreadable state reads as overdue) and the due rule: a cooldown since the last attempt, a backstop
  since the last success and a longer backstop for dormant units; an attempt that cannot be recorded
  never starts a pass. Both take the settings of the upkeep gate, a growth disposition records the
  retention rule for the new store, and nothing calls them yet, so there is no behaviour change.
- **Receipt-key parity under the upkeep gate (#932, upkeep part C, slice 4).** One owner-id rule, the unit's
  branch, through a new shared helper in merge_observation.py. While the upkeep gate is open the
  unit-completion observer keys a landing by the branch like the rebase landing helper, so one landing
  is recorded once; a landing already recorded under the bare unit key keeps that key. With the gate
  closed nothing changes.
- **Shared "landed" predicate (#930, upkeep part C, slice 1).** New feature_landed.py: one function that says whether a
  unit's tip is landed on a base, as a structured verdict (LANDED, NOT_LANDED or UNKNOWN, with how, the base sha, the
  pull request and the merged head). Ancestry is checked first through an exit-code-preserving bounded runner, then a
  separate head-aware merged-pull-request read (paged, bounded, truncation never read as "none"); anything it cannot
  prove is UNKNOWN. Also a repository-slug helper that checks the remote names the same repository. The drift watcher
  adds an optional landed field only while the upkeep gate is open; with the gate closed nothing changes.
- **GitHub write plumbing in gh_api (#931, upkeep part C, slice 2).** New REST-only helpers with no caller yet: a pinned merge that requires an explicit method, repository and 40-hex head pin, commit parents, branch rules, repository settings, a typed non-draft pull request create, and a bounded runner that keeps the exit code and failure class. The landing writer joins the receipt allowlist; the doctor row and the cloud-sessions page name the degraded features. Inert unless the upkeep gate is open.

- **Backup refs for a rewritten unit tip: create, restore, prune (#921, upkeep part A, slice 5).** With
  `upkeep.enabled` true, the pick-time rebase pass now keeps the old tip of a unit branch as
  `refs/sigma/backup/<unit>/<UTC stamp>` in the same atomic push as the leased update (both refs land or neither; a
  name collision is refused, and a unit name over 220 bytes is refused as `name-too-long` before the replay). With it
  off the push is byte for byte what it was. New `feature_backup.py` also holds a `restore` command, leased on the tip
  you state, and a `prune` command that keeps the newest 5 backups per unit and removes only those older than 14 days,
  by exact prefix, with the `--delete` flag and one lease per ref; both are `feature_rebase.py` verbs behind the gate
  (exit 3 while it is closed). `backup.former_prefixes` is a new key that ships empty. The never-delete guard pins the
  two new sites, the write-surface inventory gains four rows, and the deletion rule (section 13b of the branching
  model), the README and the enforcement table carry the exception. Nothing prunes by itself yet.
- **Shared verify runner and unattended git runner (#920, upkeep part A, slice 4).** New bounded_run.py:
  a command run in a process group of its own under a wall-clock budget, the whole group stopped
  (SIGTERM, then SIGKILL) on overrun or when a stop file appears, a lifeline that stops the tree if the
  caller itself is killed, bounded output, a distinct no-command outcome, and a refusal unless the checkout
  is a scratch worktree with the git-local shell-command trust. New unattended_git.py: the rebase engine's
  runner contract with no prompts, editor or askpass helper, signing off, a hooks policy, a fetch that
  leaves the fetch record alone and starts no maintenance, and a required time limit per git verb. The
  doctor gains a bounded local-probe helper. Nothing calls any of it yet and `feature_sync._run` and the
  doctor's `_real_run` are unchanged, so there is no behaviour change.
- **Never-delete guard and write-surface ratchet widened ahead of backup refs (#918, upkeep part A,
  slice 2).** The guard now also flags `git push -d`, colon-empty and backup-namespace refspecs, a
  REST `DELETE` in any spelling, `update-ref -d`/`--delete` and `gh_api` delete helpers, and its
  exact-site pin grows by one reviewed site (`gh_api.py` `remove_label`, a label delete). The
  write-surface scanner now classes a push-scoped `--delete`, colon-empty or forced refspec as
  destructive and sees `update-ref --delete`, `--method=DELETE`/`-XDELETE` and the `gh_api` write
  helpers by name. One pinned sentence states what the guard enforces about `refs/sigma/backup/`.
  No inventory row changes and no runtime behaviour changes; nothing calls the new rules yet.
- **Upkeep gate, off by default (#917, upkeep part A, slice 1).** New `feature_upkeep.py`: the one
  total reader of a new `upkeep` config block (it never raises, `enabled` must be the JSON boolean
  `true`, and any invalid key closes the whole block), a machine opt-in variable `SIGMA_UPKEEP_JOB`
  (exactly `1`, plus `ledger.enabled`), and an entry-point decorator. The shipped config template
  gains a disabled `upkeep` block with notes, and a recording-trap test proves that while the gate
  is closed nothing is spawned, fetched, sent to a model or written. Nothing calls the gate yet, so
  there is no behaviour change; existing projects do not receive the block, and the pick-time switch
  `work.rebase_upkeep` is untouched.

- **`sigma-prd-intake`: a PRD door into the Dossier pipeline (#822, refs).** A PRD file of any
  shape becomes one cited Dossier per business outcome plus one `epic` umbrella. Every answer needs
  a verbatim PRD quote (>= 20 chars; the check proves it exists, not that it supports the answer);
  silent, vague or contradictory answers become `open_` questions; a repository source file is
  refused as the PRD. `dossier.py` gains an additive `prd_source` (a `### Source` block after the
  fence; output byte-identical when absent). Not built: stdin/issue-number PRDs and the fast lane,
  so #822 stays open. Measured: the new tests in `tests/test_prd_intake.py`; no timing claim made.
- **The design-PR list and the review gate's CHANGES_REQUESTED half go REST first (#895, slice 4a-2 PR B; refs
  #895).** `work._find_design_pr` (merge_design / close_design) reads `gh_api.open_prs_for_head_gh` (list,
  `pulls/N`, `pulls/N/files`; ONE `gh pr list` fallback built in `gh_api`), and `work.review_gate` reads
  `gh_api.pr_changes_requested` (`pulls/N/reviews`, ONE `gh pr view --json reviews` fallback). `reviewDecision`
  stays one GraphQL `gh pr view` (REST cannot derive APPROVED) and `_unresolved_threads` stays GraphQL; the
  residual read is skipped when GraphQL is unavailable. THREE BEHAVIOUR CHANGES: (1) `require_review: changes`
  now fails CLOSED on an unreadable reviews read (it used to return pass); (2) in changes mode an unreadable or
  unavailable `reviewDecision` no longer returns pass and skips `_unresolved_threads`, which now still runs;
  (3) a CHANGES_REQUESTED followed by a COMMENTED from the same reviewer now blocks (stricter than
  `latestReviews`). Approval mode with GraphQL unavailable still parks, even with a `sigma:approve` comment (a
  known limitation). Fail closed: a design list of 30 or more rows, a non-list or blank body, a malformed
  detail or fallback row, an unknown review state, a full review page at the 10-page cap and a decisive review
  without `submitted_at`/`id` all raise; only a genuine `[]` is "no PR". Known divergence: `head=<owner>:` hides
  a fork PR from another owner (DERIVED), where the old list showed it and the identity check refused it. Also
  fixed: the `[:120]` slice in two `gh_api` error messages cut a tuple, not the string. Costs: design 1 + 2N
  calls, reviews `floor(n/100) + 1`. MEASURED: `{owner}` expands inside the query string from the cwd, and list
  rows carry null `mergeable`/`changed_files` while `pulls/N` carries them. DERIVED/UNMEASURED: review and files
  shapes and ordering, DISMISSED, the 429 body, any cloud run, latency. Ratchet 48 -> 47 by the printed
  `scan()` (work.py 8 -> 7). Remaining on #895: R5, writes (4b/4c). Verified with injected-runner tests only.
- **The merge gate and doctor's landing-PR row go REST first (#895, slice 4a-2 PR A; refs #801).**
  `work.gate()` (R1) now reads `gh_api.view_pr_gh` with two new whitelisted fields, `mergeable` and
  `mergeStateStatus`, then the new `gh_api.pr_check_rollup_gh` (check-runs, then commit statuses) for exactly
  the pull's own head; doctor's `_landing_pr_unverifiable` (R10) uses the new `gh_api.open_pr_for_branch_gh`
  and reads the rollup only for a CONFLICTING PR. One GraphQL fallback each (`gh pr view` / `gh pr list`,
  built inside `gh_api`), on a rate limit, 5xx or transport failure only, never in a cloud session. Fail
  closed: an absent or unrecognised `mergeable` / `mergeable_state` is an error, never CLEAN or BEHIND (BEHIND
  force-push-rebases); `mergeable_state: unknown` reads UNKNOWN; a completed check run with no conclusion, a
  truncated page (paged by `total_count`, capped at 10 / 5 pages) and a missing `statuses` list are errors; a
  fallback rollup for another head is refused. The gate keeps its posture (park), doctor its (no alarm; an
  unread rollup is never an empty one). The rollup read is retried on the gate's UNKNOWN budget for
  transient failures only, so one 502 in a cloud session does not park, while a permission 403 parks at once.
  Stated precedence change: a rollup still unreadable after its retries parks `could not read PR state` and
  hides STALE HEAD, UNKNOWN, CONFLICTING and BEHIND (a BEHIND PR then parks instead of rebasing; still fail
  closed). Costs (derived, not timed): 3 REST calls per clean gate round against 1 GraphQL call; with the
  breaker open, 2 GraphQL calls per round, not 1; doctor 2 calls per open unit, 4 if conflicted. MEASURED:
  orchestrator parity on 25 PRs (`mergeable` true/null and `mergeable_state` blocked/unknown agree 25/25;
  check-run names/states 25/25; `detailsUrl` on 2 PRs / 7 runs) and kubernetes/kubernetes statuses (2 PRs).
  UNMEASURED: `mergeable: false`, six `mergeable_state` values, the in-progress check-run shape, the first-GET
  null rate on open PRs, a real 429, latency, any cloud-session run, shape mixing across rounds, the
  `checks:read` 403, and GraphQL's EXPECTED contexts (required status contexts not yet reported), which REST
  `commits/<sha>/status` never returns, so a BLOCKED PR waiting only on one parks instead of arming (fails
  closed). R4 decided, not changed: under `require_review: approval` the `gh pr view --json
  reviewDecision,latestReviews` read stays (REST cannot derive APPROVED, MEASURED), so approval mode parks in a
  cloud session, never passes; under `changes` a failed read still passes and skips the CHANGES_REQUESTED and
  unresolved-thread checks (unchanged blind spot; only a `sigma:block` comment still blocks there). Ratchet
  50 -> 48 by the printed `scan()` (work.py 9 -> 8, doctor 6 -> 5). Remaining on #895: PR B (R9 design-PR
  list, R4's `latestReviews` half), then R5; `_unresolved_threads` stays GraphQL; PR writes are 4b/4c.
  Verified with injected-runner tests only; no live GitHub or cloud-session run.
- **Seven PR READ sites go REST first (#895, slice 4a-1; refs #801).** New `gh_api.view_pr_gh` (a REST
  `pulls/<n>` read, plus paged `issues/<n>/comments` for the marker scan) and `gh_api.pr_for_branch_gh` (one
  REST `pulls?head=<owner>:<branch>` read) replace `gh pr view` in `work.merge_rights`,
  `work._comment_directive`, `work.post_review`, `work._open_pr_refusal`, `work._pr_merged`,
  `doctor._stray_commits_after_merge` and `rebase_brief.pr_description`. Same fallback policy as the issue
  reads: at most one `gh pr view` fallback, only on a rate limit, 5xx or transport failure, never in a cloud
  session or with `SIGMA_GH_GRAPHQL=off`, never retried; issue and PR reads share one breaker and one
  bounded log. Each site keeps its posture on the REST and the fallback path alike: merge rights, the
  marker scan and `_pr_merged` fail closed, `post_review` parks, `_open_pr_refusal`, doctor and rebase_brief
  fail open. A fallback `gh pr view` that exits 0 with empty, non-JSON, non-object output, or an object
  missing a requested field, raises (never reads as an empty PR, which would mean "not a fork" and "no
  comments"). The field mapping is a closed
  whitelist (an unmapped field is refused before any call); a deleted fork reads as cross-repo; a comment
  list over 3000 raises and parks rather than truncate. Parity is UNMEASURED against live gh (the mapping is
  derived from GitHub's documented shapes). Named differences: the marker scan costs `2 + floor(n/100)` REST
  calls (was one GraphQL call); bot logins stay REST-spelled `x[bot]` on both sides of the same-author
  comparison; doctor's `head=<owner>:` lookup cannot see a fork PR on a same-named branch and assumes gh's
  open-first preference; a REST pull with no `auto_merge` key makes `finish`'s open-PR refusal fail open (a
  minor loosening on a reply GitHub is not known to send). The direct-`gh` ratchet drops from 57 to 50 sites
  (measured by `scan()`: work.py 14 -> 9, doctor 7 -> 6, rebase_brief 1 -> 0; the two small adapters that wrap `gh api` use a `_GH` alias, which the ratchet's rule 3 does not count by construction, so counted by intent the total is 52). Still open on #895
  after this slice: `reviewDecision` (R4), the sibling and design-PR lists (R5, R9), every PR write (W1-W8,
  including `--auto`) and the GraphQL review-thread read (the merge gate R1 and doctor's landing-PR list R10
  moved in slice 4a-2 PR A, above). Verified with injected-runner
  tests only; no live GitHub or cloud-session run.
- **Seventeen issue WRITE sites go REST first (#895, slice 3a; refs #801).** Comment, create, edit body, close,
  add/remove label and add-assignee now call new `gh_api` helpers (`comment_issue`, `create_issue`,
  `edit_issue`, `close_issue`, `add_labels`, `remove_label`, `add_assignees`) through `GitHubSource._issue_*`
  wrappers. Sites: `dossier`, `blockers`, `promote`, `unpark` (2), `assign`, `triage` (3) and in `sources.py`
  `release` (2), `complete`, `append_to_body`, `create_dependency` (3) and the priority-label mirror (add plus removes); each
  keeps its failure arm, return value and message. Fallback policy, one table in code (`gh_api.WRITE_POLICY`):
  a REST write falls back to the matching `gh issue ...` at most once and is never retried; a primary rate
  limit falls back for any write, a 5xx only for idempotent writes (add/remove label, close, edit body,
  add-assignee), and a timeout or transport failure after send, a 5xx on a comment or create, 401/404/422,
  permission 403, a secondary limit, a proxy block, a refusal and anything unparsed never do; none in a cloud
  session or with `SIGMA_GH_GRAPHQL=off`. Writes are classified from the status and gh stderr only, never from
  the message that embeds the body, and use the shared fallback log but never the read breaker. `feature:*`
  labels are refused before any create or add-label unless they exist (a REST lookup that fails also
  refuses). Label minting divergence, accepted and pinned: REST can create a missing non-feature label
  (`priority:P*`, triage's arbitrary add-label) where `gh` failed. `@me` assignees resolve through one
  `GET user`; if that is refused (403), nothing is sent and `gh` is not tried; team slugs and silently
  dropped assignees are refused. `remove_label` still ignores a 404, now matched on the status alone (a
  vanished issue is swallowed like an absent label). NOT atomic: the priority-label mirror is now add then
  one remove per stale label, sequentially (was unordered parallel); a failed remove leaves two priority labels,
  and the loop retries it after a demotion but never removes the stale lower label after a promotion.
  Lifecycle label swaps are unchanged (still one GraphQL document, so still unavailable in a cloud session).
  The direct-`gh` ratchet drops from 74 to 57 sites (measured by `scan()`); `docs/launch/write-surface.json`
  was regenerated, and its scanner cannot see a write made through a `gh_api` helper. Still open on #895:
  `note()` (its owner-accepted duplicate-on-retry ruling conflicts with the no-retry rule), every
  `label create`, lifecycle swaps, board and PR writes. Verified with injected-runner tests only.
  Unmeasured: REST label auto-create; that a primary rate-limit rejection never partially executes a write;
  exact 404 bodies; secondary-limit wording; assignee drop behaviour and `GET user` cost; per-write request
  counts and latency against `gh issue ...`; a real cloud session.
- **Ten `gh issue list` reads go REST first (#895, slice 2c; refs #801).** New `gh_api.list_issues_gh`: a
  paged REST list (newest created first, like `gh issue list`), then at most one `gh issue list` fallback
  on rate limit, 5xx or transport errors, never in a cloud session, never on client errors or a bad page
  (empty, malformed or non-list output is an error, not an empty board). Sites: `auto_unpark` (2),
  `reconcile` census, `assign._active_members`, `doctor` (6, plus its census read); each keeps its fail-open
  arm, and a failed `auto_unpark` read still can never remove a label. Breaker and log are shared with
  `read_issue` when an `sdlc_dir` exists (so a rate-limited census can open the breaker for single-issue reads); doctor stays read-only and writes neither. The direct-`gh` ratchet
  drops from 84 to 74 sites (measured by `scan()`). Verified with injected-runner tests only. Unmeasured: a
  real cloud session; a 5000-cap board read is up to 50 sequential REST requests per read and per
  reconcile census tick (derived, not measured, against `SIGMA_WATCH_CALL_TIMEOUT` 120 s); doctor latency
  (~45 s per site, ~135 s multi-state, derived from the 15 s timeout); gh's newest-created default order
  (assumed, not re-verified); GraphQL points saved (#1829's figure, not re-measured).
- **Regression checker (#877, slice 2 of #870).** `python3 evals/regression/check.py <record> <properties.json>` reads one
  `record.py` record and prints `PASS`, `FAIL` or `NOT EVALUABLE` per property (outcome, process, cost, quality, safety
  families, listed in `evals/regression/properties.json`). Exit 0 when every property passes (a soft `NOT EVALUABLE` is
  allowed); exit 1 on any `FAIL` or any hard property whose source stream is absent; exit 2 refuses a broken input
  (unreadable or malformed record, wrong schema, malformed property list) so it is never read as a regression. Process
  properties read INTERNAL action-log rows only; a property naming an agent-writable kind is refused. One recorded run and
  three mutated copies (plan-review verdict, one phase end, review marker each dropped) are committed under
  `evals/regression/fixtures/` as controls of the checker itself. Honest limit: the evidence is call-existence from a
  synthetic run, nothing here was measured against a live run.
- **Regression record builder (#874, slice 1 of #870).** `python3 evals/regression/record.py build <run_dir>` writes one
  `sigma.regression-run/v1` JSON record from a run's plan, research, plan-review verdict, verify state, journal, action log,
  review evidence, commit order and per-phase tokens. Action-log rows are filtered by the plugin's own `actionlog.INTERNAL_KINDS`
  (imported, never copied); each stream carries `source` and `present`, and a run directory with absent streams still builds.
  Phase ends are recorded as `call-existence` evidence only, and the record says so. Nothing is posted or run against a
  model; read cost is linear in journal and log size and was not benchmarked.
- **Ten more `gh issue view` reads go REST first (#895, slice 2b; refs #801).** `auto_unpark`, `blockers`,
  `promote`, `unpark`, `reconcile` (3 sites), `triage` (2) and `brainstorm` now call `gh_api.read_issue`
  (same fallback policy as slice 2a; each site keeps its own failure arm). `to_gh_shape` gains `number`
  and `title`, and reports a merged PR (REST `closed` + `pull_request.merged_at`) as `MERGED`, so a
  merged-PR blocker still reads resolved. `triage._resolve_missing_picks` and `brainstorm` have no
  `sdlc_dir`, so they write no breaker or log. The direct-`gh` ratchet drops from 94 to 84 sites
  (measured by `scan()`). Live read on 2026-10-10 of merged PR #928: `state closed`, `state_reason null`,
  `pull_request.merged_at 2026-10-09T17:46:12Z`. Verified with injected-runner tests. Unmeasured: a real
  cloud session, bot-author spelling beyond one public sample, call counts at scale, `unpark` latency on a
  comment-heavy issue, and an old closed issue with a null `state_reason`.

- **`python3 evals/golden/verify.py` (#881, slice 1 of #873).** Checks every golden task under `evals/golden/` (hashes, origin, hidden tests red on the start tree and green on the reference, reference diff against `allowed_paths.json`, optional naive patch). No tasks ship yet: with none it exits 0 and says `nothing verified`. CI runs it after the quality gate.

## 1.0.5 — 2026-10-09 — REST-first issue reads, a verify fix, and faster CI

- **CI runs the suite in parallel.** The one leg that runs on a PR (macOS 3.12) installs `pytest-xdist` and runs `pytest tests/ -n auto`: 21 min measured on a runner (PR #925) against 47-64 min serial. `workflow_dispatch` takes a `full` input (default true); `full=false` runs only the PR leg on any ref.

- **`sources.py` issue reads go REST first (#895, slice 2a; refs #801).** The seven reads
  (`fetch_comments`, `release`, `complete`, `fetch_author`, `fetch_body_labels`,
  `fetch_comments_strict`, `append_to_body`) now call `gh_api.read_issue`: a REST GET, then at most one
  `gh issue view` fallback on rate limit, 5xx or transport errors, never on client errors, a proxy
  block, or in a cloud session. A breaker (`.sdlc/state/gh-rest-breaker.json`, 3 failures, 300 s
  cool-down via `SIGMA_GH_BREAKER_COOLDOWN`) and a 200-entry fallback log (`gh-fallback.json`, no error
  text) are written only with an `sdlc_dir` and are #708 symlink-vetted. The strict comment read now
  reads every page instead of one `gh` call. The direct-`gh` ratchet drops from 101 to 94 sites
  (sources.py 35 -> 28, measured by `scan()`). Verified with injected-runner tests only. Unmeasured:
  real 429/403/5xx and transport stderr wording (inferred), any live cloud run, and live request
  cost. Measured once on a public bot-filed GitHub Skills exercise issue on 2026-10-09: issue author gh
  `app/github-actions` vs REST `github-actions[bot]` (mapped); comment author gh `github-actions` vs
  REST `github-actions[bot]` (not mapped yet); REST comment `node_id` equals gh's comment `id`.

- **CI no longer runs on every merge to `main`.** The workflow triggers are now `pull_request` (macOS 3.12, in parallel), the weekly schedule (full matrix) and `workflow_dispatch` (full matrix, on demand). A merge to `main` used to start a second full macOS run of code its PR had just tested.

- **Verify no longer fails a plan that selects a whole test file containing an expected failure.** The planned-tests check required every selected test to print `PASSED`, so a single `XFAIL` made `loop.py verify` exit 1 with "planned tests did not all pass" while the suite was green, and the resulting plan edit voided plan-review. `XFAIL`/`XPASS` now count as accounted for; `SKIPPED` still does not, and the error names the first unaccounted tests.

## 1.0.4 — 2026-10-09 — GitHub GraphQL capability check (cloud sessions, slice 1)

- **GitHub GraphQL capability check, detection and reporting only (#801, slice 1).** New
  `gh_api.py` (capability check plus a REST issue/PR helper nothing calls yet), a third proxy shape in
  `gh_session.graphql_unavailable`, an advisory `/sigma-doctor` row naming the features turned off, and
  a no-new-direct-`gh` ratchet test. No caller is migrated and cloud-session support is not claimed;
  migration is in follow-ups. See [cloud sessions](docs/cloud-sessions.md).

## 1.0.3 — 2026-10-08 — Codex-only autonomy parity

- **Codex autonomy parity (opt-in, #823).** A Codex-only supervised runner checks the enabled
  plugin's exact install, uses `codex exec --approve-for-me`, excludes duplicate Codex workers,
  bounds captured output, and handles child exit status alongside quota/stop text. Optional
  Codex review and model-selection overrides leave Claude's existing route untouched. See
  [the safe migration sequence](docs/codex-autonomy.md). The synthetic controls and independent
  review passed; a full Codex goal-to-merge run and actual quota exhaustion are not yet measured.

## 1.0.2 — 2026-10-07 — a page on running the loop unattended

- **Running unattended.** New `docs/running-unattended.md` records the permission setup a headless or overnight run needs, what was observed (the `$PPID` gesture is denied under `acceptEdits`), the workaround, and what is still open (#721). Documentation only; no code change since 1.0.1.

## 1.0.1 — 2026-10-07 — the opt-in spend-approval marker and the partial-park self-heal

- **Spend approval (opt-in).** `loop.py spend-approval <dir> <goal> --action "<step>"` is an audited, single-use exemption from the loop's "never run an irreversible or expensive action unattended" park. It is honoured only when `spend_approval.enabled` is true (off by default), the issue's first body line is exactly `sigma:spend-approved=<label>`, the issue author is in `spend_approval.approvers` and is OWNER, MEMBER or COLLABORATOR, and an audit comment posts first; anything else parks as before. It is a per-use go-ahead, not a dollar cap, and a loop under the operator's own login could write the marker itself (the audit comment is the trace), and the author check is on who opened the issue, so any repo writer can add the marker to an approver's issue (#722).
- **Partial park swap self-heals.** A park whose label swap added `sdlc:parked` but failed to remove `sdlc:goal` now repairs the goal+parked contradiction instead of leaving it for triage; the repair uses the same GraphQL budget whose exhaustion usually caused the failure, so expect a few seconds of backoff (#722).

## 1.0.0 — 2026-10-07 — the first public release

Sigma Loop 1.0.0 is the first public release: guardrails and an overnight autopilot for an AI coding agent,
run from your backlog on GitHub (issues and a Projects board) or from local goal files.

- A seven-phase SDLC for every goal: goal, research, plan, plan-review, implement, review and retrospective.
  Plan-review is an adversarial review of the plan before any edit.
- In the autonomous loop the phases are checked, not just asked: `loop.py record done` and `work.py merge` refuse
  a goal unless the action log shows research, plan, an approved plan-review bound to the plan's bytes, implement,
  an approved review and retro (`gates.phase_record`, on in a fresh `/sigma-init`). The record proves the phases and
  verdicts were recorded in order, not that the work was good; interactive work outside those commands is not gated.
- `/sigma-loop` drains a backlog autonomously with fresh phase agents, one worktree, branch and verified pull request
  per goal; `/sigma-goal` runs one goal with an approval gate at each phase boundary; `/sigma-doctor` checks the
  setup and prints the fix; `/sigma-init` and `/sigma-setup` scaffold and adopt the project layer.
- Work is tracked where it already lives: the `sdlc:*` label model on GitHub issues and a Projects board, plus a local
  action log (`/sigma-log`, `/sigma-status`) and one renderer that builds every status line.
- Supported at launch: Claude Code on Linux (Python 3.10 to 3.13) and macOS (Python 3.12), in local-goals and github
  modes; each is a cell CI runs. Codex, Cursor and Windows are experimental.
- Safe by default: nothing sends data off the machine, spawns a background process or consumes quota without the
  operator opting in. Released under the MIT licence.

<!-- release-notes:end -->

The detailed development log of everything folded into this release follows; it is not part of the release notes.

- **The default loop now records every SDLC phase, and `record done` is refused without them** (#684, class B3). A live
  run with model tiering `off` let one worker do every phase inline: no research, plan, plan-review or retro was recorded
  and the independent review lived only in prose. `phase_report.py start|end` now write phase rows to the action log,
  `work.py record-plan-review` (new `--agent-id`) and the new `work.py record-review` write verdict rows, and
  `loop.py record ... done` (every mode, local-only included) and `work.py merge` refuse unless research, plan, an approved
  plan-review bound to the plan's bytes, implement started after it, an approved review and retro are on record; where the
  host dispatches subagents each phase must name its own agent id. The refusal names each missing item, the command that
  records it and the lever. `loop.py phases <dir> <goal>` shows the state and the next step; `loop.py waive-phases` waives
  research and retro only (recorded, visible). `gates.phase_record.enabled` ships `true` from `/sigma-init`; an absent key
  is off, so an adopted repo is not retro-fitted. The record proves boundaries and verdicts were recorded in order, not that
  the work was good. The loop costs more: on one live task the default loop cost about $2.1 and 8 minutes against $0.88 and 3 minutes before (measured, three runs; the PR has the table).

- **`/sigma-init` no longer replaces a corrupt or non-object `.sdlc/config.json` with a fresh one** (#625). A truncated
  or hand-broken config, or one whose top level is an array, string or `null`, was read as `{}` and written back, so every
  key the user had was lost with no refusal. `/sigma-init` now stops with exit 2 before writing anything, names the file,
  what is wrong and the lever (repair it by hand, or back it up and delete it on purpose); `setup.py configure` refuses the
  same way instead of a traceback. Config writes in `setup.py` and the `--cursor` step are now temp file plus rename. A valid
  config behaves as before. No `.bak` is written because no path replaces an existing config. The write has no `fsync`, so a
  power loss can still leave an empty file; `preflight.set_local_only` still raises a traceback (no write) on a non-object config.
- **A repository that already has a verify command is told to trust it, once per checkout** (#615, epic #613). Sigma
  runs a repository-configured verify command only after the checkout grants Git-local trust (#422), and that trust is
  neither committed nor cloned, so a migrated repository or a teammate's fresh clone used to get `[ok] verify` from
  `/sigma-init` and then a refusal at `loop.py verify` (with `verify.enforce` on, every goal stalled). `/sigma-init` now
  prints a `[trust] verify` line with the command and the one gesture instead of `[ok]` (it does not grant the trust
  and no flag answers it), `/sigma-doctor` has a `verify command trusted in this checkout` row, the `decline` message
  no longer advises a hand edit that cannot run without trust, and `docs/upgrading.md` has a section on it and no longer
  says no migration is needed. The trust policy is unchanged. The issue proposed an `[ask] verify-trust` line naming
  `verify_detect.py confirm`; a `[trust]` line naming the Git gesture is used instead, because `[ask]` means "re-run
  with a flag" to hosts and `confirm` cannot trust a committed command that is not a detected candidate.

- **Adoption no longer switches off your git hooks** (#614, epic #613). `/sigma-init` (and `/sigma-setup`, the
  same flow, on every host) used to set a repository-local `core.hooksPath` naming a directory that nothing creates,
  so git ran none of the repository's hooks and a global `core.hooksPath` (an org secret scanner) was shadowed too,
  even when adoption then failed; a repository that already set its own value (husky) was refused. Adoption now never
  writes the key. Re-running `/sigma-init` in a repository an earlier release adopted removes the stale key and says
  so in one line; `/sigma-doctor` fails a row with `git config --local --unset core.hooksPath` while it is there;
  `docs/uninstall.md` and `tools/readiness/leftovers.py` cover it. `setup.py hooks` now refuses when the directory
  does not exist. Acceptance record 218 is amended.
- **The solution is named Sigma Loop; the plugin and marketplace are `sigmaloop`** (#524, epic #522). Install with
  `claude plugin install sigmaloop@sigmaloop` (or the Codex and in-session forms) after adding the public repository,
  `https://github.com/Agrim-Intelligence/sigmaloop`; the README Quickstart, `docs/uninstall.md`, `SECURITY.md`, <!-- leak-scan: allow origin-owner-url the former repository name, quoted as history (#2255) -->
  `SUPPORT.md` and `CONTRIBUTING.md` carry the new name and install id, `docs/launch/definition.json` records the new
  `public_repo`, and the doctor's fallback marketplace repository, its tests and the leftovers checker follow. The
  README's `<SIGMA_REPO>` placeholder is gone: the install lines carry the real URL, and the onboarding control reads it
  from the definition and substitutes the checkout for it when it installs. **Existing installs stop updating.** An
  install recorded under the previous plugin id keeps working but the update key changed, so it receives nothing
  until it is reinstalled; `/sigma-doctor` now has a row for such an install that prints the exact uninstall,
  marketplace and install commands for the host and runs none of them (a fork whose recorded source is not the
  pre-launch repository does not fire; one added by a local path or a non-GitHub git URL cannot be told apart and fires if it kept the old id), and
  `docs/upgrading.md` has a "From the pre-launch name" section with the same steps; `.sdlc/` data is kept as is. **An
  install under the old id runs the old doctor, which shows no row after the rename, so it cannot warn its owner:
  the rename has to be announced.** The Codex lines were last run before the rename and were not re-run for the new
  id. The displayed name is "Sigma Loop"; the one-word spelling is an open owner decision. The leftover-name check also
  fails on the old install id outside `docs/upgrading.md` and five recorded history files.

- **Every skill and command now starts with `sigma-`** (#523, epic #522). The 42 skills `agrim-*` are
  `sigma-*` (`/agrim-loop` is `/sigma-loop`, `skills/agrim-doctor/` is `skills/sigma-doctor/`), the hook
  `hooks/agrim_gate.sh` is `hooks/sigma_gate.sh`, and every doc, test, generated table and script path that
  named them follows. There are no aliases: an old command name does nothing. `.sdlc/` data, the `sdlc:*`
  labels and the organisation name are unchanged, and nothing on GitHub (labels, issues, repository names)
  was renamed. `tools/rename_prefix.py` did the rename mechanically (whole-directory `git mv`, then a
  token-aware replacement; idempotent; also rewrites untracked files git would commit, such as plan drafts),
  and `tools/rename_check.py` is the guard: it exits 1 and names each file and line while any tracked path
  or file outside a narrow allowlist still carries the old prefix. CI runs it after the test suite. The
  allowlist is the organisation name and the owner's login, two private-name guard tests, the older
  entries of this changelog, and the recorded launch evidence files (captured at a named commit, so a
  rewrite would claim output that commit never produced). **Moving over.** (1) Rebase any open branch
  onto this change: every renamed path conflicts, so take the new path and re-run
  `python3 tools/rename_prefix.py` on your branch. (2) Delete the leftover folders git cannot
  remove from a checkout that already ran code (`rm -rf skills/agrim-*`; they hold only `__pycache__`).
  (3) Cursor: `scaffold_cursor_rules` never overwrites an existing rule file, so delete
  `.cursor/rules/sdlc.mdc` and `.cursor/rules/output-contract.mdc` and run `/sigma-init --cursor`; Codex:
  run `/sigma-init --codex` (it refreshes its block). (4) A host or script that calls
  `hooks/agrim_gate.sh` or `/agrim-*` by name must be pointed at the new name by its owner.
  The plugin and marketplace id (`sigma@sigma`) are renamed separately in #524.

- **The review-units tool cuts units at current main again, and the signal-seam test no longer depends on how it was launched**
  (#581, readiness dimension D1, `launch:next`). `tools/readiness/review_units.py` refused every commit after #408 deleted
  `install.sh`, a path it names for Tier A. The refusal stays the intended re-cut lever (a missing named path is never dropped
  silently); its docstring now gives the exact edit, and `install.sh` is out of the list (21 paths). `docs/launch/review-units.json`
  is re-cut at `c3faf6f23e12`: 16 Tier A units of 36,519 lines (was 17 of 36,018) and a 17-unit sample of 14,792 of 71,855 lines
  (was 10 units of 11,972 of 58,577; the new sha gives a different draw). The first cut is kept unchanged at
  `docs/launch/evidence/review-units-a5c615062313.json`. The S4 ceiling in `docs/launch/review-plan.md` is recomputed from the new
  line counts (43.73M, was 42.03M), with the old per-line rates, not re-metered. The seam test in
  `tests/test_slack_commands_listen.py` set its own SIGHUP and SIGTERM dispositions: it failed under `nohup` (inherited ignored
  SIGHUP, which the production code respects on purpose) and passes with or without it. No production code changed.

- **The benchmark task set is frozen: 15 tasks, with the 3 traps authored by an independent agent** (#355, readiness dimension D3).
  The owner amended the pre-registration on 2026-10-05, before any run: traps are written by a fresh subagent that saw only
  `docs/bench/trap-author-brief.md` and the fixture shape, labelled agent-authored in the manifest (`trap_authorship`, each task's
  `authorship`), the pre-registration, the evals README and each hidden bundle, and **not** claimed to be outside-human authored
  (home-field bias risk stated). `bench_tasks.py check` refuses a ready trap without that label and a frozen manifest is now
  checked without a hidden root unless `--frozen` is given. The total spend ceiling of $150 is recorded; no arm has run.

- **(Superseded by the frozen entry above.) The benchmark task set existed in draft: 8 external post-cutoff tasks and 4 internal tasks verified, 3 trap slots awaiting an
  outside author** (#355, readiness dimension D3; the issue's 30-task scope was reduced by the owner on 2026-10-03).
  `evals/bench/tasks/manifest.json` is in the format `evals/bench/bench.py` loads and says `"frozen": false`;
  `tools/readiness/bench_tasks.py` checks it (`check`), scores every task through the harness's own scoring functions in one
  environment resolved by `lock` into `environment.lock` (`verify`: hidden tests fail on the starting tree with pytest status 1 and pass on the reference fix) and fetches
  an external task's base tree (`materialize`). Measured once, on one CPython 3.12 on one macOS machine: all 12 non-trap tasks verified,
  hidden tests on the starting tree failed in every case (pytest exit status 1; 1 to 8 failing tests where pytest printed a count); every hidden run took under 4 seconds and every visible suite under 9. Hidden bundles live only under the
  operator's hidden root; per-file hashes in `task.json` let CI name a hidden file copied into the repository. Not frozen: the three
  traps need a person outside the Sigma team (`docs/bench/trap-author-brief.md`), and the freeze (commit sha recorded in the
  pre-registration) is a later step described in `docs/bench/task-sourcing.md`. The model's training cutoff is a month
  (Jun 2026) from Anthropic's models page; external pull requests were all created from 2026-07-02 on. Open owner decision: the
  matched-spend arm stops after one attempt on external tasks, whose visible tests already pass.
  Tests: `tests/test_bench_tasks.py`.

- **A fold by the old plugin no longer empties Sigma's registry without Sigma saying so and offering a way back** (#514,
  launch blocker class B1, loss of user data). Measured: the old plugin's `feature_sync.py fold`, run from a temporary
  copy of its installed scripts, reads a registry sheet in Sigma's schema as empty, exits 0, and writes `index.json`
  anyway, so Sigma then reads no units. Sigma cannot stop another program's write, so this is a mitigation, not a
  sheet that fold leaves alone. Sigma now keeps a copy of the sheet at `.sdlc/state/backup/index-sigma.json` (written on
  every Sigma write and whenever `loop.py start`, `claim`, `record` or the watcher start sees a Sigma sheet; it is a union
  of the units it has held, so a smaller sheet never shrinks it),
  says so loudly at every such verb when the sheet comes back in the old schema without units the copy holds, and adds
  `feature_sync.py recover <sdlc_dir>` (restores whole missing units; `--discard` sets the copy aside). Until then
  Sigma's own `fold` refuses and `migrate.py` does not convert that sheet. Nothing restores the tracked sheet unprompted,
  `read` is unchanged, and a unit record the old plugin overwrites directly, a fresh clone and a truncated sheet are not
  covered (`docs/upgrading.md`, "A fold by the old plugin"). Tests: `tests/test_registry_survives_predecessor_fold.py`
  (a real-fold control that skips with a named reason where the old plugin is not installed, and an always-running model).

- **The launch-readiness review plan is a committed document with thresholds, spend ceilings and a per-dimension evidence
  table** (#350). `docs/launch/review-plan.md` lists dimensions D0 to D13 with measurement, pass threshold and gating flag,
  the nine reviewer rules, the S0 to S10 order with a 75M processed-token ceiling and a 40M owner checkpoint (every estimate
  marked unmeasured, and what the review does when the ceiling binds), facts re-read on 2026-10-03, and, per dimension, the
  evidence that already exists on main against what is still to be produced. No dimension is scored.
  `tests/test_review_plan.py` keeps the plan, `docs/launch/scorecard.json` and the decision rule in step.

- **Hostile issue, PR and comment text is run through the script-level parsers, and the model-level drill is built** (#362,
  readiness dimension D10). Twelve fixtures under `tests/fixtures/hostile/` (prompt-injection text, fenced and commented
  markers, comma-joined refs, a path-traversal unit name, an indented marker, a 1 MB body built at test time, control
  characters, a forged verdict comment, shell metacharacters in a Slack command, a title holding the field separator, a
  token-shaped string built at run time) run through the blocker scan, the unit parser, the Slack command parser,
  `comment_watch`, the scrubbers and `render.py`, each against its own `expect:` line, with a paired positive control
  per surface so a dead parser cannot pass. Two real defects are pinned as strict expected failures: the blocker scan
  reads a marker inside a fenced block or an HTML comment (#511), and one non-whitespace control character, marker glyph
  or separator in a goal title withholds the whole status block (#190). `tools/readiness/injection_drill.py` refuses to
  run without `--repo OWNER/sigma-drill-NAME` and `--max-usd`, refuses from CI and on a public repository, and has not been
  run: no model call, no spend. The script-level tests cannot show that a model obeys injected text; only the drill can.
  Tests: `tests/test_hostile_inputs.py`.

- **Public repository settings have exact owner commands and a read-only verifier** (#398). `docs/launch/repo-settings.md`
  gives the `gh api` commands the owner runs on the new public repository: branch protection requiring the five CI legs
  (names taken from `.github/workflows/ci.yml` and asserted against it), no required reviews, administrators bound,
  auto-merge allowed, secret scanning, push protection, private vulnerability reporting, a read-only workflow token and the
  maintainers team. It also says why: with no required checks GitHub reports a pending pull request as mergeable, so the
  loop's `work.py merge` landed one while CI was still running. `tools/readiness/verify_repo_settings.py OWNER/NAME` reads
  five endpoints with GET only, prints PASS or FAIL per setting with the fix command, and exits 1 on any FAIL; any other
  method or path is refused before anything is sent. Tests: `tests/test_verify_repo_settings.py` and
  `tests/test_repo_settings_doc.py`, on reconstructed response shapes, no GitHub call. Not done: the commands have not been
  applied to any repository (the owner's rehearsal run, #398 item 4), so their request bodies are unmeasured.

- **Reviewer-independence claims say what the code proves, and no more** (#260). The independent-review row in `docs/enforcement.md` stays advice and now lists what the core does not prove (who called the host's task tool; a maker can record its own approving verdict; the route comes from config and session environment variables; the merge check reads the posted comment, not the evidence) and what it does bind (one PR, head and brief generation; evidence refused when the head or diff moved; result and evidence written once per generation; a post needs the current generation and an unchanged head). Sentences in the README, skills, doctor and config template that stated the maker rule as a guarantee now say it is asked, not proved. `tests/test_reviewer_independence_claims.py` pins the row and a short list of removed overclaims. No mechanism changed.
- **The benchmark harness has its three arms and its isolation rules** (#354). `evals/bench/bench.py run --arm` now
  runs A1 Sigma (a clean `git archive` export of a pinned commit, never the repository), A2 plain and A3 matched-spend
  (the plain agent retried in fresh workdirs until visible tests pass or spend reaches A1's spend for the task),
  and there is no predecessor arm. Every run gets a fresh `HOME`, `CLAUDE_CONFIG_DIR` and `CODEX_HOME`; the operator's
  real plugin directories are content-hashed and any change aborts the benchmark, keeping the paid rows in a results file
  marked `aborted` (an overrun used to write nothing); each run directory, with the hidden bundle's scoring copy, is
  deleted right after scoring and the scratch root must start empty; a hidden root inside the scratch root is refused;
  every launched command is time-bounded and its process group killed. Tests: `tests/test_bench_arms_isolation.py`, all
  against a fake `claude`, zero model spend. No real `claude` has been run: flag spelling, authentication in an empty
  profile and the launcher's containment are unmeasured, and the README lists the limits.

- **leak_scan reads a private key's first line in hex, and an encrypted PKCS8, PKCS12 or PGP first line** (#451, launch
  blocker class B2). `key-body` recognised a DER header only in base64, so a hex-encoded key, the hex first line of a PKCS1
  key, and the lone first line of an encrypted PKCS8, a PKCS12 or an armored PGP private key all scanned CLEAN through
  `python3 tools/leak_scan.py` (#433's undetected-shape run). One structural reader over decoded bytes now takes base64 and
  hex tokens (anywhere in a line, so #449's embedded keys and #450's UTF-16/UTF-32 text compose) and recognises PKCS1 / PKCS8 /
  SEC1 / DSA, encrypted PKCS8 (PBES2, PBES1, pkcs-12 PBE OIDs), PKCS12 (version 3 + data OID, DER or BER) and PGP secret-key
  packets whose material opens like a key's. Hex is a first-line recogniser, not a line-count class (hash lists made that +4 false
  positives on the corpus). Measured: tracked tree 0 -> 0; 97-file corpus 17 -> 17 `key-body` (output identical); 12 real shapes CLEAN -> caught and 5
  public lookalikes still clean; 134,509 files under a package prefix: 21 added, all private test keys. Unrecognised and stated in the
  contract: separated hex (`30:82`), `0x30, 0x82` byte lists, a body with no first line, first lines below the floors (24 base64 /
  36 hex characters; 32 / 44 for a PKCS12), PGP 2.x packets, base64 of whole PEM. Three public header literals in
  `tests/test_key_body*.py` were split so the tree still scans to 0. Tests: `tests/test_hex_der.py` (seen red before the code).

- **The benchmark go threshold is an exact paired test that fits 15 tasks** (#502). The old rule (lower 95% bootstrap
  bound of the paired difference at least -5 points) passed a result with every task tied and one with 2 wins and no
  losses, yet failed 3 wins, 1 loss and 11 ties (lower bound -13.3 points), so it did not discriminate at this size.
  `docs/bench/preregistration.md` now decides each comparison by an exact one-sided binomial test on the discordant
  tasks (alpha 0.05 and a margin of 0 tasks are recommended owner decisions), with outcomes GO, NO-GO and INCONCLUSIVE;
  INCONCLUSIVE is never a win. The old text is kept in the deviations log, marked superseded. The document states what the
  rule does not give: a wrong GO is at most 0.030 likely at 15 tasks when Sigma truly ties, but a true +20 point
  advantage passes only 0.176 of the time, so most real moderate advantages end INCONCLUSIVE, and no non-inferiority claim
  is available. `evals/bench/decision_rule.py` (stdlib only, exact fractions) prints the published tables;
  `python3 evals/bench/decision_rule.py --check docs/bench/preregistration.md` fails if they drift. Tests:
  `tests/test_bench_preregistration.py`, `tests/test_bench_decision_rule.py`. No benchmark task has run.

- **The launch definition claims macOS only on Python 3.12, what CI runs** (#493, launch blocker class B3). The supported
  table and its JSON twin listed macOS on Python 3.10-3.13 while CI runs macOS on 3.12 only, so three supported cells
  were claimed and never checked. They now list macOS on 3.12 and Linux on 3.10-3.13; the other macOS versions are
  stated as untested, not unsupported (a new `untested` list in the JSON). CONTRIBUTING no longer says Sigma
  "supports Python 3.10 and newer". A test derives the cells from the CI workflow and fails when the definition, its
  JSON twin, a docs table or a docs sentence of the form "macOS with Python ..." names a cell CI does not run; it was
  seen red on the old text. The definition stays `proposed` (unsigned) and the CI matrix is unchanged. The #330 entry
  below records the earlier claim and is left as history.

- **The README states the one coverage number that was measured, and says CI enforces none** (#194, readiness D8).
  The README once claimed an "85% coverage floor" that CI never enforced; #277 removed the claim, and this measures
  what it should have been. A full suite run under coverage.py (subprocess tracing on, Python 3.12, macOS, local) gave
  90.91% line coverage of `skills/` and `hooks/`: 34,370 of 37,806 statements, 11,569 tests passed. It is a lower
  bound: scripts that tests copy elsewhere and children started with a scrubbed environment are not traced, and branch
  coverage and every Python other than 3.12 were not measured. The same run on the Linux Python 3.12 CI leg took 2.1
  times as long as the plain leg (3,154 s against 1,481 s, near the 60-minute job limit) and a test with a 15-second
  subprocess timeout failed under tracing before any Linux percentage printed, so no per-PR coverage gate was added.
  A test fails if the README's figure and the recorded measurement disagree, or if CI starts enforcing coverage while
  they say it does not. A floor of 85% is recorded as a candidate only; a non-blocking scheduled Linux run is queued.

- **Review evidence of finished goals is pruned** (#459, B6 of #419). `loop.py record <goal> done` now removes that goal's
  review generations, manifest, posts and results once its work record is gone (the merge gate reads the PR's comments,
  never these files). Only a generation with exactly one owning goal is removed; parked, failed, running or re-claimed
  goals, a successor's manifest, links and unattributable evidence-less generations are left alone, at most 10 goals per
  call, and a crash is finished by the next call. Lever: `work.py prune-review-generations <sdlc_dir> [<goal> [--done]]`.
  Measurements, residuals and the unbounded `review-queue.md` decision: `docs/launch/retention-review-evidence.md`.

- **Pruners can no longer be walked out of `.sdlc` through a link, and the fixed-name state files have a stated
  size and owner** (#466, B6 of #419). A control now builds a decoy host configuration root reachable only through
  links and records and runs nine pruners over it (`retention`, `goal_state_prune`, `liveness_prune`, the session-marker
  prune in `loop.py`, `worktree_prune`, `logroll`, the review-copy cleanup in `work.py`, the event-journal sweep and the
  time-store sweep). Two escaped: the review-copy cleanup `rmtree`d a directory outside `.sdlc` when `.sdlc/evidence`
  was a link, and the session-marker prune (run by `loop.py start` and every pick) deleted matching files in a linked
  `state/sessions`. Both now refuse and the first prints one stderr line. `setup_wizard.write_dismissed` keeps only the
  8 known wizard check names (the reader already ignored the rest) and no longer raises on a non-string entry. The 26
  audit rows (singletons, spend files, `STATE.md`, three watch cursors, `inbox.md`, the embeddings cache) are
  each classified from their writer with measured sizes: `inbox.md` and the cursors are documented as unbounded
  between loop picks with a ceiling per item or key, and `embeddings.json` is capped at 2,000 entries whose bytes
  grow with the embedder's dimension (15.6 MB at 384 dimensions, 124.6 MB at 3072, fake embedder; 687 ms to parse
  on every pick at the larger size). Bounded inbox delivery and a byte ceiling for the cache are queued (#490, #491).
  Not measured: any live adopter, a real embedding provider, Linux or Windows.

- **Goal worktrees whose work provably landed can be reclaimed, and every other survivor is reported with
  its reason** (#465, B6 of #419). A worktree is a full checkout (903 tracked files, 18.5 MB here; 455 MB
  across the 14 on the measured machine, 3 of them for merged PRs) and nothing reclaimed one whose goal
  never reached `record done`. `python3 skills/agrim-loop/scripts/worktree_prune.py list-removable .sdlc`
  shows what would go and why each other tree stays; `... sweep .sdlc [--dry-run] [--limit N]` removes
  only the checkout, with a plain non-force `git worktree remove`, and only when the PR is positively
  merged, every commit in the tree was in it, the tree is clean (ignored files must be regenerable
  caches), the recorded branch is checked out, nothing alive owns the goal and it is not the caller's own
  tree. It never deletes a branch, a remote ref or the work record. A crash mid-removal is journalled
  and healed by the next sweep (one restore at most, then left for a human). `loop.py start` and
  `loop.py record ... done` run one bounded sweep only when `work.enabled` and `work.reclaim_merged_worktrees` are
  `true` (default `false`: its proof reads GitHub REST quota). Not measured: a 100,000-file repository,
  Linux or network filesystems, Windows (the sweep refuses without `fcntl`).

- **Claim locks and claim markers whose owner is dead are swept, and session and lock markers have a stated
  cap** (#464, B6 of #419). On the measured checkout `state/claims/` held 82 files after four days
  (47 `.lock`, 35 `.claimed`, about 20 a day) and nothing ever deleted one: `reclaim_stale_claim_lock`
  had no caller. `python3 skills/agrim-loop/scripts/liveness_prune.py sweep .sdlc [--dry-run]
  [--limit N]` (and, capped at 200 removals and 5 s, `loop.py start` and `loop.py record ... done`)
  now removes a claim lock only when it is older than the claim lease (at least an hour), its goal has no
  alive or unknown agent marker and is in no live session, and the sweep wins its `flock` (so a live
  holder is never touched); a `.claimed` marker goes after 30 days when no work record or live agent
  holds it. `_try_acquire_claim_lock` now re-checks that the lock it won is still the file at the path,
  closing an unlink-between-`open`-and-`flock` window where two pickers could both win. The 256-stripe
  and singleton `flock` files are capped, never deleted, and a test `SIGKILL`s a real holder of each to
  show it reads free at once; dead session entries and the Slack lock keep their existing reclaim.
  Not measured: inode cost at 10x or 100x on a real filesystem, network filesystems, Windows (the lock
  sweep refuses without `fcntl`).

- **Per-goal state records are removed once their goal is `done` and seven days old** (#458, B6 of #419).
  Nothing removed `state/verify`, `landing`, `propagation`, `escalation` or `unit-tracking`: on the
  measured checkout verify evidence alone was 3,929,772 bytes over 55 goals (median 16,468, max
  593,634), about 393 MB at 100x. `loop.py record ... done` now ends with a bounded sweep, and
  `python3 skills/agrim-loop/scripts/goal_state_prune.py sweep .sdlc [--dry-run] [--limit N]
  [--min-age-days N]` runs it by hand. A goal is pruned only when its action log's newest internal row
  is `recorded done` (needs `action_log.enabled`), nothing of it is younger than the window, it has no
  work record and no live agent marker; symlinks are never followed; `run_stop` markers older than 30
  days go too. Nothing is removed at `done` itself, because the verify record is a frozen contract kind
  read after `done`. `work`, `withheld` and `goal-review` are kept on purpose, with a stated ceiling
  and reclaim lever each, and all 29 patterns of the issue have a recorded disposition. Not measured:
  the families absent on the measured checkout.

- **The leak gate's `key-body` rule catches EC P-256, Ed25519 and truncated private-key bodies, and
  no longer exempts a private body under a public header** (#433; corrects the #277 entry below).
  #277's entry said `key-body` catches "a private key body with its header stripped". What it caught
  was 3 or more adjacent whole lines of 40+ base64 characters, each with upper case, lower case and
  a digit. So it missed a real EC P-256 SEC1 body (lines of 64, 64 and 36), an Ed25519 PKCS8 key
  (one 64-character line) and a truncated RSA paste (BEGIN, `Comment:`, 2 lines), whether the header
  was kept without an END, named in prose above the body, or gone. It exempted any body whose single
  line above was a `CERTIFICATE` or `PUBLIC KEY` header, a private one included, and it flagged real
  public PGP, SSH2, CSR, CRL and PKCS7 blocks. The rule now has three triggers. (1) Blocks: 3+ lines
  of 40+ with at most one line lacking upper case, lower case or a digit, or 2 mixed lines followed
  by a 28-39 character line; lengths count the base64 payload, not the `=` padding (a 28-character
  line ending in `=` is a 27-character tail, so a real legacy-encrypted EC body re-wrapped at 72
  columns, 72, 72 and 28 with `=`, is clean header-less). (2) A header anchor: a block that does not
  count, every line mixed, is flagged when a line naming a PRIVATE or SECRET `BEGIN <label>-----`
  (a header, or prose naming one) sits above it with at most 8 blank or `Key: value` lines between, each may carry a unified diff's `+`.
  (3) A DER first line: a line whose first 24 base64 or base64url characters decode to a private
  key's DER header (PKCS8, PKCS1 / DSA, SEC1), or OpenSSH's constant, after indentation and at most
  two runs of 1-3 symbols, `+` and `/` among them (a diff's `+`, a `//` with no space: missed until
  post-PR review 1); a longer run of `+` and `/` is read only when the whole line, run included, is
  40+ base64 characters and nothing else, so a run of 7 or more followed by other text on the line
  (`",`) is not caught (measured, post-PR review 2); this is the only way a header-less one-line Ed25519
  key can be told from a random token. The exemption is now the whole span: a standalone non-private
  `BEGIN` line, then only blank, `Key: value`, base64 or `...` lines, then the matching `END`; it
  applies to the block trigger only, never to a DER line. A lone CR now ends a line for every rule
  (4 of 133,124 files scanned hold one; output identical on all 4). Measured against a3c913c's rule,
  each with its population: the staged tree 0 -> 0 findings (826 files: 821 at origin/main f69d3e1,
  this change's 2 new test files and its 3 `.sdlc` phase documents); a generated 97-file corpus 34
  -> 17, 1 of them new (a P-256 body); the working trees of 71 sibling repositories (128,828
  decodable text files up to 4 MB) 39 -> 47: 15 new, of which 13 are private keys by their decoded
  DER structure (not reviewed by hand) and 2 are public certificate bodies in SAML XML, false
  positives, and 7 public CRL/CSR blocks no longer flagged; /opt/homebrew (99,772 files) 35 -> 50:
  18 new, of which 17 are private-looking test keys and fixtures in Python packages (not reviewed by
  hand) and 1 is a false positive, a header-less public CMP message in a Python string. An attack
  harness of 147 attempts: 68 got through a3c913c (one a false positive on a public PGP block), 32
  get through now, 21 of them aimed at other rules; every one also got through a3c913c, and none is
  a false positive. So the false-positive figure is 0 new false positives on this tree and on the
  corpus (the corpus's 1 new finding is its P-256-shaped body), and the 3 listed above on the wider
  scans; it is not "no false positive". Cost, CPU seconds, minimum of 3 runs at load 4-6, over the
  same 826-file staged tree: the whole gate 5.57 -> 5.49 s on Python 3.9.6 and 5.11 -> 5.05 s on
  3.12.13; `key-body` alone 0.26 -> 0.16 s (one run); the worst adversarial 4 MB file found (one
  line of repeated `BEGIN ` words above a one-line body) 1.1 s in `key-body` and 2.6 s for the whole
  file (a3c913c: 0.05 / 1.1 s); scrub.py's `private-key` rule, unchanged here, is not linear on a
  file of repeated unterminated private headers (7.6 s at 0.5 MB, a 4 MB file unfinished after 150
  s). Known ambiguities, all findings: 3+ raw base64 digests in a row; generic wrapped base64 (a
  binary MIME attachment, a 76-wide CSS data URI; a3c913c flags both too); a header-less public DER
  body (an XML certificate, a CMP message) or any other public DER opening `02 01 00|01 30|02|04`; a
  certificate with prose inside, or whose BEGIN or END line carries code; an SSH2 public block whose
  `Comment:` continues with a backslash; a unified diff that adds a certificate bundle (the span
  exemption is not diff-aware: a `+`-prefixed copy of a 145-certificate certifi bundle, 141 locations
  on a3c913c, 145 now); one 40+ mixed-case digest below prose naming a PRIVATE `BEGIN` header with
  only blank, `+` or `Key: value` lines between, by design of the anchor (a changelog sentence, a
  table row, a diff: 0 findings on a3c913c, 1 now; no file on this tree or in the corpora hits it
  except those planted probes). Not detected (each planted and run): hex bodies; base64url
  bodies other than a DER first line; a base64-wrapped PEM; a key inline in a JSON or shell string
  (`{"k": "<base64>"}`, `KEY='<base64>'`) or after text on its line (a DER-led key alone on its line
  inside one, a JSON array element or a multi-line shell string, is caught); a non-DER body (encrypted
  PKCS8, legacy-encrypted RSA or EC, PGP-private) every line of which carries a comment or quote
  prefix (`# `, `"`, `// `, `> `), even directly under its header (a3c913c missed it too); UTF-32 text with a little-endian byte-order mark (mis-decoded as UTF-16, nothing
  seen; without a mark, or big-endian, it is reported `opaque-binary`); a body indented with U+00A0,
  U+2003, U+3000, `\v` or `\f`; a body whose lines are separated by U+2028, U+2029 or NEL, except a
  DER first line that opens the file or follows an LF (flagged there whatever separates the rest;
  hidden only when one of these separators comes before it); a header-less non-DER body in a file whose lines end `\r\r\n` (each line is then
  followed by an empty one; a3c913c missed it too); a PuTTY `.ppk` key whose private part is 1-2 lines (Ed25519; an RSA
  one's 3+ line blocks are flagged); a slice of 1-2 lines with no tail;
  a slice with no DER start inside a matching public span; encrypted PKCS8, PKCS12 or PGP-private
  first lines; a body wrapped below 24 characters; a body wrapped below 40 with no DER first line;
  an all-lower-case body; more than 8 armor lines; a non-DER body under a lower-case `begin` (it
  does not anchor; a DER first line or a counted block under it is still caught). The gate's
  docstring keeps the full list. The allow marker waives a DER first line; there is no designed
  inline waiver for a header-less multi-line body: a marker on one of its lines splits the block, so
  a short body with no DER first line (3 lines, or lines of 64, 64 and 36) goes clean, a DER-led one
  (every real P-256 SEC1 body) stays flagged at its first line unless the marker is on that line, and
  a longer one stays flagged on its remaining lines, a side effect pinned by tests, not a feature; `ALLOW_PATHS` is the reliable
  waiver. The new test files test_key_body (84 tests, all red on a3c913c) and test_key_body_guards
  (148; green on a3c913c except 48, measured: one review pin, a lone P-256 PKCS8 first line, 24 of
  the 30 rows added after post-PR review 1: the `+` / `/` / `// ` / diff rows and one padded tail,
  and their control, whose mutation target a3c913c does not have; 8 of the 19 rows added after
  post-PR review 2: the five flagged `+` / `/` run rows and the three anchor digest rows; 14 of the
  25 rows added after post-PR review 3: the two marker rows flagged at a P-256 DER first line and the
  12 U+2028 / U+2029 / NEL rows flagged at a DER first line; the 18 `+` / `/` / diff rows are red on
  the PR's first head too) plant every shape through the documented
  gesture, with 9 mutation controls. Follow-up issues are listed in the PR.

- **Review units and seeded-defect recall: `tools/readiness/review_units.py` and
  `tools/readiness/seed_defects.py`** (#352). `review_units.py <repo> --sha SHA [--json PATH]` turns
  one frozen commit into review units of at most 3,000 lines (`readiness-units/v1`): every tracked
  file under `hooks/` plus 22 named files in full (Tier A), and a sample of the other `.py` and `.sh`
  files under `skills/`, `tools/` and `evals/` (Tier B), drawn whole file by whole file with
  `random.Random` seeded by the first 8 hex digits of the commit until 20% of the population's lines
  are in. The draw's 22% ceiling under-draws large files (`doctor.py`, 7.7% of Tier B, is drawn in
  15.3% of 3,000 seeds), a class over the limit offers its methods as split points (`sources.py` is
  one 4,300-line class), and a Tier A path missing at the commit exits 2.
  `docs/launch/review-units.json` is its output for the frozen commit `a5c615062313`, byte-identical
  on Python 3.9, 3.10, 3.12 and 3.13. `seed_defects.py apply <clone> <seed_dir>` plants every
  `*.patch` in a clean, detached clone as one atomic `git apply` (it refuses a seed directory inside
  the clone) and writes `manifest.json` (`readiness-seeds/v1`) with each seed's file and changed
  lines; `score <seed_dir> <findings.json>` matches a finding to a seed on the same file within 5
  lines, prints recall, and exits 0 at 80% or more, 1 below, 2 on bad input, naming a missed seed
  only as `NN-<class>` unless `--show-missed-locations`. `docs/launch/seeded-defects.md` is the
  protocol: who writes seeds, where they live, the rules, the 80% threshold (below it the review is
  re-run, not reported), and the known leak that an uncommitted seeded clone shows every seed to
  `git status` (owner decision pending, see #413). `doctor.py` is sampled, not in Tier A (owner
  decision pending, see #412). `tests/test_readiness_review_units.py` and `tests/test_readiness_seed_defects.py`
  cover both, with three example seeds in `tests/fixtures/readiness_seed_examples/`, and the
  write-surface inventory records the two new write sites (`review_units.py:main`,
  `seed_defects.py:apply`).

- **Release, pin, rollback and incident runbook** (#359). `docs/release.md`
  defines semantic-version release ownership, the first-public-release GO gate,
  release/tag steps, the pre-rename stop/repoint/verify procedure, and S1–S3
  incident response. `docs/launch/evidence/pin-rollback-2026-10-02.md` records
  three isolated Claude Code/Git probes honestly: no `v1.0.0` source is
  available yet, so no pin or rollback gesture is claimed. The publish runbook
  now describes fresh-public-snapshot publication rather than a visibility flip.

- **The launch GO/NO-GO rule and the `launch:blocker` classes are pre-registered, with a checker
  that computes the verdict from `main` alone** (#331, #429). `docs/launch/decision-rule.md` fixes
  the eight blocker classes (B1–B8; everything else is `launch:next`), the promote/demote rules,
  which dimensions gate (D12 Market is informational and blocks only through B3), and the rule: GO
  only when every gating dimension scores >= 3 with evidence, no open issue carries
  `launch:blocker`, `docs/launch/definition.json` is signed, and the named benchmark results file
  is on `main`. Its status is Proposed: the owner's merge is the sign-off.
  `docs/launch/scorecard.json` is the unscored skeleton. `tools/readiness/decide.py <repo_root>
  [--blockers-json PATH] [--repo OWNER/NAME]` (stdlib only) prints one line per reason, `info:`
  lines and `GO`/`NO-GO`; exit 0 GO, 1 NO-GO, 2 refused or malformed (`decide.py: REFUSED:` /
  `decide.py: MALFORMED:` on stderr, nothing on stdout), `--help` and usage errors included. The
  gating set is pinned in the checker, so a scorecard that flips a `gating` flag, drops, adds or
  renames a dimension or carries an unknown key is refused, not re-weighted; a missing definition
  is NO-GO (`definition missing`); a blocker list that cannot be read is exit 2, never "zero
  blockers"; open blockers are read with one read-only REST call (`gh api ... --paginate`), pull
  requests dropped. The verdict is read from `main` and the live REST list (#429): the scorecard,
  the definition, every evidence path and the benchmark file are read from the one commit
  `refs/remotes/origin/main` names (that exact ref, read once; a symbolic one is refused), never
  from the working tree, and nothing is imported from the checker's own folder (it is removed from
  the import path before anything but the builtins `sys` and `posix` is imported, so an untracked
  `json.py` beside it cannot print GO); every git call drops every inherited `GIT_*` variable and
  switches off global and system config, replace refs, lazy fetch, every built-in transport and
  (with `-c
  core.commitGraph=false`) the commit-graph file; every `gh` call drops every `GIT_*` variable,
  `GH_REPO`, `GH_HOST`, `GH_FORCE_TTY` and `CLICOLOR_FORCE` and pins `GH_PAGER` and `PAGER` empty
  and `NO_COLOR=1`, so a forced terminal cannot run `gh api` output through a pager (measured with
  gh 2.98.0); without `--repo` the blocker repository is `origin`'s URL as the checkout's own
  config writes it (no `insteadOf`), and with `--repo` it must be that repository when `origin`
  names one (else refused, so a same-commit fork cannot stand in) and is the operator's stated
  assertion when `origin` cannot name one; the
  live run refuses a `gh` that sends its requests to an `http_unix_socket` and a checkout whose
  `main` is not the commit REST reports (`git fetch origin`, then rerun); an offline
  `--blockers-json` run is never GO, because a file cannot show that no blocker is open; a missing,
  symbolic or unreadable `main` is refused (exit 2) instead of a verdict; git older than 2.32 is
  refused. CI runs it on Linux with Python 3.10, 3.11, 3.12 and 3.13 and on macOS with Python
  3.12; Python 3.9 was measured by hand, not CI-proven. It refuses to run on Windows (exit 2). Each
  of #429's seven defects, the two pre-PR review findings (a `GH_FORCE_TTY` pager forging the
  REST reads, a same-commit fork passed as `--repo`) and the post-PR review finding (an untracked
  stdlib-named module beside the checker) has a test seen red on the #331 checker and
  green on this one, every guard was broken once and its test seen red, and what the checker still
  trusts without defending — the checker file, the `python3`, `git` and `gh` on `PATH` (with `.`
  or the checkout root on `PATH`, whatever `gh`/`git` it finds there) and the
  interpreter's environment, the whole `.git` directory, `gh`'s config directory and credentials,
  network proxies and certificate authorities and their variables, and `--repo` when `origin`
  cannot name the repository — is stated on the page; the controls and gesture transcripts are in
  `docs/launch/evidence/429-controls.md`. Process rules the checker cannot see (a blocker names
  its class; removing the label is a demotion) are listed under their own heading.

- **A timed-out autowatch drive now stops the model's whole process tree** (#425). Before, the
  timeout killed only the direct model process; anything it had started kept running, and one
  holding the output pipe made the "timeout" wait until that process exited. The driven session
  now starts in a process group of its own. On timeout, or on SIGTERM/SIGHUP/Ctrl-C to the tick,
  the whole group gets SIGTERM, then up to 10s to exit, then SIGKILL, and the pipe drain is
  bounded at 5s. Further signals cannot cut that short. Afterwards every signal the tick
  received is re-delivered in order, so its own handling (dying by SIGTERM, KeyboardInterrupt, a
  handler it installed) still happens. If the tick is SIGKILLed (alone, or by a
  `killpg` of its group), a lifeline process sees its pipe close and runs the same escalation.
  Windows refuses the drive (`REFUSED [no-process-group]`, exit 2, recorded in the ledger).
  `tests/test_autowatch_process_group.py` covers each path with real process trees. Each test
  fails when the mechanism it guards is removed. Against the previous code all but two fail; the
  two guard behaviour the old code already had and the new code must keep (a group SIGKILL of
  the tick reaching the model, and leftovers of a normally finished model being left alone). Threat model TM-10 is now mitigated (residual: a descendant that
  calls `setsid` itself, or a SIGKILLed lifeline process).
- **A public-tree builder and an export verifier** (#397).
  `tools/build_public_tree.py` turns one reviewed commit into the tree of a fresh one-commit
  public repository: deterministic (same commit, same tree and export commit), scanned four ways,
  with its report outside every repository; `.sdlc/` is excluded by default, a default the owner
  may reverse with `--sdlc include`. `tools/verify_public_repo.py` proves over read-only REST that
  a pushed export is exactly that commit with CI green on every leg; the repository name is its
  argument. The public repository is a new one (this repository is not renamed), so nothing
  needs repointing. The builder refuses a non-private source repository unless the owner passes
  `--allow-public-source`, which warns and records the override in the report. The exposure baseline is reconciled in `docs/launch/exposure-allowlist.json`, the
  builder's own exceptions are in the new `docs/launch/public-tree-dispositions.json`. Runbook:
  `docs/public-snapshot.md`. The rehearsal is prepared and owner-run, not performed.
- **The launch definition is recorded: what ships, to whom, on which hosts** (#330).
  `docs/launch/definition.md` and its machine-readable twin `docs/launch/definition.json`
  (`launch-definition/v1`) fix what "launch" means so every readiness threshold can point at it: a
  fresh public snapshot repository named `Agrim-Intelligence/sigmaloop` (this repository
  is not renamed; the public repository is created new, by the owner, under its
  own name; the sequence is prepared in #397), version `1.0.0`; supported = Claude Code on
  macOS and Linux, Python 3.10-3.13, `local-goals` and `github` modes (launch-blocking
  requirements, not verified today: CI gates Ubuntu on 3.10-3.13 and macOS on 3.12 only, #338);
  experimental = Codex, Cursor, Windows (no recorded end-to-end run; Codex and Windows have the
  partial validation the page states);
  audience = individual developers and small teams on GitHub; out of scope = Slack listener,
  cross-repo units, managed settings. Status is `proposed`; merging the pull request is the owner's
  signature. The page lists what the rename repoints, led by a safety hazard: the loop's own
  `discovery.github.repo` in every `.sdlc/config.json`, which after the name takeover would point a
  running loop's reads, labels and comments at the public repository, so #359 must ship a
  stop-repoint-verify step before the rename. The rest: `ledger.handoff.upstream_repo`, clones'
  `origin` (and the `origin`-named remotes that follow it), `gh`'s `{owner}/{repo}` calls, the
  publish runbook's `--repo`, `docs/board.md`'s milestone-assignment commands,
  `contract/golden/config.json`, the CI badge, doctor's fallback `_MARKETPLACE_REPO`, and existing
  plugin installs' recorded marketplace source; and the runbook's stale visibility-flip assumption as
  work for the release goal (#359). `tests/test_launch_definition.py` checks every field in both
  directions (artifact, public repository, version and tag, audience, supported and experimental
  cells, out-of-scope list, Status line), the same signature #331's `decide.py` accepts (no
  duplicated JSON key, a plain-login `signed_by`, a real `signed_on` no later than today), an
  `owner/name` repository, and that the rename list names `discovery.github.repo`; its controls, including a one-copy change of each field, are in
  `docs/launch/evidence/330-control.md`.

- **`tools/leak_refs.py`: find, and plan the removal of, private-repository references before the
  visibility flip** (#282). A patterns file (`--patterns` or `SIGMA_LEAK_PATTERNS`, no default,
  refused inside any git work tree) drives four verbs: `scan` reads every issue and PR in every
  state (titles, bodies, conversation and review comments, review bodies), commit comments,
  releases, and their edit history and title renames; `tree` reads this checkout's files, paths and
  commit messages; `text` checks one file or stdin before it is posted; `rewrite` writes a dry-run
  (0600, outside every repository) and `rewrite --apply --from` applies it compare-and-skip, owned
  text only, with no new blocker edge, link or mention. Output is locations and pattern line
  numbers, never matched text; any `gh` failure, truncation-by-cap, bad shape or count that moved
  during the walk exits 2, never clean. The owner's steps, including the web-UI history purge the
  API cannot do, are in `docs/publish-runbook.md`. Tests: `tests/test_leak_refs.py` (offline).

- **Automatic classification can no longer drop the old plugin's post-conversion edit, and no
  Sigma writer can skip the one legacy-delta rule** (#326, review block #2 on PR #327). Tier-1
  classification reopened a closed unit by calling `feature_registry.write_unit` directly, so it
  skipped the rule `repair`, a pick, a claim and `set-priority` use: the old plugin's newer record
  value (e.g. priority P0) was dropped from disk, nothing printed. Reachable only with
  `discovery.no_dangling_goal.core` configured, the live judge enabled, and a closed unit the old
  plugin wrote a record for after the conversion. Now: (1) the reopen goes through
  `feature_sync.amend`, BEFORE the label is attached; a refusal attaches nothing, writes nothing and
  refuses the pick that pass (`tier1-reopen-refused`, naming the value and the recovery). (2)
  `write_unit` itself applies the rule (`feature_registry.delta_verdict`, moved from
  `feature_sync`) and raises `LegacyDeltaConflict` (not a `ValueError`) instead of discarding a
  newer record's value; `amend` and `repair` report it. It reads the unit's own file, and
  `index.json` only when that file is in the old schema. (3) `tests/test_feature_registry.py`
  inventories every `write_unit`/`write_index` caller and every module that names the registry's
  files and writes something (by AST and source scan); an unclassified new one fails. (4) A pick
  that discards a value from an older delta record reports a `legacy-delta-discard` divergence (on
  the pick's result line and in the ledger for the unit's owner), and both delta kinds now reach the
  result line. (5) `write_index` writes nothing when the bytes are unchanged, so a no-op fold no
  longer makes a newer delta record look older; a fold that changes `index.json` still does, and
  `docs/upgrading.md` says so. (6) Doctor shows a `legacy delta records` row and `status.py` a
  segment (count, how many would be refused, the repair command), each silent when there are none.
  (7) The model test gains `sigma close` and `sigma classify reopen`, a start with the unit closed,
  and a second invariant: a legacy delta record is never replaced silently (each dropped value
  printed, a newer one refused). Before the fix it found 43 failing sequences on the stand-in and 52
  on each real release (1.4.24, 1.4.25), the shortest being the reviewer's; after it none, over 287
  and 302 (stand-in, open and closed start) and 382 and 404 (real) distinct states. Docs:
  `docs/upgrading.md` now says the old plugin's own `fold` must not run once `index.json` is in
  Sigma's schema by any route (migrate, or any Sigma fold), and `skills/agrim-doctor/SKILL.md` no
  longer says a partial migrate can leave the complete, newer record. The symlink test skips where
  symlinks cannot be created.

- **A second migrate, or a Sigma pick, can no longer erase a unit the old plugin touched after the
  conversion** (#326, review block #1 on PR #327). After the conversion the old plugin's `pick` or
  `set-priority` writes a near-empty unit record in its own schema, which Sigma serves as a delta
  onto the `index.json` entry. A second `migrate.py --apply` (which Sigma's own notice, `repair`'s
  refusal and `docs/upgrading.md` told users to run) rewrote only that record's schema id, so it
  replaced the entry: Sigma served a title-less, owner-less unit with one goal and no grant, exit 0.
  Now: (1) `migrate.py` refuses to convert a unit record in the old schema when `index.json` is
  already Sigma's with an entry for that unit and the merge would serve something else (listed as
  refused, exit 2), naming `feature_sync.py repair`; the check is repeated under the unit's lock at
  write time. (2) The notice, `repair`'s refusal and the docs no longer send anyone to rerun migrate:
  a partial migrate keeps `index.json` in the old schema, so it leaves no delta. (3) A Sigma write to
  such a unit (`feature_sync.amend`: a pick, a claim, `set-priority`) applies `repair`'s rule: it
  prints each record value it drops, and when there is one and the record is at least as new as
  `index.json` it refuses (a `legacy-delta-conflict` divergence) instead of turning the old plugin's
  P0 into P1 in silence. The newer-than check is now `>=`, and its `git checkout` mtime caveat is
  documented. (4) After replacing `index.json`, `migrate.py` scans `units/` again and puts the
  index's previous bytes back if a record in the old schema appeared meanwhile. (5) A model-based
  test in `tests/test_coexist.py` runs every sequence of up to five steps (Sigma's migrate, dry run,
  pick, show, fold and repair; the old plugin's pick, set-priority and claim) from a fixture unit and
  checks after each step that nothing Sigma served is lost; it runs on a stand-in always and on the
  old plugin's real 1.4.24 and 1.4.25 code when `SIGMA_TEST_PREDECESSOR_GIT` is set. Before the fix
  it found 31 distinct failing sequences (after deduplicating equal states; the reviewer's is the
  shortest) on each of the three; after it, none, over 128 (stand-in) and 205 (real) distinct states. Dead
  `migrate._under_units` removed.

- **A partial migrate can no longer lose a unit record** (#326, the last blocking finding on #314's
  PR #319). `migrate.py --apply` wrote in path order, so `features/index.json` took Sigma's schema
  before `features/units/*.json`. A unit record refused in the same run (changed after it was read,
  or a symlink) stayed in the old plugin's schema. That record can be the complete, newer one,
  because the old plugin writes its record first and rebuilds its index only on demand. The reader
  then merged it as a delta under the older index entry, so its owner, priority, branch and grants
  were lost, `feature_sync.py repair` made the loss permanent, and a second migrate found nothing to
  do. Now: (1) unit records are written first and `index.json` last; (2) the index converts only if
  no unit record is left in the old schema when it is written. A record refused in the run, a
  symlinked one (refused already in the dry run) or one the old plugin created during the run keeps
  the index in the old schema, and the reader keeps reading the record whole. The index is listed as
  refused with the reason (exit 2), and a rerun converts both. (3) `repair` says what it discards: every non-empty record value
  the delta merge does not keep, one line each. When there is something to discard and the record
  is newer than `index.json` (file time), it refuses that unit (exit 2, nothing written) and names
  the ways forward. The recovery text no longer says "nothing is lost". (4) The reader comment, its
  notice and `docs/upgrading.md` now say a legacy-id record next to a Sigma index is a delta
  (#327 corrected an earlier wording that sent users to rerun migrate over one). The docs also warn against
  running the old plugin's own `feature_sync.py fold` after the conversion: its 1.4.25 release
  wrote an empty `index.json` on a converted repository (measured on a scratch repository). Tests in
  `tests/test_coexist.py` cover the reviewer's race on the stand-in and on the real previous plugin,
  the symlink case, a record created during the run, a clean run, and repair. Each guard was broken
  once and its test went red on 3.10 and 3.12.
- **The README is checked against what ships, and its init gestures are run** (#277, the review
  notes on #231). (1) Every `python3` gesture the README shows now reads `python3
  <installed-sigma>/...` -- after review this also covers the Cursor Quickstart (`~/sigma/...`), the
  `log.py` / `ledger.py` / keep-parked `loop.py note` gestures (`"${CLAUDE_PLUGIN_ROOT}/..."`, a
  variable only a host's skill or hook context sets), the watcher's bare `python3 watch_daemon.py`
  and `evals/run.py`, each of which exited 2 when copied from a user's repository. A test flags any
  `python3 <path>.py` in a code span whose path is not `<installed-sigma>/...`, absolute, or a
  `$VAR` path the same span assigns. The placeholder is defined once in the Quickstart, and the init
  subsections say to run them from the repository root. `tools/onboarding_control.py` reads a
  gesture's script path from the repository root, as a shell would, and runs every gesture under
  "What `/agrim-init` will ask you" and "If `/agrim-init` says you lack access". Run against the
  previous README, both confirm variants went RED at `verify confirm (README gesture)`. (2) The
  fine-grained token row shows `-s <required scopes>` and states the rule `preflight.py` applies
  (`repo`; `workflow` when work is on; `read:org` for an organization; `project` with a board). A
  test drives `preflight()` over every combination to derive that rule. (3) The `work.auto_merge` row
  no longer says a fork or read-only repository records `done`. It records `review`, and the goal
  is `done` once the PR merges. A test keeps any README or docs sentence from pairing a no-merge path
  with "records `done`". Also corrected: the `"auto_merge": false` example (now `"off"`), and the
  claim in the README and config template that a merge arms `--auto`. It lands with a direct
  `gh pr merge`. (4) Version numbers from the plugin's previous name are gone from shipped prose
  (`Since 1.0.9`, `pre-0.6`, `1.3.7`, `1.3.8`, `1.4.1`, `1.4.2`, `1.4.5`, `1.1.2`). The version
  control now covers any release-shaped version above `plugin.json`, and any lower one introduced
  by a release phrase. Exceptions need a stated reason in `VERSION_ALLOW`. (5) Only verified host
  claims remain. `codex-cli 0.154.0-alpha.6.2` installed `sigma@sigma` from
  `.claude-plugin/marketplace.json` into an isolated profile. Cursor plugin support is marked
  unverified. (6) `examples/hello-sdlc/README.md` shows the real `status.py` line, and a test
  checks it. The stale `.gitignore` tip is gone because init ignores runtime directories itself.
  (7) `tests/test_readme_first_run.py` also checks `/agrim-*` names in plain prose, and checks
  `claude plugin` / `codex plugin` syntax against the CLIs' help. (8) The `loop.py start` nag after
  `--local-only` was already fixed by #236 and has its own control, so nothing changed. (9) New
  `tools/leak_scan.py` is the leak gate that #231's acceptance and `scrub.py` name. It reports
  locations only, never values: 0 findings over all 614 tracked files, and each plant is red
  (`tests/test_leak_scan.py`). After review it scans EVERY tracked file (`.sdlc/` and `tests/`
  ship too; a first draft skipped them and missed a real home path in `.sdlc/plans/258.md`, now
  `<home>/…`); its secret rules are scrub.py's `SHAPE_RULES` plus `_SECRET_PATTERNS` (PEM keys, AWS
  `AKIA`/`ASIA` -- `ASIA` added to scrub.py itself -- classic `gh[pousr]_` tokens, JWTs, bearer
  auth) plus its own `config-credential` rule for config-like files (see below); the home rule also catches a
  bare `/Users/<name>`, `~<name>/` and the host-encoded `-Users-<name>-`; the owner-link rule
  catches ssh, `git@`, `raw.githubusercontent.com`, `api.github.com/repos` and userinfo spellings,
  allowing this repository and doctor.py's public slug. 98 lines of token-shaped test fixtures in 16
  files are now built from fragments, and a line may opt out of one rule only with an in-file
  allow marker that names the rule and a reason (the syntax is in the tool's docstring; a malformed
  marker is itself a finding). Measured: 4.1-4.3 s
  for the whole tree on Python 3.10 and 3.12. Second review: the credential rule borrowed from
  scrub.py began with `\b`, which cannot match after `_`, so `GITHUB_TOKEN=`, `OPENAI_API_KEY=`,
  `DB_PASSWORD=`, `aws_secret_access_key =` and every other prefixed key were missed. The gate's own
  `config-credential` rule now matches any key that ENDS in a credential word, quoted or not, in
  `.env*`, `.ini`, `.cfg`, `.conf`, `.toml`, YAML, JSON, `.properties`, `.npmrc`, Dockerfile
  `ENV`/`ARG` and shell scripts, with placeholders (`${VAR}`, `<...>`, `your-...`, `changeme`)
  allowed. New rules scrub.py's comment had claimed and the gate lacked: `secret-file` (`id_rsa`,
  `*.pem`, `*.key`, `*.p12`, `.netrc`, `credentials.json`, a non-example `.env`, ...), `key-body` (a
  private key body with its header stripped), and a named, exit-1 finding for any file it cannot
  scan (`opaque-binary`, `oversize`, `unreadable`) unless `ALLOW_PATHS` gives a reason. Latin-1 and
  UTF-16 text is decoded and scanned. A symlink is scanned as the target path git ships and never
  followed. Home paths now include WSL's `/mnt/c/Users/`, macOS's `/System/Volumes/Data/Users/`
  and lower-case `c:\users\`; owner links include `ssh.github.com:443` and `github.com:443`. A
  missing `git` exits 2, the summary counts allow-marked lines, and the docstring lists what is out
  of scope. scrub.py's comment now names only rules that exist, and a test keeps it that way. (10) The README's two blocker escapes are corrected:
  `backlog_check.py dismiss-text` only prints the marker, which `loop.py note` must post, and it
  downgrades one cross-check finding to advisory (GitHub mode only); the keep-parked opt-out is a
  `<!-- sigma:keep-parked -->` comment, not an `auto_unpark.py` command (that line exited 2). The
  onboarding control gains a `readme-usage` mode that checks every `python3 <installed-sigma>/...`
  README gesture against its script's `--help` usage, and asserts each executed init gesture's
  effect, not just its exit code. (11) The README no longer claims an "85% coverage floor": CI
  measures no coverage (#194); a test keeps a coverage claim out of shipped prose unless CI
  enforces one. `verify_detect.py` / `preflight.py` / `state.py` now print `<installed-sigma>`, the
  README's placeholder, instead of `<sigma>`. (12) The README's auto-unpark section said the
  sweep was opt-in and off by default, and that it drops `sdlc:parked` from a goal whose blocker
  closed. The scaffolded config ships `"mode": "on"` (`sources.DEFAULT_AUTO_UNPARK_MODE`), and since
  #1394 the sweep lifts only the `sdlc:blocked` overlay and never resumes a park. The section is
  rewritten from `auto_unpark.py`, and a test pins its stated default to the template's and the
  code's, so the two cannot drift again. The blocker-chain paragraph that said a goal is "parked"
  while the sweep resumes it now names the `sdlc:blocked` overlay. The `readme-usage` mode of
  `tools/onboarding_control.py` now finds a `python3 <script>.py` gesture in any spelling and is
  red for one whose path is not `<installed-sigma>/<shipped script>`. Its usage parser also reads a
  nested optional group (`[--apply [--replace-old-plugin]]`, `migrate.py` since #326) as one flag
  group, and `VERSION_ALLOW` gives a reason for `docs/upgrading.md`'s `1.4.25` (#326).

- **A Status option spelled differently from `project.columns` no longer makes a card move a
  silent no-op** (#280). This was confirmed on the fake with GitHub's default options. A read-only
  read on 2026-09-29 found both `In progress` and `In Progress` on real default-shaped boards,
  including one titled `<repo> — SDLC`, the loop's own default title. Before this fix, a board the loop created itself (`_ensure_board`) kept GitHub's
  `In progress`, while every pick looked up `In Progress`. `mark_in_progress` then wrote nothing
  and printed nothing. (1) That fresh-board path now renames `In progress` in the same id-preserving
  update that renames `Todo` to `Backlog`, so the built-in workflows stay on. (2) Status options are
  matched exact-first. Failing that, the one option that differs only in case or whitespace is used
  under the board's own spelling, in memory. Adopted boards are never renamed. `Ready` is the
  exception: it is matched exactly, because it decides the queue mode. A lane spelled `READY`,
  `ready` or `Ready ` keeps the label queue and prints one notice per run that names the lane and
  the two opt-ins (`project.columns.ready` set to that spelling, or `board_migrate.py`). (3) A
  column with no matching option prints one warning per run that names the column, its config key
  and the board's options. `Ready` is exempt, because a board without it is the label queue. So is
  a park that falls back to `Blocked`. (4) `/agrim-doctor` has a read-only row, **board Status
  options match the loop's columns**. It uses the loop's own resolver, so two lanes with one name
  count once, as they do in the loop. It shares one `gh project field-list` with the custom-fields
  row and is off under `cheap_only`. The init template's column map is pinned to the loop's
  defaults by a test. Details: `docs/board-fields.md`. Tests: `tests/test_board_status_spelling.py`.

- **Done-means-merged hardening** (#255, the review findings on #232). (1) The documented cost is
  now true. A merge-reconcile pass that closed a goal used to read its PR twice over REST and then
  make three `gh pr view` (GraphQL) calls in the checkout release, while the docs said "at most 10
  REST reads per pass, never GraphQL". It now makes one REST `pulls/<n>` read per goal and no
  GraphQL read: the close and the release reuse that read. Closing a goal adds one REST read only
  when the ledger or journal is on. The issue writes `source.complete()` makes are separate and not
  counted in that figure. (2) The pass holds a kernel lock (`state/merge-reconcile.lock`, `flock` or
  `msvcrt`), so a `next` and the watch tick can no longer both record `done`. A second pass skips
  and names the holder pid, and a host with no lock refuses loudly. (3) `record` clears the awaiting
  flag right after its terminal ledger entry, before the slow tail, so a pass killed by the tick
  timeout never records `done` again. The pass also stops starting goals after half of
  `SIGMA_WATCH_CALL_TIMEOUT`. (4) LIVENESS: `/agrim-doctor` has a `goals awaiting merge` row, not OK
  past 3 days of waiting or a day without a PR read. `/agrim-status` adds an `awaiting merge: N
  (oldest … for 3d 04h, last PR read …)` segment. `log.py` keeps a `review` goal in flight
  (`awaiting merge for 3d 04h`) where it used to count it as closed. (5) `record parked` or `record
  failed` on a goal awaiting merge clears the flag, so a later merge no longer records `done` over
  the decision. (6) `work.py finish` refuses a goal awaiting merge, armed PR included, where it used
  to delete the only record of the PR. (7) A failed close is retried quietly, and only the 3rd
  consecutive failure parks the goal, once. (8) The end-to-end repick check now drops the
  `sdlc:in-progress` label first, so it tests the local skip. (9) `run_loop` reports `review`
  apart from `parked`. Tests: `tests/test_merge_reconcile.py`, `tests/test_public_bootstrap_control.py`.

- **Ported two fixes the predecessor has not released: `release()` says when a `gh` call failed, and
  `pr-review` refuses a malformed `--artifact`** (#285). Both are in the predecessor's tree but in
  neither its released 1.4.26 nor Sigma; each was merged file by file with its tests.
  - `GitHubSource.release()` used to swallow a failed label removal or audit comment, so a release
    reported success while the label stayed attached and no comment was posted. Each failure now
    writes one `sigma:` line to stderr and is recorded in a new `release_warnings()` getter that
    resets on every call, as `read_degraded()` does. The return contract is unchanged (`True`
    released, `False` for the no-op on a closed or parked goal), so `_release()` in `loop.py`, the
    `release` verb and every test double behave as before. A failure still does not stop the
    release, and `_release()` still writes its ledger entry when the label stayed attached: the
    stderr line is the only surface today, because nothing reads the getter yet. Where Sigma differs
    from the predecessor: the warning quotes `gh`'s own stderr, whitespace collapsed and capped at
    200 characters, and the getter returns a copy. The predecessor formatted the whole exception,
    which for the audit comment carries the comment `--body` (a stale-resume reason); that text was
    bound for the issue anyway, but a log line should not carry it whole.
  - `review_context.py brief ... --for pr-review --artifact 2819 --output <path>` (no `PR#`) used to
    publish a manifest with no `pr`, `head_sha`, `base_ref` or `diff_sha256` and exit 0, and the
    mistake surfaced only at `work.py post-review`, after a whole review cycle. It now exits 2, names
    the required `PR#<N>` form and writes neither a manifest nor a generation directory;
    `--artifact "PR#2819"` still publishes. The check is in `publish_generation`, which takes an
    optional `phase`: `brief()` stays permissive (a bare number still prints a brief), and every
    other phase keeps its unbound manifest. The usage strings now spell `"PR#<N>" for pr-review`.
    Not closed here: `--for pr-review --output X` with no `--artifact` still writes an unbound
    manifest; that gap is a follow-up.
  - Not measured: a real `gh` failure against GitHub. Both fixes were exercised with a fake `gh`
    script and the test doubles.
- **Board mirroring survives a repo rename, the docs now say what the old `setup_created` marker
  does, and a Phase-field race recovers** (#308, follow-ups from the #233 review). (1) Since #233 the
  status path skipped board cards whose `content.repository` differs from `discovery.github.repo`.
  After a rename or transfer with a stale config, every card read as uncarded. The sync then tried
  `item-add` with an old-name issue URL, and on github.com such a URL does not resolve
  (`resource(url:)` is null, measured read-only, evidence recorded on #308), so board mirroring
  stopped. If `item-add` had returned the existing card instead, In Progress and Blocked cards would
  have been reset to Ready, which the fake reproduced. The configured name is now resolved with one
  `gh api repos/<repo>` read. GitHub answers with the current `full_name`. The read happens when a
  card names another repository or before the first `item-add`, whichever comes first, so a board
  holding none of our cards yet still gets new cards under the current name. A success is cached
  for the source's life. A failure is cached for 5 minutes, then retried, so a long-lived watcher
  is not stuck on one failed read. While the read fails, the strict rule stands and another repo's
  card is never written. (2) `docs/board-fields.md` promised that `board_setup.py create` would
  re-pin the pre-#233 bare-number marker, but `pin()` deletes it. That deletion is right and stays:
  the pre-#233 `pin()` kept the bare marker when only the owner changed, and so does a hand edit of
  `project.owner`, so the owner beside it cannot vouch for it. An upgrade would have made a
  hand-made board of another owner, reusing the number, read as Sigma's. The docs now say the truth:
  the bare form reads as not Sigma's and any re-pin drops it. To make that board's Priority column
  Sigma's, set `project.mirror_priority: true`. To create a separate board, first remove
  `project.number`, then run `board_setup.py create` without `--number` and with an unused
  `--title`; omitting the flag alone reuses the pin (#317). Existing cards are not migrated.
  (3) When two first phase starts both create the Phase field, the
  loser's create is refused ("Name has already been taken" on the fake; not measured on a live
  board). The loser now re-reads the card once and writes Phase into the winner's field, where
  before it printed a warning and skipped the write. Tests: `tests/test_board_phase.py`,
  `tests/test_board_setup.py`. The fake's `renames` models a renamed repo. None of it was run
  against a live board.
- **Declining the verify command no longer parks every github-mode merge** (#312). The onboarding
  control found it: a github-mode user who declines the verify command (the README offers it; the
  scaffold writes `verify.enforce: false` and no command) had every `work.py merge` parked on "no
  fresh verify evidence for this run" -- evidence `loop.py verify` cannot write with no command
  (it exits 3, NO-COMMAND). **Decision:** evidence is demanded when verify is REQUIRED, and
  `state.verify_required` is the one rule: `verify.enforce` on, or a verify command declared (goal
  frontmatter or config) even with enforce off. With neither, the merge proceeds to its review, CI
  and clean-state gates; with either, it parks exactly as before (stale, failed, foreign-run or
  missing evidence). `enforce_enabled` and `declared_verify_command` moved from loop.py to
  state.py so `record done` and the merge read one copy; `record done` still gates on the enforce
  half only, and its github path reaches `done` through the merge, so the merge never requires
  less. A park with enforce on and nothing to run now names the `verify_detect.py` fix instead of
  "run verify". `tools/onboarding_control.py`'s github no-command variant now runs the real work-ON
  path (no `--local-only`) and is green; the guard reverted turns it red through the documented
  gesture. Also: the `sdlc:blocking` overlay lane no longer retries a successful EMPTY read (a
  raised read is still retried) -- a stock github `next_pending` with no blocking issue measured
  3.005s before and under 10ms after, against the same fake runner; the backlog's own empty-read
  retry (#447) is unchanged. Nothing here was run against real GitHub.

- **The canonical board: fields and six views, applied and checked by a script** (#234). New
  `skills/agrim-init/scripts/board_spec.py` is the single definition of the board, built from the
  kit's own vocabulary: the configured Status lanes, `discovery.PRIORITIES`, `PHASE_TOKENS`, and the
  parked, blocked and needs-confirmation labels. It covers the fields (Priority P0..P4, Phase, Area,
  Model tier) and six views: Board · by Status, Priority table, In flight, Needs a human, v1.0
  roadmap and Epics. New `board_layout.py fields|views|verify|spec` applies it. It is a dry run
  until `--yes`, and it acts on the pinned board only when `board_setup.py` created it; any other
  board needs `--number N`. It never deletes or renames anything, and never duplicates a field or a
  view. If several views answer to one name, that view is refused. A drifted spec view gets only
  the differing properties, and columns you added are kept. **Measured, read-only schema
  introspection (2026-09-29):** the API can set a view's name, layout and visible columns
  (`createProjectV2View`) and its filter (`updateProjectV2View` only). It cannot set group-by,
  sort, the board's column field, roadmap markers or the default view, and it cannot create a
  workflow. Those are printed as exact UI steps, and only while the board reads differently.
  `verify` is the read-only acceptance check: 3 reads, 1.6–1.8s on board #17, exit 1 naming each
  difference. **Decision:** "Needs a human" filters on the three labels, because a project filter
  cannot OR across two fields. `/agrim-init --board yes` now prints the layout commands and the
  `--template` alternative, and still runs only `create`. `docs/board.md` has the design and the
  owner runbook: building board #17, setting the `v1.0` milestone on open P0/P1 issues, the
  `copyProjectV2` control and the timed 15-minute reproduction. **None of it has been run on real
  GitHub.** Area and Model tier have no writer yet.

- **The README Quickstart is now a control that runs on every push** (#237). `python3
  tools/onboarding_control.py` follows the README text -- the init script, the `/agrim-init`
  flags, the `verify_detect.py confirm .sdlc <n> <id>` gesture and the plugin install lines are
  parsed from README.md, not restated -- on a fresh repository to one goal `done`: local-goals
  mode with no remote, and github mode against a fake `gh` and a local bare origin, where the goal
  is `done` only after its PR merged (the review gate parks on `sigma:block`; `record done` is
  refused while the PR is open). Each mode runs twice: a `confirm` variant (a Makefile target,
  confirmed through the README gesture) and a `no-command` variant (nothing to confirm, the verify
  question left open) -- the only one that sees the default init scaffolds, since a confirm
  overwrites it. `/agrim-init`'s `[ask]` lines now end in one machine-readable shape, `-> --flag
  VALUE|VALUE ; ...`, which the control parses and answers by flag name, so a renamed flag is red;
  every init flag the README shows is checked against init_flow.py's parser, and every README
  command runs only as `python3 <existing Sigma script> <args without shell syntax>`. It writes a
  per-step timing log and a result JSON that records every gh call by kind. `--install` runs the
  README's `claude plugin` / `codex plugin` lines into an isolated profile and hashes the real one
  before and after (CI runs without it). Seen red: the original bug (template `enforce: true` with
  the scaffold's rewrites removed: both no-command variants red at `record done`),
  `write_verify` regressed, every `[ask]` flag renamed, README drift in any gesture, install line
  or init flag, a shell command in the README, and each assertion broken once. Recorded run, what it does not cover (a live model turn, real GitHub, live Codex and Cursor
  sessions, Windows -- #300-#303, #305) and an owner runbook for real GitHub:
  [docs/onboarding-control.md](docs/onboarding-control.md). Its gh call log found the loop's
  label self-heal making 20 needless `label create` calls per goal cycle (#304).
- **The board card shows each goal's Phase and Priority** (#233). Before this, only Status reached
  the board. Now every `phase_report.py start` writes the phase the loop is entering (`P1 GOAL` ..
  `P7 RETRO`, imported from `PHASE_TOKENS`) to a `Phase` field on the goal's card, and mirrors its
  Priority from the `priority:*` label. Every status write also mirrors the moved goal's Priority,
  using labels the run has already read (not onto a card moved to Done). On a pinned board
  (`project.enabled` + `project.number`) a missing Phase field is created once as a single-select
  with fixed options. **The label stays the source of truth:** a Priority field is created, and
  treated as a writer (#719's field-wins rule), only on Sigma's own board — one the loop or
  `board_setup.py` created (`project.setup_created`), or with the new opt-in
  `project.mirror_priority: true`. On any other board the loop never creates the column, never
  rewrites a label from it, and only fills a blank one, so a person's `priority:P1` -> `priority:P0`
  edit is never reverted. Fields are matched by one case-insensitive name rule in both the phase path
  and the backlog sync; ambiguous case-variants are never guessed. Extra options are kept, a
  missing option is reported and never appended, and nothing is renamed, recoloured or dropped. A
  card is matched by repository and number, so a multi-repo board's same-numbered card is never
  written (the status path's `item-list` read now skips other repos' rows too). **Cost:** one
  GraphQL read of the issue's own card per boundary, plus at most 2 writes. Measured read-only on
  board #17 (246 cards): 0.66–0.72s, against about 11.6s for the three whole-board reads it
  replaced; it does not grow with the board. The write is fail-open: it never changes a pick's or a
  start's exit code or banner, and prints at most one warning per run. Each `gh` call is
  time-bounded; an overrunning one is killed with its whole process group (POSIX) or tree (Windows,
  `taskkill /T`), is never retried as transient, and ends that boundary's board write. New config:
  `project.phase_field` (default `"Phase"`, `false` disables it) and `project.mirror_priority`.
  **Decision:** an unlabelled goal's Priority stays blank, not P3. "No priority" sorts after P4, and
  writing P3 would reorder the queue. Acceptance ran on the in-memory board fake only. The live run
  on board #17 was not executed; it is an owner runbook in
  [docs/board-fields.md](docs/board-fields.md). **Review fixes:** `project.owner: "@me"` is resolved
  to the viewer's login in the same GraphQL read and compared like any owner (it used to skip the
  owner check, so a phase start could write an org's same-numbered board instead of the user's own);
  an unresolvable viewer writes nothing. `project.setup_created` is now `{"number", "owner"}`
  (`board_setup.pin` drops it on an owner or number change; the old bare-number form reads as not
  Sigma's board). Ctrl-C during a board call kills `gh`'s process group before re-raising. An
  unparseable config on a repo with no board prints nothing. The backlog sync's lone case-variant
  `PRIORITY` adoption now fills blank cells on adopted boards where it wrote nothing before.

- **Ported the predecessor's 1.4.26: a haiku signal counts only in the title, and a review send-back
  escalates the tier instead of parking** (#283). Its two changes, merged file by file with their tests:
  - A haiku model-tier signal counts only in the goal's title: the text's first line, or a goal
    file's frontmatter `title:` (else its file stem). `predict.py` scanned title and body together, and
    the predecessor found that a real issue body almost always quotes a code comment, a docstring or a
    lint (its observation, not measured on Sigma's boards), so a non-trivial goal was routed to
    `haiku` by one body word. The predecessor counted 24 open goals across its two boards
    routed that way; that is its measurement, not one taken on Sigma's boards. A body-only haiku stem
    now gets the `sonnet` default; opus and fable stems still count anywhere; `resolve-step` is
    unchanged. `predict.py why` says where the signal was found (`model=haiku in=title signal=typo`),
    with the signal still the text after `signal=`. The documented GitHub fallback prints the title on
    its own first line (`gh issue view N --json title,body --jq '.title + "\n\n" + (.body // "")'`).
  - New `loop.py escalate <dir> <goal> <tier> --after plan-review|code-review|pr-review`, backed by
    `tier_escalation.py`. The first word of its output is the answer. `ESCALATE <next> effort=<e>`
    (exit 0) steps one rung up `haiku` → `sonnet` → `opus` within `model_selection_max_tier`. It
    records a `model_choice` event with the signal `escalated: <gate> send-back at <tier>` when the
    journal is on (it ships off) and, separately, a row in the action log when that is on (it ships
    on from `/agrim-init`). `CEILING <tier>` (exit 3) means no higher
    tier is allowed, so the usual fix cycle continues. `OFF` (exit 3) means `model_selection` is not
    `auto`. `fable` is never a target. The raised tier is control state in
    `.sdlc/state/escalation/<goal>.json`, written whatever the journal, ledger and action-log settings
    are, so a goal escalates at most twice even when a resumed caller repeats its pick-time tier, and
    `loop.py escalate <dir> <goal> --show` returns the raised ceiling. The `/agrim-loop` park list and
    `/agrim-plan-review` now say that budget or tier size is not a park reason and print the gesture,
    which a test runs. `README.md` and `docs/label-model.md` now say a send-back can raise a goal's tier
    after the pick, so the tier no longer comes from the goal text alone.
  - Where Sigma differs from the predecessor. The verb checks the Codex host mapping
    (`model_host_overrides.codex`) before it writes anything, as `predict.py resolve` does, and exits 2
    with nothing recorded when the mapping is refused. On Codex the `host-model` resolver's effort is
    the one to use, not `effort=`. `OFF` no longer claims the phases run at the session model, which
    is not true of a Codex dispatch. `tier_escalation.py` has no `__main__` stub: a direct call to the
    module would be a silent no-op, and the entry point is `loop.py escalate`. To keep
    `skills/agrim-loop/SKILL.md` under its size cap, the optional pipeline-report-card paragraph moved
    out (`references/landing.md` already carries it in full), the wake-and-work paragraph lost the
    clause `AUTOWATCH.md` already opens with, and the park-list paragraph is a shorter wording with
    the same trigger: escalate before any park after a review send-back, at the latest on the second
    send-back at one tier. `references/running.md` has the full text.
  - Scope, said plainly: the verb decides and records on every host, and the re-dispatch at the new
    tier is the host's. Claude and Codex can do it. Cursor has no per-subagent model override, so
    there the answer is advisory and the operator switches the session model. Not measured: a real
    host re-dispatch at an escalated tier, and the effect on Sigma's own boards. The escalation file is
    about 73 bytes plus one inode for each goal ever escalated (at most one per goal) and is never
    pruned, so 100x the goals is at most 100x those files; a call reads it by exact path. Inode and
    directory-scan cost were not measured. Pruning it once its goal is done is a follow-up, not done here.

- **Rebase upkeep keeps merge-commit landings instead of flattening them, and a locked unit has
  an exit** (#161, ported from the predecessor's #2756). A goal that landed on `feature/<unit>` as
  a "Merge pull request #N" commit was flattened by the next upkeep pass: a plain `git rebase`
  replayed its second-parent commits onto the first-parent line, where their subjects carry no PR
  trace, so every later pick refused the branch as carrying "commits no pull request accounts
  for" -- forever, with no way out inside Sigma (measured on a real host repo: 18 commits, 76
  behind `main`, five teammates' loops blocked). Upkeep and `/agrim-rebase` now run `git rebase
  --rebase-merges`, which recreates the merge with its subject intact; a squash-only branch
  replays exactly as before. For a branch that was already flattened, `feature_rebase.py ack .sdlc
  <unit> <sha>...|--all` records the confirmed commits in the tracked
  `.sdlc/features/rebase-acks/<unit>.json`, keyed by patch-id so the ack survives the rebase it
  unblocks, and read from the remote integration branch too so one landed ack frees every
  teammate. Only commits the check currently reports can be acked. The filed finding now names
  both real exits instead of a remedy that had no mechanism. **Sigma-only:** the #144 data-loss
  guard stays the outer guard -- an ack only lets the pass reach the replay, and a replay that
  would remove or roll back the branch's content is still refused before any push (acked commits
  plus a revert in the base: `would-drop`, remote unchanged), including when `--rebase-merges`
  puts merge commits in the replayed history. The predecessor's companion fix in the same
  release, `promote.py list` saying UNKNOWN for an unread queue (#2757), was already ported.

- The rebase loss guard (#144) is now exact about what a human decided and what the branch already
  had (#278, closes #144's two open review findings). **The conflict walker no longer exempts a
  whole file for a one-line resolution.** Resolving one conflicted hunk used to exempt the whole
  path from the guard, so a base revert that git had already merged outside the markers (300 of the
  branch's lines in the repro) was force-pushed. Now only a resolution that deletes the file
  (action `removed`, ABANDON on a file the base deleted) is exempt, and content resolutions stay
  guarded. The walker's option `[3]` now says what it does: "Take the base's version of the whole
  file (drops this branch's changes to it)", not "Abandon this hunk". **`rebase_brief.push_branch`
  now allows a local deletion that was never pushed.** It used to compare HEAD only with the
  remote tip, so a local `drop obsolete` commit was refused, and the advice (`git reset --keep
  <remote tip>`) threw away the local commits. It now also takes the pre-rebase head:
  `attempt_rebase` passes it, the walker reads the stopped rebase's `orig-head`, and the
  manual-recovery push reads `<branch>@{1}` when the branch reflog's newest entry is a rebase's own
  landing on that branch (`rebase (finish): …`, `pull <argv> (finish): …` for a one-go `pull
  --rebase`, or `rebase (continue) (finish): …`, measured against real git; older gits' `rebase
  finished: …` accepted, not measured). A loss that already exists between the remote tip and that
  head is exempt **only when it is the branch's own deliberate local DELETION**: the path is in
  the remote tip and gone from that head, a non-merge commit unique to the branch has a `D` for
  exactly that path, and the base has not touched the path since the remote tip. So a local `git
  rm` commit passes (amended or squashed too), but the same loss left by an earlier, never-pushed
  local rebase onto a base holding a revert is refused (it was force-pushed before) — including
  when a sibling branch commit edited the same file, which the first version of this rule took for
  the loss's author (review block #2: `x.txt` 359 → 60 lines force-pushed). **A rollback in that
  range is never exempt**, even the branch's own: the human confirms a deliberate one with the
  `git push --force-with-lease <remote> HEAD:<branch>` the refusal prints. With no base, no
  pre-rebase head, or a **shallow clone** (the refusal says so) nothing is exempt, and all of one
  push's guard reads share one wall-clock budget, `SIGMA_WATCH_CALL_TIMEOUT` (default 120s);
  running out refuses the push. Everything the rebase itself loses is still refused. The advice names the pre-rebase
  head. When that head is unknown, the advice points at `git reflog <branch>` and no longer at the
  remote tip. If a refusal cannot put the branch back (`git reset --keep` fails), the refusal is
  recorded in the git dir and every later push of that branch (`push_branch`, `work.rebase()`,
  `work.pr()`) is refused with the recovery command until HEAD is back at the pre-rebase head.
  **`work.rebase()` runs the same guard before its goal-branch force-push**, on both the plain path
  and the CHANGELOG union rescue, but only over the paths the goal changed since it forked. So a goal
  whose commit reached the base as a copy (a rebase-merge) that was later reverted is no longer
  replayed away silently. It returns `rebase refused, it would lose content: …` (classified
  `needs_decision`, not `merge_conflict`: nothing conflicts), pushes nothing and resets the worktree
  to its pre-rebase head. `docs/branching-model.md` §15 now states the fleet-wide cost of the
  conservative refusal: a reverted dependency bump blocks upkeep on every feature branch cut in
  that window, and each branch stays blocked until a person resolves it. Each fix has a real-git
  test, and each test was seen red against the old code and against a deliberately broken guard.
- **The plan-review verdict is a record: `work.py pr` can refuse a plan that was not reviewed**
  (#258). Until now the plan-review verdict was an optional journal event nothing read.
  - The plan-review brief now names the exact bytes under review: a `Plan file:` line and a
    `Plan sha256:` line (sha256 of the plan's raw bytes; the committed branch copy, pointed at with
    `git show`, when the main checkout has none).
  - New verb `work.py record-plan-review <sdlc> <goal> --verdict SOUND|SOUND-WITH-REFINEMENTS|FIX-FIRST
    --plan-sha256 <hex> [--reason <text>]`. The sha comes from the brief written at dispatch (the
    documented gestures read its first `Plan sha256:` line, never a rebuilt brief). It refuses,
    writing nothing, when any existing copy of the plan (main checkout, committed on the branch) no
    longer holds those bytes. It stores `{at, goal, plan, plan_hash, reviewer_route, verdict}` at
    `.sdlc/state/gates/<stem>.json` (atomic replace) only while `work.enabled` is on and that
    `.sdlc` holds the goal's work record; otherwise it keeps no file and says so. `work.py finish`
    prunes it with the work record.
  - It is now the single emitter of the `gate` journal event (`gate=plan_review`, verdict
    `pass|warn|block`, no new field); `agrim-plan-review` no longer tells the agent to `loop.py
    emit` one.
  - New opt-in `gates.plan_review.enabled` (ships OFF, not org-lockable, #174). With it on,
    `work.py pr` refuses to push unless an approving verdict (SOUND or SOUND-WITH-REFINEMENTS) is
    recorded for the exact bytes of the plan on the branch (the main checkout's copy when the branch
    carries none). A malformed record, an unreadable plan, or a recorded plan that no longer
    resolves fails closed. Not covered: `<stem>.slices.json`, design PRs, a goal with no plan (left
    to `gates.hard_plan_gate`), and pushes after `pr`'s own (a `work.py rebase` force-push,
    `merge()`). The record is agent-written: it proves a verdict was recorded, not who reviewed.
  - `docs/enforcement.md` regenerated: "Plan review before implementation" moves from `advice` to a
    `Python gate` row (`work.py` `_plan_review_refusal`). `/agrim-doctor` gains a
    `plan-review gate` row, including ON-but-not-enforced when `work.enabled` is off.

- **`/agrim-init` is the one entry point; `/agrim-setup` is its alias** (#236, folds in #186).
  - New `skills/agrim-init/scripts/init_flow.py` runs, in order: preflight (#229), mode
    (local-goals or github; github by default when `origin` is a GitHub repository), the verify
    command (#228), and in github mode the labels (#230), `assignee: @me`, the board OFFER (#235)
    and the ledger question; then a one-screen summary and the next command. It integrates the
    sibling scripts; it does not re-implement them.
  - Questions are flags, so Claude Code, Codex and Cursor run the same flow: `--mode`, `--repo`,
    `--local-only` / `--work on`, `--verify N:ID` / `--verify-command-file` / `--no-verify`,
    `--board yes|no`, `--ledger yes|no`. An unanswered one prints an `[ask]` line with its flag.
    `--yes` takes only the detected mode and ledger off, and only for a question config.json does
    not already answer; it never answers the board, the verify command or a work flip.
    `.sdlc/config.json` is the one source of truth: `.sdlc/state/init.json` records only that a
    question was answered, never re-applies a value, and never supplies the repository. A re-run
    keeps a setting changed since (`preflight.py local-only`, a hand edit) and prints
    `[kept] ... config.json wins`; only a flag on that run changes it. Measured in
    `tests/test_init_flow.py` on a fake `gh`: a bare re-run makes zero label writes and leaves
    config unchanged; `--yes` on a repository configured before the flow (local-goals, ledger on)
    makes zero label writes and changes no key (it made 14 label writes and switched the source
    before this review). A scaffolded template value is open only while config.json still matches
    the SHA-256 + mtime init.json recorded when the flow last wrote it; `setup.py configure
    --source local-goals` or a hand edit that leaves the template's own value is therefore kept
    (review block #2: `--yes` had switched it to github with 14 label writes). Measured the same
    way: zero label writes, source kept, after configure, a hand edit, a byte-identical re-save,
    and a corrupt init.json; an untouched scaffold still takes the detected mode. Exit 1
    on a failed step or a blocking preflight problem, with a `Resume:` line; exit 2 when refused
    before any write.
  - When the flow switches a repository to github mode, `discovery.github.project.enabled` is
    turned off until `--board yes`: the loop otherwise creates a board on its first github pick,
    so "no board without a yes" held for init and broke at the first `loop.py next`. `--board yes`
    turns it on only after `board_setup.py create --yes` succeeds and a board is pinned (also for a
    board pinned by hand after declining); a failure leaves it as it was.
  - `--repo` must be `OWNER/NAME` (a name ending `.git` is refused). After a successful
    `--board yes` the flow no longer relays board_setup's "project.enabled is not true" note that
    it makes false one line later. The session wizard's interrupted-scaffold fix prints the
    interpreter and quoted path through the shared helpers (was `python3` and an unquoted path). The `Resume:` line prints `--verify-command-file` absolute, and
    on Windows is withheld (as `board_setup.py` does) when a value carries `"`, `%`, `$`, a
    backtick or `!`. The demo's github hint no longer says the loop creates a board when mirroring
    is off.
  - The scaffolded example goal ships `status: proposed`; the loop's first pick on a fresh repo
    was "Example goal — delete me". `--demo` still queues a runnable demo.
  - `setup.py configure` refuses (exit 2, nothing written) github mode with no repository, and a
    missing `.sdlc/` (was a traceback); a repository config.json already names is kept, never
    refused for a missing origin and never swapped for `origin`. `setup.py detect` returns nothing
    for a non-GitHub origin (a GitLab ssh URL read as `o/r`). `setup.py init ...` forwards to the
    flow.
  - The setup wizard fires only in an adopted repository (`.sdlc/config.json`, and no other
    plugin's `state/owner.json`), in `setup_wizard.wizard_status()` so every host gets it (#186:
    it fired in every repository the user opened, where a decline could not be remembered). The
    one exception: a `.sdlc/` Sigma owns (init writes `state/owner.json` before it scaffolds) with
    no `config.json` is an interrupted `/agrim-init`, and the wizard says to re-run it.
  - `loop.py start` no longer warns about `work.enabled` off once `--local-only` (or
    `preflight.py local-only`) recorded the choice; the warning, the `record done` note and
    doctor's row point at `/agrim-init` instead of `/agrim-setup`.
  - The old `sdlc_init.py --github` still works and now says it does not switch the backlog to
    GitHub. The control, on a fresh repo with a labelled issue: the old gesture leaves the issue
    unpicked (and, before this change, picked the placeholder goal); the new flow picks it.

- **`/agrim-init` offers to create the GitHub Project board, and pins it** (#235). The loop only
  creates a board when the owner has none, so in any real organisation nothing ever wrote
  `discovery.github.project.number`. Now:
  - In github mode (`--github` or `discovery.source: github`, never in local-goals mode), init prints
    an OFFER block and makes no call. On Claude Code the agent asks yes/no. On Codex and Cursor the
    block carries the command to run.
  - New `skills/agrim-init/scripts/board_setup.py create <.sdlc> [--owner O] [--title T]
    [--template N|OWNER/N] [--number N] [--yes]`. Without `--yes` it only reads. With `--yes` it
    checks the gh `project` scope (preflight's check and per-host fix, #229), then creates
    `<repo> — SDLC` linked to the repository, or copies a template board and links it. It pins
    `project.number` + `project.owner` right away (atomic; no other key touched). It sets Status to
    the `project.columns` options, renaming GitHub's `Todo` / `In progress` with their ids kept so
    the built-in workflows stay on, and adds Priority `P0`..`P4` from `discovery.PRIORITIES`.
    Finally it reads back the "Item closed" workflow.
  - It refuses a title the owner already uses and prints the manual runbook (`--number N` adopts
    that board on purpose). A missing `project` scope is refused with the remediation. Any failed
    step exits 1 with the exact resume command, and a re-run reuses the pinned board.
  - GraphQL schema introspection (read-only) shows `createProjectV2View` exists, while no mutation
    creates or enables a workflow. When "Item closed" is off, board_setup prints the manual step and
    the `/projects/<n>/workflows` deep link. Whether `copyProjectV2` carries views and workflows
    could not be checked without a mutation; `references/board.md` has a 5-step check for the owner.
  - The loop honours a pinned number outside the first 100 boards (one `gh project view`, only
    then). A pinned number now wins over a title match.
  - New doctor row: `pinned board #N reachable`. It fails only when GitHub answers that the board
    does not exist. When the read itself fails (offline, rate limit, gh missing, no `project`
    scope) there is no row. The read is skipped under `cheap_only` (the SessionStart wizard).
  - Adopting a board does not change how the loop picks work (review of PR #279, block #2). The
    `Ready` lane is the loop's queue switch: with it, only a card in `Ready` is picked, so adding it
    to a board whose goal cards sit in other lanes stranded them and the loop read DONE (reproduced:
    pick `5` before adoption, nothing after). board_setup now adds `Ready` only to a board it
    created (`project.setup_created`) that has no card yet. Elsewhere it prints `[skip] Ready lane`
    and the explicit `board_migrate.py --owner O --project N --backlog <lane> --apply` step, which
    adds the lane and seeds it. A `Ready` the board already has is left as it is. A resume of our
    own still-empty board finishes it like a fresh one; once a loop tick carded goals on it, the
    resume is an adoption.
  - The loop's empty-`Ready` warning now counts every open, eligible goal card outside `Ready` (a
    human's own `Todo`, `Needs design`, no Status), not only Backlog cards, names each lane and the
    migrate command, and prints once per run.
  - Adopting a board a human built (`--number N`, or a pin) renames nothing (review of PR #279).
    Every existing option keeps its id, name, colour, description and position, and only the
    missing options are appended after them. Only our own empty board gets GitHub's `Todo` /
    `In progress` renamed. A lane differing only by case (`In progress`) is mapped in `project.columns`. A
    same-named field that is not single-select, a `p0`-style Priority variant, or unreadable
    option colours is REFUSED (exit 2) with the manual fix.
  - `sources._options_mutation` quotes every value it puts into GraphQL with JSON escaping, and
    sends an existing option's colour and description back instead of resetting them. The fields
    read is paginated (`per_page=100`, `--paginate`).
  - The Priority field is `P0`..`P4` (from `discovery.PRIORITIES`), not the issue's `P0`..`P3`.
    On Windows the resume command is double-quoted, and it is not printed when a value contains
    `"`, `%`, `$`, a backtick or `!`.
  - Cost, measured against a fake gh: a fresh create is 4 GraphQL calls (3 mutations) plus
    5 + ceil(boards/100) REST reads. A re-run on a finished board is 1 GraphQL read. The loop's
    steady state adds no calls.

- **Done now means merged** (#232, owner decision). On the shipped defaults (`work.auto_merge:
  "off"`, `work.require_review: "changes"`) a goal used to be recorded `done` and its issue closed
  while its PR was still open, and the review gate never ran. Now:
  - `loop.py record <dir> <goal> done` exits 4 (`REFUSED: PR #N …`) unless the goal's PR is merged,
    whatever `auto_merge` says. It reads the PR once, over REST. An open PR, or one it cannot read,
    points you to `record review`. A PR closed without merging points you to `record parked`.
    Goals with no PR, including local goals, are unchanged.
  - New non-terminal outcome, `record review` (awaiting merge). The issue stays open and keeps
    `sdlc:goal` and the claim's `sdlc:in-progress`. Its card moves to QC and it gets one note. The
    ledger claim ends, the checkout is kept, and `next` never serves the goal again.
  - New `loop.py reconcile-merges <dir>`. It also runs on every `next`/`next-batch` (inside the
    budget gate) and on the watch daemon's `reconcile_tick.py`. When a waiting goal's PR has merged,
    it replays the existing merge observation and records `done`, which closes the issue and
    releases the checkout. A PR closed without merging parks the goal. It is idempotent, and a
    close that fails is retried on the next pass.
  - Cost is bounded. Each pass reads at most 10 PRs, oldest-checked first. The automatic triggers
    skip a PR they re-read in the last 120 s. With nothing waiting, a pass makes no `gh` call.
    Measured with a fake runner: 10 PR reads per pass at both 50 and 500 waiting goals, with 3 ms
    and 14 ms of local overhead. At 100x the call count stays flat and close latency grows to
    ceil(N/10) passes.
  - `work.py merge` now runs the post-PR review gate under `auto_merge: "off"` too. A `sigma:block`
    parks the merge, and a clean line reads `… — review gate passed (require_review: changes) —
    auto_merge is off, leaving PR #N for a human`.
  - The `/agrim-loop` routing, `references/landing.md`, the README table, the public-repo guide
    and the generated `docs/enforcement.md` now describe this flow.
  - `tests/test_public_bootstrap_control.py` runs one goal end to end on the defaults, against a
    fake `gh` and a bare origin. It was red on the old code, and each guard was broken once and
    seen red.
- The README's first-run path is now executable as written (#231). The "older plugin" callout
  named a floor from the previous name's version numbering, which the shipped 1.0.0 plugin could never meet; it now states the 1.0.0
  floor that `AGENTS.md` sets and `/agrim-doctor` enforces, and the upgrade command
  `claude plugin update sigma@sigma` (the old `marketplace update` line only refreshed the
  listing). The Quickstart has one install per host (Claude Code, Codex, Cursor) behind a single
  `<SIGMA_REPO>` placeholder, names `/agrim-init` as the next step (with one line on when to add
  `/agrim-setup`), and adds "What `/agrim-init` will ask you" and "If `/agrim-init` says you lack
  access" with the exact commands the preflight prints. `--github` is no longer described as
  setting up the Projects board: it copies `.github/` templates and creates labels, and the loop
  creates the board. Rows marked "(opt-in)" that are on by default are relabelled, internal issue
  references are removed from the README, and no shipped file names the previous name's
  label-model version any more. `examples/hello-sdlc/README.md` no longer tells you to install a companion. The new
  `tests/test_readme_first_run.py` checks that every `/agrim-*` skill, repo script and
  `/agrim-init` flag the README names exists, and that the floor never exceeds the shipped version.
  Measured: a clean-HOME install from a local-path marketplace (`claude plugin marketplace add`,
  `claude plugin install sigma@sigma`, Claude Code 2.1.284) and the `/agrim-init` script gestures
  in a fresh repository. The Codex install lines follow Codex's published plugin CLI and were not
  run here.

- `tests/test_risk_detect.py` is no longer flaky on macOS (#244, #145). The root cause was in
  `skills/agrim-loop/scripts/risk-detect.sh`. It ran a per-command `LC_ALL=C grep` inside a
  process-substitution subshell. With Homebrew bash (linked to libintl), every locale assignment
  calls `setlocale()`, which calls into CoreFoundation, and CoreFoundation is not fork-safe. Under
  load, the forked subshell sometimes crashed with SIGSEGV, and because the script is fail-open,
  the crash looked like "no content hits". The script now sets `LC_ALL=C` once in the main shell
  and never assigns a locale variable again. It also prints `risk-detect: content scan incomplete`
  on stderr when the content scan dies before it finishes; it still exits 0 with valid JSON.
  Measured with the whole file at `-n 8` plus 12 busy loops: 17 of 110 runs failed before the fix
  and 0 of 160 after. Two new tests guard the fix, and both fail on the old script. One runs the
  script under xtrace and checks that the only locale assignment is the top-level pin. The other
  runs a copy of the script whose scan is killed partway through, and checks that it prints the
  stderr warning.
- Sigma now runs fully next to the plugin under its previous name and replaces it (#314, which
  reverses #240's refusal on the owner's direction; #251). With both installed and enabled, every
  Sigma skill, the loop and the watcher work normally: `/agrim-init`, `loop.py start`,
  `loop.py claim`/`record`, `watch_daemon.py` and its automatic start, and `migrate.py` proceed and
  print ONE notice line naming the exact uninstall command (`claude plugin uninstall <id>`, with
  `--scope` when the install has one; for Codex, the `config.toml` table to remove). Init, loop
  start and migrate always say it; the per-verb surfaces say it at most once per run
  (`.sdlc/state/coexist.notice`, 6 hours). `SIGMA_ALLOW_COEXIST=1` now only silences the notice.
  `/agrim-doctor`'s `coexistence` row is a WARN, never a failure; `coexist.py check` prints the
  cut-over steps and exits 0; the session-start hook adds one read-only line. In a repository the
  old plugin adopted, init and `loop.py start` print one `sigma: takeover:` line with the exact
  `migrate.py` dry-run command; `--apply` runs only when the user says yes. What stays impossible:
  two watchers on one `.sdlc` (the shared lock; a Sigma watcher that meets the old plugin's names
  it and the polite `watch.stop` lever, and never signals it), and `migrate.py --apply` while any
  watcher is live (exit 2, naming the same lever). A foreign `owner.json` is a notice, not a lock:
  init and loop start record Sigma as the owner. See `docs/upgrading.md`, "Switching over from the
  previous plugin".
  The one step that converts the registry now waits for the old plugin to stop. The old plugin
  reads a registry carrying Sigma's schema id as empty. So a goal it starts afterwards in a unit
  that exists only in `index.json` writes a record for that unit in its own schema, starting from
  nothing, and Sigma's `feature_sync.py show` and `fold` then served and saved that record in place
  of the full entry (title, owner, priority, tracking issue, branch and goals lost; `authorized`
  flipped to false). Five changes (#314, reviews of PR #319):
  - `migrate.py --apply` refuses (exit 2, nothing written, dry run shown) while the old plugin can
    still run on the repository. It prints the reason and the exact step:
    `claude plugin disable <id> --scope local` (checked against Claude Code's CLI in a fake home),
    or the Codex `config.toml` edit, then the rerun. `--replace-old-plugin` converts anyway, after a
    backup.
  - Before Sigma's first registry write on a repository where the old plugin can still run, it
    saves one copy of `.sdlc/features` to `.sdlc/state/backup/features-<time>/`. That directory is
    machine-local and git-ignored, and the copy is capped at 5,000 files or 64 MB. `migrate.py`
    never rewrites the copy. The check costs 0.08 ms per registry write (measured, macOS). The
    message gives the time it was taken and says to restore it only within the cut-over window
    (it predates every later write) and to prefer `feature_sync.py repair`.
  - The registry reader treats a unit record that still carries the old plugin's schema id, next to
    an `index.json` in Sigma's schema with an entry for that unit, as a DELTA onto that entry,
    never a replacement. The rule is keyed on the two schema ids only. A first version keyed on
    the record having no title/owner/tracking issue/priority/parent. That failed on the old
    plugin's very next pick, whose owner claim fills `owner`, and on its `define.py set-priority`:
    the record was served and folded again. The index entry now wins every field it has, the
    record only fills blanks, goals are unioned, a repository only the record names is added
    without a grant, and `authorized` is never taken from the record. `feature_sync.py fold`
    writes that merged view, and it refuses (exit 2, nothing written, loss and repair named) any
    result that loses a goal of any unit, or a field, repository or grant of a merged unit. The new
    `feature_sync.py repair` rewrites such records in Sigma's schema. Known edge: an ownership or
    priority change the old plugin makes after conversion is not applied while the entry has a
    value. Tested against the old plugin's real 1.4.25 pick, owner claim and `set-priority` code
    (opt-in: `SIGMA_TEST_PREDECESSOR_GIT`) and a stand-in that always runs.
  - `docs/upgrading.md` now also says what else the old plugin overwrites on a shared repository:
    Sigma-format withheld-findings indexes (dedup history and the upstream cap erased) and landing
    and propagation records (duplicates, not loss). These are why the old plugin is stopped first.
  - The docs, the notice, the takeover line and `coexist.py check` now give the order: stop the
    old plugin on the repository, migrate, then uninstall it. `coexist.py check` prints
    `claude plugin marketplace remove` with the marketplace from the plugin id. Every printed
    command is quoted for the platform (`list2cmdline` on Windows).
- Sigma detects the plugin under its previous name on the same repository (#240).
  `skills/agrim-loop/scripts/coexist.py` reads the Claude Code settings (`enabledPlugins` and
  hand-registered hooks, with local over project over user precedence, plus the managed settings;
  comments in settings files are accepted), Codex's `config.toml` (every TOML spelling of a plugin
  entry), the `.sdlc` owner markers, and the live watcher. As first written it refused (exit 2) on
  every write surface unless `SIGMA_ALLOW_COEXIST=1` was set; that never shipped in a release, and
  #314 above replaced it with the notice. Kept from #240: a plugin enabled but not installed on this
  machine is a note; hooks match by path, not by substring; a running watcher is identified as the
  old plugin's only by a directory named exactly the old name in its script path, never by the
  repository path it was given (on macOS and Windows, where the command line cannot be read, only
  beside another active signal); Sigma names a watcher it did not start instead of only reporting
  "already running"; new local state `.sdlc/state/owner.json` and `.sdlc/state/watch.owner`.
- `/agrim-init` now checks what the loop needs from git and `gh` before the first goal does
  (#229). The new `skills/agrim-init/scripts/preflight.py` (stdlib only) checks: a git repository,
  the `work.remote` remote (default `origin`, or which remotes exist), the base branch pushed
  there, `gh` installed, `gh auth status`, and the token's scopes: `repo`, `workflow`, `read:org`
  when the owner is an organization, `project` when a board is on. It parses both `gh` scope
  formats. A fine-grained or app token reports no scopes, so that case prints `CANNOT VERIFY`,
  never a pass. A directory that is not a git repository is refused before anything is written.
  Every other failure prints one line for each host (Claude Code, Codex, Cursor) with the exact
  command, plus what Sigma does meanwhile. When `work.enabled` is on but there is no remote (or no
  `gh`), init prints a decision: fix the cause, or turn `work.enabled` off. Two gestures act on
  it: `preflight.py local-only <sdlc>` and `use-remote <sdlc> <name>`. Nothing is switched off
  silently. `work.py start` now raises the same message in place of git's raw `fatal: 'origin'
  does not appear to be a git repository`. It asks only after the fetch has failed, so the
  measured call count on the success path is unchanged. `/agrim-doctor` runs the same checks as
  rows. Each fix comes from the check that failed, so with `gh` absent the fix is to install
  `gh`, where it used to say `gh auth login`. Every local git call is time-limited by
  `SIGMA_WATCH_CALL_TIMEOUT` (default 120s); the three network calls (`git ls-remote`,
  `gh auth status`, `gh api users/<owner>`) by the smaller of that and 15s, so a dead host reads
  `CANNOT VERIFY (timed out)` quickly. A call that runs over has its whole process tree killed
  (the Windows `taskkill` and the drain after it are bounded too). The SessionStart wizard
  (`cheap_only`) never runs `git ls-remote` or the owner lookup: with an unreachable ssh remote it
  used to stall about 75s in review; the test with a hanging `ls-remote` stub now measures 0.41s.
  Those two rows say "not checked here; run /agrim-doctor" and are never shown as a pass. A fresh
  `git init` with no commit still gets its remote checked and the DECISION printed. `gh auth
  status` reads the active account only (`--active`, with a fallback for older gh), so a stale
  second account no longer fails a valid one. A GitLab or Bitbucket remote gets "gh only supports
  GitHub hosts" and the local-only option, not `gh auth login -h gitlab.com`; a remote URL
  that cannot be parsed is not assumed to be github.com. Credentials in a remote URL
  (`user:token@`) are removed from any text shown. The SSO link names the real host (GitHub
  Enterprise too). `brew install` is suggested only when `brew` is on PATH. The wording now says
  that only opening a PR needs `gh`, and pushing works without it. Nothing prompts. The test suite now also guards `subprocess.Popen` against live `gh`
  calls, and child processes get an empty gh config. An ssh remote whose host is an
  `~/.ssh/config` alias (`git@github-work:o/r.git` with `Host github-work` -> `HostName
  github.com`, the common multi-account setup) is resolved through `ssh -G <host>` (local, no
  connection, at most 5s) and gh is asked about the real host; `ssh.github.com` (ssh over 443)
  reads as github.com. An alias nothing can resolve is `CANNOT VERIFY`, never a FAIL and never
  `gh auth login -h <alias>` (gh cannot log in to an alias), and a `(cannot verify)` row is never a
  SessionStart wizard step. A `ghu_` (GitHub App user) token is `CANNOT VERIFY` like other
  non-classic tokens, not "no scopes". A remote URL with more than two path segments (Bitbucket
  Server `/scm/o/r.git`, a GitLab subgroup, Azure DevOps) is treated as not GitHub and gets the
  DECISION. With `gh` absent and no `brew`/`winget`, the DECISION points at
  https://cli.github.com instead of "the commands above".

- `/agrim-init` now leaves a working verify command, and never leaves `verify.enforce` on with an
  empty command (#228). Before this, the shipped config refused `record done` for every goal,
  including the Quickstart demo. The new `skills/agrim-init/scripts/verify_detect.py` proposes a
  command by reading files only: pytest, `package.json` scripts.test, `go.mod`, `Cargo.toml`, a
  `Makefile` test target (its recipe is shown, as `package.json`'s script is) or a CI test step.
  Each candidate is printed with an id, a hash of its exact command. `verify_detect.py confirm
  <sdlc> <n> <id>` re-detects and records candidate `n`, turning enforce on, only if it still has
  that id. If the repository changed since the report, it refuses and stores nothing. So no
  repository text is ever pasted into a shell, and the stored command is exactly the one shown.
  Detection ignores hidden, cache and vendored directories and non-source files, so running pytest
  once, or the `AGENTS.md` that `--codex` writes, cannot change the candidates. The report is
  printed after every file `/agrim-init` writes. Its gestures name the scaffolded `.sdlc` by
  absolute, quoted path. A `.sdlc` that is a symlink is refused. `set .sdlc
  --command-file <file>` (or `-` for stdin) records your own command. `decline` keeps enforce off
  and records the reason. A CI step containing a shell metacharacter (`` ` $ ; & | < > ``) or a
  control character is never proposed: it is named by file only. Every printed line escapes
  control characters, so an ESC sequence in a repository file cannot repaint the terminal.
  Claude Code asks the user to choose. Codex and Cursor print the numbered candidates and the
  exact config line. Printed gestures and the demo's `verify_command` use the interpreter that is
  on PATH (`python3`, `python` or `py`). A goal's `verify_command: ''` now counts as empty in
  `loop.py`, as it already did in `/agrim-doctor`. A fresh config now ships `verify.enforce: false`, with the reason in `verify._why`. The
  `--demo` goal carries its own `verify_command`, so the Quickstart reaches `done`. The false
  instruction to fill in `.sdlc/project.md` is gone; the command is read only from goal
  `verify_command` or config `verify.command`. `/agrim-doctor` and the setup wizard flag enforce
  on with no command, with a one-line fix. `record done` now names a missing command rather than
  saying "run verify first".

- Feature-branch rebase upkeep no longer deletes branch content when the base holds a revert of the
  branch's own commits (#144). Before it pushes, upkeep now compares the branch tip's tree with the
  replayed tree. If any tracked path would disappear, or would be rolled back to a version the
  branch's own history already moved past (a reverted edit, or an undone rename), it refuses with
  the new `would-drop` outcome and pushes nothing. Base renames and ordinary base edits are allowed,
  and the branch's own deletions never count. The pick line says `was NOT rebased` and names the
  paths, a tracked issue is filed, and `/agrim-doctor` shows the unit as blocked until a clean pass
  clears it (not while `rebase_upkeep` is off or the unit is closed). `feature_rebase.py upkeep`
  exits 1 on it, and `rebase_brief.py rebase` runs the same check before its own force-push. The
  trade-offs: a plain upstream deletion, a move that rewrites past rename similarity, or a base
  reverting its own older change to a file the branch carries is refused the same way; a partial
  revert merged with other changes is not seen, and neither is a full base revert of a file the
  branch kept editing afterwards (the replay yields a version that never existed). The history read
  counts versions created by merge commits and the root commit, ignores chmod-only changes, pins its
  own git config so a user's `log.showRoot`/`log.diffMerges`/colour settings cannot switch it off,
  decodes paths as UTF-8, and fails closed after `SIGMA_REBASE_GUARD_TIMEOUT` seconds (default 120).
  The `agrim-rebase` skill's single push chokepoint, `rebase_brief.push_branch`, runs the same check
  against the commit the lease would overwrite, so `rebase_brief.py rebase`, Slack `--rebase`, the
  conflict walker's final push and its manual-recovery push all refuse a push that would lose
  content, naming the paths; only a path the walk resolved by deletion is that human's decision. See
  `docs/branching-model.md` §3b and §15.
- Upgrade path from the plugin's previous name (#239). A repository adopted under the previous
  name's 1.4.x releases now works under Sigma with no data loss. Sigma reads the old schema ids
  (features, landing, withheld and propagation records), the old feature-doc and Codex
  `AGENTS.md` markers, the old environment-variable prefix (`SIGMA_*` wins when both are set), the
  renamed `drift_watch.channels` key, and the old PR and issue markers, so an old `block` comment
  on an open PR still blocks it. One helper, `skills/agrim-loop/scripts/legacy.py`, does all of
  this reading.
- New: `skills/agrim-doctor/scripts/migrate.py`, a one-shot, idempotent rewrite of that state to
  Sigma's names. It is a dry run by default and writes only with `--apply`. It swaps text in place
  and checks each result by reading it back. It refuses (exit 2) anything it cannot rewrite with
  certainty, leaves history alone, lists environment variables by name only, and refuses to run
  while a watcher is live. See `docs/upgrading.md`.
- Cross-repository propagation no longer overwrites a sibling repository's registry file that
  still carries the old schema id.
- Labels exist before the first pick (#230). `/agrim-init --github` (when `origin` is on GitHub),
  `setup.py labels` and `loop.py start` in github mode now create the ten `sdlc:*` labels and
  `priority:P0`–`P3`. Each run reads the repository's labels once over REST and creates only the
  missing ones, so an existing label is never recoloured and a bootstrapped repo costs one read,
  no writes. Every label is reported as `created`, `existed` or `FAILED: <reason>`; "ensured" is
  printed only when all were measured present, and any failure exits non-zero naming the label
  (`loop.py start` refuses to start). Previously `setup.py labels` printed "ensured" even when
  every create had been refused. When no open issue carries `sdlc:goal`, `loop.py next` still
  prints a bare `DONE` on stdout and now says `0 issues carry sdlc:goal — label one to start` on
  stderr.

### Earlier internal 1.0.0 draft (dated 2026-09-29, kept as history)

The first release of the public core: a gated software development lifecycle for coding agents,
run from GitHub issues, with every phase reviewed before the next one starts.

- Seven gated phases for every goal: goal, research, plan, plan review, implement, review and
  retrospective. Each phase writes an artifact the next one reads, and a review verdict is needed
  before any code is edited.
- `/agrim-goal` runs one goal through all seven phases with an approval gate at each boundary, for
  supervised, end-to-end work.
- `/agrim-loop` drains a backlog autonomously: it claims goals, dispatches fresh phase agents, opens
  verified pull requests, and parks or continues each goal until stopped or out of budget.
- Work is tracked where it already lives: GitHub issues, a project board, and the `sdlc:*` label
  model (goal membership, in-progress, blocked, blocking, parked, needs-confirmation).
- `/agrim-doctor` checks the project setup, the dependencies and the host, and prints the fix
  command for anything not ready. `/agrim-init` scaffolds a project's `.sdlc/` layer and
  `/agrim-setup` adopts the kit into an existing repository.
- A local action log records what each goal did; `/agrim-log` reads it back as live status, and
  `/agrim-status` shows the backlog, the current iteration and the review queue.
- One renderer builds every status line, so a single glance names the goal, the phase and what is
  happening right now.
- Host-agnostic by design: the full pipeline is validated on Claude Code, and a Codex adapter runs
  the same skills and scripts there (a complete Codex goal through pull-request merge is still
  unverified). A Cursor adapter ships as experimental, not yet verified in a live Cursor session.
  Lifecycles live in the kit's own Python and in git, never in one host's hooks.
- Safe by default: nothing sends data off the machine, spawns a background process, or consumes
  quota without the operator opting in.
- Released under the MIT licence.
