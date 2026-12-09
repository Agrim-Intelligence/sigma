"""#2442 cause 1: a fresh clone's goal has no work record, so the before run had no base and silently ran in full.

With `work.enabled` on and no work record (and no goal worktree on disk), `before_run.py record` refuses and names the
one command that makes the record. Real git, real CLI processes, as test_before_run_2320.py.
"""
import json
import sys

sys.path.insert(0, __import__("os").path.dirname(__file__))
from test_before_run_2320 import (GOAL, STEM, approve_plan, cli, config, git, mod, project, record, rows,  # noqa: E402
                                  work_record)


def work_on(tmp_path, **kw):
    root = project(tmp_path, work={"enabled": True}, **kw)
    approve_plan(root)
    return root


def test_no_work_record_with_work_enabled_is_refused_with_the_start_command(tmp_path):
    root = work_on(tmp_path)
    r = record(root)
    assert r.returncode == 2, r.stdout + r.stderr
    assert "work.py" in r.stderr and f"start .sdlc {GOAL}" in r.stderr
    assert "no work record" in r.stderr
    assert rows(root) == []                                    # nothing recorded, nothing run


def test_the_refusal_is_for_the_missing_record_only_a_work_record_lets_it_run(tmp_path):
    root = work_on(tmp_path)
    work_record(root, "main", "sdlc/x")
    r = record(root)
    assert r.returncode == 0, r.stderr
    assert rows(root)[-1]["status"] == "ran"


def test_work_disabled_keeps_the_old_no_record_behaviour(tmp_path):
    root = project(tmp_path)                                   # no work block at all
    r = record(root)
    assert r.returncode == 0, r.stderr
    assert rows(root)[-1]["status"] == "ran"
    root2 = project(tmp_path / "b", work={"enabled": False})
    assert record(root2).returncode == 0


def test_a_goal_worktree_on_disk_without_a_record_is_not_a_missing_record(tmp_path):
    root = work_on(tmp_path)
    git(root, "worktree", "add", "-q", "-b", "sdlc/x", str(root / ".sdlc/work" / STEM))   # a real worktree: work.root recovers it (#2443)
    r = record(root)
    assert "no work record" not in r.stderr


def test_refusal_text_command_is_runnable_as_printed(tmp_path):
    root = work_on(tmp_path)
    err = record(root).stderr
    assert str(mod("work").__file__) in err                     # absolute path, not ${CLAUDE_SKILL_DIR}


def test_a_non_git_project_keeps_the_typed_no_git_row_instead_of_the_refusal(tmp_path):
    root = work_on(tmp_path)
    import shutil
    shutil.rmtree(root / ".git")
    r = record(root)
    assert r.returncode == 0, r.stderr
    assert rows(root)[-1]["kind"] == "no-git"
