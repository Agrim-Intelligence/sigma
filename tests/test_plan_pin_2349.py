"""#2349: a `## Tests` bullet may be marked ``pin: <reason>``: a regression pin that is already green on the base and
so owes no red. The marker is visible (reason required, printed by `loop.py red` and the classification line), never
silent, and it cannot weaken the gate for new behaviour: a plan of pins only is refused, a pin cannot anchor the
"existing tests owe no red" relaxation, and a pinned node that FAILS at the red run is refused as no pin at all.
The refusal line also names plan selectors, not the long parametrize ids pytest collected.

Controls (each seen red): drop the reason requirement; drop the all-pins refusal; let a pin anchor the relaxation;
drop the pin-must-pass check at red; print collected ids instead of plan selectors.
"""
import importlib.util
import os
import pathlib
import subprocess
import sys

S = pathlib.Path(__file__).resolve().parents[1] / "skills/sigma-loop/scripts"


def mod(name):
    spec = importlib.util.spec_from_file_location(name, S / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


rg, witness = mod("red_green"), mod("witness")

NEW, PIN = "tests/test_p.py::test_new", "tests/test_p.py::test_pin"


def plan_at(tmp_path, *bullets):
    sdlc = tmp_path / ".sdlc"
    (sdlc / "plans").mkdir(parents=True, exist_ok=True)
    plan = sdlc / "plans" / "9.md"
    plan.write_text("# plan\n\n## Tests\n" + "".join(f"- {b}\n" for b in bullets))
    return sdlc, plan


def test_pin_bullet_is_a_selector_with_a_recorded_reason(tmp_path):
    _, plan = plan_at(tmp_path, f"`{NEW}`", f"`{PIN}` pin: green on base, locks the literal form")
    assert rg.selectors(plan) == [NEW, PIN]
    assert rg.pins(plan) == {PIN: "green on base, locks the literal form"}


def test_pin_without_a_reason_is_refused(tmp_path):
    for bad in (f"`{PIN}` pin:", f"`{PIN}` pin:   ", f"`{PIN}` pin"):
        _, plan = plan_at(tmp_path, f"`{NEW}`", bad)
        assert rg.tests_section_error(plan), bad


def test_a_file_pin_over_an_unpinned_bullet_is_refused(tmp_path):
    """Review of #2357: `tests/test_p.py pin:` would have exempted the unpinned `test_new` bullet from its red."""
    _, plan = plan_at(tmp_path, f"`{NEW}`", "`tests/test_p.py` pin: existing tests")
    assert "covers another" in rg.tests_section_error(plan)
    _, ok = plan_at(tmp_path / "ok", f"`{NEW}`", f"`{PIN}` pin: green on base")
    assert rg.tests_section_error(ok) == ""


def test_a_plan_of_pins_only_is_refused(tmp_path):
    _, plan = plan_at(tmp_path, f"`{PIN}` pin: green on base")
    assert "pin" in rg.tests_section_error(plan)


def test_required_red_exempts_only_the_pin():
    items = [NEW, PIN]
    assert rg.required_red(items, None, None, pins=[PIN]) == ([NEW], [])
    assert rg.required_red(items, None, None) == (items, [])


def test_a_pin_cannot_anchor_the_existing_tests_relaxation():
    old, judge = "tests/test_old.py::test_a", (lambda n: rg.NEW if n == PIN else rg.OLD)
    assert rg.required_red([old, PIN], {"tests/test_p.py"}, judge, pins=[PIN])[0] == [old]
    # the pin is judged NEW, but it is exempt and must not make `old` a free green: nothing else is new
    assert rg.required_red([old, PIN], {"tests/test_p.py"}, judge, pins=[PIN]) == ([old], [])


def test_classification_line_names_the_pin_and_its_reason():
    line = rg.classification_line([NEW, PIN], None, None, pins={PIN: "green on base"})
    assert "pinned" in line and PIN in line and "green on base" in line


def test_plan_pin_clause_does_not_cover_a_node_of_another_selector(tmp_path):
    other = "tests/test_p.py::test_pin_other"
    assert rg.required_red([NEW, other], None, None, pins=[PIN]) == ([NEW, other], [])


def test_shorten_collapses_cases_to_the_plan_selector():
    nodes = [f"tests/t.py::test_x[{'a' * 60}-{n}]" for n in range(3)]
    assert rg.shorten(nodes, ["tests/t.py::test_x"]) == ["tests/t.py::test_x (3 cases)"]
    assert rg.shorten(nodes[:1], ["tests/t.py::test_x"]) == ["tests/t.py::test_x (1 case)"]
    assert rg.shorten(["tests/t.py::test_y"], ["tests/t.py::test_y"]) == ["tests/t.py::test_y"]
    both = nodes[:1] + ["tests/t.py::test_y"]
    assert rg.shorten(both, ["tests/t.py::test_x", "tests/t.py::test_y"]) == [
        "tests/t.py::test_x (1 case)", "tests/t.py::test_y"]


def test_shorten_names_each_test_a_file_selector_covers():
    """A refusal must say WHICH node is unrecorded: a whole-file selector must not fold distinct tests into
    one `(N cases)` line (only parametrize cases of one test collapse)."""
    nodes = ["tests/t.py::test_a", "tests/t.py::test_b"]
    assert rg.shorten(nodes, ["tests/t.py"]) == nodes
    cases = [f"tests/t.py::test_b[{n}]" for n in range(2)]
    assert rg.shorten(nodes[:1] + cases, ["tests/t.py"]) == ["tests/t.py::test_a", "tests/t.py::test_b (2 cases)"]


def test_shorten_keeps_an_id_no_selector_covers():
    assert rg.shorten(["a.py::t[x]"], ["b.py"]) == ["a.py::t[x]"]


# ---------------------------------------------------------------- end to end through `loop.py red`

TESTS = (
    "import pytest\n\n"
    "def test_new():\n    assert False\n\n"
    "def test_pin():\n    assert PINNED\n\n"
    "PINNED = True\n\n"
    "@pytest.mark.parametrize('c', ['a' * 70, 'b' * 70])\n"
    "def test_param(c):\n    if c.startswith('b'):\n        raise RuntimeError('not an assertion')\n    assert False\n"
)


def box(tmp_path, *bullets, tests=TESTS):
    root = tmp_path / "repo"
    (root / "tests").mkdir(parents=True)
    (root / "tests/test_p.py").write_text(tests)
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@t"}
    for args in (("init", "-q"), ("config", "--local", "sigma.allowRepositoryShellCommands", "true")):
        subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, env=env)
    sdlc, _ = plan_at(root, *bullets)
    (sdlc / "config.json").write_text('{"verify": {"command": "true"}, "resource": {"mode": "off"}}')
    return root


def red(root):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k != "SIGMA_TRUSTED_VERIFY_SHA256"}
    return subprocess.run([sys.executable, str(S / "loop.py"), "red", ".sdlc", "9"], cwd=root, env=env,
                          capture_output=True, text=True, timeout=300)


def test_red_records_the_new_test_and_prints_the_pin(tmp_path):
    root = box(tmp_path, f"`{NEW}`", f"`{PIN}` pin: green on base, locks the form")
    proc = red(root)
    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    assert "pinned" in proc.stderr and "locks the form" in proc.stderr


def test_a_pin_that_fails_at_red_is_refused(tmp_path):
    root = box(tmp_path, f"`{NEW}`", f"`{PIN}` pin: green on base", tests=TESTS.replace("PINNED = True", "PINNED = False"))
    proc = red(root)
    assert proc.returncode == 1, (proc.stdout, proc.stderr)
    assert "pin" in proc.stderr and PIN in proc.stderr and "did not pass" in proc.stderr


def test_partial_refusal_names_the_plan_selector_not_the_parametrize_id(tmp_path):
    root = box(tmp_path, "`tests/test_p.py::test_param`")
    proc = red(root)
    assert proc.returncode == 1, (proc.stdout, proc.stderr)
    assert "PARTIAL" in proc.stderr
    assert "a" * 70 not in proc.stderr and "tests/test_p.py::test_param" in proc.stderr
