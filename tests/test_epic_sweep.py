"""#2274: the epic sweep. Fixtures only: every read and write goes through a fake host, never a real repo.

Done-when lines, one test each: met -> closed with comment (close mode); not_planned child / open Tracks ref ->
one gap comment + one follow-up per gap; moved-and-open goal (product-lead rule) -> one comment, no follow-up;
0 children / open children / open child epic / keep-open -> untouched; second sweep posts nothing; flag never closes;
no judge -> close mode refuses to close.
"""
import importlib.util
import pathlib

import pytest

SCRIPTS = pathlib.Path(__file__).resolve().parent.parent / "skills" / "sigma-loop" / "scripts"


def _mod():
    spec = importlib.util.spec_from_file_location("epic_sweep", SCRIPTS / "epic_sweep.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class FakeHost:
    def __init__(self, epics, issues=None, children=None, comments=None, judge=None):
        self.epics = epics                       # list of {number, body, labels}
        self.issues = issues or {}               # n -> {state, state_reason, labels, parent}
        self.children = children or {}           # epic -> [child numbers]
        self.cmts = comments or {}               # n -> [bodies]
        self.judge_fn = judge
        self.now_state = {}
        self.closed, self.followups, self.posted, self.recorded, self.judged = [], [], [], [], []

    def list_epics(self):
        return self.epics

    def sub_issues(self, n):
        return [dict(number=c, **self.issues[c]) for c in self.children.get(n, [])]

    def read(self, ref):
        return self.issues.get(ref)

    def comments(self, n):
        return list(self.cmts.get(n, []))

    def comment(self, n, body):
        self.posted.append((n, body))
        self.cmts.setdefault(n, []).append(body)

    def close(self, n, reason):
        self.closed.append((n, reason))
        self.now_state[n] = {"state": "closed", "state_reason": reason}

    def read_epic(self, n):
        e = next(e for e in self.epics if e["number"] == n)
        return {"state": "open", "state_reason": None, "body": e.get("body"), "labels": e.get("labels"),
                **self.now_state.get(n, {})}

    def file_followup(self, epic, gap):
        self.followups.append((epic, gap["key"]))

    def record(self, epic, text):
        self.recorded.append((epic, text))

    def judge(self, packet):
        self.judged.append(packet)
        return self.judge_fn(packet) if self.judge_fn else None


CLOSED = {"state": "closed", "state_reason": "completed", "labels": [], "parent": None}


def _closed(**kw):
    return {**CLOSED, **kw}


def _met(packet):
    return {"met": True, "gaps": []}


def _epic(n=1, body="Done when: all shipped.", labels=("epic",)):
    return {"number": n, "body": body, "labels": list(labels)}


def _sweep(host, mode="close", apply=True, cfg=None):
    es = _mod()
    return es.sweep(host, {"epics": {"auto_close": mode, **(cfg or {})}}, apply=apply)


def test_met_epic_closes_with_comment_in_close_mode():
    h = FakeHost([_epic()], {10: _closed(), 11: _closed()}, {1: [10, 11]}, judge=_met)
    r = _sweep(h)
    assert h.closed == [(1, "completed")]
    assert len(h.posted) == 1 and "#10" in h.posted[0][1] and "#11" in h.posted[0][1]
    assert r["closed"] == [1] and h.recorded


def test_not_planned_child_the_done_when_needs_stays_open_with_one_gap_and_one_followup():
    gap = {"met": False, "gaps": [{"ref": 11, "item": "ship the exporter"}]}
    h = FakeHost([_epic()], {10: _closed(), 11: _closed(state_reason="not_planned")}, {1: [10, 11]},
                 judge=lambda p: gap)
    _sweep(h)
    assert h.closed == [] and len(h.posted) == 1 and len(h.followups) == 1
    assert "ship the exporter" in h.posted[0][1]
    packet = h.judged[0]
    assert {c["number"]: c["reason"] for c in packet["children"]} == {10: "completed", 11: "not_planned"}


def test_open_issue_in_tracks_list_is_a_gap_without_asking_the_judge_to_find_it():
    body = "Tracks: #50\nDone when: tracked work lands."
    h = FakeHost([_epic(body=body)], {10: _closed(), 50: {"state": "open", "state_reason": None, "labels": [],
                                                           "parent": None}}, {1: [10]}, judge=_met)
    _sweep(h)
    assert h.closed == [] and len(h.posted) == 1 and len(h.followups) == 1
    assert "#50" in h.posted[0][1]


def test_moved_open_goal_gets_one_comment_naming_where_it_lives_and_no_followup():
    body = "Goals: #50\nDone when: shipped."
    h = FakeHost([_epic(body=body)],
                 {10: _closed(), 50: {"state": "open", "state_reason": None, "labels": [], "parent": 99}},
                 {1: [10]}, judge=_met)
    _sweep(h)
    assert h.closed == [] and h.followups == [] and len(h.posted) == 1
    assert "#50" in h.posted[0][1] and "#99" in h.posted[0][1]


def test_untouched_epics_have_no_writes_and_no_judge_call():
    open_child = {"state": "open", "state_reason": None, "labels": [], "parent": 1}
    open_epic_child = {"state": "open", "state_reason": None, "labels": ["epic"], "parent": 1}
    h = FakeHost(
        [_epic(1), _epic(2), _epic(3), _epic(4)],
        {10: _closed(), 20: open_child, 30: open_epic_child, 40: _closed()},
        {2: [20], 3: [30], 4: [40]},
        comments={4: ["keep this one <!-- sigma:keep-open -->"]}, judge=_met)
    r = _sweep(h)
    assert (h.closed, h.posted, h.followups, h.judged) == ([], [], [], [])
    assert r["skipped"] == {1: "no_children", 2: "open_children", 3: "open_child_epic", 4: "keep_open"}


def test_second_sweep_with_no_change_posts_nothing_new():
    gap = {"met": False, "gaps": [{"ref": 11, "item": "ship the exporter"}]}
    h = FakeHost([_epic()], {10: _closed(), 11: _closed(state_reason="not_planned")}, {1: [10, 11]},
                 judge=lambda p: gap)
    _sweep(h)
    again = _sweep(h)
    assert len(h.posted) == 1 and len(h.followups) == 1 and again["flagged"] == []


def test_changed_gaps_comment_again_but_never_refile_a_known_followup():
    first = {"met": False, "gaps": [{"ref": 11, "item": "a"}]}
    state = {"v": first}
    h = FakeHost([_epic()], {10: _closed(), 11: _closed()}, {1: [10, 11]}, judge=lambda p: state["v"])
    _sweep(h)
    state["v"] = {"met": False, "gaps": [{"ref": 11, "item": "a"}, {"ref": 12, "item": "b"}]}
    _sweep(h)
    assert len(h.posted) == 2 and len(h.followups) == 2


def test_flag_mode_never_closes_and_never_files():
    gap = {"met": False, "gaps": [{"ref": 11, "item": "x"}]}
    h = FakeHost([_epic(1), _epic(2)], {10: _closed(), 20: _closed(), 11: _closed()}, {1: [10], 2: [20]},
                 judge=lambda p: gap if p["epic"] == 1 else {"met": True, "gaps": []})
    _sweep(h, mode="flag")
    assert h.closed == [] and h.followups == [] and len(h.posted) == 2
    assert len(_sweep(h, mode="flag")["closed"]) == 0 and len(h.posted) == 2


def test_absent_or_bad_mode_is_off_and_off_touches_nothing():
    es = _mod()
    assert es.mode({}) == "off" and es.mode({"epics": {}}) == "off"
    assert es.mode({"epics": {"auto_close": "bogus"}}) == "off"
    assert es.mode({"epics": {"auto_close": "flag"}}) == "flag"
    h = FakeHost([_epic()], {10: _closed()}, {1: [10]}, judge=_met)
    _sweep(h, mode="off")
    assert (h.closed, h.posted, h.judged) == ([], [], [])
    assert es.sweep(h, {}, apply=True)["mode"] == "off" and h.posted == []


def test_close_mode_without_a_judge_never_closes():
    h = FakeHost([_epic()], {10: _closed()}, {1: [10]}, judge=None)
    r = _sweep(h)
    assert h.closed == [] and h.posted == [] and r["skipped"] == {1: "no_judge"}


def test_dry_run_writes_nothing():
    h = FakeHost([_epic()], {10: _closed()}, {1: [10]}, judge=_met)
    r = _sweep(h, apply=False)
    assert (h.closed, h.posted, h.recorded) == ([], [], []) and r["would_close"] == [1]


def test_unreadable_reference_is_a_gap_not_a_pass():
    h = FakeHost([_epic(body="Tracks: #77")], {10: _closed()}, {1: [10]}, judge=_met)
    _sweep(h)
    assert h.closed == [] and len(h.posted) == 1 and "#77" in h.posted[0][1]


def test_alias_label_and_summary_line():
    es = _mod()
    h = FakeHost([_epic(labels=("type:epic",))], {10: _closed()}, {1: [10]}, judge=_met)
    r = _sweep(h, cfg={"labels": ["type:epic"]})
    assert r["closed"] == [1]
    assert es.summary(r) == "epic sweep (close): 1 closed, 0 flagged, 0 skipped"


def test_keep_open_label_also_exempts():
    h = FakeHost([_epic(labels=("epic", "sigma:keep-open"))], {10: _closed()}, {1: [10]}, judge=_met)
    assert _sweep(h)["skipped"] == {1: "keep_open"} and h.closed == []


def test_unconfigured_alias_is_not_an_epic():
    h = FakeHost([_epic(labels=("type:epic",))], {10: _closed()}, {1: [10]}, judge=_met)
    _sweep(h)
    assert h.closed == [] and h.posted == []


def test_shrinking_gap_set_comments_once_then_stays_silent():
    state = {"v": {"met": False, "gaps": [{"ref": 11, "item": "a"}, {"ref": 12, "item": "b"}]}}
    h = FakeHost([_epic()], {10: _closed(), 11: _closed()}, {1: [10, 11]}, judge=lambda p: state["v"])
    _sweep(h)
    state["v"] = {"met": False, "gaps": [{"ref": 12, "item": "b"}]}
    for _ in range(4):
        _sweep(h)
    assert len(h.posted) == 2


def test_failed_followup_is_retried_and_flag_markers_do_not_block_close_mode():
    gap = {"met": False, "gaps": [{"ref": 11, "item": "a"}]}
    h = FakeHost([_epic()], {10: _closed(), 11: _closed()}, {1: [10, 11]}, judge=lambda p: gap)
    _sweep(h, mode="flag")
    assert h.followups == []
    real, calls = h.file_followup, {"n": 0}

    def flaky(epic, g):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("boom")
        real(epic, g)
    h.file_followup = flaky
    _sweep(h)
    _sweep(h)
    _sweep(h)
    assert len(h.followups) == 1 and calls["n"] == 2


def test_reworded_judge_gap_without_ref_does_not_recomment_or_refile():
    n = {"i": 0}

    def judge(p):
        n["i"] += 1
        return {"met": False, "gaps": [{"ref": None, "item": "wording %d" % n["i"]}]}
    h = FakeHost([_epic()], {10: _closed()}, {1: [10]}, judge=judge)
    for _ in range(3):
        _sweep(h)
    assert len(h.posted) == 1 and len(h.followups) == 1


def test_a_raising_judge_is_no_verdict_and_other_epics_still_run():
    def judge(p):
        if p["epic"] == 1:
            raise RuntimeError("down")
        return {"met": True, "gaps": []}
    h = FakeHost([_epic(1), _epic(2)], {10: _closed(), 20: _closed()}, {1: [10], 2: [20]}, judge=judge)
    r = _sweep(h)
    assert r["closed"] == [2] and r["skipped"] == {1: "no_judge"}


def test_gap_that_leaves_and_returns_is_never_filed_twice():
    seq = iter([[11, 12], [12], [11, 12]])
    h = FakeHost([_epic()], {10: _closed()}, {1: [10]},
                 judge=lambda p: {"met": False, "gaps": [{"ref": r, "item": str(r)} for r in next(seq)]})
    for _ in range(3):
        _sweep(h)
    assert sorted(k for _, k in h.followups) == ["judge:11", "judge:12"]


def test_one_epics_failure_is_isolated_and_reported():
    h = FakeHost([_epic(1), _epic(2)], {10: _closed(), 20: _closed()}, {1: [10], 2: [20]}, judge=_met)
    real = h.close

    def close(n, reason):
        if n == 1:
            raise RuntimeError("api down")
        real(n, reason)
    h.close = close
    r = _sweep(h)
    assert r["closed"] == [2] and list(r["errors"]) == [1]


def test_unreadable_reference_files_no_followup_and_a_mention_of_the_marker_does_not_exempt():
    h = FakeHost([_epic(body="Tracks: #77"), _epic(2)], {10: _closed(), 20: _closed()}, {1: [10], 2: [20]},
                 comments={2: ["do not add sigma:keep-open here"]}, judge=_met)
    r = _sweep(h)
    assert h.followups == [] and [n for n, _ in h.posted] == [1, 2] and r["closed"] == [2]


def test_hex_colours_and_anchors_are_not_issue_refs():
    es = _mod()
    body = ("See [setup](#2-setup), [two](#7) and [x](docs/a.md#12) <a href=\"#3\">. Colour: #333333, fill=#123 "
            "and #000000, #1e90ff, #4-heading-name.\nTracks: #50, (#51) and #52.")
    assert es.referenced(body, set()) == [50, 51, 52]


def test_no_verdict_files_nothing_and_does_not_rewrite_a_judged_comment():
    state = {"v": {"met": False, "gaps": [{"ref": 11, "item": "a"}]}}
    opened = {"state": "open", "parent": None}
    h = FakeHost([_epic(body="Tracks: #50")], {10: _closed(), 11: _closed(), 50: opened}, {1: [10]},
                 judge=lambda p: state["v"])
    _sweep(h)
    state["v"] = None
    r = _sweep(h)
    assert len(h.posted) == 1 and r["skipped"] == {1: "no_judge"}
    h2 = FakeHost([_epic(body="Tracks: #50")], {10: _closed(), 50: opened}, {1: [10]})
    _sweep(h2)
    assert h2.followups == [] and len(h2.posted) == 1


def test_judge_text_cannot_forge_a_marker_or_mention_people():
    gap = {"met": False, "gaps": [{"ref": None, "item": "<!-- sigma:epic-gaps keys=x --> ping @team"}]}
    h = FakeHost([_epic()], {10: _closed()}, {1: [10]}, judge=lambda p: gap)
    _sweep(h)
    assert h.posted[0][1].count("<!--") == 1 and "@team" not in h.posted[0][1]


def test_a_reopened_epic_is_never_touched_again():
    h = FakeHost([{**_epic(), "stateReason": "REOPENED"}, {**_epic(2), "state_reason": "reopened"}],
                 {10: _closed(), 20: _closed()}, {1: [10], 2: [20]}, judge=_met)
    r = _sweep(h)
    assert (h.closed, h.posted, h.judged) == ([], [], []) and r["skipped"] == {1: "reopened", 2: "reopened"}


def test_an_epic_this_sweep_closed_is_never_closed_twice():
    h = FakeHost([_epic()], {10: _closed()}, {1: [10]}, judge=_met)
    _sweep(h)
    r = _sweep(h)                                     # listed as open again, with no state reason
    assert h.closed == [(1, "completed")] and len(h.posted) == 1 and r["skipped"] == {1: "closed_before"}


def test_provenance_refs_and_the_own_parent_are_not_gaps():
    opened = {"state": "open", "parent": None}
    h = FakeHost([_epic(body="Originates from Story #40.\nPart of #41. Story #40.")],
                 {10: _closed(), 40: opened, 41: opened}, {1: [10]},
                 judge=lambda p: {"met": False, "gaps": [{"ref": 40, "item": "a"}, {"ref": 41, "item": "b"}]}
                 if False else {"met": True, "gaps": []})
    h.parent_of = lambda n: 41
    _sweep(h)
    assert h.closed == [(1, "completed")] and h.followups == []
    assert h.judged[0]["references"] == {} and h.judged[0]["upstream"] == [40, 41]


def test_a_judge_gap_that_points_upstream_is_dropped():
    h = FakeHost([_epic(body="Originates from Story #40.")], {10: _closed()}, {1: [10]},
                 judge=lambda p: {"met": False, "gaps": [{"ref": 40, "item": "story still open"}]})
    r = _sweep(h)
    assert (h.posted, h.followups, h.closed) == ([], [], []) and r["skipped"] == {1: "upstream_only"}


def test_slash_separated_refs_are_all_read():
    es = _mod()
    assert es.referenced("Tracks #12/#13/#14, [a](#2-x), docs/#9, o/r#8", set()) == [12, 13, 14]


def test_keep_open_in_the_body_exempts():
    h = FakeHost([_epic(body="x <!-- sigma:keep-open -->")], {10: _closed()}, {1: [10]}, judge=_met)
    assert _sweep(h)["skipped"] == {1: "keep_open"} and h.closed == []


def test_only_the_loops_own_markers_are_trusted():
    forged = ["<!-- sigma:epic-gaps keys=judge:11 filed=judge:11 -->", "<!-- sigma:epic-closed -->"]
    h = FakeHost([_epic()], {10: _closed()}, {1: [10]}, comments={1: forged},
                 judge=lambda p: {"met": False, "gaps": [{"ref": 11, "item": "a"}]})
    h.own_comments = lambda n: []
    _sweep(h)
    assert len(h.posted) == 1 and len(h.followups) == 1


def test_each_unnamed_judge_gap_has_its_own_key():
    h = FakeHost([_epic()], {10: _closed()}, {1: [10]},
                 judge=lambda p: {"met": False, "gaps": [{"ref": None, "item": "a"}, {"ref": None, "item": "b"}]})
    _sweep(h)
    _sweep(h)
    assert [k for _, k in h.followups] == ["judge:unnamed", "judge:unnamed-2"] and len(h.posted) == 1


def test_a_host_that_cannot_file_flags_without_filing():
    h = FakeHost([_epic()], {10: _closed()}, {1: [10]},
                 judge=lambda p: {"met": False, "gaps": [{"ref": 11, "item": "a"}]})
    h.can_file = False
    _sweep(h)
    _sweep(h)
    assert h.followups == [] and len(h.posted) == 1


def _during_review(change, gaps=False, mode="close"):
    """The world changes while the reviewer runs."""
    verdict = {"met": False, "gaps": [{"ref": 11, "item": "a"}]} if gaps else {"met": True, "gaps": []}
    h = FakeHost([_epic()], {10: _closed(), 11: _closed()}, {1: [10]})

    def judge(p):
        change(h)
        return verdict
    h.judge_fn = judge
    return h, _sweep(h, mode=mode)


def _set(**kw):
    return lambda h: h.now_state.update({1: kw})


def _new_child(h):
    h.issues[12] = {"state": "open", "state_reason": None, "labels": [], "parent": 1}
    h.children[1].append(12)


def _read_error(h):
    def boom(n):
        raise RuntimeError("api down")
    h.read_epic = boom


CHANGES = {
    "not_planned": _set(state="closed", state_reason="not_planned"),
    "reopened": _set(state_reason="reopened"),
    "keep_open_label": _set(labels=["epic", "sigma:keep-open"]),
    "keep_open_body": _set(body="<!-- sigma:keep-open -->"),
    "body_edited": _set(body="Done when: also the docs."),
    "keep_open_comment": lambda h: h.cmts.update({1: ["<!-- sigma:keep-open -->"]}),
    "open_child": _new_child,
    "child_reopened": lambda h: h.issues[10].update(state="open", state_reason="reopened"),
    "read_error": _read_error,
}


@pytest.mark.parametrize("name", sorted(CHANGES))
@pytest.mark.parametrize("gaps,mode", [(False, "close"), (True, "close"), (False, "flag"), (True, "flag")])
def test_a_change_during_the_review_stops_every_write(name, gaps, mode):
    h, r = _during_review(CHANGES[name], gaps=gaps, mode=mode)
    assert (h.closed, h.posted, h.followups, h.recorded) == ([], [], [], [])
    assert r["skipped"].get(1) == "changed" or 1 in r["errors"]


def test_a_change_after_a_filing_stops_the_comment_and_after_a_close_the_close_comment():
    h = FakeHost([_epic()], {10: _closed(), 11: _closed()}, {1: [10]},
                 judge=lambda p: {"met": False, "gaps": [{"ref": 11, "item": "a"}, {"ref": 12, "item": "b"}]})
    h.file_followup = lambda n, g: (h.followups.append((n, g["key"])), _set(state="closed")(h))
    _sweep(h)
    assert len(h.followups) == 1 and h.posted == []
    h = FakeHost([_epic()], {10: _closed()}, {1: [10]}, judge=_met)
    h.close = lambda n, reason: (h.closed.append(n), _set(state="open", state_reason="reopened")(h))
    _sweep(h)
    assert h.closed == [1] and h.posted == []


def test_the_follow_ups_this_run_filed_are_not_a_change():
    h = FakeHost([_epic()], {10: _closed()}, {1: [10]},
                 judge=lambda p: {"met": False, "gaps": [{"ref": 11, "item": "a"}, {"ref": 12, "item": "b"}]})
    h.filed_children = set()

    def file(n, g):
        number = 500 + len(h.followups)
        h.followups.append((n, g["key"]))
        h.issues[number] = {"state": "open", "state_reason": None, "labels": [], "parent": 1}
        h.children[1].append(number)
        h.filed_children.add(number)
    h.file_followup = file
    _sweep(h)
    assert len(h.followups) == 2 and len(h.posted) == 1
