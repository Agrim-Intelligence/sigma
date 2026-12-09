"""#2456: with `verify.affected.enabled: true` written, a goal based on the trunk is narrowed like a feature-unit goal.

The default is unchanged: with `enabled` not written, a non-feature base gets no selection. The group directory for a
trunk base is `_base-<percent-encoded base>`: a unit name must start with a letter or digit, so no real unit can equal
it, and percent-encoding keeps different bases apart (`a/b` and `a%2Fb` differ). Every fail-closed rule is the same
on both bases (parametrized below). The done gate (`state.done_refusal`) still refuses an affected-only green off a
feature base, so `verify_goal` stays a full run there; only the before run is narrowed.

Controls, each seen red on its own: `applies` ignores `enabled: true` off a feature base; the group key is `unit`
only; the reserved prefix is dropped; percent-encoding is dropped; the verify gate for a non-feature base is dropped.
"""
import importlib.util
import json
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "skills" / "sigma-loop" / "scripts"


def _load(name):
    spec = importlib.util.spec_from_file_location(name + "_t2456", SCRIPTS / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


at = _load("affected_tests")
ON = {"verify": {"command": "pytest", "affected": {"enabled": True, "command": "pytest {files}"}}}
UNWRITTEN = {"verify": {"command": "pytest"}}
PLAN = "## Test map\n- AC-1: tests/test_a.py::t\n"


@pytest.fixture
def tree(tmp_path):
    (tmp_path / "tests").mkdir()
    for n in ("test_a.py", "test_b.py"):
        (tmp_path / "tests" / n).write_text("def test_x():\n    pass\n")
    return tmp_path


def pick(tree, base, config=ON, plan=PLAN, changed=("tests/test_a.py",), trust="git-local"):
    return at.select(config, plan, str(tree), ".sdlc", base, None if changed is None else list(changed), trust)


@pytest.mark.parametrize("base", ["main", "master", "release/1.2"])
def test_a_trunk_base_with_enabled_written_is_narrowed(tree, base):
    got = pick(tree, base)
    assert got["full"] is False, got["reason"]
    assert got["files"] == ["tests/test_a.py"] and got["command"] == "pytest tests/test_a.py"


@pytest.mark.parametrize("base", ["main", None, "feature/auth"])
def test_enabled_not_written_says_nothing_off_a_feature_base_only(tree, base):
    for cfg in (UNWRITTEN, {"verify": {"command": "pytest", "affected": {}}}):
        got = at.applies(cfg, base)
        assert (got is None) == (base != "feature/auth")


def test_the_default_selection_off_a_trunk_base_is_none(tree):
    assert pick(tree, "main", config=UNWRITTEN) is None


def test_a_feature_base_is_unchanged(tree):
    got = pick(tree, "feature/auth")
    assert got["full"] is False and got["files"] == ["tests/test_a.py"]
    at.record_group(str(tree), ".sdlc", "auth", "9", ["tests/test_b.py"])
    assert (tree / ".sdlc/affected/auth/9.txt").is_file()
    assert pick(tree, "feature/auth")["files"] == ["tests/test_a.py", "tests/test_b.py"]


def test_enabled_false_is_off_on_a_trunk_base(tree):
    off = {"verify": {"command": "pytest", "affected": {"enabled": False}}}
    assert pick(tree, "main", config=off) is None


def test_no_base_at_all_is_a_full_run_that_says_so(tree):
    got = pick(tree, None)
    assert got["full"] is True and "no base branch" in got["reason"]


def test_the_trunk_group_joins_the_selection_and_is_not_a_units(tree):
    at.record_group(str(tree), ".sdlc", at.group_key("main"), "9", ["tests/test_b.py"])
    assert pick(tree, "main")["files"] == ["tests/test_a.py", "tests/test_b.py"]
    assert pick(tree, "feature/auth")["files"] == ["tests/test_a.py"]       # a unit's group does not see it


def test_the_trunk_group_cannot_collide_with_a_unit_of_the_same_name(tree):
    key = at.group_key("main")
    assert key not in ("main", "") and at.group_key("feature/main") == "main"
    assert not at._SAFE.fullmatch(key)                     # so no `feature/<name>` can ever produce it
    at.record_group(str(tree), ".sdlc", key, "1", ["tests/test_b.py"])
    assert (tree / ".sdlc/affected" / key / "1.txt").is_file()
    assert not (tree / ".sdlc/affected/main").exists()
    assert pick(tree, "feature/main")["files"] == ["tests/test_a.py"]       # the unit `main` is a different directory
    assert pick(tree, "feature/_base-main")["reason"].startswith("the feature unit name")


def test_different_trunk_bases_get_different_directories():
    keys = {at.group_key(b) for b in ("a/b", "a%2Fb", "a_b", "a-b", "A/b", "release/1", "release_1")}
    assert len(keys) == 7
    assert all("/" not in k and k.startswith("_base-") for k in keys)


def test_record_group_still_refuses_unsafe_names(tree):
    for unit in ("../x", "a/b", "", "_base-../x", "_base-a/b"):
        with pytest.raises(ValueError):
            at.record_group(str(tree), ".sdlc", unit, "1", [])


# every fail-closed rule is identical on both bases
@pytest.mark.parametrize("base", ["feature/auth", "main"])
@pytest.mark.parametrize("kwargs, why", [
    ({"plan": None}, "no plan"),
    ({"plan": "## Other\n"}, "Test map"),
    ({"plan": "## Test map\n- AC-1: UNTESTABLE: docs\n"}, "impact is not declared"),
    ({"plan": "## Test map\n- AC-1: tests/test_missing.py::t\n"}, "missing"),
    ({"changed": ("tests/conftest.py",)}, "shared"),
    ({"changed": None}, "changed paths"),
    ({"trust": "environment"}, "git-local"),
    ({"trust": None}, "git-local"),
])
def test_every_doubt_is_full_on_both_bases(tree, base, kwargs, why):
    got = pick(tree, base, **kwargs)
    assert got["full"] is True and why in got["reason"], got["reason"]


def _map(tree, files, age_days=0):
    import datetime
    stamp = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=age_days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    (tree / "tools").mkdir(exist_ok=True)
    (tree / "tools/test_deps.json").write_text(json.dumps(
        {"version": 2, "commit": "x", "files": files, "dirs": {}, "generated": stamp}))


@pytest.mark.parametrize("base", ["feature/auth", "main"])
def test_map_rules_are_identical_on_both_bases(tree, base):
    (tree / "tests/test_b.py").write_text("def test_x():\n    pass\n")
    _map(tree, {"tests/test_a.py": ["skills/x.py"], "tests/test_b.py": ["skills/y.py"]})
    ok = pick(tree, base, changed=("skills/y.py",))
    assert ok["full"] is False and ok["files"] == ["tests/test_a.py", "tests/test_b.py"]
    unmapped = pick(tree, base, changed=("skills/never_mapped.py",))
    assert unmapped["full"] is True and "no recorded dependents" in unmapped["reason"]
    _map(tree, {"tests/test_a.py": ["skills/x.py"]}, age_days=30)
    assert pick(tree, base)["full"] is True
    (tree / "tools/test_deps.json").write_text("{not json")
    assert pick(tree, base)["full"] is True


def test_the_reason_line_names_the_opt_in(tree):
    msg = at.not_applicable_reason(UNWRITTEN, "main")
    assert "verify.affected.enabled: true" in msg and "main" in msg
    assert "off" in at.not_applicable_reason({"verify": {"affected": {"enabled": False}}}, "main")


# ---- loop wiring: before run narrows, verify stays a full run off a feature base ---------------------------------

def _loop():
    return _load("loop")


def _git_out(argv, cwd):
    return 0, ("tests/test_a.py\n" if "diff" in argv else "")


def test_loop_selection_narrows_the_before_run_on_trunk_but_verify_stays_full(tree):
    lp = _loop()
    plan = tree / "plan.md"
    plan.write_text(PLAN)
    cfg = json.loads(json.dumps(ON))
    wrec = {"base": "main", "remote": "origin"}
    args = (cfg, ["pytest"], str(plan), str(tree), str(tree / ".sdlc"), wrec, "origin/main", "git-local")
    import unittest.mock as m
    with m.patch.object(lp.state, "repository_verify_commands", lambda c: ["pytest"]), \
            m.patch.object(lp, "_git_out", _git_out):
        before = lp._affected_selection(*args)
        final = lp._affected_selection(*args, final=True)
    assert before is not None and before["full"] is False, before["reason"]
    assert final["full"] is True and "full green" in final["reason"]
    with m.patch.object(lp.state, "repository_verify_commands", lambda c: ["pytest"]), \
            m.patch.object(lp, "_git_out", _git_out):
        feat = lp._affected_selection(cfg, ["pytest"], str(plan), str(tree), str(tree / ".sdlc"),
                                      {"base": "feature/auth"}, "origin/feature/auth", "git-local", final=True)
    assert feat["full"] is False
