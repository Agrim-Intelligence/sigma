"""#537: plan-review verdicts parsed from the reviewer's own run, route and command on every verdict record,
and the doctor's verdict-route share. Real CLI gestures, a command-route reviewer script, no model."""
import hashlib
import json
import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_doctor as td  # noqa: E402
import test_reviewer_failure_parks as f  # noqa: E402

_env = f._env                      # its autouse fixture: no host markers leak into these runs
APPROVE, BLOCK = f.APPROVE, f.BLOCK


def plan(p, *extra, sha=f.SHA):
    return f.work(p, "record-plan-review", ".sdlc", f.GOAL, "--plan-sha256", sha, *extra)


def ran(tmp_path, body, phase="plan_review", **project):
    p = f._project(tmp_path, **project)
    f.reviewer_script(p, body)
    assert f.run_reviewer(p, phase=phase).returncode == 0
    return p


# ---------------------------------------------------------------------------- AC-2

def test_plan_verdict_is_parsed_from_the_reviewers_output(tmp_path):
    for name, body, want in (("a", APPROVE, "pass"), ("b", BLOCK, "block")):
        (tmp_path / name).mkdir()
        p = ran(tmp_path / name, body)
        r = plan(p)
        assert r.returncode == 0, r.stderr
        assert json.loads(r.stdout)["verdict"] == want
        assert [x["verdict"] for x in f.verdict_rows(p)] == [want]


def test_a_verdict_argument_is_refused_on_the_command_route_even_when_it_agrees(tmp_path):
    p = ran(tmp_path, APPROVE)
    for word in ("SOUND", "FIX-FIRST", ""):
        r = plan(p, "--verdict", word)
        assert r.returncode == 2 and "--verdict is refused" in r.stderr, (word, r.stderr)
    assert f.verdict_rows(p) == []


def test_no_run_on_record_refuses_without_a_verdict(tmp_path):
    p = f._project(tmp_path)
    r = plan(p)
    assert r.returncode == 2 and "no run of it is on record" in r.stderr
    assert f.verdict_rows(p) == []


def test_a_block_for_another_plan_is_not_recorded_for_this_one(tmp_path):
    p = ran(tmp_path, BLOCK)
    changed = f.PLAN + "- changed\n"
    (p / ".sdlc/plans/0001-x.md").write_text(changed)
    r = plan(p, sha=hashlib.sha256(changed.encode()).hexdigest())
    assert r.returncode == 2 and "different plan" in r.stderr
    assert f.verdict_rows(p) == []


def test_a_block_from_a_code_review_brief_is_not_a_plan_verdict(tmp_path):
    p = f._project(tmp_path)
    f.reviewer_script(p, BLOCK)
    (p / "brief.md").write_text(f.brief_text("code-review"))
    assert f.run_reviewer(p, phase="plan_review", write_brief=False).returncode == 0
    r = plan(p)
    assert r.returncode == 2 and "'code-review' brief" in r.stderr
    assert f.verdict_rows(p) == []


def test_output_with_no_lone_verdict_records_nothing(tmp_path):
    p = ran(tmp_path, "echo 'VERDICT: approve'\necho 'VERDICT: block'\n")
    r = plan(p)
    assert r.returncode == 2 and "lone" in r.stderr
    assert f.verdict_rows(p) == []


def test_the_inline_route_still_takes_the_verdict_argument(tmp_path):
    p = f._project(tmp_path, review={})
    r = plan(p, "--verdict", "SOUND")
    assert r.returncode == 0, r.stderr
    r = plan(p)
    assert r.returncode == 2 and "usage:" in r.stderr


# ---------------------------------------------------------------------------- AC-4

def test_the_verdict_row_names_route_host_and_command(tmp_path):
    p = ran(tmp_path, APPROVE)
    assert plan(p).returncode == 0
    row = f.verdict_rows(p)[0]
    want = "review.command sha256:" + hashlib.sha256(("sh %s/rev.sh" % p).encode()).hexdigest()[:12]
    assert (row["route"], row["host"], row["command"]) == ("command", "other", want)
    assert "rev.sh" not in json.dumps(row), "an operator command string must not be copied into logs"


def test_a_process_route_is_named_by_its_argv_without_the_install_path(tmp_path):
    rv = f._rv()
    route = {"mechanism": "process", "command": ["/Users/someone/bin/codex", "exec", "-"]}
    assert rv.command_label(route) == "codex exec -"
    assert rv.command_label({"mechanism": "subagent"}) == ""


def test_the_command_recorded_is_the_one_that_ran_not_the_one_configured_now(tmp_path):
    p = ran(tmp_path, APPROVE)
    ran_label = f._rv().command_label({"mechanism": "command", "command": "sh %s/rev.sh" % p})
    cfg = json.loads((p / ".sdlc/config.json").read_text())
    cfg["review"]["command"] = "echo other"
    (p / ".sdlc/config.json").write_text(json.dumps(cfg))
    r = plan(p)
    assert r.returncode == 0, r.stderr
    assert f.verdict_rows(p)[0]["command"] == ran_label


def test_a_hand_recorded_block_is_not_attributed_to_the_approving_run(tmp_path):
    p = ran(tmp_path, APPROVE, phase="review")
    assert f.record_review(p, "BLOCK").returncode == 0
    assert "command" not in f.verdict_rows(p)[0]


def test_the_gate_record_reviewer_route_carries_the_command(tmp_path):
    p = ran(tmp_path, APPROVE)
    cfg = json.loads((p / ".sdlc/config.json").read_text())
    cfg["work"] = {"enabled": True}
    (p / ".sdlc/config.json").write_text(json.dumps(cfg))
    (p / ".sdlc/state/work").mkdir(parents=True)
    (p / ".sdlc/state/work/0001-x.json").write_text(json.dumps(
        {"worktree": str(p), "branch": "main", "base": "main"}))
    r = plan(p)
    assert r.returncode == 0, r.stderr
    got = json.loads((p / ".sdlc/state/gates/0001-x.json").read_text())["reviewer_route"]
    assert got["mechanism"] == "command" and got["host"] == "other"
    assert got["command"].startswith("review.command sha256:")


def test_the_pr_review_result_names_route_host_and_command(tmp_path):
    spec_work = f.importlib.util.spec_from_file_location("work_537", f.S / "work.py")
    work = f.importlib.util.module_from_spec(spec_work)
    spec_work.loader.exec_module(work)
    sdlc = tmp_path / ".sdlc"
    sdlc.mkdir()
    res = tmp_path / "resolution.json"
    res.write_text(json.dumps({"mechanism": "process", "host": "codex", "command": ["/x/codex", "exec"]}))
    manifest = {"generation_id": "g1", "brief_sha256": "0" * 64, "pr": 1, "head_sha": "abc", "goal": "1"}
    got = work._write_review_result(str(sdlc), manifest, str(res), "block", "why")
    assert got["route"] == {"mechanism": "process", "host": "codex", "command": "codex exec"}


# ---------------------------------------------------------------------------- AC-5

def test_a_hand_written_approval_on_the_process_route_is_refused_by_record_review(tmp_path, monkeypatch):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    (bindir / "cursor-agent").write_text("#!/bin/sh\nexit 0\n")
    (bindir / "cursor-agent").chmod(0o755)
    monkeypatch.setenv("PATH", "%s%s%s" % (bindir, os.pathsep, os.environ["PATH"]))
    p = f._project(tmp_path, review={"host": "cursor"})
    r = f.work(p, "record-review", ".sdlc", f.GOAL, "--verdict", "APPROVE")      # the documented gesture
    assert r.returncode == 2 and "no run of it is on record" in r.stderr
    assert f.verdict_rows(p) == []


# ---------------------------------------------------------------------------- AC-6

def _doctor(tmp_path, logs, cfg=None):
    """logs: [(stem, [route, ...])] oldest first."""
    base = pathlib.Path(td._sdlc(tmp_path, {"action_log": {"enabled": True}} if cfg is None else cfg))
    (base / "state/log").mkdir(parents=True, exist_ok=True)
    for i, (stem, routes) in enumerate(logs):
        path = base / "state/log" / (stem + ".jsonl")
        rows = [{"kind": "verdict", "goal": stem, "phase": "review", "route": r, "ts": "2026-01-01T00:00:00Z"}
                for r in routes] + [{"kind": "note", "goal": stem}]
        path.write_text("".join(json.dumps(row) + "\n" for row in rows) + "not json\n")
        os.utime(path, (1000 + i, 1000 + i))
    got = td._doc().check(str(base), run=td._runner())
    return [c for c in got if c["name"].startswith("verdict routes")]


def test_doctor_prints_the_share_of_verdicts_by_route(tmp_path):
    rows = _doctor(tmp_path, [("1", ["process", "command"]), ("2", ["subagent"]), ("3", ["inline"])])
    assert len(rows) == 1 and rows[0]["ok"] is True
    assert rows[0]["name"] == ("verdict routes (last 3 goals, 4 plan/code verdicts): process 50% (2), "
                               "subagent relay 25% (1), inline 25% (1)")


def test_doctor_reads_only_the_last_20_goals_that_have_a_verdict(tmp_path):
    logs = [("old", ["inline"])] + [(str(i), ["process"]) for i in range(20)] + [("quiet", [])]
    name = _doctor(tmp_path, logs)[0]["name"]
    assert "last 20 goals, 20 plan/code verdicts" in name and "inline 0% (0)" in name


def test_doctor_says_so_when_there_is_nothing_to_measure(tmp_path):
    assert _doctor(tmp_path / "a", [])[0]["name"] == "verdict routes: no plan or code verdict recorded yet"
    off = _doctor(tmp_path / "b", [], cfg={})[0]["name"]
    assert off == "verdict routes: not measured (action_log.enabled is not True)"
