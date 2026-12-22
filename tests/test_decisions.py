"""#665: `decisions.py`, the one record parser and the one default-branch reader. Real git: a bare `origin` and a
clone; the CLI cases run the script as a subprocess with a `gh` stub on PATH that only answers the default-branch read."""
import importlib.util
import json
import os
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills" / "sigma-loop" / "scripts" / "decisions.py"
FOLDER = "docs/architecture/decisions"
KAFKA, REDIS = "2026-01-02-use-kafka", "2026-01-03-use-redis"


@pytest.fixture
def decisions():
    spec = importlib.util.spec_from_file_location("decisions_665", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _text(status="accepted", applies_to="kafka"):
    return "---\nstatus: %s\nstatement: We decided.\napplies_to: %s\n---\n\n# D\n" % (status, applies_to)


def _git(repo, *args):
    proc = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    return proc.stdout


def _commit(repo, files, message="c"):
    for rel, text in files.items():
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", message)


def _world(tmp_path, files):
    origin, repo = tmp_path / "origin.git", tmp_path / "repo"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    subprocess.run(["git", "clone", "-q", str(origin), str(repo)], check=True, capture_output=True)
    for key, value in (("user.email", "t@example.invalid"), ("user.name", "t"), ("commit.gpgsign", "false")):
        _git(repo, "config", key, value)
    _commit(repo, dict({"f.txt": "x\n"}, **files))
    _git(repo, "push", "-q", "origin", "HEAD:main")
    _git(repo, "fetch", "-q", "origin")
    (repo / ".sdlc").mkdir()
    return repo


def _bound(decisions, repo):
    return decisions.binding(str(repo), str(repo / ".sdlc"), "origin", "main")


def _config(repo, system_root):
    (repo / ".sdlc" / "config.json").write_text(json.dumps({"architecture": {"system_root": system_root}}))


def test_only_the_default_branch_copy_binds(tmp_path, decisions):
    repo = _world(tmp_path, {})
    _git(repo, "checkout", "-qb", "sdlc/1")
    _commit(repo, {"%s/%s.md" % (FOLDER, KAFKA): _text()})
    assert _bound(decisions, repo).records == []                       # accepted only on the goal branch
    _git(repo, "push", "-q", "origin", "HEAD:main")
    _git(repo, "fetch", "-q", "origin")
    assert [r["id"] for r in _bound(decisions, repo).records] == [KAFKA]
    (repo / FOLDER / (KAFKA + ".md")).write_text(_text("superseded", "redis"))
    (repo / FOLDER / (REDIS + ".md")).write_text(_text())
    assert [(r["id"], r["applies_to"]) for r in _bound(decisions, repo).records] == [(KAFKA, ["kafka"])]


def test_status_is_unquoted_and_case_folded_and_anything_else_never_binds(tmp_path, decisions):
    files = {"2026-01-0%d-r.md" % n: _text(status) for n, status in enumerate(
        ('"Accepted"', "' ACCEPTED '", "final", "proposed", "superseded", "deprecated", '""'), 1)}
    files["2026-02-01-bom.md"] = "\ufeff" + _text()
    files["2026-02-02-none.md"] = "---\nstatement: s\n---\n"
    files["notes.md"] = _text()
    files["README.md"] = _text()
    repo = _world(tmp_path, {"%s/%s" % (FOLDER, k): v for k, v in files.items()})
    assert [r["id"] for r in _bound(decisions, repo).records] == ["2026-01-01-r", "2026-01-02-r"]
    assert [decisions.record("r.md", _text(s))["status"] for s in ("final", "PROPOSED")] == [None, "proposed"]


@pytest.mark.parametrize("applies_to, items", [
    ("everything", ["everything"]), ("kafka, redis", ["kafka", "redis"]), ('["kafka", \'redis\']', ["kafka", "redis"]),
    ("\n  - kafka\n\n  # why\n  - \"redis\"\nrevisit_when: later\n- not-an-item", ["kafka", "redis"])])
def test_applies_to_forms_read_from_the_default_branch(tmp_path, decisions, applies_to, items):
    repo = _world(tmp_path, {"%s/%s.md" % (FOLDER, KAFKA): _text(applies_to=applies_to)})
    assert [r["applies_to"] for r in _bound(decisions, repo).records] == [items]


def test_an_absent_folder_is_empty_and_an_unreadable_ref_is_cannot_tell(tmp_path, decisions):
    repo = _world(tmp_path, {})
    assert _bound(decisions, repo).records == []
    with pytest.raises(decisions.CannotTell):
        decisions.binding(str(repo), str(repo / ".sdlc"), "origin", "no-such-branch")
    with pytest.raises(decisions.CannotTell):
        decisions.binding(str(tmp_path / "no-repo"), str(repo / ".sdlc"), "origin", "main")


def test_an_oversize_record_and_an_invalid_root_are_cannot_tell(tmp_path, decisions):
    repo = _world(tmp_path, {"%s/%s.md" % (FOLDER, KAFKA): _text() + "x" * (1024 * 1024)})
    with pytest.raises(decisions.CannotTell, match="read cap"):
        _bound(decisions, repo)
    _config(repo, "../elsewhere")
    with pytest.raises(decisions.CannotTell, match="system_root"):
        _bound(decisions, repo)


def test_a_configured_folder_is_read(tmp_path, decisions):
    repo = _world(tmp_path, {"arch/decisions/%s.md" % KAFKA: _text()})
    assert _bound(decisions, repo).records == []
    _config(repo, "./arch/")
    assert [r["id"] for r in _bound(decisions, repo).records] == [KAFKA]


def test_a_url_system_root_is_empty_with_a_note_and_no_git_call(tmp_path, decisions, monkeypatch):
    repo = _world(tmp_path, {"%s/%s.md" % (FOLDER, KAFKA): _text()})
    assert _bound(decisions, repo).records
    _config(repo, "https://example.com/org/arch")

    def refuse(*a, **k):
        raise AssertionError("git was called")
    monkeypatch.setattr(decisions.subprocess, "run", refuse)
    bound = _bound(decisions, repo)
    assert bound.records == [] and "https://example.com/org/arch" in bound.note, bound


def _cli(tmp_path, repo, *args, default="main"):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    gh = bin_dir / "gh"
    gh.write_text('#!/bin/sh\ncase "$*" in "api repos/{owner}/{repo} --jq .default_branch") printf "%%s" "%s";; '
                  '*) exit 1;; esac\n' % default)
    gh.chmod(0o755)
    env = dict(os.environ, PATH="%s%s%s" % (bin_dir, os.pathsep, os.environ["PATH"]), PYTHONDONTWRITEBYTECODE="1")
    proc = subprocess.run([sys.executable, str(SCRIPT), *args], cwd=str(repo), env=env, capture_output=True,
                          text=True, timeout=60)
    return proc.returncode, proc.stdout, proc.stderr


def test_the_binding_verb_lists_ids_and_says_how_the_ref_was_read(tmp_path):
    repo = _world(tmp_path, {"%s/%s.md" % (FOLDER, KAFKA): _text(applies_to="kafka, redis")})
    rc, out, err = _cli(tmp_path, repo, "binding")
    assert rc == 0, err
    assert "refs/remotes/origin/main" in out and "last fetch" in out and ": 1" in out, out
    assert "%s  applies_to: kafka, redis" % KAFKA in out, out


def test_the_binding_verb_takes_the_remote_from_a_base_that_names_one(tmp_path):
    repo = _world(tmp_path, {"%s/%s.md" % (FOLDER, KAFKA): _text()})
    _git(repo, "remote", "rename", "origin", "up")
    rc, out, err = _cli(tmp_path, repo, "binding", "--base", "up/main")
    assert rc == 0 and KAFKA in out and "refs/remotes/up/main" in out, (rc, out, err)
    rc, out, err = _cli(tmp_path, repo, "binding", "--base", "feature/x")     # no remote called `feature`: origin
    assert rc == 2 and "refs/remotes/origin/main" in err and out == "", (rc, out, err)


@pytest.mark.parametrize("default", ["", "no-such-branch"])
def test_the_binding_verb_exits_2_and_never_says_none_when_it_cannot_tell(tmp_path, default):
    repo = _world(tmp_path, {"%s/%s.md" % (FOLDER, KAFKA): _text()})
    assert _cli(tmp_path, repo, "binding")[0] == 0
    rc, out, err = _cli(tmp_path, repo, "binding", default=default)
    assert rc == 2 and out == "" and "cannot tell" in err, (rc, out, err)


def test_the_binding_verb_usage_error_exits_2(tmp_path):
    repo = _world(tmp_path, {})
    for args in ((), ("nope",), ("binding", "--base")):
        rc, out, err = _cli(tmp_path, repo, *args)
        assert rc == 2 and "usage" in err and out == "", (args, rc, out, err)
