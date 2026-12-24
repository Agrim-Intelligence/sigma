"""#1611: the full read for the stored dependency map, against a scripted repository (no network).

Every guard here was run red once against its own deliberate break (the `control:` line in each
docstring names the break)."""
import importlib.util
import json
import math
import pathlib
import re
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
S = ROOT / "skills" / "sigma-loop" / "scripts"


def _mod(name):
    spec = importlib.util.spec_from_file_location(name, S / (name + ".py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


dc = _mod("dag_collect")
ds = dc.dag_store
dag_cli = _mod("dag")

NOW = 1_800_000_000.0
REPO = "owner/repo"
CONFIG = {"discovery": {"github": {"repo": REPO, "assignee": "me-user"}, "dag": {"mode": "on"}}}


def _issue(number, labels=(), body="", state="open", pr=False, merged=False):
    it = {"number": number, "title": "fixture issue %d" % number, "body": body, "state": state,
          "labels": [{"name": n} for n in labels], "assignees": [], "updated_at": "2026-10-01T00:00:00Z"}
    if pr:
        it["pull_request"] = {"merged_at": "2026-10-01T00:00:00Z" if merged else None}
    return it


class Fake:
    """A scripted repository: list endpoint filters by label and paginates; single reads by number."""

    def __init__(self, issues, prs=None, fail=None):
        self.issues = {i["number"]: i for i in issues}
        self.prs = prs or {}                    # number -> {"state":..., "merged":...}
        self.fail = fail                        # callable(args) -> raise
        self.calls = []

    def __call__(self, args):
        self.calls.append(list(args))
        if self.fail:
            self.fail(args)
        ep = args[1]
        fields = {}
        for i, a in enumerate(args):
            if a == "-f":
                k, _, v = args[i + 1].partition("=")
                fields[k] = v
        m = re.search(r"/(issues|pulls)/(\d+)$", ep)
        if m and m.group(1) == "issues":
            return json.dumps(self.issues[int(m.group(2))])
        if m:
            return json.dumps(self.prs[int(m.group(2))])
        want = [x for x in fields.get("labels", "").split(",") if x]
        rows = [i for i in self.issues.values() if i["state"] == "open"
                and all(w in [l["name"] for l in i["labels"]] for w in want)]
        rows.sort(key=lambda i: i["number"])
        per, page = int(fields["per_page"]), int(fields["page"])
        return json.dumps(rows[(page - 1) * per:page * per])

    def lists(self):
        return [c for c in self.calls if re.search(r"/issues$", c[1])]


def _by_num(rep):
    return {n["number"]: n for n in rep["map"]["nodes"]}


def _world():
    """Goal 1 blocked by: parked 2, follow-up-only 3, third-party 4, open PR 5; and 6 outside."""
    return Fake([
        _issue(1, ["sdlc:goal"], "Blocked by: #2\nBlocked by: #3\nBlocked by: #4\nBlocked by: #5"),
        _issue(2, ["sdlc:parked", "priority:P1"], ""),
        _issue(3, ["sdlc:followup"], ""),
        _issue(4, ["sdlc:blocking"], ""),
        _issue(5, [], "", pr=True),
    ], prs={5: {"state": "open", "merged": False}})


def test_blockers_outside_the_goal_label_are_nodes(tmp_path):
    """A parked, follow-up-only, third-party-labelled and pull-request blocker all appear, with the
    right life and state.
    control: fetch only the goal label (label_sets reduced to the goal) -> parked/follow-up absent."""
    rep = dc.collect(tmp_path, CONFIG, _world(), NOW)
    nodes = _by_num(rep)
    assert nodes[2]["life"] == "parked" and nodes[2]["prio"] == "P1" and nodes[2]["in_corpus"]
    assert nodes[3]["life"] == "needs-label" and nodes[3]["in_corpus"]
    assert nodes[4]["life"] == "blocking"
    assert nodes[5]["kind"] == "pr" and nodes[5]["state"] == "open" and not nodes[5]["in_corpus"]
    assert nodes[1]["life"] == "goal"
    assert {(e["blocker"], e["blocked"]) for e in rep["map"]["edges"]} == {(2, 1), (3, 1), (4, 1), (5, 1)}


def test_no_assignee_on_any_list_request(tmp_path):
    """The configured assignee never reaches a request.
    control: pass the configured assignee into list_issues -> an `assignee=` argument appears."""
    run = _world()
    dc.collect(tmp_path, CONFIG, run, NOW)
    assert len(run.lists()) == 5
    for c in run.calls:
        assert not any(str(a).startswith("assignee") for a in c)
        assert "me-user" not in " ".join(c)


def test_call_count_is_pages_plus_outside_reads_capped_at_25(tmp_path):
    """G goals, B blocked, P parked, F follow-ups: list calls = sum ceil(n/100) (at least one page
    per label set); outside reads stop at 25 and the remainder is `unread`.
    control: remove the cap (OUTSIDE_MAX huge) -> reads exceed 25 and `unread` is empty."""
    G, B, P, F = 230, 90, 3, 0
    issues, n = [], 1000
    for count, lab in ((G, "sdlc:goal"), (B, "sdlc:blocked"), (P, "sdlc:parked"), (F, "sdlc:followup")):
        for _ in range(count):
            n += 1
            issues.append(_issue(n, [lab]))
    refs = list(range(1, 31))                           # 30 outside numbers, all open issues
    issues[0]["body"] = "\n".join("Blocked by: #%d" % r for r in refs)
    issues += [_issue(r) for r in refs]
    run = Fake(issues)
    rep = dc.collect(tmp_path, CONFIG, run, NOW)
    pages = sum(max(1, math.ceil(c / 100)) for c in (G, B, P, F, 0))
    assert rep["calls"]["list"] == pages == 3 + 1 + 1 + 1 + 1
    assert rep["calls"]["read"] == 25
    assert sorted(rep["unread"]) == list(range(1, 6))   # newest first: 30..6 read, 5..1 unread
    assert all(_by_num(rep)[r]["state"] == "unknown" for r in rep["unread"])
    assert _by_num(rep)[30]["state"] == "open"
    assert not rep["partial"]


@pytest.mark.parametrize("pr,expect", [
    ({"state": "closed", "merged": True}, "merged"),
    ({"state": "closed", "merged": False}, "closed-unmerged"),
    ({"state": "open", "merged": False}, "open"),
    (None, "unknown"),
])
def test_pull_request_rule(tmp_path, pr, expect):
    """merged resolves, closed-unmerged does not, open is open, unreadable is unknown.
    control: treat any closed PR as merged -> the closed-unmerged case goes red."""
    run = Fake([_issue(1, ["sdlc:goal"], "Blocked by: #9"), _issue(9, [], "", pr=True)],
               prs={9: pr} if pr else {})
    rep = dc.collect(tmp_path, CONFIG, run, NOW)
    node = _by_num(rep)[9]
    assert node["kind"] == "pr" and node["state"] == expect
    g = dc.dag_core.build([dc.dag_core.Node(n["number"], n["kind"], n["state"], n["life"], n["prio"])
                           for n in rep["map"]["nodes"]],
                          [(e["blocker"], e["blocked"], e["source"]) for e in rep["map"]["edges"]])
    assert g.resolved(9) == (expect == "merged")


def test_resolved_outside_node_is_cached_seven_days(tmp_path):
    """A resolved outside node in the previous map is not read again inside seven days, and is read
    again after."""
    run = Fake([_issue(1, ["sdlc:goal"], "Blocked by: #9"), _issue(9, state="closed")])
    first = dc.collect(tmp_path, CONFIG, run, NOW)
    assert first["calls"]["read"] == 1
    prev = dict(first["map"])
    run2 = Fake([_issue(1, ["sdlc:goal"], "Blocked by: #9"), _issue(9, state="closed")])
    again = dc.collect(tmp_path, CONFIG, run2, NOW + 3 * 86400, prev)
    assert again["calls"]["read"] == 0 and _by_num(again)[9]["state"] == "closed"
    later = dc.collect(tmp_path, CONFIG, run2, NOW + 8 * 86400, prev)
    assert later["calls"]["read"] == 1


def _prev_with(read_at, state="closed", header_ok=None):
    """A saved map whose header is fresh at `header_ok` and whose node 9 was read at `read_at`."""
    node = {"number": 9, "kind": "issue", "state": state, "life": "none", "prio": None,
            "in_corpus": False}
    if read_at:
        node["read_at"] = read_at
    h = {"repo": REPO, "built_at": header_ok, "refreshed_at": header_ok, "last_ok_at": header_ok,
         "last_error": None, "partial": False, "cursor": None, "etag": None, "checked_at": None}
    return {"header": h, "nodes": [node], "edges": []}


def test_outside_node_stores_its_own_read_stamp(tmp_path):
    """control: drop read_at from the outside node -> the stamp is absent."""
    run = Fake([_issue(1, ["sdlc:goal"], "Blocked by: #9"), _issue(9, state="closed")])
    rep = dc.collect(tmp_path, CONFIG, run, NOW)
    assert _by_num(rep)[9]["read_at"] == dc._iso(NOW)


def test_expiry_follows_the_node_not_the_header(tmp_path):
    """A map refreshed a minute ago still re-reads a node last read 8 days ago.
    control: _cached uses the header last_ok_at again -> zero reads, this goes red."""
    now = NOW + 8 * 86400
    prev = _prev_with(dc._iso(NOW), header_ok=dc._iso(now - 60))
    run = Fake([_issue(1, ["sdlc:goal"], "Blocked by: #9"), _issue(9, state="closed")])
    rep = dc.collect(tmp_path, CONFIG, run, now, prev)
    assert rep["calls"]["read"] == 1


def test_reopened_issue_is_seen_open_after_expiry(tmp_path):
    """control: header-based expiry keeps the stale closed node -> state stays closed."""
    now = NOW + 8 * 86400
    prev = _prev_with(dc._iso(NOW), header_ok=dc._iso(now - 60))
    run = Fake([_issue(1, ["sdlc:goal"], "Blocked by: #9"), _issue(9, state="open")])
    rep = dc.collect(tmp_path, CONFIG, run, now, prev)
    assert _by_num(rep)[9]["state"] == "open"


def test_unexpired_node_is_carried_with_its_original_stamp(tmp_path):
    """control: refresh read_at on carry-forward -> the stamp changes and expiry never fires."""
    now = NOW + 3 * 86400
    stamp = dc._iso(NOW)
    prev = _prev_with(stamp, header_ok=dc._iso(now - 60))
    run = Fake([_issue(1, ["sdlc:goal"], "Blocked by: #9"), _issue(9, state="closed")])
    rep = dc.collect(tmp_path, CONFIG, run, now, prev)
    assert rep["calls"]["read"] == 0 and _by_num(rep)[9]["read_at"] == stamp


def test_node_without_a_read_stamp_is_read_again(tmp_path):
    """An older saved file has no read_at: re-read once rather than trust it.
    control: treat a missing stamp as fresh -> zero reads."""
    prev = _prev_with(None, header_ok=dc._iso(NOW - 60))
    run = Fake([_issue(1, ["sdlc:goal"], "Blocked by: #9"), _issue(9, state="closed")])
    rep = dc.collect(tmp_path, CONFIG, run, NOW, prev)
    assert rep["calls"]["read"] == 1 and _by_num(rep)[9]["read_at"] == dc._iso(NOW)


def test_empty_goal_list_with_other_lists_non_empty_keeps_the_file(tmp_path):
    """One list answering empty while the others do not is a short answer, not a repository state.
    control: reduce the guard to the all-empty check -> the map is published without the goals."""
    p, good = _published(tmp_path, _world())
    only_parked = Fake([_issue(2, ["sdlc:parked"]), _issue(3, ["sdlc:followup"])])
    rep = dc.refresh(tmp_path, CONFIG, only_parked, NOW + 10)
    assert rep["status"] == "kept" and rep["last_error"] == "EmptyList"
    assert p.read_bytes() == good


def _published(tmp_path, run):
    rep = dc.refresh(tmp_path, CONFIG, run, NOW)
    assert rep["status"] == "saved"
    return ds.path(tmp_path), ds.path(tmp_path).read_bytes()


def test_failed_list_leaves_file_byte_identical(tmp_path):
    """A transport failure on any list keeps the old file and reports the class.
    control: save the half-built result on failure -> the bytes change."""
    p, good = _published(tmp_path, _world())

    def boom(args):
        if "labels=sdlc:parked" in args:
            raise RuntimeError("network down")
    rep = dc.refresh(tmp_path, CONFIG, Fake(_world().issues.values(), fail=boom), NOW + 10)
    assert rep["status"] == "kept" and rep["last_error"] == "GhApiError"
    assert p.read_bytes() == good


def test_empty_backlog_publishes_a_usable_empty_map(tmp_path):
    """Every list read fine and all came back empty: that is a repository state, not an error (#1933).
    control: restore the EmptyResult branch -> the file is kept and last_error is set."""
    _published(tmp_path, _world())
    rep = dc.refresh(tmp_path, CONFIG, Fake([]), NOW + 10)
    assert rep["status"] == "saved" and rep["last_error"] is None and not rep["partial"]
    m, why = ds.load(tmp_path, CONFIG)
    assert why == "ok" and m["nodes"] == [] and m["edges"] == []
    assert m["header"]["last_error"] is None and m["header"]["partial"] is False
    assert ds.usable(m, NOW + 10, 60) == (True, "ok")


def test_failed_list_on_an_empty_backlog_still_keeps_the_file(tmp_path):
    """The exception path is unchanged: one list raising publishes nothing, empty or not.
    control: treat a raised list as empty -> the empty map replaces the good one."""
    p, good = _published(tmp_path, _world())

    def boom(args):
        if "labels=sdlc:parked" in args:
            raise RuntimeError("network down")
    rep = dc.refresh(tmp_path, CONFIG, Fake([], fail=boom), NOW + 10)
    assert rep["status"] == "kept" and rep["last_error"] == "GhApiError"
    assert p.read_bytes() == good


def test_non_list_payload_is_an_error_not_an_empty_list(tmp_path):
    p, good = _published(tmp_path, _world())
    rep = dc.refresh(tmp_path, CONFIG, lambda a: json.dumps({"message": "Not Found"}), NOW + 10)
    assert rep["status"] == "kept" and rep["last_error"] and p.read_bytes() == good


def test_cap_marks_partial_and_usable_refuses(tmp_path):
    """A list that reaches the cap marks the map partial; the picker's gate refuses it.
    control: ignore the cap clause (partial = False) -> usable accepts the map."""
    assert dc.LIST_CAP == 2000
    run = Fake([_issue(n, ["sdlc:goal"]) for n in range(1, 251)])
    rep = dc.refresh(tmp_path, CONFIG, run, NOW, cap=250)
    assert rep["partial"] and rep["status"] == "saved"
    m, why = ds.load(tmp_path, CONFIG)
    assert why == "ok" and m["header"]["partial"] is True
    assert ds.usable(m, NOW, 60) == (False, "partial")
    rep2 = dc.refresh(tmp_path, CONFIG, run, NOW, cap=251)
    assert not rep2["partial"]
    assert ds.usable(ds.load(tmp_path, CONFIG)[0], NOW, 60) == (True, "ok")


def test_mode_off_touches_nothing(tmp_path):
    cfg = {"discovery": {"github": {"repo": REPO}, "dag": {"mode": "off"}}}
    run = _world()
    rep = dc.refresh(tmp_path / ".sdlc", cfg, run, NOW)
    assert rep["status"] == "off" and run.calls == [] and not (tmp_path / ".sdlc").exists()


def test_saved_map_is_numbers_and_codes_only(tmp_path):
    p, _ = _published(tmp_path, _world())
    text = p.read_text()
    assert "fixture issue" not in text and "Blocked by" not in text
    m, why = ds.load(tmp_path, CONFIG)
    assert why == "ok" and m["header"]["repo"] == REPO and m["header"]["last_error"] is None


def test_rebuild_verb_prints_call_counts(tmp_path, monkeypatch, capsys):
    (tmp_path / "config.json").write_text(json.dumps(CONFIG))
    dcm = dag_cli._load("dag_collect")
    monkeypatch.setattr(dag_cli, "_load", lambda name: dcm if name == "dag_collect" else _mod(name))
    real = dcm.refresh
    monkeypatch.setattr(dcm, "refresh", lambda sdlc, **kw: real(sdlc, CONFIG, _world(), NOW))
    assert dag_cli.main(["rebuild", "--sdlc", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "saved" in out and "list 5 read 1 pull 1" in out


# --- an open outside node keeps what its one read already holds (#1994) --------------------------------

def _open_outside(logins=("dana",), labels=("priority:P1", "sdlc:in-progress")):
    it = _issue(9, labels)
    it["assignees"] = [{"login": x} for x in logins]
    return it


def test_open_outside_issue_keeps_assignees_priority_and_life(tmp_path):
    """control: drop the assignees line -> no key; drop the _prio call -> prio None; drop the _life call -> life none."""
    run = Fake([_issue(1, ["sdlc:goal"], "Blocked by: #9"), _open_outside()])
    n = _by_num(dc.collect(tmp_path, CONFIG, run, NOW))[9]
    assert n["state"] == "open" and n["assignees"] == ["dana"] and n["prio"] == "P1" and n["life"] == "in-progress", n
    assert n["in_corpus"] is False


def test_closed_outside_issue_gains_no_fields(tmp_path):
    """control: set the fields before the state check -> a closed node gains assignees/prio/life."""
    it = _open_outside()
    it["state"] = "closed"
    n = _by_num(dc.collect(tmp_path, CONFIG, Fake([_issue(1, ["sdlc:goal"], "Blocked by: #9"), it]), NOW))[9]
    assert n["state"] == "closed" and "assignees" not in n and n["prio"] is None and n["life"] == "none", n


def test_open_outside_issue_without_an_assignees_payload_stays_unknown(tmp_path):
    """control: write [] when the payload has no list -> unknown reads as unassigned."""
    it = _open_outside()
    del it["assignees"]
    n = _by_num(dc.collect(tmp_path, CONFIG, Fake([_issue(1, ["sdlc:goal"], "Blocked by: #9"), it]), NOW))[9]
    assert "assignees" not in n


def test_the_call_count_is_unchanged_by_keeping_the_payload(tmp_path):
    """The same world with the outside issue open (new fields) and closed (none) makes the same calls."""
    def calls(state):
        it = _open_outside()
        it["state"] = state
        return dc.collect(tmp_path, CONFIG, Fake([_issue(1, ["sdlc:goal"], "Blocked by: #9"), it]), NOW)["calls"]
    assert calls("open") == calls("closed")


# --- goal facts for the local graph (#2491) ------------------------------------------------------------

#: Built by concatenation so the commit gate does not refuse this file.
PLANTED = "ghp_" + "a1B2" * 9


def _goals_file(sdlc):
    return dc.dag_goals.path(sdlc)


def _titled(number, title, body="", labels=("sdlc:goal",), **extra):
    it = _issue(number, labels, body)
    it["title"] = title
    it.update(extra)
    return it


def test_goal_capture_adds_no_github_call(tmp_path):
    """The five lists, one read per outside number and one pull read per outside PR: the same requests as the
    map alone, while the sidecar still gets the listed and the outside issue.
    control: capture reads an issue with `view_issue` -> an extra request."""
    run = Fake([_issue(1, ["sdlc:goal"], "Blocked by: #9\nBlocked by: #5"), _issue(9), _issue(5, pr=True)],
               prs={5: {"state": "open", "merged": False}})
    assert dc.refresh(tmp_path, CONFIG, run, NOW)["status"] == "saved"
    prefix = "repos/%s/" % REPO
    assert [c[1] for c in run.calls] == [prefix + "issues"] * 5 + [
        prefix + "issues/9", prefix + "issues/5", prefix + "pulls/5"]
    goals = dc.dag_goals.load(tmp_path)["goals"]
    assert sorted(goals) == [1, 9]                   # the pull request is not a goal
    assert goals[9]["title"] == "fixture issue 9"


def test_goal_sidecar_holds_scrubbed_title_and_no_body(tmp_path):
    """Titles are cleaned, scrubbed and only then cut; no body or comment is stored.
    controls (each alone): no scrub; cut before scrub; keep control characters; store `body`."""
    title = "Ship\x1b[31m the\u202e thing\x00 " + PLANTED
    long = "x" * 181 + " " + PLANTED                   # the cut at 200 falls inside the token
    run = Fake([_titled(1, title, "BODY-SENTINEL " + PLANTED, comments="COMMENT-SENTINEL"),
                _titled(2, long), _titled(3, 7), _titled(4, " \x07 ")])
    assert dc.refresh(tmp_path, CONFIG, run, NOW)["status"] == "saved"
    assert _goals_file(tmp_path).is_file()
    text = _goals_file(tmp_path).read_text(encoding="utf-8")
    assert "ghp_" not in text and "SENTINEL" not in text
    goals = dc.dag_goals.load(tmp_path)["goals"]
    assert goals[1]["title"] == "Ship [31m the thing [REDACTED:gh-token]"
    assert len(goals[2]["title"]) <= 200 and goals[2]["title"].startswith("x" * 181 + " [REDACTED")
    assert goals[3]["title"] is None and goals[4]["title"] is None
    stored = json.loads(text)
    assert set(stored) == {"schema", "repo", "read_at", "goals"}
    for entry in stored["goals"].values():
        assert set(entry) == {"title", "epic", "feature", "url", "updated_at", "read_at"}
    assert goals[1]["url"] == "https://github.com/%s/issues/1" % REPO
    assert goals[1]["updated_at"] == "2026-10-01T00:00:00Z"


def test_failed_refresh_leaves_goal_sidecar_byte_identical(tmp_path, monkeypatch):
    """A failed list, a failed map save and mode off write no goal facts.
    control: write before, or without, the `ok` check -> the bytes change."""
    assert dc.refresh(tmp_path, CONFIG, Fake([_titled(1, "first")]), NOW)["status"] == "saved"
    assert _goals_file(tmp_path).is_file()
    good = _goals_file(tmp_path).read_bytes()
    later = Fake([_titled(1, "second")])

    def boom(args):
        raise RuntimeError("network down")
    assert dc.refresh(tmp_path, CONFIG, Fake([_titled(1, "second")], fail=boom), NOW + 10)["status"] == "kept"
    assert _goals_file(tmp_path).read_bytes() == good
    monkeypatch.setattr(dc.dag_store, "save", lambda *a, **k: (False, "no"))
    assert dc.refresh(tmp_path, CONFIG, later, NOW + 20)["status"] == "kept"
    assert _goals_file(tmp_path).read_bytes() == good
    monkeypatch.undo()
    off = {"discovery": {"github": {"repo": REPO}, "dag": {"mode": "off"}}}
    assert dc.refresh(tmp_path / "off", off, later, NOW)["status"] == "off"
    assert not (tmp_path / "off").exists()


def test_goal_sidecar_merges_bounds_and_drops_other_repo(tmp_path, monkeypatch):
    """A goal no longer listed keeps its last facts, the oldest reading is dropped first at the cap, and
    another repository's file is not merged.
    controls (each alone): replace instead of merge; no cap; no repo check."""
    dg = dc.dag_goals
    old, new = "2026-01-01T00:00:00Z", "2026-02-01T00:00:00Z"

    def entries(stamp, *numbers, repo=REPO):
        return {n: dg.entry(_titled(n, "t%d" % n), repo, stamp) for n in numbers}
    dg.save(tmp_path, REPO, entries(old, 1, 2), old)
    dg.save(tmp_path, REPO, entries(new, 3), new)
    got = dg.load(tmp_path)
    assert sorted(got["goals"]) == [1, 2, 3] and got["read_at"] == new and got["repo"] == REPO
    monkeypatch.setattr(dg, "MAX_ENTRIES", 2)
    dg.save(tmp_path, REPO, entries(new, 4), new)
    assert sorted(dg.load(tmp_path)["goals"]) == [3, 4]      # 1 and 2 were read longest ago
    dg.save(tmp_path, REPO, entries(new, 5), new)
    assert sorted(dg.load(tmp_path)["goals"]) == [4, 5]      # same stamp: the lowest number goes
    dg.save(tmp_path, "other/repo", entries(new, 6, repo="other/repo"), new)
    assert sorted(dg.load(tmp_path)["goals"]) == [6]


def test_goal_sidecar_write_failure_keeps_the_map(tmp_path, monkeypatch, capsys):
    """The map is published even when the goal facts are not, and the failure is named.
    controls (each alone): no `try` around the save; no stderr line; `rebuild` ignores `goals_error`."""
    def refuse(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(dc.dag_goals, "save", refuse)
    run = _world()
    rep = dc.refresh(tmp_path, CONFIG, run, NOW)
    assert rep["status"] == "saved" and rep.get("goals_error") == "OSError" and "goals" not in rep
    assert ds.load(tmp_path, CONFIG)[1] == "ok" and not _goals_file(tmp_path).exists()
    assert capsys.readouterr().err == "dag: goal facts not saved (OSError); graph goals will age\n"
    assert len(run.calls) == len(_after_plain_collect(tmp_path))

    (tmp_path / "config.json").write_text(json.dumps(CONFIG))
    dcm = dag_cli._load("dag_collect")
    monkeypatch.setattr(dag_cli, "_load", lambda name: dcm if name == "dag_collect" else _mod(name))
    monkeypatch.setattr(dcm.dag_goals, "save", refuse)
    real = dcm.refresh
    monkeypatch.setattr(dcm, "refresh", lambda sdlc, **kw: real(sdlc, CONFIG, _world(), NOW))
    assert dag_cli.main(["rebuild", "--sdlc", str(tmp_path)]) == 0
    assert "goals not saved (OSError)" in capsys.readouterr().out


def _after_plain_collect(tmp_path):
    run = _world()
    dc.collect(tmp_path, CONFIG, run, NOW)
    return run.calls


def test_goal_epic_and_feature_are_read_from_body(tmp_path):
    """controls (each alone): no `_visible`; two epics pick one; no `except` around `features.read`; no
    scrub check on the slug; a pull request is captured."""
    run = Fake([
        _issue(1, ["sdlc:goal"], "Part of epic #40.\nFeature: graph\n\nPart of epic #40.\nBlocked by: #8"),
        _issue(2, ["sdlc:goal"], "```\nPart of epic #41.\n```\n"),
        _issue(9, ["sdlc:goal"], "<!--\nPart of epic #42.\n-->\n"),
        _issue(3, ["sdlc:goal"], "Part of epic #40.\nPart of epic #41."),
        _issue(4, ["sdlc:goal"], "Part of epic #43.\nFeature: a\nFeature: b"),
        _issue(5, ["sdlc:goal", "feature:from-label"]),
        _issue(6, ["sdlc:goal"], "Feature: " + PLANTED),
        _issue(7, ["sdlc:goal"], "Feature: " + "y" * 101),
        _issue(8, ["sdlc:goal"], pr=True),
    ], prs={8: {"state": "open", "merged": False}})
    assert dc.refresh(tmp_path, CONFIG, run, NOW)["status"] == "saved"
    goals = dc.dag_goals.load(tmp_path)["goals"]
    assert sorted(goals) == [1, 2, 3, 4, 5, 6, 7, 9]         # 8 is a pull request
    assert {n: (g["epic"], g["feature"]) for n, g in goals.items()} == {
        1: (40, "graph"), 2: (None, None), 3: (None, None), 4: (43, None), 5: (None, "from-label"),
        6: (None, None), 7: (None, None), 9: (None, None)}
    assert PLANTED not in _goals_file(tmp_path).read_text(encoding="utf-8")
    # A pull request named only as a blocker is read as an outside node and is still not a goal.
    other = tmp_path / "outside"
    run = Fake([_issue(1, ["sdlc:goal"], "Blocked by: #8"), _issue(8, pr=True)],
               prs={8: {"state": "open", "merged": False}})
    assert dc.refresh(other, CONFIG, run, NOW)["status"] == "saved"
    assert sorted(dc.dag_goals.load(other)["goals"]) == [1]


def test_goal_title_format_characters_cannot_split_a_secret(tmp_path):
    """control: format characters become spaces (or are kept) before the scrub."""
    split = PLANTED[:12] + "\u200b" + PLANTED[12:]
    assert dc.dag_goals.clean_title("a " + split + " b") == "a [REDACTED:gh-token] b"


def test_goal_sidecar_load_rejects_bad_repo_urls_and_stamps(tmp_path):
    """controls (each alone): no `?` or `#` rejection; no repo pattern; no `_ts` on the file's `read_at`; no
    `_ts` on `updated_at`; no calendar check in `_ts`."""
    dg = dc.dag_goals
    good = "2026-12-01T00:00:00Z"

    def loaded(entry=None, **top):
        doc = {"schema": dg.SCHEMA, "repo": REPO, "read_at": good, "goals": {"1": entry or {}}, **top}
        dg.path(tmp_path).parent.mkdir(exist_ok=True)
        dg.path(tmp_path).write_text(json.dumps(doc), encoding="utf-8")
        return dg.load(tmp_path)
    url = "https://github.com/o/r/issues/1"
    assert loaded({"url": url})["goals"][1]["url"] == url and loaded()["repo"] == REPO
    for bad in (url + "?q=1", url + "#frag"):
        assert loaded({"url": bad})["goals"][1]["url"] is None, bad
    assert loaded(repo="not a repository " + PLANTED)["repo"] is None
    for stamp in ("yesterday", "2026-13-45T99:00:00Z"):
        assert loaded(read_at=stamp) is None, stamp
        assert loaded({"updated_at": stamp})["goals"][1]["updated_at"] is None, stamp
        assert dg.entry(_titled(1, "t", updated_at=stamp), REPO, good)["updated_at"] is None, stamp
