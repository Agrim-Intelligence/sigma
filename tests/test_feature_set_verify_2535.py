"""#2535 AC-3: goals on one feature branch verify the affected tests; the landing of the set runs the full command once.

The landing runs over the fake git and gh of test_feature_land_front, with `upkeep.enabled` opened explicitly; no
network and no real repository. Control: broken by making `affected_tests.select` never select (the goals turn full).

DOCUMENTED INVOCATION: python -m pytest tests/test_feature_set_verify_2535.py
"""
import json

import test_feature_land_front as front
from test_affected_env_approval_2535 import (  # noqa: F401 - fixtures
    AFFECTED, FULL, _approve, _clean_env, loop_env, repo)


def test_each_goal_runs_the_affected_tests_and_the_landing_runs_everything_once(loop_env, monkeypatch):
    lp, sdlc, repo = loop_env
    _approve(monkeypatch)
    for goal in ("42", "43"):
        assert lp.verify_goal(sdlc, goal) == 0
        ev = _evidence_for(lp, sdlc, goal)
        assert ev["scope"] == "affected" and ev["affected"]["selected"] == ["tests/test_a.py"], ev

    world = front.World(repo)
    config = dict(front.CONFIG, upkeep={"enabled": True}, verify={"command": FULL, "affected": {"command": AFFECTED}})
    out = world.land(config=config)
    assert out["outcome"] == "rehearsal", out
    assert world.verifies == [FULL], world.verifies


def test_a_merge_attempt_runs_the_full_command_once(tmp_path):
    """The fake host never reports the merge, so the run ends unconfirmed: the merge itself is not proven here."""
    world = front.World(tmp_path)
    config = dict(front.CONFIG, upkeep={"enabled": True}, verify={"command": FULL, "affected": {"command": AFFECTED}})
    out = world.land(config=config, merge=True)
    assert out["outcome"] == "unconfirmed:lost-acknowledgment", out
    assert world.verifies == [FULL], world.verifies


def test_a_closed_upkeep_gate_lands_nothing_and_runs_nothing(tmp_path):
    world = front.World(tmp_path)
    out = world.land(config=dict(front.CONFIG, upkeep={"enabled": False}))
    assert out.get("closed") is True and world.verifies == []


def _evidence_for(lp, sdlc, goal):
    return json.loads(lp.state.evidence_path(sdlc, goal).read_text())
