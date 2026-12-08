"""#2359: `-n auto` = max(1, min(cpu_count, _ram_mb() // 2 // per)), per = SIGMA_TEST_WORKER_MB (default 2500).
Measured: a whole-suite run at 4 workers in a 4 CPU / 16 GB container peaked at 2,456 MB for the worst worker's
process tree and 6,337 MB in total. Not measured: PSS, or any machine other than that container."""
import conftest
import pytest


@pytest.fixture
def machine(monkeypatch):
    monkeypatch.delenv("SIGMA_TEST_WORKER_MB", raising=False)
    monkeypatch.delenv("PYTEST_XDIST_AUTO_NUM_WORKERS", raising=False)

    def set_(cpus, ram):
        monkeypatch.setattr(conftest, "_ram_mb", lambda: ram)
        monkeypatch.setattr(conftest.os, "cpu_count", lambda: cpus)
        return monkeypatch
    return set_


@pytest.mark.parametrize("cpus,ram,want", [(4, 15600, 3), (14, 24576, 4), (3, 7168, 1), (1, 99999, 1), (2, 1000, 1)])
def test_the_measured_machines(machine, cpus, ram, want):
    machine(cpus, ram)
    assert conftest.pytest_xdist_auto_num_workers(None) == want


def test_every_worker_peaking_at_once_fits_in_half_of_memory(machine):
    for ram in (4096, 7168, 15600, 24576, 65536):
        machine(64, ram)
        assert conftest.pytest_xdist_auto_num_workers(None) * 2456 <= max(ram // 2, 2456)


def test_the_cpu_count_caps(machine):
    machine(2, 65536)
    assert conftest.pytest_xdist_auto_num_workers(None) == 2


def test_the_override_still_sets_the_per_worker_figure(machine):
    m = machine(16, 24000)
    m.setenv("SIGMA_TEST_WORKER_MB", "1000")
    assert conftest.pytest_xdist_auto_num_workers(None) == 12


def test_the_ceiling_only_lowers(machine):
    m = machine(14, 24576)
    m.setenv("PYTEST_XDIST_AUTO_NUM_WORKERS", "2")
    assert conftest.pytest_xdist_auto_num_workers(None) == 2
    m.setenv("PYTEST_XDIST_AUTO_NUM_WORKERS", "99")
    assert conftest.pytest_xdist_auto_num_workers(None) == 4


def test_the_old_formula_would_fail_the_targets(machine):
    """Arithmetic note only (never calls the conftest, cannot go red itself): the pre-#2359 formula gives 1 and 3 on two
    of the machines; the parametrized cases above are the controls."""
    old = lambda cpus, ram: max(1, min(cpus, ram // 4 // 2000))
    assert old(4, 15600) == 1 != 3 and old(14, 24576) == 3 != 4
