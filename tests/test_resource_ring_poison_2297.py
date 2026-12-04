"""#2297 - a verify that ignores the worker grant must not poison the cost ring or hold later verifies forever.

No model call, no network. Machine: the faked 16 GiB, 8-cpu one of test_resource_verify_1601 (reserve 3.2 GiB, share
cap 9.6 GiB). Controls (break one clause alone, see red) are named in each docstring and were run before the code was
trusted. UNMEASURED: the real 8 GB macOS laptop in the issue; only the faked machine was run.
"""
import json
import os
import subprocess
import sys

import pytest

from test_resource_verify_1601 import GIB, SCRIPTS, _restore_guard_modules, env  # noqa: F401  (fixtures)


def sleepers_only(pid):
    """A fake footprint: 1 GiB for each `sleep` (the stand-in workers), nothing for the shell, `ps` or the runner."""
    try:
        with open("/proc/%d/comm" % pid) as fh:
            name = fh.read()
    except OSError:                                    # no /proc (macOS): ask `ps`; a gone pid prints nothing
        name = subprocess.run(["ps", "-o", "comm=", "-p", str(pid)], capture_output=True, text=True,
                              timeout=10).stdout
    return (GIB, 0) if os.path.basename(name.strip()) == "sleep" else (0, 0)


def write_ring(env, **rings):
    env.state.mkdir(parents=True, exist_ok=True)
    (env.state / "observed.json").write_text(json.dumps(rings))


def read_ring(env):
    return json.loads((env.state / "observed.json").read_text())


# ------------------------------------------------------------------------------------------ ask 4: reset verb
def test_reset_drops_the_verify_rings_and_keeps_other_kinds(env):
    """Control: dropping `verify_run` / `verify_run_w` from the key set leaves them behind and turns this red."""
    write_ring(env, verify=[1], verify_run=[2], verify_run_w=[1], session=[5], goal=[7])
    assert env.lease.reset("verify") == ["verify", "verify_run", "verify_run_w"]
    assert read_ring(env) == {"session": [5], "goal": [7]}


def test_reset_on_an_empty_state_folder_is_a_no_op(env):
    assert env.lease.reset("verify") == []


def test_reset_cli_gesture_from_the_issue(env, tmp_path):
    """The documented gesture: `resource_lease.py reset --kind verify`."""
    write_ring(env, verify=[3 * GIB], verify_run=[3 * GIB])
    done = subprocess.run([sys.executable, str(SCRIPTS / "resource_lease.py"), "reset", "--kind", "verify"],
                          capture_output=True, text=True, cwd=str(tmp_path),
                          env={"SIGMA_RESOURCE_DIR": str(env.state), "PATH": "/usr/bin:/bin"})
    assert done.returncode == 0, done.stderr
    assert "verify" in done.stdout and read_ring(env) == {}


# ------------------------------------------------------------------------------------------ ask 2: never hold forever
def _hold_then_retry(env, available, later, ring_gib, config=None):
    write_ring(env, verify=[ring_gib * GIB] * 5)
    env.box["available"] = int(available * GIB)
    first = env.lease.admit("verify", 7, "r", "g1", config=config, now=1000.0)
    second = env.lease.admit("verify", 7, "r", "g1", config=config, now=1000.0 + later)
    return first, second


def test_a_hold_on_a_ring_the_machine_can_never_satisfy_falls_back_after_the_bound(env):
    """7 GiB cost + 3.2 GiB reserve > 9.6 GiB share cap, held 20 minutes (bound default 10).
    Controls: dropping the age clause admits on the FIRST call (red on the first assert); dropping the
    unsatisfiable clause makes the next test red."""
    first, second = _hold_then_retry(env, available=9, later=20 * 60, ring_gib=7)
    assert isinstance(first, env.lease.Hold) and "below one verify unit" in first.reason
    assert not isinstance(second, env.lease.Hold) and second.n >= 1
    events = (env.state / "events.jsonl").read_text()
    assert "cold_fallback" in events


def test_a_satisfiable_ring_keeps_holding_however_long(env):
    """3 GiB + 3.2 GiB reserve fits under the 9.6 GiB cap: memory is just busy, so it is a real hold."""
    _, second = _hold_then_retry(env, available=5, later=3 * 3600, ring_gib=3)
    assert isinstance(second, env.lease.Hold)


def test_an_unsatisfiable_ring_held_less_than_the_bound_still_holds(env):
    _, second = _hold_then_retry(env, available=9, later=5 * 60, ring_gib=7)
    assert isinstance(second, env.lease.Hold)


def test_the_bound_follows_hold_alert_minutes(env):
    _, second = _hold_then_retry(env, available=9, later=5 * 60, ring_gib=7, config={"hold_alert_minutes": 3})
    assert not isinstance(second, env.lease.Hold)


def test_the_hold_line_names_the_reserve(env):
    """Ask 3, the visible half: the user sees the reserve they are up against."""
    first, _ = _hold_then_retry(env, available=9, later=1, ring_gib=7)
    assert "reserve %d" % (int(16 * GIB * 0.20)) in first.reason


# ------------------------------------------------------------------------------------------ addendum: regrow
def test_a_ring_learned_from_one_worker_runs_grows_past_one(env):
    """Addendum: 1-worker runs have peak ~ cost, so the whole-run cap pinned n at 1 for ever.
    Control: restoring the old cap (no `2 * workers` term) grants 1 and turns this red."""
    write_ring(env, verify=[GIB] * 3, verify_run=[GIB] * 3, verify_run_w=[1, 1, 1])
    env.box["available"] = 12 * GIB
    assert env.lease.admit("verify", 7, "r", "g1").n == 2


def test_growth_continues_from_the_worker_count_that_was_run(env):
    write_ring(env, verify=[GIB] * 3, verify_run=[4 * GIB] * 3, verify_run_w=[4, 4, 4])
    env.box["available"] = 12 * GIB
    assert env.lease.admit("verify", 7, "r", "g1").n == 7


def test_a_ring_without_worker_counts_keeps_the_old_cap(env):
    """A ring written before this change has no `verify_run_w`: the old whole-run cap applies, unchanged."""
    write_ring(env, verify=[GIB] * 3, verify_run=[GIB] * 3)
    env.box["available"] = 12 * GIB
    assert env.lease.admit("verify", 7, "r", "g1").n == 1


# ------------------------------------------------------------------------------------------ ask 1: grant ignored
def test_a_verify_that_ignores_the_grant_records_per_worker_cost_and_warns(env, tmp_path, monkeypatch):
    """The script runs 3 sizeable processes though 1 worker was granted. The ring must hold peak // 3, not the whole
    peak. Controls: not recording `procs` from the meter leaves peak // 1 in the ring (red); not warning leaves
    `grant_ignored` empty (red)."""
    monkeypatch.setattr(env.lease, "take_footprint", sleepers_only)
    out = env.run("verify", "sleep 1 & sleep 1 & sleep 1 & wait", str(tmp_path), 30, "g1",
                  config={"max_verify_workers": 1}, sample_gap=0.05)
    assert out.workers == 1 and out.hold is None
    ring = read_ring(env)
    assert out.peak >= 3 * GIB and ring["verify"][-1] <= out.peak // 3 + 1
    assert out.grant_ignored and out.grant_ignored > 2
    assert "WORKER-GRANT-IGNORED" in (env.state / "events.jsonl").read_text()


def test_a_verify_that_obeys_the_grant_is_not_flagged(env, tmp_path, monkeypatch):
    monkeypatch.setattr(env.lease, "take_footprint", sleepers_only)
    out = env.run("verify", "sleep 1", str(tmp_path), 30, "g1", config={"max_verify_workers": 1}, sample_gap=0.05)
    assert out.hold is None and not out.grant_ignored


@pytest.mark.parametrize("state,kind", [("hold", "goal"), ("open", "verify")])
def test_only_a_standing_verify_hold_counts_toward_the_bound(env, state, kind):
    """A stale `since` from another kind's hold, or from a hold that already ended, is not a verify held 20 minutes.
    Controls: breaking the `state == "hold"` clause alone turns the second case red; breaking the `kind == "verify"`
    clause alone turns the first red."""
    write_ring(env, verify=[7 * GIB] * 5)
    (env.state / "last.json").write_text(json.dumps({"state": state, "kind": kind, "since": 1.0}))
    env.box["available"] = 9 * GIB
    assert isinstance(env.lease.admit("verify", 7, "r", "g1", now=5000.0), env.lease.Hold)


# ------------------------------------------------------------------------------------------ ask 1: doctor
def _doctor():
    import importlib.util
    spec = importlib.util.spec_from_file_location("doctor_2297", SCRIPTS.parent.parent / "sigma-doctor" / "scripts" / "doctor.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["doctor_2297"] = module
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("command,script,flagged", [
    ("bash verify.sh", "pytest -n 4", True),
    ("bash verify.sh", "pytest -n ${SIGMA_VERIFY_WORKERS:-1}", False),
    ("pytest -n {workers}", None, False),
    ("SIGMA_VERIFY_WORKERS=2 make test", None, False),
    ("make test", None, True),
])
def test_doctor_flags_a_verify_command_that_never_reads_the_grant(tmp_path, command, script, flagged):
    """The documented gesture is `/sigma-doctor`, whose row comes from `_verify_reads_grant`.
    Control: making it return True always turns the flagged rows red."""
    if script:
        (tmp_path / "verify.sh").write_text(script)
    assert (not _doctor()._verify_reads_grant(command, str(tmp_path))) is flagged
