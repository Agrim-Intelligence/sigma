"""`phase_report.py cost --all` counters and the merged set from both local stores (#2520).

Every test drives the documented gesture, the CLI, over hand-written journal and action-log lines.

Run: python3 -m pytest tests/test_cost_counters.py
"""
import json

import test_cost_rollup as R

NOCOVER = "action log does not cover this goal from its claim"
UNKNOWN = "merge state unknown on this machine (not counted): "


def _a(kind, ts=None, **fields):
    row = {"ts": ts or "2026-01-01T00:00:00.000Z", "kind": kind, "actor": "loop"}
    row.update({k: str(v) for k, v in fields.items()})
    return row


def _log(sdlc, goal, rows):
    """Rows are written in order; each gets its own stamp so read_goal's sort keeps that order."""
    directory = sdlc / "state" / "log"
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / f"{goal}.jsonl").open("w") as handle:
        for i, row in enumerate(rows):
            row = dict(row)
            if row["ts"] == "2026-01-01T00:00:00.000Z":
                row["ts"] = f"2026-01-01T00:{i // 60:02d}:{i % 60:02d}.000Z"
            handle.write(json.dumps(row) + "\n")


def _verdict(phase, verdict):
    return _a("verdict", phase=phase, verdict=verdict)


def _gate(gate, verdict="pass", why=None):
    return _a("gate", gate=gate, verdict=verdict, **({"why": why} if why else {}))


def _recorded(result):
    return _a("recorded", result=result)


def _verify(ok):
    return _a("verify_run", ok=ok, exit=0 if ok else 1)


def _jgate(goal, gate, verdict):
    return R._row("gate", goal, gate=gate, verdict=verdict)


def _run(tmp_path, *args, journal=True, rows=(), logs=None):
    sdlc = R._sdlc(tmp_path, journal=journal)
    R._put(sdlc, rows)
    for goal, log in (logs or {}).items():
        _log(sdlc, goal, log)
    result = R._cost(tmp_path, "--all", sdlc, *args)
    assert result.returncode == 0, result.stderr
    assert "Traceback" not in result.stderr
    return result.stdout.splitlines()


def _counters(out, goal):
    at = next((i for i, line in enumerate(out) if line.startswith(f"  {goal}: ")), None)
    assert at is not None, out
    parts = [part.split(": ", 1) for part in out[at + 1].strip().split(" | ")] if at + 1 < len(out) else []
    assert parts and all(len(p) == 2 for p in parts), out
    return dict(parts)


def _unknown(out):
    lines = [line for line in out if line.startswith(UNKNOWN)]
    return lines[0][len(UNKNOWN):] if lines else ""


def _listed(out):
    return [line.split(":")[0].strip() for line in out if " | hosts: " in line]


DONE = [_a("merged", pr=1), _recorded("done")]


def test_merged_goal_shows_all_six_counters(tmp_path):
    log = [_a("claimed"), _verdict("plan_review", "block"), _verdict("plan_review", "pass"),
           _verify(False), _a("model_choice", signal="escalated: lane"),
           _a("model_choice", signal="predicted: size"),
           _verdict("review", "approve"), _recorded("parked")] + DONE
    out = _run(tmp_path, rows=[R._merge("1")], logs={"1": log})
    assert _counters(out, "1") == {"plan-review rounds": "2", "code-review rounds": "1",
                                   "send-backs": "1", "parks": "1", "escalations": "1",
                                   "first verify": "fail"}
    assert any("a log resumed in another container can be partial" in line for line in out)
    assert out[0] == "cost rollup: records on this machine"
    by_host = _run(tmp_path / "h", "--by", "host", rows=[R._merge("1")], logs={"1": log})
    assert not any("plan-review rounds" in line for line in by_host)


def test_action_log_merges_are_listed_with_the_journal_off(tmp_path):
    log = [_a("claimed")] + DONE
    out = _run(tmp_path, journal=False, logs={"1": log})
    assert "journal: off (journal.enabled is not true); journal not read" in out
    assert "merged goals: 1" in out
    assert "  1: unavailable (journal off) | hosts: unknown" in out
    assert "priced total: unavailable (journal off)" in out
    text = "\n".join(out)
    assert "unpriced attempts" not in text and "mixed-host" not in text and "$" not in text
    assert _counters(out, "1")["send-backs"].startswith("unavailable (")
    # each source of merge evidence on its own: the `merged` row, with no `recorded` row at all
    out = _run(tmp_path / "m", journal=False, logs={"2": [_a("claimed"), _a("merged", pr=1)]})
    assert _listed(out) == ["2"]
    # nothing anywhere: the short report
    out = _run(tmp_path / "n", journal=False)
    assert not any(line.startswith("merged goals") for line in out)
    # --window with only the done stamp; and a `merged` stamp wins over a newer done row
    old, new = "2020-01-01T00:00:00.000Z", R._ts(3600)
    logs = {"1": [_a("claimed", old), _a("recorded", old, result="review"),
                  _a("recorded", new, result="done")],
            "2": [_a("claimed", old), _a("recorded", old, result="review"),
                  _a("recorded", old, result="done")],
            "3": [_a("claimed", old), _a("merged", old, pr=1), _a("recorded", old, result="review"),
                  _a("recorded", new, result="done")]}
    out = _run(tmp_path / "w", "--window", "7", journal=False, logs=logs)
    assert _listed(out) == ["1"]


def test_merged_in_both_sources_is_one_goal(tmp_path):
    out = _run(tmp_path, rows=[R._merge("1"), R._merge("2")], logs={"1": [_a("claimed")] + DONE})
    assert "merged goals: 2" in out
    assert _listed(out) == ["1", "2"]
    assert _counters(out, "2")["parks"] == f"unavailable ({NOCOVER})"


def test_reconcile_observed_merge_without_a_merged_row_is_listed(tmp_path):
    base = [_a("claimed"), _a("worktree_start")]
    logs = {"1": base + [_recorded("review"), _recorded("done")],
            "2": base + [_a("merge_armed", pr=2), _recorded("done")],
            "3": base + [_gate("post_review"), _recorded("done")]}
    out = _run(tmp_path, journal=False, logs=logs)
    assert _listed(out) == ["1", "2", "3"]
    assert not _unknown(out)


def test_done_without_a_pull_request_sign_reads_state_unknown(tmp_path):
    out = _run(tmp_path, journal=False, logs={"1": [_a("claimed"), _recorded("done")]})
    assert _unknown(out) == "1 (done with no pull request sign)"
    assert "merged goals: 0" in out
    for mode in ("host", "model"):
        by = _run(tmp_path / mode, "--by", mode, journal=False,
                  logs={"1": [_a("claimed"), _recorded("done")]})
        assert _unknown(by) == "1 (done with no pull request sign)", mode
    # a claim alone is no sign and no done: not listed, and the short report stays
    out = _run(tmp_path / "c", journal=False, logs={"2": [_a("claimed")]})
    assert not _unknown(out) and not any(line.startswith("merged goals") for line in out)


def test_park_or_fail_after_a_pull_request_reads_state_unknown(tmp_path):
    between = "parked or failed between the pull request and done"
    c = [_a("claimed")]
    logs = {"1": c + [_recorded("review"), _recorded("parked")],
            "2": c + [_recorded("review"), _recorded("parked"), _recorded("done")],
            "3": c + [_recorded("review"), _recorded("failed")],
            "4": c + [_recorded("review"), _recorded("failed"), _recorded("done")],
            "5": c + [_gate("post_review")],
            "6": c + [_recorded("done"), _recorded("parked")],
            "7": c + [_recorded("review"), _recorded("parked"), _a("merged", pr=1), _recorded("done")],
            "8": c + [_recorded("review")],
            # a park BEFORE the sign does not stop the merge
            "13": c + [_recorded("parked"), _a("merge_armed", pr=13), _recorded("done")],
            # a sign AFTER the last done is no sign for that done
            "14": c + [_recorded("done"), _gate("post_review")],
            # a sign before a last result that is not done does not merge the goal
            "15": c + [_recorded("review"), _recorded("review")],
            # only a park after the LAST sign before done stops the merge
            "16": c + [_gate("post_review"), _recorded("parked"), _gate("post_review"),
                       _recorded("done")]}
    rows = [_jgate("9", "post_review", "pass"), _jgate("10", "merge", "pass"),
            _jgate("11", "post_review", "pass"), _jgate("12", "post_review", "pass"),
            R._merge("12")]
    logs["10"] = c
    out = _run(tmp_path, rows=rows, logs=logs)
    assert _listed(out) == ["7", "12", "13", "16"]
    assert _unknown(out) == ", ".join([
        "1 (last recorded parked)", f"2 ({between})", "3 (last recorded failed)",
        f"4 ({between})", "5 (pull request sign, no recorded result)",
        "6 (last recorded parked)", "8 (awaiting merge)",
        "9 (journal shows a pull request, no action log here)",
        "10 (journal shows a pull request, the action log here shows none)",
        "11 (journal shows a pull request, no action log here)",
        "14 (done with no pull request sign)", "15 (awaiting merge)"])


def test_merge_gate_row_is_a_pull_request_sign_but_a_waiver_is_not(tmp_path):
    c = [_a("claimed")]
    logs = {"1": c + [_gate("merge", "warn", "work: refusing remote branch delete"), _recorded("done")],
            "2": c + [_gate("merge")],
            "3": c + [_gate("merge", "warn", "sealed acceptance retired: reason=x"), _recorded("done")],
            "4": c + [_gate("merge", "warn", "quality ratchet waiver recorded: metric=m"),
                      _recorded("done")]}
    out = _run(tmp_path, journal=False, logs=logs)
    assert _listed(out) == ["1"]
    assert _unknown(out) == ", ".join([
        "2 (pull request sign, no recorded result)", "3 (done with no pull request sign)",
        "4 (done with no pull request sign)"])


def test_one_block_in_three_stores_counts_once(tmp_path):
    log = [_a("claimed"), _verdict("plan_review", "block"), _verdict("review", "block"),
           _gate("post_review", "block"), _recorded("parked"),
           _a("model_choice", signal="escalated: lane")] + DONE
    rows = [R._merge("1"), _jgate("1", "plan_review", "block"), _jgate("1", "post_review", "block"),
            R._row("review_posted", "1", evidence_id="e1", verdict="block"),
            R._row("review_posted", "1", evidence_id="e1", verdict="block", comment_id=2),
            R._row("park", "1", why="x"),
            R._row("model_choice", "1", signal="escalated: lane"),
            R._row("model_choice", "1", signal="predicted: size")]
    got = _counters(_run(tmp_path, rows=rows, logs={"1": log}), "1")
    assert got["plan-review rounds"] == "1" and got["code-review rounds"] == "1"
    assert got["send-backs"] == "2" and got["parks"] == "1" and got["escalations"] == "1"
    # a second journal-only post-PR round (and its block) is added to the log's one
    rows += [_jgate("1", "post_review", "block") | {"why": "again"}]
    got = _counters(_run(tmp_path / "x", rows=rows, logs={"1": log}), "1")
    assert got["code-review rounds"] == "2" and got["send-backs"] == "3"
    # no action log: the journal alone, as a floor
    got = _counters(_run(tmp_path / "j", rows=rows), "1")
    assert got["plan-review rounds"] == "at least 1" and got["code-review rounds"] == "at least 2"
    assert got["send-backs"] == "at least 3" and got["parks"] == "at least 1"
    assert got["escalations"] == "at least 1"


    # reconcile writes review_posted with no evidence_id: each row id is its own round
    posted = [R._merge("1")] + [R._row("review_posted", "1", id=i, verdict="block") for i in ("p1", "p2")]
    got = _counters(_run(tmp_path / "r", rows=posted), "1")
    assert got["code-review rounds"] == "at least 2" and got["send-backs"] == "at least 2"
    # an action-log post_review row without a review verdict is not a round
    odd = [_a("claimed"), _gate("post_review", "skipped"), _gate("post_review", "pass")] + DONE
    got = _counters(_run(tmp_path / "o", journal=False, logs={"1": odd}), "1")
    assert got["code-review rounds"] == "1"


def test_post_review_after_a_new_verify_is_a_second_round(tmp_path):
    head = [_a("claimed"), _verdict("plan_review", "pass"), _verdict("review", "approve")]
    tail = [_gate("post_review")] + DONE
    for name, middle, rounds in (("new", [_verify(True)], "2"), ("none", [], "1"),
                                 ("held", [_a("verify_run", exit=4)], "1")):
        got = _counters(_run(tmp_path / name, journal=False, logs={"1": head + middle + tail}), "1")
        assert got["code-review rounds"] == rounds, name


def test_opposite_verdicts_are_not_paired(tmp_path):
    log = [_a("claimed"), _verdict("review", "send-back"), _gate("post_review", "pass")] + DONE
    got = _counters(_run(tmp_path, journal=False, logs={"1": log}), "1")
    assert got["code-review rounds"] == "2" and got["send-backs"] == "1"


def test_zero_needs_a_log_that_covers_the_goal(tmp_path):
    log = [_verdict("plan_review", "pass"), _verdict("review", "approve")] + DONE
    got = _counters(_run(tmp_path / "u", journal=False, logs={"1": log}), "1")
    assert got["plan-review rounds"] == "at least 1" and got["code-review rounds"] == "at least 1"
    for name in ("send-backs", "parks", "escalations", "first verify"):
        assert got[name] == f"unavailable ({NOCOVER})", name
    got = _counters(_run(tmp_path / "c", journal=False, logs={"1": [_a("claimed")] + log}), "1")
    assert got == {"plan-review rounds": "1", "code-review rounds": "1", "send-backs": "0",
                   "parks": "0", "escalations": "0",
                   "first verify": "unavailable (no verify run recorded)"}
    got = _counters(_run(tmp_path / "p", journal=False,
                         logs={"1": [_recorded("parked")] + log}), "1")
    assert got["parks"] == "at least 1"


def test_no_send_back_zero_without_a_code_verdict(tmp_path):
    c = [_a("claimed")]
    logs = {"1": c + [_verdict("plan_review", "pass")] + DONE,
            "2": c + [_verdict("review", "approve")] + DONE,
            "3": c + [_verdict("plan_review", "warn"), _verdict("review", "block")] + DONE}
    out = _run(tmp_path, journal=False, logs=logs)
    assert _counters(out, "1")["send-backs"] == "unavailable (no code-review verdict recorded)"
    assert _counters(out, "1")["code-review rounds"] == "unavailable (no code-review verdict recorded)"
    assert _counters(out, "2")["send-backs"] == "unavailable (no plan-review verdict recorded)"
    assert _counters(out, "3")["send-backs"] == "1"


def test_first_verify_is_the_first_real_run(tmp_path):
    c = [_a("claimed")]
    logs = {"1": c + [_a("verify_run", exit=2), _verify(False), _verify(True)] + DONE,
            "2": c + [_verify(True), _verify(False)] + DONE,
            "3": c + [_a("verify_run", exit=5)] + DONE}
    out = _run(tmp_path, journal=False, logs=logs)
    assert _counters(out, "1")["first verify"] == "fail"
    assert _counters(out, "2")["first verify"] == "pass"
    assert _counters(out, "3")["first verify"] == "unavailable (no verify run recorded)"


def test_a_non_string_stamp_makes_only_that_goal_unreadable(tmp_path):
    bad = [_a("claimed"), _a("recorded", result="done") | {"ts": 5}]
    sdlc = tmp_path / ".sdlc" / "state" / "log"             # a line too deeply nested to parse
    sdlc.mkdir(parents=True)
    (sdlc / "3.jsonl").write_text("[" * 100_000 + "\n")
    out = _run(tmp_path, rows=[R._merge("1"), R._merge("2"), R._merge("3")],
               logs={"1": bad, "2": [_a("claimed")] + DONE})
    assert set(_counters(out, "3").values()) == {"unavailable (action log unreadable)"}
    assert set(_counters(out, "1").values()) == {"unavailable (action log unreadable)"}
    assert _counters(out, "2")["parks"] == "0"
    assert "warning: 2 action log file(s) unreadable; counters are incomplete" in out


def test_symlinked_or_missing_log_reads_unavailable_with_reason(tmp_path):
    sdlc = R._sdlc(tmp_path)
    R._put(sdlc, [R._merge("1"), R._merge("2")])
    elsewhere = tmp_path / "elsewhere"
    _log(elsewhere, "x", [_a("claimed")] + DONE)
    target = elsewhere / "state" / "log" / "x.jsonl"
    (sdlc / "state" / "log").mkdir(parents=True)
    (sdlc / "state" / "log" / "1.jsonl").symlink_to(target)
    (sdlc / "state" / "log" / "3.jsonl").symlink_to(target)
    (sdlc / "state" / "log" / "4.jsonl").mkdir()
    out = R._cost(tmp_path, "--all", sdlc).stdout.splitlines()
    assert _listed(out) == ["1", "2"]
    assert set(_counters(out, "1").values()) == {"unavailable (action log is a symlink)"}
    assert _counters(out, "2")["parks"] == f"unavailable ({NOCOVER})"
    assert _unknown(out) == "3 (action log not readable), 4 (action log not readable)"
    assert "warning: 3 action log file(s) unreadable; counters are incomplete" in out
