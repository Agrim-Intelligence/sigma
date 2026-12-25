"""#2519: the doctor's rate-card row reads local transcripts and names every unpriced model."""
import importlib.util
import json
import os
import pathlib
import re
import subprocess
import sys

import pytest

from git_identity_support import scoped_git_identity

ROOT = pathlib.Path(__file__).resolve().parents[1]
DOCTOR = ROOT / "skills" / "sigma-doctor" / "scripts" / "doctor.py"
SCRIPTS = ROOT / "skills" / "sigma-loop" / "scripts"
UNKNOWN = "claude-unknown-9"
PRICED = "claude-sonnet-5"
CANARY = "do-not-print-this-message-text"


def _module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


doctor = _module(DOCTOR, "doctor_2519")


def _slug(path):
    return re.sub(r"[^A-Za-z0-9]", "-", str(pathlib.Path(path).resolve()))


@pytest.fixture
def repo(tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    scoped_git_identity(tmp_path / "id", monkeypatch)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(home / ".claude"))
    root = tmp_path / "repo"
    (root / ".sdlc").mkdir(parents=True)
    (root / ".sdlc" / "config.json").write_text("{}", encoding="utf-8")
    return root


def _projects():
    return pathlib.Path(os.environ["CLAUDE_CONFIG_DIR"]) / "projects"


def _transcript(folder, relative, model, ts="2026-09-25T00:00:00Z", mtime=None):
    path = _projects() / folder / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"type": "assistant", "timestamp": ts, "message": {
        "id": "m", "role": "assistant", "model": model, "usage": {"input_tokens": 1},
        "content": CANARY}}) + "\n", encoding="utf-8")
    if mtime:
        os.utime(path, (mtime, mtime))
    return path


def _journal(root, model=PRICED, unpriced=0, ts="2026-09-25T00:00:00Z"):
    events = root / ".sdlc" / "events"
    events.mkdir(exist_ok=True)
    (events / "w.jsonl").write_text(json.dumps({
        "kind": "phase", "state": "end", "ts": ts, "unpriced_turns": unpriced,
        "model": model}) + "\n", encoding="utf-8")


def _state(root):
    return doctor._rate_card_coverage_state(root / ".sdlc")


def _patched_phase_report(monkeypatch, **values):
    """Serve the doctor a phase_report with other bounds or another card."""
    module = _module(SCRIPTS / "phase_report.py", "phase_report_patched_2519")
    for name, value in values.items():
        monkeypatch.setattr(module, name, value, raising=False)
    real = doctor._load_loop_script
    monkeypatch.setattr(doctor, "_load_loop_script",
                        lambda name: module if name == "phase_report" else real(name))


def test_documented_check_command_reports_missing(repo):
    _transcript(_slug(repo), "s1.jsonl", UNKNOWN)
    done = subprocess.run([sys.executable, str(DOCTOR), "check", ".sdlc"], cwd=repo,
                          capture_output=True, text=True, timeout=120, check=False)
    lines = [ln for ln in done.stdout.splitlines() if "rate card prices" in ln]
    assert lines and "MISSING —" in lines[0] and UNKNOWN in lines[0], done.stdout + done.stderr
    assert CANARY not in done.stdout


def test_only_priced_transcripts_are_ready(repo):
    _transcript(_slug(repo), "s1.jsonl", PRICED)
    state = _state(repo)
    assert state.startswith("READY") and "1 local transcript file(s)" in state, state


def test_model_used_before_its_first_price_is_unpriced(repo):
    _transcript(_slug(repo), "s1.jsonl", "claude-sonnet-5-6", ts="2026-12-20T23:59:59Z")
    assert _state(repo).startswith("MISSING —")


def test_one_missing_token_kind_is_unpriced(repo, monkeypatch):
    rows = _module(SCRIPTS / "phase_report.py", "phase_report_rows_2519").load_rate_rows()
    cut = [r for r in rows if not (r["model"] == PRICED and r["rate_kind"] == "cache_write_1h")]
    _patched_phase_report(monkeypatch, load_rate_rows=lambda csv_path=None: cut)
    _transcript(_slug(repo), "s1.jsonl", PRICED)
    assert _state(repo).startswith("MISSING —")


def test_neither_source_says_nothing_was_checked(repo):
    state = _state(repo)
    assert state.startswith("NOT CHECKED") and "nothing could be checked" in state, state


def test_journal_ready_without_transcripts_stays_ready_with_a_note(repo):
    _journal(repo)
    state = _state(repo)
    assert state.startswith("READY") and "no readable local transcripts" in state, state


def test_transcript_missing_wins_over_journal_ready(repo):
    _journal(repo)
    _transcript(_slug(repo), "s1.jsonl", UNKNOWN)
    state = _state(repo)
    assert state.startswith("MISSING —") and UNKNOWN in state, state


def test_journal_missing_wins_over_transcript_ready(repo):
    _journal(repo, model=UNKNOWN, unpriced=1)
    _transcript(_slug(repo), "s1.jsonl", PRICED)
    state = _state(repo)
    assert state.startswith("MISSING —") and UNKNOWN in state, state
    assert "1 local transcript file(s)" in state, state


def test_both_missing_name_both_models(repo):
    _journal(repo, model="claude-journal-only-9", unpriced=1)
    _transcript(_slug(repo), "s1.jsonl", UNKNOWN)
    state = _state(repo)
    assert UNKNOWN in state and "claude-journal-only-9" in state, state


def test_mixed_journal_event_names_only_the_unpriced_id(repo):
    _journal(repo, model=PRICED + "," + UNKNOWN, unpriced=1)
    state = _state(repo)
    assert UNKNOWN in state and PRICED not in state, state


def test_journal_gap_whose_models_all_have_rates_says_so(repo):
    _journal(repo, model=PRICED, unpriced=1)
    state = _state(repo)
    assert state.startswith("MISSING —") and "has a rate now" in state and PRICED in state, state
    assert "add the missing price" not in state


def test_journal_timestamp_is_normalised_on_a_release_day(repo, monkeypatch):
    rows = [{"model": "claude-noon-1", "rate_kind": kind, "usd_per_mtok": 1.0,
             "usd_per_request": None, "effective_from": "2026-12-21 12:00:00",
             "effective_to": None, "source": "t"}
            for kind in ("input", "output", "cache_read", "cache_write_5m", "cache_write_1h")]
    _patched_phase_report(monkeypatch, load_rate_rows=lambda csv_path=None: rows)
    _journal(repo, model="claude-noon-1", unpriced=1, ts="2026-12-21T06:00:00Z")
    assert "add the missing price" in _state(repo)
    _journal(repo, model="claude-noon-1", unpriced=1, ts="2026-12-21T13:00:00Z")
    assert "has a rate now" in _state(repo)


def test_subagent_transcript_under_another_slug_is_scanned(repo):
    _transcript(_slug(repo), "s1.jsonl", PRICED)
    _transcript("-home-user", "s1/subagents/agent-a.jsonl", UNKNOWN)
    assert UNKNOWN in _state(repo)


def test_main_transcript_under_another_slug_is_scanned(repo):
    (_projects() / _slug(repo) / "s1").mkdir(parents=True)
    _transcript("-home-user", "s1.jsonl", UNKNOWN)
    assert UNKNOWN in _state(repo)


def test_session_known_only_by_its_file_reaches_its_subagents(repo):
    _transcript(_slug(repo), "s1.jsonl", PRICED)
    (_projects() / "-home-user" / "s2" / "subagents").mkdir(parents=True)
    _transcript("-home-user", "s2/subagents/agent-a.jsonl", UNKNOWN)
    assert _state(repo).startswith("READY")          # an unrelated session is not ours


def test_folder_of_a_removed_worktree_is_scanned(repo):
    _transcript(_slug(repo) + "--sdlc-work-2519", "s1.jsonl", UNKNOWN)
    assert UNKNOWN in _state(repo)


def test_sibling_repository_folder_is_not_scanned(repo):
    _transcript(_slug(repo) + "-other", "s1.jsonl", UNKNOWN)
    assert _state(repo).startswith("NOT CHECKED")


def test_configured_worktree_dir_names_the_worktree_folders(repo):
    (repo / ".sdlc" / "config.json").write_text(
        json.dumps({"work": {"worktree_dir": ".trees"}}), encoding="utf-8")
    _transcript(_slug(repo / ".trees") + "-7", "s1.jsonl", UNKNOWN)
    assert UNKNOWN in _state(repo)


def test_worktree_dir_holding_the_repository_adds_no_prefix(repo):
    (repo / ".sdlc" / "config.json").write_text(
        json.dumps({"work": {"worktree_dir": ".."}}), encoding="utf-8")
    _transcript(_slug(repo.parent) + "-neighbour", "s1.jsonl", UNKNOWN)
    assert _state(repo).startswith("NOT CHECKED")


def test_a_worktrees_sdlc_resolves_the_main_checkout(repo):
    git = lambda *args: subprocess.run(
        ["git", "-C", str(repo), "-c", "user.email=a@b", "-c", "user.name=a",
         "-c", "commit.gpgsign=false", *args], check=True, capture_output=True)
    git("init", "-q")
    git("add", ".sdlc/config.json")
    git("commit", "-qm", "x")
    worktree = repo / ".sdlc" / "work" / "1"
    git("worktree", "add", "-q", str(worktree), "-b", "g")
    _transcript(_slug(repo), "s1.jsonl", UNKNOWN)
    assert UNKNOWN in doctor._rate_card_coverage_state(worktree / ".sdlc")


def test_newest_files_are_read_first_and_the_file_bound_is_said(repo, monkeypatch):
    _patched_phase_report(monkeypatch, TRANSCRIPT_SCAN_MAX_FILES=1)
    _transcript(_slug(repo), "a-old.jsonl", PRICED, mtime=1_000)
    _transcript(_slug(repo), "b-new.jsonl", UNKNOWN, mtime=2_000)
    state = _state(repo)
    assert UNKNOWN in state and "cut short" in state and "scanned 1 file(s)" in state, state


@pytest.mark.parametrize("bound", ["TRANSCRIPT_SCAN_MAX_FILES", "TRANSCRIPT_SCAN_MAX_BYTES"])
def test_truncated_scan_with_nothing_unpriced_is_partial_not_ready(repo, monkeypatch, bound):
    first = _transcript(_slug(repo), "a.jsonl", PRICED, mtime=2_000)
    _transcript(_slug(repo), "b.jsonl", UNKNOWN, mtime=1_000)
    limit = 1 if bound.endswith("FILES") else first.stat().st_size
    _patched_phase_report(monkeypatch, **{bound: limit})
    _journal(repo)
    state = _state(repo)
    assert state.startswith("PARTIAL") and "cut short" in state, state


def test_a_line_longer_than_the_byte_bound_is_not_loaded(repo, monkeypatch):
    path = _transcript(_slug(repo), "a.jsonl", UNKNOWN)
    _patched_phase_report(monkeypatch, TRANSCRIPT_SCAN_MAX_BYTES=path.stat().st_size - 2)
    state = _state(repo)
    assert state.startswith("PARTIAL") and UNKNOWN not in state, state
    assert "scanned 0 file(s)" in state, state


def test_unreadable_transcript_is_counted_and_is_partial(repo):
    _transcript(_slug(repo), "a.jsonl", PRICED)
    os.symlink("/nonexistent-2519", _projects() / _slug(repo) / "b.jsonl")
    state = _state(repo)
    assert state.startswith("PARTIAL") and "1 unreadable" in state, state


def test_a_model_id_that_would_break_the_line_is_not_echoed(repo):
    _transcript(_slug(repo), "a.jsonl", "bad\nid")
    state = _state(repo)
    assert state.startswith("MISSING —") and "\n" not in state, state


@pytest.mark.parametrize("locked", ["subagents", "subagents/workflows"])
def test_unlistable_subagents_folder_is_partial_not_ready(repo, monkeypatch, locked):
    _transcript(_slug(repo), "s1.jsonl", PRICED)
    _transcript(_slug(repo), "s1/subagents/workflows/w1/agent-a.jsonl", UNKNOWN)
    target = _projects() / _slug(repo) / "s1" / locked
    # injected, because a permission bit does not stop root
    scandir, listdir = os.scandir, os.listdir

    def deny(real):
        def listing(path=".", *args):
            if not isinstance(path, int) and pathlib.Path(path) == target:
                raise PermissionError(13, "denied", str(path))
            return real(path, *args)
        return listing

    monkeypatch.setattr(os, "scandir", deny(scandir))
    monkeypatch.setattr(os, "listdir", deny(listdir))
    state = _state(repo)
    assert state.startswith("PARTIAL") and "1 unreadable" in state, state


def test_nested_subagent_transcript_is_scanned(repo):
    _transcript(_slug(repo), "s1.jsonl", PRICED)
    _transcript(_slug(repo), "s1/subagents/workflows/w1/agent-a.jsonl", UNKNOWN)
    state = _state(repo)
    assert state.startswith("MISSING —") and UNKNOWN in state, state


def test_symlinked_folder_under_subagents_is_not_followed(repo, tmp_path):
    _transcript(_slug(repo), "s1.jsonl", PRICED)
    outside = _transcript("-home-user", "other/agent-a.jsonl", UNKNOWN).parent
    subagents = _projects() / _slug(repo) / "s1" / "subagents"
    subagents.mkdir(parents=True)
    os.symlink(outside, subagents / "link")
    state = _state(repo)
    assert state.startswith("READY"), state


def test_model_priced_only_later_is_not_said_to_have_no_rate_at_all(repo):
    _transcript(_slug(repo), "s1.jsonl", "claude-sonnet-5-6", ts="2026-12-20T23:59:59Z")
    state = _state(repo)
    assert state.startswith("MISSING —") and "claude-sonnet-5-6" in state, state
    assert "no rate effective at the time of use" in state and "add its price" not in state, state


def test_a_file_named_subagents_and_other_suffixes_are_ignored(repo):
    _transcript(_slug(repo), "s1.jsonl", PRICED)
    _transcript(_slug(repo), "s1/subagents/agent-a.meta.json", UNKNOWN)
    (_projects() / _slug(repo) / "s3").mkdir()          # a session folder with no subagents/
    (_projects() / _slug(repo) / "s2").mkdir()
    (_projects() / _slug(repo) / "s2" / "subagents").write_text("x", encoding="utf-8")
    state = _state(repo)
    assert state.startswith("READY") and "unreadable" not in state, state


def _lines(repo, *turns):
    """One transcript holding (message id or None, model, timestamp) lines."""
    path = _projects() / _slug(repo) / "s1.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps({"type": "assistant", "timestamp": ts, "message": dict(
        {"role": "assistant", "model": model, "usage": {"input_tokens": 1}},
        **({"id": mid} if mid else {}))}) + "\n" for mid, model, ts in turns), encoding="utf-8")


def test_turns_are_counted_by_message_id_not_by_line(repo):
    ts = "2026-09-25T00:00:00Z"
    _lines(repo, *[("a", UNKNOWN, ts)] * 3, ("b", UNKNOWN, ts), (None, UNKNOWN, ts), (None, UNKNOWN, ts))
    assert "(4 turn(s))" in _state(repo)


def test_snapshots_are_judged_by_the_turn_price_transcript_keeps(repo):
    # earliest timestamp: the turn started before sonnet 5.6 had a price
    _lines(repo, ("a", "claude-sonnet-5-6", "2026-12-21T00:00:01Z"),
           ("a", "claude-sonnet-5-6", "2026-12-20T23:59:59Z"))
    assert "(1 turn(s))" in _state(repo)
    # last model
    _lines(repo, ("a", UNKNOWN, "2026-09-25T00:00:00Z"), ("a", PRICED, "2026-09-25T00:00:01Z"))
    assert _state(repo).startswith("READY")


def test_journal_model_priced_only_later_is_worded_as_at_the_time_of_use(repo):
    _journal(repo, model="claude-sonnet-5-6", unpriced=1, ts="2026-12-20T23:59:59Z")
    state = _state(repo)
    assert "claude-sonnet-5-6" in state and "no rate effective at the time of use" in state, state
    assert "add the missing price" in state and "add its price" not in state, state


def test_journal_gap_with_no_model_recorded_asks_for_no_price(repo):
    _journal(repo, model="", unpriced=1)
    state = _state(repo)
    assert state.startswith("MISSING —") and "no model recorded" in state, state
    assert "add the missing price" not in state, state


def test_files_without_a_model_turn_are_not_called_priced(repo):
    path = _projects() / _slug(repo) / "s1.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text('{"type": "user"}\n', encoding="utf-8")
    state = _state(repo)
    assert state.startswith("NOT CHECKED") and "no model turn" in state, state
    assert "priced models" not in state, state
    _journal(repo)
    state = _state(repo)
    assert state.startswith("READY") and "no model turn" in state, state
    assert "priced models" not in state, state


def test_an_empty_file_counts_as_read_and_a_mixed_gap_counts_the_modelless_records(repo):
    path = _projects() / _slug(repo) / "s1.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text("", encoding="utf-8")
    events = repo / ".sdlc" / "events"
    events.mkdir()
    (events / "w.jsonl").write_text("".join(json.dumps({
        "kind": "phase", "state": "end", "ts": "2026-09-25T00:00:00Z", "unpriced_turns": 1,
        "model": model}) + "\n" for model in (PRICED, "")), encoding="utf-8")
    state = _state(repo)
    assert "1 with no model recorded" in state and "1 local transcript file(s) read" in state, state
