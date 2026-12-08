"""#2373: the opt-in test-dependency recorder. Each hook is exercised in a fresh interpreter and again with
that one hook left out, so a test that stayed green without its hook would be seen (the control)."""
import json
import os
import pathlib
import shutil
import subprocess
import sys
import textwrap

ROOT = pathlib.Path(__file__).resolve().parent.parent
TESTS = ROOT / "tests"


def _probe(action, hooks, tmp_path, env_out=True):
    """Install the recorder over the repo in a fresh interpreter, run `action`, return the edges."""
    code = textwrap.dedent(f"""
        import sys, json, importlib.util, subprocess, pathlib
        sys.path.insert(0, {str(TESTS)!r})
        import _dep_recorder as r
        root = pathlib.Path({str(ROOT)!r})
        r.install(root, {str(tmp_path / 'out.json')!r}, hooks={tuple(hooks)!r})
        r.set_current(str(root / 'tests/test_probe.py'))
        {action}
        print(json.dumps({{k: sorted(v) for k, v in r._state.edges.items()}}))
    """)
    p = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout).get("tests/test_probe.py", [])


LOAD = "importlib.util.spec_from_file_location('m', root / 'skills/sigma-loop/scripts/red_green.py')"
RUN = "subprocess.run([sys.executable, str(root / 'skills/sigma-loop/scripts/loop.py'), '--help'], capture_output=True)"
READ = "(root / 'CHANGELOG.md').read_text(); open(root / 'docs/output-contract.md').close()"
CWD_RUN = ("subprocess.run([sys.executable, 'skills/sigma-loop/scripts/sources.py', '--help'], "
           "cwd=root, capture_output=True)")
ALL = ("loader", "subprocess", "open")


def test_loader_hook_records_the_script_and_drops_without_it(tmp_path):
    assert "skills/sigma-loop/scripts/red_green.py" in _probe(LOAD, ALL, tmp_path)
    assert "skills/sigma-loop/scripts/red_green.py" not in _probe(LOAD, ("subprocess", "open"), tmp_path)


def test_subprocess_hook_records_argv_scripts_and_drops_without_it(tmp_path):
    assert "skills/sigma-loop/scripts/loop.py" in _probe(RUN, ALL, tmp_path)
    assert "skills/sigma-loop/scripts/loop.py" not in _probe(RUN, ("loader", "open"), tmp_path)


def test_subprocess_hook_resolves_relative_argv_against_cwd(tmp_path):
    assert "skills/sigma-loop/scripts/sources.py" in _probe(CWD_RUN, ALL, tmp_path)


def test_open_hook_records_path_reads_and_drops_without_it(tmp_path):
    got = _probe(READ, ALL, tmp_path)
    assert "CHANGELOG.md" in got and "docs/output-contract.md" in got
    assert "CHANGELOG.md" not in _probe(READ, ("loader", "subprocess"), tmp_path)


def test_writes_outside_paths_temp_and_git_are_ignored(tmp_path):
    # A real file that exists on every platform and lies outside both the repository and pytest's temp
    # base (a Linux-only path such as /etc/hostname does not exist on macOS and made this fail there).
    import tempfile
    outside = pathlib.Path(tempfile.mkdtemp(prefix="dep-outside-")) / "outside.txt"
    outside.write_text("x")
    try:
        action = ("(pathlib.Path({t!r}) / 'a.txt').write_text('x'); open(pathlib.Path({t!r}) / 'a.txt').read()\n"
                  "        open({o!r}).read(); open(root / '.git/HEAD').read()\n"
                  "        open(root / 'CHANGELOG.md', 'rb').close()").format(t=str(tmp_path), o=str(outside))
        assert _probe(action, ALL, tmp_path) == ["CHANGELOG.md"]
    finally:
        shutil.rmtree(outside.parent, ignore_errors=True)


def test_append_mode_and_missing_files_are_not_reads(tmp_path):
    action = ("open(root / 'CHANGELOG.md', 'a').close()\n"
              "        try:\n            open(root / 'no_such_file.txt')\n"
              "        except FileNotFoundError:\n            pass")
    assert _probe(action, ALL, tmp_path) == []


def test_nothing_is_wrapped_when_the_variable_is_unset():
    code = ("import sys, builtins, io, subprocess, importlib.util\n"
            f"sys.path.insert(0, {str(TESTS)!r})\n"
            "before = (builtins.open, io.open, subprocess.Popen.__init__, importlib.util.spec_from_file_location)\n"
            "import _dep_recorder as r\n"
            "assert r.install_from_env('.', {}) is None\n"
            "assert before == (builtins.open, io.open, subprocess.Popen.__init__, importlib.util.spec_from_file_location)\n")
    assert subprocess.run([sys.executable, "-I", "-c", code]).returncode == 0


def test_merge_unions_parts_and_writes_the_documented_shape(tmp_path):
    out = tmp_path / "deps.json"
    (tmp_path / "deps.json.part.gw0").write_text(json.dumps({"version": 1, "files": {"tests/a.py": ["x.py"]}}))
    (tmp_path / "deps.json.part.gw1").write_text(json.dumps(
        {"version": 1, "files": {"tests/a.py": ["y.py", "x.py"], "tests/b.py": ["z.md"]}}))
    p = subprocess.run([sys.executable, str(ROOT / "tools/test_deps.py"), "merge", str(out)], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    d = json.loads(out.read_text())
    assert set(d) == {"version", "commit", "generated", "files"} and d["version"] == 1
    assert d["files"] == {"tests/a.py": ["x.py", "y.py"], "tests/b.py": ["z.md"]}
    assert not list(tmp_path.glob("deps.json.part.*"))


def test_merge_with_no_parts_refuses(tmp_path):
    p = subprocess.run([sys.executable, str(ROOT / "tools/test_deps.py"), "merge", str(tmp_path / "none.json")],
                       capture_output=True, text=True)
    assert p.returncode != 0 and "no parts" in p.stderr and not (tmp_path / "none.json").exists()


def test_help_exits_zero_with_a_usage_line_the_onboarding_control_accepts():
    """The README-usage control runs `--help` on every script a user guide names and needs exit 0 and a
    `usage` line (#2418); a bare unknown command still exits 2."""
    script = str(ROOT / "tools/test_deps.py")
    for flag in ("--help", "-h"):
        p = subprocess.run([sys.executable, script, flag], capture_output=True, text=True)
        assert p.returncode == 0 and "usage: " in p.stdout and "merge" in p.stdout, (flag, p)
    p = subprocess.run([sys.executable, script], capture_output=True, text=True)
    assert p.returncode == 2 and p.stdout == ""


def test_the_configuration_guide_spells_the_merge_gesture_from_the_installed_tree():
    """A user copies `<installed-sigma>/tools/test_deps.py merge <path>`; `tools/test_deps.py` alone only
    works inside Sigma's own checkout, which the onboarding control's readme-usage mode refuses (#2418)."""
    text = (ROOT / "docs/configuration.md").read_text(encoding="utf-8")
    assert "python3 <installed-sigma>/tools/test_deps.py merge <path>" in text
    assert "python3 tools/test_deps.py" not in text


def test_end_to_end_a_real_test_file_gets_its_edges(tmp_path):
    """The conftest wiring: a real test file run under the variable yields its script edge, via merge."""
    out = tmp_path / "deps.json"
    env = {**os.environ, "SIGMA_RECORD_TEST_DEPS": str(out)}
    p = subprocess.run([sys.executable, "-m", "pytest", "tests/test_sources.py", "-q", "-p", "no:cacheprovider",
                        "-x"], cwd=ROOT, env=env, capture_output=True, text=True)
    assert p.returncode == 0, p.stdout[-800:]
    subprocess.run([sys.executable, str(ROOT / "tools/test_deps.py"), "merge", str(out)], check=True, capture_output=True)
    files = json.loads(out.read_text())["files"]
    assert "skills/sigma-loop/scripts/sources.py" in files["tests/test_sources.py"]


def test_end_to_end_a_load_at_collection_time_is_attributed_to_the_module_being_collected(tmp_path):
    """tests/test_board_status_spelling.py loads sources.py at import time only, so its edge exists only if
    the conftest sets the current file while the module is collected (pytest_collectstart)."""
    out = tmp_path / "deps.json"
    env = {**os.environ, "SIGMA_RECORD_TEST_DEPS": str(out)}
    p = subprocess.run([sys.executable, "-m", "pytest", "tests/test_board_status_spelling.py", "--collect-only", "-q",
                        "-p", "no:cacheprovider"], cwd=ROOT, env=env, capture_output=True, text=True)
    assert p.returncode == 0, p.stdout[-800:]
    subprocess.run([sys.executable, str(ROOT / "tools/test_deps.py"), "merge", str(out)], check=True, capture_output=True)
    files = json.loads(out.read_text())["files"]
    assert "skills/sigma-loop/scripts/sources.py" in files["tests/test_board_status_spelling.py"]
