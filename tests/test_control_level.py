"""The shared control level (skills/sigma-loop/scripts/control_level.py): what each of the four goal-running skills
asks, at each level, with the expected answers written out here by hand (not read back from the module).

Run: $HOME/.sigma-venv312/bin/python -m pytest tests/test_control_level.py
(generic form: python -m pytest tests/test_control_level.py)

CONTROLS (each broken alone on 2026-12-16 and seen red): swap run-flag/per-skill precedence; swap per-skill/project;
drop the `approved` clause of checkpoint launch; drop the ALWAYS_ASK clause; drop `--no-merge`; make an invalid level
raise instead of read as unset; return a level when no block is set.
"""
import json
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(os.path.dirname(HERE), "skills", "sigma-loop", "scripts")
sys.path.insert(0, SCRIPTS)
import control_level as cl  # noqa: E402

SKILLS = ["sigma-goal", "sigma-chain", "sigma-loop", "sigma-orchestrate"]


def cfg(level=None, **per):
    block = {}
    if level is not None:
        block["level"] = level
    if per:
        block["skills"] = {k: {"level": v} for k, v in per.items()}
    return {"autonomy": block} if block else {}


# ---- the levels: expected (action) by level and point, identical words for all four skills ------------------
EXPECT = {
    # (level, point, approved) -> action
    ("step", "launch", False): "ask", ("step", "launch", True): "ask",
    ("checkpoint", "launch", False): "ask", ("checkpoint", "launch", True): "proceed",
    ("unattended", "launch", False): "proceed", ("unattended", "launch", True): "proceed",
    ("step", "decision", False): "ask", ("checkpoint", "decision", False): "ask",
    ("unattended", "decision", False): "proceed",
    ("step", "merge", False): "ask", ("checkpoint", "merge", False): "ask", ("unattended", "merge", False): "proceed",
}


@pytest.mark.parametrize("skill", SKILLS)
@pytest.mark.parametrize("key", sorted(EXPECT))
def test_each_level_asks_exactly_where_defined(skill, key):
    level, point, approved = key
    for how in ("project", "per-skill", "flag"):       # the same answer however the level was chosen
        if how == "project":
            d = cl.gate(cfg(level), skill, point, approved=approved)
        elif how == "per-skill":
            d = cl.gate(cfg(**{skill: level}), skill, point, approved=approved)
        else:
            d = cl.gate({}, skill, point, flag=level, approved=approved)
        assert d.action == EXPECT[key], (how, d)


@pytest.mark.parametrize("skill", SKILLS)
@pytest.mark.parametrize("gname,level,approved,want", [
    ("plan", "step", False, "ask"), ("review", "step", False, "ask"), ("retro", "step", True, "ask"),
    ("plan", "checkpoint", False, "ask"), ("plan", "checkpoint", True, "proceed"),
    ("plan-review", "checkpoint", False, "proceed"), ("implement", "checkpoint", False, "proceed"),
    ("plan", "unattended", False, "proceed"), ("review", "unattended", False, "proceed"),
])
def test_phase_gates_step_asks_each_checkpoint_asks_at_the_plan_only(skill, gname, level, approved, want):
    assert cl.gate(cfg(level), skill, "gate", name=gname, approved=approved).action == want


@pytest.mark.parametrize("skill", SKILLS)
@pytest.mark.parametrize("level", cl.LEVELS)
@pytest.mark.parametrize("kind", sorted(cl.ALWAYS_ASK))
def test_a_cap_a_paid_step_and_an_owner_gate_are_asked_at_every_level(skill, level, kind):
    assert cl.gate(cfg(level), skill, "decision", kind=kind).action == "ask"
    assert cl.gate({}, skill, "decision", flag="unattended", kind=kind).action == "ask"


@pytest.mark.parametrize("skill", SKILLS)
@pytest.mark.parametrize("level", [None, *cl.LEVELS])
def test_no_merge_leaves_the_merge_to_a_person_at_any_level(skill, level):
    d = cl.gate(cfg(level) if level else {}, skill, "merge", flags=["no-merge"])
    assert d.action == "ask" and "--no-merge" in d.reason


@pytest.mark.parametrize("skill", SKILLS)
@pytest.mark.parametrize("level", [None, *cl.LEVELS])
def test_dry_run_always_stops_before_a_launch(skill, level):
    assert cl.gate(cfg(level) if level else {}, skill, "launch", flags=["dry-run"]).action == "stop"


def test_unattended_merge_names_the_project_rules_as_still_binding():
    assert "project's merge rules" in cl.gate(cfg("unattended"), "sigma-loop", "merge").reason


# ---- existing flags map onto the shared words ---------------------------------------------------------------
@pytest.mark.parametrize("skill,flag,point,want", [
    ("sigma-orchestrate", "yes", "launch", "proceed"),
    ("sigma-goal", "land", "gate", "proceed"),
    ("sigma-chain", "defaults", "decision", "proceed"),
])
def test_legacy_flags_are_the_unattended_level(skill, flag, point, want):
    d = cl.gate({}, skill, point, flags=[flag])
    assert d.action == want and d.resolved.level == "unattended" and d.resolved.source == "run flag --%s" % flag


@pytest.mark.parametrize("skill,flag", [("sigma-loop", "yes"), ("sigma-loop", "land"), ("sigma-chain", "yes"),
                                        ("sigma-goal", "yes"), ("sigma-orchestrate", "land")])
def test_a_flag_that_is_not_that_skills_own_changes_nothing(skill, flag):
    assert cl.gate({}, skill, "launch", flags=[flag]).action == "today"


# ---- precedence: run flag, then per-skill, then project default, then today ---------------------------------
LV = cl.LEVELS


@pytest.mark.parametrize("flag", [None, *LV])
@pytest.mark.parametrize("per", [None, *LV])
@pytest.mark.parametrize("proj", [None, *LV])
def test_precedence_flag_beats_per_skill_beats_project_beats_today(flag, per, proj):
    config = {"autonomy": {}}
    if proj:
        config["autonomy"]["level"] = proj
    if per:
        config["autonomy"]["skills"] = {"sigma-loop": {"level": per}}
    got = cl.resolve(config, "sigma-loop", flag=flag)
    expected = flag or per or proj
    assert got.level == expected
    assert got.source == ("run flag --autonomy" if flag else "autonomy.skills.sigma-loop.level" if per
                          else "autonomy.level" if proj else "today")


def test_one_skills_override_does_not_move_the_others():
    c = cfg("step", **{"sigma-loop": "unattended"})
    assert cl.resolve(c, "sigma-loop").level == "unattended"
    for other in ("sigma-goal", "sigma-chain", "sigma-orchestrate"):
        assert cl.resolve(c, other).level == "step"


def test_a_run_flag_beats_a_legacy_flag_and_a_legacy_flag_beats_config():
    c = cfg("step", **{"sigma-orchestrate": "checkpoint"})
    assert cl.resolve(c, "sigma-orchestrate", flag="step", flags=["yes"]).level == "step"
    assert cl.resolve(c, "sigma-orchestrate", flags=["yes"]).level == "unattended"
    assert cl.resolve(c, "sigma-orchestrate").level == "checkpoint"


# ---- with no autonomy block every skill behaves as before ----------------------------------------------------
@pytest.mark.parametrize("skill", SKILLS)
@pytest.mark.parametrize("point", cl.POINTS)
@pytest.mark.parametrize("config", [{}, {"autonomy": {}}, {"autonomy": {"skills": {}}}, {"autonomy": "x"},
                                    {"orchestrate": {"launchers": ["host-tool"]}}, {"work": {"auto_merge": "always"}},
                                    {"autonomy": {"level": "loud"}}, {"autonomy": {"skills": {"sigma-loop": 5}}}])
def test_no_autonomy_block_means_today_for_every_skill_and_point(skill, point, config):
    d = cl.gate(config, skill, point, approved=True, name="plan")
    assert d.action == "today" and d.resolved.level is None


def test_the_today_table_is_what_each_skill_does_now():
    """Pinned against the four SKILL.md files as read on 2026-12-16 (docs/control-levels.md § Today)."""
    assert cl.TODAY == {
        "sigma-goal": {"launch": "proceed", "gate": "ask", "decision": "ask", "merge": "project"},
        "sigma-chain": {"launch": "ask-batch", "gate": "n/a", "decision": "ask", "merge": "project"},
        "sigma-loop": {"launch": "proceed", "gate": "n/a", "decision": "proceed", "merge": "project"},
        "sigma-orchestrate": {"launch": "ask-batch", "gate": "n/a", "decision": "proceed", "merge": "orchestrator"},
    }


def test_a_bad_config_level_reads_as_unset_with_a_note_but_a_bad_flag_is_refused():
    r = cl.resolve({"autonomy": {"level": "loud", "skills": {"sigma-loop": {"level": 3}}}}, "sigma-loop")
    assert r.level is None and len(r.notes) == 2
    with pytest.raises(cl.ControlError):
        cl.resolve({}, "sigma-loop", flag="loud")
    with pytest.raises(cl.ControlError):
        cl.gate({}, "sigma-nope", "launch")
    with pytest.raises(cl.ControlError):
        cl.gate({}, "sigma-loop", "teleport")


def test_a_bad_per_skill_level_falls_to_the_project_default_not_to_today():
    c = {"autonomy": {"level": "step", "skills": {"sigma-loop": {"level": "wild"}}}}
    assert cl.resolve(c, "sigma-loop").level == "step"


def test_case_and_spaces_in_a_level_are_forgiven():
    assert cl.resolve(cfg(" Unattended "), "sigma-goal").level == "unattended"


def test_each_skill_can_carry_its_own_extra_settings_without_changing_the_words():
    c = {"autonomy": {"level": "checkpoint", "skills": {"sigma-loop": {"level": "unattended", "ask_before_each_goal": False,
                                                                       "max_goals": 7}}}}
    assert cl.extras(c, "sigma-loop") == {"ask_before_each_goal": False, "max_goals": 7}
    assert cl.extras(c, "sigma-chain") == {}
    assert cl.resolve(c, "sigma-loop").level == "unattended"


# ---- config reading, local override, doctor lines, CLI -------------------------------------------------------
def test_local_override_wins_for_the_named_blocks_only(tmp_path):
    (tmp_path / "config.json").write_text(json.dumps({"autonomy": {"level": "step"}, "work": {"x": 1},
                                                      "orchestrate": {"launch_confirm_minutes": 9}}))
    (tmp_path / "config.local.json").write_text(json.dumps({"autonomy": {"skills": {"sigma-loop": {"level": "unattended"}}},
                                                            "work": {"x": 2}}))
    c = cl.load_config(tmp_path)
    assert cl.resolve(c, "sigma-loop").level == "unattended" and cl.resolve(c, "sigma-goal").level == "step"
    assert c["work"] == {"x": 1} and c["orchestrate"]["launch_confirm_minutes"] == 9
    (tmp_path / "config.local.json").write_text(json.dumps({"orchestrate": {"launch_confirm_minutes": 2}}))
    assert cl.load_config(tmp_path)["orchestrate"]["launch_confirm_minutes"] == 9               # not asked for: not merged
    assert cl.load_config(tmp_path, ("autonomy", "orchestrate"))["orchestrate"]["launch_confirm_minutes"] == 2


def test_report_prints_the_level_and_what_it_allows():
    assert cl.report({})[0] == "sigma-goal: today's behaviour (no autonomy level set)"
    lines = cl.report(cfg("checkpoint", **{"sigma-loop": "unattended"}))
    assert any("sigma-loop: unattended (from autonomy.skills.sigma-loop.level)" in ln and "project merge rules" in ln for ln in lines)
    assert any(ln.startswith("sigma-chain: checkpoint (from autonomy.level)") and "merges still approved by a person" in ln
               for ln in lines)


def _cli(tmp_path, *args):
    return subprocess.run([sys.executable, os.path.join(SCRIPTS, "control_level.py"), *args], capture_output=True, text=True)


def test_cli_gate_report_and_refusals(tmp_path):
    (tmp_path / "config.json").write_text(json.dumps(cfg("checkpoint")))
    p = _cli(tmp_path, "gate", str(tmp_path), "sigma-loop", "launch")
    assert p.returncode == 0 and p.stdout.startswith("ask checkpoint")
    p = _cli(tmp_path, "gate", str(tmp_path), "sigma-loop", "launch", "--approved")
    assert p.stdout.startswith("proceed")
    p = _cli(tmp_path, "gate", str(tmp_path), "sigma-loop", "launch", "--autonomy", "unattended")
    assert p.stdout.startswith("proceed unattended")
    p = _cli(tmp_path, "gate", str(tmp_path), "sigma-loop", "launch", "--autonomy", "loud")
    assert p.returncode == 2 and p.stdout == "" and "not a level" in p.stderr
    p = _cli(tmp_path, "report", str(tmp_path))
    assert p.returncode == 0 and "sigma-goal: checkpoint" in p.stdout
