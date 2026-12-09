"""#2321: affected-only verify on a feature branch. On by default; only `enabled: false` turns it off; every doubt runs the full suite.

Each guard clause was broken on its own and seen red (see the pull request). The selection is the plan's declared
`## Test map` plus the per-feature group; it is NOT computed from imports, and no speedup is measured here.
"""
import importlib.util
import json
import pathlib
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "skills" / "sigma-loop" / "scripts"


def _load(name):
    spec = importlib.util.spec_from_file_location(name + "_t2321", SCRIPTS / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


at = _load("affected_tests")
CONFIG = {"verify": {"command": "pytest", "affected": {"enabled": True, "command": "pytest {files}"}}}
PLAN = "## Test map\n- AC-1: tests/test_a.py::test_x, tests/test_b.py::test_y\n- AC-2: tests/test_a.py::test_z\n"


@pytest.fixture
def tree(tmp_path):
    (tmp_path / "tests").mkdir()
    for name in ("test_a.py", "test_b.py", "test_c.py"):
        (tmp_path / "tests" / name).write_text("def test_x():\n    pass\n")
    return tmp_path


def pick(tree, plan=PLAN, config=CONFIG, base="feature/auth", changed=("tests/test_a.py",), trust="git-local"):
    return at.select(config, plan, str(tree), ".sdlc", base, None if changed is None else list(changed), trust)


@pytest.mark.parametrize("verify", [{"command": "pytest"}, {"command": "pytest", "affected": {}},
                                    {"command": "pytest", "affected": {"enabled": True}}])
def test_on_by_default_with_a_command_derived_from_plain_pytest(tree, verify):
    got = pick(tree, config={"verify": verify})
    assert got["full"] is False
    assert got["command"] == "pytest tests/test_a.py tests/test_b.py"


def test_only_an_explicit_false_turns_it_off(tree):
    off = {"verify": {"command": "pytest", "affected": {"enabled": False, "command": "pytest {files}"}}}
    assert pick(tree, config=off) is None
    for doubt in ("false", 0, None):
        got = pick(tree, config={"verify": {"command": "pytest", "affected": {"enabled": doubt}}})
        assert got["full"] is True and "enabled" in got["reason"], doubt


@pytest.mark.parametrize("base", ["main", None])
def test_by_default_it_says_nothing_off_a_feature_base(tree, base):
    assert pick(tree, config={"verify": {"command": "pytest"}}, base=base) is None
    assert pick(tree, config={"verify": {"command": "pytest", "affected": {}}}, base=base) is None


@pytest.mark.parametrize("command", ["pytest", "pytest -q -x --tb=short", "python -m pytest -rs -nauto",
                                     "python3 -m pytest -n{workers} -pno:x"])
def test_a_plain_pytest_command_is_derived(command):
    assert at.derive(command) == command + " {files}"


@pytest.mark.parametrize("command", [
    "pytest tests", "pytest -q tests/test_a.py", "pytest -k name", "make test", "python -m unittest",
    "pytest && echo ok", "pytest -q; true", "pytest | tee log", "pytest > log", "pytest -q $EXTRA",
    "pytest -q `x`", "pytest\nrm x", "pytest\n-q", "pytest\r-q", "FOO=1 pytest", "./pytest", "tox -- -q", "pytest --", "pytest -q #c",
    "pytest -k'a b'", "pytest --lf=*", "pytest {files}", "", None, ["pytest"],
])
def test_anything_else_is_not_derived(command):
    assert at.derive(command) is None


def test_an_underivable_command_runs_full_and_says_why_in_one_line(tree):
    got = pick(tree, config={"verify": {"command": "make test"}})
    assert got["full"] is True and "not `pytest` or `python -m pytest`" in got["reason"]
    assert "\n" not in at.describe(got, 1.0)


def test_the_default_does_not_widen_the_environment_approval(tree):
    got = pick(tree, config={"verify": {"command": "pytest"}}, trust="environment")
    assert got["full"] is True and "git-local" in got["reason"]


def test_selects_the_plans_test_map_files(tree):
    got = pick(tree)
    assert got["full"] is False
    assert got["files"] == ["tests/test_a.py", "tests/test_b.py"]
    assert got["command"] == "pytest tests/test_a.py tests/test_b.py"


def test_a_backticked_test_map_path_selects_the_file(tree):
    """#2358: `tests/x.py::t` keeps its backticks in the plan; they are not part of the path."""
    plan = "## Test map\n- AC-1: `tests/test_a.py::test_x`, ` tests/test_b.py::test_y `\n- AC-2: `tests/test_a.py`\n"
    got = pick(tree, plan=plan)
    assert got["full"] is False, got["reason"]
    assert got["files"] == ["tests/test_a.py", "tests/test_b.py"]


def test_a_backticked_missing_path_still_falls_back_with_the_same_reason(tree):
    plain = pick(tree, plan="## Test map\n- AC-1: tests/test_missing.py::t\n")
    ticked = pick(tree, plan="## Test map\n- AC-1: `tests/test_missing.py::t`\n")
    assert ticked["full"] is True
    assert ticked["reason"] == plain["reason"]


def test_group_files_join_the_selection(tree):
    at.record_group(str(tree), ".sdlc", "auth", "99", ["tests/test_c.py"])
    got = pick(tree)
    assert got["files"] == ["tests/test_a.py", "tests/test_b.py", "tests/test_c.py"]


def test_a_vanished_group_file_is_left_out_not_run(tree):
    at.record_group(str(tree), ".sdlc", "auth", "99", ["tests/test_gone.py"])
    got = pick(tree)
    assert "tests/test_gone.py" not in got["files"]
    assert got["full"] is False


@pytest.mark.parametrize("kwargs, why", [
    ({"base": None}, "no base branch"),                       # #2456: a named trunk base is selected, see test_affected_trunk_2456
    ({"base": "feature/a b"}, "unit name"),
    ({"plan": None}, "no plan"),
    ({"plan": "## Other\n"}, "Test map"),
    ({"plan": "## Test map\n- AC-1: UNTESTABLE: docs\n"}, "impact is not declared"),
    ({"plan": "## Test map\n- AC-1: none: docs\n"}, "impact is not declared"),
    ({"plan": "## Test map\n- AC-1: vitest: a.ts > s > t\n"}, "runner"),
    ({"plan": "## Test map\n- AC-1: tests/test_missing.py::t\n"}, "missing"),
    ({"changed": ("tests/conftest.py",)}, "shared"),
    ({"changed": ("pyproject.toml",)}, "shared"),
    ({"changed": ("requirements-dev.txt",)}, "shared"),
    ({"trust": "environment"}, "git-local"),
    ({"trust": None}, "git-local"),
    ({"changed": None}, "changed paths"),
])
def test_every_doubt_runs_the_full_suite_and_says_why(tree, kwargs, why):
    got = pick(tree, **kwargs)
    assert got is not None and got["full"] is True and got["files"] == []
    assert why in got["reason"], got["reason"]


def test_a_command_without_the_placeholder_is_full(tree):
    cfg = {"verify": {"affected": {"enabled": True, "command": "pytest"}}}
    got = pick(tree, config=cfg)
    assert got["full"] is True and "{files}" in got["reason"]


def test_a_malformed_block_is_full_not_a_crash(tree):
    got = pick(tree, config={"verify": {"affected": "yes"}})
    assert got["full"] is True


def test_a_file_name_cannot_inject_shell(tree):
    (tree / "tests" / "a b;rm.py").write_text("x = 1\n")
    plan = "## Test map\n- AC-1: tests/a b;rm.py::t\n"
    got = pick(tree, plan=plan)
    assert got["command"] == "pytest 'tests/a b;rm.py'"


def test_the_line_names_selected_left_out_and_reason(tree):
    at.record_group(str(tree), ".sdlc", "auth", "99", ["tests/test_c.py"])
    line = at.describe(pick(tree), 12.3)
    assert "selected 3" in line and "12.3s" in line and "affected-only" in line
    full = at.describe(pick(tree, base=None), 4.0)
    assert "full suite" in full and "no base branch" in full


def test_record_group_is_one_file_per_goal(tree):
    at.record_group(str(tree), ".sdlc", "auth", "7", ["tests/test_b.py", "tests/test_a.py"])
    path = tree / ".sdlc" / "affected" / "auth" / "7.txt"
    assert path.read_text().splitlines() == ["tests/test_a.py", "tests/test_b.py"]


def test_record_group_refuses_an_unsafe_unit_or_goal(tree):
    with pytest.raises(ValueError):
        at.record_group(str(tree), ".sdlc", "../x", "7", ["tests/test_a.py"])
    with pytest.raises(ValueError):
        at.record_group(str(tree), ".sdlc", "auth", "../7", ["tests/test_a.py"])


def test_affected_evidence_is_never_a_full_green_off_a_feature_base(tmp_path):
    state = _load("state")
    sdlc = tmp_path / ".sdlc"
    (sdlc / "state").mkdir(parents=True)
    ev = state.evidence_path(str(sdlc), "7")
    ev.parent.mkdir(parents=True, exist_ok=True)
    ev.write_text(json.dumps({"exit": 0, "scope": "affected", "at": 9e18}))
    for base in ("main", None, "release/1"):
        refusal = state.done_refusal(str(sdlc), "7", base=base)
        assert refusal and "affected" in refusal, (base, refusal)
    ev.write_text(json.dumps({"exit": 0, "scope": "affected", "at": 9e18}))
    refusal = state.done_refusal(str(sdlc), "7", base="feature/auth")
    assert not refusal or "affected" not in refusal


def test_landing_never_reads_the_affected_setting():
    land = _load("feature_land")
    env = type("E", (), {"config": CONFIG})()
    assert land._verify_command(env) == "pytest"


# ---- end to end through loop.verify_goal -----------------------------------------------------------------------

def _loop():
    spec = importlib.util.spec_from_file_location("loop_t2321", SCRIPTS / "loop.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _repo(tmp_path, affected=True, base="feature/auth", marker="full-ran"):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "config", "--local", "sigma.allowRepositoryShellCommands", "true"],
                   check=True)
    sdlc = tmp_path / ".sdlc"
    (sdlc / "goals").mkdir(parents=True)
    (sdlc / "state").mkdir()
    (sdlc / "state" / "STATE.md").write_text("iteration: 0\nrun_iteration: 0\nlast_run: none\n")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_a.py").write_text("x = 1\n")
    config = {"verify": {"command": "echo %s > ran.txt" % marker, "affected": {"enabled": False}}}
    if affected is None:
        del config["verify"]["affected"]
    if affected:
        config["verify"]["affected"] = {"enabled": True, "command": "echo only {files} > ran.txt"}
    (sdlc / "config.json").write_text(json.dumps(config))
    plan = tmp_path / "plan.md"
    plan.write_text("## Test map\n- AC-1: tests/test_a.py::t\n")
    subprocess.run(["git", "-C", str(tmp_path), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "i"],
                   check=True)
    subprocess.run(["git", "-C", str(tmp_path), "update-ref", "refs/remotes/origin/" + base, "HEAD"], check=True)
    return str(sdlc), plan


def _arm(monkeypatch, lp, tmp_path, plan, base="feature/auth"):
    monkeypatch.setattr(lp.work, "ensure_fresh", lambda *a, **k: None)
    monkeypatch.setattr(lp.work, "verification_plan", lambda *a, **k: plan)
    monkeypatch.setattr(lp.work, "_record", lambda *a, **k: {"base": base, "remote": "origin"})
    monkeypatch.setattr(lp, "_verified_tree", lambda *a, **k: (str(tmp_path), "abc", False))
    monkeypatch.setattr(lp, "_flake_verdict", lambda *a, **k: {"verdict": "ok", "runs": [], "ms": 0})
    monkeypatch.setattr(lp, "_resource_verify_on", lambda config: False)


def test_verify_runs_the_affected_group_on_a_feature_base_and_records_scope(monkeypatch, tmp_path, capsys):
    lp = _loop()
    sdlc, plan = _repo(tmp_path)
    _arm(monkeypatch, lp, tmp_path, plan)
    assert lp.verify_goal(sdlc, "42") == 0
    assert (tmp_path / "ran.txt").read_text().strip() == "only tests/test_a.py"
    err = capsys.readouterr().err
    assert "affected-only, selected 1 file(s)" in err and "Not a full green" in err
    ev = json.loads(lp.state.evidence_path(sdlc, "42").read_text())
    assert ev["scope"] == "affected" and ev["affected"]["selected"] == ["tests/test_a.py"]
    assert (tmp_path / ".sdlc" / "affected" / "auth" / "42.txt").read_text() == "tests/test_a.py\n"
    assert lp.state.done_refusal(sdlc, "42", base="main")            # never a full green off a feature base


def test_verify_is_exactly_as_before_when_the_setting_is_off(monkeypatch, tmp_path, capsys):
    lp = _loop()
    sdlc, plan = _repo(tmp_path, affected=False)
    _arm(monkeypatch, lp, tmp_path, plan)
    assert lp.verify_goal(sdlc, "42") == 0
    assert (tmp_path / "ran.txt").read_text().strip() == "full-ran"
    assert "affected-tests" not in capsys.readouterr().err
    ev = json.loads(lp.state.evidence_path(sdlc, "42").read_text())
    assert ev["scope"] == "full" and ev["affected"] is None
    assert not (tmp_path / ".sdlc" / "affected").exists()


def test_verify_stays_a_full_run_off_a_feature_base_and_says_why(monkeypatch, tmp_path, capsys):
    lp = _loop()
    sdlc, plan = _repo(tmp_path, base="main")
    _arm(monkeypatch, lp, tmp_path, plan, base="main")
    assert lp.verify_goal(sdlc, "42") == 0
    assert (tmp_path / "ran.txt").read_text().strip() == "full-ran"
    assert "full suite (verify evidence off a feature base must be a full green" in capsys.readouterr().err
    assert json.loads(lp.state.evidence_path(sdlc, "42").read_text())["scope"] == "full"


def test_a_goal_with_its_own_verify_command_runs_everything(tmp_path):
    lp = _loop()
    sdlc, plan = _repo(tmp_path)
    config = json.loads((pathlib.Path(sdlc) / "config.json").read_text())
    own = lp._affected_selection(config, ["echo goal-own"], plan, str(tmp_path), sdlc, {"base": "feature/auth"},
                                 "origin/feature/auth", "git-local")
    assert own["full"] is True and "own verify command" in own["reason"]
    ok = lp._affected_selection(config, ["echo full-ran > ran.txt"], plan, str(tmp_path), sdlc,
                                {"base": "feature/auth"}, "origin/feature/auth", "git-local")
    assert ok["full"] is False


def test_the_resource_guarded_path_runs_the_selected_command_too(monkeypatch, tmp_path):
    lp = _loop()
    sdlc, plan = _repo(tmp_path)
    _arm(monkeypatch, lp, tmp_path, plan)
    monkeypatch.setattr(lp, "_resource_verify_on", lambda config: True)
    seen = []
    real = lp._load

    class Guard:
        resolve_mode = staticmethod(lambda config: "auto")

        @staticmethod
        def run(kind, commands, *a, **k):
            seen.append(list(commands))
            return type("G", (), {"hold": None, "outputs": ["ok"], "returncode": 0})()

    monkeypatch.setattr(lp, "_load", lambda name: Guard if name == "resource_guard" else real(name))
    assert lp.verify_goal(sdlc, "42") == 0
    assert seen == [["echo only tests/test_a.py > ran.txt"]]


def test_an_affected_run_skips_the_known_flake_exception(monkeypatch, tmp_path):
    lp = _loop()
    sdlc, plan = _repo(tmp_path)
    _arm(monkeypatch, lp, tmp_path, plan)
    called = []
    monkeypatch.setattr(lp, "_known_flakes_verdict", lambda *a, **k: called.append(1))
    assert lp.verify_goal(sdlc, "42") == 0
    assert called == []


@pytest.mark.parametrize("base, own, said", [("feature/auth", False, True), ("main", False, False),
                                             ("feature/auth", True, True), ("main", True, False)])
def test_default_verify_that_cannot_narrow_runs_the_full_command(monkeypatch, tmp_path, capsys, base, own, said):
    lp = _loop()
    sdlc, plan = _repo(tmp_path, affected=None, base=base)
    _arm(monkeypatch, lp, tmp_path, plan, base=base)
    if own:
        monkeypatch.setattr(lp.state, "declared_verify_commands", lambda *a, **k: ["echo own > ran.txt"])
        monkeypatch.setattr(lp.shell_policy, "verify_decision",
                            lambda *a, **k: type("D", (), {"source": "git-local"})())
    assert lp.verify_goal(sdlc, "42") == 0
    assert (tmp_path / "ran.txt").read_text().strip() == ("own" if own else "full-ran")
    assert ("affected-tests: full suite" in capsys.readouterr().err) is said


def test_the_shipped_template_leaves_it_on():
    text = (ROOT / "skills/sigma-init/templates/config.json.tmpl").read_text()
    assert json.loads(text)["verify"]["affected"] == {"enabled": True}
