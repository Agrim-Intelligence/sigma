"""Temp-directory retention and per-run isolation of the suite (#2046, #1868).

Each scenario runs `tests/_probes/probe_tmp_retention.py` in a subprocess with its own TMPDIR, so what
the conftest does to temp directories is observed, not assumed. The probe records every directory it was
given. NOTE: root ignores file modes, so the read-only plant only bites as a non-root user (the controls for
the writable fix were run as one). Controls (each seen red by breaking the clause it names) are listed in the PR for these issues.
"""
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

import _tmp_retention as tr

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "tests" / "_probes" / "probe_tmp_retention.py"

pytestmark = pytest.mark.skipif(os.name == "nt", reason="the probe plants POSIX modes")


def _env(tmp, **extra):
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("PROBE_", "PYTEST_")) and k not in (tr.KEEP_ENV, "SIGMA_RESOURCE_DIR")}
    env.update(TMPDIR=str(tmp), PROBE_RECORD=str(tmp / "record.txt"), **extra)
    return env


def _run(tmp, *args, **extra):
    return subprocess.run([sys.executable, "-m", "pytest", str(PROBE), "-q", "-p", "no:cacheprovider", *args],
                          cwd=ROOT, env=_env(tmp, **extra), capture_output=True, text=True, timeout=180)


def _recorded(tmp):
    return [Path(line.split(" ", 1)[1]) for line in (tmp / "record.txt").read_text().splitlines()]


def _bases(tmp):
    return sorted(p for p in tmp.iterdir() if p.name.startswith(tr.BASE_PREFIX))


@pytest.fixture
def scratch(tmp_path):
    d = tmp_path / "t"
    d.mkdir()
    return d


def test_green_run_leaves_no_temp_directory_even_with_read_only_planted_files(scratch):
    r = _run(scratch)
    assert r.returncode == 0, r.stdout + r.stderr
    recorded = _recorded(scratch)
    assert len(recorded) == 2
    assert not any(p.exists() for p in recorded)
    assert _bases(scratch) == []
    assert not list(scratch.glob("pytest-of-*"))
    assert not list(scratch.glob("sigma-test-resource-*")), "the suite's resource dir was left behind"


def test_a_passed_tests_dir_is_removed_at_its_teardown_not_only_at_session_end(scratch):
    r = _run(scratch, PROBE_FAIL="1")
    assert r.returncode == 1, r.stdout + r.stderr
    passed = [p for p in _recorded(scratch) if "planted" in p.name]
    assert passed and not any(p.exists() for p in passed)


def test_a_sibling_named_after_a_passed_tests_dir_is_removed_with_it(scratch):
    """#2418: the numbered name is reused once the dir is removed, so `<name>-outdir` must go too."""
    r = _run(scratch, "-k", "sibling", PROBE_SIBLINGS="1")
    assert r.returncode == 0, r.stdout + r.stderr
    recorded = _recorded(scratch)
    assert len(recorded) == 3 and not any(p.exists() for p in recorded)


def test_remove_siblings_matches_the_name_alone_and_never_a_digit_neighbour(tmp_path):
    base = tmp_path / "base"
    base.mkdir()
    me = base / "test_x_1"
    me.mkdir()
    (base / "test_x_1-out").mkdir()
    (base / "leak-test_x_1.md").write_text("x")
    (base / "test_x_10").mkdir()
    (base / "test_x_10-out").mkdir()
    (base / "other").mkdir()
    assert sorted(tr.remove_siblings(me)) == ["leak-test_x_1.md", "test_x_1-out"]
    assert sorted(p.name for p in base.iterdir()) == ["other", "test_x_1", "test_x_10", "test_x_10-out"]


def test_a_failed_tests_dir_is_kept_and_a_person_can_delete_it(scratch):
    r = _run(scratch, PROBE_FAIL="1")
    assert r.returncode == 1, r.stdout + r.stderr
    kept = [p for p in _recorded(scratch) if p.name.startswith("test_fails_and_keeps")]
    assert len(kept) == 1 and (kept[0] / "evidence.txt").read_text() == "kept"
    assert "kept under" in r.stdout
    assert len(_bases(scratch)) == 1
    # the passed test's directory is gone (a session-scoped mktemp dir is kept with a failed run's base)
    assert not any(p.exists() for p in _recorded(scratch) if "planted" in p.name)
    subprocess.run(["rm", "-rf", str(_bases(scratch)[0])], check=True)


def test_two_concurrent_runs_keep_their_own_directories(scratch):
    sync = scratch / "sync"
    sync.mkdir()
    procs = [subprocess.Popen([sys.executable, "-m", "pytest", str(PROBE), "-q", "-p", "no:cacheprovider",
                               "-k", "waits_for"], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, env=_env(scratch, PROBE_SYNC=str(sync), PROBE_ID=str(i)))
             for i in (1, 2)]
    outs = [p.communicate(timeout=180)[0] for p in procs]
    assert [p.returncode for p in procs] == [0, 0], "\n".join(outs)
    parents = {p.parent for p in _recorded(scratch)}
    assert len(parents) == 2, parents          # two distinct bases, so neither can prune the other
    # Measured, not assumed: against pytest's default shared `pytest-of-<user>` root, six concurrent runs with
    # retention 1 did NOT lose a directory (pytest's .lock files protect a live base), so #1868's pruning
    # hypothesis is unconfirmed; what this pins is that no run shares that root any more.
    assert all(p.parent.parent == scratch and p.parent.name.startswith(tr.BASE_PREFIX) for p in _recorded(scratch))
    assert _bases(scratch) == []               # and each removed only its own


def test_a_passed_test_with_os_functions_patched_neither_errors_nor_keeps_its_dir(scratch):
    """The removal runs after the test's fixtures are undone: `os.open`/`os.unlink` patched (as the suite's
    own tests do) must not break `shutil.rmtree` (it passes `dir_fd=` to `os.open`) at teardown."""
    r = _run(scratch, "-k", "os_patched", PROBE_PATCHED_OS="1")
    assert r.returncode == 0, r.stdout + r.stderr
    (path,) = _recorded(scratch)
    assert not path.exists() and _bases(scratch) == []


def test_keep_env_keeps_every_directory(scratch):
    r = _run(scratch, **{tr.KEEP_ENV: "1"})
    assert r.returncode == 0, r.stdout + r.stderr
    assert all(p.exists() for p in _recorded(scratch))
    for b in _bases(scratch):
        tr.force_rmtree(b)


def test_an_explicit_basetemp_is_honoured_and_not_removed(scratch):
    mine = scratch / "mine"
    r = _run(scratch, f"--basetemp={mine}")
    assert r.returncode == 0, r.stdout + r.stderr
    assert mine.is_dir() and _bases(scratch) == []


def test_force_rmtree_removes_read_only_and_unreadable_trees(tmp_path):
    d = tmp_path / "a" / "b"
    d.mkdir(parents=True)
    (d / "f").write_text("x")
    (d / "f").chmod(0o000)
    d.chmod(0o000)
    (tmp_path / "a").chmod(0o555)
    assert tr.force_rmtree(tmp_path / "a")
    assert not (tmp_path / "a").exists()


def test_prune_removes_only_our_stale_bases(tmp_path):
    old = tmp_path / (tr.BASE_PREFIX + "old")
    new = tmp_path / (tr.BASE_PREFIX + "new")
    other = tmp_path / "unrelated-old"
    for d in (old, new, other):
        d.mkdir()
    long_ago = time.time() - 30 * 86400
    for d in (old, other):
        os.utime(d, (long_ago, long_ago))
    assert tr.prune_stale_bases(root=str(tmp_path)) == [old.name]
    assert not old.exists() and new.exists() and other.exists()


def test_a_green_run_under_xdist_workers_also_leaves_nothing(scratch):
    pytest.importorskip("xdist")
    r = _run(scratch, "-n", "2")
    assert r.returncode == 0, r.stdout + r.stderr
    assert not any(p.exists() for p in _recorded(scratch))
    assert _bases(scratch) == []


def test_a_failed_run_under_xdist_keeps_only_directories_with_content(scratch):
    pytest.importorskip("xdist")
    r = _run(scratch, "-n", "2", PROBE_FAIL="1")
    assert r.returncode == 1, r.stdout + r.stderr
    (base,) = _bases(scratch)
    empty = [p for p in base.rglob("*") if p.is_dir() and not any(p.iterdir())]
    assert empty == [], empty
    assert any(p.name == "evidence.txt" for p in base.rglob("*"))
    tr.force_rmtree(base)
