"""Launcher fall-through, the background launcher, its guards, launch confirmation, placement and self-wake for
`/sigma-orchestrate` (skills/sigma-orchestrate/scripts/launchers.py). A fake host stands in for the session-start tool;
nothing here starts a real session.

Run: $HOME/.sigma-venv312/bin/python -m pytest tests/test_orchestrate_launchers.py
(generic form: python -m pytest tests/test_orchestrate_launchers.py)

CONTROLS (each clause broken alone on 2026-12-16 and seen red): `dict.fromkeys` removed from the order (a launcher
tried twice); the refusal branch re-calls the launcher; effective_order ignores the level; seat guard without the
`running_total` clause; `bg_cap` without `min`; usage guard unreadable -> allowed; memory mode not forced; confirm
without the relaunch limit; wake_check without the grace clause; local-desktop warning dropped.
"""
import json
import os
import subprocess
import sys
import types

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "skills", "sigma-orchestrate", "scripts"))
sys.path.insert(0, os.path.join(ROOT, "skills", "sigma-loop", "scripts"))
import launchers as L  # noqa: E402

NOW = 1_800_000_000.0


class FakeHost:
    """A host session-start tool that refuses every unattended start with a text, and counts its calls."""

    def __init__(self, text="Start sessions only on the user's own words to you here"):
        self.text, self.calls = text, []

    def __call__(self, goal):
        self.calls.append(goal)
        raise L.Refused(self.text)


class FakeBg:
    def __init__(self):
        self.calls = []

    def __call__(self, goal):
        self.calls.append(goal)
        return {"session": "bg-%d" % goal, "model": "sonnet", "effort": "medium", "where": "local-worktree"}


def rows(path):
    return L.read_rows(path)


# ---- defaults ------------------------------------------------------------------------------------------------
def test_defaults_with_the_block_absent():
    s = L.settings({})
    assert s.launchers == ["host-tool", "background-cli"] and s.bg["enabled"] is True
    assert s.bg["max_parallel"] is None and s.bg["stop_at_weekly_usage_pct"] == 80.0
    assert s.bg["model"] == "sonnet" and s.bg["effort"] == "medium" and s.bg["permission_mode"] == "auto"
    assert s.bg["where"] == "local-worktree" and s.confirm_minutes == 5 and s.notes == []


@pytest.mark.parametrize("bad,key", [
    ({"launchers": "host-tool"}, "launchers"), ({"launchers": ["host-tool", "carrier-pigeon"]}, "carrier-pigeon"),
    ({"background_cli": {"enabled": "yes"}}, "enabled"), ({"background_cli": {"max_parallel": 0}}, "max_parallel"),
    ({"background_cli": {"max_parallel": 2.5}}, "max_parallel"), ({"background_cli": {"effort": "turbo"}}, "effort"),
    ({"background_cli": {"permission_mode": "yolo"}}, "permission_mode"),
    ({"background_cli": {"stop_at_weekly_usage_pct": 0}}, "stop_at_weekly_usage_pct"),
    ({"background_cli": {"stop_at_weekly_usage_pct": 140}}, "stop_at_weekly_usage_pct"),
    ({"background_cli": {"command": []}}, "command"),
])
def test_a_bad_value_reads_as_its_default_with_a_note(bad, key):
    s = L.settings({"orchestrate": bad})
    assert any(key in n for n in s.notes)
    d = L.settings({})
    assert (s.bg["enabled"], s.bg["max_parallel"], s.bg["effort"], s.bg["permission_mode"], s.bg["stop_at_weekly_usage_pct"],
            s.bg["command"]) == (d.bg["enabled"], d.bg["max_parallel"], d.bg["effort"], d.bg["permission_mode"],
                                 d.bg["stop_at_weekly_usage_pct"], d.bg["command"])


def test_the_usage_stop_cannot_be_switched_off_by_null():
    assert L.settings({"orchestrate": {"background_cli": {"stop_at_weekly_usage_pct": None}}}).bg[
        "stop_at_weekly_usage_pct"] == 80.0


def test_settings_honours_a_configured_block():
    s = L.settings({"orchestrate": {"launchers": ["remote-session", "background-cli"], "launch_confirm_minutes": 9,
                                    "background_cli": {"enabled": False, "model": "opus", "effort": "high",
                                                       "max_parallel": 2, "stop_at_weekly_usage_pct": 60,
                                                       "permission_mode": "acceptEdits"}}})
    assert s.launchers == ["remote-session", "background-cli"] and s.confirm_minutes == 9
    assert (s.bg["enabled"], s.bg["model"], s.bg["effort"], s.bg["max_parallel"], s.bg["stop_at_weekly_usage_pct"],
            s.bg["permission_mode"]) == (False, "opus", "high", 2, 60.0, "acceptEdits")


# ---- the fall-through -----------------------------------------------------------------------------------------
@pytest.mark.parametrize("goal,text", [(7, "Start sessions only on the user's own words to you here"),
                                       (101, "refused"), (5003, "only a turn the user typed may start a session")])
def test_default_config_unattended_a_host_refusal_falls_through_once_to_the_background_launcher(tmp_path, goal, text):
    s, host, bg = L.settings({}), FakeHost(text), FakeBg()
    order = L.effective_order(s, "unattended")
    out = L.run_launch(goal, order, {"host-tool": host, "background-cli": bg}, tmp_path / "launches.jsonl", now=NOW)
    r = rows(tmp_path / "launches.jsonl")
    assert out["status"] == "launched" and out["launcher"] == "background-cli"
    assert host.calls == [goal] and bg.calls == [goal]                       # each tried exactly once: no loop
    assert [(x["goal"], x["launcher"], x["result"]) for x in r] == [
        (goal, "host-tool", "refused: " + text), (goal, "background-cli", "launched")]
    assert r[1]["session"] == "bg-%d" % goal and r[1]["launch_no"] == 1 and r[0]["at"] == NOW


def test_a_second_refusal_does_not_loop_and_ends_at_the_person(tmp_path):
    host = FakeHost()

    class RefusingBg(FakeBg):
        def __call__(self, goal):
            self.calls.append(goal)
            raise L.Refused("seat limit: 3 of 3 seats running")
    bg = RefusingBg()
    out = L.run_launch(12, L.effective_order(L.settings({}), "unattended"),
                       {"host-tool": host, "background-cli": bg}, tmp_path / "l.jsonl", now=NOW)
    assert out["status"] == "manual" and len(host.calls) == 1 and len(bg.calls) == 1
    assert [x["result"] for x in rows(tmp_path / "l.jsonl")] == [
        "refused: " + host.text, "refused: seat limit: 3 of 3 seats running", "manual: no launcher started the goal"]


def test_a_launcher_listed_twice_is_still_tried_once(tmp_path):
    host = FakeHost()
    L.run_launch(1, ["host-tool", "host-tool", "host-tool"], {"host-tool": host}, tmp_path / "l.jsonl", now=NOW)
    assert host.calls == [1]


def test_enabled_false_a_refusal_falls_to_the_person_and_prints_the_ready_goals(tmp_path):
    s = L.settings({"orchestrate": {"background_cli": {"enabled": False}}})
    host, bg = FakeHost(), FakeBg()
    order = L.effective_order(s, "unattended")
    assert order == ["host-tool"]
    out = L.run_launch(9, order, {"host-tool": host, "background-cli": bg}, tmp_path / "l.jsonl", now=NOW)
    assert out["status"] == "manual" and bg.calls == []
    goals = [{"n": 9, "title": "Nine"}, {"n": 11, "title": "Eleven"}]
    text = L.ready_block(goals, {9: L.launch_prompt(9), 11: L.launch_prompt(11, ["no database in this setup"])})
    assert "#9 Nine" in text and "/sigma-goal 9 --land" in text and "/sigma-goal 11 --land" in text
    assert "- no database in this setup" in text and text.count("```") == 4


@pytest.mark.parametrize("level", [None, "step", "checkpoint"])
def test_below_unattended_the_background_launcher_is_never_tried_even_with_the_defaults(tmp_path, level):
    """A person is present: exactly the behaviour from before this change (host refusal -> launcher 4)."""
    order = L.effective_order(L.settings({}), level)
    assert order == ["host-tool"]
    host, bg = FakeHost(), FakeBg()
    out = L.run_launch(4, order, {"host-tool": host, "background-cli": bg}, tmp_path / "l.jsonl", now=NOW)
    assert out["status"] == "manual" and bg.calls == []
    assert len(rows(tmp_path / "l.jsonl")) == 2


def test_the_remote_session_launcher_comes_before_the_background_one_when_configured(tmp_path):
    s = L.settings({"orchestrate": {"launchers": ["host-tool", "remote-session", "background-cli"]}})
    seen = []

    def mk(name, ok):
        def f(goal):
            seen.append(name)
            if not ok:
                raise L.Refused("no")
            return {"session": name}
        return f
    out = L.run_launch(3, L.effective_order(s, "unattended"),
                       {"host-tool": mk("host", False), "remote-session": mk("remote", True), "background-cli": mk("bg", True)},
                       tmp_path / "l.jsonl", now=NOW)
    assert seen == ["host", "remote"] and out["launcher"] == "remote-session"


def test_a_launcher_this_host_lacks_is_recorded_as_skipped_not_as_a_refusal(tmp_path):
    out = L.run_launch(5, ["remote-session", "background-cli"], {"background-cli": FakeBg()}, tmp_path / "l.jsonl", now=NOW)
    r = rows(tmp_path / "l.jsonl")
    assert out["launcher"] == "background-cli" and r[0]["result"].startswith("skipped:")


def test_a_goal_is_launched_at_most_twice(tmp_path):
    bg = FakeBg()
    out = L.run_launch(5, ["background-cli"], {"background-cli": bg}, tmp_path / "l.jsonl", launches_so_far=2, now=NOW)
    assert out["status"] == "limit" and bg.calls == []


# ---- the background launcher and its guards -------------------------------------------------------------------
class Proc:
    def __init__(self, rc=0, out="a1b2c3\n", err=""):
        self.returncode, self.stdout, self.stderr = rc, out, err


def make(tmp_path, cfg=None, seats=3, total=0, bgn=0, usage=None, memory=None, run=None, env=None, **kw):
    cfg = cfg or {}
    s = L.settings(cfg)
    calls = []

    def runner(argv, timeout=60, cwd=None):
        calls.append(argv)
        return (run or (lambda a: Proc()))(argv)
    fn = L.make_background_launcher(s, tmp_path, cfg, "orch-1", seats, lambda: (total, bgn), run=runner,
                                    usage=usage or (lambda: None), memory=memory or (lambda g: None), env=env or {},
                                    now=NOW, **kw)
    return fn, calls


def test_the_command_is_one_fresh_headless_session_per_goal_in_its_own_worktree(tmp_path):
    fn, calls = make(tmp_path, facts=["the setup starts postgres"])
    info = fn(42)
    argv = calls[0]
    assert argv[:2] == ["claude", "--bg"] and "-w" in argv and argv[argv.index("-w") + 1] == "goal-42-orch-1"
    assert argv[argv.index("--model") + 1] == "sonnet" and argv[argv.index("--effort") + 1] == "medium"
    assert argv[argv.index("--permission-mode") + 1] == "auto"
    prompt = argv[argv.index("-p") + 1]
    assert prompt.startswith("/sigma-goal 42 --land") and "- the setup starts postgres" in prompt
    assert info["session"] == "a1b2c3" and info["where"] == "local-worktree"


def test_model_effort_mode_and_prompt_flag_are_configurable(tmp_path):
    cfg = {"orchestrate": {"background_cli": {"model": "opus", "effort": "high", "permission_mode": "acceptEdits",
                                              "prompt_flag": None, "command": ["claude", "--background"]}}}
    fn, calls = make(tmp_path, cfg)
    fn(8)
    argv = calls[0]
    assert argv[:2] == ["claude", "--background"] and argv[-1] == "/sigma-goal 8 --land" and "-p" not in argv
    assert argv[argv.index("--model") + 1] == "opus" and argv[argv.index("--permission-mode") + 1] == "acceptEdits"


def test_where_cloud_is_refused_because_no_cloud_target_was_established(tmp_path):
    fn, calls = make(tmp_path, {"orchestrate": {"background_cli": {"where": "cloud"}}})
    with pytest.raises(L.Refused, match="not established"):
        fn(1)
    assert calls == []


def test_a_nonzero_exit_or_a_missing_binary_is_a_refusal_not_a_crash(tmp_path):
    fn, _ = make(tmp_path, run=lambda a: Proc(2, "", "unknown option --bg"))
    with pytest.raises(L.Refused, match="exited 2: unknown option"):
        fn(1)

    def boom(a):
        raise FileNotFoundError("claude")
    fn, _ = make(tmp_path, run=boom)
    with pytest.raises(L.Refused, match="could not start"):
        fn(1)


def test_disabled_launcher_refuses(tmp_path):
    fn, calls = make(tmp_path, {"orchestrate": {"background_cli": {"enabled": False}}})
    with pytest.raises(L.Refused, match="disabled"):
        fn(1)
    assert calls == []


def test_seat_limit_resolution():
    assert L.seat_limit({}, 5) == 5 and L.seat_limit({}) == 3
    assert L.seat_limit({"parallel": {"goals": {"max_concurrent": 6}}}) == 6
    assert L.seat_limit({"parallel": {"goals": {"max_concurrent": 6}}}, 2) == 2
    assert L.seat_limit({"parallel": {"goals": {"max_concurrent": "x"}}}) == 3


@pytest.mark.parametrize("seats", range(1, 7))
@pytest.mark.parametrize("max_parallel", [None, 1, 2, 3, 9])
@pytest.mark.parametrize("already", [0, 1, 2])
def test_the_background_launcher_never_exceeds_the_seat_limit_or_max_parallel(tmp_path, seats, max_parallel, already):
    """Start 12 goals one after another against a rising running count: the number started is exactly
    min(max_parallel or seats, seats) minus what already runs, never more."""
    cfg = {"orchestrate": {"background_cli": {"max_parallel": max_parallel}}} if max_parallel else {}
    running = {"n": already}
    s = L.settings(cfg)
    fn = L.make_background_launcher(s, tmp_path, cfg, "b", seats, lambda: (running["n"], running["n"]),
                                    run=lambda a, timeout=60, cwd=None: Proc(), usage=lambda: None, memory=lambda g: None)
    started = 0
    for goal in range(12):
        try:
            fn(goal)
        except L.Refused:
            continue
        started += 1
        running["n"] += 1
    cap = min(max_parallel or seats, seats)
    assert started == max(0, cap - already) and running["n"] <= max(cap, already)


def test_default_max_parallel_is_the_seat_limit_and_a_larger_value_is_clamped():
    assert L.bg_cap(L.settings({}), 4) == 4
    assert L.bg_cap(L.settings({"orchestrate": {"background_cli": {"max_parallel": 50}}}), 4) == 4
    assert L.bg_cap(L.settings({"orchestrate": {"background_cli": {"max_parallel": 2}}}), 4) == 2


def test_other_launchers_count_against_the_seat_limit_too(tmp_path):
    fn, calls = make(tmp_path, seats=3, total=3, bgn=0)       # three host-launched sessions already fill the seats
    with pytest.raises(L.Refused, match="seat limit"):
        fn(1)
    assert calls == []


@pytest.mark.parametrize("pct,stop,allowed", [(0, None, True), (79.9, None, True), (80, None, False), (95, None, False),
                                              (49, 50, True), (50, 50, False), (100, 100, False), (99, 100, True)])
def test_the_usage_stop_is_honoured_and_applies_with_the_defaults(tmp_path, pct, stop, allowed):
    cfg = {"orchestrate": {"background_cli": {"stop_at_weekly_usage_pct": stop}}} if stop else {}
    s = L.settings(cfg)
    got = L.usage_guard(s, tmp_path, env={"SIGMA_WEEKLY_USAGE_PCT": str(pct)}, now=NOW)
    assert (got is None) is allowed
    fn = L.make_background_launcher(s, tmp_path, cfg, "b", 3, lambda: (0, 0), run=lambda a, timeout=60, cwd=None: Proc(),
                                    env={"SIGMA_WEEKLY_USAGE_PCT": str(pct)}, now=NOW, memory=lambda g: None)
    if allowed:
        fn(1)
    else:
        with pytest.raises(L.Refused, match="weekly usage"):
            fn(1)


def test_usage_that_cannot_be_read_refuses_the_launch(tmp_path):
    """Fail closed: no env value, no fresh file, no command."""
    s = L.settings({})
    assert "unreadable" in L.usage_guard(s, tmp_path, env={}, now=NOW)
    (tmp_path / "state").mkdir()
    (tmp_path / "state" / "weekly-usage.json").write_text(json.dumps({"pct": 5, "at": NOW - 7200}))
    assert "unreadable" in L.usage_guard(s, tmp_path, env={}, now=NOW)          # stale: older than usage_max_age_s
    (tmp_path / "state" / "weekly-usage.json").write_text(json.dumps({"pct": 5, "at": NOW - 60}))
    assert L.usage_guard(s, tmp_path, env={}, now=NOW) is None
    (tmp_path / "state" / "weekly-usage.json").write_text("not json")
    assert "unreadable" in L.usage_guard(s, tmp_path, env={}, now=NOW)


def test_usage_command_is_a_source_and_a_failing_one_is_unreadable(tmp_path):
    s = L.settings({"orchestrate": {"background_cli": {"usage_command": ["usage-feed"]}}})
    assert L.usage_guard(s, tmp_path, env={}, now=NOW, run=lambda a, timeout=0: Proc(0, "42%\n")) is None
    assert "past the stop" in L.usage_guard(s, tmp_path, env={}, now=NOW, run=lambda a, timeout=0: Proc(0, "91\n"))
    assert "unreadable" in L.usage_guard(s, tmp_path, env={}, now=NOW, run=lambda a, timeout=0: Proc(1, ""))

    def gone(a, timeout=0):
        raise FileNotFoundError
    assert "unreadable" in L.usage_guard(s, tmp_path, env={}, now=NOW, run=gone)


def test_the_memory_guard_holds_with_the_defaults_and_stops_the_launch(tmp_path):
    fn, calls = make(tmp_path, memory=lambda g: "memory guard: no room above the reserve (retry in 60s)")
    with pytest.raises(L.Refused, match="memory guard"):
        fn(1)
    assert calls == []


class FakeLease:
    def __init__(self, result):
        self.result, self.admitted, self.released = result, [], []

    def admit(self, kind, want, repo, goal, config=None, **kw):
        self.admitted.append((kind, want, goal, dict(config)))
        if isinstance(self.result, Exception):
            raise self.result
        return self.result

    def release(self, lease_id, env=None):
        self.released.append(lease_id)


def test_the_default_memory_guard_forces_enforce_even_when_the_project_turned_the_guard_off(tmp_path):
    lease = FakeLease(types.SimpleNamespace(id="lease-1", n=1))
    assert L.memory_guard(tmp_path, 7, {"resource": {"mode": "off", "reserve_fraction": 0.3}}, lease=lease) is None
    kind, want, goal, cfg = lease.admitted[0]
    assert (kind, want, goal) == ("session", 1, "orchestrate:7") and cfg["mode"] == "enforce"
    assert cfg["reserve_fraction"] == 0.3 and lease.released == ["lease-1"]


def test_a_hold_an_error_or_an_unsupported_platform_refuses(tmp_path):
    hold = types.SimpleNamespace(reason="no room above the reserve", retry_after=60)
    assert "no room above the reserve" in L.memory_guard(tmp_path, 1, {}, lease=FakeLease(hold))

    class Unsupported(Exception):
        reason = "platform win32"
    got = L.memory_guard(tmp_path, 1, {}, lease=FakeLease(Unsupported()))
    assert "could not run" in got and "refused" in got
    assert "could not run" in L.memory_guard(tmp_path, 1, {}, lease=FakeLease(RuntimeError("x")))


def test_the_first_guard_to_refuse_wins_and_nothing_is_started(tmp_path):
    order = []

    def usage():
        order.append("usage")
        return "weekly usage 99% is at or past the stop at 80%"

    def memory(g):
        order.append("memory")
        return None
    fn, calls = make(tmp_path, usage=usage, memory=memory)
    with pytest.raises(L.Refused, match="weekly usage"):
        fn(1)
    assert order == ["usage"] and calls == []


def test_full_defaults_end_to_end_through_the_engine_with_a_refusing_host(tmp_path):
    s, host = L.settings({}), FakeHost()
    fn, calls = make(tmp_path, seats=2)
    out = [L.run_launch(g, L.effective_order(s, "unattended"), {"host-tool": host, "background-cli": fn},
                        tmp_path / "launches.jsonl", now=NOW) for g in (31, 32)]
    assert [o["launcher"] for o in out] == ["background-cli", "background-cli"] and len(calls) == 2
    assert [x["launcher"] for x in rows(tmp_path / "launches.jsonl")] == ["host-tool", "background-cli"] * 2


# ---- first use ------------------------------------------------------------------------------------------------
def test_the_first_use_line_says_what_it_will_spend_and_prints_once(tmp_path, capsys):
    s = L.settings({})
    line = L.first_use_line(s, 3)
    assert "up to 3 headless local sessions" in line and "80% weekly usage" in line and "enabled false" in line
    assert L.announce_once(tmp_path, line) is True and L.announce_once(tmp_path, line) is False
    assert capsys.readouterr().out.count("Background launcher is active") == 1


# ---- launch confirmation --------------------------------------------------------------------------------------
def launch_row(goal, at, no=1):
    return {"goal": goal, "launcher": "background-cli", "result": "launched", "at": at, "launch_no": no}


@pytest.mark.parametrize("trace,age,rows_n,want", [
    ({"labels": ["sdlc:in-progress"]}, 10, 1, "running"),
    ({"labels": []}, 10, 1, "pending"),
    ({"branch": True}, 10, 1, "running"),
    ({"pr": True}, 3000, 1, "running"),
    ({"labels": ["sdlc:goal"]}, 299, 1, "pending"),
    ({"labels": ["sdlc:goal"]}, 301, 1, "relaunch"),
    ({}, 900, 1, "relaunch"),
    ({"labels": ["sdlc:goal"]}, 900, 2, "flag"),
    ({}, 4000, 2, "flag"),
])
def test_a_launch_is_running_only_when_github_shows_it(trace, age, rows_n, want):
    rws = [launch_row(5, NOW - age - 1000 * (rows_n - i), i + 1) for i in range(rows_n - 1)] + [launch_row(5, NOW - age, rows_n)]
    got = L.confirm(rws, {"5": trace}, NOW, 300)
    assert got[5]["state"] == want


def test_confirm_is_per_goal_ignores_refusals_and_skips_ended_goals():
    rws = [launch_row(1, NOW - 900), launch_row(2, NOW - 900), launch_row(3, NOW - 900),
           {"goal": 4, "launcher": "host-tool", "result": "refused: no", "at": NOW - 900}]
    got = L.confirm(rws, {"1": {"labels": ["sdlc:in-progress"]}, "2": {}}, NOW, 300, ended=[3])
    assert got == {1: got[1], 2: got[2]} and got[1]["state"] == "running" and got[2]["state"] == "relaunch"


def test_a_relaunch_then_no_trace_is_flagged_not_relaunched_again(tmp_path):
    p = tmp_path / "l.jsonl"
    L.append_row(p, launch_row(6, NOW - 2000, 1))
    first = L.confirm(L.read_rows(p), {}, NOW, 300)
    assert first[6]["state"] == "relaunch"
    L.append_row(p, launch_row(6, NOW - 600, 2))
    second = L.confirm(L.read_rows(p), {}, NOW, 300)
    assert second[6]["state"] == "flag"


# ---- placement and self-wake ----------------------------------------------------------------------------------
def test_a_local_desktop_supervisor_running_unattended_is_warned_and_pointed_at_a_cloud_supervisor():
    r = L.placement("local-desktop", {"send_later", "session_start"}, "unattended")
    text = "\n".join(r["lines"])
    assert r["ok"] is True and "CLOUD session" in text and "launcher 2" in text and "stops after the first wave" in text
    assert "fallback, not the main path" in text


def test_a_cloud_supervisor_with_a_wake_tool_is_fine_and_names_the_wake_tool():
    r = L.placement("cloud", {"send_later", "remote_session"}, "unattended")
    assert r["ok"] and r["wake"] == "send_later" and "warning" not in "\n".join(r["lines"])


@pytest.mark.parametrize("tools,wake", [({"loop", "scheduled_task"}, "scheduled_task"), ({"loop"}, "loop"),
                                        ({"send_later", "loop"}, "send_later"), (set(), None)])
def test_wake_tool_preference(tools, wake):
    assert L.wake_tool(tools) == wake


def test_no_wake_tool_means_unattended_is_not_possible_here():
    r = L.placement("cloud", {"remote_session"}, "unattended")
    assert r["ok"] is False and "unattended mode is not possible here: no wake-up tool" in "\n".join(r["lines"])


def test_no_way_to_start_sessions_unattended_is_said_plainly():
    s = L.settings({"orchestrate": {"background_cli": {"enabled": False}}})
    r = L.placement("cloud", {"send_later"}, "unattended", s)
    assert r["ok"] is False and "no way to start sessions unattended" in "\n".join(r["lines"])


def test_below_unattended_placement_is_not_judged():
    r = L.placement("local-desktop", set(), "checkpoint")
    assert r["ok"] is True and "not checked" in "\n".join(r["lines"])


def test_a_cycle_must_re_arm_its_own_next_check():
    assert L.wake_check({}, NOW)[0] is False
    assert L.wake_check({"next_wake": {"tool": "send_later", "at": NOW + 1200}}, NOW)[0] is True
    ok, why = L.wake_check({"next_wake": {"tool": "child-note", "at": NOW + 1200}}, NOW)
    assert not ok and "child's note" in why
    ok, why = L.wake_check({"next_wake": {"tool": "loop", "at": NOW - 4000}}, NOW)
    assert not ok and "did not fire" in why
    assert L.wake_check({"next_wake": {"tool": "loop", "at": NOW - 100}}, NOW)[0] is True       # inside the grace
    assert L.wake_check({"next_wake": {"tool": "loop"}}, NOW)[0] is False


# ---- the goal environment (#2530) -----------------------------------------------------------------------------
UNSET_LINE = ("goal environment: none configured: the project's prepared environment is passed; with none found, "
              "goal sessions would inherit this session's environment")


@pytest.mark.parametrize("value", ["env_01AbC9", "ccpool_7xYz"])
def test_a_valid_goal_environment_id_is_kept(value):
    s = L.settings({"orchestrate": {"goal_environment_id": value}})
    assert s.goal_environment_id == value and s.notes == []


@pytest.mark.parametrize("block", [{}, {"goal_environment_id": None}])
def test_an_unset_goal_environment_id_is_none_without_a_note(block):
    s = L.settings({"orchestrate": block})
    assert s.goal_environment_id is None and s.notes == []


@pytest.mark.parametrize("bad", [7, "", "env_", "env_ x", "env_a-b", "env_abc\n", " env_abc", "xenv_abc", "sess_abc"])
def test_a_bad_goal_environment_id_reads_as_unset_with_a_note(bad):
    s = L.settings({"orchestrate": {"goal_environment_id": bad}})
    assert s.goal_environment_id is None
    assert any("goal_environment_id" in n for n in s.notes)


@pytest.mark.parametrize("level", [None, "step", "checkpoint", "unattended"])
def test_the_report_names_the_configured_goal_environment_at_every_level(tmp_path, level):
    lines = L.report({"orchestrate": {"goal_environment_id": "env_abc123"}}, tmp_path, level)
    assert "goal environment: env_abc123 (pass it on every cloud goal launch)" in lines


@pytest.mark.parametrize("level", [None, "step", "checkpoint", "unattended"])
def test_the_report_says_an_unset_goal_environment_would_be_inherited(tmp_path, level):
    assert UNSET_LINE in L.report({}, tmp_path, level)


# ---- report and the host tool's refusal history ---------------------------------------------------------------
def test_the_report_says_which_launchers_are_enabled_and_whether_the_host_tool_refuses(tmp_path):
    d = tmp_path / "state" / "orchestrate" / "b1"
    L.append_row(d / "launches.jsonl", {"goal": 1, "launcher": "host-tool", "result": "refused: only on the user's words",
                                        "at": NOW})
    lines = L.report({}, tmp_path, "unattended", "local-desktop", {"send_later"})
    text = "\n".join(lines)
    assert "launchers configured: host-tool, background-cli (then the person)" in text
    assert "background-cli: enabled" in text and "refused 1 unattended start(s)" in text and "only on the user's words" in text
    assert "supervisor: local-desktop" in text and "wake-up tool: send_later" in text
    off = L.report({"orchestrate": {"background_cli": {"enabled": False}}}, tmp_path, None)
    assert "background-cli: disabled (active only at the unattended level; level is today)" in "\n".join(off)


def test_the_cli_commands_run(tmp_path):
    script = os.path.join(ROOT, "skills", "sigma-orchestrate", "scripts", "launchers.py")
    (tmp_path / "config.json").write_text(json.dumps({"autonomy": {"level": "unattended"}}))
    p = subprocess.run([sys.executable, script, "report", str(tmp_path), "--supervisor", "local-desktop",
                        "--tools", "loop"], capture_output=True, text=True)
    assert p.returncode == 0 and "CLOUD session" in p.stdout
    p = subprocess.run([sys.executable, script, "placement", "--supervisor", "cloud", "--tools", "", "--level", "unattended"],
                       capture_output=True, text=True)
    assert p.returncode == 1 and "not possible here" in p.stdout
    st = tmp_path / "state.json"
    st.write_text(json.dumps({"next_wake": {"tool": "send_later", "at": NOW + 600}}))
    p = subprocess.run([sys.executable, script, "wake-check", str(st), "--now", str(NOW)], capture_output=True, text=True)
    assert p.returncode == 0
    p = subprocess.run([sys.executable, script, "settings", str(tmp_path), "--max-seats", "2"], capture_output=True, text=True)
    assert json.loads(p.stdout)["background_cap"] == 2
