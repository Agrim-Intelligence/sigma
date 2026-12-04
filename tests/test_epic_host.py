"""#2274: the real host, judge, tick and CLI of the epic sweep, over a fake `gh` runner. No network."""
import importlib.util
import json
import pathlib
import subprocess
import time

import pytest

SCRIPTS = pathlib.Path(__file__).resolve().parent.parent / "skills" / "sigma-loop" / "scripts"


def _mod(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / (name + ".py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


REPO = "o/r"
URL = "https://api.github.com/repos/o/r"


def _issue(n, state="closed", reason="completed", labels=(), body="", parent=None, repo=URL):
    d = {"number": n, "id": 1000 + n, "title": "t%d" % n, "body": body, "state": state, "state_reason": reason,
         "labels": [{"name": x} for x in labels], "repository_url": repo, "user": {"login": "bot"}}
    if parent:
        d["parent_issue_url"] = "%s/issues/%d" % (URL, parent)
    return d


class Gh:
    """A fake of the `gh` runner: argv without "gh" -> stdout; every write is kept."""

    def __init__(self, issues, subs=None, comments=None, fail=()):
        self.issues = {i["number"]: i for i in issues}
        self.subs, self.comments, self.fail = subs or {}, comments or {}, fail
        self.calls, self.writes = [], []

    def _err(self, status):
        err = RuntimeError("gh failed")
        err.hint = "gh: boom (HTTP %d)" % status
        raise err

    def __call__(self, args):
        self.calls.append(list(args))
        ep = args[1].split("?")[0]
        if ep == "user":
            return "bot\n"
        method = args[args.index("--method") + 1] if "--method" in args else "GET"
        for frag, status in self.fail:
            if ep.endswith(frag):
                self._err(status)
        if method != "GET":
            self.writes.append((method, ep, [a for a in args[2:] if "=" in a]))
            if method == "PATCH" and "state=closed" in args:
                self.issues[int(ep.rsplit("/", 1)[1])].update(state="closed", state_reason="completed")
            return "{}"
        if "/issues" not in ep:
            return json.dumps({"full_name": REPO})
        tail = ep.split("/issues", 1)[1].strip("/")
        if not tail:
            return json.dumps([i for i in self.issues.values()
                               if any(x["name"] == "epic" for x in i["labels"]) and i["state"] == "open"])
        parts = tail.split("/")
        n = int(parts[0])
        if parts[1:] == ["sub_issues"]:
            return json.dumps([self.issues[c] for c in self.subs.get(n, [])])
        if parts[1:] == ["comments"]:
            return json.dumps([b if isinstance(b, dict) else {"body": b, "user": {"login": "bot"}}
                               for b in self.comments.get(n, [])])
        if parts[1:] == ["parent"] or n not in self.issues:
            self._err(404)
        return json.dumps(self.issues[n])


class Source:
    def __init__(self, gh):
        self._run, self.repo, self.created = gh, REPO, []

    def create_dependency(self, title, body, assignee, labels=(), goal_label=True):
        self.created.append((title, body))
        return str(500 + len(self.created))


def _setup(tmp_path, gh, cfg=None, epics=None):
    d = tmp_path / ".sdlc"
    (d / "state").mkdir(parents=True)
    config = {"discovery": {"source": "github", "github": {"repo": REPO}},
              "ledger": {"enabled": True, "actor": "bot"},
              "epics": epics or {"auto_close": "close"}, **(cfg or {})}
    (d / "config.json").write_text(json.dumps(config))
    return d, config, Source(gh)


def _board(body="Done when: shipped.", extra=(), **kw):
    return Gh([_issue(1, "open", None, ["epic"], body), _issue(10), *extra], {1: [10]}, **kw)


def _met(brief, nonce):
    return 'EPIC-VERDICT %s {"met": true, "gaps": []}' % nonce


def _unmet(brief, nonce):
    return 'EPIC-VERDICT %s {"met": false, "gaps": [{"ref": 10, "item": "ship it"}]}' % nonce


def _run(tmp_path, gh, review=_met, apply=True, **kw):
    eh, es = _mod("epic_host"), _mod("epic_sweep")
    d, config, source = _setup(tmp_path, gh, **kw)
    host = eh.GitHubHost(d, config, source, review=review, apply=apply)
    return es.sweep(host, config, apply=apply), host, source, d


def test_met_epic_closes_comments_and_records_in_the_real_ledger(tmp_path):
    gh = _board()
    r, _, _, d = _run(tmp_path, gh)
    assert r["closed"] == [1]
    assert [(m, e) for m, e, _ in gh.writes] == [("PATCH", "repos/o/r/issues/1"),
                                                 ("POST", "repos/o/r/issues/1/comments")]
    assert "state_reason=completed" in gh.writes[0][2]
    rows = [json.loads(x) for p in (d / "ledger").rglob("*.jsonl") for x in p.read_text().splitlines()]
    assert [x["goal"] for x in rows] == ["1"] and "closed" in rows[0]["why"]


def test_dry_run_writes_nothing_at_all(tmp_path):
    gh = _board()
    r, _, source, d = _run(tmp_path, gh, apply=False)
    assert r["would_close"] == [1] and gh.writes == [] and source.created == []
    assert list((d / "state").iterdir()) == [] and not (d / "ledger").exists()


@pytest.mark.parametrize("frag", ["issues/1/sub_issues", "issues/1/comments", "issues/50"])
def test_any_read_error_means_no_close_and_no_filing(tmp_path, frag):
    gh = _board("Tracks: #50", [_issue(50, "open", None)], fail=((frag, 500),))
    r, _, source, _ = _run(tmp_path, gh)
    assert gh.writes == [] and source.created == [] and list(r["errors"]) == [1]


def test_a_missing_reference_is_a_gap_and_nothing_is_filed(tmp_path):
    gh = _board("Tracks: #77 #50", [_issue(50, "open", None)])
    r, _, source, _ = _run(tmp_path, gh)
    assert r["closed"] == [] and source.created == []
    assert [e for _, e, _ in gh.writes] == ["repos/o/r/issues/1/comments"]


def test_a_sub_issue_in_another_repository_fails_closed(tmp_path):
    gh = Gh([_issue(1, "open", None, ["epic"]), _issue(10, repo="https://api.github.com/repos/x/y")], {1: [10]})
    r, _, _, _ = _run(tmp_path, gh)
    assert gh.writes == [] and list(r["errors"]) == [1]


def test_moved_goal_names_its_parent_and_url_refs_of_this_repo_count(tmp_path):
    gh = _board("Goals: https://github.com/o/r/issues/50 https://github.com/x/y/issues/51",
                [_issue(50, "open", None, parent=99)])
    r, _, source, _ = _run(tmp_path, gh)
    assert source.created == [] and "#99" in gh.writes[0][2][0] and "#51" not in gh.writes[0][2][0]


def test_followup_is_filed_through_handoff_and_parented_to_the_epic(tmp_path):
    gh = _board(extra=[_issue(501, "open", None)])
    _, _, source, _ = _run(tmp_path, gh, review=_unmet)
    assert len(source.created) == 1 and "sigma:epic-followup epic=1 key=judge:10" in source.created[0][1]
    link = [w for w in gh.writes if w[1].endswith("issues/1/sub_issues")]
    assert link == [("POST", "repos/o/r/issues/1/sub_issues", ["sub_issue_id=1501"])]


def _sweep_again(eh, es, d, config, source, review=_unmet):
    return es.sweep(eh.GitHubHost(d, config, source, review=review, apply=True), config, apply=True)


def test_a_failed_comment_after_a_filed_followup_does_not_duplicate_it(tmp_path):
    gh = _board(extra=[_issue(501, "open", None)])
    eh, es = _mod("epic_host"), _mod("epic_sweep")
    d, config, source = _setup(tmp_path, gh)
    gh.fail = (("issues/1/comments", 500),)
    real_call = gh.__class__.__call__

    def only_posts_fail(args):
        if "POST" in args and args[1].endswith("issues/1/comments"):
            gh._err(500)
        saved, gh.fail = gh.fail, ()
        try:
            return real_call(gh, args)
        finally:
            gh.fail = saved
    source._run = only_posts_fail
    assert list(_sweep_again(eh, es, d, config, source)["errors"]) == [1]
    source._run = gh
    gh.fail = ()
    r = _sweep_again(eh, es, d, config, source)
    assert len(source.created) == 1 and r["followups"] == [] and r["flagged"] == [1]


def test_a_failed_parent_link_is_retried_without_a_second_issue(tmp_path):
    gh = _board(extra=[_issue(501, "open", None)], fail=(("issues/501", 500),))
    eh, es = _mod("epic_host"), _mod("epic_sweep")
    d, config, source = _setup(tmp_path, gh)
    _sweep_again(eh, es, d, config, source)
    assert not [w for w in gh.writes if w[1].endswith("sub_issues")]
    gh.fail = ()
    _sweep_again(eh, es, d, config, source)
    assert len(source.created) == 1
    assert len([w for w in gh.writes if w[1].endswith("sub_issues")]) == 1


def test_a_child_carrying_the_followup_marker_is_never_refiled(tmp_path):
    marker = "<!-- sigma:epic-followup epic=1 key=judge:10 -->"
    gh = Gh([_issue(1, "open", None, ["epic"]), _issue(10), _issue(11, body=marker)], {1: [10, 11]})
    r, _, source, _ = _run(tmp_path, gh, review=_unmet)
    assert source.created == [] and r["flagged"] == [1]


def test_unreadable_followup_state_files_nothing(tmp_path):
    eh, es = _mod("epic_host"), _mod("epic_sweep")
    gh = _board()
    d, config, source = _setup(tmp_path, gh)
    (d / "state" / "epic-sweep.json").write_text("{broken")
    _sweep_again(eh, es, d, config, source)
    assert source.created == []


@pytest.mark.parametrize("out", [
    lambda b, n: 'EPIC-VERDICT wrong {"met": true, "gaps": []}',
    lambda b, n: 'EPIC-VERDICT %s {"met": "yes", "gaps": []}' % n,
    lambda b, n: 'EPIC-VERDICT %s {"met": true, "gaps": ["x"]}' % n,
    lambda b, n: 'EPIC-VERDICT %s {"met": true, "gaps": []}\nEPIC-VERDICT %s {"met": false, "gaps": []}' % (n, n),
    lambda b, n: "looks done to me",
    lambda b, n: None,
])
def test_an_unusable_reviewer_answer_never_closes(tmp_path, out):
    gh = _board()
    r, _, _, _ = _run(tmp_path, gh, review=out)
    assert gh.writes == [] and r["skipped"] == {1: "no_judge"}


@pytest.mark.parametrize("review", [{"independent": False, "host": "command", "command": "true"}, {"host": "auto"}])
def test_the_default_judge_honours_review_independent_false_and_the_subagent_route(tmp_path, monkeypatch, review):
    monkeypatch.setenv("CLAUDECODE", "1")
    eh, es = _mod("epic_host"), _mod("epic_sweep")
    gh = _board()
    d, config, source = _setup(tmp_path, gh, cfg={"review": review})
    host = eh.GitHubHost(d, config, source, apply=True)
    monkeypatch.setattr(host, "_run_reviewer", lambda *a: pytest.fail("a reviewer was spawned"))
    r = es.sweep(host, config, apply=True)
    assert gh.writes == [] and r["skipped"] == {1: "no_judge"}


def test_the_default_judge_runs_the_configured_reviewer_command(tmp_path, monkeypatch):
    script = tmp_path / "rev.py"
    script.write_text("import re,sys\nn=re.search(r'nonce: (\\w+)', sys.stdin.read()).group(1)\n"
                      "print('EPIC-VERDICT %s {\"met\": true, \"gaps\": []}' % n)\n")
    eh = _mod("epic_host")
    d, config, source = _setup(tmp_path, _board(), cfg={"review": {"host": "command",
                                                               "command": "python3 %s" % script}})
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    key = eh._load("shell_policy")._KEY
    subprocess.run(["git", "-C", str(tmp_path), "config", "--local", key, "true"], check=True)
    host = eh.GitHubHost(d, config, source, apply=True)
    got = host.judge({"epic": 1, "body": "b", "children": [], "references": {}})
    assert got == {"met": True, "gaps": []}


def test_a_verdict_file_answers_only_the_packet_it_was_written_for(tmp_path):
    eh = _mod("epic_host")
    d, config, source = _setup(tmp_path, _board())
    packet = {"epic": 1, "body": "b", "children": [], "references": {}}
    answer = 'EPIC-VERDICT %s {"met": true, "gaps": []}' % eh.nonce_of(packet)
    host = eh.GitHubHost(d, config, source, verdicts=[answer], apply=False, spawn=False)
    assert host.judge(packet) == {"met": True, "gaps": []}
    assert host.judge({**packet, "body": "changed"}) is None


def _tick(eh, d, config, source, now=1000.0, **kw):
    return eh.tick(d, config, source, now=now, **kw)


def _two(**kw):
    return Gh([_issue(1, "open", None, ["epic"], "Tracks: #50"), _issue(2, "open", None, ["epic"], "Tracks: #50"),
               _issue(10), _issue(20), _issue(50, "open", None)], {1: [10], 2: [20]}, **kw)


def test_the_tick_never_starts_a_reviewer_and_never_files(tmp_path, monkeypatch):
    eh = _mod("epic_host")
    gh = _two()
    d, config, source = _setup(tmp_path, gh, cfg={"review": {"host": "command", "command": "true"}})
    monkeypatch.setattr(eh.GitHubHost, "_run_reviewer", lambda *a: pytest.fail("a reviewer ran on the pick path"))
    r = _tick(eh, d, config, source)
    assert r["flagged"] == [1, 2] and r["closed"] == [] and source.created == []


def test_the_tick_uses_an_answer_an_applied_cli_run_cached(tmp_path, capsys):
    eh, es = _mod("epic_host"), _mod("epic_sweep")
    gh = _board()
    d, config, source = _setup(tmp_path, gh)
    host = eh.GitHubHost(d, config, source, review=_met, apply=True)
    host.close = lambda *a: (_ for _ in ()).throw(RuntimeError("down"))
    es.sweep(host, config, apply=True)
    r = _tick(eh, d, config, source)
    assert r["closed"] == [1]
    assert capsys.readouterr().err.strip() == "epic sweep (close): 1 closed, 0 flagged, 0 skipped"
    assert _tick(eh, d, config, source, now=1001.0) is None                      # done: quiet for the interval


def test_a_tick_over_budget_stops_and_resumes_instead_of_counting_as_done(tmp_path):
    eh = _mod("epic_host")
    gh = _two()
    d, config, source = _setup(tmp_path, gh, epics={"auto_close": "flag"})
    ticks = {"t": 0.0}

    def run(args):
        out = gh(args)
        if "POST" in args:                        # epic 1's comment lands and the budget is gone
            ticks["t"] = eh.BUDGET_S
        return out
    source._run = run
    r = _tick(eh, d, config, source, clock=lambda: ticks["t"])
    assert r["flagged"] == [1] and r["incomplete"] is True and r["errors"] == {}
    state = json.loads((d / eh.STATE_REL).read_text())
    assert "last_run" not in state and state["done"] == [1]
    assert _tick(eh, d, config, source, now=1001.0) is None                      # short retry pause
    gh.calls.clear()
    source._run = gh
    r = _tick(eh, d, config, source, now=1000.0 + eh.RETRY_S)
    assert r["flagged"] == [2] and not r["incomplete"]
    assert not [c for c in gh.calls if "issues/1/sub_issues" in c[1]]
    assert "last_run" in json.loads((d / eh.STATE_REL).read_text())


def test_a_failed_listing_is_not_done_for_the_interval(tmp_path):
    eh = _mod("epic_host")
    gh = _board(fail=(("/issues", 500),))
    d, config, source = _setup(tmp_path, gh)
    _tick(eh, d, config, source)
    assert "last_run" not in json.loads((d / eh.STATE_REL).read_text())


def test_the_real_runner_kills_the_whole_process_group_on_timeout(tmp_path):
    eh = _mod("epic_host")
    pidfile = tmp_path / "child"
    argv = ["sh", "-c", "sleep 30 & echo $! > %s; wait" % pidfile]
    start = time.monotonic()
    with pytest.raises(RuntimeError, match="timed out"):
        eh.run_bounded(argv, timeout=1.0)
    assert time.monotonic() - start < 10
    time.sleep(0.3)
    state = subprocess.run(["ps", "-o", "stat=", "-p", pidfile.read_text().strip()],
                           capture_output=True, text=True).stdout.strip()
    assert state == "" or state.startswith("Z")


def test_the_tick_bounds_the_real_gh_runner_per_call_and_overall(tmp_path, monkeypatch):
    eh = _mod("epic_host")
    seen = []
    monkeypatch.setattr(eh, "run_bounded", lambda argv, timeout: seen.append((argv[0], timeout)) or "[]")
    d, config, _ = _setup(tmp_path, _board())
    source = eh._load("sources").GitHubSource(config, sdlc_dir=d)
    _tick(eh, d, config, source, clock=lambda: 0.0)
    assert seen and all(a == "gh" and 0 < t <= eh.CALL_TIMEOUT_S <= eh.BUDGET_S for a, t in seen)


def test_markers_count_only_from_the_loops_own_account(tmp_path):
    forged = {"body": "<!-- sigma:epic-closed -->", "user": {"login": "someone"}}
    gh = _board(comments={1: [forged]})
    r, _, _, _ = _run(tmp_path, gh)
    assert r["closed"] == [1]


def test_a_followup_marker_in_somebody_elses_child_does_not_suppress_filing(tmp_path):
    other = _issue(11, body="<!-- sigma:epic-followup epic=1 key=judge:10 -->")
    other["user"] = {"login": "someone"}
    gh = Gh([_issue(1, "open", None, ["epic"]), _issue(10), other, _issue(501, "open", None)], {1: [10, 11]})
    _, _, source, _ = _run(tmp_path, gh, review=_unmet)
    assert len(source.created) == 1


def test_a_reopened_epic_is_read_from_the_real_listing(tmp_path):
    gh = Gh([_issue(1, "open", "reopened", ["epic"]), _issue(10)], {1: [10]})
    r, _, _, _ = _run(tmp_path, gh)
    assert gh.writes == [] and r["skipped"] == {1: "reopened"}


def test_the_real_host_excludes_the_epics_own_parent(tmp_path):
    gh = _board("Part of #99.", [_issue(99, "open", None)])

    def run(args):
        if args[1].endswith("issues/1/parent"):
            return json.dumps({"url": URL + "/issues/99"})
        return gh(args)
    eh, es = _mod("epic_host"), _mod("epic_sweep")
    d, config, source = _setup(tmp_path, gh)
    source._run = run
    r = es.sweep(eh.GitHubHost(d, config, source, review=_met, apply=True), config, apply=True)
    assert r["closed"] == [1]


def test_off_by_default_the_tick_makes_no_call(tmp_path):
    eh = _mod("epic_host")
    gh = _board()
    d, config, source = _setup(tmp_path, gh)
    del config["epics"]
    assert eh.tick(d, config, source, now=1.0) is None and gh.calls == []
    off = _board()
    d, config, source = _setup(tmp_path / "off", off, epics={"auto_close": "off"})
    assert eh.tick(d, config, source, now=1.0) is None and off.calls == []


def test_the_loop_tick_runs_for_a_github_source_only_and_fails_open(tmp_path, monkeypatch, capsys):
    loop = _mod("loop")
    seen = []

    class Fake:
        def tick(self, *a, **k):
            seen.append(a)
            raise RuntimeError("boom")
    source = loop.sources.GitHubSource({}, run=lambda a: "[]")
    monkeypatch.setattr(loop, "_load", lambda name: Fake())
    loop._epic_sweep_tick(tmp_path, object(), {})
    assert seen == []
    loop._epic_sweep_tick(tmp_path, source, {})
    assert len(seen) == 1 and "non-fatally" in capsys.readouterr().err


def test_both_pick_paths_call_the_tick():
    text = (SCRIPTS / "loop.py").read_text()
    assert text.count("_epic_sweep_tick(sdlc_dir, source, config)") == 3          # def + next + next-batch


def test_cli_is_a_dry_run_unless_apply(tmp_path, monkeypatch, capsys):
    es = _mod("epic_sweep")
    gh = _board()
    d, _, source = _setup(tmp_path, gh)
    eh = es._load("epic_host")
    monkeypatch.setattr(es, "_load", lambda name: eh)
    monkeypatch.setattr(eh, "make_source", lambda *a: source)
    assert es.main(["sweep", str(d)]) == 0
    assert gh.writes == [] and "DRY RUN" in capsys.readouterr().out
    assert es.main(["brief", str(d), "1"]) == 0
    nonce = capsys.readouterr().out.split("nonce: ")[1].split()[0]
    (tmp_path / "v.txt").write_text(_met("", nonce))
    es.main(["sweep", str(d), "--verdict-file", str(tmp_path / "v.txt")])
    assert gh.writes == [] and "would close: #1" in capsys.readouterr().out
    es.main(["sweep", str(d), "--verdict-file", str(tmp_path / "v.txt"), "--apply"])
    assert [m for m, _, _ in gh.writes] == ["PATCH", "POST"]


def test_a_non_boolean_met_is_no_answer():
    eh = _mod("epic_host")
    assert eh.parse_answer('EPIC-VERDICT n {"met": "yes", "gaps": []}', "n") is None


def test_review_independent_false_also_refuses_a_verdict_file(tmp_path):
    eh = _mod("epic_host")
    d, config, source = _setup(tmp_path, _board(), cfg={"review": {"independent": False}})
    packet = {"epic": 1}
    host = eh.GitHubHost(d, config, source, verdicts=[_met("", eh.nonce_of(packet))])
    assert host.judge(packet) is None


def test_a_dry_run_without_the_judge_flag_starts_no_reviewer(tmp_path):
    eh = _mod("epic_host")
    d, config, source = _setup(tmp_path, _board())
    host = eh.GitHubHost(d, config, source, spawn=False, review=lambda *a: pytest.fail("spawned"))
    assert host.judge({"epic": 1}) is None


def test_an_open_reference_without_a_parent_url_asks_for_its_parent(tmp_path):
    gh = _board("Goals: #50", [_issue(50, "open", None)])

    def run(args):
        if args[1].endswith("issues/50/parent"):
            return json.dumps({"url": URL + "/issues/99"})
        return gh(args)
    eh = _mod("epic_host")
    d, config, source = _setup(tmp_path, gh)
    source._run = run
    assert eh.GitHubHost(d, config, source).read(50)["parent"] == 99


def test_a_truncated_sub_issue_list_raises():
    api = _mod("gh_api")
    full = json.dumps([{"number": i} for i in range(100)])
    with pytest.raises(api.GhApiError):
        api.list_sub_issues(lambda args: full, 1, "o/r", page_cap=2)


def test_the_runner_refuses_every_call_past_the_deadline():
    eh = _mod("epic_host")
    gh = _board()
    run = eh._deadline_run(Source(gh), 5.0, lambda: 5.0)
    with pytest.raises(RuntimeError, match="budget"):
        run(["api", "x"])
    assert gh.calls == []


def test_an_epic_that_failed_is_not_marked_done(tmp_path):
    eh = _mod("epic_host")
    gh = _two(fail=(("issues/2/sub_issues", 500),))
    d, config, source = _setup(tmp_path, gh, epics={"auto_close": "flag"})
    r = _tick(eh, d, config, source)
    state = json.loads((d / eh.STATE_REL).read_text())
    assert r["incomplete"] and state["done"] == [1] and "last_run" not in state


def test_the_real_host_re_reads_the_epic_before_closing(tmp_path):
    gh = _board()

    def review(brief, nonce):
        gh.issues[1].update(state="closed", state_reason="not_planned")
        return _met(brief, nonce)
    r, _, _, _ = _run(tmp_path, gh, review=review)
    assert gh.writes == [] and r["skipped"] == {1: "changed"}


def test_the_real_host_counts_its_own_filed_follow_up_as_no_change(tmp_path):
    gh = _board(extra=[_issue(501, "open", None)])

    def run(args):
        out = gh(args)
        if "POST" in args and args[1].endswith("issues/1/sub_issues"):
            gh.subs[1] = [10, 501]
        return out
    eh, es = _mod("epic_host"), _mod("epic_sweep")
    d, config, source = _setup(tmp_path, gh)
    source._run = run
    r = es.sweep(eh.GitHubHost(d, config, source, review=_unmet, apply=True), config, apply=True)
    assert r["flagged"] == [1] and [e for _, e, _ in gh.writes][-1] == "repos/o/r/issues/1/comments"
