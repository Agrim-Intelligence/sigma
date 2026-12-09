"""#2445: one answer for the test-worker count. /sigma-doctor's worker line shows the figure verify will use under the
resource guard (the grant ceiling, `cpus - ceil(cpus/8)`) beside the memory-derived figure, and the grant rows do not
call a `-n auto` verify command that runs through a conftest honouring PYTEST_XDIST_AUTO_NUM_WORKERS a command that
ignores the grant. The worker formula and the grant are unchanged. Not measured: a real `loop.py verify` run."""
import importlib.util
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from test_resource_verify_1601 import env  # noqa: E402,F401  (fixture)

ROOT = pathlib.Path(__file__).resolve().parent.parent
D = ROOT / "skills" / "sigma-doctor" / "scripts" / "doctor.py"
RV = ROOT / "skills" / "sigma-loop" / "scripts" / "resource_verify.py"
HONOURS = ("def pytest_xdist_auto_num_workers(config):\n"
           "    import os\n    return int(os.environ.get('PYTEST_XDIST_AUTO_NUM_WORKERS', '9'))\n")
BLIND = "def pytest_xdist_auto_num_workers(config):\n    return 4\n"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _repo(tmp_path, conftest=HONOURS):
    (tmp_path / ".sdlc").mkdir()
    if conftest is not None:
        (tmp_path / "tests").mkdir()
        (tmp_path / "tests" / "conftest.py").write_text(conftest)
    return str(tmp_path / ".sdlc")


def test_worker_line_shows_grant_ceiling_next_to_memory_figure(tmp_path):
    d = _load("doctor_2445", D)
    name = d._test_worker_rows(_repo(tmp_path), env={"SIGMA_TEST_WORKER_MB": "1900"},
                               figures=(4, 15410, 4), grant=3)[0]["name"]
    assert "-n auto = 3" in name and "memory-derived 4" in name and "grant ceiling 3" in name, name


def test_worker_line_is_unchanged_when_the_grant_is_not_lower(tmp_path):
    d = _load("doctor_2445", D)
    sdlc = _repo(tmp_path)
    for grant in (None, 4, 8):
        name = d._test_worker_rows(sdlc, env={}, figures=(8, 16000, 4), grant=grant)[0]["name"]
        assert "-n auto = 4" in name and "grant ceiling" not in name, name


def test_a_lower_memory_figure_wins_over_a_higher_grant(tmp_path):
    d = _load("doctor_2445", D)
    name = d._test_worker_rows(_repo(tmp_path), env={}, figures=(8, 4000, 1), grant=7)[0]["name"]
    assert "-n auto = 1" in name and "grant ceiling" not in name, name


def test_runner_reads_ceiling_only_through_a_conftest_that_honours_it(tmp_path):
    rv = _load("rv_2445", RV)
    _repo(tmp_path)
    assert rv.runner_reads_ceiling("python3 -m pytest -n auto -q", str(tmp_path)) is True
    assert rv.runner_reads_ceiling("python3 -m pytest -q", str(tmp_path)) is False        # no -n auto
    assert rv.runner_reads_ceiling("python3 -m pytest -n 4", str(tmp_path)) is False       # a literal count
    assert rv.runner_reads_ceiling("pytest -n auto -n 4", str(tmp_path)) is False          # a literal count wins
    blind = tmp_path / "b"
    blind.mkdir()
    _repo(blind, BLIND)
    assert rv.runner_reads_ceiling("pytest -n auto", str(blind)) is False                  # conftest ignores it
    nohook = tmp_path / "n"
    nohook.mkdir()
    _repo(nohook, "# reads PYTEST_XDIST_AUTO_NUM_WORKERS somewhere else\n")
    assert rv.runner_reads_ceiling("pytest -n auto", str(nohook)) is False                 # no sizing hook
    bare = tmp_path / "c"
    bare.mkdir()
    _repo(bare, None)
    assert rv.runner_reads_ceiling("pytest -n auto", str(bare)) is False


def test_verify_grant_rows_accept_auto_through_a_honouring_conftest(tmp_path):
    d = _load("doctor_2445", D)
    root = tmp_path
    _repo(root)
    cmd = "python3 -m pytest -n auto -q"
    assert d._verify_reads_grant(cmd, str(root)) is True
    assert d._verify_reads_grant("python3 -m pytest -q", str(root)) is False
    assert d._verify_reads_grant("pytest -n 4", str(root)) is False
    blind = root / "b"
    blind.mkdir()
    _repo(blind, BLIND)
    assert d._verify_reads_grant(cmd, str(blind)) is False


def test_doctor_does_not_call_auto_over_when_the_conftest_reads_the_ceiling(tmp_path):
    d = _load("doctor_2445", D)
    _repo(tmp_path)
    for body, ok in ((HONOURS, True), (BLIND, False)):
        (tmp_path / "tests" / "conftest.py").write_text(body)
        cfg = {"verify": {"command": "python3 -m pytest -n auto -q"}, "resource": {"mode": "auto"}}
        rows = d._resource_rows(cfg, str(tmp_path / ".sdlc"), env={})
        by = {r["name"].split(":")[0] + ":" + r["name"].split(":")[1][:8]: r for r in rows}
        verify = [r for r in rows if r["name"].startswith("resource verify workers")]
        grant = [r for r in rows if r["name"].startswith("resource verify grant")]
        if not rows:                                 # platform without a readable sampler: nothing to assert
            return
        assert bool(verify) and verify[0]["ok"] is ok, rows
        assert (not grant) is ok, rows


def _runtime_stderr(env, tmp_path, monkeypatch, capfd, conftest):
    from test_resource_ring_poison_2297 import sleepers_only
    (tmp_path / "tests").mkdir(exist_ok=True)
    (tmp_path / "tests" / "conftest.py").write_text(conftest)
    monkeypatch.setattr(env.lease, "take_footprint", sleepers_only)
    out = env.run("verify", "sleep 1 & sleep 1 & sleep 1 & wait # -n auto", str(tmp_path), 30, "g1",
                  config={"max_verify_workers": 1}, sample_gap=0.05)
    assert out.grant_ignored and "WORKER-GRANT-IGNORED" in (env.state / "events.jsonl").read_text()   # detection kept
    return capfd.readouterr().err


def test_runtime_warning_for_auto_through_honouring_conftest_does_not_claim_unlowered_workers(
        env, tmp_path, monkeypatch, capfd):
    err = _runtime_stderr(env, tmp_path, monkeypatch, capfd, HONOURS)
    assert "WORKER-GRANT-IGNORED" in err and "likely test subprocesses" in err and "make the verify command" not in err


def test_runtime_warning_keeps_the_old_advice_without_a_honouring_conftest(env, tmp_path, monkeypatch, capfd):
    err = _runtime_stderr(env, tmp_path, monkeypatch, capfd, BLIND)
    assert "make the verify command read" in err and "likely test subprocesses" not in err
