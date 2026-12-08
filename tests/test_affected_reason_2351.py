"""#2351: the reason affected-only gives for running in full names the real cause. `python -m pytest tests/x.py -q`
is a plain pytest run whose trailing path makes pytest run only that path, so it runs in full; the old text said
"not a plain pytest run (flags only)". Controls (each seen red): put the old text back; give every cause the
trailing-path text.
"""
import importlib.util
import pathlib

S = pathlib.Path(__file__).resolve().parents[1] / "skills/sigma-loop/scripts"
spec = importlib.util.spec_from_file_location("affected_tests", S / "affected_tests.py")
at = importlib.util.module_from_spec(spec)
spec.loader.exec_module(at)


def reason(command):
    return at.settings({"verify": {"command": command}})["error"]


def test_trailing_path_is_named_as_the_cause():
    for command in ("python -m pytest tests/x.py -q", "pytest -q tests", "python3 -m pytest tests/x.py::t"):
        text = reason(command)
        assert "not a flag" in text and "runs in full" in text, text
        assert "not a plain pytest run" not in text and "trailing" not in text


def test_each_other_cause_has_its_own_reason():
    assert "not `pytest` or `python -m pytest`" in reason("make test")
    assert "missing its value" in reason("pytest -n")
    assert "not a plugin name or a worker count" in reason("pytest -n tests")
    assert "more than one line" in reason("pytest\n-q")
    assert "not a flag" not in reason("make test")


def test_an_option_value_is_not_called_a_trailing_argument():
    """#2378: in `-k foo` the word `foo` is the value of `-k`; the text must say so and not call it trailing."""
    text = reason("pytest -q -k foo")
    assert "`foo`" in text and "option's value" in text and "-k foo" in text and "trailing" not in text, text


def test_derivation_itself_is_unchanged():
    assert at.derive("python -m pytest -q") == "python -m pytest -q {files}"
    assert at.derive("pytest -n auto -p no:cacheprovider") == "pytest -n auto -p no:cacheprovider {files}"
    assert at.derive("python -m pytest tests/x.py -q") is None
