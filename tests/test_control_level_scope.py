"""Scope: the unattended orchestrator machinery lives in `sigma-orchestrate` and its `orchestrate` config block only.
`sigma-goal`, `sigma-loop`, `sigma-chain` and every other skill neither read nor use that block, the launcher module or the
background launcher; they share only the control-level words (control_level.py). Also: /sigma-doctor prints the active level
and the launcher state, and the docs describe what the code does.

Run: $HOME/.sigma-venv312/bin/python -m pytest tests/test_control_level_scope.py
(generic form: python -m pytest tests/test_control_level_scope.py)

CONTROL (broken alone on 2026-12-16 and seen red): add `launchers` to the sigma-loop SKILL.md; read
`config["orchestrate"]` in a sigma-loop script; make `gate` consult the `orchestrate` block.
"""
import importlib.util
import json
import os
import pathlib
import re
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SKILLS = ROOT / "skills"
sys.path.insert(0, str(SKILLS / "sigma-loop" / "scripts"))
import control_level as cl  # noqa: E402

ORCH_ONLY = ("launchers.py", "background_cli", "background-cli", "batch_state", "goal_list", "launches.jsonl",
             "orchestrate.launchers", "launch_confirm_minutes")
FOUR = ("sigma-goal", "sigma-chain", "sigma-loop", "sigma-orchestrate")
#: the two skills that may name the orchestrate block: the orchestrator, and the doctor which only REPORTS it
ALLOWED = {"sigma-orchestrate", "sigma-doctor"}


def _files(skill):
    return [p for p in (SKILLS / skill).rglob("*") if p.is_file() and p.suffix in (".py", ".md", ".sh", ".json")]


@pytest.mark.parametrize("skill", sorted(p.name for p in SKILLS.iterdir() if p.is_dir() and p.name not in ALLOWED))
def test_no_other_skill_names_the_orchestrator_machinery_or_reads_its_config_block(skill):
    for path in _files(skill):
        text = path.read_text(errors="replace")
        for needle in ORCH_ONLY:
            assert needle not in text, "%s names %s" % (path.relative_to(ROOT), needle)
        for pat in (r"""\[["']orchestrate["']\]""", r"""\.get\(["']orchestrate["']"""):
            assert not re.search(pat, text), "%s reads the orchestrate config block" % path.relative_to(ROOT)


def test_the_orchestrate_block_is_read_by_the_orchestrator_and_only_reported_by_the_doctor():
    readers = {p.parent.parent.name for p in SKILLS.glob("*/scripts/*.py")
               if re.search(r"""get\(["']orchestrate["']|\[["']orchestrate["']\]""", p.read_text(errors="replace"))}
    assert readers == {"sigma-orchestrate"}


def test_control_level_does_not_import_or_consult_the_launcher_block_when_deciding():
    src = (SKILLS / "sigma-loop" / "scripts" / "control_level.py").read_text()
    body = src.split('"""', 2)[2]                                   # past the module docstring
    for needle in ("import launchers", "background_cli", '"orchestrate"', "launches.jsonl"):
        assert needle not in body, needle


@pytest.mark.parametrize("skill", FOUR)
@pytest.mark.parametrize("point", cl.POINTS)
@pytest.mark.parametrize("level", [None, "step", "checkpoint", "unattended"])
def test_the_orchestrate_block_changes_no_skills_answer(skill, point, level):
    base = {"autonomy": {"level": level}} if level else {}
    loud = dict(base, orchestrate={"launchers": ["background-cli"], "background_cli": {"enabled": True, "max_parallel": 9}})
    a = cl.gate(base, skill, point, approved=True, name="plan")
    b = cl.gate(loud, skill, point, approved=True, name="plan")
    assert (a.action, a.reason) == (b.action, b.reason)


def test_only_the_four_goal_running_skills_use_the_shared_words():
    users = {p.parent.name for p in SKILLS.glob("*/SKILL.md") if "control_level.py" in p.read_text()
             or "control-level.md" in p.read_text()}
    assert users == set(FOUR)


@pytest.mark.parametrize("skill", ["sigma-goal", "sigma-chain", "sigma-loop"])
def test_the_three_other_skills_point_at_the_shared_page_that_says_no_level_set_changes_nothing(skill):
    text = (SKILLS / skill / "SKILL.md").read_text()
    assert "--autonomy" in text and "control-level.md" in text
    ref = (SKILLS / "sigma-loop" / "references" / "control-level.md").read_text()
    assert "with none of them set, ignore this page and do\nexactly what the skill says without it" in ref


# ---- /sigma-doctor ---------------------------------------------------------------------------------------------
def _doctor():
    spec = importlib.util.spec_from_file_location("doctor_ctl", SKILLS / "sigma-doctor" / "scripts" / "doctor.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_doctor_prints_the_active_level_per_skill_and_the_launcher_state(tmp_path):
    cfg = {"autonomy": {"level": "checkpoint", "skills": {"sigma-loop": {"level": "unattended"}}}}
    (tmp_path / "config.json").write_text(json.dumps(cfg))
    d = tmp_path / "state" / "orchestrate" / "b"
    d.mkdir(parents=True)
    (d / "launches.jsonl").write_text(json.dumps({"goal": 1, "launcher": "host-tool", "at": 1,
                                                  "result": "refused: Start sessions only on the user's own words"}) + "\n")
    rows = _doctor()._control_level_rows(cfg, tmp_path)
    names = [r["name"] for r in rows]
    text = "\n".join(names)
    assert all(r["ok"] for r in rows)
    assert "sigma-goal: checkpoint (from autonomy.level): asks once per batch or wave; merges still approved by a person" in names
    assert "sigma-loop: unattended (from autonomy.skills.sigma-loop.level): asks nothing extra; project merge rules still bind" in names
    assert "launchers configured: host-tool, background-cli (then the person)" in text
    assert "refused 1 unattended start(s)" in text and "Start sessions only on the user's own words" in text


def test_doctor_with_no_autonomy_block_says_today_and_a_bad_value_fails_with_the_fix(tmp_path):
    (tmp_path / "config.json").write_text("{}")
    rows = _doctor()._control_level_rows({}, tmp_path)
    assert "sigma-goal: today's behaviour (no autonomy level set)" in [r["name"] for r in rows]
    bad = {"autonomy": {"level": "loud"}, "orchestrate": {"background_cli": {"effort": "turbo"}}}
    (tmp_path / "config.json").write_text(json.dumps(bad))
    rows = _doctor()._control_level_rows(bad, tmp_path)
    failing = [r for r in rows if not r["ok"]]
    assert len(failing) == 2 and all(r["fix"] for r in failing)


# ---- docs -----------------------------------------------------------------------------------------------------
def test_the_docs_describe_the_levels_the_precedence_and_the_orchestrator_block():
    page = (ROOT / "docs" / "control-levels.md").read_text()
    for needle in ("`step`", "`checkpoint`", "`unattended`", "--autonomy", "autonomy.skills.<skill>.level", "autonomy.level",
                   "final human review of each generated test", "--yes", "--no-merge", "--land", "--defaults",
                   "cloud supervisor", "send_later", "sigma-batch-state", "launches.jsonl", "deps.py"):
        assert needle in page, needle
    order = [page.index(k) for k in ("The run flag", "autonomy.skills.<skill>.level", "**`autonomy.level`**", "Today's behaviour")]
    assert order == sorted(order)
    conf = (ROOT / "docs" / "configuration.md").read_text()
    for key in ("`autonomy.level`", "`autonomy.skills.<skill>.level`", "`orchestrate.launchers`", "`orchestrate.background_cli`",
                "`orchestrate.launch_confirm_minutes`"):
        assert key in conf, key
    launch = (SKILLS / "sigma-orchestrate" / "references" / "launch.md").read_text()
    for needle in ("Fall-through and the background launcher", "refused: <text>", "never retried in a loop", "seat limit",
                   "usage stop", "memory guard", "first use", "`unattended` control level"):
        assert needle.lower() in launch.lower(), needle
    runmd = (SKILLS / "sigma-orchestrate" / "references" / "run.md").read_text()
    assert "wake-check" in runmd and "launchers.py confirm" in runmd
    assert "control-levels.md" in (ROOT / "docs" / "orchestrate.md").read_text()


def test_the_documented_defaults_are_the_coded_defaults():
    sys.path.insert(0, str(SKILLS / "sigma-orchestrate" / "scripts"))
    import launchers as L
    s = L.settings({})
    conf = (ROOT / "docs" / "configuration.md").read_text()
    row = next(ln for ln in conf.splitlines() if ln.startswith("| `orchestrate.background_cli`"))
    for k, v in (("enabled", "true"), ("model", '"sonnet"'), ("effort", '"medium"'), ("permission_mode", '"auto"'),
                 ("where", '"local-worktree"'), ("stop_at_weekly_usage_pct", "80")):
        assert '"%s": %s' % (k, v) in row, k
        assert json.loads(v) == s.bg[k], (k, s.bg[k])
