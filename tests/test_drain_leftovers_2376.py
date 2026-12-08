"""#2376: a `## Tests` selector listed both plain and as `pin:` is refused, naming it (the pin used to win silently).

Controls (each seen red): drop the refusal; refuse only when the plain bullet comes first.
"""
import importlib.util
import pathlib

S = pathlib.Path(__file__).resolve().parents[1] / "skills/sigma-loop/scripts"
spec = importlib.util.spec_from_file_location("red_green", S / "red_green.py")
rg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rg)

NEW, SAME = "tests/test_p.py::test_new", "tests/test_p.py::test_same"


def plan_at(tmp_path, *bullets):
    plan = tmp_path / "9.md"
    plan.write_text("# plan\n\n## Tests\n" + "".join(f"- {b}\n" for b in bullets))
    return plan


def test_plain_and_pin_of_one_selector_is_refused_in_either_order(tmp_path):
    for order in ((f"`{SAME}`", f"`{SAME}` pin: green on base"), (f"`{SAME}` pin: green on base", f"`{SAME}`")):
        plan = plan_at(tmp_path, f"`{NEW}`", *order)
        error = rg.tests_section_error(plan)
        assert SAME in error and "plain and as a pin" in error, error


def test_the_same_selector_pinned_twice_or_plain_twice_is_still_accepted(tmp_path):
    for twice in (f"`{SAME}` pin: green on base", f"`{SAME}`"):
        plan = plan_at(tmp_path, f"`{NEW}`", twice, twice)
        assert rg.tests_section_error(plan) == ""


# ---------------------------------------------------------------- #2380: pytest-of-<user> in a temp path

def _ap():
    spec = importlib.util.spec_from_file_location("artifact_paths", S / "artifact_paths.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_a_pytest_of_user_directory_loses_the_login():
    """Controls (each seen red): drop the clause from `_LEAK_RE`; drop its replacement branch in `_replacement`."""
    ap = _ap()
    for text, want in (
            ("see /tmp/pytest-of-alice/pytest-3/t0/x.py:12 failed", "see /tmp/pytest-of-[user]/pytest-3/t0/x.py:12 failed"),
            ("basetemp=/var/tmp/pytest-of-alice", "basetemp=/var/tmp/pytest-of-[user]"),
            ("pytest-of-bob\n", "pytest-of-[user]\n"),
            ("'pytest-of-carol/pytest-0'", "'pytest-of-[user]/pytest-0'")):
        out, count = ap.scrub_text(text)
        assert (out, count) == (want, 1), (text, out, count)
        assert ap.find_leaks(text) and not ap.find_leaks(out)
        assert ap.scrub_text(out) == (out, 0)                        # idempotent: the placeholder is no leak


def test_ordinary_text_that_only_mentions_the_pattern_is_left_alone():
    ap = _ap()
    for text in ("the pytest-of-<user> directory", "my-pytest-of-x", "pytest-of-", "pytest-ofx"):
        assert ap.scrub_text(text) == (text, 0), text


def test_a_home_path_around_it_is_still_one_leak_and_jsonl_is_scrubbed():
    ap = _ap()
    home = "/" + "home" + "/alice/proj/pytest-of-alice/x"
    assert ap.scrub_text(home) == ("[path]", 1)
    out, count = ap.scrub_jsonl('{"cmd": "ls /tmp/pytest-of-alice/pytest-1"}')
    assert count == 1 and "alice" not in out, out
