"""Not collected by the suite (the name has no test_ prefix). `tests/test_tmp_retention.py` runs it in a
subprocess, by path, to observe what the suite's conftest does with temp directories (#2046, #1868)."""
import os
import time
from pathlib import Path

import pytest


def _record(path):
    with open(os.environ["PROBE_RECORD"], "a", encoding="utf-8") as fh:
        fh.write(f"{os.environ.get('PROBE_ID', '0')} {path}\n")


def test_passes_with_planted_read_only_files(tmp_path):
    planted = tmp_path / "plant"
    (planted / "inner").mkdir(parents=True)
    (planted / "inner" / "ro.txt").write_text("x")
    (planted / "inner" / "ro.txt").chmod(0o444)
    (planted / "locked.txt").write_text("x")
    (planted / "locked.txt").chmod(0o000)
    (planted / "inner").chmod(0o555)
    planted.chmod(0o555)
    _record(tmp_path)


def test_shared_session_dir(tmp_path_factory):
    d = tmp_path_factory.mktemp("session_made")
    (d / "f").write_text("x")
    _record(d)


@pytest.mark.skipif(not os.environ.get("PROBE_FAIL"), reason="only the failure scenario")
def test_fails_and_keeps_its_dir(tmp_path):
    (tmp_path / "evidence.txt").write_text("kept")
    _record(tmp_path)
    assert False, "deliberate"


@pytest.mark.skipif(not os.environ.get("PROBE_SYNC"), reason="only the concurrency scenario")
def test_waits_for_the_other_run_then_checks_its_own_dir(tmp_path):
    (tmp_path / "mine.txt").write_text(os.environ["PROBE_ID"])
    _record(tmp_path)
    sync = Path(os.environ["PROBE_SYNC"])
    (sync / f"{os.environ['PROBE_ID']}.ready").write_text("")
    peers = int(os.environ.get("PROBE_PEERS", "2"))
    deadline = time.time() + 60
    while len(list(sync.glob("*.ready"))) < peers and time.time() < deadline:
        time.sleep(0.05)
    assert len(list(sync.glob("*.ready"))) == peers, "the other run never started"
    time.sleep(0.5)    # the other run's startup (and any pruning it does) has happened by now
    assert (tmp_path / "mine.txt").read_text() == os.environ["PROBE_ID"]


@pytest.mark.skipif(not os.environ.get("PROBE_PATCHED_OS"), reason="only the patched-os scenario")
def test_a_passing_test_with_os_patched_still_has_its_dir_removed(monkeypatch, tmp_path):
    """`monkeypatch` is requested BEFORE `tmp_path`, so it is undone AFTER pytest's own removal would run:
    the order that errored tests/test_parity_resources.py and tests/test_upkeep_landing.py (#2046)."""
    (tmp_path / "f").write_text("x")
    _record(tmp_path)

    def refuse(*a, **k):
        raise AssertionError("os was patched")
    monkeypatch.setattr(os, "open", refuse)
    monkeypatch.setattr(os, "unlink", refuse)
    monkeypatch.setattr(os, "replace", refuse)


@pytest.mark.skipif(not os.environ.get("PROBE_SIBLINGS"), reason="only the sibling-directory scenario")
@pytest.mark.parametrize("n", range(3))
def test_a_sibling_named_after_tmp_path_does_not_collide_with_the_next_test(tmp_path, n):
    """The shape of tests/test_redteam_blockers.py's `-outdir`: made without exist_ok beside tmp_path, and
    the next parametrization gets the same numbered name once the last one is removed (#2418)."""
    sibling = tmp_path.parent / (tmp_path.name + "-outdir")
    sibling.mkdir()
    (sibling / "f").write_text("x")
    _record(sibling)
