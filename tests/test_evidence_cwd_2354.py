"""#2354 / #2355: goal state is written where review reads it, and `work.py pr` never pushes stale evidence.

#2354: `loop.py red .sdlc <goal>` from a goal worktree resolved the worktree's own `.sdlc` (no config.json),
recorded the red there and said "recorded". Review reads the main checkout, so it refused for no red.
#2355: `work.py pr` pushed evidence without a newer local `witness.jsonl`; a fresh clone then refused review.

Real git repos in tmp_path: a main checkout with `.sdlc`, and a linked goal worktree.
"""
import importlib.util
import json
import pathlib
import subprocess
import sys

import pytest

S = pathlib.Path(__file__).resolve().parents[1] / "skills/sigma-loop/scripts"
sys.path.insert(0, str(S))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))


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
    main = tmp_path / "main"
    main.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main", str(main)], check=True)
    (main / "README").write_text("x")
    git(main, "add", "README")
    git(main, "commit", "-qm", "init")
    (main / ".sdlc" / "state" / "witness").mkdir(parents=True)
    (main / ".sdlc" / "config.json").write_text("{}")
    wt = tmp_path / "wt"
    git(main, "worktree", "add", "-q", "-b", "sdlc/7", str(wt))
    (wt / ".sdlc").mkdir(exist_ok=True)           # a goal worktree carries its own `.sdlc`, with no config.json
    import types
    return types.SimpleNamespace(main=main, wt=wt, sdlc=main / ".sdlc", wsdlc=wt / ".sdlc")


@pytest.mark.parametrize("verb", ["red", "note", "log", "emit", "agent-beat", "waive-phases"])
def test_state_writing_verbs_refuse_a_worktree_sdlc(world, verb, capsys):
    lp = mod("loop")
    args = {"red": ["7"], "note": ["7", "journey", "x"], "log": ["7", "phase", "x"], "emit": ["7", "x", "{}"],
            "agent-beat": ["7"], "waive-phases": ["7", "why"]}[verb]
    rc = lp.main(["loop.py", verb, str(world.wsdlc), *args])
    err = capsys.readouterr().err
    assert rc == 2 and "worktree_sdlc" in err, err
    assert "main checkout" in err
    assert not (world.wsdlc / "state").exists(), "state was written into the worktree's .sdlc"


def test_red_without_config_refuses_and_writes_nothing(tmp_path, capsys):
    d = tmp_path / ".sdlc"
    d.mkdir()
    rc = mod("loop").main(["loop.py", "red", str(d), "7"])
    err = capsys.readouterr().err
    assert rc == 2 and "no config.json" in err, err
    assert not (d / "state").exists()


def test_red_in_the_main_checkout_is_not_refused_by_the_guard(world, capsys):
    rc = mod("loop").main(["loop.py", "red", str(world.sdlc), "7"])
    err = capsys.readouterr().err
    assert "worktree_sdlc" not in err and "no config.json" not in err, err


def _journal(world, name, rows):
    if name == "witness.jsonl":
        p = world.sdlc / "state/witness/7.jsonl"
    elif name == "phase-log.jsonl":
        p = world.sdlc / "state/log/7.jsonl"
    else:
        p = mod("before_run").path(world.sdlc, "7")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("".join(json.dumps(r) + "\n" for r in rows))


def test_stale_names_a_journal_the_branch_copy_lacks(world):
    es = mod("evidence_store")
    _journal(world, "witness.jsonl", [{"test": "t::a", "kind": "assertion"}])
    es.persist(world.sdlc, "7", world.wt)
    assert es.stale(world.sdlc, "7", world.wt) == []
    _journal(world, "witness.jsonl", [{"test": "t::a", "kind": "assertion"}, {"test": "t::b", "kind": "assertion"}])
    assert es.stale(world.sdlc, "7", world.wt) == ["witness.jsonl"]


def test_stale_is_empty_when_no_local_journal_exists(world):
    assert mod("evidence_store").stale(world.sdlc, "7", world.wt) == []


def test_stale_names_a_journal_never_copied(world):
    _journal(world, "witness.jsonl", [{"test": "t::a", "kind": "assertion"}])
    assert mod("evidence_store").stale(world.sdlc, "7", world.wt) == ["witness.jsonl"]


def test_stale_ignores_rows_the_branch_holds_that_local_lacks(world):
    es = mod("evidence_store")
    _journal(world, "witness.jsonl", [{"test": "t::a", "kind": "assertion"}, {"test": "t::b", "kind": "assertion"}])
    es.persist(world.sdlc, "7", world.wt)
    _journal(world, "witness.jsonl", [{"test": "t::b", "kind": "assertion"}])     # a fresh container's partial journal
    assert es.stale(world.sdlc, "7", world.wt) == []


def test_pr_refuses_when_local_witness_is_newer_than_the_committed_copy(tmp_path, monkeypatch):
    import test_work as tw
    d = tw._sdlc(tmp_path)
    goal = tw._started(d, pr="")
    es = mod("evidence_store")
    monkeypatch.setattr(tw.work, "_load", lambda n: es if n == "evidence_store" else mod(n))
    monkeypatch.setattr(es, "stale", lambda *a, **k: ["witness.jsonl"])
    out = tw.work.pr(d, tw.ON, goal, run=tw._runner([]))
    assert "witness.jsonl" in out and f"`work.py commit {d} {goal}`" in out and "nothing pushed" in out


def test_stale_ignores_the_phase_log(world):
    es = mod("evidence_store")
    _journal(world, "phase-log.jsonl", [{"kind": "phase"}])
    assert es.stale(world.sdlc, "7", world.wt) == []


def test_stale_names_before_run(world):
    _journal(world, "before-run.jsonl", [{"cmd": "x"}])
    assert mod("evidence_store").stale(world.sdlc, "7", world.wt) == ["before-run.jsonl"]


@pytest.mark.parametrize("verb,args", [("note", ["7", "journey", "x"]), ("agent-beat", ["7"])])
def test_a_worktree_checkout_with_its_own_config_is_not_refused(world, verb, args, capsys):
    (world.wsdlc / "config.json").write_text("{}")
    mod("loop").main(["loop.py", verb, str(world.wsdlc), *args])
    assert "worktree_sdlc" not in capsys.readouterr().err


def test_red_refuses_a_worktree_sdlc_even_with_a_config(world, capsys):
    (world.wsdlc / "config.json").write_text("{}")
    assert mod("loop").main(["loop.py", "red", str(world.wsdlc), "7"]) == 2
    assert "worktree_sdlc" in capsys.readouterr().err
