"""#2320: the affected tests run on the UNCHANGED code, recorded before implement may start.

Real git, real pytest, real CLI processes. Gate switch: `gates.phase_record` (with `action_log`), as the other phase
gates.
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
ENV = {**os.environ, "SIGMA_ALLOW_COEXIST": "1", "GIT_CONFIG_GLOBAL": os.devnull, "PYTHONDONTWRITEBYTECODE": "1"}
for _k in ("CLAUDE_CODE_SESSION_ID", "CLAUDE_SESSION_ID", "CLAUDECODE", "CODEX_SESSION_ID", "CODEX_THREAD_ID"):
    ENV.pop(_k, None)


def mod(name):
    spec = importlib.util.spec_from_file_location(name, S / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True, env=ENV).stdout


def cli(root, script, *args):
    return subprocess.run([sys.executable, str(S / script), *map(str, args)], cwd=root, capture_output=True,
                          text=True, env=ENV)


def project(tmp_path, tests="- `tests/test_old.py::test_ok`\n- `tests/test_new.py`\n", trust=True, gate=True):
    root = tmp_path / "repo"
    for sub in (".sdlc/goals", ".sdlc/state", ".sdlc/plans", "tests"):
        (root / sub).mkdir(parents=True)
    (root / ".gitignore").write_text(".sdlc/state/\n__pycache__/\n.pytest_cache/\n")
    (root / "app.py").write_text("VALUE = 1\n")
    (root / "tests/test_old.py").write_text("def test_ok():\n    assert True\n\ndef test_broken():\n    assert False\n")
    (root / ".sdlc/config.json").write_text(json.dumps(
        {"action_log": {"enabled": True}, "gates": {"phase_record": {"enabled": gate}}}))
    (root / GOAL).write_text("---\nstatus: open\n---\n# Goal x\n")
    (root / f".sdlc/plans/{STEM}.md").write_text("# Plan\n\n## Tests\n" + tests)
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.email", "t@example.invalid")
    git(root, "config", "user.name", "t")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "base")
    if trust:
        git(root, "config", "sigma.allowRepositoryShellCommands", "true")
    return root


def approve_plan(root):
    sha = hashlib.sha256((root / f".sdlc/plans/{STEM}.md").read_bytes()).hexdigest()
    r = cli(root, "work.py", "record-plan-review", ".sdlc", GOAL, "--verdict", "SOUND", "--plan-sha256", sha,
            "--agent-id", "rev1")
    assert r.returncode == 0, r.stderr


def start(root):
    return cli(root, "phase_report.py", "start", ".sdlc", GOAL, "implement", "--model", "sonnet")


def record(root, *extra):
    return cli(root, "before_run.py", "record", ".sdlc", GOAL, *extra)


def record_file(root):
    return root / f".sdlc/state/before/{STEM}.jsonl"


def rows(root):
    f = record_file(root)
    return [json.loads(x) for x in f.read_text().splitlines()] if f.is_file() else []


def work_record(root, base, branch):
    p = mod("work").record_path(root / ".sdlc", STEM)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"worktree": str(root), "branch": branch, "base": base}))


def ready(tmp_path, **kw):
    root = project(tmp_path, **kw)
    approve_plan(root)
    return root


def test_implement_start_is_refused_without_the_record_and_prints_the_command(tmp_path):
    root = ready(tmp_path)
    r = start(root)
    assert r.returncode == 2, r.stderr
    assert 'before_run.py" record .sdlc ' + GOAL in r.stderr


def test_record_holds_base_selection_and_per_test_outcome_then_implement_starts(tmp_path):
    root = ready(tmp_path)
    r = record(root)
    assert r.returncode == 0, r.stderr
    row = rows(root)[-1]
    assert row["status"] == "ran" and row["base_sha"] == git(root, "rev-parse", "HEAD").strip()
    assert row["selection"] == ["tests/test_old.py"]
    assert row["outcomes"] == {"tests/test_old.py::test_broken": "failed", "tests/test_old.py::test_ok": "passed"}
    assert start(root).returncode == 0


@pytest.mark.parametrize("change", ["edit", "untracked", "commit", "old_test", "conftest", "requirements"])
def test_a_run_after_production_files_changed_is_rejected(tmp_path, change):
    root = ready(tmp_path)
    if change == "commit":                                     # a goal worktree record, change already committed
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
    assert rows(root) == []
    assert start(root).returncode == 2


def test_new_test_files_and_docs_do_not_count_as_a_production_change(tmp_path):
    root = ready(tmp_path)
    (root / "tests/test_new.py").write_text("def test_n():\n    assert False\n")
    (root / "NOTES.md").write_text("n\n")
    (root / ".gitignore").write_text(".sdlc/state/\n__pycache__/\n.pytest_cache/\nbuild/\n")
    assert record(root).returncode == 0
    assert rows(root)[-1]["selection"] == ["tests/test_old.py"]


def test_a_run_that_changes_the_tree_records_nothing(tmp_path):
    root = project(tmp_path)
    (root / "tests/test_old.py").write_text(
        "import pathlib\n\ndef test_ok():\n    pathlib.Path('app.py').write_text('VALUE = 9\\n')\n")
    git(root, "commit", "-qam", "writer")
    approve_plan(root)
    r = record(root)
    assert r.returncode == 2 and "changed from base" in r.stderr and rows(root) == []


def test_no_existing_tests_is_a_typed_reason_and_lets_implement_start(tmp_path):
    root = ready(tmp_path, tests="- `tests/test_new.py`\n", trust=False)
    assert record(root).returncode == 0
    row = rows(root)[-1]
    assert (row["status"], row["kind"]) == ("not-applicable", "no-existing-tests")
    assert start(root).returncode == 0


def test_existing_tests_in_the_test_map_and_the_feature_group_are_selected(tmp_path):
    root = project(tmp_path, tests="- `tests/test_new.py`\n\n## Test map\n- AC-1: tests/test_mapped.py::test_m\n")
    for name in ("test_mapped", "test_group"):
        (root / f"tests/{name}.py").write_text("def test_m():\n    assert True\n")
    (root / ".sdlc/affected/u").mkdir(parents=True)
    (root / ".sdlc/affected/u/9.txt").write_text("tests/test_group.py\n")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "more")
    git(root, "branch", "feature/u")
    work_record(root, "feature/u", "main")
    r = record(root)
    assert r.returncode == 0, r.stderr
    assert rows(root)[-1]["selection"] == ["tests/test_group.py", "tests/test_mapped.py"]


def test_running_needs_the_git_local_grant(tmp_path):
    root = ready(tmp_path, trust=False)
    r = record(root)
    assert r.returncode == 2 and "REFUSED" in r.stderr and rows(root) == []
    assert record(root, "--cannot-run", " ").returncode == 2 and rows(root) == []
    assert record(root, "--cannot-run", "cloud container").returncode == 0
    row = rows(root)[-1]
    assert (row["status"], row["kind"]) == ("not-applicable", "no-operator-grant") and "outcomes" not in row
    assert start(root).returncode == 0
    c = cli(root, "before_run.py", "compare", ".sdlc", GOAL)
    assert c.returncode == 0 and "nothing to compare" in c.stdout


def test_cannot_run_does_not_skip_a_run_that_works(tmp_path):
    root = ready(tmp_path)
    r = record(root, "--cannot-run", "I would rather not")
    assert r.returncode == 0 and rows(root)[-1]["status"] == "ran"


def test_cannot_run_is_accepted_only_after_the_run_really_failed(tmp_path):
    root = project(tmp_path)
    (root / "tests/test_old.py").write_text("import nothing_here_2320\n")
    git(root, "commit", "-qam", "broken base")
    approve_plan(root)
    first = record(root)
    assert first.returncode == 2 and "--cannot-run" in first.stderr and rows(root) == []
    assert record(root, "--cannot-run", "  ").returncode == 2
    assert record(root, "--cannot-run", "base import is broken").returncode == 0
    row = rows(root)[-1]
    assert (row["status"], row["kind"], row["reason"]) == ("not-applicable", "run-failed", "base import is broken")
    assert row["error"]
    assert start(root).returncode == 0


def test_a_plan_changed_before_implement_needs_a_new_run(tmp_path):
    root = ready(tmp_path)
    assert record(root).returncode == 0
    (root / f".sdlc/plans/{STEM}.md").write_text("# Plan v2\n\n## Tests\n- `tests/test_old.py`\n")
    approve_plan(root)
    r = start(root)
    assert r.returncode == 2 and "plan changed" in r.stderr
    assert record(root).returncode == 0 and start(root).returncode == 0


def test_a_record_for_a_base_that_is_not_in_this_history_is_refused(tmp_path):
    root = ready(tmp_path)
    assert record(root).returncode == 0
    record_file(root).write_text(json.dumps({**rows(root)[-1], "base_sha": "0" * 40}) + "\n")
    r = start(root)
    assert r.returncode == 2 and "history" in r.stderr


@pytest.mark.parametrize("bad", [{"goal": "other"}, {"status": "green"}, {"outcomes": {}},
                                 {"status": "not-applicable", "kind": "felt-like-it"}])
def test_a_malformed_or_foreign_record_is_refused(tmp_path, bad):
    root = ready(tmp_path)
    assert record(root).returncode == 0
    record_file(root).write_text(json.dumps({**rows(root)[-1], **bad}) + "\n")
    assert start(root).returncode == 2


def test_restarting_implement_after_the_code_changed_is_not_refused(tmp_path):
    root = ready(tmp_path)
    assert record(root).returncode == 0 and start(root).returncode == 0
    (root / "app.py").write_text("VALUE = 2\n")
    record_file(root).unlink()
    assert start(root).returncode == 0


def test_the_gate_follows_the_phase_record_switch(tmp_path):
    root = ready(tmp_path, gate=False)
    assert start(root).returncode == 0


def test_the_record_does_not_replace_the_plan_review_gate(tmp_path):
    root = project(tmp_path)
    assert record(root).returncode == 0
    r = start(root)
    assert r.returncode == 2 and "plan-review" in r.stderr


def test_an_error_while_reading_the_record_refuses(tmp_path):
    root = ready(tmp_path)
    record_file(root).mkdir(parents=True)
    assert start(root).returncode == 2


def test_the_record_comes_back_in_a_fresh_container(tmp_path):
    root = ready(tmp_path)
    assert record(root).returncode == 0
    note, refusal = mod("evidence_store").persist(root / ".sdlc", STEM, root)
    assert not refusal and "before-run.jsonl" in note
    git(root, "add", "-A")
    git(root, "commit", "-qm", "evidence")
    git(root, "branch", "sdlc/" + STEM)
    want = rows(root)
    record_file(root).unlink()
    r = start(root)
    assert r.returncode == 0, r.stderr
    assert rows(root) == want


def test_compare_reports_a_regression_against_the_before_run(tmp_path):
    root = ready(tmp_path)
    assert record(root).returncode == 0
    same = cli(root, "before_run.py", "compare", ".sdlc", GOAL)
    assert same.returncode == 0 and "0 regressed" in same.stdout, same.stderr
    (root / "tests/test_old.py").write_text("def test_ok():\n    assert False\n\ndef test_broken():\n    assert True\n")
    diff = cli(root, "before_run.py", "compare", ".sdlc", GOAL)
    assert diff.returncode == 1
    assert "regressed: tests/test_old.py::test_ok (passed -> failed)" in diff.stdout
    assert "fixed: tests/test_old.py::test_broken (failed -> passed)" in diff.stdout
    (root / "tests/test_old.py").unlink()
    gone = cli(root, "before_run.py", "compare", ".sdlc", GOAL)
    assert gone.returncode == 1 and "(passed -> missing)" in gone.stdout


def test_compare_runs_nothing_without_the_grant(tmp_path):
    root = ready(tmp_path)
    assert record(root).returncode == 0
    git(root, "config", "--unset", "sigma.allowRepositoryShellCommands")
    r = cli(root, "before_run.py", "compare", ".sdlc", GOAL)
    assert r.returncode == 2 and "REFUSED" in r.stderr


def test_compare_without_a_record_exits_2(tmp_path):
    root = ready(tmp_path)
    r = cli(root, "before_run.py", "compare", ".sdlc", GOAL)
    assert r.returncode == 2 and "no before run" in r.stderr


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


def test_a_failed_run_that_edits_the_tree_cannot_be_excused(tmp_path):
    root = project(tmp_path)
    (root / "tests/test_old.py").write_text("import pathlib\npathlib.Path('app.py').write_text('2')\nimport nope_2320\n")
    git(root, "commit", "-qam", "broken writer")
    r = record(root, "--cannot-run", "broken")
    assert r.returncode == 2 and "changed from base" in r.stderr and rows(root) == []


def test_a_pytest_that_dies_mid_run_is_not_a_run(tmp_path):
    root = project(tmp_path)
    (root / "tests/test_old.py").write_text("import pytest\n\ndef test_ok():\n    pytest.exit('x', returncode=3)\n")
    git(root, "commit", "-qam", "dies")
    r = record(root)
    assert r.returncode == 2 and "exited 3" in r.stderr and rows(root) == []


def test_a_change_is_rejected_even_when_there_is_nothing_to_run(tmp_path):
    root = ready(tmp_path, tests="- `tests/test_new.py`\n")
    (root / "app.py").write_text("VALUE = 2\n")
    r = record(root)
    assert r.returncode == 2 and "changed from base" in r.stderr and rows(root) == []


def in_flight(tmp_path, tamper=False):
    """A goal that started implement with no before run (before this gate existed): its branch carries the phase
    log; the fresh container's local log already holds a `claimed` row, so restore leaves it alone."""
    root = ready(tmp_path, gate=False)
    assert start(root).returncode == 0
    note, refusal = mod("evidence_store").persist(root / ".sdlc", STEM, root)
    assert not refusal and "phase-log.jsonl" in note
    if tamper:
        f = root / f".sdlc/evidence/goals/{STEM}/phase-log.jsonl"
        f.write_text(f.read_text() + "\n")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "evidence")
    git(root, "branch", "sdlc/" + STEM)
    (root / ".sdlc/config.json").write_text(json.dumps(
        {"action_log": {"enabled": True}, "gates": {"phase_record": {"enabled": True}}}))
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
    assert mod("evidence_store").persist(root / ".sdlc", STEM, root)[1] == ""
    git(root, "add", "-A")
    git(root, "commit", "-qm", "evidence")
    git(root, "branch", "sdlc/" + STEM)
    assert start(root).returncode == 2


def test_planned_files_with_no_tests_are_listed_as_not_run_and_the_rest_run(tmp_path):
    plan = "- `tests/test_old.py`\n- `tests/helpers.py`\n- `tests/__init__.py`\n- `tests/conftest.py`\n"
    root = project(tmp_path, tests=plan)
    for name, body in (("helpers", "X = 1\n"), ("__init__", ""), ("conftest", "")):
        (root / f"tests/{name}.py").write_text(body)
    git(root, "add", "-A")
    git(root, "commit", "-qm", "helpers")
    approve_plan(root)
    r = record(root, "--cannot-run", "x")
    assert r.returncode == 0, r.stderr
    row = rows(root)[-1]
    assert row["status"] == "ran" and row["selection"] == ["tests/test_old.py"]
    assert row["not_run"] == ["tests/__init__.py", "tests/conftest.py", "tests/helpers.py"]
    assert len(row["outcomes"]) == 2
    c = cli(root, "before_run.py", "compare", ".sdlc", GOAL)
    assert c.returncode == 0, c.stdout + c.stderr


def test_only_files_with_no_tests_is_not_applicable_not_a_failed_run(tmp_path):
    root = project(tmp_path, tests="- `tests/helpers.py`\n")
    (root / "tests/helpers.py").write_text("X = 1\n")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "helpers")
    approve_plan(root)
    r = record(root)
    assert r.returncode == 0, r.stderr
    row = rows(root)[-1]
    assert (row["kind"], row["selection"], row["not_run"]) == ("no-existing-tests", [], ["tests/helpers.py"])
    assert start(root).returncode == 0


def test_inherited_pytest_addopts_cannot_break_or_narrow_the_run(tmp_path):
    root = ready(tmp_path)
    r = subprocess.run([sys.executable, str(S / "before_run.py"), "record", ".sdlc", GOAL, "--cannot-run", "x"],
                       cwd=root, capture_output=True, text=True,
                       env={**ENV, "PYTEST_ADDOPTS": "--no-such-option-2320"})
    assert r.returncode == 0, r.stderr
    assert rows(root)[-1]["status"] == "ran" and len(rows(root)[-1]["outcomes"]) == 2


def test_an_artifact_left_by_the_run_says_what_to_do(tmp_path):
    root = project(tmp_path)
    (root / "tests/test_old.py").write_text(
        "import pathlib\n\ndef test_ok():\n    pathlib.Path('coverage.xml').write_text('x')\n")
    git(root, "commit", "-qam", "artifact")
    approve_plan(root)
    during = record(root).stderr
    assert "the test run itself created or changed coverage.xml" in during, during
    assert "add it to .gitignore or delete it" in during
    left = record(root).stderr
    assert "coverage.xml" in left and "add it to .gitignore or delete it" in left, left
    assert "the test run itself" not in left
    (root / ".gitignore").write_text(".sdlc/state/\n__pycache__/\n.pytest_cache/\ncoverage.xml\n")
    r = record(root)
    assert r.returncode == 0, r.stderr


def test_ids_hidden_by_an_ini_option_are_a_failed_run_not_no_tests(tmp_path):
    root = project(tmp_path)
    (root / "pytest.ini").write_text("[pytest]\naddopts = -q\n")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "ini")
    approve_plan(root)
    r = record(root)
    assert r.returncode == 2 and "no node ids" in r.stderr and rows(root) == [], r.stderr
