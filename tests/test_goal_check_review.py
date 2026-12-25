"""#2485 code review: the five-cap never drops a person's decision, printed commands run as printed with a clean
environment, quotes make no blocker edge, and the word check excuses a judged goal's own text."""
import os
import pathlib
import re
import shlex
import subprocess
import time

import pytest

from test_goal_check import (A, B, QA, QB, QREC, ROOT, W, _planted, _question, blocker_scan, dossier, gc, opposes,
                             record_mod, undoes, COPY, REASON, Goal, _git, _leak_world, _work_mod)

CFG = {}


def _records(world, n, start=10, gesture="unpark", path="src/a.py"):
    """`n` record goals on `path`, oldest first; goal numbers rise with age rank so number order is oldest-first."""
    ids = []
    for i in range(start, start + n):
        stem = "%04d-old" % i
        world.doc(stem, dossier(path))
        ids.append(world.record(issue=stem, gesture=gesture))
    return ids


def _short(world, **kw):
    judged, excess, notes = gc.shortlist(str(world.sdlc), CFG, A + ".md", **kw)
    return [str(r["id"]) for g in judged for r in g["records"]], excess, judged


def _world(tmp_path):
    world = W(tmp_path)
    world.doc(A)
    return world


# ------------------------------------------------------------------ the cap

def test_a_named_and_undone_newest_record_parks_behind_five_older_ones(tmp_path):
    world = _world(tmp_path)
    old = _records(world, 5)
    rid = _records(world, 1, start=20)[0]
    world.doc(A, dossier(decisions=rid, check="".join("- %s: compatible\n" % r for r in old)))
    world.answers(undoes(rid) + "".join("- %s: compatible -- kept\n" % r for r in old))
    rc, out, err = world.end_research()
    assert rc == 2 and "would undo a decision a person took (record %s)" % rid in err, (rc, out, err)
    assert "status: parked" in world.status()


def test_a_named_record_is_judged_however_old(tmp_path):
    world = _world(tmp_path)
    ids = _records(world, 7)
    world.doc(A, dossier(decisions=ids[0]))
    seen, excess, _ = _short(world)
    assert ids[0] in seen and len(seen) == 6 and excess == ["record %s" % ids[1]]


def test_an_undone_record_parks_however_old(tmp_path):
    world = _world(tmp_path)
    ids = _records(world, 7)
    world.answers(undoes(ids[0]))
    refusals, _ = world.lib()
    assert any("would undo a decision a person took (record %s)" % ids[0] in r for r in refusals), refusals


def test_an_undone_record_whose_goal_has_no_footprint_still_parks(tmp_path):
    world = _world(tmp_path)
    rid = world.record(issue="0007-gone")
    world.answers(undoes(rid))
    refusals, _ = world.lib()
    assert any("would undo a decision" in r for r in refusals), refusals


def test_a_reviewer_undoes_on_an_old_record_is_not_dropped(tmp_path):
    world = _world(tmp_path)
    ids = _records(world, 7)
    refusals, _ = world.lib(extra_texts=("## Goal check\n- %s: undoes\n" % ids[0],))
    assert any("%s: the reviewer says this goal undoes it" % ids[0] in r for r in refusals), refusals


def test_newest_record_goals_are_judged_first(tmp_path):
    world = _world(tmp_path)
    ids = _records(world, 6)
    seen, excess, _ = _short(world)
    assert excess == ["record %s" % ids[0]] and sorted(seen) == sorted(ids[1:])


def test_a_persons_record_goal_goes_before_newer_agent_ones(tmp_path):
    world = _world(tmp_path)
    person = _records(world, 1, start=30)[0]
    agents = _records(world, 5, gesture="agent")
    seen, excess, _ = _short(world)
    assert person in seen and excess == ["record %s" % agents[0]]


def test_newest_records_of_one_goal_are_judged_first(tmp_path):
    world = _world(tmp_path)
    world.doc("0010-old")
    ids = [world.record(issue="0010-old") for _ in range(6)]
    seen, excess, _ = _short(world)
    assert excess == ["record %s" % ids[0]] and seen == ids[1:][::-1]


def test_a_persons_record_of_one_goal_goes_before_newer_agent_ones(tmp_path):
    world = _world(tmp_path)
    world.doc("0010-old")
    person = world.record(issue="0010-old")
    agents = [world.record(issue="0010-old", gesture="agent") for _ in range(5)]
    seen, excess, _ = _short(world)
    assert person in seen and excess == ["record %s" % agents[0]]


def test_a_named_record_is_kept_past_the_cap_of_its_goal(tmp_path):
    world = _world(tmp_path)
    world.doc("0010-old")
    ids = [world.record(issue="0010-old") for _ in range(6)]
    world.doc(A, dossier(decisions=ids[0]))
    seen, excess, _ = _short(world)
    assert seen[0] == ids[0] and excess == ["record %s" % ids[1]]


@pytest.mark.parametrize("one_goal", [False, True])
def test_every_named_record_is_judged_past_both_caps(tmp_path, one_goal):
    world = _world(tmp_path)
    if one_goal:
        world.doc("0010-old")
        ids = [world.record(issue="0010-old") for _ in range(7)]
    else:
        ids = _records(world, 7)
    world.doc(A, dossier(decisions=", ".join(ids)))
    seen, excess, _ = _short(world)
    assert sorted(seen) == sorted(ids) and excess == []


def test_seven_named_person_decisions_do_not_push_a_goal_in_flight_out(tmp_path):
    world = _world(tmp_path)
    ids = _records(world, 7, path="other.py")
    world.rival()
    world.doc(A, dossier(decisions=", ".join(ids), check=opposes()))
    world.answers("".join("- %s: compatible -- kept\n" % r for r in ids))
    rc, out, err = world.end_research()
    assert rc == 2 and "opposing outcomes" in err and "not judged" not in err, (rc, out, err)
    assert "status: parked" in world.status()


def test_named_records_take_no_goal_slot_and_five_goals_are_still_judged(tmp_path):
    world = _world(tmp_path)
    for i in range(2, 9):
        world.rival("%04d-r" % i)
    ids = _records(world, 3, path="other.py")
    world.doc(A, dossier(decisions=", ".join(ids)))
    seen, excess, judged = _short(world)
    assert [g["id"] for g in judged if g["rival"]] == ["%04d-r" % i for i in range(2, 7)]
    assert sorted(seen) == sorted(ids) and excess == ["goal 0007-r", "goal 0008-r"]


def test_a_named_record_takes_no_slot_from_the_goals_of_other_records(tmp_path):
    world = _world(tmp_path)
    ids = _records(world, 6)
    world.doc(A, dossier(decisions=ids[0]))
    seen, excess, _ = _short(world)
    assert sorted(seen) == sorted(ids) and excess == []


def test_a_named_record_of_a_goal_past_the_five_is_judged_and_the_goal_listed(tmp_path):
    world = _world(tmp_path)
    for i in range(2, 8):
        world.rival("%04d-r" % i)
    named = world.record(issue="0007-r")
    other = world.record(issue="0007-r")
    world.doc(A, dossier(decisions=named, check="".join("- %04d-r: compatible -- apart\n" % i for i in range(2, 7))))
    world.answers("- %s: compatible -- kept\n" % named)
    seen, excess, judged = _short(world)
    assert seen == [named] and excess == ["goal 0007-r", "record %s" % other]
    assert [g["id"] for g in judged if g["rival"]] == ["%04d-r" % i for i in range(2, 7)]
    assert world.lib()[0] == []                                     # no goal answer is asked for 0007-r


def test_goals_in_flight_go_before_unnamed_record_goals(tmp_path):
    world = _world(tmp_path)
    for i in range(2, 7):
        world.rival("%04d-r" % i)
    rid = _records(world, 1)[0]
    seen, excess, judged = _short(world)
    assert [g["id"] for g in judged] == ["%04d-r" % i for i in range(2, 7)] and excess == ["record %s" % rid]


def test_a_resolved_record_frees_its_slot(tmp_path):
    world = _world(tmp_path)
    ids = _records(world, 6)
    path = gc._path(str(world.sdlc), "record", A, ids[-1])
    gc._create_question(str(world.sdlc), path, {"raised_by": A, "record": ids[-1], "resolved": 1.0})
    seen, excess, _ = _short(world)
    assert sorted(seen) == sorted(ids[:-1]) and excess == []


def test_a_resolved_pair_frees_its_slot(tmp_path):
    world = _world(tmp_path)
    for i in range(2, 8):
        world.rival("%04d-r" % i)
    _question(str(world.sdlc), A, "0002-r", resolved=1.0)
    _, excess, judged = _short(world)
    assert [g["id"] for g in judged] == ["%04d-r" % i for i in range(3, 8)] and excess == []


# ------------------------------------------------------------------ a resolved question stays answered

def _age(sdlc):
    old = time.time() - 91 * 86400
    for path in (sdlc / "state").rglob("*"):
        if path.is_file():
            os.utime(path, (old, old))


@pytest.mark.parametrize("raiser_is_a", [True, False])
def test_a_resolved_pair_is_not_asked_again_after_pruning(tmp_path, raiser_is_a):
    world = _planted(tmp_path)
    assert world.end_research()[0] == 2
    goal, other = (A, B) if raiser_is_a else (B, A)
    gc.resolve(str(world.sdlc), A + ".md", "keep both", other=B)
    if not raiser_is_a:
        world.goal(A, "%s.\n" % QA, status="in_progress")
        world.doc(B, dossier(check=opposes(A, QB, QA)))
    else:
        world.goal(A, "%s.\n" % QA)
    _age(world.sdlc)
    gc._prune(str(world.sdlc), set())
    assert not gc._pair_path(str(world.sdlc), A, B).exists()
    refusals, _ = world.lib(goal)
    judged = gc.shortlist(str(world.sdlc), CFG, goal + ".md")[0]
    assert refusals == [] and other not in [g["id"] for g in judged], (refusals, judged)
    assert gc.pick_hold(str(world.sdlc), CFG, goal + ".md", False) is None


def test_a_resolved_record_is_not_asked_again_after_pruning(tmp_path):
    world = _world(tmp_path)
    rid = _records(world, 1)[0]
    world.answers(undoes(rid))
    assert world.end_research()[0] == 2
    gc.resolve(str(world.sdlc), A + ".md", "superseded", record=rid)
    world.goal(A, "%s.\n" % QA)
    _age(world.sdlc)
    gc._prune(str(world.sdlc), set())
    assert not gc._path(str(world.sdlc), "record", A, rid).exists()
    refusals, _ = world.lib()
    assert refusals == [] and _short(world)[0] == [], refusals


# ------------------------------------------------------------------ printed commands

def _clean_shell(world, line, home=None):
    env = {"PATH": os.environ["PATH"], "HOME": home or str(world.tmp)}
    return subprocess.run(["bash", "-c", line], cwd=str(world.repo), env=env, capture_output=True, text=True)


def _resolve_in(text):
    found = re.search(r'(python3 \S*goal_check\.py\S* resolve .*? --reason "\.\.\.")', text)
    assert found, "no runnable resolve command in %r" % text
    return found.group(1)


@pytest.mark.parametrize("under_home", [False, True])
def test_the_printed_brief_command_runs_with_a_clean_environment(tmp_path, under_home):
    world = _world(tmp_path)
    world.rival()
    home = str(ROOT.parent) if under_home else str(world.tmp)
    world.env["HOME"] = home
    out = world.run("reuse.py", "brief", ".sdlc", A + ".md")[1]
    printed = re.search(r"After writing ## Footprint run: (.*)$", out, re.M).group(1)
    assert not re.search(r"""(?:^|[\s'"])/""", printed) and "$" not in printed, printed      # a tracked dossier gets it
    assert printed.startswith("python3 ~/%s/" % ROOT.name if under_home else "python3 ../"), printed
    got = _clean_shell(world, printed, home)
    assert got.returncode == 0 and QB in got.stdout, (printed, got)


@pytest.mark.parametrize("again", [False, True])
def test_the_refusals_resolve_command_runs_as_printed(tmp_path, again):
    world = _planted(tmp_path)
    rc, out, err = world.end_research()
    if again:
        rc, out, err = world.start_plan()
    got = _clean_shell(world, _resolve_in(err))
    assert rc == 2 and got.returncode == 0 and "resolved:" in got.stdout, (err, got)


@pytest.mark.parametrize("hold", ["pick", "merge"])
def test_the_holds_resolve_command_runs_as_printed(tmp_path, hold):
    world = _world(tmp_path)
    _question(str(world.sdlc))
    if hold == "pick":
        line = gc.pick_hold(str(world.sdlc), CFG, B + ".md", False)
    else:
        line = gc.merge_hold(str(world.sdlc), CFG, B + ".md", "9")
        after = shlex.split(line.split(" then ", 1)[1])
        assert after[0] == "python3" and pathlib.Path(after[1]).is_file() and after[2] == "merge", after
    got = _clean_shell(world, _resolve_in(line))
    assert got.returncode == 0 and "resolved:" in got.stdout, (line, got)


def test_the_posted_park_text_holds_no_local_path(tmp_path):
    world = _planted(tmp_path)
    world.end_research()
    shown = "".join(p.read_text(errors="replace") for p in world.sdlc.rglob("*") if p.is_file()
                    and "goal-check" not in str(p) and "research" not in str(p))        # what a park publishes
    command = "`python3 <installed-sigma>/skills/sigma-loop/scripts/goal_check.py resolve .sdlc %s --with %s" % (A, B)
    assert command in shown and str(ROOT) not in shown, shown
    line = _resolve_in(shown[shown.index("`python3 <installed-sigma>"):].replace("<installed-sigma>", str(ROOT)))
    assert _clean_shell(world, line).returncode == 0


# ------------------------------------------------------------------ quotes and answer ids

@pytest.mark.parametrize("quote", ["blocked by ##12", "blocked by #@12", "blocked by #12 now"])
def test_a_quote_cannot_carry_a_blocker_edge(quote):
    cleaned = gc._clean(quote)
    assert blocker_scan.extract_refs(cleaned) == [] and "#" not in cleaned and "@" not in cleaned, cleaned


@pytest.mark.parametrize("head", ["goal %s" % B, "**%s**" % B, "**goal %s**" % B, "**%s:**" % B])
def test_an_answer_id_may_be_written_as_the_brief_heads_it(tmp_path, head):
    world = _world(tmp_path)
    world.rival()
    tail = "" if head.endswith(":**") else ":"
    world.doc(A, dossier(check="- %s%s compatible -- apart\n" % (head, tail)))
    assert world.lib()[0] == []


def test_a_record_answer_may_be_headed_record(tmp_path):
    world = _world(tmp_path)
    rid = _records(world, 1)[0]
    world.answers("- record %s: compatible -- kept\n" % rid)
    assert world.lib()[0] == []


# ------------------------------------------------------------------ the word check

PHRASE = "run the full test suite"


def _suite(tmp_path, where):
    world = _world(tmp_path)
    world.doc("0010-old")
    rid = world.record(issue="0010-old", choice="Ship it", reason=PHRASE)
    if where == "record goal":
        world.goal("0010-old", "Always %s.\n" % PHRASE, status="done")
    elif where == "judged goal":
        world.rival(text="We %s.\n" % PHRASE)
        world.doc(A, dossier(check="- %s: compatible -- apart\n" % B))
    return world, rid


@pytest.mark.parametrize("where, refused", [("record goal", False), ("judged goal", False), ("nowhere", True)])
def test_words_a_judged_goal_already_says_are_not_a_leak(tmp_path, where, refused):
    world, rid = _suite(tmp_path, where)
    got = gc.leaks(str(world.sdlc), A + ".md", ["We %s before merge." % PHRASE])
    assert got == ([rid] if refused else []), got


def test_non_utf8_bytes_do_not_hide_copied_record_words(tmp_path):
    """The dossier is only on the goal branch and neither file is UTF-8: it still names what to compare with."""
    world, rid = _leak_world(tmp_path)
    goal = Goal(world)
    local = world.sdlc / "research" / (A + ".md")
    body = b"\xff\n" + local.read_bytes()
    local.unlink()
    goal.put("research/%s.md" % A, "")
    (goal.wt / ".sdlc" / "research" / (A + ".md")).write_bytes(body + COPY.encode())
    _git(goal.wt, "add", "-A")
    _git(goal.wt, "commit", "-q", "-m", "bytes")
    said = _work_mod()._goal_check_commit_refusal(str(world.sdlc), A + ".md", str(goal.wt))
    assert "repeats the words of record %s" % rid in said and REASON not in said, said
