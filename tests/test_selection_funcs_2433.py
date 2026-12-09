"""#2433 rule (d): function-level edges for hub files. The hunk-to-function mapping, the selection rules that use it,
the `merge` rules that decide which function edges may be written, and the recorder (in-process and in a Python child).
Each guard clause has a test that goes red when that clause alone is broken (see the PR for the controls run)."""
import importlib.util
import json
import os
import pathlib
import subprocess
import sys
import textwrap

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "skills" / "sigma-loop" / "scripts"
TESTS = ROOT / "tests"
HUB = "skills/sigma-loop/scripts/hub.py"


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


at = _load(SCRIPTS / "affected_tests.py", "affected_tests_2433f")
td = _load(ROOT / "tools" / "test_deps.py", "test_deps_2433f")

OLD = textwrap.dedent('''\
    """Module doc."""
    import os

    LIMIT = 3


    def alpha(x, y=LIMIT):
        """Alpha doc."""
        total = x + y
        return total


    class Box:
        size = 1

        def grow(self):
            self.size += 1
            return self.size

        @staticmethod
        def shrink(n):
            def inner(m):
                return m - 1
            return inner(n)


    def one(): return 1


    def beta():
        return os.getcwd()
''')


def _edit(old, line_no, new_line):
    lines = old.splitlines(keepends=True)
    lines[line_no - 1] = new_line
    return "".join(lines)


def _line(src, needle):
    for n, text in enumerate(src.splitlines(), 1):
        if needle in text:
            return n
    raise AssertionError(needle)


def _hunk_at(n):
    return [(n, 1, n, 1)]


def _changed(needle, replacement):
    n = _line(OLD, needle)
    new = _edit(OLD, n, replacement)
    return at.changed_functions(OLD, new, _hunk_at(n))


def test_a_body_line_maps_to_its_function():
    assert _changed("total = x + y", "    total = x - y\n") == {"alpha"}
    assert _changed("self.size += 1", "    self.size += 2\n".replace("    ", "        ")) == {"Box.grow"}
    assert _changed("return os.getcwd()", "    return os.sep\n") == {"beta"}


def test_a_nested_function_body_maps_to_the_innermost_and_its_own_def_line_to_the_outer():
    assert _changed("return m - 1", "        return m - 2\n".replace("        ", "            ")) == {"Box.shrink.<locals>.inner"}
    assert _changed("return inner(n)", "        return inner(n) + 1\n") == {"Box.shrink"}
    assert _changed("def inner(m):", "        def inner(m, k=0):\n") == {"Box.shrink"}   # runs when shrink does


@pytest.mark.parametrize("needle,replacement", [
    ("def alpha(x, y=LIMIT):", "def alpha(x, y=LIMIT + 1):\n"),            # a default runs at import
    ("Alpha doc.", '    """Alpha docs."""\n'),                              # a docstring runs at import
    ("@staticmethod", "    @classmethod\n"),                               # a decorator runs at import
    ("import os", "import os, sys\n"),                                     # an import
    ("LIMIT = 3", "LIMIT = 4\n"),                                          # module level
    ("size = 1", "    size = 2\n"),                                        # a class body
    ("def one(): return 1", "def one(): return 2\n"),                      # a one-line def has no body of its own
    ("Module doc.", '"""Module docs."""\n'),
])
def test_anything_outside_a_function_body_is_not_judged(needle, replacement):
    assert _changed(needle, replacement) is None


def test_a_pure_insertion_is_placed_by_the_new_file_and_a_pure_deletion_by_the_old_file():
    n = _line(OLD, "return total")
    new = OLD.replace("        return total\n", "        total += 1\n        return total\n")
    assert at.changed_functions(OLD, new, [(n - 1, 0, n, 1)]) == {"alpha"}
    gone = OLD.replace("        total = x + y\n", "")
    assert at.changed_functions(OLD, gone, [(_line(OLD, "total = x + y"), 1, _line(OLD, "total = x + y") - 1, 0)]) == {"alpha"}
    # inserted at module level, between two functions: not judged
    between = OLD.replace("\n\ndef beta", "\nVALUE = 1\n\n\ndef beta")
    assert at.changed_functions(OLD, between, [(_line(OLD, "return inner(n)") + 4, 0, _line(between, "VALUE = 1"), 1)]) is None


def test_a_hunk_that_spans_two_functions_names_both_and_one_stray_line_spoils_it():
    a, b = _line(OLD, "total = x + y"), _line(OLD, "return os.getcwd()")
    assert at.changed_functions(OLD, OLD, [(a, 1, a, 1), (b, 1, b, 1)]) == {"alpha", "beta"}
    assert at.changed_functions(OLD, OLD, [(a, 1, a, 1), (_line(OLD, "LIMIT = 3"), 1, _line(OLD, "LIMIT = 3"), 1)]) is None


def test_unparsable_missing_or_empty_input_is_not_judged():
    n = _line(OLD, "total = x + y")
    assert at.changed_functions(OLD, "def broken(:\n", _hunk_at(n)) is None
    assert at.changed_functions("def broken(:\n", OLD, _hunk_at(n)) is None
    assert at.changed_functions(None, OLD, _hunk_at(n)) is None       # a new file
    assert at.changed_functions(OLD, None, _hunk_at(n)) is None       # a deleted file
    assert at.changed_functions(OLD, OLD, None) is None
    assert at.changed_functions(OLD, OLD, []) is None
    assert at.changed_functions(OLD, OLD, [(n, 0, n, 0)]) is None


def test_parse_hunks_reads_git_unified_zero_headers():
    text = "@@ -3 +3 @@ x\n-a\n+b\n@@ -10,0 +11,2 @@\n+c\n+d\n@@ -20,3 +22,0 @@\n"
    assert at.parse_hunks(text) == [(3, 1, 3, 1), (10, 0, 11, 2), (20, 3, 22, 0)]
    assert at.parse_hunks("Binary files differ") is None


# ---- selection -------------------------------------------------------------------------------------------------

FILES = {
    "tests/test_a.py": {HUB}, "tests/test_b.py": {HUB}, "tests/test_c.py": {HUB}, "tests/test_text.py": {HUB},
    "tests/test_other.py": {"skills/sigma-loop/scripts/other.py"},
}
FUNCS = {"tests/test_a.py": {HUB: {"alpha", "beta"}}, "tests/test_b.py": {HUB: {"beta"}}, "tests/test_c.py": {HUB: set()}}


@pytest.fixture(autouse=True)
def _on_disk(tmp_path, monkeypatch):
    """The dependents exist (a dependent deleted from disk does not count as one)."""
    for t in list(FILES) + ["tests/test_d.py"]:
        (tmp_path / t).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / t).write_text("")
    monkeypatch.setattr(sys.modules[__name__], "DISK", str(tmp_path), raising=False)


IMPORT_TIME = {HUB: []}


def _pick(changed, scopes, funcs=FUNCS, files=FILES, stats=None):
    picked, why, _ = at._from_map(files, changed, "tools/test_deps.json", DISK, None, funcs, scopes, stats)
    return picked, why


def test_only_dependents_that_entered_a_changed_function_are_kept():
    stats = {}
    picked, why = _pick([HUB], {HUB: frozenset({"alpha"})}, stats=stats)
    assert why is None
    assert picked == {"tests/test_a.py", "tests/test_text.py"}      # test_text has no function entry: kept
    assert stats["narrowed"] == 2                                    # test_b, test_c


def test_a_dependent_with_no_function_entry_is_always_kept():
    picked, _ = _pick([HUB], {HUB: frozenset({"beta"})}, funcs={"tests/test_a.py": {HUB: {"beta"}}})
    assert picked == {"tests/test_a.py", "tests/test_b.py", "tests/test_c.py", "tests/test_text.py"}


def test_a_changed_function_nobody_entered_selects_every_dependent():
    picked, _ = _pick([HUB], {HUB: frozenset({"alpha", "renamed_away"})})
    assert picked == {"tests/test_a.py", "tests/test_b.py", "tests/test_c.py", "tests/test_text.py"}


def test_without_a_scope_or_without_funcs_the_file_is_judged_as_a_whole():
    everyone = {"tests/test_a.py", "tests/test_b.py", "tests/test_c.py", "tests/test_text.py"}
    assert _pick([HUB], {})[0] == everyone
    assert _pick([HUB], None)[0] == everyone
    assert _pick([HUB], {HUB: frozenset({"alpha"})}, funcs=None)[0] == everyone
    assert _pick([HUB], {HUB: frozenset({"alpha"})}, funcs={})[0] == everyone


def test_a_scope_for_one_path_does_not_narrow_another_changed_path():
    files = dict(FILES)
    files["tests/test_d.py"] = {"skills/sigma-loop/scripts/other.py"}
    picked, _ = _pick([HUB, "skills/sigma-loop/scripts/other.py"], {HUB: frozenset({"alpha"})}, files=files)
    assert "tests/test_d.py" in picked and "tests/test_other.py" in picked and "tests/test_b.py" not in picked


def test_narrowing_never_excuses_a_production_path_with_no_dependents(tmp_path):
    files = {"tests/test_a.py": {HUB}}
    picked, why, _ = at._from_map(files, ["skills/sigma-loop/scripts/ghost.py"], "tools/test_deps.json", str(tmp_path), None,
                                  {"tests/test_a.py": {HUB: {"alpha"}}}, {"skills/sigma-loop/scripts/ghost.py": frozenset({"x"})})
    assert picked is None and "no recorded dependents" in why


def _repo(tmp_path, new_hub_body):
    """A git repository with the hub at one commit and `new_hub_body` in the working tree, a fresh map with funcs."""
    def git(*a):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=tmp_path, check=True, capture_output=True)
    git("init", "-q")
    hub = tmp_path / HUB
    hub.parent.mkdir(parents=True)
    hub.write_text(OLD)
    for t in FILES:
        (tmp_path / t).parent.mkdir(exist_ok=True)
        (tmp_path / t).write_text("")
    (tmp_path / "tools").mkdir()
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    base = subprocess.run(["git", "rev-parse", "HEAD"], cwd=tmp_path, capture_output=True, text=True).stdout.strip()
    hub.write_text(new_hub_body)
    import datetime
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    (tmp_path / "tools" / "test_deps.json").write_text(json.dumps({
        "version": 2, "commit": base, "generated": stamp,
        "files": {k: sorted(v) for k, v in FILES.items()}, "dirs": {},
        "funcs": {t: {f: sorted(n) for f, n in v.items()} for t, v in FUNCS.items()}, "import_time": IMPORT_TIME}))
    return base


def _select(tmp_path, base, flag):
    def run(argv, cwd):
        p = subprocess.run(argv, cwd=cwd, capture_output=True, text=True)
        return p.returncode, p.stdout
    plan = "## Test map\n- AC-1: `tests/test_other.py::test_x`\n"
    config = {"verify": {"command": "pytest", "affected": {"functions": flag}}}
    return at.select(config, plan, str(tmp_path), ".sdlc", "feature/x", [HUB], "git-local",
                     diff=lambda paths: at.changed_hunks(str(tmp_path), base, run, paths))


def test_select_narrows_a_hub_change_only_when_the_flag_is_on(tmp_path):
    base = _repo(tmp_path, OLD.replace("total = x + y", "total = x - y"))
    on, off = _select(tmp_path, base, True), _select(tmp_path, base, False)
    assert not on["full"] and not off["full"]
    assert set(on["files"]) == {"tests/test_a.py", "tests/test_text.py", "tests/test_other.py"}
    assert set(off["files"]) == {"tests/test_a.py", "tests/test_b.py", "tests/test_c.py", "tests/test_text.py", "tests/test_other.py"}
    assert on["by_function"] == 2 and off["by_function"] is None
    assert "left out because they never ran a changed function" in at.describe(on, 1.0)


def test_select_falls_back_to_the_whole_file_when_the_change_is_at_module_level(tmp_path):
    base = _repo(tmp_path, OLD.replace("LIMIT = 3", "LIMIT = 4"))
    assert set(_select(tmp_path, base, True)["files"]) >= {"tests/test_a.py", "tests/test_b.py", "tests/test_c.py"}


def test_select_falls_back_when_the_diff_cannot_be_read(tmp_path):
    base = _repo(tmp_path, OLD.replace("total = x + y", "total = x - y"))
    plan = "## Test map\n- AC-1: `tests/test_other.py::test_x`\n"
    config = {"verify": {"command": "pytest", "affected": {"functions": True}}}
    for diff in (None, lambda paths: None, lambda paths: {}):
        got = at.select(config, plan, str(tmp_path), ".sdlc", "feature/x", [HUB], "git-local", diff=diff)
        assert set(got["files"]) >= {"tests/test_a.py", "tests/test_b.py", "tests/test_c.py"}


def test_functions_flag_is_true_only_when_written_true():
    assert at.functions_enabled({"verify": {"affected": {"functions": True}}}) is True
    for bad in ({}, {"verify": {}}, {"verify": {"affected": {}}}, {"verify": {"affected": {"functions": "true"}}},
                {"verify": {"affected": {"functions": 1}}}, None):
        assert at.functions_enabled(bad) is False


def test_a_malformed_funcs_entry_is_a_full_run(tmp_path):
    base = _repo(tmp_path, OLD.replace("total = x + y", "total = x - y"))
    path = tmp_path / "tools" / "test_deps.json"
    data = json.loads(path.read_text())
    data["funcs"] = {"tests/test_a.py": {HUB: "alpha"}}
    path.write_text(json.dumps(data))
    got = _select(tmp_path, base, True)
    assert got["full"] and "unreadable" in got["reason"]


def test_a_version_1_map_ignores_funcs(tmp_path):
    base = _repo(tmp_path, OLD.replace("total = x + y", "total = x - y"))
    path = tmp_path / "tools" / "test_deps.json"
    data = json.loads(path.read_text())
    data["version"] = 1
    path.write_text(json.dumps(data))
    assert set(_select(tmp_path, base, True)["files"]) >= {"tests/test_b.py", "tests/test_c.py"}


# ---- merge -----------------------------------------------------------------------------------------------------

def _log(funcs=None, child=None, text=None, spawned=None, starts=None, dones=None, py_spawns=None, import_time=None):
    return {"starts": dict(starts or {}), "dones": dict(dones or {}), "py_spawns": dict(py_spawns or {}),
            "import_time": {f: set(n) for f, n in (import_time or {}).items()}, "funcs": {t: {f: set(n) for f, n in v.items()} for t, v in (funcs or {}).items()},
            "child": {t: set(v) for t, v in (child or {}).items()}, "text_reads": {t: set(v) for t, v in (text or {}).items()},
            "spawned": {t: set(v) for t, v in (spawned or {}).items()}}


def _edges(n_tests, hub=HUB):
    return {"tests/test_%d.py" % i: {hub} for i in range(n_tests)}


def test_only_hub_files_get_function_edges():
    files = _edges(3)
    log = _log(funcs={"tests/test_0.py": {HUB: ["a", "<module>"]}})
    assert td.build_funcs(files, log, hub_fanin=3) == {"tests/test_0.py": {HUB: ["a"]}}
    assert td.build_funcs(files, log, hub_fanin=4) == {}


def test_the_module_marker_alone_leaves_an_empty_entry_not_none():
    files = _edges(1)
    assert td.build_funcs(files, _log(funcs={"tests/test_0.py": {HUB: ["<module>"]}}), hub_fanin=1) == {"tests/test_0.py": {HUB: []}}


def test_a_file_the_test_read_as_text_gets_no_function_edge():
    files = _edges(1)
    log = _log(funcs={"tests/test_0.py": {HUB: ["a"]}}, text={"tests/test_0.py": [HUB]})
    assert td.build_funcs(files, log, hub_fanin=1) == {}


def test_a_spawned_file_needs_a_child_that_reported_it():
    files = _edges(1)
    base = {"funcs": {"tests/test_0.py": {HUB: ["a"]}}, "spawned": {"tests/test_0.py": [HUB]}}
    assert td.build_funcs(files, _log(**base), hub_fanin=1) == {}
    assert td.build_funcs(files, _log(child={"tests/test_0.py": [HUB]}, **base), hub_fanin=1) == {"tests/test_0.py": {HUB: ["a"]}}


def test_a_child_that_started_and_never_reported_withholds_every_edge_of_the_test():
    files = _edges(1)
    funcs = {"tests/test_0.py": {HUB: ["a"]}}
    assert td.build_funcs(files, _log(funcs=funcs, starts={"tests/test_0.py": 1}, dones={"tests/test_0.py": 1}), hub_fanin=1)
    assert td.build_funcs(files, _log(funcs=funcs, starts={"tests/test_0.py": 2}, dones={"tests/test_0.py": 1}), hub_fanin=1) == {}


def test_more_python_spawns_than_reports_withholds_the_edges_of_the_test():
    files = _edges(1)
    funcs = {"tests/test_0.py": {HUB: ["a"]}}
    assert td.build_funcs(files, _log(funcs=funcs, py_spawns={"tests/test_0.py": 2}, dones={"tests/test_0.py": 2}), hub_fanin=1)
    assert td.build_funcs(files, _log(funcs=funcs, py_spawns={"tests/test_0.py": 2}, dones={"tests/test_0.py": 1}), hub_fanin=1) == {}


def test_import_time_functions_are_listed_per_hub_without_the_module_marker():
    log = _log(funcs={"tests/test_0.py": {HUB: ["a"]}}, import_time={HUB: ["_load", "<module>"], "other.py": ["x"]})
    assert td.build_import_time({"tests/test_0.py": {HUB: ["a"]}}, log) == {HUB: ["_load"]}


def test_a_changed_import_time_function_selects_every_dependent():
    funcs = {t: {f: set(n) for f, n in v.items()} for t, v in FUNCS.items()}
    funcs[""] = {HUB: {"_load"}}
    funcs["tests/test_a.py"][HUB] = {"alpha", "_load"}
    picked, _ = _pick([HUB], {HUB: frozenset({"_load"})}, funcs=funcs)
    assert picked == {"tests/test_a.py", "tests/test_b.py", "tests/test_c.py", "tests/test_text.py"}


def test_funcs_without_an_import_time_entry_are_a_full_run(tmp_path):
    base = _repo(tmp_path, OLD.replace("total = x + y", "total = x - y"))
    path = tmp_path / "tools" / "test_deps.json"
    data = json.loads(path.read_text())
    del data["import_time"]
    path.write_text(json.dumps(data))
    got = _select(tmp_path, base, True)
    assert got["full"] and "import_time" in got["reason"] or "unreadable" in got["reason"]


def test_a_function_record_without_a_file_edge_is_ignored():
    files = {"tests/test_0.py": set(), "tests/test_1.py": {HUB}}      # the file is a hub, through another test's edge
    assert td.build_funcs(files, _log(funcs={"tests/test_0.py": {HUB: ["a"]}}), hub_fanin=1) == {}


def test_merge_writes_funcs_from_parts_and_a_child_line_marks_the_spawn(tmp_path):
    out = tmp_path / "deps.json"
    lines = [
        {"version": 1, "files": {"tests/test_0.py": [HUB]}, "ran": ["tests/test_0.py"],
         "funcs": {"tests/test_0.py": {HUB: ["a", "<module>"]}}, "spawned": {"tests/test_0.py": [HUB]}},
        {"version": 1, "files": {}, "ran": [], "funcs": {"tests/test_0.py": {HUB: ["b"]}}, "origin": "child"},
    ]
    (tmp_path / "deps.json.part.gw0").write_text("".join(json.dumps(x) + "\n" for x in lines))
    old = td.HUB_FANIN
    td.HUB_FANIN = 1
    try:
        orig = td.build_funcs
        td.build_funcs = lambda files, log, hub_fanin=1: orig(files, log, hub_fanin=1)
        result = td.merge(str(out), root=str(ROOT))
    finally:
        td.HUB_FANIN, td.build_funcs = old, orig
    data = json.loads(out.read_text())
    assert data["funcs"] == {"tests/test_0.py": {HUB: ["a", "b"]}}
    assert result["files"]["tests/test_0.py"] == [HUB]


def test_convert_keeps_funcs(tmp_path):
    src = tmp_path / "in.json"
    src.write_text(json.dumps({"version": 1, "commit": "HEAD", "generated": "2026-12-09T00:00:00Z",
                               "files": {"tests/test_0.py": ["README.md"]}, "funcs": {"tests/test_0.py": {"README.md": ["a"]}}}))
    td.convert(str(src), str(tmp_path / "out.json"), ref="HEAD", root=str(ROOT))
    assert json.loads((tmp_path / "out.json").read_text())["funcs"] == {"tests/test_0.py": {"README.md": ["a"]}}


# ---- recorder --------------------------------------------------------------------------------------------------

needs_monitoring = pytest.mark.skipif(sys.version_info < (3, 12), reason="sys.monitoring needs Python 3.12")

MOD = textwrap.dedent('''\
    import sys
    def used(): return helper()
    def helper():
        return 1
    def never(): return 2
    def gen():
        yield 1
    if __name__ == "__main__":
        used()
''')


def _record(tmp_path, action, env_value="1", text=None, extra=None):
    """Run `action` in a fresh interpreter with the recorder installed over a synthetic repository; -> parsed journal lines."""
    root = tmp_path / "repo"
    (root / "skills" / "sigma-loop" / "scripts").mkdir(parents=True)
    (root / "skills" / "sigma-loop" / "scripts" / "mod.py").write_text(MOD)
    for name, body in (extra or {}).items():
        (root / "skills" / "sigma-loop" / "scripts" / name).write_text(body)
    (root / "tests").mkdir()
    code = textwrap.dedent(f"""
        import sys, os, json, importlib.util, subprocess, pathlib
        sys.path.insert(0, {str(TESTS)!r})
        import _dep_recorder as r
        root = pathlib.Path({str(root)!r})
        r.install_from_env(root)
        r.set_current(str(root / 'tests/test_probe.py'))
        {action}
        r.set_current(None)
    """)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTEST", "SIGMA_RECORD", "SIGMA_FUNCS", "PYTHONPATH"))}
    env["SIGMA_RECORD_TEST_DEPS"] = str(tmp_path / "deps.json")
    if env_value is not None:
        env["SIGMA_RECORD_FUNCS"] = env_value
    # -I: an outer recorded run puts its boot directory on PYTHONPATH of every child; this probe is its own recorder and
    # must not start with that tracer already holding the monitoring tool id.
    p = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, cwd=tmp_path, env=env)
    assert p.returncode == 0, p.stderr
    docs = []
    for part in sorted(tmp_path.glob("deps.json.part.*")):
        docs += [json.loads(x) for x in part.read_text().splitlines() if x.strip()]
    return docs, p.stderr


LOAD_CALL = ("m = importlib.util.spec_from_file_location('m', root / 'skills/sigma-loop/scripts/mod.py'); "
             "mod = importlib.util.module_from_spec(m); m.loader.exec_module(mod); mod.used(); g = mod.gen(); "
             "mod.never.__code__")
PATH = "skills/sigma-loop/scripts/mod.py"


def _funcs(docs, origin=None):
    out = {}
    for d in docs:
        if (d.get("origin") == "child") == (origin == "child"):
            for t, per in (d.get("funcs") or {}).items():
                out.setdefault(t, {}).setdefault
                for f, names in per.items():
                    out.setdefault(t, {}).setdefault(f, set()).update(names)
    return out


@needs_monitoring
def test_the_recorder_notes_the_functions_a_test_entered_not_the_ones_it_only_defined(tmp_path):
    docs, _ = _record(tmp_path, LOAD_CALL)
    got = _funcs(docs)["tests/test_probe.py"][PATH]
    assert {"<module>", "used", "helper"} <= got
    assert "never" not in got and "gen" not in got      # defined (and a generator never iterated), not entered


@needs_monitoring
def test_a_function_entered_under_an_earlier_test_file_is_noted_again_under_the_next(tmp_path):
    docs, _ = _record(tmp_path, LOAD_CALL + "; r.set_current(str(root / 'tests/test_two.py')); mod.used()")
    assert {"used", "helper"} <= _funcs(docs)["tests/test_two.py"][PATH]


@needs_monitoring
def test_a_generator_counts_once_it_is_iterated(tmp_path):
    docs, _ = _record(tmp_path, LOAD_CALL + "; list(g)")
    assert "gen" in _funcs(docs)["tests/test_probe.py"][PATH]


@needs_monitoring
def test_the_recorder_is_inert_without_its_variable(tmp_path):
    docs, _ = _record(tmp_path, LOAD_CALL, env_value=None)
    assert docs and not any("funcs" in d for d in docs)


@needs_monitoring
def test_a_python_child_reports_the_functions_it_entered_under_the_spawning_test(tmp_path):
    action = ("subprocess.run([sys.executable, str(root / 'skills/sigma-loop/scripts/mod.py')], cwd=root, "
              "env={'PATH': os.environ['PATH']}, capture_output=True)")
    docs, _ = _record(tmp_path, action)
    child = _funcs(docs, "child")["tests/test_probe.py"][PATH]
    assert {"<module>", "used", "helper"} <= child and "never" not in child
    assert any(PATH in d.get("spawned", {}).get("tests/test_probe.py", []) for d in docs)


@needs_monitoring
def test_a_text_read_is_noted_so_merge_can_withhold_the_edge(tmp_path):
    docs, _ = _record(tmp_path, LOAD_CALL + "; open(root / 'skills/sigma-loop/scripts/mod.py').read()")
    assert any(PATH in d.get("text_reads", {}).get("tests/test_probe.py", []) for d in docs)


@needs_monitoring
def test_a_function_called_while_the_file_loads_is_noted_as_import_time_process_wide(tmp_path):
    imp = ("m = importlib.util.spec_from_file_location('m', root / 'skills/sigma-loop/scripts/imp.py'); "
           "mod = importlib.util.module_from_spec(m); m.loader.exec_module(mod); mod.later()")
    docs, _ = _record(tmp_path, imp, extra={"imp.py": "def _load():\n    return 1\nCONFIG = _load()\ndef later():\n    return CONFIG\n"})
    names = {n for d in docs for n in (d.get("import_time") or {}).get("skills/sigma-loop/scripts/imp.py", [])}
    assert "_load" in names and "later" not in names


@needs_monitoring
def test_a_function_entered_between_test_items_of_one_file_is_still_seen_afterwards(tmp_path):
    action = LOAD_CALL.split(";")[0] + "; mod = importlib.util.module_from_spec(m); m.loader.exec_module(mod); r.set_current(None); mod.used(); r.set_current(str(root / 'tests/test_probe.py')); mod.used()"
    docs, _ = _record(tmp_path, action)
    assert "used" in _funcs(docs)["tests/test_probe.py"][PATH]


@needs_monitoring
def test_a_python_child_leaves_a_start_and_a_done_marker(tmp_path):
    action = ("subprocess.run([sys.executable, str(root / 'skills/sigma-loop/scripts/mod.py')], cwd=root, "
              "env={'PATH': os.environ['PATH']}, capture_output=True)")
    docs, _ = _record(tmp_path, action)
    assert sum(d.get("child_start", {}).get("tests/test_probe.py", 0) for d in docs) == 1
    assert sum(d.get("child_done", {}).get("tests/test_probe.py", 0) for d in docs) == 1
    assert max(d.get("py_spawns", {}).get("tests/test_probe.py", 0) for d in docs) == 1


@needs_monitoring
def test_a_child_killed_before_it_exits_leaves_a_start_without_a_done(tmp_path):
    action = ("subprocess.run([sys.executable, '-c', 'import os; os._exit(0)'], env={'PATH': os.environ['PATH']}, cwd=root)")
    docs, _ = _record(tmp_path, action)
    assert sum(d.get("child_start", {}).get("tests/test_probe.py", 0) for d in docs) == 1
    assert sum(d.get("child_done", {}).get("tests/test_probe.py", 0) for d in docs) == 0


@needs_monitoring
@pytest.mark.skipif(not hasattr(os, "fork"), reason="no fork")
def test_a_forked_process_leaves_a_start_without_a_done(tmp_path):
    action = "pid = os.fork(); (os._exit(0) if pid == 0 else os.waitpid(pid, 0))"
    docs, _ = _record(tmp_path, action)
    assert sum(d.get("child_start", {}).get("tests/test_probe.py", 0) for d in docs) == 1
    assert sum(d.get("child_done", {}).get("tests/test_probe.py", 0) for d in docs) == 0


def test_the_value_selects_prefixes_and_off_values_select_none():
    ft = _load(TESTS / "_func_trace.py", "func_trace_2433f")
    default = ("skills/sigma-loop/scripts/",)
    assert ft.parse_prefixes("1", default) == default
    assert ft.parse_prefixes("a/,b/", default) == ("a/", "b/")
    for off in ("", "0", "false", "off", None):
        assert ft.parse_prefixes(off, default) == ()
