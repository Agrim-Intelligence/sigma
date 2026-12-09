"""#2043: a test that runs the SessionStart hook must give it a closed stdin (`stdin=DEVNULL` or `input=`).

The hook reads stdin with a 2 s bound, so a call that inherits an open pipe pays ~2 s each (measured on
tests/test_upkeep_session_1224.py: 17.75 s -> 4.37 s with `-s` and an open stdin pipe). pytest's own fd capture hides
it by pointing fd 0 at /dev/null, so it shows only under `-s` or a harness that leaves a pipe open. This is a static
sweep of tests/*.py: it sees a direct `subprocess.run/Popen/...` whose source text names the hook; it cannot see a hook
launched through a wrapper that builds its argv elsewhere.
"""
import ast
import pathlib

TESTS = pathlib.Path(__file__).resolve().parent
CALLS = {"run", "Popen", "check_output", "check_call", "call"}


def offenders(src, name="<src>"):
    tree = ast.parse(src)
    names_hook = "session_start.sh" in src
    out = []
    for n in ast.walk(tree):
        if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in CALLS
                and not ({"input", "stdin"} & {k.arg for k in n.keywords})):
            seg = ast.get_source_segment(src, n) or ""
            if "session_start" in seg or (names_hook and "HOOK" in seg):
                out.append("%s:%d" % (name, n.lineno))
    return out


def test_no_test_runs_the_session_start_hook_on_an_inherited_stdin():
    found = []
    for f in sorted(TESTS.glob("*.py")):
        if f.name == pathlib.Path(__file__).name:
            continue
        text = f.read_text(encoding="utf-8")
        if "session_start" in text:
            found += offenders(text, f.name)
    assert not found, "run the hook with stdin=subprocess.DEVNULL (#2043): " + ", ".join(found)


def test_control_the_sweep_flags_a_planted_call_and_accepts_both_fixes():
    bad = 'import subprocess\nHOOK = "hooks/session_start.sh"\nsubprocess.run(["bash", str(HOOK)], capture_output=True)\n'
    assert offenders(bad) == ["<src>:3"]
    assert offenders(bad.replace("capture_output=True", "stdin=subprocess.DEVNULL")) == []
    assert offenders(bad.replace("capture_output=True", 'input="{}"')) == []
    assert offenders(bad.replace("subprocess.run", "subprocess.Popen")) == ["<src>:3"]
