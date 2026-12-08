"""#2320: the project's verify command, run on the UNCHANGED code and recorded before implement may start.

Real git, real verify command, real CLI processes. Gate switch: `gates.phase_record` (with `action_log`), as the other
phase gates. The run takes `loop.py verify`'s own execution path and trust.
"""
import hashlib
import importlib.util
import json
import os
import pathlib
import subprocess
import sys

import pytest

S = pathlib.Path(__file__).resolve().parent.parent / "skills" / "sigma-loop" / "scripts"
GOAL = ".sdlc/goals/0001-x.md"
STEM = "0001-x"
COMMAND = "bash scripts/verify.sh"
ENV = {**os.environ, "SIGMA_ALLOW_COEXIST": "1", "GIT_CONFIG_GLOBAL": os.devnull, "PYTHONDONTWRITEBYTECODE": "1"}
for _k in ("CLAUDE_CODE_SESSION_ID", "CLAUDE_SESSION_ID", "CLAUDECODE", "CODEX_SESSION_ID", "CODEX_THREAD_ID",
           "SIGMA_TRUSTED_VERIFY_SHA256", "SIGMA_RESOURCE_MODE", "PYTEST_ADDOPTS"):
    ENV.pop(_k, None)


def mod(name):
    spec = importlib.util.spec_from_file_location(name, S / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True, env=ENV).stdout


def cli(root, script, *args, env=None):
    return subprocess.run([sys.executable, str(S / script), *map(str, args)], cwd=root, capture_output=True,
                          text=True, env={**ENV, **(env or {})})


def config(root, gate=True, command=COMMAND, **extra):
    verify = {"command": command} if command else {}
    verify.update(extra.pop("verify", {}))
    (root / ".sdlc/config.json").write_text(json.dumps(
        {"action_log": {"enabled": True}, "gates": {"phase_record": {"enabled": gate}},
         "resource": {"mode": "off"}, "verify": verify, **extra}))


def project(tmp_path, trust=True, **kw):
    root = tmp_path / "repo"
    for sub in (".sdlc/goals", ".sdlc/state", ".sdlc/plans", "tests", "scripts"):
        (root / sub).mkdir(parents=True)
    (root / ".gitignore").write_text(".sdlc/state/\n__pycache__/\n.pytest_cache/\n")
    (root / "app.py").write_text("VALUE = 1\n")
    (root / "tests/test_old.py").write_text("def test_ok():\n    assert True\n\ndef test_broken():\n    assert False\n")
    (root / "scripts/verify.sh").write_text(f'exec "{sys.executable}" -m pytest -q tests\n')
    config(root, **kw)
    (root / GOAL).write_text("---\nstatus: open\n---\n# Goal x\n")
    (root / f".sdlc/plans/{STEM}.md").write_text("# Plan\n\n## Tests\n- `tests/test_new.py`\n")
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.email", "t@example.invalid")
    git(root, "config", "user.name", "t")
    commit(root, "base")
    if trust:
        git(root, "config", "sigma.allowRepositoryShellCommands", "true")
    return root


def commit(root, message):
    git(root, "add", "-A")
    git(root, "commit", "-qm", message)


def script(root, body):
    (root / "scripts/verify.sh").write_text(body)
    commit(root, "script")


def approve_plan(root):
    sha = hashlib.sha256((root / f".sdlc/plans/{STEM}.md").read_bytes()).hexdigest()
    r = cli(root, "work.py", "record-plan-review", ".sdlc", GOAL, "--verdict", "SOUND", "--plan-sha256", sha,
            "--agent-id", "rev1")
    assert r.returncode == 0, r.stderr


def start(root, **kw):
    return cli(root, "phase_report.py", "start", ".sdlc", GOAL, "implement", "--model", "sonnet", **kw)


def record(root, *extra, **kw):
    return cli(root, "before_run.py", "record", ".sdlc", GOAL, *extra, **kw)


def compare(root):
    return cli(root, "before_run.py", "compare", ".sdlc", GOAL)


def record_file(root):
    return root / f".sdlc/state/before/{STEM}.jsonl"


def rows(root):
    f = record_file(root)
    return [json.loads(x) for x in f.read_text().splitlines()] if f.is_file() else []


def rewrite(root, **change):
    record_file(root).write_text(json.dumps({**rows(root)[-1], **change}) + "\n")


def work_record(root, base, branch, **extra):
    p = mod("work").record_path(root / ".sdlc", STEM)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"worktree": str(root), "branch": branch, "base": base, **extra}))


def ready(tmp_path, **kw):
    root = project(tmp_path, **kw)
    approve_plan(root)
    return root


def test_implement_start_is_refused_without_the_record_and_prints_the_command(tmp_path):
    r = start(ready(tmp_path))
    assert r.returncode == 2, r.stderr
    assert 'before_run.py record .sdlc ' + GOAL in r.stderr      # #2338: absolute path, runnable as printed


def test_a_red_verify_on_unchanged_code_is_a_recorded_baseline(tmp_path):
    root = ready(tmp_path)
    r = record(root)
    assert r.returncode == 0, r.stderr
    row = rows(root)[-1]
    assert row["status"] == "ran" and row["base_sha"] == git(root, "rev-parse", "HEAD").strip()
    assert row["commands"] == [COMMAND] and row["selection"] is None and row["trust"] == "git-local"
    assert row["exit"] == 1 and row["failing"] == ["tests/test_old.py::test_broken"] and row["failing_complete"]
    assert start(root).returncode == 0


def test_output_with_no_readable_ids_is_still_a_baseline(tmp_path):
    root = project(tmp_path)
    script(root, "echo boom\nexit 3\n")
    approve_plan(root)
    assert record(root).returncode == 0
    row = rows(root)[-1]
    assert (row["status"], row["exit"], row["failing"], row["failing_complete"]) == ("ran", 3, [], False)
    assert start(root).returncode == 0


def test_a_green_verify_records_exit_zero_with_nothing_failing(tmp_path):
    root = project(tmp_path)
    script(root, "true\n")
    approve_plan(root)
    assert record(root).returncode == 0
    row = rows(root)[-1]
    assert (row["exit"], row["failing"], row["failing_complete"]) == (0, [], True)


@pytest.mark.parametrize("change", ["edit", "untracked", "commit", "old_test", "conftest", "requirements"])
def test_a_run_after_production_files_changed_is_rejected(tmp_path, change):
    root = ready(tmp_path)
    if change == "commit":
        git(root, "checkout", "-q", "-b", "sdlc/" + STEM)
        work_record(root, "main", "sdlc/" + STEM)
        (root / "app.py").write_text("VALUE = 2\n")
        git(root, "commit", "-qam", "impl")
    elif change == "edit":
        (root / "app.py").write_text("VALUE = 2\n")
    elif change == "untracked":
        (root / "more.py").write_text("x = 1\n")
    elif change == "old_test":
        (root / "tests/test_old.py").write_text("def test_ok():\n    pass\n")
    elif change == "conftest":
        (root / "tests/conftest.py").write_text("\n")
    else:
        (root / "requirements.txt").write_text("x\n")
    r = record(root)
    assert r.returncode == 2 and "changed from base" in r.stderr, r.stderr
    assert "add it to .gitignore or delete it" in r.stderr and rows(root) == []
    assert start(root).returncode == 2


def test_new_test_files_and_docs_do_not_count_as_a_production_change(tmp_path):
    root = ready(tmp_path)
    (root / "tests/test_new.py").write_text("def test_n():\n    assert False\n")
    (root / "NOTES.md").write_text("n\n")
    (root / ".gitignore").write_text(".sdlc/state/\n__pycache__/\n.pytest_cache/\nbuild/\n")
    assert record(root).returncode == 0


def rewriting(tmp_path, body):
    """A project with a tracked lockfile whose verify command is `body`."""
    root = project(tmp_path)
    (root / "package-lock.json").write_text("{}\n")
    script(root, body)
    approve_plan(root)
    return root


def test_a_verify_that_rewrites_a_tracked_file_is_recorded_with_what_it_touched(tmp_path):
    root = rewriting(tmp_path, "echo new > package-lock.json\necho x > coverage.xml\necho n > NOTES.md\n")
    r = record(root)
    assert r.returncode == 0, r.stderr
    row = rows(root)[-1]
    assert (row["status"], row["exit"]) == ("ran", 0)
    assert row["touched"] == ["coverage.xml", "package-lock.json"]
    assert "package-lock.json" in r.stdout and "git checkout --" in r.stdout
    assert start(root).returncode == 0


def test_the_touched_advice_never_says_restore_unconditionally_and_names_both_sets(tmp_path):
    """#2332: a file someone else edited during the run lands in `touched`; the advice must not discard it blindly."""
    root = rewriting(tmp_path, "echo new > package-lock.json\n")
    (root / "NOTES.md").write_text("mine\n")  # modified before the run, allowed as documentation
    r = record(root)
    assert r.returncode == 0, r.stderr
    out = " ".join(r.stdout.split())
    assert "the run changed: package-lock.json" in out
    assert "git diff -- <file>" in out
    assert "only if you did not edit it" in out
    assert "already modified before the run" in out and "NOTES.md" in out
    assert "They are not your change" not in out
    assert "NOTES.md" not in out.split("already modified before the run")[0]


def test_the_refusal_advice_to_restore_is_conditional_too(tmp_path):
    root = rewriting(tmp_path, "echo new > package-lock.json\n")
    assert record(root).returncode == 0
    again = record(root)
    err = " ".join(again.stderr.split())
    assert "only if you did not edit it" in err and "git diff -- <file>" in err


def test_a_tree_changed_before_the_run_still_refuses_and_says_how_to_restore(tmp_path):
    root = rewriting(tmp_path, "echo new > package-lock.json\n")
    assert record(root).returncode == 0
    again = record(root)
    assert again.returncode == 2 and "changed from base" in again.stderr, again.stderr
    assert "git checkout -- <file>" in again.stderr and len(rows(root)) == 1
    git(root, "checkout", "--", "package-lock.json")
    assert record(root).returncode == 0 and len(rows(root)) == 2


def test_a_run_that_touches_nothing_records_an_empty_list(tmp_path):
    root = ready(tmp_path)
    assert record(root).returncode == 0
    assert rows(root)[-1]["touched"] == []


def test_an_unfinished_run_that_rewrote_a_file_is_excused_only_with_what_it_touched(tmp_path):
    root = rewriting(tmp_path, "echo new > package-lock.json\nnosuchcommand_2320\n")
    assert record(root).returncode == 2 and rows(root) == []
    git(root, "checkout", "--", "package-lock.json")
    r = record(root, "--cannot-run", "tool missing")
    assert r.returncode == 0, r.stderr
    row = rows(root)[-1]
    assert row["kind"] == "run-failed" and row["touched"] == ["package-lock.json"]


def test_a_command_killed_by_a_signal_is_not_a_baseline(tmp_path):
    root = project(tmp_path)
    script(root, "bash -c 'kill -TERM $$'\n")
    approve_plan(root)
    r = record(root)
    assert r.returncode == 2 and "143" in r.stderr and rows(root) == [], r.stderr


def test_a_child_that_exits_137_normally_is_refused_saying_it_cannot_be_told_from_a_signal(tmp_path):
    root = project(tmp_path)
    script(root, "exit 137\n")
    approve_plan(root)
    r = record(root)
    assert r.returncode == 2 and rows(root) == [], r.stderr
    for clause in ("exited 137", "above 128", "128+9", "cannot tell", "exit 1"):
        assert clause in r.stderr, (clause, r.stderr)
    r = record(root, "--cannot-run", "runner exits with its failure count")
    assert r.returncode == 0, r.stderr
    row = rows(root)[-1]
    assert row["kind"] == "run-failed" and row["exit"] == 137 and row["exit_reading"] == "signal-or-exit"
    assert "exited 137" in row["error"]


def test_a_shell_wrapper_whose_child_was_killed_is_reported_as_the_same_ambiguous_case(tmp_path):
    root = project(tmp_path)
    script(root, "bash -c 'kill -KILL $$'\ncode=$?\nexit $code\n")
    approve_plan(root)
    r = record(root)
    assert r.returncode == 2 and rows(root) == [], r.stderr
    assert "exited 137" in r.stderr and "128+9" in r.stderr and "cannot tell" in r.stderr, r.stderr


def test_a_command_killed_directly_by_a_signal_is_reported_as_a_signal(tmp_path, monkeypatch):
    # Through `sh -c` a killed child surfaces as 128+N here, so a negative code is only reachable by faking the
    # runner's result: the seam is `_prove`, which returns what `loop.before_run_proving` returns.
    root = ready(tmp_path)
    br = mod("before_run")
    real = br._prove
    def killed(*a, **k):
        done = real(*a, **k)
        done["proc"] = subprocess.CompletedProcess(done["commands"], -9, "", "")
        return done
    monkeypatch.setattr(br, "_prove", killed)
    monkeypatch.chdir(root)
    with pytest.raises(br.Refused) as e:
        br.record(root / ".sdlc", GOAL)
    assert "killed by signal 9" in str(e.value) and "cannot tell" not in str(e.value)
    assert rows(root) == []
    row = br.record(root / ".sdlc", GOAL, cannot_run="killed by the OOM killer")
    assert row["exit"] == -9 and row["exit_reading"] == "signal" and "killed by signal 9" in row["error"]


def test_a_timeout_with_a_signal_shaped_code_records_no_exit_reading(tmp_path, monkeypatch):
    root = ready(tmp_path)
    br = mod("before_run")
    real = br._prove
    def timed_out(*a, **k):
        done = real(*a, **k)
        done["proc"] = subprocess.CompletedProcess(done["commands"], -9, "", "")
        done["guarded"] = _Done("timeout", None)
        return done
    monkeypatch.setattr(br, "_prove", timed_out)
    row = br.record(root / ".sdlc", GOAL, cannot_run="timed out")
    assert "did not finish (timeout)" in row["error"] and "exit_reading" not in row


@pytest.mark.parametrize("code,reading", [(-9, "signal"), (-15, "signal"), (129, "signal-or-exit"), (137, "signal-or-exit"),
                                          (128 + __import__("signal").NSIG - 1, "signal-or-exit"),
                                          (126, "not-run"), (127, "not-run"),
                                          (0, ""), (1, ""), (128, ""), (255, "")])
def test_the_reading_of_an_unfinished_exit_code(code, reading):
    assert mod("before_run").exit_reading(code) == reading
    why = mod("before_run").unfinished(code, None)
    assert (why == "") is (reading == "")
    if reading == "signal":
        assert "killed by signal %d" % -code in why and "cannot tell" not in why
    if reading == "signal-or-exit":
        assert "128+%d" % (code - 128) in why and "cannot tell" in why and "exit 1" in why and str(code) in why
    if reading == "not-run":
        assert "signal" not in why


def test_a_change_is_rejected_even_without_a_verify_command(tmp_path):
    root = ready(tmp_path, command=None)
    (root / "app.py").write_text("VALUE = 2\n")
    r = record(root)
    assert r.returncode == 2 and "changed from base" in r.stderr and rows(root) == []


def test_no_verify_command_is_typed_and_stops_being_true_when_one_is_configured(tmp_path):
    root = ready(tmp_path, trust=False, command=None)
    assert record(root).returncode == 0
    row = rows(root)[-1]
    assert (row["status"], row["kind"]) == ("not-applicable", "no-verify-command")
    assert start(root).returncode == 0
    (root / f".sdlc/state/log/{STEM}.jsonl").unlink()
    approve_plan(root)
    config(root)
    r = start(root)
    assert r.returncode == 2 and "verify command" in r.stderr


def test_without_a_grant_nothing_runs_and_nothing_is_recorded(tmp_path):
    root = ready(tmp_path, trust=False)
    for extra in ((), ("--cannot-run", "cloud")):
        r = record(root, *extra)
        assert r.returncode == 2 and "REFUSED" in r.stderr and rows(root) == [], r.stderr


def test_the_environment_approval_that_covers_verify_covers_the_before_run(tmp_path):
    root = ready(tmp_path, trust=False)
    git(root, "remote", "add", "origin", "https://github.com/owner/repo.git")
    wrong = mod("shell_policy").approval_value("owner/repo", "bash other.sh")
    assert record(root, env={"SIGMA_TRUSTED_VERIFY_SHA256": wrong}).returncode == 2 and rows(root) == []
    good = mod("shell_policy").approval_value("owner/repo", COMMAND)
    r = record(root, env={"SIGMA_TRUSTED_VERIFY_SHA256": good})
    assert r.returncode == 0, r.stderr
    assert rows(root)[-1]["trust"] == "environment"


def test_the_run_goes_through_the_resource_guard_like_verify(tmp_path):
    root = project(tmp_path, resource={"mode": "observe"})
    script(root, 'test -n "$SIGMA_VERIFY_WORKERS"\n')
    approve_plan(root)
    r = record(root, env={"HOME": str(tmp_path / "home")})
    assert r.returncode == 0, r.stderr
    assert rows(root)[-1]["exit"] == 0


def test_a_command_that_could_not_run_needs_a_stated_reason(tmp_path):
    root = project(tmp_path)
    script(root, "nosuchcommand_2320\n")
    approve_plan(root)
    first = record(root)
    assert first.returncode == 2 and "--cannot-run" in first.stderr and rows(root) == [], first.stderr
    assert record(root, "--cannot-run", "  ").returncode == 2 and rows(root) == []
    assert record(root, "--cannot-run", "tool missing here").returncode == 0
    row = rows(root)[-1]
    assert (row["status"], row["kind"], row["reason"]) == ("not-applicable", "run-failed", "tool missing here")
    assert "127" in row["error"]
    assert start(root).returncode == 0


def test_cannot_run_does_not_skip_a_run_that_completes(tmp_path):
    root = ready(tmp_path)
    r = record(root, "--cannot-run", "I would rather not")
    assert r.returncode == 0 and rows(root)[-1]["status"] == "ran"


class _Done:
    def __init__(self, outcome="ok", code=0, hold=None):
        self.result = type("R", (), {"outcome": outcome, "code": code})()
        self.hold = hold


@pytest.mark.parametrize("returncode,guarded,done", [
    (0, None, True), (1, None, True), (2, _Done("failed", 2), True),
    (126, None, False), (127, None, False), (-9, None, False),
    (128, None, True), (129, None, False), (137, None, False), (143, None, False), (255, None, True),
    (1, _Done("timeout", None), False), (1, _Done("refused", None), False), (1, _Done("error", None), False),
    (1, _Done("stopped", None), False),
])
def test_only_a_run_that_finished_is_a_baseline(returncode, guarded, done):
    assert (mod("before_run").unfinished(returncode, guarded) == "") is done


def test_affected_verify_uses_the_after_runs_selection_over_what_exists(tmp_path):
    affected = {"affected": {"enabled": True, "command": f'"{sys.executable}" -m pytest -q {{files}}'}}
    root = project(tmp_path, verify=affected)
    (root / "tests/test_mapped.py").write_text("def test_m():\n    assert True\n")
    commit(root, "mapped")
    git(root, "branch", "feature/u")
    git(root, "remote", "add", "origin", str(root))
    git(root, "fetch", "-q", "origin")
    work_record(root, "feature/u", "main", remote="origin")
    plan = root / f".sdlc/plans/{STEM}.md"
    plan.write_text("# Plan\n\n## Test map\n- AC-1: tests/test_mapped.py::test_m, tests/test_new.py::test_n\n")
    approve_plan(root)
    r = record(root)
    assert r.returncode == 0, r.stderr
    row = rows(root)[-1]
    assert row["selection"] == ["tests/test_mapped.py"] and row["exit"] == 0
    assert not (root / ".sdlc/affected").exists()                  # the before run records no feature group
    assert compare(root).returncode == 0
    plan.write_text("# Plan v2\n\n## Test map\n- AC-1: tests/test_old.py::test_ok\n")
    approve_plan(root)
    r = start(root)
    assert r.returncode == 2 and "plan changed" in r.stderr


def test_compare_of_a_full_before_run_runs_the_full_command_again(tmp_path):
    root = affected_record(tmp_path)
    rewrite(root, selection=None)
    done = mod("before_run")
    seen, real = [], done._prove
    done._prove = lambda s, g, r, files=None: (seen.append(files), real(s, g, r, files))[1]
    done.compare(str(root / ".sdlc"), GOAL)
    assert seen == [[]]
    assert mod("loop").before_run_proving(str(root / ".sdlc"), GOAL, str(root), [])["selection"] is None


def test_a_changed_verify_command_needs_a_new_run(tmp_path):
    root = ready(tmp_path)
    assert record(root).returncode == 0
    config(root, command="bash scripts/verify.sh --again")
    r = start(root)
    assert r.returncode == 2 and "verify command" in r.stderr


def test_a_record_for_a_base_that_is_not_in_this_history_is_refused(tmp_path):
    root = ready(tmp_path)
    assert record(root).returncode == 0
    rewrite(root, base_sha="0" * 40)
    r = start(root)
    assert r.returncode == 2 and "history" in r.stderr


@pytest.mark.parametrize("bad", [{"goal": "other"}, {"status": "green"}, {"exit": None},
                                 {"status": "not-applicable", "kind": "felt-like-it"}])
def test_a_malformed_or_foreign_record_is_refused(tmp_path, bad):
    root = ready(tmp_path)
    assert record(root).returncode == 0
    rewrite(root, **bad)
    assert start(root).returncode == 2


def test_the_newest_row_counts(tmp_path):
    root = ready(tmp_path)
    assert record(root).returncode == 0
    old = {**rows(root)[-1], "at": 1, "goal": "other"}
    record_file(root).write_text(json.dumps(old) + "\n" + json.dumps(rows(root)[-1]) + "\n")
    assert start(root).returncode == 0


def test_without_git_the_typed_reason_is_recorded_and_it_is_not_accepted_once_there_is_git(tmp_path):
    root = project(tmp_path)
    (root / ".git").rename(tmp_path / "gitdir")
    approve_plan(root)
    assert record(root).returncode == 0
    assert rows(root)[-1]["kind"] == "no-git"
    (tmp_path / "gitdir").rename(root / ".git")
    r = start(root)
    assert r.returncode == 2 and "there is" in r.stderr
    (root / ".git").rename(tmp_path / "gitdir")
    assert start(root).returncode == 0


def test_restarting_implement_after_the_code_changed_is_not_refused(tmp_path):
    root = ready(tmp_path)
    assert record(root).returncode == 0 and start(root).returncode == 0
    (root / "app.py").write_text("VALUE = 2\n")
    record_file(root).unlink()
    assert start(root).returncode == 0


def test_the_gate_follows_the_phase_record_switch(tmp_path):
    assert start(ready(tmp_path, gate=False)).returncode == 0


def test_the_record_does_not_replace_the_plan_review_gate(tmp_path):
    root = project(tmp_path)
    assert record(root).returncode == 0
    r = start(root)
    assert r.returncode == 2 and "plan-review" in r.stderr


def test_an_error_while_reading_the_record_refuses(tmp_path):
    root = ready(tmp_path)
    record_file(root).mkdir(parents=True)
    assert start(root).returncode == 2


def evidence_on_the_branch(root):
    note, refusal = mod("evidence_store").persist(root / ".sdlc", STEM, root)
    assert not refusal
    commit(root, "evidence")
    git(root, "branch", "-f", "sdlc/" + STEM)
    return note


def test_the_record_comes_back_in_a_fresh_container(tmp_path):
    root = ready(tmp_path)
    assert record(root).returncode == 0
    assert "before-run.jsonl" in evidence_on_the_branch(root)
    want = rows(root)
    record_file(root).unlink()
    r = start(root)
    assert r.returncode == 0, r.stderr
    assert rows(root) == want


def in_flight(tmp_path, tamper=False):
    """A goal that started implement with no before run (before this gate existed): its branch carries the phase
    log; the fresh container's local log already holds a `claimed` row, so restore leaves it alone."""
    root = ready(tmp_path, gate=False)
    assert start(root).returncode == 0
    assert "phase-log.jsonl" in mod("evidence_store").persist(root / ".sdlc", STEM, root)[0]
    if tamper:
        f = root / f".sdlc/evidence/goals/{STEM}/phase-log.jsonl"
        f.write_text(f.read_text() + "\n")
    commit(root, "evidence")
    git(root, "branch", "sdlc/" + STEM)
    config(root)
    (root / f".sdlc/state/log/{STEM}.jsonl").write_text(json.dumps({"kind": "claimed", "goal": STEM}) + "\n")
    approve_plan(root)
    (root / "app.py").write_text("VALUE = 2\n")
    return root


def test_an_in_flight_goal_resumes_when_the_branch_shows_implement_started(tmp_path):
    r = start(in_flight(tmp_path))
    assert r.returncode == 0, r.stderr


def test_an_in_flight_goal_resumes_after_the_plan_changed_during_implement(tmp_path):
    root = in_flight(tmp_path)
    (root / f".sdlc/plans/{STEM}.md").write_text("# Plan v2\n\n## Tests\n- `tests/test_old.py`\n")
    approve_plan(root)
    r = start(root)
    assert r.returncode == 0, r.stderr


def test_a_branch_phase_log_with_a_wrong_digest_does_not_open_the_gate(tmp_path):
    r = start(in_flight(tmp_path, tamper=True))
    assert r.returncode == 2 and "no before run" in r.stderr, r.stderr


def test_a_branch_log_without_an_implement_start_does_not_open_the_gate(tmp_path):
    root = ready(tmp_path)
    evidence_on_the_branch(root)
    assert start(root).returncode == 2


TWO = ("def test_ok():\n    assert {0}\n\ndef test_broken():\n    assert {1}\n")


def test_compare_reports_newly_failing_and_fixed_ids(tmp_path):
    root = ready(tmp_path)
    assert record(root).returncode == 0
    same = compare(root)
    assert same.returncode == 0 and "0 newly failing" in same.stdout, same.stdout + same.stderr
    (root / "tests/test_old.py").write_text(TWO.format("False", "True"))
    diff = compare(root)
    assert diff.returncode == 1, diff.stdout
    assert "newly failing: tests/test_old.py::test_ok" in diff.stdout
    assert "fixed: tests/test_old.py::test_broken" in diff.stdout


def test_compare_flags_a_command_that_was_green_before(tmp_path):
    root = project(tmp_path)
    script(root, "test ! -e broke.txt\n")
    approve_plan(root)
    assert record(root).returncode == 0
    (root / "broke.txt").write_text("x")
    r = compare(root)
    assert r.returncode == 1 and "exit 0 before, 1 now" in r.stdout, r.stdout


def test_compare_says_unknown_when_red_both_times_without_ids(tmp_path):
    root = project(tmp_path)
    script(root, "exit 1\n")
    approve_plan(root)
    assert record(root).returncode == 0
    r = compare(root)
    assert r.returncode == 3 and "cannot tell" in r.stdout, r.stdout


def test_compare_refuses_without_a_grant_or_a_record(tmp_path):
    root = ready(tmp_path)
    r = compare(root)
    assert r.returncode == 2 and "no before run" in r.stderr
    assert record(root).returncode == 0
    git(root, "config", "--unset", "sigma.allowRepositoryShellCommands")
    r = compare(root)
    assert r.returncode == 2 and "REFUSED" in r.stderr


def test_compare_never_runs_a_command_or_an_option_taken_from_the_record(tmp_path):
    root = ready(tmp_path)
    assert record(root).returncode == 0
    rewrite(root, commands=["touch pwned"])
    r = compare(root)
    assert r.returncode == 2 and "verify command" in r.stderr and not (root / "pwned").exists()
    rewrite(root, commands=[COMMAND], selection=["--version"])
    r = compare(root)
    assert r.returncode == 2 and not (root / "pwned").exists(), r.stdout


def affected_record(tmp_path):
    """A recorded affected before run (needs the git-local grant, as the after run does)."""
    affected = {"affected": {"enabled": True, "command": f'"{sys.executable}" -m pytest -q {{files}}'}}
    root = project(tmp_path, verify=affected)
    (root / "tests/test_mapped.py").write_text("def test_m():\n    assert True\n")
    commit(root, "mapped")
    git(root, "branch", "feature/u")
    git(root, "remote", "add", "origin", "https://github.com/owner/repo.git")
    git(root, "update-ref", "refs/remotes/origin/feature/u", "HEAD")
    work_record(root, "feature/u", "main", remote="origin")
    (root / f".sdlc/plans/{STEM}.md").write_text("# Plan\n\n## Test map\n- AC-1: tests/test_mapped.py::test_m\n")
    assert record(root).returncode == 0
    assert rows(root)[-1]["selection"] == ["tests/test_mapped.py"]
    return root


def test_compare_of_an_affected_run_is_never_run_under_the_environment_approval(tmp_path):
    root = affected_record(tmp_path)
    git(root, "config", "--unset", "sigma.allowRepositoryShellCommands")
    good = mod("shell_policy").approval_value("owner/repo", COMMAND)
    r = cli(root, "before_run.py", "compare", ".sdlc", GOAL, env={"SIGMA_TRUSTED_VERIFY_SHA256": good})
    assert r.returncode == 2 and "no longer applies" in r.stderr, r.stdout + r.stderr


@pytest.mark.parametrize("name", ["-q", "ABSOLUTE", "tests/gone.py"])
def test_compare_refuses_a_selection_entry_that_is_not_a_plain_repository_file(tmp_path, name):
    root = affected_record(tmp_path)
    if name == "-q":
        (root / "-q").write_text("x")
    if name == "ABSOLUTE":
        name = str(root / "tests/test_mapped.py")
    rewrite(root, selection=[name])
    r = compare(root)
    assert r.returncode == 2 and "plain repository path" in r.stderr, r.stdout + r.stderr
