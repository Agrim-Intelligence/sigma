"""#2430: the macOS CI jobs run 2 test workers and wrap pytest in the memory sampler. Parses ci.yml, no network.

Not measured here: the peak memory of a real macOS run. That comes from the next nightly's sampler line."""
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"
SAMPLER = ROOT / "tools" / "ci_mem_sampler.py"
RUNNER_MB = 7168            # GitHub's documented 7 GB for macos-latest (3 CPU)
WRAP = "python3 tools/ci_mem_sampler.py -- python -m pytest"


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def workers(per_mb, ram_mb=RUNNER_MB, cpus=3):
    """The count tests/conftest.py's hook answers for a machine of this size."""
    conftest = _load(ROOT / "tests" / "conftest.py", "conftest_under_test")
    conftest._ram_mb = lambda: ram_mb
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("SIGMA_TEST_WORKER_MB", str(per_mb))
        mp.delenv("PYTEST_XDIST_AUTO_NUM_WORKERS", raising=False)
        mp.setattr(os, "cpu_count", lambda: cpus)
        return conftest.pytest_xdist_auto_num_workers(None)


def steps(text, job, name_start):
    body = text.split("\n  %s:\n" % job, 1)[1]
    return body.split("- name: " + name_start, 1)[1].split("\n      - ", 1)[0]


def validate(text):
    nightly = text.split("\n  nightly:\n", 1)[1].split("\n  test-deps-merge:\n", 1)[0]
    n_step = steps(text, "nightly", "pytest (suite minus")
    assert 'SIGMA_TEST_WORKER_MB: "1700"' in n_step, "nightly pytest step must set SIGMA_TEST_WORKER_MB to 1700"
    assert WRAP in n_step, "nightly pytest must run under tools/ci_mem_sampler.py"
    assert "timeout-minutes: 75" in n_step
    full = text.split("\n  full:\n", 1)[1].split("\n  regression-control:\n", 1)[0]
    mac = full.split("- os: macos-latest", 1)[1].split("\n    steps:", 1)[0]
    assert 'worker_mb: "1700"' in mac, "the macOS cell of the full tier must carry worker_mb 1700"
    assert full.count("worker_mb:") == 1, "only the macOS cell may lower the per-worker figure"
    f_step = steps(text, "full", "pytest (full suite")
    assert "SIGMA_TEST_WORKER_MB: ${{ matrix.worker_mb || '2500' }}" in f_step, "full pytest step must read the cell's figure, default 2500"
    assert WRAP in f_step, "full pytest must run under tools/ci_mem_sampler.py"
    assert nightly.count("SIGMA_TEST_WORKER_MB") >= 1
    return True


def _broken(old, new):
    text = WORKFLOW.read_text(encoding="utf-8")
    assert old in text
    return text.replace(old, new, 1)


def test_macos_jobs_run_two_workers_under_the_sampler():
    assert validate(WORKFLOW.read_text(encoding="utf-8"))


def test_the_figure_gives_two_workers_where_the_default_gave_one():
    assert workers(2500) == 1, "the default per-worker figure must still reproduce the serial nightly"
    assert workers(1700) == 2
    assert workers(1700, ram_mb=16384, cpus=4) == 4, "the figure is a per-worker MB, not a count: bigger machines still scale"


@pytest.mark.parametrize("old,new,match", [
    ('SIGMA_TEST_WORKER_MB: "1700"', 'SIGMA_TEST_WORKER_MB: "2500"', "must set SIGMA_TEST_WORKER_MB"),
    ("python3 tools/ci_mem_sampler.py -- python -m pytest $(python3 tools/ci_shard.py ${{ matrix.shard }} 3",
     "python -m pytest $(python3 tools/ci_shard.py ${{ matrix.shard }} 3", "nightly pytest must run under"),
    ('worker_mb: "1700"', 'worker_mb: "2500"', "carry worker_mb 1700"),
    ("python3 tools/ci_mem_sampler.py -- python -m pytest $(python3 tools/ci_shard.py ${{ matrix.shard }} 6",
     "python -m pytest $(python3 tools/ci_shard.py ${{ matrix.shard }} 6", "full pytest must run under"),
    ("SIGMA_TEST_WORKER_MB: ${{ matrix.worker_mb || '2500' }}", "SIGMA_TEST_WORKER_MB: ${{ matrix.worker_mb }}", "read the cell's figure"),
    ("            cell: u310\n", '            cell: u310\n            worker_mb: "1700"\n', "only the macOS cell"),
])
def test_control_each_clause_broken_alone_is_rejected(old, new, match):
    with pytest.raises(AssertionError, match=match):
        validate(_broken(old, new))


# --- the sampler itself -------------------------------------------------------------------------------------

sampler = _load(SAMPLER, "ci_mem_sampler_under_test")


def test_tree_rss_sums_the_root_and_every_descendant_only():
    table = {10: (1, 100), 11: (10, 200), 12: (11, 400), 13: (1, 800), 14: (10, 50)}
    assert sampler.tree_rss(table, 10) == (750, 4)
    assert sampler.tree_rss(table, 13) == (800, 1)
    assert sampler.tree_rss(table, 99) == (0, 0)


def test_sampler_keeps_the_peak_and_the_lowest_free_memory():
    tables = iter([{5: (1, 1024)}, {5: (1, 4096), 6: (5, 2048)}, {5: (1, 1024)}])
    frees = iter([900, 300, 700])
    s = sampler.Sampler(5, 1, table_fn=lambda: next(tables), free_fn=lambda: next(frees))
    for _ in range(3):
        s.sample()
    assert (s.peak_kib, s.peak_procs, s.min_free) == (6144, 2, 300)
    assert "peak tree RSS 6 MB (2 processes at most), lowest available memory 300 MB" in s.summary(0)


def _run(*cmd):
    return subprocess.run([sys.executable, str(SAMPLER), "--interval", "0.1", "--", *cmd], capture_output=True, text=True, timeout=120)


def test_summary_prints_and_status_passes_through_when_the_command_fails():
    r = _run(sys.executable, "-c", "import sys; sys.exit(3)")
    assert r.returncode == 3
    assert "ci_mem_sampler: peak tree RSS" in r.stderr and "exit status 3" in r.stderr


def test_sampler_sees_a_grandchild_that_holds_memory():
    code = ("import subprocess, sys; subprocess.run([sys.executable, '-c', "
            "'x = bytearray(150 * 1024 * 1024); import time; time.sleep(1.5)'])")
    r = _run(sys.executable, "-c", code)
    assert r.returncode == 0
    peak = int(r.stderr.split("peak tree RSS ", 1)[1].split(" MB", 1)[0])
    assert peak >= 150, r.stderr


def test_no_command_is_a_usage_error_not_a_silent_pass():
    r = subprocess.run([sys.executable, str(SAMPLER)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 2 and "ci_mem_sampler.py [--interval" in r.stderr


def test_summary_prints_when_the_wrapper_is_terminated():
    import signal
    import time
    p = subprocess.Popen([sys.executable, str(SAMPLER), "--interval", "0.1", "--", sys.executable, "-c", "import time; time.sleep(60)"],
                         stderr=subprocess.PIPE, text=True)
    time.sleep(1.0)
    p.send_signal(signal.SIGTERM)
    _, err = p.communicate(timeout=60)
    assert "ci_mem_sampler: peak tree RSS" in err
