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


def _clean_env(**extra):
    """The environment for a pytest run started BY a test: the outer run's recorder variable, xdist worker
    identity and options must not reach it (#2404: the suite run with the recorder on leaked the variable)."""
    env = {k: v for k, v in os.environ.items()
           if k != "SIGMA_RECORD_TEST_DEPS" and not k.startswith("PYTEST_XDIST") and k != "PYTEST_ADDOPTS"}
    env.update(extra)
    return env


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


CLOBBER = ("import io, builtins\n"
           "        real = r._state.originals['open'][0]\n"
           "        io.open = builtins.open = real\n"
           "        acc = getattr(pathlib, '_NormalAccessor', None)\n"
           "        if acc is not None:\n            acc.open = staticmethod(real)\n"
           "        r.reassert()\n"
           "        (root / 'CHANGELOG.md').read_text()")


def test_reassert_restores_path_reads_after_a_replacement(tmp_path):
    # Control for the 3.10 accessor wrapper: reassert() must put it back (as a staticmethod), so read_text works.
    assert "CHANGELOG.md" in _probe(CLOBBER, ALL, tmp_path)


def test_uninstall_puts_pathlib_back(tmp_path):
    code = ("import sys, io, pathlib\n"
            f"sys.path.insert(0, {str(TESTS)!r})\n"
            "import _dep_recorder as r\n"
            "acc = getattr(pathlib, '_NormalAccessor', None)\n"
            "before = vars(acc)['open'] if acc is not None else None\n"
            f"r.install({str(ROOT)!r}, {str(tmp_path / 'o.json')!r})\n"
            "r.uninstall()\n"
            "assert acc is None or vars(acc)['open'] is before\n"
            f"assert pathlib.Path({str(ROOT / 'CHANGELOG.md')!r}).read_text()\n")
    p = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr


def test_writes_outside_paths_temp_and_git_are_ignored(tmp_path):
    # A real file that exists on every platform and lies outside both the repository and pytest's temp
    # base (a Linux-only path such as /etc/hostname does not exist on macOS and made this fail there).
    import tempfile
    outside = pathlib.Path(tempfile.mkdtemp(prefix="dep-outside-")) / "outside.txt"
    outside.write_text("x")
    # #2429: in a linked worktree `<root>/.git` is a file, so ask git for the real git directory.
    git_head = pathlib.Path(subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--absolute-git-dir"],
                                           capture_output=True, text=True, check=True).stdout.strip()) / "HEAD"
    try:
        action = ("(pathlib.Path({t!r}) / 'a.txt').write_text('x'); open(pathlib.Path({t!r}) / 'a.txt').read()\n"
                  "        open({o!r}).read(); open({g!r}).read()\n"
                  "        open(root / 'CHANGELOG.md', 'rb').close()").format(t=str(tmp_path), o=str(outside), g=str(git_head))
        assert _probe(action, ALL, tmp_path) == ["CHANGELOG.md"]
    finally:
        shutil.rmtree(outside.parent, ignore_errors=True)


def test_the_git_ignored_read_test_passes_in_a_linked_worktree(tmp_path):
    """#2429: the only proof of the linked-worktree path. In a worktree `<root>/.git` is a file, so a test that
    opens `<root>/.git/HEAD` raised NotADirectoryError. This builds a throwaway repository (never the checkout's),
    commits the recorder test and a stub CHANGELOG.md, adds a linked worktree, and runs that one test inside it."""
    import git_maintenance_support
    env = {k: v for k, v in _clean_env().items()
           if not k.startswith(("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_CONFIG"))}
    git_maintenance_support.disable_maintenance(env)
    main, linked = tmp_path / "main", tmp_path / "linked"
    (main / "tests").mkdir(parents=True)
    for name in ("test_dep_recorder.py", "_dep_recorder.py"):
        shutil.copy(TESTS / name, main / "tests" / name)
    (main / "CHANGELOG.md").write_text("stub\n")

    def git(*args, cwd=main):
        p = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                            "-c", "commit.gpgsign=false", *args], cwd=cwd, env=env, capture_output=True, text=True)
        assert p.returncode == 0, (args, p.stderr)

    git("init", "-q")
    git("add", "-A")
    git("commit", "-q", "-m", "fixture")
    git("worktree", "add", "-q", "--detach", str(linked))
    assert (linked / ".git").is_file()                    # the shape that broke the test
    node = "tests/test_dep_recorder.py::test_writes_outside_paths_temp_and_git_are_ignored"
    p = subprocess.run([sys.executable, "-m", "pytest", node, "-q", "-p", "no:cacheprovider", "-p", "no:xdist"],
                       cwd=linked, env=env, capture_output=True, text=True)
    assert p.returncode == 0, p.stdout[-1500:] + p.stderr[-500:]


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
    assert set(d) == {"version", "commit", "generated", "files", "dirs"} and d["version"] == 2 and d["dirs"] == {}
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
    # A file of at most 200 tests: the collection RSS guard exited 3 for tests/test_sources.py (330 tests) here
    # inside a large xdist worker, at a peak close to the worker's own (likely an inherited maxrss; not isolated).
    out = tmp_path / "deps.json"
    env = _clean_env(SIGMA_RECORD_TEST_DEPS=str(out))
    p = subprocess.run([sys.executable, "-m", "pytest", "tests/test_red_green_regression.py", "-q", "-p", "no:cacheprovider",
                        "-x"], cwd=ROOT, env=env, capture_output=True, text=True)
    assert p.returncode == 0, p.stdout[-800:]
    subprocess.run([sys.executable, str(ROOT / "tools/test_deps.py"), "merge", str(out)], check=True, capture_output=True)
    files = json.loads(out.read_text())["files"]
    assert "skills/sigma-loop/scripts/red_green.py" in files["tests/test_red_green_regression.py"]


def test_end_to_end_a_load_at_collection_time_is_attributed_to_the_module_being_collected(tmp_path):
    """tests/test_board_status_spelling.py loads sources.py at import time only, so its edge exists only if
    the conftest sets the current file while the module is collected (pytest_collectstart)."""
    out = tmp_path / "deps.json"
    env = _clean_env(SIGMA_RECORD_TEST_DEPS=str(out))
    p = subprocess.run([sys.executable, "-m", "pytest", "tests/test_board_status_spelling.py", "--collect-only", "-q",
                        "-p", "no:cacheprovider"], cwd=ROOT, env=env, capture_output=True, text=True)
    assert p.returncode == 0, p.stdout[-800:]
    subprocess.run([sys.executable, str(ROOT / "tools/test_deps.py"), "merge", str(out)], check=True, capture_output=True)
    files = json.loads(out.read_text())["files"]
    assert "skills/sigma-loop/scripts/sources.py" in files["tests/test_board_status_spelling.py"]


# ---- #2404: edges lost in a long run -------------------------------------------------------------------------

def _probe_process(tmp_path, out, body, worker="gw0"):
    """Run `body` in a fresh interpreter with the recorder installed over the repo; no `write_part` is called
    unless `body` calls it. Environment names the xdist worker, as a real worker's does."""
    code = textwrap.dedent(f"""
        import sys, os, pathlib
        sys.path.insert(0, {str(TESTS)!r})
        import _dep_recorder as r
        root = pathlib.Path({str(ROOT)!r})
        r.install(root, {str(out)!r})
    """) + textwrap.dedent(body)
    p = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, cwd=tmp_path,
                       env=_clean_env(PYTEST_XDIST_WORKER=worker))
    return p


def _merge(out, *flags):
    return subprocess.run([sys.executable, str(ROOT / "tools/test_deps.py"), "merge", str(out), *flags],
                          capture_output=True, text=True)


def test_a_process_killed_without_a_session_end_still_leaves_its_finished_files(tmp_path):
    """A `--timeout-method=thread` timeout calls os._exit: the old end-of-session write never ran, so a whole
    worker's edges were gone. Each finished test now reaches disk (flush at set_current(None))."""
    out = tmp_path / "deps.json"
    p = _probe_process(tmp_path, out, """
        r.set_current(str(root / 'tests/test_one.py'))
        open(root / 'CHANGELOG.md').close()
        r.set_current(None)
        r.set_current(str(root / 'tests/test_two.py'))
        open(root / 'docs/output-contract.md').close()
        os._exit(0)
    """)
    assert p.returncode == 0, p.stderr
    m = _merge(out)
    assert m.returncode == 0, m.stderr
    d = json.loads(out.read_text())["files"]
    assert d == {"tests/test_one.py": ["CHANGELOG.md"]}   # test_two was in flight when the process died


def test_two_processes_with_the_same_worker_name_do_not_replace_each_other(tmp_path):
    """A test that runs pytest in a subprocess inherits the output path, and a replaced xdist worker reuses a
    name: with one part file per worker name the later process replaced the earlier one's edges."""
    out = tmp_path / "deps.json"
    body = """
        r.set_current(str(root / 'tests/{t}.py'))
        open(root / '{f}').close()
        r.set_current(None)
        r.write_part()
    """
    assert _probe_process(tmp_path, out, body.format(t="test_a", f="CHANGELOG.md")).returncode == 0
    assert _probe_process(tmp_path, out, body.format(t="test_b", f="docs/output-contract.md")).returncode == 0
    assert _merge(out).returncode == 0
    assert json.loads(out.read_text())["files"] == {"tests/test_a.py": ["CHANGELOG.md"],
                                                    "tests/test_b.py": ["docs/output-contract.md"]}


def test_merge_names_a_test_file_that_ran_and_has_no_entry(tmp_path):
    out = tmp_path / "deps.json"
    (tmp_path / "deps.json.part.gw0-1").write_text(json.dumps(
        {"version": 1, "files": {"tests/a.py": ["x.py"]}, "ran": ["tests/a.py", "tests/lost.py"]}) + "\n")
    m = _merge(out)
    assert m.returncode == 0 and "tests/lost.py" in m.stderr and "tests/a.py" not in m.stderr, (m.stdout, m.stderr)
    assert "2 test files ran, 1 of them with no entry" in m.stdout
    assert json.loads(out.read_text())["files"] == {"tests/a.py": ["x.py"]}


def test_require_complete_fails_on_a_gap_but_still_writes_the_map(tmp_path):
    out = tmp_path / "deps.json"
    (tmp_path / "deps.json.part.gw0-1").write_text(json.dumps(
        {"version": 1, "files": {}, "ran": ["tests/lost.py"]}) + "\n")
    m = _merge(out, "--require-complete")
    assert m.returncode == 1 and "tests/lost.py" in m.stderr and out.exists()


def test_a_complete_run_reports_no_gap(tmp_path):
    out = tmp_path / "deps.json"
    (tmp_path / "deps.json.part.gw0-1").write_text(json.dumps(
        {"version": 1, "files": {"tests/a.py": ["x.py"]}, "ran": ["tests/a.py"]}) + "\n")
    m = _merge(out, "--require-complete")
    assert m.returncode == 0 and "WARNING" not in m.stderr and "0 of them with no entry" in m.stdout


def test_merge_drops_a_journal_line_cut_short_by_a_killed_process(tmp_path):
    out = tmp_path / "deps.json"
    good = json.dumps({"version": 1, "files": {"tests/a.py": ["x.py"]}, "ran": ["tests/a.py"]})
    (tmp_path / "deps.json.part.gw0-1").write_text(good + "\n" + '{"version":1,"files":{"tests/b')
    assert _merge(out).returncode == 0
    assert json.loads(out.read_text())["files"] == {"tests/a.py": ["x.py"]}


def test_merge_still_reads_a_single_document_part(tmp_path):
    out = tmp_path / "deps.json"
    (tmp_path / "deps.json.part.gw0").write_text(json.dumps({"version": 1, "files": {"tests/a.py": ["x.py"]}}, indent=1))
    assert _merge(out).returncode == 0
    assert json.loads(out.read_text())["files"] == {"tests/a.py": ["x.py"]}


def test_installing_from_the_environment_twice_keeps_the_recorded_edges_and_wraps_once(tmp_path):
    """#2404, the cause: tests/test_doctor_test_workers_2360.py executes tests/conftest.py a second time as a
    module, which calls install_from_env again. That used to replace the recorder state (every edge so far
    gone) and wrap Popen.__init__ of whatever class `subprocess.Popen` was at that moment."""
    out = tmp_path / "deps.json"
    p = _probe_process(tmp_path, out, """
        import subprocess
        env = {r.ENV: str(%r)}
        first = r.install_from_env(root, env)
        r.set_current(str(root / 'tests/test_one.py'))
        open(root / 'CHANGELOG.md').close()
        wrapped = subprocess.Popen.__init__
        second = r.install_from_env(root, env)
        assert second is first, "a second install replaced the recorder state"
        assert subprocess.Popen.__init__ is wrapped, "a second install wrapped Popen again"
        assert first.edges == {'tests/test_one.py': {'CHANGELOG.md'}}, first.edges
    """ % str(out))
    assert p.returncode == 0, p.stderr


def test_installing_for_a_different_output_path_starts_a_new_recording(tmp_path):
    p = _probe_process(tmp_path, tmp_path / "a.json", """
        a = r.install_from_env(root, {r.ENV: 'a.json'})
        b = r.install_from_env(root, {r.ENV: 'b.json'})
        assert b is not a and b.out == 'b.json' and r._state is b
    """)
    assert p.returncode == 0, p.stderr


def test_a_wrapper_replaced_mid_run_is_put_back_at_the_next_test(tmp_path):
    """#2404: tests/conftest.py executed a second time runs `_script_cache.install()`, which assigns the loader
    again and drops the recorder's wrapper; every later test file in that worker lost its loader edges."""
    out = tmp_path / "deps.json"
    p = _probe_process(tmp_path, out, """
        import importlib.util
        r.set_current(str(root / 'tests/test_one.py'))
        mine = importlib.util.spec_from_file_location
        importlib.util.spec_from_file_location = mine.__wrapped__ if hasattr(mine, '__wrapped__') else (lambda n, l=None, *a, **k: None)
        r.set_current(None)
        r.set_current(str(root / 'tests/test_two.py'))
        assert importlib.util.spec_from_file_location is mine, "the loader wrapper was not put back"
        importlib.util.spec_from_file_location('m', root / 'skills/sigma-loop/scripts/red_game.py')
        importlib.util.spec_from_file_location('m', root / 'skills/sigma-loop/scripts/red_green.py')
        assert r._state.edges == {'tests/test_two.py': {'skills/sigma-loop/scripts/red_green.py'}}, r._state.edges
    """)
    assert p.returncode == 0, p.stderr
