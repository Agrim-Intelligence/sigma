"""#2535: the chain sheet offers one feature branch for a set, so goals verify affected tests only and the
full verify runs once when the unit lands. Controls (each condition alone, then restored): the usable command;
a wait edge between members; no member unit; no ambiguous unit; the live plan source; not yet approved; and
what landing needs, `upkeep.enabled` and the git-local shell grant."""
import json
import pathlib
import subprocess
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import resource_mode  # noqa: E402,F401
import test_chain_arm as tarm  # noqa: E402
import test_chain_sheet as tsheet  # noqa: E402

QID = "feature_branch:c1"
USABLE = {"command": "make test", "affected": {"command": "python3 -m pytest {files}"}}


def _grant(root):
    """The git-local opt-in, in a throwaway repository around the fixture's `.sdlc`; before `plan`, which reads it."""
    root = str(root)
    subprocess.run(["git", "init", "-q", root], check=True)
    subprocess.run(["git", "-C", root, "config", "--local", "sigma.allowRepositoryShellCommands", "true"], check=True)


def _config(base, verify):
    path = pathlib.Path(base) / "config.json"
    cfg = json.loads(path.read_text())
    cfg["verify"] = verify
    cfg["upkeep"] = {"enabled": True}
    cfg["work"] = dict(cfg.get("work") or {}, base="main")
    path.write_text(json.dumps(cfg))
    return cfg


def _rec(tmp_path, issues=None, **edit):
    _grant(tmp_path)
    base, fk = tsheet._scene(tmp_path, issues=issues)
    _config(base, USABLE)
    tsheet._chain().plan(base, 1, run=fk, now=tsheet.NOW)       # `plan` reads the grant only with upkeep on
    rec = tsheet._rec(base)
    assert rec["shell_grant"] is True
    rec.update(edit)
    return rec


def _asked(rec, verify=USABLE, upkeep={"enabled": True}, work={"base": "main"}):
    ch = tsheet._chain()
    cfg = {"verify": verify, "upkeep": upkeep, "work": work}
    return [q for q in ch.questions_of(rec, cfg) if q["id"] == QID]


def test_asked_when_the_set_has_a_wait_and_selection_is_usable(tmp_path):
    q, = _asked(_rec(tmp_path))
    assert q["options"] == ["keep each goal on its own base", "one feature branch for the set"]
    assert q["recommended"] == q["options"][0] and not q["hidden"]
    assert "full verify" in q["ask"]


@pytest.mark.parametrize("verify", [None, {"command": "make test"}, dict(USABLE, affected={"enabled": False}),
                                    dict(USABLE, affected={"command": "pytest"})])
def test_not_asked_without_a_usable_affected_command(tmp_path, verify):
    assert _asked(_rec(tmp_path), verify) == []


@pytest.mark.parametrize("upkeep", [None, {}, {"enabled": False}])
def test_not_asked_when_the_repo_cannot_land_without_upkeep(tmp_path, upkeep):
    assert _asked(_rec(tmp_path), upkeep=upkeep) == []


@pytest.mark.parametrize("work", [None, {}, {"base": ""}])
def test_not_asked_when_the_repo_cannot_land_without_a_work_base(tmp_path, work):
    assert _asked(_rec(tmp_path), work=work) == []


def test_not_asked_when_the_repo_cannot_land_without_a_verify_command(tmp_path):
    assert _asked(_rec(tmp_path), verify={"affected": USABLE["affected"]}) == []      # affected alone cannot land


def test_a_plan_without_upkeep_does_not_read_the_grant(tmp_path):
    _grant(tmp_path)                                                     # granted, so an ungated read says True
    base, fk = tsheet._scene(tmp_path)
    path = pathlib.Path(base) / "config.json"
    path.write_text(json.dumps(dict(_config(base, USABLE), upkeep={"enabled": False})))
    tsheet._chain().plan(base, 1, run=fk, now=tsheet.NOW)
    assert tsheet._rec(base)["shell_grant"] is False


def test_not_asked_when_the_repo_cannot_land_without_the_shell_grant(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)          # a repository, no grant
    base, fk = tsheet._scene(tmp_path)
    cfg = _config(base, USABLE)
    ch = tsheet._chain()
    ch.plan(base, 1, run=fk, now=tsheet.NOW)                  # upkeep on, so this plan does read the grant
    assert QID not in [q["id"] for q in ch.open_questions(tsheet._rec(base), cfg)[1]]
    assert "feature branch" not in ch.sheet(base, 1, config=cfg)
    _grant(tmp_path)
    ch.plan(base, 1, run=fk, now=tsheet.NOW)
    assert QID in [q["id"] for q in ch.open_questions(tsheet._rec(base), cfg)[1]]
    assert "feature branch" in ch.sheet(base, 1, config=cfg)


def test_not_asked_when_no_member_waits_on_a_member(tmp_path):
    rec = _rec(tmp_path)
    for r in rec["members"]:
        r["waits_on"] = []
    assert _asked(rec) == []
    rec["members"][0]["waits_on"] = [999]                  # a wait on something outside the set
    assert _asked(rec) == []


def test_not_asked_when_a_member_declares_a_unit(tmp_path):
    rec = _rec(tmp_path)
    rec["members"][0]["unit"] = "other"
    assert _asked(rec) == []


def test_an_ambiguous_declaration_blocks(tmp_path):
    issues = tsheet._backlog()
    next(i for i in issues if i["number"] == 3)["body"] += "\n\nFeature: one\nFeature: two\n"
    rec = _rec(tmp_path, issues=issues)
    assert [r["number"] for r in rec["members"] if r.get("unit_ambiguous")] == [3]
    assert _asked(rec) == []


def test_not_asked_of_a_plan_read_from_the_map(tmp_path):
    """The map holds labels only, so a body declaration or an ambiguous one cannot be seen: not asked."""
    assert _asked(_rec(tmp_path, source="map")) == []


def test_an_approved_record_is_not_reopened(tmp_path):
    base, _fk = tarm._scene(tmp_path)
    ch = tsheet._chain()
    rec = dict(tsheet._rec(base), shell_grant=True)
    cfg = _config(base, USABLE)
    assert rec["state"] == "approved"
    assert _asked(rec) == []
    assert QID not in [q["id"] for q in ch.open_questions(rec, cfg)[1]]
    stamped = dict(rec, state="stopped", approved_at="2026-01-01T00:00:00Z")   # past approval, whatever the state
    assert _asked(stamped) == []
    assert "approved_at" not in rec                          # `answer` sets the state before `approve` stamps


def test_an_answered_question_stays_on_the_sheet(tmp_path):
    rec = _rec(tmp_path, state="approved", approved_at="2026-01-01T00:00:00Z",
               answers={QID: "one feature branch for the set"})
    assert [q["id"] for q in _asked(rec)] == [QID]


def test_the_question_is_never_grouped():
    assert "feature_branch" in tsheet._mod("chain_asks").UNGROUPED


def _approved_with(tmp_path, answer, units=None):
    base, fk = tarm._scene(tmp_path)
    rec = tsheet._rec(base)
    rec["answers"] = dict(rec["answers"], **{QID: answer})
    for r in rec["members"]:
        r["unit"] = (units or {}).get(r["number"])
    tsheet._put(base, rec)
    return base, fk


def test_writes_say_what_one_branch_means(tmp_path):
    base, _fk = tarm._scene(tmp_path)
    ch = tsheet._chain()
    rec = dict(tsheet._rec(base), shell_grant=True)
    cfg = _config(base, USABLE)
    rec.update(state="planned")
    text = "\n".join(ch._writes(rec, ch.questions_of(rec, cfg), cfg))
    assert "define.py adopt" in text and "feature_land.py land chain-1" in text


def test_arm_prints_the_commands_and_does_not_refuse(tmp_path):
    base, fk = _approved_with(tmp_path, "one feature branch for the set")
    res = tsheet._chain().arm(base, 1, dry_run=True, run=fk)
    note = "\n".join(res["notes"])
    assert "define.py open" in note and "--name chain-1 --type feature" in note
    assert "define.py adopt" in note and "--unit chain-1 --issues 1,2,3" in note
    for word in ("upkeep.enabled", "git-local", "--merge", "consent", "feature_land.py land chain-1"):
        assert word in note
    assert "--issues 1,2,3,5`" in note and "#6" not in note           # #6 is upper-tier: never adopted
    assert res["actions"] and {r["issue"] for r in res["refused"]} == {5, 6}   # nothing refused for the branch


def test_arm_says_nothing_once_the_members_declare_the_unit(tmp_path):
    base, fk = _approved_with(tmp_path, "one feature branch for the set")
    for i in fk.by.values():
        i["body"] = (i.get("body") or "") + "\n\nFeature: chain-1\n"
    res = tsheet._chain().arm(base, 1, dry_run=True, run=fk)
    assert not any("define.py" in n for n in res["notes"])


def test_arm_says_nothing_for_keep_each_goal(tmp_path):
    base, fk = _approved_with(tmp_path, "keep each goal on its own base")
    res = tsheet._chain().arm(base, 1, dry_run=True, run=fk)
    assert not any("define.py" in n for n in res["notes"])
