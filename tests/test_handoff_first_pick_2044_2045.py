"""#2045 `loop.py meter` reads the heartbeat's first_pick when --baseline is absent; #2044 the doctor
row that warns when the hand-off threshold is at or below the measured first pick.

Controls (each clause broken once and seen red): session match, positive first_pick, `--baseline`
override, no-heartbeat old output, `threshold <= first` (vs `<`), explicit key vs derived cap,
silence when either number is unknown, handoff disabled.
"""
import json
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import test_doctor as td  # noqa: E402
import test_successor_brief_2029 as sb  # noqa: E402

ROW = "context hand-off threshold"


def _beat(base, session=sb.SID, first=90_000, window=None, name="1234.json"):
    d = pathlib.Path(base) / "state" / "heartbeat"
    d.mkdir(parents=True, exist_ok=True)
    block = {"source": "host", "session": session, "tokens": first, "first_pick": first, "at": 1.0}
    if window:
        block["window"] = window
    (d / name).write_text(json.dumps({"last_seen": 1.0, "context": block}))


@pytest.fixture
def lp():
    return sb._load("loop")


def test_meter_reads_the_heartbeat_first_pick(lp, tmp_path, monkeypatch, capsys):
    sb._transcript(tmp_path, monkeypatch, 90_000)
    base = sb._backlog(tmp_path)
    _beat(base, first=60_000)
    rc, out, _ = sb._meter(lp, capsys, base)
    assert rc == 0 and sb.METER.match(out.strip()), out
    assert "threshold=180000 (derived from heartbeat first_pick: 3x first pick 60,000" in out
    assert "verdict=under" in out


def test_baseline_flag_overrides_the_heartbeat(lp, tmp_path, monkeypatch, capsys):
    sb._transcript(tmp_path, monkeypatch, 90_000)
    base = sb._backlog(tmp_path)
    _beat(base, first=60_000)
    _, out, _ = sb._meter(lp, capsys, base, "--baseline", "10000")
    assert "threshold=30000 (derived from --baseline" in out


def test_another_sessions_heartbeat_is_not_read(lp, tmp_path, monkeypatch, capsys):
    sb._transcript(tmp_path, monkeypatch, 90_000)
    base = sb._backlog(tmp_path)
    _beat(base, session="other-session", first=60_000)
    _, out, _ = sb._meter(lp, capsys, base)
    assert "threshold=none (no baseline)" in out


def test_no_heartbeat_keeps_the_old_output(lp, tmp_path, monkeypatch, capsys):
    sb._transcript(tmp_path, monkeypatch, 90_000)
    _, out, _ = sb._meter(lp, capsys, sb._backlog(tmp_path))
    assert "threshold=none (no baseline)" in out


def test_heartbeat_without_a_positive_first_pick_is_ignored(lp, tmp_path, monkeypatch, capsys):
    sb._transcript(tmp_path, monkeypatch, 90_000)
    base = sb._backlog(tmp_path)
    _beat(base, first=0)
    _, out, _ = sb._meter(lp, capsys, base)
    assert "threshold=none (no baseline)" in out


def test_meter_still_writes_nothing(lp, tmp_path, monkeypatch, capsys):
    sb._transcript(tmp_path, monkeypatch, 90_000)
    base = sb._backlog(tmp_path)
    _beat(base, first=60_000)
    before = sb._tree(base)
    sb._meter(lp, capsys, base)
    assert sb._tree(base) == before


# ---- #2044 -------------------------------------------------------------------------------------

def _rows(tmp_path, monkeypatch, handoff=None, beat=None, transcript=True):
    cfg = {"handoff": handoff} if handoff is not None else {}
    base = td._sdlc(tmp_path, cfg)
    if transcript:
        sb._transcript(tmp_path, monkeypatch, 90_000)
    if beat is not None:
        _beat(base, **beat)
    return [c for c in td._doc().check(base, run=td._runner()) if c["name"].startswith(ROW)]


def test_explicit_threshold_below_first_pick_warns_naming_both_numbers(tmp_path, monkeypatch):
    rows = _rows(tmp_path, monkeypatch, {"after_context_tokens": 50_000}, {"first": 90_000})
    assert len(rows) == 1 and not rows[0]["ok"]
    assert "50,000" in rows[0]["name"] and "90,000" in rows[0]["name"]
    assert "handoff.after_context_tokens" in rows[0]["fix"] and ".sdlc/config.json" in rows[0]["fix"]


def test_threshold_equal_to_first_pick_warns(tmp_path, monkeypatch):
    assert len(_rows(tmp_path, monkeypatch, {"after_context_tokens": 90_000}, {"first": 90_000})) == 1


def test_threshold_above_first_pick_is_silent(tmp_path, monkeypatch):
    assert _rows(tmp_path, monkeypatch, {"after_context_tokens": 90_001}, {"first": 90_000}) == []


def test_derived_cap_at_or_below_first_pick_warns(tmp_path, monkeypatch):
    # window 200k -> cap 90k; first pick 150k -> derived threshold = cap
    rows = _rows(tmp_path, monkeypatch, {}, {"first": 150_000, "window": 200_000})
    assert len(rows) == 1 and "90,000" in rows[0]["name"] and "150,000" in rows[0]["name"]


def test_derived_threshold_normally_clears_the_first_pick(tmp_path, monkeypatch):
    assert _rows(tmp_path, monkeypatch, {}, {"first": 60_000}) == []


def test_silent_without_a_heartbeat(tmp_path, monkeypatch):
    assert _rows(tmp_path, monkeypatch, {"after_context_tokens": 1_000}) == []


def test_silent_without_a_session_id(tmp_path, monkeypatch):
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)
    monkeypatch.delenv("CODEX_THREAD_ID", raising=False)
    monkeypatch.delenv("CODEX_SESSION_ID", raising=False)
    assert _rows(tmp_path, monkeypatch, {"after_context_tokens": 1_000}, {"first": 90_000},
                 transcript=False) == []


def test_silent_for_another_sessions_heartbeat(tmp_path, monkeypatch):
    assert _rows(tmp_path, monkeypatch, {"after_context_tokens": 1_000},
                 {"first": 90_000, "session": "other"}) == []


def test_silent_when_handoff_is_disabled_or_context_trigger_off(tmp_path, monkeypatch):
    assert _rows(tmp_path, monkeypatch, {"enabled": False, "after_context_tokens": 1_000},
                 {"first": 90_000}) == []


def test_a_newer_heartbeat_without_a_first_pick_does_not_shadow_an_older_one(lp, tmp_path):
    base = sb._backlog(tmp_path)
    _beat(base, first=70_000, name="1.json")
    d = pathlib.Path(base) / "state" / "heartbeat"
    (d / "2.json").write_text(json.dumps({"context": {"session": sb.SID, "first_pick": None, "at": 9.0}}))
    assert lp.session_context_block(str(base), sb.SID)["first_pick"] == 70_000


def test_silent_when_the_context_trigger_is_off_with_zero(tmp_path, monkeypatch):
    assert _rows(tmp_path, monkeypatch, {"after_context_tokens": 0}, {"first": 90_000}) == []


def test_unreadable_heartbeats_are_skipped(lp, tmp_path):
    base = sb._backlog(tmp_path)
    assert lp.session_context_block(str(base), sb.SID) is None            # no directory
    d = pathlib.Path(base) / "state" / "heartbeat"
    d.mkdir(parents=True)
    (d / "bad.json").write_text("{not json")
    (d / "str.json").write_text(json.dumps({"context": "x"}))
    assert lp.session_context_block(str(base), sb.SID) is None
