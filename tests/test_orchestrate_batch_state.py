"""Portable batch state (skills/sigma-orchestrate/scripts/batch_state.py): the tracker files go to a pushed ops branch
and come back, with a real git remote on disk; no file lands in the root checkout and no push is forced.

Run: $HOME/.sigma-venv312/bin/python -m pytest tests/test_orchestrate_batch_state.py
(generic form: python -m pytest tests/test_orchestrate_batch_state.py)
"""
import json
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "skills", "sigma-orchestrate", "scripts"))
import batch_state as B  # noqa: E402


def git(cwd, *a):
    return subprocess.run(["git", "-C", str(cwd), *a], capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture
def world(tmp_path):
    bare = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True)
    clones = []
    for name in ("local", "cloud"):
        c = tmp_path / name
        subprocess.run(["git", "init", "-q", str(c)], check=True)
        git(c, "remote", "add", "origin", str(bare))
        clones.append(c)
    return clones[0], clones[1]


def tdir(base, name, **files):
    d = base / name
    d.mkdir(parents=True, exist_ok=True)
    for k, v in files.items():
        (d / k).write_text(v)
    return d


def test_a_local_supervisor_publishes_and_a_cloud_supervisor_reads_it(world, tmp_path):
    local, cloud = world
    t1 = tdir(tmp_path, "t1", **{"goals.json": json.dumps({"goals": [{"n": 1}]}), "state.json": "{}",
                                 "launches.jsonl": '{"at": 1, "goal": 1}\n', "decisions.json": "[]"})
    B.publish(local, "orch-1", t1)
    t2 = tmp_path / "t2"
    assert sorted(B.fetch(cloud, "orch-1", t2)) == ["decisions.json", "goals.json", "launches.jsonl", "state.json"]
    assert json.loads((t2 / "goals.json").read_text()) == {"goals": [{"n": 1}]}


def test_publishing_leaves_the_root_checkout_untouched(world, tmp_path):
    local, _ = world
    (local / "README").write_text("x")
    git(local, "add", "README")
    git(local, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "init")
    before = (git(local, "status", "--porcelain"), git(local, "rev-parse", "HEAD"), git(local, "branch", "--show-current"))
    B.publish(local, "b", tdir(tmp_path, "t", **{"goals.json": "{}"}))
    assert (git(local, "status", "--porcelain"), git(local, "rev-parse", "HEAD"), git(local, "branch", "--show-current")) == before
    assert sorted(os.listdir(local)) == [".git", "README"]


def test_two_batches_share_the_branch_without_touching_each_other(world, tmp_path):
    local, cloud = world
    B.publish(local, "a", tdir(tmp_path, "ta", **{"goals.json": '{"x": "a"}'}))
    B.publish(cloud, "b", tdir(tmp_path, "tb", **{"goals.json": '{"x": "b"}'}))
    out = tmp_path / "out"
    B.fetch(local, "a", out / "a")
    B.fetch(local, "b", out / "b")
    assert (out / "a" / "goals.json").read_text() == '{"x": "a"}' and (out / "b" / "goals.json").read_text() == '{"x": "b"}'


def test_a_moved_remote_is_not_forced_and_launch_rows_from_both_supervisors_are_kept(world, tmp_path):
    local, cloud = world
    B.publish(local, "o", tdir(tmp_path, "t1", **{"launches.jsonl": '{"at": 1, "goal": 1}\n'}))
    # the handoff supervisor adds a row from its own clone, then the first one publishes again from a stale view
    B.publish(cloud, "o", tdir(tmp_path, "t2", **{"launches.jsonl": '{"at": 2, "goal": 2}\n'}))
    B.publish(local, "o", tdir(tmp_path, "t1", **{"launches.jsonl": '{"at": 1, "goal": 1}\n{"at": 3, "goal": 3}\n'}))
    out = tmp_path / "out"
    B.fetch(cloud, "o", out)
    assert [json.loads(x)["goal"] for x in (out / "launches.jsonl").read_text().splitlines()] == [1, 2, 3]
    B.fetch(cloud, "o", out)                               # refreshes the cloud clone's view of the branch
    assert len(git(cloud, "log", "--format=%H", "refs/sigma-orchestrate/%s" % B.DEFAULT_BRANCH).splitlines()) == 3


def test_a_remote_that_keeps_moving_stops_loudly_after_three_tries(world, tmp_path, monkeypatch):
    local, _ = world
    B.publish(local, "o", tdir(tmp_path, "t", **{"goals.json": "{}"}))
    real, pushes = B._git, []

    def rejecting(repo, *args, **kw):
        if args and args[0] == "push":
            pushes.append(args)
            ok = any(a in ("--force", "-f") or a.startswith("--force-with-lease") or a.startswith("+") for a in args)
            return subprocess.CompletedProcess(args, 0 if ok else 1, "", "! [rejected] non-fast-forward")
        return real(repo, *args, **kw)
    monkeypatch.setattr(B, "_git", rejecting)
    with pytest.raises(B.StateError, match="3 tries; nothing forced"):
        B.publish(local, "o", tdir(tmp_path, "t", **{"goals.json": "{}"}))
    assert len(pushes) == 3 and not any(a in ("--force", "-f") for p in pushes for a in p)


def test_nothing_to_publish_and_an_unreachable_remote_fail_loudly(world, tmp_path):
    local, _ = world
    with pytest.raises(B.StateError, match="nothing to publish"):
        B.publish(local, "o", tmp_path / "empty")
    with pytest.raises(B.StateError, match="cannot read remote"):
        B.publish(local, "o", tdir(tmp_path, "t", **{"goals.json": "{}"}), remote="nowhere")


def test_fetch_from_a_branch_that_does_not_exist_returns_nothing(world, tmp_path):
    _, cloud = world
    assert B.fetch(cloud, "o", tmp_path / "x") == []


def test_rebuild_from_labels_when_there_is_no_branch():
    issues = [
        {"number": 5, "title": "five", "state": "open", "labels": [{"name": "orchestrate:b"}, {"name": "priority:P1"},
                                                                    {"name": "sdlc:in-progress"}]},
        {"number": 6, "title": "six", "state": "closed", "labels": [{"name": "orchestrate:b"}, {"name": "feature:x"}]},
        {"number": 7, "title": "seven", "state": "open", "labels": [{"name": "orchestrate:b"}, {"name": "sdlc:parked"}]},
        {"number": 8, "title": "other batch", "state": "open", "labels": [{"name": "orchestrate:c"}]},
        {"number": 9, "title": "queued", "state": "open", "labels": ["orchestrate:b"]},
    ]
    doc, state = B.rebuild(issues, "b", "main")
    assert [g["n"] for g in doc["goals"]] == [5, 6, 7, 9] and doc["goals"][0]["priority"] == "P1"
    assert doc["goals"][1]["base"] == "feature/x" and doc["goals"][0]["base"] == "main"
    assert state["running"] == [5] and state["finished"] == [6] and state["stopped"] == {"7": "parked"}
    assert doc["rebuilt"] is True and all(g["blockers"] == [] for g in doc["goals"])


def test_a_failed_commit_never_turns_the_push_into_a_branch_delete(world, tmp_path, monkeypatch):
    """`<src>:refs/heads/<branch>` with an empty source DELETES the branch: a commit that fails must raise first."""
    local, _ = world
    B.publish(local, "o", tdir(tmp_path, "t", **{"goals.json": "{}"}))
    real, pushes = subprocess.run, []

    def fake(cmd, *a, **kw):
        if "commit-tree" in cmd:
            return subprocess.CompletedProcess(cmd, 1, "", "boom")
        pushes.extend([cmd] if "push" in cmd else [])
        return real(cmd, *a, **kw)
    monkeypatch.setattr(B.subprocess, "run", fake)
    with pytest.raises(B.StateError):
        B.publish(local, "o", tmp_path / "t")
    assert pushes == []
