"""#2390: the three affected-only list readers (plan `## Test map`, group files, `always.txt`) share one path check.

A listed path is selected only when it resolves inside the repository root AND is a regular file. Anything else is
`omitted` (group, always) or, for the Test map, keeps that reader's existing full-suite fallback. A missing file listed
twice counts once. Controls (each seen red): drop the containment clause; drop the regular-file clause; stop resolving
symlinks; count a repeated missing entry twice.
"""
import importlib.util
import pathlib

import pytest

S = pathlib.Path(__file__).resolve().parents[1] / "skills/sigma-loop/scripts"
spec = importlib.util.spec_from_file_location("affected_tests_t2390", S / "affected_tests.py")
at = importlib.util.module_from_spec(spec)
spec.loader.exec_module(at)

CONFIG = {"verify": {"command": "pytest", "affected": {"enabled": True, "command": "pytest {files}"}}}
BASE = "feature/auth"


@pytest.fixture
def tree(tmp_path):
    repo = tmp_path / "repo"
    (repo / "tests").mkdir(parents=True)
    (repo / "tests" / "test_a.py").write_text("def test_x():\n    pass\n")
    (repo / "tests" / "test_b.py").write_text("def test_x():\n    pass\n")
    (repo / "tests" / "adir").mkdir()
    (repo / ".sdlc" / "affected" / "auth").mkdir(parents=True)
    (tmp_path / "outside.py").write_text("def test_x():\n    pass\n")
    (repo / "tests" / "out_link.py").symlink_to(tmp_path / "outside.py")
    (repo / "tests" / "in_link.py").symlink_to(repo / "tests" / "test_b.py")
    return repo


PLAN = "## Test map\n- AC-1: tests/test_a.py::test_x\n"


def _plan(entry):
    return "## Test map\n- AC-1: %s\n" % entry


def _group(tree, text):
    (tree / ".sdlc" / "affected" / "auth" / "g.txt").write_text(text)


def _always(tree, text):
    (tree / ".sdlc" / "affected" / "always.txt").write_text(text)


def _pick(tree, plan=PLAN):
    return at.select(CONFIG, plan, str(tree), ".sdlc", BASE, ["tests/test_a.py"], "git-local")


def _escapes(tree):
    return ["tests/../../outside.py", str(tree.parent / "outside.py"), "tests/out_link.py", "tests/adir"]


@pytest.mark.parametrize("write", [_group, _always])
def test_list_readers_omit_every_escape_and_non_file(tree, write):
    write(tree, "".join(e + "\n" for e in _escapes(tree)))
    got = _pick(tree)
    assert got["files"] == ["tests/test_a.py"] and got["omitted"] == 4 and got["full"] is False


@pytest.mark.parametrize("write,key", [(_group, "group"), (_always, "always")])
def test_list_readers_keep_a_symlink_that_stays_inside(tree, write, key):
    write(tree, "tests/in_link.py\n")
    got = _pick(tree)
    assert "tests/in_link.py" in got["files"] and got[key] == 1 and got["omitted"] == 0


@pytest.mark.parametrize("write", [_group, _always])
def test_a_duplicate_missing_entry_counts_once(tree, write):
    write(tree, "tests/gone.py\ntests/gone.py\n")
    assert _pick(tree)["omitted"] == 1


def test_a_missing_entry_in_group_and_always_counts_once(tree):
    _group(tree, "tests/gone.py\n")
    _always(tree, "tests/gone.py\n")
    assert _pick(tree)["omitted"] == 1


@pytest.mark.parametrize("entry", ["tests/../../outside.py", "tests/out_link.py", "tests/adir"])
@pytest.mark.parametrize("missing_ok", [False, True])
def test_the_test_map_refuses_an_escape_or_non_file_with_its_existing_fallback(tree, entry, missing_ok):
    got = at.select(CONFIG, _plan(entry), str(tree), ".sdlc", BASE, ["tests/test_a.py"], "git-local", missing_ok)
    assert got["full"] is True and "tests/test_a.py" not in got["files"] and got["files"] == []


def test_the_test_map_absolute_path_is_refused(tree):
    got = at.select(CONFIG, _plan(str(tree.parent / "outside.py")), str(tree), ".sdlc", BASE, [], "git-local")
    assert got["full"] is True and got["files"] == []


def test_the_test_map_accepts_an_inside_symlink(tree):
    got = _pick(tree, _plan("tests/in_link.py::test_x"))
    assert got["full"] is False and got["files"] == ["tests/in_link.py"]


def test_the_test_map_missing_ok_still_skips_a_planned_new_test(tree):
    got = at.select(CONFIG, _plan("tests/test_a.py::test_x, tests/test_new.py::test_y"), str(tree), ".sdlc", BASE,
                    ["tests/test_a.py"], "git-local", True)
    assert got["full"] is False and got["files"] == ["tests/test_a.py"]


def test_check_reports_the_reason(tree):
    assert at.listed_problem(tree, "tests/test_a.py") is None
    assert "outside" in at.listed_problem(tree, "tests/../../outside.py")
    assert "outside" in at.listed_problem(tree, "tests/out_link.py")
    assert "missing" in at.listed_problem(tree, "tests/gone.py")
    assert "regular file" in at.listed_problem(tree, "tests/adir")
