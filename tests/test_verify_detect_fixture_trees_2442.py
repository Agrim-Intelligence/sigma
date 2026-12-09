"""#2442 cause 2: detection proposed `python3 -m pytest -q` for a repository whose `evals/golden` tree holds
deliberately broken fixtures with test-shaped names, so the proposed command exited 2 on collection errors.

Detection now adds `--ignore=<tree>` for a root-level fixture tree that holds test-named files, but only when real
tests exist elsewhere and the repository's own pytest config does not already say where tests are.
"""
import importlib.util
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("verify_detect", ROOT / "skills/sigma-init/scripts/verify_detect.py")
vd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vd)
PY = vd.python_command()


def write(root, rel, text="def test_x():\n    pass\n"):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)


def first(root):
    c = vd.detect(root)
    return c[0] if c else None


def test_a_deep_broken_fixture_tree_is_ignored_when_real_tests_exist(tmp_path):
    write(tmp_path, "tests/test_real.py")
    write(tmp_path, "evals/golden/T1/repo/test_intervals.py", "import missing_module\n")
    c = first(tmp_path)
    assert c["command"] == f"{PY} -m pytest -q --ignore=evals/golden"
    assert "evals/golden" in c["source"]


def test_every_named_fixture_tree_that_holds_test_files_is_ignored_in_name_order(tmp_path):
    write(tmp_path, "tests/test_real.py")
    write(tmp_path, "fixtures/a/test_f.py")
    write(tmp_path, "evals/golden/test_e.py")
    write(tmp_path, "golden/test_g.py")
    assert first(tmp_path)["command"] == f"{PY} -m pytest -q --ignore=evals/golden --ignore=fixtures --ignore=golden"


def test_real_tests_in_benchmarks_eval_or_bench_trees_stay_collected(tmp_path):
    write(tmp_path, "tests/test_real.py")
    for d in ("benchmarks", "bench", "eval", "evals", "fixture"):
        write(tmp_path, f"{d}/test_perf.py")
    assert first(tmp_path)["command"] == f"{PY} -m pytest -q"


def test_a_fixture_tree_without_test_named_files_adds_nothing(tmp_path):
    write(tmp_path, "tests/test_real.py")
    write(tmp_path, "evals/golden/run.py", "x = 1\n")
    assert first(tmp_path)["command"] == f"{PY} -m pytest -q"


def test_a_repository_whose_only_tests_are_in_a_fixture_named_tree_is_unchanged(tmp_path):
    write(tmp_path, "golden/test_only.py")
    assert first(tmp_path)["command"] == f"{PY} -m pytest -q"


def test_a_pytest_config_that_names_testpaths_is_unchanged(tmp_path):
    write(tmp_path, "tests/test_real.py")
    write(tmp_path, "evals/golden/T1/test_x.py")
    (tmp_path / "pytest.ini").write_text("[pytest]\ntestpaths = tests\n")
    assert first(tmp_path)["command"] == f"{PY} -m pytest -q"


def test_other_repository_shapes_keep_their_results(tmp_path):
    write(tmp_path, "tests/test_real.py")
    write(tmp_path, "tools/test_tool.py")                   # a real tree with a non-fixture name is never ignored
    (tmp_path / "go.mod").write_text("module x\n")
    assert [c["command"] for c in vd.detect(tmp_path)] == [f"{PY} -m pytest -q", "go test ./..."]


def test_the_ignoring_command_is_still_derivable_for_affected_only(tmp_path):
    write(tmp_path, "tests/test_real.py")
    write(tmp_path, "evals/golden/test_e.py")
    cmd = first(tmp_path)["command"]
    at = importlib.util.spec_from_file_location("affected_tests", ROOT / "skills/sigma-loop/scripts/affected_tests.py")
    mod = importlib.util.module_from_spec(at)
    at.loader.exec_module(mod)
    assert mod.derive(cmd) == cmd + " {files}"


def test_a_real_collection_of_the_proposed_command_has_no_errors(tmp_path):
    import subprocess, sys
    write(tmp_path, "tests/test_real.py")
    write(tmp_path, "evals/golden/T1/repo/test_bad.py", "import missing_module_2442\n")
    cmd = first(tmp_path)["command"].replace(PY, sys.executable, 1).replace(" -q", " -q --collect-only -p no:cacheprovider")
    p = subprocess.run(cmd.split(), cwd=tmp_path, capture_output=True, text=True)
    assert p.returncode == 0, p.stdout + p.stderr
    bare = subprocess.run([sys.executable, "-m", "pytest", "-q", "--collect-only", "-p", "no:cacheprovider"],
                          cwd=tmp_path, capture_output=True, text=True)
    assert bare.returncode == 2                              # the control: without the flag the fixture errors


def test_a_directory_name_with_shell_or_space_characters_never_reaches_the_command(tmp_path):
    write(tmp_path, "tests/test_real.py")
    write(tmp_path, "a b/golden/test_x.py")
    write(tmp_path, "x-y/golden/test_x.py")
    assert first(tmp_path)["command"] == f"{PY} -m pytest -q --ignore=x-y/golden"
