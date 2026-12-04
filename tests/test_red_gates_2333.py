"""#2333: (A) a goal that had a plan never passes the red check with the plan absent, and the plan travels with the goal
evidence; (B) only tests this goal added owe an assertion red, including in existing files."""
import json

import pytest

from test_evidence_store_2294 import git, mod, push_goal, relaunch, world  # noqa: F401 - `world` is a fixture

rg = mod("red_green")
PLAN = "# plan\n\n## Tests\n- `tests/test_new.py::test_a`\n"


def enforced(sdlc):
    (sdlc / "config.json").write_text(json.dumps({"verify": {"enforce": True}}))
    return sdlc


def log(sdlc, *rows):
    p = sdlc / "state" / "log" / "7.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("".join(json.dumps(r) + "\n" for r in rows))


def no_journal(sdlc):
    (sdlc / "state/witness/7.jsonl").unlink()


def gate(sdlc):
    return mod("phase_gate")._red_before_review(sdlc, "7")


def write_plan(sdlc, text=PLAN, name="7.md"):
    (sdlc / "plans").mkdir(parents=True, exist_ok=True)
    (sdlc / "plans" / name).write_text(text)


# --- A: absent plan -------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("row", [
    {"kind": "phase", "phase": "plan", "state": "end"},
    {"kind": "verdict", "phase": "plan_review", "verdict": "pass"},
])
def test_absent_plan_with_a_recorded_plan_refuses(world, row):
    enforced(world.sdlc)
    log(world.sdlc, row)
    no_journal(world.sdlc)
    assert "plan is missing" in (gate(world.sdlc) or "")


def test_absent_plan_with_a_recorded_planned_red_refuses(world):
    enforced(world.sdlc)
    log(world.sdlc, {"kind": "claimed"})
    (world.sdlc / "state/witness/7.jsonl").write_text(json.dumps(
        {"test": "t::a", "provenance": rg.PROVENANCE, "kind": "assertion"}) + "\n")
    assert "plan is missing" in (gate(world.sdlc) or "")


def test_goal_that_never_had_a_plan_is_not_stuck(world):
    enforced(world.sdlc)
    log(world.sdlc, {"kind": "claimed"}, {"kind": "phase", "phase": "research", "state": "end"})
    no_journal(world.sdlc)
    assert gate(world.sdlc) is None


def test_branch_phase_log_alone_proves_there_was_a_plan(world):
    log(world.sdlc, {"kind": "phase", "phase": "plan", "state": "end"})
    no_journal(world.sdlc)
    mod("evidence_store").persist(world.sdlc, "7", world.wt)
    push_goal(world)
    fresh = enforced(relaunch(world))
    log(fresh, {"kind": "claimed"})                      # a fresh container writes this before the gate: no restore
    assert "plan is missing" in (gate(fresh) or "")


def test_branch_red_journal_with_a_planned_red_proves_there_was_a_plan(world):
    (world.sdlc / "state/witness/7.jsonl").write_text(json.dumps(
        {"test": "t::a", "provenance": rg.PROVENANCE, "kind": "assertion"}) + "\n")
    (world.sdlc / "state/log/7.jsonl").unlink()
    mod("evidence_store").persist(world.sdlc, "7", world.wt)
    push_goal(world)
    fresh = enforced(relaunch(world))
    (fresh / "state/witness").mkdir(parents=True)
    (fresh / "state/witness/7.jsonl").write_text('{"test": "t::b", "kind": "assertion"}\n')   # non-empty: no restore
    assert "plan is missing" in (gate(fresh) or "")


def test_branch_manifest_listing_a_plan_proves_there_was_one(world):
    write_plan(world.sdlc)
    no_journal(world.sdlc)
    (world.sdlc / "state/log/7.jsonl").unlink()
    mod("evidence_store").persist(world.sdlc, "7", world.wt)
    (world.wt / ".sdlc/evidence/goals/7/plan.md").write_text("tampered\n")     # digest mismatch: nothing restores
    push_goal(world)
    fresh = enforced(relaunch(world))
    assert "plan is missing" in (gate(fresh) or "")
    assert not (fresh / "plans/7.md").exists()


def test_a_plan_tracked_on_the_goal_branch_proves_there_was_one(world):
    (world.wt / ".sdlc/plans").mkdir(parents=True)
    (world.wt / ".sdlc/plans/7.md").write_text(PLAN)
    git(world.wt, "add", "-f", ".sdlc/plans")
    git(world.wt, "commit", "-qm", "plan")
    git(world.wt, "push", "-q", "origin", "sdlc/7")
    fresh = enforced(relaunch(world))
    assert "plan is missing" in (gate(fresh) or "")


def test_unreadable_plan_history_refuses(world, monkeypatch):
    enforced(world.sdlc)
    pg = mod("phase_gate")

    def boom(*a):
        raise RuntimeError("git down")
    monkeypatch.setattr(pg, "_had_plan", boom)
    assert "plan is missing" in (pg._red_before_review(world.sdlc, "7") or "")


# --- A: the plan travels --------------------------------------------------------------------------------------------

def test_plan_travels_and_restores_and_the_fresh_gate_refuses_like_the_original(world):
    enforced(world.sdlc)
    write_plan(world.sdlc, name="7-slug.md")
    assert "no recorded red" in gate(world.sdlc)
    note, refusal = mod("evidence_store").persist(world.sdlc, "7", world.wt)
    assert refusal == "" and "plan.md" in note
    push_goal(world)
    fresh = enforced(relaunch(world))
    msg = gate(fresh)
    assert "no recorded red" in msg and "tests/test_new.py::test_a" in msg
    assert (fresh / "plans/7.md").read_text() == PLAN


def test_a_corrected_plan_replaces_the_branch_copy_and_a_missing_local_one_keeps_it(world):
    es, copy = mod("evidence_store"), world.wt / ".sdlc/evidence/goals/7/plan.md"
    write_plan(world.sdlc)
    es.persist(world.sdlc, "7", world.wt)
    write_plan(world.sdlc, PLAN + "more\n")
    es.persist(world.sdlc, "7", world.wt)
    assert copy.read_text() == PLAN + "more\n"                       # replaced, never line-unioned
    (world.sdlc / "plans/7.md").unlink()
    es.persist(world.sdlc, "7", world.wt)
    assert "plan.md" in json.loads(copy.with_name("MANIFEST.json").read_text())["files"]


def test_an_absolute_local_path_never_reaches_the_evidence_copy(world):
    write_plan(world.sdlc, PLAN + "see %s/x.py\n" % world.main.resolve())
    mod("evidence_store").persist(world.sdlc, "7", world.wt)
    assert str(world.main.resolve()) not in (world.wt / ".sdlc/evidence/goals/7/plan.md").read_text()


def test_a_reviewed_plan_with_a_local_path_is_not_copied_rather_than_rewritten(world, monkeypatch):
    es = mod("evidence_store")
    write_plan(world.sdlc, PLAN + "see %s/x.py\n" % world.main.resolve())
    real = es._load

    def load(name):
        m = real(name)
        if name == "artifact_paths":
            m._bound_elsewhere = lambda *a: True
        return m
    monkeypatch.setattr(es, "_load", load)
    note, _ = es.persist(world.sdlc, "7", world.wt)
    assert "plan.md not copied" in note
    assert not (world.wt / ".sdlc/evidence/goals/7/plan.md").exists()


# --- B: only added tests owe a red ----------------------------------------------------------------------------------

BASE = ("import pytest\n\ndef test_old():\n    pass\n\ndef test_old2():\n    pass\n\n"
        "@pytest.mark.parametrize('v', [1])\ndef test_param(v):\n    pass\n\n"
        "class TestC:\n    def test_m(self):\n        pass\n\n"
        "class TestSub(Base):\n    pass\n\nfrom helpers import test_imported\n")
CUR = BASE + "\ndef test_added():\n    pass\n"
F = "tests/test_x.py"


def judge(base=BASE, cur=CUR):
    return rg.node_judge(lambda f: base, lambda f: cur)


def test_a_new_test_in_an_existing_file_is_the_only_one_owing_red():
    items = [F + "::test_old", F + "::test_old2", F + "::test_added"]
    assert rg.required_red(items, set(), judge()) == ([F + "::test_added"], items[:2])


@pytest.mark.parametrize("node", ["::test_param[1]", "::TestC::test_m", "::TestSub::test_inherited",
                                  "::test_imported", "::test_old[1]", "::test_param"])
def test_a_node_that_cannot_be_judged_owes_red(node):
    items = [F + "::test_old", F + node, F + "::test_added"]
    assert rg.required_red(items, set(), judge())[0] == items[1:]


def test_a_renamed_test_owes_red():
    items = [F + "::test_old", F + "::test_renamed"]
    assert rg.required_red(items, set(), judge())[0] == items[1:]


def test_no_new_test_node_keeps_every_node_required():
    for items in ([F + "::test_old", F + "::test_old2"], [F + "::test_old", F + "::TestC::test_m"]):
        assert rg.required_red(items, set(), judge()) == (items, [])


def test_unreadable_base_or_diff_requires_every_node():
    items = [F + "::test_old", F + "::test_added"]

    def boom(f):
        raise OSError()
    for j in (None, rg.node_judge(boom, lambda f: CUR), judge(base=None), judge(base="def (")):
        assert rg.required_red(items, set(), j) == (items, [])
    assert rg.required_red(items, None, judge()) == (items, [])


def test_with_a_new_file_a_new_test_in_an_existing_file_also_owes_red():
    items = ["tests/test_n.py::test_a", F + "::test_old", F + "::test_added", F + "::TestC::test_m"]
    required, existing = rg.required_red(items, {"tests/test_n.py"}, judge())
    assert required == [items[0], items[2], items[3]] and existing == [items[1]]   # the class member cannot be judged


def test_file_selectors_are_judged_by_the_tests_the_file_gained():
    other = "tests/test_y.py"
    j = rg.node_judge(lambda f: BASE, lambda f: CUR if f == F else BASE)
    assert rg.required_red([F, other], set(), j) == ([F], [other])
    assert rg.required_red([other], set(), j) == ([other], [])


def test_the_line_never_calls_an_existing_file_new():
    items = [F + "::test_old", F + "::test_added"]
    line = rg.classification_line(items, set(), judge())
    assert line == ("red required (added by this goal, or not judged): %s::test_added; "
                    "green only (already existed): %s::test_old" % (F, F))


def _project(world):
    """An existing test file on the base, one test added by the goal, in a real git worktree with a work record."""
    wt = world.wt
    (wt / "tests").mkdir()
    (wt / "tests/test_x.py").write_text("def test_old():\n    pass\n")
    git(wt, "add", "tests")
    git(wt, "commit", "-qm", "base tests")
    git(wt, "push", "-q", "origin", "HEAD:main")
    git(wt, "fetch", "-q", "origin")
    (wt / "tests/test_x.py").write_text("def test_old():\n    pass\n\ndef test_added():\n    assert False\n")
    return {"worktree": str(wt), "remote": "origin", "base": "main", "branch": "sdlc/7"}


def test_the_real_base_reader_and_the_review_start_gate(world, monkeypatch):
    rec = _project(world)
    work = mod("work")
    j = work.goal_node_judge(rec)
    assert (j("tests/test_x.py::test_old"), j("tests/test_x.py::test_added")) == ("old", "new")
    assert work.goal_node_judge({"worktree": rec["worktree"]})("tests/test_x.py::test_old") == "unknown"
    enforced(world.sdlc)
    write_plan(world.sdlc, "## Tests\n- `tests/test_x.py::test_old`\n- `tests/test_x.py::test_added`\n")
    pg = mod("phase_gate")
    real = pg._load

    def load(name):
        m = real(name)
        if name == "work":
            m._record = lambda *a: rec
        return m
    monkeypatch.setattr(pg, "_load", load)
    msg = pg._red_before_review(world.sdlc, "7")
    assert "test_added" in msg and "test_old" not in msg
    (world.sdlc / "state/witness/7.jsonl").write_text(json.dumps(
        {"test": "tests/test_x.py::test_added", "provenance": rg.PROVENANCE, "kind": "assertion"}) + "\n")
    assert pg._red_before_review(world.sdlc, "7") is None


# --- controls added after breaking each clause once -----------------------------------------------------------------

def test_a_runner_node_is_never_judged_old():
    items = ["tools: " + F, "tests/test_n.py::test_a"]
    assert rg.required_red(items, {"tests/test_n.py"}, judge(cur=BASE))[0] == items


def test_an_unreadable_base_does_not_make_a_node_old_next_to_a_new_one():
    j = rg.node_judge(lambda f: None, lambda f: CUR)
    items = [F + "::test_old", "tests/test_n.py::test_a"]
    assert rg.required_red(items, {"tests/test_n.py"}, j)[0] == items


def test_a_name_defined_twice_on_the_base_cannot_be_judged():
    twice = BASE + "\ndef test_old():\n    pass\n"
    items = [F + "::test_old", F + "::test_added"]
    assert rg.required_red(items, set(), judge(base=twice, cur=twice + "\ndef test_added():\n    pass\n"))[0] == items


def test_a_leaking_reviewed_plan_keeps_the_branch_copy_listed(world, monkeypatch):
    es = mod("evidence_store")
    write_plan(world.sdlc)
    es.persist(world.sdlc, "7", world.wt)
    write_plan(world.sdlc, PLAN + "see %s/x.py\n" % world.main.resolve())
    real = es._load

    def load(name):
        m = real(name)
        if name == "artifact_paths":
            m._bound_elsewhere = lambda *a: True
        return m
    monkeypatch.setattr(es, "_load", load)
    note, _ = es.persist(world.sdlc, "7", world.wt)
    copy = world.wt / ".sdlc/evidence/goals/7"
    assert "plan.md not copied" in note and (copy / "plan.md").read_text() == PLAN
    assert "plan.md" in json.loads((copy / "MANIFEST.json").read_text())["files"]


def test_a_test_defined_under_try_is_not_missed_by_a_file_selector():
    cur = BASE + "\ntry:\n    def test_b():\n        assert 0\nexcept Exception:\n    pass\n"
    j = rg.node_judge(lambda f: BASE, lambda f: cur)
    assert j(F) == "new"
    assert rg.required_red([F, "tests/test_n.py::test_a"], {"tests/test_n.py"}, j)[0] == [F, "tests/test_n.py::test_a"]


def test_a_conditionally_bound_name_on_the_base_is_not_old():
    base = "if True:\n    def test_c():\n        pass\n"
    assert rg.node_judge(lambda f: base, lambda f: base)(F + "::test_c") == "unknown"


def test_the_base_is_read_at_the_merge_base_not_the_moving_ref(world):
    rec = _project(world)
    wt = world.wt
    git(wt, "checkout", "-q", "-b", "other", "origin/main")       # origin/main moves on, gaining the goal's test name
    (wt / "tests/test_x.py").write_text("def test_old():\n    pass\n\ndef test_added():\n    pass\n")
    git(wt, "commit", "-qam", "base moves")
    git(wt, "push", "-q", "origin", "HEAD:main")
    git(wt, "fetch", "-q", "origin")
    git(wt, "checkout", "-q", "sdlc/7")
    (wt / "tests/test_x.py").write_text("def test_old():\n    pass\n\ndef test_added():\n    assert False\n")
    assert mod("work").goal_node_judge(rec)("tests/test_x.py::test_added") == "new"
