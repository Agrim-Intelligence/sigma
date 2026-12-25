"""#544: the seams -- the pick, `phase_report.py start plan`, `work.py pr`/`merge`, the comment transport,
`allow`, `report`, `baseline` and doctor. GitHub is a fake: nothing here reaches the network."""
import importlib.util
import json
import os
import pathlib
import re
import shutil
import subprocess
import time

import pytest

import test_work as tw

S = pathlib.Path(__file__).resolve().parent.parent / "skills" / "sigma-loop" / "scripts"


def _mod(name):
    spec = importlib.util.spec_from_file_location(name, S / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


fp = _mod("footprint")
sources = _mod("sources")
gh_api = _mod("gh_api")


# ---------------------------------------------------------------- a fake GitHub behind `source._run`

def _stamp(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


class FakeGH:
    def __init__(self):
        self.issues, self.calls, self.clock, self.hooks, self.next_comment = {}, [], time.time() - 3600, [], 5000

    def issue(self, n, labels=("sdlc:goal",), body="", updated=None):
        self.issues[n] = {"number": n, "title": "goal %d" % n, "body": body, "state": "open",
                          "labels": [{"name": x} for x in labels], "comments": [],
                          "updated_at": _stamp(updated if updated is not None else time.time())}
        return self.issues[n]

    def tick(self):
        self.clock += 1
        return self.clock

    def comment(self, n, body, association="OWNER", login="me"):
        self.next_comment += 1
        c = {"id": self.next_comment, "node_id": "IC_node%d" % self.next_comment, "user": {"login": login},
             "body": body, "created_at": _stamp(self.tick()), "author_association": association}
        self.issues[n]["comments"].append(c)
        return c

    def writes(self):
        return [c for c in self.calls
                if ("--method" in c and c[c.index("--method") + 1] in ("POST", "PATCH", "DELETE"))
                or c[:2] in (["issue", "edit"], ["issue", "comment"])]

    def _labels(self, issue):
        return [x["name"] for x in issue["labels"]]

    def _view(self, issue):
        return dict(issue, comments=len(issue["comments"]))

    def __call__(self, args):
        args = [str(a) for a in args]
        self.calls.append(args)
        if args[0] != "api":
            return ""
        path = args[1]
        method = args[args.index("--method") + 1] if "--method" in args else "GET"
        fields = {}
        for i, a in enumerate(args):
            if a == "-f":
                k, _, v = args[i + 1].partition("=")
                fields.setdefault(k, []).append(v)
        m = re.fullmatch(r"repos/[^/]+/[^/]+/issues", path)
        if m and method == "GET":
            want = [x for x in fields.get("labels", [""])[0].split(",") if x]
            rows = [self._view(i) for i in self.issues.values()
                    if i["state"] == fields.get("state", ["open"])[0] and set(want) <= set(self._labels(i))]
            page, per = int(fields.get("page", ["1"])[0]), int(fields.get("per_page", ["100"])[0])
            return json.dumps(sorted(rows, key=lambda r: r["number"])[(page - 1) * per:page * per])
        m = re.fullmatch(r"repos/[^/]+/[^/]+/issues/comments/(\w+)", path)
        if m and method == "PATCH":
            for issue in self.issues.values():
                for c in issue["comments"]:
                    if str(c["id"]) == m.group(1):
                        for hook in self.hooks:
                            hook("PATCH", issue["number"])
                        c["body"] = fields["body"][0]
                        return json.dumps(c)
            raise RuntimeError("HTTP 404: Not Found")
        m = re.fullmatch(r"repos/[^/]+/[^/]+/issues/(\d+)(/comments)?", path)
        if m:
            n = int(m.group(1))
            issue = self.issues[n]
            if m.group(2):
                if method == "POST":
                    for hook in self.hooks:
                        hook("POST", n)
                    return json.dumps(self.comment(n, fields["body"][0]))
                for hook in self.hooks:
                    hook("GET", n)
                return json.dumps(issue["comments"])
            return json.dumps(self._view(issue))
        m = re.fullmatch(r"repos/[^/]+/[^/]+/issues/(\d+)/labels(?:/(.+))?", path)
        if m:
            issue = self.issues[int(m.group(1))]
            if method == "POST":
                for name in fields.get("labels[]", []):
                    if name not in self._labels(issue):
                        issue["labels"].append({"name": name})
            else:
                gone = m.group(2).replace("%3A", ":")
                issue["labels"] = [x for x in issue["labels"] if x["name"] != gone]
            return json.dumps(issue["labels"])
        return "[]" if method == "GET" else "{}"


def _cfg(mode="on", share=None, shared=None, source="github", **extra):
    block = {"mode": mode}
    if share:
        block["share"] = share
    if shared is not None:
        block["shared_files"] = shared
    cfg = {"contention": block, "budget": {"max_iterations": 50},
           "discovery": {"source": source, "dag": {"mode": "off"}, "dependency_gate": {"mode": "off"},
                         "auto_unpark": {"mode": "off"}, "blocker_promotion": {"mode": "off"}}}
    if source == "github":
        cfg["discovery"]["github"] = {"repo": "acme/widget"}
    cfg.update(extra)
    return cfg


def _sdlc(tmp_path, cfg, name="m1"):
    base = tmp_path / name / ".sdlc"
    (base / "state").mkdir(parents=True)
    (base / "research").mkdir()
    (base / "config.json").write_text(json.dumps(cfg))
    (base / "state" / "STATE.md").write_text("iteration: 0\nrun_iteration: 0\nlast_run: none\n")
    return str(base)


def _dossier(d, goal, paths=("src/a.py",), contracts=(), name=None, text=None):
    body = text or ("## Footprint\nblast_radius:\n%scontracts:\n%s"
                    % ("".join("- %s\n" % p for p in paths), "".join("- %s\n" % c for c in contracts)))
    (pathlib.Path(d) / "research" / (name or "%s.md" % goal)).write_text(body)


def _src(cfg, gh, d):
    return sources.GitHubSource(cfg, run=gh, sdlc_dir=d)


def _hold(d, cfg, gh, goal, session=()):
    return fp.pick_hold(d, cfg, _src(cfg, gh, d), str(goal), {}, session)


def _plan_check(d, cfg, gh, goal):
    return fp.start_plan_refusal(d, str(goal), cfg, _src(cfg, gh, d))


def _two(tmp_path, cfg, gh=None, paths=("src/a.py",), other=("src/a.py",)):
    """#1 in progress, #2 pending, both with a dossier in one checkout."""
    gh = gh or FakeGH()
    gh.issue(1, ("sdlc:goal", "sdlc:in-progress"))
    gh.issue(2)
    d = _sdlc(tmp_path, cfg)
    _dossier(d, "1", other)
    _dossier(d, "2", paths)
    return d, gh


def _pick(lp, d, cfg, gh, **kw):
    return lp._next(d, _src(cfg, gh, d), cfg, session_pid=os.getpid(), **kw)


# ---------------------------------------------------------------- the pick

def test_overlap_holds_with_zero_writes(tmp_path, capsys):
    cfg = _cfg()
    d, gh = _two(tmp_path, cfg)
    lp = _mod("loop")
    locked, real = [], lp._try_acquire_claim_lock
    lp._try_acquire_claim_lock = lambda sdlc, goal: locked.append(str(goal)) or real(sdlc, goal)
    assert _pick(lp, d, cfg, gh) == ("DONE", None)
    err = capsys.readouterr().err
    assert "held: shares src/a.py with #1" in err and "unlabelled" not in err
    assert gh.writes() == []
    assert locked == []                                        # held before any claim lock is taken
    assert fp.load_record(d, "2") == {}
    assert "sdlc:in-progress" not in gh._labels(gh.issues[2])


def test_claimed_after_rival_finishes(tmp_path):
    cfg = _cfg()
    d, gh = _two(tmp_path, cfg)
    lp = _mod("loop")
    assert _pick(lp, d, cfg, gh)[0] == "DONE"
    gh.issues[1]["state"] = "closed"
    assert _pick(lp, d, cfg, gh) == ("goal", "2")


def test_candidate_without_list_is_claimed(tmp_path):
    cfg = _cfg()
    d, gh = _two(tmp_path, cfg)
    (pathlib.Path(d) / "research" / "2.md").write_text("# no footprint\n")
    assert _pick(_mod("loop"), d, cfg, gh) == ("goal", "2")


def test_rival_without_list_never_holds(tmp_path):
    cfg = _cfg()
    d, gh = _two(tmp_path, cfg)
    (pathlib.Path(d) / "research" / "1.md").write_text("# no footprint\n")
    fp.save_record(d, "1", {"cleared": True, "accepted": 1, "diff": ["src/a.py"]})
    assert _hold(d, cfg, gh, 2) is None


def test_slugged_dossier_holds(tmp_path):
    cfg = _cfg()
    d, gh = _two(tmp_path, cfg)
    os.rename(pathlib.Path(d) / "research" / "2.md", pathlib.Path(d) / "research" / "2-some-slug.md")
    assert _hold(d, cfg, gh, 2)[:2] == ("1", "src/a.py")


def test_shadow_claims_and_logs(tmp_path):
    cfg = _cfg("shadow")
    d, gh = _two(tmp_path, cfg)
    assert _pick(_mod("loop"), d, cfg, gh) == ("goal", "2")
    st = fp.shadow_stats(d)
    assert st is not None
    assert st["checked"] == 1 and st["would"][0]["others"] == ["1"] and st["would"][0]["items"] == ["src/a.py"]


def test_off_does_nothing(tmp_path):
    cfg = _cfg("off", share="comment")
    d, gh = _two(tmp_path, cfg)
    for n in (1, 2):
        gh.comment(n, fp._render({"blast_radius": ["src/a.py"], "contracts": [], "diff": [], "cleared": True}))
    before = [c["body"] for c in gh.issues[2]["comments"]]
    assert _pick(_mod("loop"), d, cfg, gh) == ("goal", "2")
    assert _hold(d, cfg, gh, 2) is None
    fp.on_claim(d, cfg, _src(cfg, gh, d), "2")
    assert _plan_check(d, cfg, gh, 2) is None
    wr = {"worktree": ".", "remote": "origin", "base": "main", "pr": "9"}
    assert fp.recheck(d, cfg, "2", "merge", wr, lambda cwd, argv: "", _src(cfg, gh, d)) is None
    assert not (pathlib.Path(d) / "state" / "footprints").exists()
    assert not (pathlib.Path(d) / "state" / "contention-shadow.jsonl").exists()
    assert not any("/comments" in " ".join(c) for c in gh.calls)
    assert [c["body"] for c in gh.issues[2]["comments"]] == before


def test_two_picks_of_one_batch(tmp_path):
    cfg = _cfg(parallel={"goals": {"enabled": True, "max_concurrent": 3}}, work={"enabled": True})
    gh = FakeGH()
    gh.issue(1)
    gh.issue(2)
    d = _sdlc(tmp_path, cfg)
    _dossier(d, "1")
    _dossier(d, "2")
    picks = _mod("loop").next_batch(d, _src(cfg, gh, d), cfg, session_pid=os.getpid())
    assert picks[0] == ("goal", "1") and ("goal", "2") not in picks


def test_session_picks_are_in_flight_without_the_label(tmp_path):
    cfg = _cfg()
    gh = FakeGH()
    gh.issue(1)
    gh.issue(2)
    d = _sdlc(tmp_path, cfg)
    _dossier(d, "1")
    _dossier(d, "2")
    assert _hold(d, cfg, gh, 2) is None
    assert _hold(d, cfg, gh, 2, session=("1",))[0] == "1"


def test_land_ends_on_the_hold(tmp_path, capsys):
    cfg = _cfg()
    d, gh = _two(tmp_path, cfg)
    source = _src(cfg, gh, d)
    source.land_scope = "2"
    source.next_pending = lambda skip=(): None if "2" in skip else "2"
    assert _mod("loop")._next(d, source, cfg, session_pid=os.getpid()) == ("DONE", None)
    assert "--land #2 not taken (not started): held: shares src/a.py with #1" in capsys.readouterr().err
    assert gh.writes() == []


def test_parked_and_blocked_rivals_are_not_in_flight(tmp_path):
    for label in ("sdlc:parked", "sdlc:blocked"):
        cfg = _cfg()
        d, gh = _two(tmp_path / label.split(":")[1], cfg)
        gh.issues[1]["labels"].append({"name": label})
        assert _hold(d, cfg, gh, 2) is None


def test_a_goal_never_holds_itself(tmp_path):
    cfg = _cfg()
    d, gh = _two(tmp_path, cfg)
    gh.issues[1]["state"] = "closed"
    assert _hold(d, cfg, gh, 2, session=("2",)) is None        # its own session claim is not a rival


def test_a_goal_with_a_pr_is_cleared_and_not_refused_again(tmp_path):
    cfg = _cfg()
    d, gh = _two(tmp_path, cfg)
    tw.work._save(d, "2", {"pr": "9"})
    fp.save_record(d, "1", {"accepted": 1})                    # earlier, still waiting
    assert _plan_check(d, cfg, gh, 2) is None


def test_seven_day_stale_rival_is_ignored(tmp_path, capsys):
    cfg = _cfg()
    d, gh = _two(tmp_path, cfg)
    gh.issues[1]["updated_at"] = _stamp(time.time() - 8 * 86400)
    assert _hold(d, cfg, gh, 2) is None
    assert "ignoring #1" in capsys.readouterr().err
    fp.save_record(d, "1", {"changed": time.time()})          # a changed footprint keeps it
    assert _hold(d, cfg, gh, 2) is not None


def test_awaiting_merge_never_stale(tmp_path):
    cfg = _cfg()
    d, gh = _two(tmp_path, cfg)
    gh.issues[1]["updated_at"] = _stamp(time.time() - 30 * 86400)
    tw.work._save(d, "1", {"pr": "9", "awaiting_merge": {"pr": "9", "goal": "1"}})
    rival, item, hint = _hold(d, cfg, gh, 2)
    assert rival == "1" and "loop.py reconcile-merges %s" % d in hint


def test_recordless_dead_session_rival_is_not_needed(tmp_path):
    cfg = _cfg()
    d, gh = _two(tmp_path, cfg)
    gh.issues[1]["labels"] = [{"name": "sdlc:goal"}]           # neither labelled, session nor awaiting
    assert _hold(d, cfg, gh, 2) is None


def test_written_blocker_wins(tmp_path, capsys):
    cfg = _cfg()
    d, gh = _two(tmp_path, cfg)
    gh.issues[1]["body"] = "**Blocked by:** #2\n"
    fp.save_record(d, "1", {"cleared": True, "accepted": 1})
    assert _hold(d, cfg, gh, 2) is None
    assert "a person decides" in capsys.readouterr().err


def test_allow_passes_that_pair_only(tmp_path, capsys):
    cfg = _cfg()
    d, gh = _two(tmp_path, cfg)
    gh.issue(3, ("sdlc:goal", "sdlc:in-progress"))
    _dossier(d, "3")
    assert fp.main(["footprint.py", "allow", d, "2", "--with", "#1", "--reason", "checked"]) == 0
    assert _hold(d, cfg, gh, 2)[0] == "3"
    gh.issues[3]["state"] = "closed"
    assert _hold(d, cfg, gh, 2) is None
    assert _plan_check(d, cfg, gh, 2) is None                  # start plan honours it too
    assert fp.load_record(d, "2")["allow"] == {"1": "checked"}
    fp.on_claim(d, cfg, _src(cfg, gh, d), "2")
    assert fp.load_record(d, "2")["allow"] == {"1": "checked"}  # a new claim keeps it


def test_resume_is_not_held_by_a_later_rival(tmp_path):
    cfg = _cfg()
    d, gh = _two(tmp_path, cfg)
    gh.issues[2]["labels"].append({"name": "sdlc:in-progress"})
    fp.save_record(d, "2", {"accepted": 10, "cleared": True})
    fp.save_record(d, "1", {"accepted": 20, "cleared": True})
    assert _hold(d, cfg, gh, 2) is None
    fp.save_record(d, "1", {"accepted": 5, "cleared": True})
    assert _hold(d, cfg, gh, 2)[0] == "1"


def test_a_cleared_resume_is_not_held_by_an_earlier_waiting_rival(tmp_path):
    cfg = _cfg()
    d, gh = _two(tmp_path, cfg)
    gh.issues[2]["labels"].append({"name": "sdlc:in-progress"})
    fp.save_record(d, "2", {"accepted": 10, "cleared": True})
    fp.save_record(d, "1", {"accepted": 5, "cleared": False})
    assert _hold(d, cfg, gh, 2) is None
    fp.save_record(d, "2", {"accepted": 10, "cleared": False})
    assert _hold(d, cfg, gh, 2)[0] == "1"


def test_contended_is_not_unlabelled_backlog(tmp_path, monkeypatch):
    cfg = _cfg()
    d, gh = _two(tmp_path, cfg)
    lp = _mod("loop")
    noted = []
    monkeypatch.setattr(lp, "_note_unlabelled_backlog", lambda source: noted.append(1))
    assert _pick(lp, d, cfg, gh)[0] == "DONE"
    assert noted == []


def test_unreadable_never_stops(tmp_path, capsys):
    cfg = _cfg(share="comment")
    d, gh = _two(tmp_path, cfg)

    def boom(method, n):
        raise RuntimeError("HTTP 500: broken")

    gh.comment(1, "a note")
    gh.hooks.append(boom)
    assert _pick(_mod("loop"), d, cfg, gh) == ("DONE", None)     # the local dossier still holds
    assert "could not read the footprint comment of #1" in capsys.readouterr().err
    broken = _src(cfg, gh, d)
    broken.list_in_flight = lambda: (_ for _ in ()).throw(RuntimeError("list down"))
    assert fp.pick_hold(d, cfg, broken, "2", {}) is None
    assert fp.start_plan_refusal(d, "2", cfg, broken) is None
    assert "could not check 2" in capsys.readouterr().err


def test_broken_state_dir_still_claims(tmp_path):
    cfg = _cfg("shadow")
    d, gh = _two(tmp_path, cfg)
    (pathlib.Path(d) / "state" / "footprints").write_text("not a directory")
    assert _pick(_mod("loop"), d, cfg, gh) == ("goal", "2")


def test_a_new_claim_resets_and_a_resume_does_not(tmp_path):
    cfg = _cfg(source="local-goals")
    d = _sdlc(tmp_path, cfg)
    goals = pathlib.Path(d) / "goals"
    goals.mkdir()
    (goals / "0001-x.md").write_text("---\nstatus: pending\n---\nx\n")
    _dossier(d, "0001-x")
    lp = _mod("loop")
    fp.save_record(d, "0001-x", {"cleared": True, "accepted": 5, "diff": ["z"]})
    kind, goal = lp._next(d, lp.sources.LocalSource(d, cfg), cfg, session_pid=os.getpid())
    assert kind == "goal"
    rec = fp.load_record(d, "0001-x")
    assert "cleared" not in rec and "accepted" not in rec and "diff" not in rec
    fp.save_record(d, "0001-x", {"cleared": True, "accepted": 5})
    shutil.rmtree(pathlib.Path(d) / "state" / "sessions")          # the first session is gone
    assert lp._next(d, lp.sources.LocalSource(d, cfg), cfg, session_pid=os.getpid())[0] == "goal"   # a resume
    assert fp.load_record(d, "0001-x")["cleared"] is True


def test_local_mode_holds(tmp_path):
    cfg = _cfg(source="local-goals")
    d = _sdlc(tmp_path, cfg)
    goals = pathlib.Path(d) / "goals"
    goals.mkdir()
    (goals / "0001-x.md").write_text("---\nstatus: in_progress\n---\nx\n")
    (goals / "0002-y.md").write_text("---\nstatus: pending\n---\ny\n")
    _dossier(d, "0001-x")
    _dossier(d, "0002-y")
    lp = _mod("loop")
    assert lp._next(d, lp.sources.LocalSource(d, cfg), cfg, session_pid=os.getpid(),
                    extra_skip={str(goals / "0001-x.md")}) == ("DONE", None)


def test_old_records_are_pruned_but_not_in_flight_ones(tmp_path):
    cfg = _cfg()
    d, gh = _two(tmp_path, cfg)
    for g in ("1", "77"):
        fp.save_record(d, g, {})
        path = pathlib.Path(d) / "state" / "footprints" / (g + ".json")
        os.utime(path, (1000, 1000))
    _hold(d, cfg, gh, 2)
    assert sorted(p.stem for p in path.parent.glob("*.json")) == ["1"]


# ---------------------------------------------------------------- after research: start plan

def _goal_check_answered(d):
    """#2485: `start plan` also asks goal 2 to compare itself with #1, which shares a file."""
    with open(pathlib.Path(d) / "research" / "2.md", "a") as fh:
        fh.write("\n## Goal check\n- 1: compatible -- different functions\n")

def test_start_plan_refuses(tmp_path, monkeypatch, capsys):
    cfg = _cfg()
    d, gh = _two(tmp_path, cfg)
    _goal_check_answered(d)
    fp.save_record(d, "1", {"cleared": True, "accepted": 1})
    _fake_subprocess(monkeypatch, gh)
    pr = _mod("phase_report")
    rc = pr.main(["phase_report.py", "start", d, "2", "plan", "--model", "off"])
    err = capsys.readouterr().err
    assert rc == 2
    assert "REFUSED: held: shares src/a.py with #1" in err
    assert 'loop.py release %s 2 "shares files with #1" --note' % d in err
    assert "run `--land 2` again after #1 finishes" in err


def test_start_plan_passes_in_shadow_and_clears(tmp_path, monkeypatch):
    cfg = _cfg("shadow")
    d, gh = _two(tmp_path, cfg)
    _goal_check_answered(d)
    fp.save_record(d, "1", {"cleared": True, "accepted": 1})
    _fake_subprocess(monkeypatch, gh)
    assert _mod("phase_report").main(["phase_report.py", "start", d, "2", "plan", "--model", "off"]) == 0
    assert fp.load_record(d, "2")["cleared"] is True
    assert fp.shadow_stats(d)["would"][0]["stage"] == "plan"


def _fake_subprocess(monkeypatch, gh):
    real = subprocess.run

    def run(args, *a, **kw):
        if isinstance(args, (list, tuple)) and pathlib.Path(str(args[0])).name == "gh":
            return subprocess.CompletedProcess(args, 0, gh(list(args)[1:]), "")
        return real(args, *a, **kw)

    monkeypatch.setattr(subprocess, "run", run)


def test_refusal_wording_is_not_a_blocker_phrase(tmp_path):
    scan = _mod("blocker_scan")
    cfg = _cfg()
    d, gh = _two(tmp_path, cfg)
    gh.issues[2]["labels"].append({"name": "sdlc:in-progress"})
    fp.save_record(d, "1", {"cleared": True, "accepted": 1})
    text = _plan_check(d, cfg, gh, 2)
    release = re.search(r'release \S+ 2 "([^"]+)" --note "([^"]+)"', text)
    for said in (text, release.group(1), release.group(2), "%s: %s" % (release.group(2), release.group(1))):
        assert scan.extract_refs(said) == [] and "waiting on" not in said and "blocked by" not in said.lower()


def test_release_note_reaches_the_audit_comment(tmp_path, monkeypatch):
    cfg = _cfg()
    d, gh = _two(tmp_path, cfg)
    gh.issues[2]["labels"].append({"name": "sdlc:in-progress"})
    _fake_subprocess(monkeypatch, gh)
    lp = _mod("loop")
    assert lp.main(["loop.py", "release", d, "2", "shares files with #1", "--note",
                    "Released after research: held for overlapping work"]) == 0
    said = " ".join(c["body"] for c in gh.issues[2]["comments"])
    assert "held for overlapping work" in said and "shares files with #1" in said
    assert "claimed but not started" not in said


def test_cleared_rival_wins(tmp_path):
    cfg = _cfg()
    d, gh = _two(tmp_path, cfg)
    fp.save_record(d, "2", {"accepted": 1})
    fp.save_record(d, "1", {"accepted": 900, "cleared": True})
    assert "with #1" in _plan_check(d, cfg, gh, 2)


def test_earlier_uncleared_rival_wins(tmp_path):
    cfg = _cfg()
    d, gh = _two(tmp_path, cfg)
    fp.save_record(d, "2", {"accepted": 900})
    fp.save_record(d, "1", {"accepted": 1})
    assert "with #1" in _plan_check(d, cfg, gh, 2)


def test_recordless_rival_does_not_refuse(tmp_path):
    cfg = _cfg()
    d, gh = _two(tmp_path, cfg)
    assert _plan_check(d, cfg, gh, 2) is None


def test_a_cleared_goal_is_not_refused_again(tmp_path):
    cfg = _cfg()
    d, gh = _two(tmp_path, cfg)
    assert _plan_check(d, cfg, gh, 2) is None                    # cleared now
    fp.save_record(d, "1", {"accepted": 1})                      # an earlier rival, still waiting
    assert _plan_check(d, cfg, gh, 2) is None
    fp.save_record(d, "1", {"accepted": 1, "cleared": True})     # earlier AND cleared does hold
    assert "with #1" in _plan_check(d, cfg, gh, 2)


def test_cleared_never_downgraded(tmp_path):
    cfg = _cfg(share="comment")
    d, gh = _two(tmp_path, cfg)
    assert _plan_check(d, cfg, gh, 2) is None
    seen = []
    gh.comment(1, "a note")
    gh.hooks.append(lambda method, n: method == "GET" and n == 1 and seen.append(_block(gh, 2)["cleared"]))
    assert _plan_check(d, cfg, gh, 2) is None
    assert seen and all(seen)
    assert fp.load_record(d, "2")["cleared"] is True


def test_shared_contract_asks_for_research_again(tmp_path):
    cfg = _cfg()
    d, gh = _two(tmp_path, cfg)
    _dossier(d, "1", ["x.py"], ["cli:x"])
    _dossier(d, "2", ["y.py"], ["cli:x"])
    fp.save_record(d, "1", {"accepted": 1, "cleared": True})
    text = _plan_check(d, cfg, gh, 2)
    assert "shares cli:x with #1" in text and "redo research" in text


# ---------------------------------------------------------------- sharing

def _block(gh, n):
    body = next(c["body"] for c in gh.issues[n]["comments"] if "sigma:footprint" in c["body"])
    return json.loads(re.search(r"```json\n(.*?)\n```", body, re.S).group(1))


def _machines(tmp_path, cfg):
    """Two checkouts, one GitHub: each has only its own goal's dossier."""
    gh = FakeGH()
    gh.issue(1, ("sdlc:goal", "sdlc:in-progress"))
    gh.issue(2, ("sdlc:goal", "sdlc:in-progress"))
    a, b = _sdlc(tmp_path, cfg, "a"), _sdlc(tmp_path, cfg, "b")
    _dossier(a, "1")
    _dossier(b, "2")
    return gh, a, b


def test_share_none_sends_and_reads_nothing(tmp_path):
    cfg = _cfg()
    gh, a, b = _machines(tmp_path, cfg)
    for n in (1, 2):
        gh.comment(n, "a note")                                  # so a comment read would be a request
    _dossier(b, "1")
    assert _plan_check(a, cfg, gh, 1) is None
    assert _plan_check(b, cfg, gh, 2) is None
    assert gh.writes() == [] and not any("/comments" in " ".join(c) for c in gh.calls)


def test_comment_posts_once_then_edits(tmp_path):
    cfg = _cfg(share="comment")
    gh, a, b = _machines(tmp_path, cfg)
    assert _plan_check(a, cfg, gh, 1) is None
    assert len(gh.issues[1]["comments"]) == 1
    assert _block(gh, 1) == {"accepted": fp.load_record(a, "1")["accepted"], "blast_radius": ["src/a.py"],
                             "cleared": True, "contracts": [], "diff": []}
    assert _plan_check(a, cfg, gh, 1) is None
    assert len(gh.issues[1]["comments"]) == 1
    assert "with #1" in _plan_check(b, cfg, gh, 2)          # the other machine sees it


def test_comment_edit_uses_numeric_id(tmp_path):
    cfg = _cfg(share="comment")
    gh, a, _ = _machines(tmp_path, cfg)
    _plan_check(a, cfg, gh, 1)
    os.remove(pathlib.Path(a) / "state" / "footprints" / "1.json")   # another checkout: the id is read
    gh.calls.clear()
    _plan_check(a, cfg, gh, 1)
    edits = [c[1] for c in gh.writes() if "PATCH" in c]
    assert edits and set(edits) == {"repos/acme/widget/issues/comments/%d" % gh.issues[1]["comments"][0]["id"]}
    assert len(gh.issues[1]["comments"]) == 1
    assert gh_api._comment(gh.issues[1]["comments"][0])["databaseId"] == gh.issues[1]["comments"][0]["id"]


def test_gh_fallback_id_comes_from_the_url():
    assert fp._numeric_id({"id": "IC_abc", "url": "https://github.com/a/b/issues/1#issuecomment-77"}) == 77
    assert fp._numeric_id({"id": "IC_abc"}) is None


def test_a_comment_with_no_numeric_id_is_not_duplicated(tmp_path, capsys):
    cfg = _cfg(share="comment")
    gh, a, _ = _machines(tmp_path, cfg)
    gh.comment(1, fp._render({"blast_radius": ["src/a.py"], "contracts": [], "diff": [], "cleared": False}))
    gh.issues[1]["comments"][0]["id"] = None
    assert _plan_check(a, cfg, gh, 1) is None
    assert len(gh.issues[1]["comments"]) == 1 and "not updated" in capsys.readouterr().err


def test_untrusted_footprint_ignored(tmp_path, capsys):
    cfg = _cfg(share="comment")
    gh, a, b = _machines(tmp_path, cfg)
    gh.comment(1, fp._render({"blast_radius": ["src/a.py"], "contracts": [], "diff": [], "cleared": True}),
               association="NONE", login="stranger")
    assert _plan_check(b, cfg, gh, 2) is None
    assert "ignoring a sigma: marker" in capsys.readouterr().err


def test_legacy_spelling_is_read(tmp_path):
    cfg = _cfg(share="comment")
    gh, a, b = _machines(tmp_path, cfg)
    old = fp._render({"blast_radius": ["src/a.py"], "contracts": [], "diff": [], "cleared": True})
    gh.comment(1, old.replace("sigma:footprint", "%s:footprint" % fp.legacy.RETIRED))
    assert "with #1" in _plan_check(b, cfg, gh, 2)


def test_foreign_issue_not_written(tmp_path, monkeypatch):
    cfg = _cfg(share="comment")
    gh, a, _ = _machines(tmp_path, cfg)
    source = _src(cfg, gh, a)
    monkeypatch.setattr(sources.hsg, "blocks_issue_write", lambda *args: True)
    assert source.footprint_comment("1", "body") is False
    assert gh.writes() == []


def test_diff_path_with_space_round_trips(tmp_path):
    cfg = _cfg(share="comment")
    gh, a, _ = _machines(tmp_path, cfg)
    wr = {"worktree": ".", "remote": "origin", "base": "main", "pr": "9"}
    fp.recheck(a, cfg, "1", "pr", wr, lambda cwd, argv: "a dir/x y[1].py\0.sdlc/plans/1.md\0", _src(cfg, gh, a))
    assert _block(gh, 1)["diff"] == ["a dir/x y[1].py"]
    assert fp.read_comment(_src(cfg, gh, a), "1")["diff"] == ["a dir/x y[1].py"]


def test_two_racers_one_waits(tmp_path):
    cfg = _cfg(share="comment")
    gh, a, b = _machines(tmp_path, cfg)
    second = []

    def race(method, n):
        if method == "POST" and n == 1 and not second:
            second.append(None)
            second[0] = _plan_check(b, cfg, gh, 2)

    gh.hooks.append(race)
    first = _plan_check(a, cfg, gh, 1)
    assert [r is None for r in (first, second[0])].count(False) == 1


def test_edit_without_updated_at_is_seen(tmp_path):
    cfg = _cfg(share="comment")
    gh, a, b = _machines(tmp_path, cfg)
    stuck = gh.issues[1]["updated_at"]
    cache = {}
    gh.comment(1, fp._render({"blast_radius": ["other.py"], "contracts": [], "diff": [], "cleared": True}))
    assert fp.pick_hold(b, cfg, _src(cfg, gh, b), "2", cache) is None          # the pick cached it
    gh.issues[1]["comments"][0]["body"] = fp._render(
        {"blast_radius": ["src/a.py"], "contracts": [], "diff": [], "cleared": True})
    assert gh.issues[1]["updated_at"] == stuck
    assert "with #1" in _plan_check(b, cfg, gh, 2)


def test_the_pick_reads_an_unmoved_comment_once(tmp_path):
    cfg = _cfg(share="comment")
    gh, a, b = _machines(tmp_path, cfg)
    gh.comment(1, fp._render({"blast_radius": ["src/a.py"], "contracts": [], "diff": [], "cleared": True}))
    reads = lambda: len([c for c in gh.calls if c[1].endswith("issues/1/comments")])
    assert _hold(b, cfg, gh, 2)[0] == "1"
    assert _hold(b, cfg, gh, 2)[0] == "1"
    assert reads() == 1


def test_a_new_claim_resets_the_comment(tmp_path):
    cfg = _cfg(share="comment")
    gh, a, _ = _machines(tmp_path, cfg)
    _plan_check(a, cfg, gh, 1)
    fp.on_claim(a, cfg, _src(cfg, gh, a), "1")
    block = _block(gh, 1)
    assert block["cleared"] is False and block["accepted"] is None and block["blast_radius"] == ["src/a.py"]
    assert len(gh.issues[1]["comments"]) == 1


# ---------------------------------------------------------------- pr and merge (local goals, fake gh runner)

ON_MERGE = {**tw.GUARDED, "contention": {"mode": "on"}}


def _merge_world(tmp_path, cfg=ON_MERGE, declared=("src/a.py",), rival=("src/a.py",), diff="", record=None,
                 pr="7"):
    d = tw._sdlc(tmp_path, cfg)
    (pathlib.Path(d) / "research").mkdir()
    goals = pathlib.Path(d) / "goals"
    goals.mkdir()
    (goals / "0002-y.md").write_text("---\nstatus: in_progress\n---\ny\n")
    goal = tw._started(d, pr=pr)
    tw._evidence(d, goal)
    if declared is not None:
        _dossier(d, "0001-x", declared)
    if rival is not None:
        _dossier(d, "0002-y", rival)
    fp.save_record(d, "0002-y", record if record is not None else {"cleared": True, "accepted": 1})
    run = tw._runner([("--no-renames -z", diff)] + tw._view() + tw._perm() + tw._protected())
    return d, goal, run


def _merge(d, goal, run, cfg=ON_MERGE):
    return tw.work.merge(d, cfg, goal, run=run, sleep=tw.NOSLEEP)


def _merged_calls(run):
    return [c for c in run.calls if "merge" in c and ("PUT" in c or "--auto" in c or "pr merge" in c)]


def test_merge_holds_later(tmp_path):
    d, goal, run = _merge_world(tmp_path)
    out = _merge(d, goal, run)
    assert out.startswith("PR #7 opened — held: shares src/a.py with 0002-y")
    assert "loop.py verify %s %s then work.py merge %s %s" % (d, goal, d, goal) in out
    assert "footprint.py allow %s %s --with 0002-y --reason" % (d, goal) in out
    assert not _merged_calls(run)
    assert _mod("blocker_scan").extract_refs(out) == []
    assert fp.held_prs(d)[0][0] == "0001-x"
    text = fp.report_text(d, ON_MERGE)
    assert "held PR #7 (0001-x)" in text and "work.py merge" in text


def test_merge_ignores_waiting_rival(tmp_path):
    d, goal, run = _merge_world(tmp_path, record={"cleared": False, "accepted": 1})
    assert _merge(d, goal, run).startswith("PR #7 merged")


def test_earlier_goal_merges(tmp_path):
    d, goal, run = _merge_world(tmp_path, record={"cleared": True, "accepted": time.time() + 999})
    assert _merge(d, goal, run).startswith("PR #7 merged")


def test_merge_holds_without_start_plan(tmp_path):
    """Neither goal ran `start plan`: each record comes from `pr`, so the rival is cleared by its PR."""
    d, goal, run = _merge_world(tmp_path, record={"accepted": 1})
    tw.work._save(d, "0002-y", {"pr": "5"})
    assert not fp.load_record(d, "0001-x")
    assert "held: shares src/a.py with 0002-y" in _merge(d, goal, run)


def test_merge_uses_actual_diff(tmp_path):
    d, goal, run = _merge_world(tmp_path, declared=("mine.py",), rival=("src/a.py",), diff="mine.py\0src/a.py\0")
    assert "held: shares src/a.py" in _merge(d, goal, run)


@pytest.mark.parametrize("path,diff", [
    ("app/[id]/page.tsx", "app/[id]/page.tsx\0"),
    ("docs/a guide.md", "docs/a guide.md\0"),
    ("z/zzz", "".join("f%d\0" % i for i in range(300)) + "z/zzz\0"),
], ids=["bracket", "space", "over200"])
def test_diff_paths_are_literal(tmp_path, path, diff):
    d, goal, run = _merge_world(tmp_path, declared=("mine.py",), rival=None, diff=diff)
    _dossier(d, "0002-y", ["keep.py"])
    fp.save_record(d, "0002-y", {"cleared": True, "accepted": 1, "diff": [path]})
    assert "held: shares %s " % path in _merge(d, goal, run)


def test_bracket_path_is_literal(tmp_path):
    d, goal, run = _merge_world(tmp_path, declared=("mine.py",), rival=("keep.py",), diff="app/[id]/page.tsx\0")
    fp.save_record(d, "0002-y", {"cleared": True, "accepted": 1, "diff": ["app/other.ts"]})
    assert _merge(d, goal, run).startswith("PR #7 merged")


def test_no_list_never_merge_held(tmp_path):
    for n, (mine, rival) in enumerate((( None, ("src/a.py",)), (("src/a.py",), None))):
        d, goal, run = _merge_world(tmp_path / str(n), declared=mine, rival=rival, diff="src/a.py\0",
                                    record={"cleared": True, "accepted": 1, "diff": ["src/a.py"]})
        assert _merge(d, goal, run).startswith("PR #7 merged")


def test_shadow_merges(tmp_path):
    cfg = {**tw.GUARDED, "contention": {"mode": "shadow"}}
    d, goal, run = _merge_world(tmp_path, cfg)
    assert _merge(d, goal, run, cfg).startswith("PR #7 merged")
    assert fp.shadow_stats(d)["would"][0]["stage"] == "merge"


def test_allow_lets_the_merge_through(tmp_path):
    d, goal, run = _merge_world(tmp_path)
    fp.allow(d, goal, "0002-y", "checked")
    assert _merge(d, goal, run).startswith("PR #7 merged")


def test_unreadable_diff_merges_with_a_note(tmp_path, capsys):
    d, goal, run = _merge_world(tmp_path, record={"cleared": False, "accepted": 1})
    run2 = tw._runner([("--no-renames -z", RuntimeError("bad ref"))] + tw._view() + tw._perm() + tw._protected())
    assert _merge(d, goal, run2).startswith("PR #7 merged")
    assert "could not read the diff" in capsys.readouterr().err


def test_a_passing_merge_drops_the_held_mark(tmp_path):
    d, goal, run = _merge_world(tmp_path)
    _merge(d, goal, run)
    os.remove(pathlib.Path(d) / "goals" / "0002-y.md")
    assert _merge(d, goal, run).startswith("PR #7 merged")
    assert fp.load_record(d, "0001-x").get("held") is None


def test_park_drops_the_holding(tmp_path):
    d, goal, run = _merge_world(tmp_path, record={"cleared": True, "accepted": 1})
    cfg = _cfg(source="local-goals")
    goals = pathlib.Path(d) / "goals"
    tw.work._save(d, str(goals / "0002-y.md"), {"pr": "5", "awaiting_merge": {"pr": "5",
                                                "goal": str(goals / "0002-y.md")}})
    assert "held" in _merge(d, goal, run)
    lp = _mod("loop")
    lp._record(d, lp.sources.LocalSource(d, cfg), str(goals / "0002-y.md"), "parked", "conflict")
    assert _merge(d, goal, run).startswith("PR #7 merged")


def test_pr_warns_on_stderr_only(tmp_path, capsys):
    d, goal, _ = _merge_world(tmp_path, pr="")
    handlers = [("--no-renames -z", "src/a.py\0"), ("rev-list", "2"), ("pulls?head=", ""),
                ("log -1", "fix: a real subject"), ("log --reverse", "fix: a real subject\n\nbody\n\x00"),
                ("pulls -f title=", "12")]
    out = tw.work.pr(d, ON_MERGE, goal, run=tw._runner(handlers))
    cap = capsys.readouterr()
    assert out == "PR #12" and cap.out == ""
    assert "shares src/a.py with 0002-y; its merge will be held" in cap.err
    assert fp.load_record(d, "0001-x")["cleared"] is True


# ---------------------------------------------------------------- baseline, report, doctor

def test_baseline_counts_conflict_parks(tmp_path, capsys):
    d = _sdlc(tmp_path, _cfg(source="local-goals"))
    log = pathlib.Path(d) / "state" / "log"
    log.mkdir()

    def row(result, detail=None, ts="2026-05-02T00:00:00.000Z"):
        return json.dumps({"kind": "recorded", "result": result, "detail": detail, "ts": ts}) + "\n"

    (log / "1.jsonl").write_text(row("parked", "PARK: conflicts with the base branch") + "{broken\n")
    (log / "2.jsonl").write_text(row("done"))
    (log / "3.jsonl").write_text(row("parked", "needs a decision"))
    (log / "4.jsonl").write_text(row("done", ts="2025-01-01T00:00:00.000Z"))
    assert fp.baseline(d) == (4, 1)
    assert fp.baseline(d, "2026-01-01") == (3, 1)
    assert fp.main(["footprint.py", "baseline", d, "--since", "2026-01-01"]) == 0
    assert "33.3 per 100" in capsys.readouterr().out
    assert fp.main(["footprint.py", "baseline", str(tmp_path / "none")]) == 0
    assert capsys.readouterr().out.strip() == "no records"


def test_report_says_what_it_covers(tmp_path, capsys):
    d = _sdlc(tmp_path, _cfg(source="local-goals"))
    assert fp.main(["footprint.py", "report", d]) == 0
    assert "this checkout only" in capsys.readouterr().out
    assert "OWNER, MEMBER or COLLABORATOR" in fp.report_text(d, _cfg(share="comment"))


def test_doctor_row(tmp_path):
    spec = importlib.util.spec_from_file_location("doctor", S.parent.parent / "sigma-doctor" / "scripts" / "doctor.py")
    doctor = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(doctor)
    cfg = _cfg("shadow")
    d, gh = _two(tmp_path, cfg)
    assert doctor._contention_row({"contention": {"mode": "off"}}, d) is None
    _hold(d, cfg, gh, 2)
    name, ok = doctor._contention_row(cfg, d)["name"], doctor._contention_row(cfg, d)["ok"]
    assert ok and "mode shadow" in name and "1 checked picks, 1 would-be holds" in name
    assert "this checkout only" in name
    assert "OWNER, MEMBER or COLLABORATOR" in doctor._contention_row(_cfg(share="comment"), d)["name"]


def test_same_contract_holds(tmp_path):
    cfg = _cfg()
    d, gh = _two(tmp_path, cfg)
    _dossier(d, "1", ["one.py"], ["cli:x"])
    _dossier(d, "2", ["two.py"], ["cli:x"])
    held = _hold(d, cfg, gh, 2)
    assert held is not None and held[:2] == ("1", "cli:x")


def test_only_shared_files_no_hold(tmp_path):
    cfg = _cfg()
    d, gh = _two(tmp_path, cfg, paths=("CHANGELOG.md",), other=("CHANGELOG.md",))
    assert _hold(d, cfg, gh, 2) is None
    for n in ("1", "2"):                                       # one non-shared path beside it still holds
        _dossier(d, n, ("CHANGELOG.md", "src/a.py"))
    held = _hold(d, cfg, gh, 2)
    assert held is not None and held[:2] == ("1", "src/a.py")
