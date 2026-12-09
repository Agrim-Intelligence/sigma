"""#2399: affected-only selection consults the recorded test-to-file map and fails closed.

Controls (each seen red): drop the dependents lookup; drop the changed-test clause; ignore the no-dependents refusal;
ignore the age limit; treat an unreadable map as no map; treat a configured-but-missing map as no map; stop
reporting the map count in `describe()`.
"""
import datetime
import importlib.util
import json
import pathlib

import pytest

S = pathlib.Path(__file__).resolve().parents[1] / "skills/sigma-loop/scripts"
spec = importlib.util.spec_from_file_location("affected_tests_t2399", S / "affected_tests.py")
at = importlib.util.module_from_spec(spec)
spec.loader.exec_module(at)

CONFIG = {"verify": {"command": "pytest", "affected": {"enabled": True, "command": "pytest {files}"}}}
PLAN = "## Test map\n- AC-1: `tests/test_a.py::test_x`\n"
NIGHTLY = ["skills/sigma-loop/scripts/red_green.py", "skills/sigma-loop/scripts/sources.py", "CHANGELOG.md"]
TESTS = ["tests/test_a.py", "tests/test_test_first_gate.py", "tests/test_red_green_regression.py",
         "tests/test_reconcile.py", "tests/test_skill_structure.py", "tests/test_other.py"]
MAP = {
    "tests/test_test_first_gate.py": ["skills/sigma-loop/scripts/red_green.py"],
    "tests/test_red_green_regression.py": ["skills/sigma-loop/scripts/red_green.py"],
    "tests/test_reconcile.py": ["skills/sigma-loop/scripts/sources.py"],
    "tests/test_skill_structure.py": ["CHANGELOG.md", "skills/sigma-loop/scripts/sources.py"],
    "tests/test_other.py": ["skills/sigma-loop/scripts/other.py"],
}


@pytest.fixture
def tree(tmp_path):
    for name in TESTS:
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text("def test_x():\n    pass\n")
    (tmp_path / "tools").mkdir()
    return tmp_path


def write_map(tree, files=MAP, days=0, name="tools/test_deps.json"):
    when = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days)
    (tree / name).write_text(json.dumps({"version": 1, "commit": "x", "generated": when.strftime("%Y-%m-%dT%H:%M:%SZ"),
                                         "files": files}))


def pick(tree, changed, config=CONFIG):
    return at.select(config, PLAN, str(tree), ".sdlc", "feature/auth", changed, "git-local")


def test_the_8_dec_nightly_case_selects_all_four(tree):
    write_map(tree)
    got = pick(tree, NIGHTLY)
    assert got["full"] is False
    assert got["files"] == sorted(["tests/test_a.py", "tests/test_test_first_gate.py",
                                   "tests/test_red_green_regression.py", "tests/test_reconcile.py",
                                   "tests/test_skill_structure.py"])
    assert got["from_map"] == 4
    assert "tests/test_other.py" not in got["files"]


def test_a_changed_test_file_selects_itself(tree):
    write_map(tree)
    got = pick(tree, ["tests/test_other.py"])
    assert got["full"] is False and "tests/test_other.py" in got["files"] and got["from_map"] == 1


def test_a_deleted_changed_test_is_skipped(tree):
    write_map(tree)
    got = pick(tree, ["tests/test_gone.py"])
    assert got["full"] is False and got["omitted"] == 0 and "tests/test_gone.py" not in got["files"]


def test_unrelated_non_production_change_is_ignored(tree):
    write_map(tree)
    got = pick(tree, ["docs/notes.md"])
    assert got["full"] is False and got["files"] == ["tests/test_a.py"] and got["from_map"] == 0


@pytest.mark.parametrize("path", ["skills/new/thing.py", "hooks/new.sh", "tools/new.py"])
def test_production_file_without_dependents_is_a_full_run(tree, path):
    write_map(tree)
    got = pick(tree, [path])
    assert got["full"] is True and got["reason"] == "no recorded dependents for " + path


def test_a_known_target_outside_production_roots_with_a_dependent_selects(tree):
    write_map(tree)
    assert pick(tree, ["CHANGELOG.md"])["files"] == ["tests/test_a.py", "tests/test_skill_structure.py"]


def test_a_known_target_selects_its_dependents_and_an_unknown_non_production_path_is_ignored(tree):
    write_map(tree, {**{t: [] for t in TESTS}, "tests/test_other.py": ["docs/x.md"]})   # every test keyed (#2454)
    assert pick(tree, ["docs/x.md"])["files"] == ["tests/test_a.py", "tests/test_other.py"]
    assert pick(tree, ["docs/y.md"])["files"] == ["tests/test_a.py"]


def test_a_stale_map_is_a_full_run(tree):
    write_map(tree, days=8)
    got = pick(tree, NIGHTLY)
    assert got["full"] is True and "days old" in got["reason"] and "map_max_age_days (7)" in got["reason"]


def test_the_age_limit_is_configurable(tree):
    write_map(tree, days=8)
    cfg = {"verify": {"command": "pytest", "affected": {"enabled": True, "command": "pytest {files}",
                                                        "map_max_age_days": 10}}}
    assert pick(tree, NIGHTLY, cfg)["full"] is False


@pytest.mark.parametrize("bad", [0, -1, True, "7"])
def test_a_bad_age_setting_is_a_full_run(tree, bad):
    write_map(tree)
    cfg = {"verify": {"command": "pytest", "affected": {"enabled": True, "command": "pytest {files}",
                                                        "map_max_age_days": bad}}}
    got = pick(tree, NIGHTLY, cfg)
    assert got["full"] is True and "map_max_age_days" in got["reason"]


@pytest.mark.parametrize("text", ["not json", "[]", '{"version": 3, "files": {}, "generated": "2026-01-01T00:00:00Z"}',
                                  '{"version": 1, "files": {"t": "x"}, "generated": "2026-01-01T00:00:00Z"}',
                                  '{"version": 1, "files": {}}'])
def test_an_unreadable_map_is_a_full_run(tree, text):
    (tree / "tools/test_deps.json").write_text(text)
    got = pick(tree, NIGHTLY)
    assert got["full"] is True and "unreadable" in got["reason"]


def test_a_configured_map_that_is_missing_is_a_full_run(tree):
    cfg = {"verify": {"command": "pytest", "affected": {"enabled": True, "command": "pytest {files}",
                                                        "map": "tools/mine.json"}}}
    got = pick(tree, NIGHTLY, cfg)
    assert got["full"] is True and "missing on disk" in got["reason"]


def test_a_configured_map_path_is_used(tree):
    write_map(tree, name="tools/mine.json")
    cfg = {"verify": {"command": "pytest", "affected": {"enabled": True, "command": "pytest {files}",
                                                        "map": "tools/mine.json"}}}
    assert pick(tree, NIGHTLY, cfg)["from_map"] == 4


def test_a_map_path_outside_the_repository_is_a_full_run(tree, tmp_path_factory):
    outside = tmp_path_factory.mktemp("out") / "m.json"
    when = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    outside.write_text(json.dumps({"version": 1, "generated": when, "files": MAP}))
    cfg = {"verify": {"command": "pytest", "affected": {"enabled": True, "command": "pytest {files}",
                                                        "map": str(outside)}}}
    got = pick(tree, NIGHTLY, cfg)
    assert got["full"] is True and "outside the repository" in got["reason"]


def test_a_production_file_whose_only_dependent_was_deleted_is_a_full_run(tree):
    write_map(tree, {"tests/test_gone.py": ["skills/x.py"]})
    got = pick(tree, ["skills/x.py"])
    assert got["full"] is True and got["reason"] == "no recorded dependents for skills/x.py"


def test_a_dot_slash_changed_deleted_test_is_skipped(tree):
    write_map(tree)
    got = pick(tree, ["./tests/test_gone.py"])
    assert got["full"] is False and got["omitted"] == 0


def test_no_map_leaves_selection_unchanged(tree):
    got = pick(tree, NIGHTLY)
    assert got["full"] is False and got["files"] == ["tests/test_a.py"] and got["from_map"] is None
    assert "recorded dependency map" not in at.describe(got, 1.0)


def test_the_map_file_itself_changing_is_not_refused(tree):
    write_map(tree)
    got = pick(tree, ["tools/test_deps.json"])
    assert got["full"] is False and got["files"] == ["tests/test_a.py"]


def test_a_future_dated_map_is_a_full_run(tree):
    write_map(tree, days=-3)
    assert pick(tree, NIGHTLY)["full"] is True


def test_describe_reports_the_map_count(tree):
    write_map(tree)
    line = at.describe(pick(tree, NIGHTLY), 1.0)
    assert "4 from the recorded dependency map" in line and "\n" not in line


def test_a_map_file_is_not_added_to_the_group_record(tree):
    write_map(tree)
    assert pick(tree, NIGHTLY)["mapped"] == ["tests/test_a.py"]
