"""The goal-list builder (skills/sigma-orchestrate/scripts/goal_list.py): blockers come from deps.py's parser, and a goal
file that disagrees with the parse fails the plan. (A hand-written parser dropped the blockers of 48 goals.)

Run: $HOME/.sigma-venv312/bin/python -m pytest tests/test_orchestrate_goal_list.py
(generic form: python -m pytest tests/test_orchestrate_goal_list.py)

CONTROLS (each broken alone on 2026-12-16 and seen red): ignore `comment-edge`; count `weak` refs; drop the
open-external check; compare only `blockers` and not `external_blockers`; skip the in-facts/in-file membership check;
let waves.py ignore --facts.
"""
import json
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(os.path.dirname(HERE), "skills", "sigma-orchestrate", "scripts")
sys.path.insert(0, SCRIPTS)
import goal_list as GL  # noqa: E402


def goal(n, body="", comments=(), **kw):
    return dict({"n": n, "title": "goal %d" % n, "body": body, "comments": list(comments), "priority": "P2",
                 "base": "main", "claims": ["a%d/" % n]}, **kw)


def facts(*goals, refs=None):
    return {"goals": list(goals), "refs": refs or {}}


def test_blockers_are_read_from_the_explicit_marker_in_body_and_comments():
    f = facts(goal(1), goal(2, "**Blocked by:** #1"), goal(3, "plain", ["Blocked by #2 (found later)"]),
              goal(4, "**Blocked by:** #1\n**Blocked by:** #2"))
    got = GL.derive(f)
    assert got[1] == {"blockers": [], "external_blockers": []}
    assert got[2]["blockers"] == [1] and got[3]["blockers"] == [2] and got[4]["blockers"] == [1, 2]


def test_prose_naming_two_refs_after_one_trigger_yields_only_the_first_so_the_second_must_be_marked():
    """The real parser's reading, which a hand-written one gets wrong in its own way: only #1 is an edge."""
    f = facts(goal(1), goal(2), goal(3, "depends on #1 and #2"))
    assert GL.derive(f)[3]["blockers"] == [1]
    doc = GL.build(f)
    doc["goals"][2]["blockers"] = [1, 2]                  # a goal file that lists both
    assert GL.diff(doc, f) == ["#3 blockers: goal file [1, 2], parsed [1]"]


@pytest.mark.parametrize("body", ["see #1 for background", "needs #1 first", "this relates to #1", "(#1)"])
def test_a_weak_word_or_a_mention_is_not_a_blocker_until_the_agent_marks_it(body):
    assert GL.derive(facts(goal(1), goal(2, body)))[2]["blockers"] == []


def test_an_outside_open_blocker_is_external_and_a_closed_one_is_dropped():
    f = facts(goal(2, "**Blocked by:** #90\n**Blocked by:** #91"), refs={"90": "open", "91": "closed"})
    assert GL.derive(f)[2] == {"blockers": [], "external_blockers": [90]}


def test_an_outside_ref_with_no_recorded_state_is_refused_not_guessed():
    with pytest.raises(ValueError, match="#90"):
        GL.derive(facts(goal(2, "**Blocked by:** #90")))


def test_the_builder_keeps_the_hand_fields_and_overwrites_nothing_else():
    doc = GL.build(facts(goal(1, held="needs a person", open_prs=[7]), goal(2, "**Blocked by:** #1")))
    g1, g2 = doc["goals"]
    assert g1["held"] == "needs a person" and g1["open_prs"] == [7] and g1["claims"] == ["a1/"]
    assert g2["blockers"] == [1] and g2["priority"] == "P2" and g2["base"] == "main"


def test_a_goal_file_that_dropped_blockers_fails_and_names_each_difference():
    f = facts(*[goal(n, "**Blocked by:** #%d" % (n - 1) if n > 1 else "") for n in range(1, 50)])
    good = GL.build(f)
    assert GL.diff(good, f) == []
    bad = json.loads(json.dumps(good))
    for g in bad["goals"][1:]:
        g["blockers"] = []                       # the 48 dropped blockers
    lines = GL.diff(bad, f)
    assert len(lines) == 48 and lines[0] == "#2 blockers: goal file [], parsed [1]"


@pytest.mark.parametrize("mutate,expect", [
    (lambda d: d["goals"][1].update(blockers=[1, 1]), []),                        # a duplicate is the same set
    (lambda d: d["goals"][1].update(blockers=[]), ["#2 blockers: goal file [], parsed [1]"]),
    (lambda d: d["goals"][0].update(blockers=[2]), ["#1 blockers: goal file [2], parsed []"]),
    (lambda d: d["goals"][1].update(external_blockers=[77]), ["#2 external_blockers: goal file [77], parsed []"]),
    (lambda d: d["goals"].pop(), ["#3 is in the facts but not in the goal file"]),
    (lambda d: d["goals"].append({"n": 9, "blockers": []}), ["#9 is in the goal file but not in the facts"]),
])
def test_diff_catches_each_kind_of_disagreement(mutate, expect):
    f = facts(goal(1), goal(2, "**Blocked by:** #1"), goal(3))
    doc = GL.build(f)
    mutate(doc)
    assert GL.diff(doc, f) == expect


def run(*args):
    return subprocess.run([sys.executable, *args], capture_output=True, text=True)


def test_plan_is_refused_on_a_difference_and_printed_when_they_agree(tmp_path):
    f = facts(goal(1), goal(2, "**Blocked by:** #1"))
    (tmp_path / "facts.json").write_text(json.dumps(f))
    good = GL.build(f)
    (tmp_path / "good.json").write_text(json.dumps(good))
    p = run(os.path.join(SCRIPTS, "goal_list.py"), "plan", str(tmp_path / "good.json"), str(tmp_path / "facts.json"))
    assert p.returncode == 0 and json.loads(p.stdout)["waves"] == [[1], [2]]
    good["goals"][1]["blockers"] = []
    (tmp_path / "bad.json").write_text(json.dumps(good))
    p = run(os.path.join(SCRIPTS, "goal_list.py"), "plan", str(tmp_path / "bad.json"), str(tmp_path / "facts.json"))
    assert p.returncode == 1 and p.stdout == "" and "#2 blockers: goal file [], parsed [1]" in p.stderr
    p = run(os.path.join(SCRIPTS, "waves.py"), "plan", str(tmp_path / "bad.json"), "--facts", str(tmp_path / "facts.json"))
    assert p.returncode == 1 and p.stdout == "" and "no plan" in p.stderr
    p = run(os.path.join(SCRIPTS, "waves.py"), "plan", str(tmp_path / "good.json"), "--facts", str(tmp_path / "facts.json"))
    assert p.returncode == 0 and json.loads(p.stdout)["waves"] == [[1], [2]]
    (tmp_path / "state.json").write_text("{}")
    p = run(os.path.join(SCRIPTS, "waves.py"), "ready", str(tmp_path / "bad.json"), str(tmp_path / "state.json"),
            "--facts", str(tmp_path / "facts.json"))
    assert p.returncode == 1


def test_build_cli_emits_a_goal_file_that_verifies(tmp_path):
    f = facts(goal(5), goal(6, "**Blocked by:** #5"), goal(7, "**Blocked by:** #99", refs={}) , refs={"99": "open"})
    (tmp_path / "f.json").write_text(json.dumps(f))
    p = run(os.path.join(SCRIPTS, "goal_list.py"), "build", str(tmp_path / "f.json"))
    assert p.returncode == 0
    (tmp_path / "g.json").write_text(p.stdout)
    assert json.loads(p.stdout)["goals"][2]["external_blockers"] == [99]
    assert run(os.path.join(SCRIPTS, "goal_list.py"), "verify", str(tmp_path / "g.json"), str(tmp_path / "f.json")).returncode == 0
