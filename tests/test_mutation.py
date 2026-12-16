"""Tests for skills/sigma-loop/scripts/mutation.py (issue #1935).

The two judged_when controls are here: the worked example from the issue is seen to FAIL the gate
and its strengthened version to pass it, and the "not measured" path is exercised by deliberately
breaking the tool rather than being asserted.
"""
import importlib.util
import pathlib
import subprocess
import tempfile

S = pathlib.Path(__file__).parent.parent / "skills" / "sigma-loop" / "scripts"


def _m():
    spec = importlib.util.spec_from_file_location("mutation", S / "mutation.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m


def _tool(present=True):
    return (lambda _n: "/usr/bin/mutmut" if present else None)


def _runner(text, code=0):
    return lambda root, argv, timeout: (code, text)


# --- scope dimension 1: which lines the diff changed ------------------------------------------

def test_changed_lines_reads_the_NEW_file_numbering_from_the_hunk_header():
    diff = ("diff --git a/src/x.py b/src/x.py\n"
            "--- a/src/x.py\n+++ b/src/x.py\n"
            "@@ -10,3 +10,4 @@\n"
            " context\n"
            "+added_one\n"
            "+added_two\n"
            " context2\n")
    assert _m().changed_lines(diff) == {"src/x.py": {11, 12}}


def test_a_deleted_line_does_not_advance_the_new_file_counter():
    """A line that no longer exists cannot be mutated, and counting it would shift every later
    line number -- pointing the mutator at the wrong code entirely."""
    diff = ("diff --git a/src/x.py b/src/x.py\n--- a/src/x.py\n+++ b/src/x.py\n"
            "@@ -1,3 +1,2 @@\n context\n-removed\n+added\n")
    assert _m().changed_lines(diff) == {"src/x.py": {2}}


def test_changed_lines_is_empty_for_an_empty_diff():
    assert _m().changed_lines("") == {}


# --- the three states -------------------------------------------------------------------------

def test_a_kill_rate_at_or_above_the_threshold_is_verified():
    m = _m()
    r = m.run("/r", ["src/x.py"], min_kill_rate=0.8,
              run_cmd=_runner("8 killed, 2 survived"), which=_tool(), version="2.5.1")
    assert r["verdict"] == m.VERIFIED and r["kill_rate"] == 0.8


def test_CONTROL_the_issues_own_weak_test_FAILS_the_gate_and_the_strong_one_passes():
    """judged_when 1, using the issue's own worked example.

    `assert is_valid_age(25) == True` leaves `0 <= age <= 1200`, `0 < age <= 120` and `return True`
    all alive -- 1 killed of 4. The four-assertion version kills all four."""
    m = _m()
    weak = m.run("/r", ["src/x.py"], min_kill_rate=0.8,
                 run_cmd=_runner("1 killed, 3 survived"), which=_tool(), version="2.5.1")
    assert weak["verdict"] == m.UNVERIFIED
    assert weak["kill_rate"] == 0.25
    assert "3 mutant(s) survived" in weak["reason"]

    strong = m.run("/r", ["src/x.py"], min_kill_rate=0.8,
                   run_cmd=_runner("4 killed, 0 survived"), which=_tool(), version="2.5.1")
    assert strong["verdict"] == m.VERIFIED and strong["kill_rate"] == 1.0


def test_CONTROL_a_missing_tool_is_absent_never_a_silent_pass():
    """judged_when 2, and the state this machine is actually in today: mutmut is not installed.

    #1935 requires "neither fail-open (silent pass, the exact ABSENT != PASS bug this product
    exists to surface) nor fail-closed (tool outage = org-wide merge freeze)"."""
    m = _m()
    r = m.run("/r", ["src/x.py"], which=_tool(present=False))
    assert r["verdict"] == m.ABSENT
    assert r["verdict"] != m.VERIFIED
    assert "not installed" in r["reason"]
    assert r["kill_rate"] is None, "a fabricated 0.0 would read as 'every mutant survived'"


def test_CONTROL_a_crashing_tool_is_absent_not_a_pass():
    """judged_when 2: the not-measured path exercised by deliberately breaking the tool."""
    m = _m()

    def boom(root, argv, timeout):
        raise OSError("mutmut exploded")

    r = m.run("/r", ["src/x.py"], run_cmd=boom, which=_tool(), version="2.5.1")
    assert r["verdict"] == m.ABSENT and "could not run" in r["reason"] and r["code"] == "crash"


def test_CONTROL_a_timeout_is_absent_not_a_pass_and_not_a_merge_freeze():
    m = _m()

    def slow(root, argv, timeout):
        raise subprocess.TimeoutExpired(cmd="mutmut", timeout=timeout)

    r = m.run("/r", ["src/x.py"], run_cmd=slow, which=_tool(), version="2.5.1")
    assert r["verdict"] == m.ABSENT and "timed out" in r["reason"]
    assert r["code"] == "timeout", "callers branch on the code, not on the wording"


def test_a_run_producing_no_mutants_is_absent_not_a_perfect_score():
    """0 killed of 0 is not a 100% kill rate. Dividing there would manufacture the best possible
    number out of no measurement at all."""
    m = _m()
    r = m.run("/r", ["src/x.py"], run_cmd=_runner("no mutants"), which=_tool(), version="2.5.1")
    assert r["verdict"] == m.ABSENT and r["kill_rate"] is None


def test_nothing_changed_is_absent():
    assert _m().run("/r", [], which=_tool(), version="2.5.1")["verdict"] == _m().ABSENT


# --- double scoping + waivers -----------------------------------------------------------------

def test_the_run_is_scoped_on_BOTH_dimensions_not_just_one():
    """#1935: "Scope BOTH dimensions: mutate only lines changed in the diff, AND run only the tests
    that cover each mutated line". One without the other still takes hours and gets switched off."""
    m = _m(); seen = {}

    def capture(root, argv, timeout):
        seen["argv"] = argv
        return (0, "1 killed, 0 survived")

    m.run("/r", ["src/x.py"], run_cmd=capture, which=_tool(), version="2.5.1")
    assert "--paths-to-mutate" in seen["argv"], "not scoped to the changed paths"
    assert "--use-coverage" in seen["argv"], "not scoped to the covering tests"


def test_a_waiver_without_a_reason_is_refused():
    """The reason IS the artefact -- it is what turns a waiver into provenance rather than a silent
    exemption. A waiver without one is not recorded at all."""
    m = _m()
    class _W:
        calls = []
        @staticmethod
        def record(*a, **k): _W.calls.append((a, k)); return {"ok": True}
    assert m.waive("/s", "42", "mutant-7", "", _W) is None
    assert m.waive("/s", "42", "mutant-7", "   ", _W) is None
    assert _W.calls == []


def test_a_waiver_with_a_reason_is_recorded_as_a_queryable_witness():
    m = _m()
    class _W:
        calls = []
        @staticmethod
        def record(*a, **k): _W.calls.append((a, k)); return {"ok": True}
    m.waive("/s", "42", "mutant-7", "x < 10 -> x <= 9 is equivalent on integers", _W)
    assert len(_W.calls) == 1
    assert "equivalent-mutant waiver" in _W.calls[0][1]["detail"]
    assert "equivalent on integers" in _W.calls[0][1]["detail"]


def test_the_verdict_vocabulary_is_the_shared_one():
    m = _m()
    assert (m.VERIFIED, m.UNVERIFIED, m.ABSENT) == ("verified", "unverified", "absent")


# --- the parser against REAL mutmut output (#360) -----------------------------------------------
#
# The fixtures are the stdout of a real `mutmut run` and `mutmut results`, mutmut 2.5.1 on Python 3.12,
# captured on a one-function project (`def is_valid_age(age): return 0 <= age <= 120`, a test asserting
# is_valid_age(0), is_valid_age(120) and not is_valid_age(-1)). Commands, run in that project:
#   mutmut run --paths-to-mutate age.py --runner "<py> -m pytest -x -q tests/test_age.py"      -> 2.5.1-run.txt
#   mutmut run --simple-output (same arguments)                                                -> 2.5.1-run-simple.txt
#   mutmut results                                                                             -> 2.5.1-results.txt
#   mutmut results, after a run whose test asserted only is_valid_age(25)                      -> 2.5.1-results-ranges.txt
# Real outcome: 4 mutants, 3 killed, 1 survived. mutmut prints the emoji BEFORE its count and redraws
# one progress line with carriage returns, so only the LAST redraw is the answer.

FIX = pathlib.Path(__file__).parent / "fixtures" / "mutmut"


def _fx(name):
    return (FIX / name).read_text(encoding="utf-8")


def test_the_real_default_output_parses_to_the_real_counts():
    assert _m()._parse_results(_fx("2.5.1-run.txt")) == (3, 1)


def test_the_real_simple_output_parses_to_the_real_counts():
    assert _m()._parse_results(_fx("2.5.1-run-simple.txt")) == (3, 1)


def test_the_parser_source_carries_no_mis_encoded_bytes():
    """The old pattern was written with mojibake instead of the emoji, which matched nothing mutmut
    prints. Plain ASCII source, emoji spelled as escapes, cannot be re-corrupted by an editor."""
    import inspect
    m = _m()
    for name in ("_parse_results", "_parse_counts", "parse_survivor_ids"):
        fn = getattr(m, name, None)
        assert fn is not None, name + " is missing"
        assert inspect.getsource(fn).isascii(), name + " carries non-ASCII source"


def test_run_turns_the_real_output_into_a_kill_rate():
    m = _m()
    r = m.run("/r", ["age.py"], min_kill_rate=0.8,
              run_cmd=_runner(_fx("2.5.1-run.txt"), 2), which=_tool(), version="2.5.1")
    assert (r["killed"], r["survived"], r["kill_rate"]) == (3, 1, 0.75)
    assert r["verdict"] == m.UNVERIFIED


def test_survivor_ids_are_read_from_the_real_results_output():
    parse = getattr(_m(), "parse_survivor_ids", None)
    assert parse is not None, "parse_survivor_ids is missing"
    assert parse(_fx("2.5.1-results.txt")) == [4]
    assert parse(_fx("2.5.1-results-ranges.txt")) == [1, 2, 3, 4]


def test_the_argv_names_the_runner_the_tool_and_plain_output():
    m = _m(); seen = {}

    def capture(root, argv, timeout):
        seen["argv"] = argv
        return (0, "KILLED 1  TIMEOUT 0  SUSPICIOUS 0  SURVIVED 0  SKIPPED 0")

    try:
        r = m.run("/r", ["src/x.py"], run_cmd=capture, which=_tool(), version="2.5.1",
                  tool="/v/bin/mutmut", runner="/v/bin/python -m pytest -x -q tests/t.py")
    except TypeError as exc:
        r = None
        why = str(exc)
    assert r is not None, "run() does not accept tool= and runner=: " + (why if r is None else "")
    assert seen["argv"][0] == "/v/bin/mutmut"
    assert seen["argv"][seen["argv"].index("--runner") + 1] == "/v/bin/python -m pytest -x -q tests/t.py"
    assert "--simple-output" in seen["argv"]
    assert r["killed"] == 1


def test_timed_out_suspicious_and_skipped_mutants_are_counted_but_not_in_the_rate():
    m = _m()
    text = "4/9  KILLED 2  TIMEOUT 5  SUSPICIOUS 1  SURVIVED 2  SKIPPED 1"
    r = m.run("/r", ["x.py"], run_cmd=_runner(text), which=_tool(), version="2.5.1")
    assert r["kill_rate"] == 0.5
    assert r.get("counts") == {"killed": 2, "timeout": 5, "suspicious": 1, "survived": 2, "skipped": 1}


def test_a_timeout_kills_the_whole_process_group_not_just_the_direct_child(tmp_path):
    """mutmut spawns the test runner through a shell. Killing only mutmut would leave that runner
    (and a mutated source file) behind, so the overrun kill must reach the whole group."""
    import os, signal, time
    pidfile = tmp_path / "child.pid"
    argv = ["sh", "-c", "sleep 30 & echo $! > %s; wait" % pidfile]
    try:
        began = time.time()
        try:
            _m()._default_run(str(tmp_path), argv, 1)
            raise AssertionError("expected a timeout")
        except subprocess.TimeoutExpired:
            pass
        assert time.time() - began < 10, "the kill waited for the grandchild to finish on its own"
        child = int(pidfile.read_text())
        deadline = time.time() + 5
        alive = True
        while alive and time.time() < deadline:
            try:
                os.kill(child, 0)
                time.sleep(0.1)
            except OSError:
                alive = False
        assert not alive, "the grandchild survived the timeout"
    finally:
        if pidfile.exists():
            try:
                os.kill(int(pidfile.read_text()), signal.SIGKILL)
            except OSError:
                pass


def test_a_truncated_real_tally_is_absent_not_a_guess_from_the_legacy_wording():
    """`4/4  KILLED 3` with no survivor count must not be read as '4 killed': a half tally is nothing."""
    m = _m()
    r = m.run("/r", ["x.py"], run_cmd=_runner("4/4  KILLED 3  TIMEOUT 0"), which=_tool(), version="2.5.1")
    assert r["verdict"] == m.ABSENT and r["kill_rate"] is None
    assert m._parse_results("4/4  KILLED 3") == (0, 0)


def test_an_interrupt_during_the_run_also_kills_the_whole_process_group(tmp_path):
    """Ctrl-C or SIGTERM mid-run must not leave mutmut (and its test runner) mutating the clone."""
    import os, signal, time
    pidfile = tmp_path / "child.pid"
    argv = ["sh", "-c", "sleep 30 & echo $! > %s; wait" % pidfile]

    def interrupt(signum, frame):
        raise KeyboardInterrupt

    old = signal.signal(signal.SIGALRM, interrupt)
    try:
        signal.setitimer(signal.ITIMER_REAL, 1.0)
        try:
            _m()._default_run(str(tmp_path), argv, 60)
            raise AssertionError("expected the interrupt")
        except KeyboardInterrupt:
            pass
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
        child = int(pidfile.read_text())
        deadline = time.time() + 5
        alive = True
        while alive and time.time() < deadline:
            try:
                os.kill(child, 0)
                time.sleep(0.1)
            except OSError:
                alive = False
        assert not alive, "the grandchild survived the interrupt"
    finally:
        signal.signal(signal.SIGALRM, old)
        if pidfile.exists():
            try:
                os.kill(int(pidfile.read_text()), signal.SIGKILL)
            except OSError:
                pass


# --- #2471: mutmut 2.x AND 3.x behind one interface ---------------------------------------------

import sys  # noqa: E402

_V3_PATTERN_SRC = (
    "import os\n"                                   # 1
    "LIMIT = 5\n"                                   # 2  module level: no function owns it
    "def add(a, b):\n"                              # 3
    "    return a + b\n"                            # 4
    "class Calc:\n"                                 # 5
    "    def twice(self, a):\n"                     # 6
    "        def inner(x):\n"                       # 7
    "            return x * 2\n"                    # 8  nested: belongs to Calc.twice
    "        return inner(a)\n"                     # 9
    "def other():\n"                                # 10
    "    return 1\n"                                # 11
)


def _version_probe(table):
    """run_cmd answering each probe argv from `table` ({predicate-on-argv: (code, text)})."""
    def run(cwd, argv, timeout):
        for key, ans in table.items():
            if key(argv):
                return ans
        return (1, "Traceback ...\nFileNotFoundError: Could not figure out where the code to mutate is.")
    return run


def test_version_is_read_from_the_installed_metadata_not_from_a_flag_that_crashes(tmp_path):
    """Measured 2026-12-15: `mutmut --version` crashes on 3.x outside a configured project, and 2.5.1
    has no such option at all. The interpreter that runs the tool is asked for its metadata."""
    m = _m()
    exe = tmp_path / "mutmut"
    exe.write_text("#!/venv/bin/python3\n")
    seen = []

    def run(cwd, argv, timeout):
        seen.append(argv)
        if argv[:2] == ["/venv/bin/python3", "-c"]:
            return (0, "3.10.0\n")
        return (1, "Traceback")

    assert m.detect_version(str(exe), run_cmd=run) == (3, "3.10.0")
    assert seen[0][0] == "/venv/bin/python3", "the metadata probe must come first"


def test_version_falls_back_to_the_tools_own_version_output(tmp_path):
    m = _m()
    exe = tmp_path / "mutmut"
    exe.write_text("not a script, no shebang")
    v2 = _version_probe({lambda a: a[1:] == ["version"]: (0, "mutmut version 2.5.1\n")})
    v3 = _version_probe({lambda a: a[1:] == ["--version"]: (0, "mutmut, version 3.10.0\n")})
    assert m.detect_version(str(exe), run_cmd=v2) == (2, "2.5.1")
    assert m.detect_version(str(exe), run_cmd=v3) == (3, "3.10.0")


def test_version_that_cannot_be_read_is_none(tmp_path):
    exe = tmp_path / "mutmut"
    exe.write_text("x")
    assert _m().detect_version(str(exe), run_cmd=_version_probe({})) is None


def test_CONTROL_an_unknown_major_is_absent_with_a_reason_never_a_pass(tmp_path):
    m = _m()
    called = []
    r = m.run(str(tmp_path), ["a.py"], which=_tool(), version="4.0.0",
              run_cmd=lambda *a: called.append(a) or (0, "1 killed, 0 survived"))
    assert (r["verdict"], r["code"], r["kill_rate"]) == (m.ABSENT, "version-unsupported", None)
    assert "4.0.0" in r["reason"] and not called, "an unsupported tool must never be executed"


def test_CONTROL_an_undetectable_version_is_absent_never_a_guess(tmp_path):
    m = _m()
    r = m.run(str(tmp_path), ["a.py"], which=_tool(), tool="/nonexistent/mutmut",
              run_cmd=_version_probe({}))
    assert (r["verdict"], r["code"]) == (m.ABSENT, "version-unknown")


# --- 3.x parser --------------------------------------------------------------------------------

def test_the_3x_progress_line_parses_to_the_real_counts():
    c = _m()._parse_counts(_fx("3.10.0-run.txt"))
    assert (c["killed"], c["survived"]) == (1, 4)
    assert c["no_tests"] == 0 and c["type_check"] == 0, "the two 3.x-only labels are not read"


def test_3x_no_tests_and_type_check_mutants_are_counted_but_not_in_the_rate():
    m = _m()
    text = "9/9  \N{PARTY POPPER} 2 \N{DOTTED LINE FACE} 3  \N{ALARM CLOCK} 0  \N{THINKING FACE} 0  " \
           "\N{SLIGHTLY FROWNING FACE} 2  \N{SPEAKER WITH CANCELLATION STROKE} 0  \N{MAGE} 2"
    c = m._parse_counts(text)
    assert (c["killed"], c["survived"], c["no_tests"], c["type_check"]) == (2, 2, 3, 2)
    r = m.run("/r", ["x.py"], run_cmd=_runner(text), which=_tool(), version="2.5.1")
    assert r["kill_rate"] == 0.5


def test_3x_survivor_names_are_read_and_killed_and_unchecked_ones_are_not():
    parse = _m().parse_survivor_names
    assert parse(_fx("3.10.0-results.txt")) == [
        "pkg.mod.x_is_valid_age__mutmut_%d" % i for i in (1, 2, 3, 4)]
    assert parse(_fx("3.10.0-results-all.txt")) == [
        "pkg.mod.x_is_valid_age__mutmut_%d" % i for i in (1, 2, 3, 4)]
    assert parse(_fx("3.10.0-run-scoped.txt")) == []
    assert parse("    pkg.m.x_f__mutmut_1: not checked\n") == []


# --- 3.x scoping: changed functions -> mutant-name patterns -----------------------------------

def test_a_changed_line_selects_only_the_function_that_owns_it():
    p = _m().mutant_patterns("src/pk/m.py", _V3_PATTERN_SRC, {4})
    assert p == ["pk.m.x_add__mutmut_*"]


def test_a_method_and_a_nested_function_map_to_the_enclosing_method_name():
    m = _m()
    assert m.mutant_patterns("pk/m.py", _V3_PATTERN_SRC, {6}) == ["pk.m.xǁCalcǁtwice__mutmut_*"]
    assert m.mutant_patterns("pk/m.py", _V3_PATTERN_SRC, {8}) == ["pk.m.xǁCalcǁtwice__mutmut_*"]


def test_a_module_level_change_selects_nothing_rather_than_the_whole_file():
    assert _m().mutant_patterns("pk/m.py", _V3_PATTERN_SRC, {1, 2}) == []


def test_without_line_numbers_the_whole_module_is_the_scope():
    assert _m().mutant_patterns("pk/m.py", _V3_PATTERN_SRC, None) == ["pk.m.*"]


def test_a_package_init_maps_to_the_package_name():
    assert _m().mutant_patterns("pk/__init__.py", "def f():\n    return 1\n", {2}) == ["pk.x_f__mutmut_*"]


# --- 3.x run: scratch copy, generated config, user's config untouched --------------------------

def _repo(tmp_path, setup_cfg=None, pyproject=None):
    root = tmp_path / "repo"
    (root / "src" / "pk").mkdir(parents=True)
    (root / "tests").mkdir()
    (root / "src" / "pk" / "m.py").write_text("def add(a, b):\n    return a + b\n")
    (root / "tests" / "test_m.py").write_text("def test_x():\n    pass\n")
    if setup_cfg is not None:
        (root / "setup.cfg").write_text(setup_cfg)
    if pyproject is not None:
        (root / "pyproject.toml").write_text(pyproject)
    return root


def _recorder(results_text=None, run_text=None):
    calls = []

    def run(cwd, argv, timeout):
        calls.append((cwd, list(argv)))
        if argv[1] == "results":
            return (0, results_text if results_text is not None else _fx("3.10.0-results.txt"))
        return (0, run_text if run_text is not None else _fx("3.10.0-run.txt"))
    return run, calls


def test_3x_runs_in_a_scratch_copy_with_a_generated_config_and_scoped_names(tmp_path):
    m = _m()
    root = _repo(tmp_path, setup_cfg="[mutmut]\nsource_paths=elsewhere\n[flake8]\nmax-line-length=99\n")
    before = (root / "setup.cfg").read_bytes()
    run, calls = _recorder()
    seen_cfg = {}

    def spy(cwd, argv, timeout):
        if argv[1] == "run":
            seen_cfg["text"] = (pathlib.Path(cwd) / "setup.cfg").read_text()
            seen_cfg["exists"] = pathlib.Path(cwd).exists()
        return run(cwd, argv, timeout)

    r = m.run(str(root), ["src/pk/m.py"], lines={"src/pk/m.py": {2}}, run_cmd=spy,
              which=_tool(), version="3.10.0")
    cwd, argv = calls[0]
    assert pathlib.Path(cwd) != root, "ran in the user's checkout"
    assert argv[:3] == ["mutmut", "run", "pk.m.x_add__mutmut_*"] or argv[1:3] == ["run", "pk.m.x_add__mutmut_*"]
    assert "--paths-to-mutate" not in argv and "--simple-output" not in argv and "--use-coverage" not in argv
    assert "source_paths" in seen_cfg["text"] and "src/pk/m.py" in seen_cfg["text"]
    assert "elsewhere" not in seen_cfg["text"] and "max-line-length = 99" in seen_cfg["text"]
    assert (root / "setup.cfg").read_bytes() == before, "the user's own config was modified"
    assert not pathlib.Path(cwd).exists(), "the scratch copy was left behind"
    assert (r["killed"], r["survived"], r["verdict"]) == (1, 4, m.UNVERIFIED)
    assert r["survivors"] == ["pkg.mod.x_is_valid_age__mutmut_%d" % i for i in (1, 2, 3, 4)]


def test_3x_bounds_its_own_workers_from_the_machine_not_a_constant(tmp_path):
    m = _m()
    run, calls = _recorder()
    m.run(str(_repo(tmp_path)), ["src/pk/m.py"], lines={"src/pk/m.py": {2}}, run_cmd=run,
          which=_tool(), version="3.10.0")
    argv = calls[0][1]
    n = int(argv[argv.index("--max-children") + 1])
    import os
    assert 1 <= n <= max(1, (os.cpu_count() or 2)), n


def test_3x_pyproject_mutmut_table_is_stripped_in_the_scratch_copy_only(tmp_path):
    m = _m()
    pp = "[project]\nname='x'\n\n[tool.mutmut]\nsource_paths=['nope']\n\n[tool.other]\na=1\n"
    root = _repo(tmp_path, pyproject=pp)
    seen = {}

    def run(cwd, argv, timeout):
        if argv[1] == "run":
            seen["pp"] = (pathlib.Path(cwd) / "pyproject.toml").read_text()
        return (0, _fx("3.10.0-run.txt")) if argv[1] == "run" else (0, "")

    m.run(str(root), ["src/pk/m.py"], lines={"src/pk/m.py": {2}}, run_cmd=run,
          which=_tool(), version="3.10.0")
    assert "tool.mutmut" not in seen["pp"] and "[tool.other]" in seen["pp"] and "[project]" in seen["pp"]
    assert (root / "pyproject.toml").read_text() == pp


def test_3x_passes_the_scoped_tests_through_the_generated_config(tmp_path):
    m = _m()
    root = _repo(tmp_path)
    seen = {}

    def run(cwd, argv, timeout):
        if argv[1] == "run":
            seen["cfg"] = (pathlib.Path(cwd) / "setup.cfg").read_text()
        return (0, _fx("3.10.0-run.txt")) if argv[1] == "run" else (0, "")

    m.run(str(root), ["src/pk/m.py"], lines={"src/pk/m.py": {2}}, tests=["tests/test_m.py"],
          run_cmd=run, which=_tool(), version="3.10.0")
    assert "pytest_add_cli_args_test_selection" in seen["cfg"] and "tests/test_m.py" in seen["cfg"]


def test_CONTROL_3x_with_only_module_level_changes_is_absent_not_a_pass(tmp_path):
    m = _m()
    root = _repo(tmp_path)
    (root / "src" / "pk" / "m.py").write_text("LIMIT = 5\ndef add(a, b):\n    return a + b\n")
    run, calls = _recorder()
    r = m.run(str(root), ["src/pk/m.py"], lines={"src/pk/m.py": {1}}, run_cmd=run,
              which=_tool(), version="3.10.0")
    assert (r["verdict"], r["code"], r["kill_rate"]) == (m.ABSENT, "no-targets", None)
    assert not calls, "mutmut was run with nothing to mutate"


def test_CONTROL_3x_zero_mutants_is_absent_never_a_perfect_score(tmp_path):
    m = _m()
    run, _ = _recorder(run_text="0/0  \N{PARTY POPPER} 0 \N{DOTTED LINE FACE} 0  \N{ALARM CLOCK} 0  "
                                "\N{THINKING FACE} 0  \N{SLIGHTLY FROWNING FACE} 0  "
                                "\N{SPEAKER WITH CANCELLATION STROKE} 0  \N{MAGE} 0")
    r = m.run(str(_repo(tmp_path)), ["src/pk/m.py"], lines={"src/pk/m.py": {2}}, run_cmd=run,
              which=_tool(), version="3.10.0")
    assert (r["verdict"], r["code"]) == (m.ABSENT, "no-mutants")


def test_CONTROL_3x_scratch_is_removed_even_when_the_tool_crashes(tmp_path):
    m = _m()
    root = _repo(tmp_path)
    cwds = []

    def run(cwd, argv, timeout):
        cwds.append(cwd)
        raise RuntimeError("boom")

    r = m.run(str(root), ["src/pk/m.py"], lines={"src/pk/m.py": {2}}, run_cmd=run,
              which=_tool(), version="3.10.0")
    assert r["code"] == "crash" and cwds and not pathlib.Path(cwds[0]).exists()


def test_2x_path_is_unchanged_when_the_version_is_2():
    m = _m(); seen = {}

    def capture(root, argv, timeout):
        seen["root"], seen["argv"] = root, argv
        return (0, "1 killed, 0 survived")

    m.run("/r", ["src/x.py"], run_cmd=capture, which=_tool(), version="2.5.1")
    assert seen["root"] == "/r"
    assert seen["argv"][1:] == ["run", "--paths-to-mutate", "src/x.py", "--simple-output", "--use-coverage"]


# --- #568 wiring: the review entry point --------------------------------------------------------

def _git_repo(tmp_path):
    root = _repo(tmp_path)
    def g(*a):
        subprocess.run(["git", "-C", str(root), "-c", "user.email=a@b", "-c", "user.name=n", *a],
                       check=True, capture_output=True)
    g("init", "-q"); g("add", "-A"); g("commit", "-qm", "base")
    base = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True,
                          text=True).stdout.strip()
    (root / "src" / "pk" / "m.py").write_text("def add(a, b):\n    return a + b + 0\n")
    (root / "tests" / "test_m.py").write_text("def test_x():\n    assert True\n")
    return root, base


_ON = {"verify": {"mutation": {"enabled": True, "tool": "/v/bin/mutmut"}}}


def test_CONTROL_review_is_off_unless_the_operator_enabled_it(tmp_path):
    m = _m(); root, base = _git_repo(tmp_path); called = []
    for cfg in ({}, {"verify": {"mutation": {"tool": "/v/bin/mutmut"}}},
                {"verify": {"mutation": {"enabled": False, "tool": "/v/bin/mutmut"}}}):
        r = m.review(str(root), base, cfg, run_cmd=lambda *a: called.append(a) or (0, ""))
        assert (r["verdict"], r["code"]) == (m.ABSENT, "disabled")
    assert not called, "mutation ran without the operator opting in"


def test_CONTROL_review_never_installs_a_tool_and_names_the_missing_one(tmp_path):
    m = _m(); root, base = _git_repo(tmp_path)
    cfg = {"verify": {"mutation": {"enabled": True}}}
    r = m.review(str(root), base, cfg, run_cmd=lambda *a: (_ for _ in ()).throw(AssertionError("ran")))
    assert (r["verdict"], r["code"]) == (m.ABSENT, "tool-missing")
    assert "verify.mutation.tool" in r["reason"]


def test_review_mutates_only_changed_production_python_and_bounds_the_time(tmp_path):
    m = _m(); root, base = _git_repo(tmp_path); seen = {}

    def spy(cwd, argv, timeout):
        seen.setdefault("calls", []).append((argv, timeout))
        return (0, _fx("3.10.0-run.txt")) if argv[1] == "run" else (0, _fx("3.10.0-results.txt"))

    cfg = {"verify": {"mutation": {"enabled": True, "tool": "/v/bin/mutmut", "max_seconds": 77}}}
    r = m.review(str(root), base, cfg, run_cmd=spy, which=_tool(), version="3.10.0")
    argv, timeout = seen["calls"][0]
    assert argv[:3] == ["/v/bin/mutmut", "run", "pk.m.x_add__mutmut_*"], argv
    assert timeout == 77
    assert r["verdict"] == m.UNVERIFIED and r["targets"] == ["src/pk/m.py"], "the test file was mutated"


def test_review_default_time_bound_is_300_seconds(tmp_path):
    m = _m(); root, base = _git_repo(tmp_path); seen = {}
    m.review(str(root), base, _ON, run_cmd=lambda c, a, t: seen.setdefault("t", t) and (0, _fx("3.10.0-run.txt")),
             which=_tool(), version="3.10.0")
    assert seen["t"] == 300


def test_CONTROL_review_with_no_python_change_is_absent_not_a_pass(tmp_path):
    m = _m(); root, base = _git_repo(tmp_path)
    subprocess.run(["git", "-C", str(root), "checkout", "--", "src"], check=True, capture_output=True)
    (root / "notes.md").write_text("x\n")
    subprocess.run(["git", "-C", str(root), "add", "-A"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(root), "checkout", "--", "tests"], check=True, capture_output=True)
    r = m.review(str(root), base, _ON, run_cmd=lambda *a: (_ for _ in ()).throw(AssertionError("ran")),
                 which=_tool(), version="3.10.0")
    assert (r["verdict"], r["code"]) == (m.ABSENT, "no-targets")


def test_review_cli_exit_codes_never_let_absent_look_like_a_pass(tmp_path):
    m = _m()
    assert (m.exit_code({"verdict": m.VERIFIED}), m.exit_code({"verdict": m.UNVERIFIED}),
            m.exit_code({"verdict": m.ABSENT})) == (0, 1, 3)


def test_CONTROL_3x_mutants_that_no_test_covers_are_absent_and_say_so(tmp_path):
    """Found running the real tool: a new, untested function yields only `no tests` mutants. That is
    not a pass and not a broken tool: the reason must name the missing test."""
    m = _m()
    run, _ = _recorder(run_text="1/1  \N{PARTY POPPER} 0 \N{DOTTED LINE FACE} 1  \N{ALARM CLOCK} 0  "
                                "\N{THINKING FACE} 0  \N{SLIGHTLY FROWNING FACE} 0  "
                                "\N{SPEAKER WITH CANCELLATION STROKE} 0  \N{MAGE} 0")
    r = m.run(str(_repo(tmp_path)), ["src/pk/m.py"], lines={"src/pk/m.py": {2}}, run_cmd=run,
              which=_tool(), version="3.10.0")
    assert (r["verdict"], r["code"], r["kill_rate"]) == (m.ABSENT, "no-covering-tests", None)
    assert "no test covers" in r["reason"]
