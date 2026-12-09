"""#2374: `<sdlc>/affected/always.txt`, an always-run guard set for affected-only selection.

Controls (each seen red): ignore the file; treat a missing file as a full-suite fallback; stop skipping `#`/blank
lines; stop counting the listed-but-missing file in `omitted`; stop reporting the count in `describe()`.
"""
import importlib.util
import pathlib

import pytest

S = pathlib.Path(__file__).resolve().parents[1] / "skills/sigma-loop/scripts"
spec = importlib.util.spec_from_file_location("affected_tests_t2374", S / "affected_tests.py")
at = importlib.util.module_from_spec(spec)
spec.loader.exec_module(at)

CONFIG = {"verify": {"command": "pytest", "affected": {"enabled": True, "command": "pytest {files}"}}}
PLAN = "## Test map\n- AC-1: tests/test_a.py::test_x\n"


@pytest.fixture
def tree(tmp_path):
    (tmp_path / "tests").mkdir()
    for name in ("test_a.py", "test_inv.py", "test_ratchet.py"):
        (tmp_path / "tests" / name).write_text("def test_x():\n    pass\n")
    (tmp_path / ".sdlc" / "affected").mkdir(parents=True)
    return tmp_path


def always(tree, text):
    (tree / ".sdlc" / "affected" / "always.txt").write_text(text)


def pick(tree):
    return at.select(CONFIG, PLAN, str(tree), ".sdlc", "feature/auth", ["tests/test_a.py"], "git-local")


def test_listed_files_join_the_selection(tree):
    always(tree, "tests/test_inv.py\ntests/test_ratchet.py\n")
    got = pick(tree)
    assert got["files"] == ["tests/test_a.py", "tests/test_inv.py", "tests/test_ratchet.py"]
    assert got["always"] == 2 and got["omitted"] == 0 and got["full"] is False
    assert "tests/test_inv.py" in got["command"]


def test_a_missing_listed_file_is_omitted_not_a_full_run(tree):
    always(tree, "tests/test_inv.py\ntests/test_gone.py\n")
    got = pick(tree)
    assert got["full"] is False and got["omitted"] == 1 and got["always"] == 1
    assert "tests/test_gone.py" not in got["files"]


def test_comments_and_blank_lines_are_ignored(tree):
    always(tree, "# guards\n\n   \ntests/test_inv.py  # inventory\n  # tests/test_ratchet.py\n")
    got = pick(tree)
    assert got["files"] == ["tests/test_a.py", "tests/test_inv.py"] and got["omitted"] == 0


def test_a_file_already_selected_is_not_counted_twice(tree):
    always(tree, "tests/test_a.py\ntests/test_inv.py\ntests/test_inv.py\n")
    got = pick(tree)
    assert got["always"] == 1 and got["files"].count("tests/test_a.py") == 1


def test_an_escaping_path_is_omitted(tree):
    always(tree, "../outside.py\n/etc/passwd\n")
    got = pick(tree)
    assert got["files"] == ["tests/test_a.py"] and got["omitted"] == 2


def test_no_file_changes_nothing(tree):
    got = pick(tree)
    assert got["files"] == ["tests/test_a.py"] and got["always"] == 0 and got["omitted"] == 0


def test_describe_says_how_many_came_from_it(tree):
    always(tree, "tests/test_inv.py\ntests/test_gone.py\n")
    line = at.describe(pick(tree), 1.0)
    assert "selected 2 file(s)" in line
    assert "1 from always.txt" in line and "left out 1 listed file(s)" in line


def test_a_full_suite_result_carries_the_key(tree):
    got = at.select(CONFIG, PLAN, str(tree), ".sdlc", "feature/auth", None, "git-local")
    assert got["full"] is True and got["always"] == 0


def test_a_dotdot_or_symlink_escape_and_a_repeated_missing_path_count_once(tree):
    outside = tree.parent / "outside_2374.py"
    outside.write_text("def test_x():\n    pass\n")
    (tree / "tests" / "link.py").symlink_to(outside)
    always(tree, "tests/../../outside_2374.py\ntests/link.py\ntests/test_gone.py\ntests/test_gone.py\n")
    got = pick(tree)
    assert got["files"] == ["tests/test_a.py"] and got["omitted"] == 3
