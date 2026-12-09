"""#2425: tests share one fake GraphQL budget across xdist workers. `tests/conftest.py` made ONE temp
SIGMA_RESOURCE_DIR per session and every worker inherited it, so one worker's recorded refusal in the per-account
bucket (gh_quota) held another worker's CLI ("GraphQL budget is spent"). Each worker now claims its own folder;
a caller-set folder is kept (#1939 guard: never this machine's real bucket); each process removes its own (#2046).

Controls run red once: the worker branch removed (the inherited-folder test and the real two-worker run fail),
and the caller-folder clause removed (the keep test fails).
"""
import os
import pathlib
import subprocess
import sys

import conftest
import pytest

TESTS = pathlib.Path(__file__).resolve().parent


def _made():
    made = []

    def make():
        made.append("/made/%d" % len(made))
        return made[-1]
    return made, make


def test_a_controller_makes_a_folder_and_records_it():
    env, (made, make) = {}, _made()
    assert conftest.claim_resource_dir(env, make) == "/made/0"
    assert env["SIGMA_RESOURCE_DIR"] == env[conftest._INHERITED_ENV] == "/made/0"


def test_a_worker_inheriting_the_controllers_folder_makes_its_own():
    env, (made, make) = {}, _made()
    conftest.claim_resource_dir(env, make)                 # the controller
    w1, w2 = dict(env, PYTEST_XDIST_WORKER="gw0"), dict(env, PYTEST_XDIST_WORKER="gw1")
    a, b = conftest.claim_resource_dir(w1, make), conftest.claim_resource_dir(w2, make)
    assert len({env["SIGMA_RESOURCE_DIR"], a, b}) == 3
    assert w1["SIGMA_RESOURCE_DIR"] == a and w2["SIGMA_RESOURCE_DIR"] == b


def test_a_caller_set_folder_is_kept_by_controller_and_worker():
    env, (made, make) = {"SIGMA_RESOURCE_DIR": "/theirs"}, _made()
    assert conftest.claim_resource_dir(env, make) is None
    worker = dict(env, PYTEST_XDIST_WORKER="gw0")
    assert conftest.claim_resource_dir(worker, make) is None
    assert worker["SIGMA_RESOURCE_DIR"] == "/theirs" and made == []


def test_a_run_never_uses_the_real_state_folder():
    """#1939: with nothing set, the folder is a fresh temp one, not the XDG state home."""
    env = {}
    mine = conftest.claim_resource_dir(env)
    try:
        assert pathlib.Path(mine).is_dir() and os.path.basename(mine).startswith("sigma-test-resource-")
        assert "XDG" not in mine
    finally:
        os.rmdir(mine)


def test_two_real_workers_do_not_share_a_folder(tmp_path):
    pytest.importorskip("xdist")
    (tmp_path / "test_probe.py").write_text(
        "import os, pathlib, time\n"
        "def _go(i):\n"
        "    d = os.environ['SIGMA_RESOURCE_DIR']\n"
        "    pathlib.Path(os.environ['PROBE_OUT'], os.environ['PYTEST_XDIST_WORKER']).write_text(d)\n"
        "    time.sleep(0.5)\n"
        "def test_a(): _go(0)\n"
        "def test_b(): _go(1)\n")
    out = tmp_path / "out"
    out.mkdir()
    env = {k: v for k, v in os.environ.items() if k not in ("SIGMA_RESOURCE_DIR", conftest._INHERITED_ENV)}
    env.update(PROBE_OUT=str(out), PYTHONPATH=str(TESTS), PYTHONDONTWRITEBYTECODE="1")
    r = subprocess.run([sys.executable, "-m", "pytest", "-p", "conftest", "-n", "2", "--dist", "each", "-q",
                        "--rootdir", str(tmp_path), "-c", os.devnull, str(tmp_path / "test_probe.py")],
                       capture_output=True, text=True, env=env, cwd=str(tmp_path))
    assert r.returncode == 0, (r.stdout[-1500:], r.stderr[-1500:])
    seen = {p.name: p.read_text() for p in out.iterdir()}
    assert set(seen) == {"gw0", "gw1"} and len(set(seen.values())) == 2, seen
    assert not any(os.path.exists(v) for v in seen.values()), "a worker left its folder behind (#2046)"
