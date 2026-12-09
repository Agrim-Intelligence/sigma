"""#2446: a `## Test map` value may be backticked or bare; check-tests and affected-only read it with one parser.

Each assertion compares the backticked form with the bare one, so a reader that strips on one side only is red.
This file never prints."""
import importlib.util
import pathlib

SCRIPTS = pathlib.Path(__file__).resolve().parent.parent / "skills" / "sigma-loop" / "scripts"


def _load(name):
    spec = importlib.util.spec_from_file_location(name + "_t2446", SCRIPTS / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


reuse = _load("reuse")
at = _load("affected_tests")
COVERED = lambda test, exact_only=False: test in {"tests/test_a.py::test_x", "tests/test_b.py::test_y"}  # noqa: E731


def _errors(value):
    return reuse._value_errors("AC-1", value, COVERED, reuse._load("review_tests"))


def test_a_bare_value_is_covered():
    assert _errors("tests/test_a.py::test_x, tests/test_b.py::test_y") == []


def test_a_backticked_value_is_covered():
    assert _errors("`tests/test_a.py::test_x`") == []


def test_a_backticked_list_is_covered_part_by_part():
    assert _errors("`tests/test_a.py::test_x`, `tests/test_b.py::test_y`") == []


def test_an_uncovered_backticked_part_is_named_without_its_backticks():
    assert _errors("`tests/test_a.py::test_x`, `tests/test_c.py::test_z`") == [
        "AC-1: tests/test_c.py::test_z is not covered by a ## Tests entry"]


def test_map_part_removes_one_wrapping_pair_only():
    assert reuse.map_part("  `a.py::t`  ") == "a.py::t"
    assert reuse.map_part("a.py::t") == "a.py::t"
    assert reuse.map_part("`a`, `b`") == "`a`, `b`"       # two spans are not one wrapped name
    assert reuse.map_parts("`a.py`, b.py") == ["a.py", "b.py"]


def test_affected_only_selects_the_same_files_for_both_forms(tmp_path):
    (tmp_path / "tests").mkdir()
    for name in ("test_a.py", "test_b.py"):
        (tmp_path / "tests" / name).write_text("def test_x():\n    pass\n")
    bare = "## Test map\n- AC-1: tests/test_a.py::test_x, tests/test_b.py\n"
    ticked = "## Test map\n- AC-1: `tests/test_a.py::test_x`, `tests/test_b.py`\n"
    plans = []
    for text in (bare, ticked):
        plans.append(at._map_files(text, str(tmp_path)))
    assert plans[0] == plans[1] == ({"tests/test_a.py", "tests/test_b.py"}, None)


def test_a_backticked_runner_name_holding_a_comma_matches_whole():
    whole = "jest: web/a.test.js > suite > adds a, b"
    covered = lambda test, exact_only=False: test == whole  # noqa: E731
    for value in (whole, "`%s`" % whole):
        assert reuse._value_errors("AC-1", value, covered, reuse._load("review_tests")) == []


def test_odd_backtick_shapes_are_left_alone_and_named_not_covered():
    for odd in ("``", "` `", "`tests/test_a.py::test_x, tests/test_b.py::test_y`"):
        assert _errors(odd), odd
