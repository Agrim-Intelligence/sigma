"""#2140: the blocked-goal sweep runs on the watch tick, so a freed goal is lifted where nothing picks."""
import importlib.util, json, pathlib

import pytest

import gqlfake
from test_auto_unpark import _blocked_issue, _config, _label_aware_sweep_runner, _sweep_runner

S = pathlib.Path(__file__).resolve().parent.parent / "skills" / "sigma-loop" / "scripts"


def _mod(name):
    spec = importlib.util.spec_from_file_location(name, S / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.fixture(autouse=True)
def _tmp_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)


def _runner(states):
    issue = _blocked_issue(42, body="blocked by #7 until the base lands")
    return _label_aware_sweep_runner(by_label={"sdlc:parked": "[]", "sdlc:blocked": json.dumps([issue])},
                                     states=states)


def _writes(run):
    return [c for c in run.calls if c[:2] in (["issue", "edit"], ["issue", "comment"])]


def _tick_through_daemon(tmp_path, au, run, config, n=1):
    """Drive the real `tick` with every other call stubbed; the sweep call runs `watch_tick` in-process."""
    wd = _mod("watch_daemon")
    lines = []

    def run_call(p, sdlc_dir, call_timeout, script, subcmd, mode):
        if script == "auto_unpark.py":
            assert subcmd == ("tick",) and mode == "summary"
            return au.watch_tick(sdlc_dir, config, run=run)
        return ""
    wd.run_call = run_call
    wd.touch_heartbeat = lambda p: None
    wd.scheduler_step = lambda *a, **k: None
    wd.applier_step = lambda *a, **k: None
    wd.resource_step = lambda *a, **k: ""
    wd.tee = lambda p, line: lines.append(line)
    wd.log_line = lambda p, line: None
    wd.rotate_log = lambda p, c: False
    p = wd.paths(str(tmp_path / ".sdlc"))
    for i in range(n):
        wd.tick(p, str(tmp_path / ".sdlc"), "120", i + 1, config)
    return lines


def test_a_freed_goal_is_cleared_by_a_watch_tick_with_no_pick(tmp_path):
    au = _mod("auto_unpark")
    run = _runner({"7": "CLOSED"})
    lines = _tick_through_daemon(tmp_path, au, run, _config())
    assert any("#42" in l and "sdlc:blocked" in l for l in lines)
    assert ["issue", "edit", "42", "--repo", "o/r", "--remove-label", "sdlc:blocked"] in run.calls


def test_a_still_blocked_goal_is_not_cleared(tmp_path):
    au = _mod("auto_unpark")
    run = _runner({"7": "OPEN"})
    lines = _tick_through_daemon(tmp_path, au, run, _config())
    assert lines == []
    assert not _writes(run)


def test_two_ticks_in_a_row_do_nothing_the_second_time(tmp_path):
    au = _mod("auto_unpark")
    cfg = _config()
    inner = _runner({"7": "CLOSED"})

    def run(args):                      # stateful: once the blocked label was removed, the query stops finding it
        if gqlfake.rest_list_params(args) is not None and any("--remove-label" in c for c in inner.calls):
            return "[]"
        return inner(args)
    run.calls = inner.calls
    assert au.watch_tick(str(tmp_path / ".sdlc"), cfg, run=run)
    n = len(inner.calls)
    assert au.watch_tick(str(tmp_path / ".sdlc"), cfg, run=run) == ""
    assert not _writes(type("R", (), {"calls": inner.calls[n:]}))


def test_a_rest_failure_leaves_labels_untouched(tmp_path):
    au = _mod("auto_unpark")
    issue = _blocked_issue(42, body="blocked by #7")
    run = _label_aware_sweep_runner(by_label={"sdlc:parked": "[]", "sdlc:blocked": json.dumps([issue])},
                                    states={"7": "CLOSED"}, fail_on=("/issues/7",))
    assert au.watch_tick(str(tmp_path / ".sdlc"), _config(), run=run) == ""
    assert not _writes(run)
    listing = _sweep_runner(list_fail=RuntimeError("boom"))
    assert au.watch_tick(str(tmp_path / ".sdlc"), _config(), run=listing) == ""
    assert not _writes(listing)


def test_the_tick_pass_writes_exactly_the_unpark_and_never_stamps_the_pick_interval(tmp_path, monkeypatch):
    au = _mod("auto_unpark")
    cfg = _config()
    cfg["discovery"]["auto_unpark"]["interval_minutes"] = 10
    sd = tmp_path / ".sdlc"
    run = _runner({"7": "CLOSED"})
    rearm_calls = []
    monkeypatch.setattr(au, "compute_filing_cap_rearms", lambda *a, **k: rearm_calls.append(1) or [])
    assert au.watch_tick(str(sd), cfg, run=run)
    assert not (sd / "state" / "auto-unpark-last.json").exists() and not list(sd.rglob("auto-unpark-last*"))
    assert [c[:3] for c in _writes(run)] == [["issue", "edit", "42"], ["issue", "edit", "42"], ["issue", "comment", "42"]]
    assert rearm_calls == []
    au.sweep_unpark(str(sd), cfg, apply=True, run=_runner({"7": "CLOSED"}), force=True)
    assert rearm_calls == [1]           # the full sweep still re-arms: the tick's skip is the only difference


def test_the_step_is_closed_for_local_sources_and_the_off_mode(tmp_path):
    wd = _mod("watch_daemon")
    seen = []
    wd.run_call = lambda *a, **k: seen.append(a) or ""
    wd.touch_heartbeat = lambda p: None
    wd.auto_unpark_step(None, str(tmp_path), "120", config={"discovery": {"source": "local-goals"}})
    wd.auto_unpark_step(None, str(tmp_path), "120",
                        config={"discovery": {"source": "github", "auto_unpark": {"mode": "off"}}})
    assert seen == []
    wd.auto_unpark_step(None, str(tmp_path), "120", config=_config())
    assert [a[3:5] for a in seen] == [("auto_unpark.py", ("tick",))]


def test_watch_tick_honours_the_off_mode_the_local_source_and_the_rest_reserve(tmp_path, monkeypatch):
    au = _mod("auto_unpark")
    sd = str(tmp_path / ".sdlc")
    off = _config()
    off["discovery"]["auto_unpark"]["mode"] = "off"
    run = _runner({"7": "CLOSED"})
    assert au.watch_tick(sd, off, run=run) == "" and run.calls == []
    assert au.watch_tick(sd, {"discovery": {"source": "local-goals"}}, run=run) == "" and run.calls == []
    monkeypatch.setattr(au.sources.gh_quota, "rest_deferral", lambda config: "below reserve")
    assert au.watch_tick(sd, _config(), run=run) == "" and run.calls == []
