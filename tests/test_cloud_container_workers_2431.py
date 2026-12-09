"""#2431: SIGMA_TEST_WORKER_MB=1900 in Sigma's own 4 CPU / 16 GB cloud container gives 4 workers under `-n auto`;
the default (2500) stays 3 and no other machine changes. Measured 8 Dec 2026: 4 workers, 52.5 min, worst worker
2,456 MB, 6,337 MB total. The variable lives in the cloud environment's settings, so docs/cloud-sessions.md is the
deliverable and the last tests pin it."""
import pathlib
import re

import conftest
import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent


@pytest.fixture
def machine(monkeypatch):
    monkeypatch.delenv("SIGMA_TEST_WORKER_MB", raising=False)
    monkeypatch.delenv("PYTEST_XDIST_AUTO_NUM_WORKERS", raising=False)

    def set_(cpus, ram, per=None):
        monkeypatch.setattr(conftest, "_ram_mb", lambda: ram)
        monkeypatch.setattr(conftest.os, "cpu_count", lambda: cpus)
        if per is not None:
            monkeypatch.setenv("SIGMA_TEST_WORKER_MB", str(per))
        return conftest.pytest_xdist_auto_num_workers(None)
    return set_


def test_the_container_gets_four_with_the_variable(machine):
    assert machine(4, 15600, per=1900) == 4


def test_the_container_default_is_still_three(machine):
    assert machine(4, 15600) == 3


def test_the_default_for_other_machines_is_unchanged(machine):
    assert [machine(c, r) for c, r in [(14, 24576), (3, 7168), (1, 99999)]] == [4, 1, 1]


def test_a_smaller_container_with_the_variable_still_gets_fewer(machine):
    assert machine(4, 7168, per=1900) == 1


def test_the_cpu_count_still_caps_with_the_variable(machine):
    assert machine(2, 65536, per=1900) == 2


def test_four_workers_at_the_measured_total_fit_half_of_memory():
    """6,337 MB measured in total for 4 workers; half of the container's 15,600 MB is 7,800."""
    assert 6337 <= 15600 // 2


def _section():
    text = (ROOT / "docs" / "cloud-sessions.md").read_text()
    m = re.search(r"## Four test workers in a 4 CPU / 16 GB container \(#2431\)\n(.*?)\n## ", text, re.S)
    assert m, "docs/cloud-sessions.md lost the #2431 section"
    return m.group(1)


def test_the_doc_names_the_exact_variable_and_value():
    assert re.search(r"^SIGMA_TEST_WORKER_MB=1900$", _section(), re.M)


def test_the_doc_cites_the_measurement():
    s = _section()
    assert "8 Dec 2026" in s and "2,456" in s and "6,337" in s


def test_the_setup_script_does_not_export_it():
    """The section says setup.sh cannot reach the session; the script must not pretend to."""
    assert "SIGMA_TEST_WORKER_MB" not in (ROOT / "tools" / "cloud" / "setup.sh").read_text()


def test_the_conftest_default_is_not_changed():
    assert 'os.environ.get("SIGMA_TEST_WORKER_MB", "2500")' in (ROOT / "tests" / "conftest.py").read_text()
