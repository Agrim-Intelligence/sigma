"""#2443 and #2447, real git, no stand-ins for Sigma code (a `gh` on PATH answers the REST calls `pr` makes).

#2443: `work.root` recovers a goal worktree from `.sdlc/work/<goal>` only when that path is a real git worktree of THIS
repository: `rev-parse --show-toplevel` is the path itself (clause 1: a plain directory inside the repo reports the repo
root instead) and its common git dir is this repository's (clause 2: a separate repository cloned or initialised there
has its own). Anything else is refused with the reason on stderr and the before run then refuses too.
#2447: `work.py pr` names every missing branch file in one run, and says where `commit`'s evidence copy is.

Controls (each seen red): drop clause 1; drop clause 2; make the aggregate return only the first gap; drop the evidence
sentence. The documented gesture is the CLI `work.py root` / `work.py pr`; the tests call the same functions `main` calls.
Not covered: a real `gh`; a worktree whose `.git` file is damaged (reads as not a worktree, which refuses).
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


work, state, before_run = _load("work"), _load("state"), _load("before_run")


def _git(cwd, *args):
    proc = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr or proc.stdout
    return proc.stdout.strip()


def _stub_gh(tmp_path, monkeypatch):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    gh = bin_dir / "gh"
    gh.write_text('#!/bin/sh\ncase "$*" in *".full_name"*) echo acme/widgets;; *"-f title="*) echo 7;; esac\nexit 0\n')
    gh.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")


def _repo(tmp_path):
    origin = tmp_path / "acme" / "widgets.git"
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
    return origin, repo, d


def _worktree(repo):
    wt = repo / ".sdlc" / "work" / "0001-x"
    _git(repo, "worktree", "add", "-q", "-b", BRANCH, str(wt), "origin/main")
    return wt


# --- #2443 ---------------------------------------------------------------------------------------

def test_root_recovers_a_real_worktree_of_this_repository(tmp_path):
    _origin, repo, d = _repo(tmp_path)
    wt = _worktree(repo)
    assert work.root(d, GOAL, CONFIG) == str(wt.resolve())


def test_root_refuses_a_plain_directory_at_the_goal_path(tmp_path, capsys):
    """Clause 1: inside the repo, `--show-toplevel` of a plain directory is the repo root, not the path."""
    _origin, repo, d = _repo(tmp_path)
    (repo / ".sdlc" / "work" / "0001-x").mkdir(parents=True)
    assert work.root(d, GOAL, CONFIG) == str(repo.resolve())
    err = capsys.readouterr().err
    assert "not a git worktree" in err and "REFUSED" in err, err
    assert "one is on disk" not in err


def test_root_refuses_another_repository_at_the_goal_path(tmp_path, capsys):
    """Clause 2: a separate repository there has itself as top level, so only its common git dir tells."""
    _origin, repo, d = _repo(tmp_path)
    other = repo / ".sdlc" / "work" / "0001-x"
    other.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(other)], check=True)
    assert work.root(d, GOAL, CONFIG) == str(repo.resolve())
    err = capsys.readouterr().err
    assert "another repository" in err and "REFUSED" in err, err


def test_before_run_refuses_and_names_the_plain_directory(tmp_path):
    """The reported harm: two bogus before-run rows (exit 5). Now nothing is run and nothing is recorded."""
    _origin, repo, d = _repo(tmp_path)
    (repo / ".sdlc" / "work" / "0001-x").mkdir(parents=True)
    with pytest.raises(before_run.Refused) as exc:
        before_run.record(d, GOAL)
    assert "not a git worktree" in str(exc.value) and "work.py" in str(exc.value), str(exc.value)
    assert not before_run.path(d, "0001-x").exists()


def test_plan_review_brief_names_a_scratch_path_that_cannot_collide_with_a_goal_worktree():
    text = (SCRIPTS.parent.parent / "sigma-plan-review" / "SKILL.md").read_text()
    assert ".sdlc/work/<goal>" not in text
    assert text.count("--scratch") >= 2 and ".sdlc/state/scratch/<goal>" in text


# --- #2447 ---------------------------------------------------------------------------------------

def _committed_goal_with_docs(tmp_path, monkeypatch, docs):
    _stub_gh(tmp_path, monkeypatch)
    origin, repo, d = _repo(tmp_path)
    wt = _worktree(repo)
    work._save(d, GOAL, {"worktree": str(wt), "branch": BRANCH, "base": "main", "remote": "origin", "pr": ""})
    for folder in docs:
        (repo / ".sdlc" / folder).mkdir(parents=True, exist_ok=True)
        (repo / ".sdlc" / folder / GOAL).write_text(f"# {folder}\n")
    (wt / "b.py").write_text("y = 2\n")
    assert work.commit(d, CONFIG, GOAL, message="feat: b").startswith("committed on")
    return origin, repo, wt, d


@pytest.mark.live_gh
def test_pr_names_every_missing_branch_file_in_one_run(tmp_path, monkeypatch):
    origin, _repo_, wt, d = _committed_goal_with_docs(tmp_path, monkeypatch, ("plans", "research"))
    out = work.pr(d, CONFIG, GOAL, no_tests="fixture")
    assert ".sdlc/plans/" + GOAL in out and ".sdlc/research/" + GOAL in out, out
    assert "nothing pushed" in out and out.count("\n") == 0
    assert _git(origin, "branch", "--list", BRANCH) == ""


@pytest.mark.live_gh
def test_pr_says_where_the_commit_evidence_copy_is(tmp_path, monkeypatch):
    _origin, _repo_, wt, d = _committed_goal_with_docs(tmp_path, monkeypatch, ("plans",))
    out = work.pr(d, CONFIG, GOAL, no_tests="fixture")
    assert ".sdlc/plans/" + GOAL in out, out
    assert ".sdlc/evidence/goals/0001-x/plan.md" in out and "evidence copy" in out, out


@pytest.mark.live_gh
def test_pr_with_one_missing_file_keeps_its_single_line_refusal(tmp_path, monkeypatch):
    _origin, _repo_, wt, d = _committed_goal_with_docs(tmp_path, monkeypatch, ("research",))
    out = work.pr(d, CONFIG, GOAL, no_tests="fixture")
    assert out.startswith("this goal's research dossier is not on the branch"), out
    assert "evidence copy" not in out
