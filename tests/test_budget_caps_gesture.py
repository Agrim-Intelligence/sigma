"""#336 — budget controls use the same phase-boundary reporting seam as the loop."""
import importlib.util
import json
import os
import shlex
from contextlib import contextmanager
from pathlib import Path
import subprocess
import sys
import time


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills" / "sigma-loop" / "scripts" / "phase_report.py"
DOCTOR = ROOT / "skills" / "sigma-doctor" / "scripts" / "doctor.py"
LOOP = ROOT / "skills" / "sigma-loop" / "scripts" / "loop.py"


def _phase_report():
    spec = importlib.util.spec_from_file_location("phase_report_336", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _doctor():
    spec = importlib.util.spec_from_file_location("doctor_336", DOCTOR)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _loop():
    spec = importlib.util.spec_from_file_location("loop_336", LOOP)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_unpriced_turns_produce_the_specific_budget_warning():
    result = {"unpriced_turns": 2, "turns": 3, "models": ["claude-unknown-9"]}
    assert _phase_report().unpriced_budget_warning(result) == (
        "budget: 2 of 3 turns in this phase are unpriced (model claude-unknown-9 not in the rate card) "
        "-- budget.max_tokens did not count them")


def test_fully_priced_phase_has_no_unpriced_budget_warning():
    assert _phase_report().unpriced_budget_warning({"unpriced_turns": 0, "turns": 3, "models": ["known"]}) is None


def test_doctor_flags_recent_unpriced_phase_models(tmp_path):
    """The doctor control reads the durable phase-end shape, not an in-memory report."""
    events = tmp_path / "events"
    events.mkdir()
    (events / "worker.jsonl").write_text(
        '{"kind":"phase","state":"end","ts":"2033-05-18T03:33:20Z",'
        '"unpriced_turns":2,"model":"claude-unknown-9"}\n', encoding="utf-8")
    state = _doctor()._rate_card_coverage_state(tmp_path, now=2_000_000_000.0)
    assert state.startswith("MISSING"), state
    assert "claude-unknown-9" in state
    assert "anthropic_list_prices.csv" in state


def test_doctor_accepts_recent_fully_priced_phase_models(tmp_path):
    events = tmp_path / "events"
    events.mkdir()
    (events / "worker.jsonl").write_text(
        '{"kind":"phase","state":"end","ts":"2033-05-18T03:33:20Z",'
        '"unpriced_turns":0,"model":"claude-sonnet-5"}\n', encoding="utf-8")
    state = _doctor()._rate_card_coverage_state(tmp_path, now=2_000_000_000.0)
    assert state.startswith("READY"), state


def _next_fixture(tmp_path, budget):
    """One pending local goal whose counters are seeded through production helpers."""
    sdlc = tmp_path / ".sdlc"
    (sdlc / "goals").mkdir(parents=True)
    (sdlc / "config.json").write_text(json.dumps({
        "discovery": {"source": "local-goals"}, "budget": budget,
    }), encoding="utf-8")
    (sdlc / "goals" / "0001.md").write_text(
        "---\nid: 0001\nstatus: pending\n---\ncontrol goal\n", encoding="utf-8")
    return sdlc


@contextmanager
def _live_session(sdlc):
    """Use the actual session registry and a genuinely live PID for documented refills."""
    owner = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    loop = _loop()
    try:
        loop.session_start(sdlc, owner.pid)
        loop.state.start_run(sdlc)
        assert loop.session_active(sdlc, loop.state.load_config(sdlc))
        yield loop, owner.pid
    finally:
        owner.terminate()
        owner.wait(timeout=5)


def _next(sdlc, session_pid):
    return subprocess.run(
        [sys.executable, str(LOOP), "next", str(sdlc),
         "--session-pid", str(session_pid)], capture_output=True, text=True, check=False)


def _assert_budget_refusal(sdlc, session_pid, cap):
    """The same `loop.py next --session-pid` gesture documented for normal refills."""
    result = _next(sdlc, session_pid)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "BUDGET", result.stdout
    assert cap in result.stderr
    assert "status: pending" in (sdlc / "goals" / "0001.md").read_text(encoding="utf-8")


def test_documented_next_refuses_configured_iteration_cap_through_live_session(tmp_path):
    """The goal-count cap reads a settled live-session admission, not a hand-written cursor."""
    sdlc = _next_fixture(tmp_path / "iterations", {"max_iterations": 1})
    with _live_session(sdlc) as (loop, session_pid):
        # Settle an actual session admission; editing run_iteration would be only a legacy
        # compatibility fixture and would miss the live session counter production reads.
        loop._session_claim(sdlc, session_pid, "completed-control-goal")
        loop._session_release(sdlc, "completed-control-goal")
        _assert_budget_refusal(sdlc, session_pid, "max_iterations")


def test_documented_next_refuses_configured_minutes_cap(tmp_path):
    """The documented refill refuses the wall-clock cap from state.start_run's real timestamp."""
    # The production start helper owns the timestamp; this tiny positive ceiling is already spent
    # by the time the documented subprocess gesture reaches the resource admission gate.
    sdlc = _next_fixture(tmp_path / "minutes", {"max_minutes": 1e-9})
    with _live_session(sdlc) as (_loop_module, session_pid):
        _assert_budget_refusal(sdlc, session_pid, "max_minutes")


def test_documented_next_refuses_configured_token_cap(tmp_path):
    """The documented refill reads spend recorded by the production token-state helper."""
    sdlc = _next_fixture(tmp_path / "tokens", {"max_tokens": 1})
    with _live_session(sdlc) as (loop, session_pid):
        loop.state.add_tokens(sdlc, 1)
        _assert_budget_refusal(sdlc, session_pid, "max_tokens")


def test_documented_next_refuses_configured_codex_raw_token_cap(tmp_path):
    """The documented refill reads phase-end Codex usage from the production state helper."""
    sdlc = _next_fixture(tmp_path / "codex", {"max_codex_raw_tokens": 1})
    with _live_session(sdlc) as (loop, session_pid):
        loop.state.record_phase_end(sdlc, "budget-control", time.time(), codex_raw_tokens=1)
        _assert_budget_refusal(sdlc, session_pid, "max_codex_raw_tokens")


def test_documented_next_admits_when_no_budget_cap_is_configured(tmp_path):
    sdlc = _next_fixture(tmp_path, {})
    with _live_session(sdlc) as (_loop_module, session_pid):
        result = _next(sdlc, session_pid)
        assert result.returncode == 0, result.stderr
        assert result.stdout.strip() == str(sdlc / "goals" / "0001.md"), result.stdout
        assert "status: in_progress" in (sdlc / "goals" / "0001.md").read_text(encoding="utf-8")


def test_headroom_refuses_when_key_absent(tmp_path):
    """#395: `budget.start_headroom_tokens` defaults to 75000 whenever `max_tokens` is set. A value
    that cannot be read as a count keeps the default and says so; it never switches the floor off."""
    for name, value in (("absent", None), ("negative", -1), ("boolean", False), ("text", "0")):
        budget = {"max_tokens": 100000}
        if value is not None:
            budget["start_headroom_tokens"] = value
        sdlc = _next_fixture(tmp_path / name, budget)
        with _live_session(sdlc) as (loop, session_pid):
            loop.state.add_tokens(sdlc, 30000)
            result = _next(sdlc, session_pid)
            assert result.stdout.strip() == "BUDGET", (name, result.stdout, result.stderr)
            for part in ("70000", "75000", "budget.start_headroom_tokens: 0"):
                assert part in result.stderr, (name, part, result.stderr)
            assert ("invalid" in result.stderr) == (value is not None), (name, result.stderr)
            assert "status: pending" in (sdlc / "goals" / "0001.md").read_text(encoding="utf-8")
    # the pick gate itself, not only the slot reservation: with the goal count spent too, only the
    # gate asks about headroom before the count cap answers
    sdlc = _next_fixture(tmp_path / "count", {"max_tokens": 100000, "max_iterations": 1})
    with _live_session(sdlc) as (loop, session_pid):
        loop._session_claim(sdlc, session_pid, "completed-control-goal")
        loop._session_release(sdlc, "completed-control-goal")
        loop.state.add_tokens(sdlc, 30000)
        result = _next(sdlc, session_pid)
        assert result.stdout.strip() == "BUDGET" and "start headroom" in result.stderr, (
            result.stdout, result.stderr)


def test_headroom_admits_without_budget_or_on_equal_remainder(tmp_path):
    cases = (("nothing", {}, 0),
             ("codex_only", {"max_codex_raw_tokens": 100}, 0),        # not a `max_tokens` budget
             ("equal", {"max_tokens": 100000}, 25000),
             ("off", {"max_tokens": 1000, "start_headroom_tokens": 0}, 0),
             ("smaller", {"max_tokens": 100000, "start_headroom_tokens": 1000}, 98000))
    for name, budget, spent in cases:
        sdlc = _next_fixture(tmp_path / name, budget)
        with _live_session(sdlc) as (loop, session_pid):
            if spent:
                loop.state.add_tokens(sdlc, spent)
            result = _next(sdlc, session_pid)
            assert result.stdout.strip() == str(sdlc / "goals" / "0001.md"), (name, result.stdout,
                                                                              result.stderr)


def test_headroom_refuses_slot_reservation(tmp_path):
    sdlc = _next_fixture(tmp_path, {"max_tokens": 100000})
    with _live_session(sdlc) as (loop, session_pid):
        loop.state.add_tokens(sdlc, 30000)
        stop = loop._reserve_goal_slot(sdlc, session_pid, "0001", loop.state.load_config(sdlc))
        assert stop and stop[0] == "BUDGET" and "start_headroom_tokens" in stop[1], stop


def test_headroom_keeps_merge_reconcile(tmp_path, monkeypatch):
    """The sweeps gate is not a pick: closing merged goals costs no model tokens (#232)."""
    sdlc = _next_fixture(tmp_path, {"max_tokens": 100000})
    with _live_session(sdlc) as (loop, session_pid):
        loop.state.add_tokens(sdlc, 30000)
        seen = []
        monkeypatch.setattr(loop, "_reconcile_awaiting_merges", lambda *a, **k: seen.append(True))
        config = loop.state.load_config(sdlc)
        kind, _ = loop._next(sdlc, loop.sources.get_source(sdlc, config), config,
                             session_pid=session_pid)
        assert kind == "BUDGET" and seen == [True]


def _loop_cli(*args):
    return subprocess.run([sys.executable, str(LOOP), *args], capture_output=True, text=True)


def _phase(sdlc, verb, goal, phase, pid):
    env = {**os.environ, "CLAUDE_CODE_SESSION_ID": "", "CODEX_THREAD_ID": "", "CODEX_SESSION_ID": ""}
    return subprocess.run([sys.executable, str(SCRIPT), verb, str(sdlc), goal, phase, "--pid", str(pid)],
                          capture_output=True, text=True, env=env)


def test_paused_goal_resumes_in_the_next_run(tmp_path):
    """#395 AC-3: the pause stops at a phase start, `release` (the command it prints) keeps the goal
    pending, and the next run picks the SAME goal with its earlier phases still on record."""
    sdlc = _next_fixture(tmp_path, {"max_tokens": 100000, "check_at_phase_boundary": True})
    config = json.loads((sdlc / "config.json").read_text(encoding="utf-8"))
    config["action_log"] = {"enabled": True}
    (sdlc / "config.json").write_text(json.dumps(config), encoding="utf-8")
    goal_file = sdlc / "goals" / "0001.md"
    with _live_session(sdlc) as (loop, session_pid):
        start = _loop_cli("start", str(sdlc), "--session-pid", str(session_pid))
        assert start.returncode == 0, start.stderr
        goal = _next(sdlc, session_pid).stdout.strip()
        assert goal == str(goal_file)
        for verb in ("start", "end"):
            done = _phase(sdlc, verb, goal, "research", session_pid)
            assert done.returncode == 0, done.stderr
        loop.state.add_tokens(sdlc, 200000)
        log = sdlc / "state" / "log" / (loop.work.stem(goal) + ".jsonl")
        before = log.read_text(encoding="utf-8")
        markers = {p: p.read_bytes() for p in (sdlc / "state" / "phase").glob("*")}
        paused = _phase(sdlc, "start", goal, "plan", session_pid)
        assert paused.returncode == 3, (paused.stdout, paused.stderr)
        assert paused.stdout == "" and "PAUSED" in paused.stderr and "max_tokens" in paused.stderr
        assert log.read_text(encoding="utf-8") == before
        assert {p: p.read_bytes() for p in (sdlc / "state" / "phase").glob("*")} == markers

        command = shlex.split(paused.stderr.split("Release, do not record or park: ", 1)[1].strip())
        assert command[:2] == ["loop.py", "release"] and "--note" in command
        released = _loop_cli(*command[1:])
        assert released.returncode == 0, released.stderr
        assert "status: pending" in goal_file.read_text(encoding="utf-8")
        assert _next(sdlc, session_pid).stdout.strip() == "BUDGET"

        again = _loop_cli("start", str(sdlc), "--session-pid", str(session_pid))
        assert again.returncode == 0, again.stderr
        assert _next(sdlc, session_pid).stdout.strip() == goal
        phases = _loop_cli("phases", str(sdlc), goal)
        assert "research" in phases.stdout.lower(), (phases.stdout, phases.stderr)
        resumed = _phase(sdlc, "start", goal, "plan", session_pid)
        assert resumed.returncode == 0, resumed.stderr
