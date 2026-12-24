"""#2294: goal evidence (red journal, phase record) survives a container relaunch via the goal branch.

Each test builds real git repos in tmp_path: a bare `origin`, a main checkout `A` (with `.sdlc`), and a goal
worktree. A relaunch is modelled by deleting `A/.sdlc/state` and cloning afresh.
"""
import importlib.util
import json
import pathlib
import subprocess
import sys

import pytest

S = pathlib.Path(__file__).resolve().parents[1] / "skills/sigma-loop/scripts"


def mod(name):
    spec = importlib.util.spec_from_file_location(name, S / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def git(cwd, *a):
    subprocess.run(["git", "-C", str(cwd), *a], check=True, capture_output=True,
                   env={"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                        "GIT_COMMITTER_EMAIL": "t@t", "PATH": "/usr/bin:/bin:/usr/local/bin", "HOME": str(cwd)})


@pytest.fixture
def world(tmp_path):
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    main = tmp_path / "main"
    subprocess.run(["git", "clone", "-q", str(origin), str(main)], check=True, capture_output=True)
    (main / "README").write_text("x")
    git(main, "add", "README")
    git(main, "commit", "-qm", "init")
    git(main, "push", "-q", "origin", "HEAD:main")
    (main / ".sdlc" / "state" / "log").mkdir(parents=True)
    (main / ".sdlc" / "state" / "witness").mkdir(parents=True)
    (main / ".sdlc" / "state" / "log" / "7.jsonl").write_text('{"kind":"phase","phase":"research"}\n')
    (main / ".sdlc" / "state" / "witness" / "7.jsonl").write_text('{"test":"t::a","kind":"assertion"}\n')
    wt = tmp_path / "wt"
    git(main, "worktree", "add", "-q", "-b", "sdlc/7", str(wt))
    return types_ns(origin=origin, main=main, wt=wt, sdlc=main / ".sdlc", tmp=tmp_path)


def types_ns(**kw):
    import types
    return types.SimpleNamespace(**kw)


def push_goal(w):
    git(w.wt, "add", "-f", ".sdlc/evidence")
    git(w.wt, "commit", "-qm", "evidence")
    git(w.wt, "push", "-q", "origin", "sdlc/7")


def relaunch(w):
    fresh = w.tmp / "fresh"
    subprocess.run(["git", "clone", "-q", str(w.origin), str(fresh)], check=True, capture_output=True)
    (fresh / ".sdlc").mkdir()
    return fresh / ".sdlc"


def test_persist_copies_both_files_with_digests(world):
    note, refusal = mod("evidence_store").persist(world.sdlc, "7", world.wt)
    d = world.wt / ".sdlc/evidence/goals/7"
    assert refusal == "" and "evidence copied" in note
    man = json.loads((d / "MANIFEST.json").read_text())
    assert set(man["files"]) == {"witness.jsonl", "phase-log.jsonl"}
    assert (d / "witness.jsonl").read_text() == '{"test":"t::a","kind":"assertion"}\n'


def test_restore_after_relaunch_recovers_both(world):
    es = mod("evidence_store")
    es.persist(world.sdlc, "7", world.wt)
    push_goal(world)
    fresh = relaunch(world)
    got, reason = es.restore(fresh, "7", revs=["origin/sdlc/7"])
    assert reason == "" and sorted(got) == ["phase-log.jsonl", "witness.jsonl"]
    assert (fresh / "state/witness/7.jsonl").read_text() == '{"test":"t::a","kind":"assertion"}\n'


def test_restore_never_overwrites_a_local_record(world):
    es = mod("evidence_store")
    es.persist(world.sdlc, "7", world.wt)
    push_goal(world)
    fresh = relaunch(world)
    (fresh / "state/witness").mkdir(parents=True)
    (fresh / "state/witness/7.jsonl").write_text("LOCAL\n")
    got, _ = es.restore(fresh, "7", revs=["origin/sdlc/7"])
    assert got == ["phase-log.jsonl"]
    assert (fresh / "state/witness/7.jsonl").read_text() == "LOCAL\n"


def test_digest_mismatch_restores_nothing(world):
    es = mod("evidence_store")
    es.persist(world.sdlc, "7", world.wt)
    (world.wt / ".sdlc/evidence/goals/7/witness.jsonl").write_text('{"test":"t::forged","kind":"assertion"}\n')
    push_goal(world)
    fresh = relaunch(world)
    got, reason = es.restore(fresh, "7", revs=["origin/sdlc/7"])
    assert got == [] and reason.startswith("digest_mismatch")
    assert not (fresh / "state/witness/7.jsonl").exists()


def test_no_copy_on_branch_is_a_typed_reason_not_a_pass(world):
    fresh = relaunch(world)
    got, reason = mod("evidence_store").restore(fresh, "7", revs=["origin/main"])
    assert got == [] and reason.startswith("no_durable_evidence")


def test_persist_keeps_rows_the_branch_already_holds(world):
    es = mod("evidence_store")
    es.persist(world.sdlc, "7", world.wt)
    (world.sdlc / "state/witness/7.jsonl").write_text('{"test":"t::b","kind":"assertion"}\n')
    es.persist(world.sdlc, "7", world.wt)
    lines = (world.wt / ".sdlc/evidence/goals/7/witness.jsonl").read_text().splitlines()
    assert len(lines) == 2


def test_sdlc_inside_a_linked_worktree_is_refused(world):
    (world.wt / ".sdlc").mkdir(exist_ok=True)
    es = mod("evidence_store")
    assert es.shadow_reason(world.wt / ".sdlc").startswith("worktree_sdlc")
    assert es.shadow_reason(world.sdlc) == ""
    note, refusal = es.persist(world.wt / ".sdlc", "7", world.wt)
    assert refusal.startswith("worktree_sdlc")
    assert es.restore(world.wt / ".sdlc", "7")[1].startswith("worktree_sdlc")


def test_ignored_evidence_dir_is_reported_not_silent(world):
    (world.wt / ".gitignore").write_text(".sdlc/evidence/\n")
    note, _ = mod("evidence_store").persist(world.sdlc, "7", world.wt)
    assert "NOT DURABLE" in note


def test_review_start_gate_uses_the_restored_red_journal(world):
    """The wiring: with `verify.enforce` on, a fresh container passes the red-before-review check only because the
    journal came back from the goal branch."""
    wt_test = world.wt / "tests"
    wt_test.mkdir()
    (wt_test / "test_new.py").write_text("def test_a():\n    assert False\n")
    es, rg = mod("evidence_store"), mod("red_green")
    row = {"test": "tests/test_new.py::test_a", "kind": "assertion", "provenance": rg.PROVENANCE,
           "hash": "h", "file_hash": "f", "observed_at": 1.0}
    (world.sdlc / "state/witness/7.jsonl").write_text(json.dumps(row) + "\n")
    es.persist(world.sdlc, "7", world.wt)
    push_goal(world)
    fresh = relaunch(world)
    (fresh / "config.json").write_text(json.dumps({"verify": {"enforce": True}}))
    (fresh / "plans").mkdir()
    (fresh / "plans" / "7.md").write_text("# plan\n\n## Tests\n- `tests/test_new.py::test_a`\n")
    pg = mod("phase_gate")
    msg = pg._red_before_review(fresh, "7")
    assert msg is None, msg


# ---------------------------------------------------------------- #2353: a restore says so

def test_restore_noted_says_what_came_back_once(world, capsys):
    es = mod("evidence_store")
    es.persist(world.sdlc, "7", world.wt)
    push_goal(world)
    fresh = relaunch(world)
    got, reason = es.restore_noted(fresh, "7", revs=["origin/sdlc/7"])
    err = capsys.readouterr().err
    assert reason == "" and sorted(got) == ["phase-log.jsonl", "witness.jsonl"]
    assert err.count("\n") == 1 and "restored from the goal branch" in err
    assert "phase-log.jsonl" in err and "witness.jsonl" in err and str(fresh) not in err
    es.restore_noted(fresh, "7", revs=["origin/sdlc/7"])          # nothing missing now: silent
    assert capsys.readouterr().err == ""


def test_restore_noted_is_silent_when_nothing_was_restored(world, capsys):
    es = mod("evidence_store")
    got, reason = es.restore_noted(relaunch(world), "7", revs=["origin/sdlc/7"])
    assert got == [] and reason and capsys.readouterr().err == ""


def test_review_start_prints_the_restore_it_did(world, capsys):
    """#2353: `phase_report.py start review` restores the journal and plan from the branch; it must say so.
    Control (seen red): call plain `restore` in phase_gate again."""
    es, rg = mod("evidence_store"), mod("red_green")
    (world.wt / "tests").mkdir()
    (world.wt / "tests" / "test_new.py").write_text("def test_a():\n    assert False\n")
    row = {"test": "tests/test_new.py::test_a", "kind": "assertion", "provenance": rg.PROVENANCE,
           "hash": "h", "file_hash": "f", "observed_at": 1.0}
    (world.sdlc / "state/witness/7.jsonl").write_text(json.dumps(row) + "\n")
    es.persist(world.sdlc, "7", world.wt)
    push_goal(world)
    fresh = relaunch(world)
    (fresh / "config.json").write_text(json.dumps({"verify": {"enforce": True}}))
    (fresh / "plans").mkdir()
    (fresh / "plans" / "7.md").write_text("# plan\n\n## Tests\n- `tests/test_new.py::test_a`\n")
    capsys.readouterr()
    mod("phase_gate")._red_before_review(fresh, "7")
    err = capsys.readouterr().err
    assert "restored from the goal branch" in err and "witness.jsonl" in err, err


# ---------------------------------------------------------------- #2377: the other two restores say so too

def _restorable(world):
    es = mod("evidence_store")
    es.persist(world.sdlc, "7", world.wt)
    push_goal(world)
    return relaunch(world)


def test_red_green_refusal_prints_the_restore_it_did(world, capsys):
    """Control (seen red): call plain `restore` in `red_green.refusal`."""
    fresh = _restorable(world)
    plan = world.tmp / "plan.md"
    plan.write_text("# plan\n\n## Tests\n- `tests/test_new.py::test_a`\n")
    capsys.readouterr()
    mod("red_green").refusal(fresh, "7", world.wt, plan, None)
    err = capsys.readouterr().err
    assert err.count("restored from the goal branch") == 1 and "witness.jsonl" in err, err
    assert str(fresh) not in err


def test_before_run_compare_prints_the_restore_it_did(world, capsys, monkeypatch):
    """Control (seen red): call plain `restore` in `before_run.compare`."""
    fresh = _restorable(world)
    br = mod("before_run")
    monkeypatch.setattr(br, "_context", lambda sdlc, goal: ("7", world.wt, {}, None))
    capsys.readouterr()
    with pytest.raises(br.Refused):
        br.compare(fresh, "7")                      # no before run is recorded: refused AFTER the restore
    err = capsys.readouterr().err
    assert err.count("restored from the goal branch") == 1 and "phase-log.jsonl" in err, err
    assert str(fresh) not in err


@pytest.mark.parametrize("enabled", [None, True])
def test_commit_leaves_local_default_kinds_out_when_action_log_unset(world, enabled):
    """#395: the local spend records must not reach a goal branch unless `action_log` was switched on."""
    cfg = {"journal": {"enabled": False}}
    if enabled:
        cfg["action_log"] = {"enabled": True}
    (world.sdlc / "config.json").write_text(json.dumps(cfg))
    (world.sdlc / "state" / "witness" / "7.jsonl").unlink()
    (world.sdlc / "state" / "work").mkdir(parents=True)
    (world.sdlc / "state" / "work" / "7.json").write_text(json.dumps(
        {"worktree": str(world.wt), "branch": "sdlc/7", "base": "main"}))
    log = world.sdlc / "state" / "log" / "7.jsonl"
    log.unlink()
    for args in (["start", str(world.sdlc), "7", "research"], ["end", str(world.sdlc), "7", "research"]):
        r = subprocess.run([sys.executable, str(S / "phase_report.py"), *args], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
    assert log.exists(), "phase_report wrote no action-log stream"
    model = '{"goal":"7","kind":"model_choice","model":"sonnet"}'
    log.write_text(log.read_text() + model + "\n")
    stored = world.wt / ".sdlc/evidence/goals/7/phase-log.jsonl"
    work = mod("work")
    config = {**cfg, "work": {"enabled": True}}
    commit = lambda: work.commit(str(world.sdlc), config, "7", message="work")

    def kinds():
        return [json.loads(x)["kind"] for x in stored.read_text().splitlines()] if stored.exists() else []

    if enabled:
        commit()
        assert {"phase_cost", "model_choice", "phase"} <= set(kinds())
        return
    assert {json.loads(x)["kind"] for x in log.read_text().splitlines()} == {"phase_cost", "model_choice"}
    assert commit() == "nothing to commit"
    assert not stored.exists()
    stored.parent.mkdir(parents=True, exist_ok=True)
    # a spend row already on the branch (from a run with the log on) is left as it is
    branch_line = '{"kind":"phase","phase":"research"}\n{"kind":"phase_cost","phase":"research"}'
    stored.write_text(branch_line + "\n")
    commit()
    assert stored.read_text() == branch_line + "\n"
