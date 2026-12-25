"""`cost --all --batch`: the supervising session's tokens and cost, and the batch's goals (#2520).

The record is written by `batch_state.py supervisor` and priced by `phase_report.py` from the
session's own local transcript.

Run: python3 -m pytest tests/test_cost_supervisor.py
"""
import calendar
import json
import os
import subprocess
import sys
import time

import test_cost_rollup as R

BATCH_SCRIPT = R.ROOT / "skills" / "sigma-orchestrate" / "scripts" / "batch_state.py"
sys.path.insert(0, str(BATCH_SCRIPT.parent))
import batch_state as B  # noqa: E402

SONNET = "claude-sonnet-5"
SINCE = "2026-12-10T00:00:00Z"
AT = calendar.timegm(time.strptime(SINCE, "%Y-%m-%dT%H:%M:%SZ"))
SID = "11111111-2222-4333-8444-555555555555"
TAIL = "(as of this read; includes any unrelated work of that session)"
SUP = "supervising session"
MISSING = "no merge record on this machine (cost and counters unavailable): "


def _turn(mid, ts, model=SONNET, tokens_in=0, out=0, read=0, w5m=0, w1h=0):
    return {"type": "assistant", "timestamp": ts, "message": {
        "role": "assistant", "id": mid, "model": model, "usage": {
            "input_tokens": tokens_in, "output_tokens": out, "cache_read_input_tokens": read,
            "cache_creation": {"ephemeral_5m_input_tokens": w5m, "ephemeral_1h_input_tokens": w1h}}}}


def _jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))


def _project(tmp_path):
    return tmp_path / "claude" / "projects" / "p"


def _transcript(tmp_path, main, sub=None, sid=SID):
    if main is not None:
        _jsonl(_project(tmp_path) / f"{sid}.jsonl", main)
    if sub is not None:
        _jsonl(_project(tmp_path) / sid / "subagents" / "agent-1.jsonl", sub)


def _record(session=SID, at=AT, host="claude"):
    return {"at": at, "session": session, "host": host}


def _batch(sdlc, goals=(101,), records=None, name="b1"):
    tdir = sdlc / "state" / "orchestrate" / name
    tdir.mkdir(parents=True, exist_ok=True)
    (tdir / "goals.json").write_text(json.dumps({"goals": [{"n": n} for n in goals]}))
    if records is not None:
        _jsonl(tdir / "supervisors.jsonl", records)
    return tdir


def _env(tmp_path):
    env = {k: v for k, v in os.environ.items()
           if k not in ("CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID")}
    env.update(HOME=str(tmp_path / "home"), CLAUDE_CONFIG_DIR=str(tmp_path / "claude"),
               CODEX_HOME=str(tmp_path / "codex"))
    return env


def _cost(tmp_path, *args):
    return subprocess.run([sys.executable, str(R.SCRIPT), "cost", "--all",
                           str(tmp_path / ".sdlc"), *args],
                          cwd=str(tmp_path), capture_output=True, text=True, env=_env(tmp_path))


def _run(tmp_path, *args, batch="b1"):
    result = _cost(tmp_path, "--batch", batch, *args)
    assert result.returncode == 0, result.stderr
    assert "Traceback" not in result.stderr
    return result.stdout.splitlines()


def _setup(tmp_path, goals=(101, 102), records=None, rows=None):
    sdlc = R._sdlc(tmp_path)
    R._put(sdlc, R._hand_sum_rows() if rows is None else rows)
    _batch(sdlc, goals, records)
    return sdlc


def _sup(out):
    return [line for line in out if line.startswith(SUP)]


def _one(tmp_path):
    lines = _sup(_run(tmp_path))
    assert len(lines) == 1, lines
    return lines[0]


def test_supervisor_record_keeps_first_start_and_one_row_per_session(tmp_path):
    tdir = tmp_path / "T"
    tdir.mkdir()

    def record(**ids):
        env = dict(_env(tmp_path), **ids)
        done = subprocess.run([sys.executable, str(BATCH_SCRIPT), "supervisor", str(tdir)],
                              capture_output=True, text=True, env=env)
        assert done.returncode == 0, done.stderr
        return [json.loads(x) for x in (tdir / "supervisors.jsonl").read_text().splitlines()]

    before = time.time()
    first = record(CLAUDE_CODE_SESSION_ID="one", CODEX_THREAD_ID="ignored")
    assert [(r["session"], r["host"]) for r in first] == [("one", "claude")]
    assert before <= first[0]["at"] <= time.time()
    assert record(CLAUDE_CODE_SESSION_ID="one") == first
    rows = record(CODEX_THREAD_ID="two")
    assert rows[0] == first[0] and (rows[1]["session"], rows[1]["host"]) == ("two", "codex")
    rows = record()
    assert (rows[2]["session"], rows[2]["host"]) == ("", "unknown")
    assert record() == rows


def test_publish_and_fetch_union_supervisors_across_machines(tmp_path):
    bare = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True)
    clones = []
    for name in ("local", "cloud"):
        clone = tmp_path / name
        subprocess.run(["git", "init", "-q", str(clone)], check=True)
        subprocess.run(["git", "-C", str(clone), "remote", "add", "origin", str(bare)], check=True)
        clones.append(clone)

    def tdir(name, *sessions):
        _jsonl(tmp_path / name / "supervisors.jsonl",
               [_record(session=s, at=at) for s, at in sessions])
        (tmp_path / name / "tracker.md").write_text("batch o\n")  # a file publish already carried
        return tmp_path / name

    B.publish(clones[0], "o", tdir("t1", ("a", 1)))
    B.publish(clones[1], "o", tdir("t2", ("b", 2)))
    out = tdir("out", ("c", 3))
    B.fetch(clones[0], "o", out)
    rows = [json.loads(x) for x in (out / "supervisors.jsonl").read_text().splitlines()]
    assert [r["session"] for r in rows] == ["a", "b", "c"]


def test_batch_totals_equal_the_hand_sum(tmp_path):
    # claude-sonnet-5 $/Mtok: input 2, output 10, cache read 0.20, write 5m 2.50, write 1h 4.
    # main m1: 1M*2 + 100k*10 + 1M*0.20 + 400k*2.50 + 250k*4 = 2.00+1.00+0.20+1.00+1.00 = $5.20
    # subagent m2: 500k*2 + 50k*10 = $1.50. The turn before `at` is not counted.
    # tokens: 1,500,000 uncached input, 150,000 out; $6.70. Goals: 101 $3.50 + 102 $1.25 = $4.75.
    big = dict(tokens_in=1_000_000, read=1_000_000, w5m=400_000, w1h=250_000)
    _transcript(tmp_path,
                [_turn("m0", "2026-12-09T23:00:00.000Z", tokens_in=7_000_000, out=7_000_000),
                 _turn("m1", "2026-12-10T00:00:01.000Z", out=10, **big),
                 _turn("m1", "2026-12-10T00:00:02.000Z", out=100_000, **big)],
                [_turn("m2", "2026-12-10T01:00:00.000Z", tokens_in=500_000, out=50_000)])
    rows = R._hand_sum_rows() + [R._merge("104", ts="2020-01-01T00:00:00Z")]
    _setup(tmp_path, goals=(101, "x", True, 102), records=[_record(at=AT), _record(at=AT + 999999)],
           rows=rows)
    out = _run(tmp_path)
    assert _sup(out) == [f"{SUP} {SID}: tokens 1500000 uncached input, 150000 out | "
                         f"cost $6.70 since {SINCE} {TAIL}"]
    assert "merged goals: 2" in out and "priced total: $4.75" in out
    assert [x.split(":")[0].strip() for x in out if " | hosts: " in x] == ["101", "102"]
    assert not any(x.startswith("orchestrator spend") for x in out)
    assert "warning: 2 goals.json entries without an integer goal number skipped" in out
    only = R._cost(tmp_path, "--all", tmp_path / ".sdlc", "--by", "host").stdout
    assert "priced total: $4.75" not in only                 # without --batch: every merged goal
    for by in ("host", "model"):
        section = _run(tmp_path, "--by", by)
        assert "priced total: $4.75" in section and _sup(section) == _sup(out), by
    # a batch goal merged before the window is excluded, not reported as missing
    _batch(tmp_path / ".sdlc", (101, 104))
    R._put(tmp_path / ".sdlc", [R._merge("101", ts=R._ts())])
    out = _run(tmp_path, "--window", "7")
    assert "merged goals: 1" in out                         # 101 is recent, 104 is 2020
    assert not any(x.startswith(MISSING) for x in out)
    assert not any(x.startswith("  104:") for x in out)


def test_missing_record_or_transcript_reads_unavailable_not_zero(tmp_path):
    sdlc = _setup(tmp_path)
    assert _one(tmp_path) == f"{SUP}: unavailable (no supervisor record in this batch)"
    for record, expected in (
            (_record(session="", host="unknown"), f"{SUP}: unavailable (no session id was recorded)"),
            (_record(), f"{SUP} {SID}: unavailable (no transcript for this session on this machine)"),
            (_record(at="soon"), f"{SUP} {SID}: unavailable (start time is not a number)"),
            (_record(at=1e30), f"{SUP} {SID}: unavailable (start time is not a number)")):
        _batch(sdlc, records=[record])
        assert _one(tmp_path) == expected
    _transcript(tmp_path, [_turn("m", "2026-12-09T00:00:00Z", tokens_in=1)])
    _batch(sdlc, records=[_record()])
    assert _one(tmp_path) == f"{SUP} {SID}: unavailable (no turns since this session's start)"
    main = _project(tmp_path) / f"{SID}.jsonl"
    stamped = _turn("m", "2026-12-10T00:00:01Z") | {"timestamp": 5}
    for text in ("garbage\n[]\n", json.dumps(stamped) + "\n{\n", "[" * 100_000 + "\n{\n"):
        main.write_text(text)
        assert _one(tmp_path) == (f"{SUP} {SID}: unavailable (transcript has no readable turn "
                                  "since this session's start: 2 unreadable line(s))"), text[:40]


def test_unpriced_turn_marks_the_session_incomplete(tmp_path):
    _setup(tmp_path, records=[_record()])
    _transcript(tmp_path, [_turn("m1", "2026-12-10T00:00:01Z", tokens_in=1_000_000),
                           _turn("m2", "2026-12-10T00:00:02Z", model="claude-nope-1", tokens_in=5)])
    assert _one(tmp_path) == (f"{SUP} {SID}: tokens 1000005 uncached input, 0 out | cost $2.00 "
                              f"(incomplete: 1 unpriced turn(s)) since {SINCE} {TAIL}")
    _transcript(tmp_path, [_turn("m2", "2026-12-10T00:00:02Z", model="claude-nope-1", tokens_in=5)])
    assert _one(tmp_path) == (f"{SUP} {SID}: tokens 5 uncached input, 0 out | cost unavailable "
                              f"(incomplete: 1 unpriced turn(s)) since {SINCE} {TAIL}")


def test_turns_with_unreadable_usage_never_read_as_zero_tokens(tmp_path):
    _setup(tmp_path, records=[_record()])

    def turn(mid, usage):
        row = _turn(mid, "2026-12-10T00:00:01Z")
        row["message"]["usage"] = usage
        return row

    bad = [turn("a", {}), turn("b", "lots"), turn("c", None),
           turn("d", {"input_tokens": 7, "output_tokens": "lots"})]
    _transcript(tmp_path, bad)
    assert _one(tmp_path) == (f"{SUP} {SID}: tokens unavailable | cost unavailable (incomplete: "
                              f"4 unpriced turn(s), 4 turn(s) with unreadable usage) since {SINCE} {TAIL}")
    _transcript(tmp_path, bad + [_turn("e", "2026-12-10T00:00:02Z", tokens_in=1_000_000)])
    assert _one(tmp_path) == (f"{SUP} {SID}: tokens 1000007 uncached input, 0 out | cost $2.00 "
                              f"(incomplete: 4 unpriced turn(s), 4 turn(s) with unreadable usage) "
                              f"since {SINCE} {TAIL}")


def test_unreadable_transcript_reads_unavailable_or_incomplete(tmp_path):
    _setup(tmp_path, records=[_record()])
    subagents = _project(tmp_path) / SID / "subagents"
    subagents.mkdir(parents=True)
    (subagents / "loop.jsonl").symlink_to(subagents / "loop.jsonl")     # open() fails, even as root
    assert _one(tmp_path) == f"{SUP} {SID}: unavailable (transcript unreadable)"
    _transcript(tmp_path, [_turn("m1", "2026-12-10T00:00:01Z", tokens_in=1_000_000)])
    assert _one(tmp_path) == (f"{SUP} {SID}: tokens 1000000 uncached input, 0 out | cost $2.00 "
                              f"(incomplete: 1 transcript file(s) unreadable) since {SINCE} {TAIL}")
    main = _project(tmp_path) / f"{SID}.jsonl"
    with open(main, "a") as fh:                             # a torn line and two undated turns
        for ts in (5, "0"):
            fh.write(json.dumps(_turn(f"u{ts}", "x", tokens_in=9) | {"timestamp": ts}) + "\n")
        # an undated turn that is still counted (it sorts after the start) is not a dropped one
        fh.write(json.dumps(_turn("z", "x") | {"timestamp": "zzz"}) + "\n")
        fh.write('{"type": "assist')
    assert _one(tmp_path) == (f"{SUP} {SID}: tokens 1000000 uncached input, 0 out | cost $2.00 (incomplete: "
                              f"3 unreadable line(s), 1 transcript file(s) unreadable) since {SINCE} {TAIL}")


def test_unsafe_batch_name_and_session_id_are_refused(tmp_path):
    sdlc = _setup(tmp_path, records=[_record(session="../../outside")])
    _jsonl(tmp_path / "claude" / "outside.jsonl",
           [_turn("m", "2026-12-10T00:00:01Z", tokens_in=50_000_000)])
    _project(tmp_path).mkdir(parents=True)
    assert _one(tmp_path) == f"{SUP}: unavailable (recorded session id is unsafe)"
    # directories that exist, so only the name check can refuse them
    (sdlc / "state" / "elsewhere").mkdir()
    for name in ("../elsewhere", ".", "", "..", "nope"):
        done = _cost(tmp_path, "--batch", name)
        assert done.returncode == 2 and not done.stdout and "batch" in done.stderr, name
    done = _cost(tmp_path, "--batch")
    assert done.returncode == 2 and not done.stdout
    for text in ("{", "[]", '{"goals": 3}'):
        (sdlc / "state" / "orchestrate" / "b1" / "goals.json").write_text(text)
        out = _run(tmp_path)
        assert ("batch goals: unavailable (goals.json is unreadable or malformed); "
                "no goal figures") in out, text
        assert not any(x.startswith(("merged goals:", "priced total:", "  ")) for x in out), text
        assert len(_sup(out)) == 1


def test_batch_goals_with_no_local_record_are_named_and_total_incomplete(tmp_path):
    sdlc = _setup(tmp_path, goals=(101, 3, 4))
    log = sdlc / "state" / "log"
    log.mkdir(parents=True)
    for goal in ("4", "9"):                                  # 9 is not in the batch
        _jsonl(log / f"{goal}.jsonl",
               [{"ts": "2026-01-01T00:00:00Z", "kind": "recorded", "result": "review"}])
    named = MISSING + "3, 4 (awaiting merge)"
    incomplete = " (incomplete: 2 batch goal(s) have no merge record)"
    for by in ((), ("--by", "host"), ("--by", "model"), ("--by", "goal")):
        out = _run(tmp_path, *by)
        assert named in out, by
        assert f"merged goals: 1{incomplete}" in out and f"priced total: $3.50{incomplete}" in out
        assert ("merge state unknown on this machine (not counted): 4 (awaiting merge)") in out, by
        assert len(_sup(out)) == 1, by
    _batch(sdlc, ("3", True))                                # no entry names a goal number
    out = _run(tmp_path)
    why = "unavailable (no goals.json entry has an integer goal number)"
    assert f"merged goals: {why}" in out and f"priced total: {why}" in out
    assert "warning: 2 goals.json entries without an integer goal number skipped" in out
    _batch(sdlc, (3, 4))
    out = _run(tmp_path)
    assert "merged goals: unavailable (no batch goal has a merge record on this machine)" in out
    assert any(x.startswith("priced total: unavailable") for x in out)


def test_codex_session_shows_tokens_and_cost_unavailable(tmp_path):
    millis = f"{AT * 1000:012x}"
    sid = f"{millis[:8]}-{millis[8:]}-7000-8000-000000000001"
    _setup(tmp_path, records=[_record(session=sid, host="codex")])
    assert _one(tmp_path) == f"{SUP} {sid}: unavailable (no transcript for this session on this machine)"

    def event(ts, tokens_in, cached, out):
        usage = {"input_tokens": tokens_in, "cached_input_tokens": cached, "output_tokens": out}
        return {"type": "token_count", "timestamp": ts, "payload": usage}

    rollout = tmp_path / "codex" / "sessions" / "2026" / "12" / "10" / f"rollout-x-{sid}.jsonl"
    _jsonl(rollout, [event("2026-12-09T00:00:00Z", 9000, 0, 9000)])
    assert _one(tmp_path) == f"{SUP} {sid}: unavailable (no turns since this session's start)"
    _jsonl(rollout, [event("2026-12-09T00:00:00Z", 9000, 0, 9000),
                     event("2026-12-10T00:00:01Z", 500, 100, 50),
                     event("2026-12-10T00:00:02Z", 300, 0, 30)])
    out = _run(tmp_path)
    assert _sup(out) == [f"{SUP} {sid}: tokens 800 input (includes cached), 80 out | "
                         f"cost unavailable (no OpenAI rates) since {SINCE} {TAIL}"]
    assert "priced total: $4.75" in out                     # never added to the goals' total

    at, early = "2026-12-10T00:00:01Z", "2026-12-09T00:00:00Z"
    unavailable = f"{SUP} {sid}: unavailable (%s)"
    good, bad = event(at, 500, 0, 50), event(at, "lots", 0, 1)

    def modern(kind, payload, ts=at):
        return {"type": kind, "timestamp": ts, "payload": payload}

    def info(value):
        return modern("event_msg", {"type": "token_count", "info": value})

    record = modern("token_usage_record", {"usage": {"input_tokens": 1, "output_tokens": 1}})
    other = info({"last_token_usage": {"input_tokens": 2, "output_tokens": 2}})
    activity = modern("response_item", {"type": "message"})
    for rows, why in (
            ([bad, bad], "2 usage row(s) unreadable"),
            ([event(5, 1, 0, 1)], "1 usage row(s) unreadable"),
            ([modern("token_usage_record", "lots")], "1 usage row(s) unreadable"),
            ([info("lots")], "1 usage row(s) unreadable"),
            ([modern("response_item", {}, ts=5)], "1 row(s) with unreadable timestamps"),
            ([activity, info(None)], "no token usage recorded since this session's start"),
            ([modern("turn_context", {"model": "m"})],
             "no token usage recorded since this session's start"),
            ([record, other], "the rollout's two usage streams disagree"),
            ([event(early, "lots", 0, 1), info(None) | {"timestamp": early}],
             "no turns since this session's start")):
        _jsonl(rollout, rows)
        assert _one(tmp_path) == unavailable % why, rows
    for text in ("garbage\n[]\n", "[" * 100_000 + "\n{\n"):
        rollout.write_text(text)
        assert _one(tmp_path) == unavailable % "2 rollout line(s) unreadable"

    def total(tokens_in, out, gap=""):
        return (f"{SUP} {sid}: tokens {tokens_in} input (includes cached), {out} out | "
                f"cost unavailable (no OpenAI rates){gap} since {SINCE} {TAIL}")

    one_bad = " (incomplete: 1 usage row(s) unreadable)"
    for rows, line in (([good, bad], total(500, 50, one_bad)),
                       ([good, info(None)], total(500, 50)),
                       ([good, event("0", 7, 0, 7)], total(500, 50, one_bad)),
                       # the other stream covers a malformed record row: nothing is missing
                       ([modern("token_usage_record", {}), other], total(2, 2)),
                       ([modern("token_usage_record", {})] * 2 + [other], total(2, 2, one_bad))):
        _jsonl(rollout, rows)
        assert _one(tmp_path) == line, rows
    for rows, gap in (([good], "1 rollout line(s) unreadable"),
                      ([good, bad], "1 usage row(s) unreadable, 1 rollout line(s) unreadable")):
        _jsonl(rollout, rows)
        with open(rollout, "a") as fh:
            fh.write('{"type": "token_')
        assert _one(tmp_path) == total(500, 50, f" (incomplete: {gap})"), rows
    _jsonl(rollout.with_name(f"rollout-y-{sid}.jsonl"), [good])
    assert _one(tmp_path) == unavailable % "ambiguous: 2 rollout files match this session"
    rollout.with_name(f"rollout-y-{sid}.jsonl").unlink()
    rollout.unlink()
    rollout.symlink_to(rollout)                              # open() fails, even as root
    assert _one(tmp_path) == unavailable % "rollout unreadable"
