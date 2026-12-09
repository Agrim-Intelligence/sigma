"""#2454: a test file with no entry in the recorded map fails closed: affected-only selects it on every run.

Two cases, both covered by one rule ("every test file on disk that is no key in the map"):
(a) it ran when the map was recorded but got no entry (or was dropped as empty); (b) it was added after the map.
Controls (each seen red): drop the unmapped clause entirely; drop the `not a key` test (select every test file);
ignore directory keys; drop the `exists` clause (a deleted tracked file is listed as omitted/selected); drop the
no-map guard (a repo with no map starts selecting everything); stop reporting the count in `describe()`.
"""
import datetime
import importlib.util
import json
import pathlib
import subprocess

import pytest

S = pathlib.Path(__file__).resolve().parents[1] / "skills/sigma-loop/scripts"
spec = importlib.util.spec_from_file_location("affected_tests_t2454", S / "affected_tests.py")
at = importlib.util.module_from_spec(spec)
spec.loader.exec_module(at)

CONFIG = {"verify": {"command": "pytest", "affected": {"enabled": True, "command": "pytest {files}"}}}
PLAN = "## Test map\n- AC-1: `tests/test_a.py::test_x`\n"
TESTS = ["tests/test_a.py", "tests/test_mapped.py", "tests/test_unrelated.py", "tests/test_noentry.py",
         "tests/e2e/test_deep_noentry.py"]
MAP = {"tests/test_a.py": ["skills/x.py"], "tests/test_mapped.py": ["skills/x.py"],
       "tests/test_unrelated.py": ["skills/other.py"]}


def git(cwd, *argv):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *argv], cwd=cwd, check=True,
                   capture_output=True)


def _write_tests(root):
    for name in TESTS:
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text("def test_x():\n    pass\n")
    (root / "tools").mkdir(exist_ok=True)


@pytest.fixture
def tree(tmp_path):
    git(tmp_path, "init", "-q")
    _write_tests(tmp_path)
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "c")
    return tmp_path


def write_map(tree, files=MAP, dirs=None):
    body = {"version": 2, "commit": "x", "files": files, "dirs": dirs or {},
            "generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    (tree / "tools/test_deps.json").write_text(json.dumps(body))


def pick(tree, changed=("docs/n.md",)):
    return at.select(CONFIG, PLAN, str(tree), ".sdlc", "feature/auth", list(changed), "git-local")


def test_a_tracked_test_with_no_map_entry_is_selected_though_nothing_it_reads_changed(tree):          # (a)
    write_map(tree)
    got = pick(tree)
    assert got["full"] is False
    assert "tests/test_noentry.py" in got["files"] and "tests/e2e/test_deep_noentry.py" in got["files"]
    assert got["unmapped"] == 2


def test_a_test_added_after_the_map_was_recorded_is_selected(tree):                                      # (b)
    write_map(tree)
    (tree / "tests/test_late.py").write_text("def test_x():\n    pass\n")
    git(tree, "add", "tests/test_late.py")
    assert "tests/test_late.py" in pick(tree)["files"]


def test_a_mapped_test_file_is_not_added(tree):
    write_map(tree)
    got = pick(tree)
    assert "tests/test_mapped.py" not in got["files"] and "tests/test_unrelated.py" not in got["files"]
    assert got["files"] == ["tests/e2e/test_deep_noentry.py", "tests/test_a.py", "tests/test_noentry.py"]


def test_a_test_with_only_a_directory_key_has_an_entry_and_is_not_added(tree):
    write_map(tree, dirs={"tests/test_noentry.py": ["elsewhere/"]})
    got = pick(tree)
    assert "tests/test_noentry.py" not in got["files"] and got["unmapped"] == 1


def test_a_test_with_an_empty_entry_is_recorded_and_not_added(tree):
    write_map(tree, files={**MAP, "tests/test_noentry.py": []})
    assert "tests/test_noentry.py" not in pick(tree)["files"]


def test_a_tracked_test_deleted_in_the_worktree_is_skipped_not_omitted(tree):
    write_map(tree)
    (tree / "tests/test_noentry.py").unlink()
    got = pick(tree)
    assert "tests/test_noentry.py" not in got["files"] and got["omitted"] == 0 and got["unmapped"] == 1


def test_without_a_map_the_selection_is_exactly_as_before(tree):
    got = pick(tree)
    assert got["files"] == ["tests/test_a.py"] and got["unmapped"] is None


def test_a_non_test_name_under_tests_is_not_selected(tree):
    write_map(tree)
    (tree / "tests/helper.py").write_text("x = 1\n")
    (tree / "tests/test_data.txt").write_text("x")
    git(tree, "add", "-A")
    assert not {"tests/helper.py", "tests/test_data.txt"} & set(pick(tree)["files"])


def test_a_tree_that_is_not_a_repository_still_finds_them_on_disk(tmp_path):
    _write_tests(tmp_path)
    write_map(tmp_path)
    assert "tests/test_noentry.py" in pick(tmp_path)["files"]


def test_describe_reports_the_count(tree):
    write_map(tree)
    line = at.describe(pick(tree), 1.0)
    assert "2 with no entry in the map" in line and "\n" not in line
