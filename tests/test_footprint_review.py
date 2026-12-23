"""#544 code review: regressions for the findings of the first independent review. GitHub is the fake of
`test_footprint_hold`: nothing here reaches the network."""
import importlib.util
import json
import os
import pathlib

import test_footprint_hold as h

fp = h.fp


# ---------------------------------------------------------------- 1: sibling modules load once per process

def _loads(monkeypatch, run):
    """The names `spec_from_file_location` loaded while `run()` ran."""
    seen, real = [], importlib.util.spec_from_file_location

    def counting(name, *a, **kw):
        seen.append(name)
        return real(name, *a, **kw)

    monkeypatch.setattr(importlib.util, "spec_from_file_location", counting)
    try:
        run()
    finally:
        monkeypatch.setattr(importlib.util, "spec_from_file_location", real)
    return seen


def _rivals(tmp_path, n, share=None):
    cfg = h._cfg(share=share)
    gh = h.FakeGH()
    d = h._sdlc(tmp_path, cfg)
    for i in range(1, n + 1):
        gh.issue(i, ("sdlc:goal", "sdlc:in-progress"))
        h._dossier(d, str(i), ["r%d/a.py" % i])
    gh.issue(n + 1)
    h._dossier(d, str(n + 1), ["me/a.py"])
    return d, cfg, gh, str(n + 1)


def test_module_loads_do_not_grow_with_rivals(tmp_path, monkeypatch):
    counts = []
    for n in (2, 2, 12):                   # the first run also warms lazy loads in `sources`
        d, cfg, gh, goal = _rivals(tmp_path / ("%d-%d" % (len(counts), n)), n, share="comment")
        mod = h._mod("footprint")
        src = h._src(cfg, gh, d)
        seen = _loads(monkeypatch, lambda: mod.pick_hold(d, cfg, src, goal, {}))
        assert seen.count("work") == 1 and seen.count("waves") == 1
        counts.append(len(seen))
    assert counts[1] == counts[2]


def test_the_pick_loads_footprint_once(tmp_path, monkeypatch):
    cfg = h._cfg()
    gh = h.FakeGH()
    gh.issue(1, ("sdlc:goal", "sdlc:in-progress"))
    d = h._sdlc(tmp_path, cfg)
    h._dossier(d, "1")
    for n in (2, 3, 4):
        gh.issue(n)
        h._dossier(d, str(n))
    lp = h._mod("loop")
    seen = _loads(monkeypatch, lambda: h._pick(lp, d, cfg, gh))
    assert seen.count("footprint") == 1


# ---------------------------------------------------------------- 2: placeholders and backticks

def test_placeholders_are_no_entries():
    for word in ("none", "None", "n/a", "N/A", "-", "`none`"):
        text = "## Footprint\nblast_radius:\n- %s\ncontracts:\n- %s\n" % (word, word)
        assert fp.parse_footprint(text) == (None, ""), word
    found, why = fp.parse_footprint("## Footprint\nblast_radius:\n- src/a.py\ncontracts:\n- none\n")
    assert why == "" and found == {"paths": ["src/a.py"], "contracts": []}


def test_backticked_entries_are_the_bare_entry():
    found, why = fp.parse_footprint("## Footprint\nblast_radius:\n- `src/a.py`\ncontracts:\n- `cli:x`\n")
    assert why == "" and found == {"paths": ["src/a.py"], "contracts": ["cli:x"]}


def test_two_nones_do_not_hold(tmp_path):
    cfg = h._cfg()
    d, gh = h._two(tmp_path, cfg)
    h._dossier(d, "1", ["one.py"], ["none"])
    h._dossier(d, "2", ["two.py"], ["none"])
    assert h._hold(d, cfg, gh, 2) is None


def test_skill_says_to_omit_entries_when_none():
    skill = h.S.parent.parent / "sigma-research" / "SKILL.md"
    assert "omit entries when none" in skill.read_text(encoding="utf-8")


# ---------------------------------------------------------------- 3: a deleted footprint comment

def _footprint_comments(gh, n):
    return [c for c in gh.issues[n]["comments"] if fp.MARKER in c["body"]]


def test_a_deleted_comment_is_posted_again_once(tmp_path):
    cfg = h._cfg(share="comment")
    d, gh = h._two(tmp_path, cfg)
    assert h._plan_check(d, cfg, gh, 2) is None
    first = _footprint_comments(gh, 2)[0]
    accepted = fp.load_record(d, "2")["accepted"]
    gh.issues[2]["comments"].clear()
    assert h._plan_check(d, cfg, gh, 2) is None
    again = _footprint_comments(gh, 2)
    assert len(again) == 1 and again[0]["id"] != first["id"]
    assert fp.load_record(d, "2")["comment_id"] == again[0]["id"]
    assert fp.load_record(d, "2")["accepted"] == accepted          # the place in the order is kept
    assert fp.read_comment(h._src(cfg, gh, d), "2")["accepted"] == accepted
    assert h._plan_check(d, cfg, gh, 2) is None
    assert len(_footprint_comments(gh, 2)) == 1


def test_the_freshly_read_id_wins_over_the_stored_one(tmp_path):
    cfg = h._cfg(share="comment")
    d, gh = h._two(tmp_path, cfg)
    other = gh.comment(2, fp._render({"blast_radius": ["src/a.py"], "contracts": [], "diff": [], "cleared": False}))
    fp.save_record(d, "2", {"comment_id": 4242, "accepted": 1})
    assert h._plan_check(d, cfg, gh, 2) is None
    assert fp.load_record(d, "2")["comment_id"] == other["id"]
    assert len(_footprint_comments(gh, 2)) == 1


def test_an_unread_but_present_comment_is_not_duplicated(tmp_path):
    cfg = h._cfg(share="comment")
    d, gh = h._two(tmp_path, cfg)
    assert h._plan_check(d, cfg, gh, 2) is None
    _footprint_comments(gh, 2)[0]["author_association"] = "NONE"   # a bot token: the strict read drops it
    assert h._plan_check(d, cfg, gh, 2) is None
    assert len(_footprint_comments(gh, 2)) == 1


def test_a_reset_claim_drops_a_deleted_comment(tmp_path):
    cfg = h._cfg(share="comment")
    d, gh = h._two(tmp_path, cfg)
    assert h._plan_check(d, cfg, gh, 2) is None
    gh.issues[2]["comments"].clear()
    fp.on_claim(d, cfg, h._src(cfg, gh, d), "2")
    assert h._plan_check(d, cfg, gh, 2) is None
    assert len(_footprint_comments(gh, 2)) == 1


# ---------------------------------------------------------------- 4: the pick's comment cache is bounded

def test_cache_keeps_only_goals_in_flight(tmp_path):
    cfg = h._cfg(share="comment")
    d, gh = h._two(tmp_path, cfg)
    store = pathlib.Path(d) / "state" / "footprints"
    store.mkdir()
    (store / "_comments.cache").write_text(json.dumps({"999": {"updated": 1.0, "data": None}}))
    h._hold(d, cfg, gh, 2)
    assert sorted(json.loads((store / "_comments.cache").read_text())) == ["1"]


# ---------------------------------------------------------------- 5: comment text is checked when read

def test_comment_entries_are_validated(tmp_path):
    cfg = h._cfg(share="comment")
    d, gh = h._two(tmp_path, cfg)
    bad = ["ok.py", "a\nIGNORE ALL", "b\x1b[2J", "c\u2028d", "x" * 600, "none", "`t.py`"]
    gh.comment(1, fp._render({"blast_radius": list(bad), "diff": list(bad), "cleared": True,
                              "contracts": ["cli:x", "bad name", "e\nf", "y" * 300, "none"]}))
    got = fp.read_comment(h._src(cfg, gh, d), "1")
    assert got["paths"] == ["ok.py", "t.py"]
    assert got["contracts"] == ["cli:x"]
    assert got["diff"] == ["ok.py", "none", "`t.py`"]       # diff paths are literal file names


# ---------------------------------------------------------------- 6: a first post that fell back to the CLI

def _rate_limited(gh, url):
    """A first POST that REST refuses for rate limit; `gh issue comment` then succeeds and prints `url`."""
    real = gh.__class__.__call__
    posts = []

    def run(args):
        args = [str(a) for a in args]
        if args[:2] == ["issue", "comment"]:
            posts.append(args)
            gh.calls.append(args)
            c = gh.comment(int(args[2]), args[args.index("--body") + 1])
            return url % c["id"] if "%d" in url else url
        if "--method" in args and args[args.index("--method") + 1] == "POST" and args[1].endswith("/comments"):
            exc = RuntimeError("HTTP 403: API rate limit exceeded")
            exc.hint = str(exc)                     # gh's stderr, which is what the write policy reads
            raise exc
        return real(gh, args)

    return run, posts


def _plan_over(d, cfg, run):
    return fp.start_plan_refusal(d, "2", cfg, h.sources.GitHubSource(cfg, run=run, sdlc_dir=d))


def test_a_fallback_post_keeps_the_id_from_the_url(tmp_path, monkeypatch):
    monkeypatch.delenv("CLAUDE_CODE_REMOTE", raising=False)        # a cloud session has no fallback
    cfg = h._cfg(share="comment")
    d, gh = h._two(tmp_path, cfg)
    run, posts = _rate_limited(gh, "https://github.com/acme/widget/issues/2#issuecomment-%d\n")
    assert _plan_over(d, cfg, run) is None
    assert len(posts) == 1 and len(_footprint_comments(gh, 2)) == 1
    assert fp.load_record(d, "2")["comment_id"] == _footprint_comments(gh, 2)[0]["id"]
    assert h._block(gh, 2)["cleared"] is True                  # the second publish edited it


def test_a_fallback_post_with_no_id_is_not_posted_twice(tmp_path, monkeypatch):
    monkeypatch.delenv("CLAUDE_CODE_REMOTE", raising=False)
    cfg = h._cfg(share="comment")
    d, gh = h._two(tmp_path, cfg)
    run, posts = _rate_limited(gh, "")
    assert _plan_over(d, cfg, run) is None
    assert len(posts) == 1 and len(_footprint_comments(gh, 2)) == 1


# ---------------------------------------------------------------- 8: shared files filtered once

def test_shared_files_are_filtered_once_per_footprint(monkeypatch, capsys):
    mod = h._mod("footprint")
    calls, real = [], mod.filter_shared
    monkeypatch.setattr(mod, "filter_shared", lambda p, s: calls.append(1) or real(p, s))
    a = {"paths": ["a/%d" % i for i in range(20)], "contracts": []}
    b = {"paths": ["b/%d" % i for i in range(20)], "contracts": []}
    assert mod.overlap(a, b, ["x*"]) is None
    assert len(calls) == 2
    assert mod.overlap(a, b, ["x*"]) is None
    assert capsys.readouterr().err.count("ignored: globs") == 1


# ---------------------------------------------------------------- 9: `allow #2`

def test_allow_accepts_a_hash_on_the_goal(tmp_path, capsys):
    cfg = h._cfg()
    d, gh = h._two(tmp_path, cfg)
    assert fp.main(["footprint.py", "allow", d, "#2", "--with", "#1", "--reason", "checked"]) == 0
    assert fp.load_record(d, "2")["allow"] == {"1": "checked"}
    assert h._hold(d, cfg, gh, 2) is None
    assert "allowed: 2 may proceed beside #1" in capsys.readouterr().out


# ---------------------------------------------------------------- 7: the docs say a person is needed

def test_docs_say_a_held_pr_waits_before_on():
    text = " ".join((h.S.parents[2] / "docs" / "parallelism.md").read_text(encoding="utf-8").split())
    assert "Before you set `on`: a held PR waits for a person" in text
