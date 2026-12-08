"""#2379: `work.py commit` then `work.py pr`, unmocked: real git, a local bare remote, the real `_run`.

Only the GitHub CLI is a stand-in: an executable `gh` on PATH that answers the REST calls `pr` makes (default repo: acme/widgets;
find an existing PR for the branch: none; create it: number 7) and logs every call. Nothing in Sigma is replaced, so this
runs the whole gate sequence of `pr` that the `run=` fakes elsewhere skip, and reads the pushed branch back from
the bare remote. Control (seen red): drop the `git push` from `pr`. Not covered: a real `gh`, or the plan-missing refusals
(no plan gate is on here).
"""
import importlib.util
import json
import os
import pathlib
import subprocess

import pytest

SCRIPTS = pathlib.Path(__file__).resolve().parent.parent / "skills" / "sigma-loop" / "scripts"
GOAL = "0001-x.md"
BRANCH = "sdlc/0001-x"
CONFIG = {"work": {"enabled": True}, "discovery": {"github": {"repo": "acme/widgets"}}}


def _load(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


work, state = _load("work"), _load("state")


def _git(cwd, *args):
    proc = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr or proc.stdout
    return proc.stdout.strip()


def _stub_gh(tmp_path, monkeypatch):
    """An executable `gh` that logs its argv and answers the default-repo read and prints `7` for the PR-create call."""
    bin_dir, log = tmp_path / "bin", tmp_path / "gh.log"
    bin_dir.mkdir()
    gh = bin_dir / "gh"
    gh.write_text('#!/bin/sh\necho "$*" >> "%s"\ncase "$*" in *".full_name"*) echo acme/widgets;; *"-f title="*) echo 7;; esac\nexit 0\n' % log)
    gh.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    return log


def _world(tmp_path):
    origin = tmp_path / "acme" / "widgets.git"           # the URL names owner/name, as `pr`'s repository check reads it
    origin.parent.mkdir()
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    repo = tmp_path / "proj"
    subprocess.run(["git", "clone", "-q", str(origin), str(repo)], check=True, capture_output=True)
    for key, value in (("user.email", "t@example.com"), ("user.name", "T"), ("commit.gpgsign", "false")):
        _git(repo, "config", key, value)
    (repo / ".gitignore").write_text(".sdlc/state/\n.sdlc/work/\n")
    (repo / "a.py").write_text("x = 1\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    _git(repo, "push", "-q", "origin", "HEAD:main")
    _git(repo, "fetch", "-q", "origin")
    (repo / ".sdlc" / "state").mkdir(parents=True)
    (repo / ".sdlc" / "config.json").write_text(json.dumps(CONFIG))
    d = str(repo / ".sdlc")
    state.start_run(d)
    wt = repo / ".sdlc" / "work" / "0001-x"
    _git(repo, "worktree", "add", "-q", "-b", BRANCH, str(wt), "origin/main")
    work._save(d, GOAL, {"worktree": str(wt), "branch": BRANCH, "base": "main", "remote": "origin", "pr": ""})
    return origin, repo, wt, d


@pytest.mark.live_gh          # the guard keys on argv[0]; what this reaches is the PATH stub above, never GitHub
def test_commit_then_pr_pushes_the_branch_and_records_the_pr(tmp_path, monkeypatch):
    log = _stub_gh(tmp_path, monkeypatch)
    origin, repo, wt, d = _world(tmp_path)
    for folder in ("plans", "research"):
        (wt / ".sdlc" / folder).mkdir(parents=True)
        (wt / ".sdlc" / folder / GOAL).write_text(f"# {folder} for the goal\n")
    (wt / "b.py").write_text("y = 2\n")
    committed = work.commit(d, CONFIG, GOAL, message="feat: add b")
    assert committed.startswith("committed on " + BRANCH), committed
    assert _git(origin, "branch", "--list", BRANCH) == "", "commit alone must not publish the branch"

    out = work.pr(d, CONFIG, GOAL, no_tests="docs-only fixture, nothing to run red")

    assert out == "PR #7", out
    assert _git(origin, "rev-parse", BRANCH) == _git(wt, "rev-parse", "HEAD")
    assert _git(origin, "show", f"{BRANCH}:b.py") == "y = 2"
    assert _git(origin, "show", f"{BRANCH}:.sdlc/plans/{GOAL}").startswith("# plans")
    assert work._record(d, GOAL)["pr"] == "7"
    calls = log.read_text()
    assert "repos/acme/widgets/pulls -f title=feat: add b" in calls and "-f head=" + BRANCH in calls, calls
