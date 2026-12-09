"""#2047: `verify.scope: goal` lets a goal's own `verify_command` REPLACE the repository `verify.command` for that goal's
verify; the done gate does not weaken (a goal-scoped green is never a full green off a `feature/` base).

Controls (one clause each): the default is the old two-command list; `repo` is the default spelled out; only `goal`
narrows; narrowing needs a goal command (no goal command -> the repository command still runs); an unknown value is
refused, never defaulted; the evidence says `scope: goal`; `done_refusal` refuses it off a feature base.
"""
import json
import os
import pathlib
import subprocess
import sys

import pytest

from test_goal_verify_command import GOAL, REPO, SCRIPTS, _config, _grant_git_local, _mod, _project, _record, _touch_command


def _with_scope(sdlc, scope):
    config = _config(sdlc)
    config["verify"]["scope"] = scope
    (sdlc / "config.json").write_text(json.dumps(config))
    return _config(sdlc)


def test_default_runs_the_repository_command_first(tmp_path):
    sdlc = _project(tmp_path / "p")
    _record(sdlc, "42", GOAL)
    state = _mod("state")
    assert state.declared_verify_commands("42", _config(sdlc), sdlc) == [REPO, GOAL]
    assert state.declared_verify_commands("42", _with_scope(sdlc, "repo"), sdlc) == [REPO, GOAL]


def test_scope_goal_replaces_the_repository_command(tmp_path):
    sdlc = _project(tmp_path / "p")
    _record(sdlc, "42", GOAL)
    state = _mod("state")
    assert state.declared_verify_commands("42", _with_scope(sdlc, "goal"), sdlc) == [GOAL]
    assert state.verify_narrowed("42", _config(sdlc), sdlc) is True
    # the local-file goal without a record narrows the same way
    goal = sdlc / "goals" / "7.md"
    goal.write_text("---\nid: 7\nstatus: pending\nverify_command: echo mine\n---\n")
    assert state.declared_verify_commands(str(goal), _config(sdlc), sdlc) == ["echo mine"]


def test_scope_goal_without_a_goal_command_keeps_the_repository_command(tmp_path):
    sdlc = _project(tmp_path / "p")
    _record(sdlc, "42", None)
    state = _mod("state")
    cfg = _with_scope(sdlc, "goal")
    assert state.declared_verify_commands("42", cfg, sdlc) == [REPO]
    assert state.verify_narrowed("42", cfg, sdlc) is False


def test_only_the_word_goal_narrows_and_an_unknown_value_is_refused(tmp_path):
    sdlc = _project(tmp_path / "p")
    _record(sdlc, "42", GOAL)
    state = _mod("state")
    for value in ("GOAL ", True):
        cfg = _with_scope(sdlc, value)
        with pytest.raises(ValueError):
            state.declared_verify_commands("42", cfg, sdlc)


def _evidence(sdlc, **fields):
    ev = _mod("state").evidence_path(str(sdlc), "7")
    ev.parent.mkdir(parents=True, exist_ok=True)
    ev.write_text(json.dumps(dict({"exit": 0, "at": 9e18}, **fields)))


def test_done_refusal_does_not_accept_goal_scoped_evidence_off_a_feature_base(tmp_path):
    sdlc = tmp_path / ".sdlc"
    (sdlc / "state").mkdir(parents=True)
    state = _mod("state")
    _evidence(sdlc, scope="goal")
    for base in ("main", None, "release/1"):
        refusal = state.done_refusal(str(sdlc), "7", base=base)
        assert refusal and "goal-scoped" in refusal, (base, refusal)
    refusal = state.done_refusal(str(sdlc), "7", base="feature/auth")
    assert not refusal or "goal-scoped" not in refusal


def test_done_refusal_still_accepts_full_evidence_as_before(tmp_path):
    sdlc = tmp_path / ".sdlc"
    (sdlc / "state").mkdir(parents=True)
    _evidence(sdlc, scope="full")
    refusal = _mod("state").done_refusal(str(sdlc), "7", base="main")
    assert not refusal or ("goal-scoped" not in refusal and "affected" not in refusal)


def test_verify_runs_only_the_goal_command_and_marks_the_evidence(tmp_path):
    repo_ran, goal_ran = tmp_path / "repo-ran", tmp_path / "goal-ran"
    sdlc = _project(tmp_path / "p", _touch_command(repo_ran))
    _record(sdlc, "42", _touch_command(goal_ran))
    _with_scope(sdlc, "goal")
    _grant_git_local(sdlc.parent)
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    done = subprocess.run([sys.executable, str(SCRIPTS / "loop.py"), "verify", str(sdlc), "42"], cwd=str(sdlc.parent),
                          env=env, capture_output=True, text=True, timeout=300)
    assert goal_ran.exists() and not repo_ran.exists(), (done.returncode, done.stdout, done.stderr)
    evidence = json.loads(_mod("state").evidence_path(str(sdlc), "42").read_text())
    assert evidence["scope"] == "goal", evidence


def test_scope_goal_with_no_repository_command_is_not_a_narrowing(tmp_path):
    sdlc = _project(tmp_path / "p", None)
    _record(sdlc, "42", GOAL)
    state = _mod("state")
    config = {"verify": {"scope": "goal"}}
    assert state.declared_verify_commands("42", config, sdlc) == [GOAL]
    assert state.verify_narrowed("42", config, sdlc) is False
