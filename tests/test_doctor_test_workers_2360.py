"""#2360: /sigma-doctor prints what `-n auto` will give on this machine: CPUs, the memory the test conftest reads,
and the worker count. The doctor does not import the conftest, so its copy of the arithmetic is pinned to the
conftest's own answer below, across the env that changes it. Each clause of the row's guard is broken on its own in the
PR's control run. Not measured: a machine other than the one the PR ran on."""
import importlib.util
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
D = ROOT / "skills" / "sigma-doctor" / "scripts" / "doctor.py"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _doctor():
    return _load("doctor_2360", D)


def _repo(tmp_path, conftest="def pytest_xdist_auto_num_workers(config):\n    return 1\n"):
    (tmp_path / ".sdlc").mkdir()
    if conftest is not None:
        (tmp_path / "tests").mkdir()
        (tmp_path / "tests" / "conftest.py").write_text(conftest)
    return str(tmp_path / ".sdlc")


@pytest.mark.parametrize("env", [
    {}, {"SIGMA_TEST_WORKER_MB": "500"}, {"SIGMA_TEST_WORKER_MB": "999999"},
    {"PYTEST_XDIST_AUTO_NUM_WORKERS": "1"}, {"PYTEST_XDIST_AUTO_NUM_WORKERS": "999"},
    {"PYTEST_XDIST_AUTO_NUM_WORKERS": "0"}, {"PYTEST_XDIST_AUTO_NUM_WORKERS": "x"},
    {"SIGMA_TEST_WORKER_MB": "500", "PYTEST_XDIST_AUTO_NUM_WORKERS": "2"},
])
def test_doctor_figure_equals_the_conftest_answer(monkeypatch, env):
    for k in ("SIGMA_TEST_WORKER_MB", "PYTEST_XDIST_AUTO_NUM_WORKERS"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    conf = _load("conftest_2360", ROOT / "tests" / "conftest.py")
    d = _doctor()
    cpus, ram, workers = d._test_worker_figures()
    assert ram == conf._ram_mb()
    assert workers == conf.pytest_xdist_auto_num_workers(None)


def test_row_names_all_three_figures_and_the_levers(tmp_path):
    d = _doctor()
    rows = d._test_worker_rows(_repo(tmp_path), env={"SIGMA_TEST_WORKER_MB": "1000"}, figures=(8, 16000, 4))
    assert len(rows) == 1 and rows[0]["ok"] is True
    n = rows[0]["name"]
    assert "-n auto = 4" in n and "8 CPUs" in n and "16000 MB" in n and "SIGMA_TEST_WORKER_MB=1000" in n


def test_row_shows_the_ceiling_only_when_set(tmp_path):
    d = _doctor()
    base = _repo(tmp_path)
    assert "PYTEST_XDIST_AUTO_NUM_WORKERS" not in d._test_worker_rows(base, env={}, figures=(8, 16000, 4))[0]["name"]
    assert "PYTEST_XDIST_AUTO_NUM_WORKERS=2" in d._test_worker_rows(
        base, env={"PYTEST_XDIST_AUTO_NUM_WORKERS": "2"}, figures=(8, 16000, 2))[0]["name"]


def test_no_row_without_a_conftest_that_sizes_auto(tmp_path):
    d = _doctor()
    assert d._test_worker_rows(_repo(tmp_path, conftest=None), env={}, figures=(8, 16000, 4)) == []


def test_no_row_for_a_conftest_that_does_not_size_auto(tmp_path):
    d = _doctor()
    assert d._test_worker_rows(_repo(tmp_path, conftest="import pytest\n"), env={}, figures=(8, 16000, 4)) == []


def test_unreadable_figures_never_raise(tmp_path):
    d = _doctor()
    def boom():
        raise OSError("x")
    d._test_worker_figures = boom
    assert d._test_worker_rows(_repo(tmp_path), env={}) == []
