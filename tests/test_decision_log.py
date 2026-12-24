"""#2484: every goal decision is recorded locally by default (`decision_record.note`), sent nowhere.

Each "writes nothing" test first shows the same call DOES write with the switch on, so none is green
against a `note` that does nothing."""
import importlib.util
import json
import os
import pathlib
import subprocess
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import resource_mode  # noqa: E402,F401
import test_auto_unpark as ta  # noqa: E402
import test_chain_arm as tca  # noqa: E402
import test_label_answer as tla  # noqa: E402
import test_promote as tp  # noqa: E402
import test_reviewer_failure_parks as trf  # noqa: E402
import test_spend_approval as tsa  # noqa: E402
import test_unpark as tu  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
S = ROOT / "skills" / "sigma-loop" / "scripts"
LEAK = "".join(("gh", "p_", "A1b2C3d4E5" * 4))


def _mod(name, folder=S):
    spec = importlib.util.spec_from_file_location(name, folder / f"{name}.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m


def _dr():
    return _mod("decision_record")


def _box(sdlc):
    return pathlib.Path(sdlc) / "state" / "decision-outbox"


def _logged(sdlc):
    return [json.loads(p.read_text()) for p in sorted(_box(sdlc).glob("*.json"))]


def _one(sdlc):
    got = _logged(sdlc)
    assert len(got) == 1, got
    return got[0]


def _gestures(sdlc):
    return sorted(r["gesture"] for r in _logged(sdlc))


def _off(sdlc):
    path = pathlib.Path(sdlc) / "config.json"
    cfg = json.loads(path.read_text()) if path.exists() else {}
    cfg["decision_log"] = {"enabled": False}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cfg))


def _rec(d, goal=5, choice="rebase it", reason="why"):
    return d.build("agent", goal, "unknown", choice, reason, "autonomous")


def _bodies(run, number):
    return [c[c.index("--body") + 1] for c in run.calls if c[:2] == ["issue", "comment"] and str(c[2]) == str(number)]


def _git(cwd, *args):
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@t", GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    return subprocess.run(["git", "-C", str(cwd), "-c", "protocol.file.allow=always", *args], env=env,
                          capture_output=True, text=True, check=True).stdout


def _repo(path, *init):
    path.mkdir(parents=True)
    _git(path, "init", "-q", "-b", "main", *init)
    (path / ".gitignore").write_text(".sdlc/state/\n.sdlc/work/\n")
    _git(path, "add", ".gitignore")
    _git(path, "commit", "-qm", "init")
    return path


def _worktree(root, name="g1"):
    wt = root / ".sdlc" / "work" / name
    (root / ".sdlc").mkdir(exist_ok=True)
    _git(root, "worktree", "add", "-q", str(wt), "-b", name)
    (wt / ".sdlc").mkdir(exist_ok=True)
    return wt


# --- the write path ----------------------------------------------------------------------------

def test_default_config_records_locally_with_the_marker(tmp_path):
    d = _dr()
    out = d.note(str(tmp_path), _rec(d))
    assert out["error"] is None and out["id"]
    got = _one(tmp_path)
    assert got["id"] == out["id"] and got["learn"] is False and got["time"] and got["gesture"] == "agent"
    assert got["how"] == "autonomous" and got["issue"] == 5 and got["choice"] == "rebase it"
    for cfg in ({}, {"decision_log": {}}, {"decision_log": {"enabled": True}}):
        (tmp_path / "config.json").write_text(json.dumps(cfg))
        assert d.note(str(tmp_path), _rec(d))["id"], cfg
    assert len(_logged(tmp_path)) == 4
    on, count, oldest = d.outbox_status(str(tmp_path))
    assert on is True and count == 4 and oldest is not None and 0 <= oldest < 1


@pytest.mark.parametrize("raw", [
    '{"decision_log": {"enabled": false}}',
    '{"decision_log": {"enabled": "true"}}',
    '{"decision_log": {"enabled": 1}}',
    '{"decision_log": {"enabled": 0}}',
    '{"decision_log": {"enabled": null}}',
    '{"decision_log": false}',
    '{"decision_log": []}',
    '[]',
    'null',
    '{not json',
    '',
])
def test_switch_off_or_unreadable_config_writes_nothing(tmp_path, raw):
    d = _dr()
    assert d.note(str(tmp_path / "control"), _rec(d))["id"] is None            # no folder: never created
    assert not (tmp_path / "control").exists()
    (tmp_path / "on").mkdir()
    assert d.note(str(tmp_path / "on"), _rec(d))["id"]                          # the switch-on control writes
    sd = tmp_path / "off"
    sd.mkdir()
    (sd / "config.json").write_text(raw)
    assert d.note(str(sd), _rec(d)) == {"id": None, "error": None}
    assert sorted(p.name for p in sd.iterdir()) == ["config.json"]
    assert d.outbox_status(str(sd))[0] is False


def test_an_invalid_record_is_refused_and_every_free_value_is_scrubbed(tmp_path):
    d = _dr()
    out = d.note(str(tmp_path), {"how": "nobody", "qkind": "unknown", "choice": "c"})
    assert out["id"] is None and "how must be one of" in str(out["error"])
    assert _logged(tmp_path) == []
    # a record a caller assembled itself (`label_drain` adds `answer` unscrubbed): `build` never saw these
    assert d.note(str(tmp_path), {"how": "human", "qkind": "unknown", "choice": LEAK, "answer": LEAK})["id"]
    assert LEAK not in next(_box(tmp_path).iterdir()).read_text()


def test_only_a_linked_worktrees_sdlc_folder_is_redirected(tmp_path, monkeypatch):
    d = _dr()
    root = _repo(tmp_path / "root")
    wt = _worktree(root)
    other = wt / "elsewhere"                                  # not named .sdlc: it is its own folder
    other.mkdir()
    assert d.note(str(other), _rec(d))["id"] and len(_logged(other)) == 1
    assert not _box(root / ".sdlc").exists()
    monkeypatch.setenv("PATH", str(tmp_path / "nowhere"))     # a main checkout needs no git process
    assert d.note(str(root / ".sdlc"), _rec(d))["id"]


def test_secrets_are_scrubbed_and_a_hostile_goal_ref_stays_a_field(tmp_path):
    d = _dr()
    sd = tmp_path / "sd"
    sd.mkdir()
    rec = d.build("agent", "../../etc/" + LEAK, "unknown", "use " + LEAK, "token " + LEAK, "autonomous")
    out = d.note(str(sd), rec)
    assert out["id"]
    assert len(list(_box(sd).iterdir())) == 1
    path = next(_box(sd).iterdir())
    assert path.name == out["id"] + ".json" and LEAK not in path.read_text()
    assert _logged(sd)[0]["issue"].startswith("../../etc/")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["sd"]


@pytest.mark.parametrize("linked", ["state", "outbox"])
def test_symlinked_state_or_outbox_is_refused(tmp_path, linked):
    d = _dr()
    sd, elsewhere = tmp_path / "sd", tmp_path / "elsewhere"
    sd.mkdir(), elsewhere.mkdir()
    if linked == "state":
        (sd / "state").symlink_to(elsewhere, target_is_directory=True)
    else:
        (sd / "state").mkdir()
        _box(sd).symlink_to(elsewhere, target_is_directory=True)
    out = d.note(str(sd), _rec(d))
    assert out["id"] is None and "symbolic link" in str(out["error"])
    assert list(elsewhere.rglob("*")) == []


def test_unwritable_outbox_reports_and_the_gesture_succeeds(tmp_path):
    d = _dr()
    (tmp_path / "state").mkdir()
    _box(tmp_path).write_text("a file where the folder should be")
    out = d.note(str(tmp_path), _rec(d))
    assert out["id"] is None and str(out["error"]).startswith("decision not logged: ")
    assert str(d.note(str(tmp_path), {"how": "nobody"})["error"]).startswith("decision not logged: ")
    run = tu._runner(views={"5": tu._view(labels=("sdlc:parked",), comments=[tu._park("x")])})
    res = _mod("unpark").resolve(str(tmp_path), tu._config(), 5, {"decision": "go"}, "unpark", run=run)
    assert res["outcome"] == "unparked" and "decision not logged" in res["detail"]


def test_worktree_record_survives_removal_and_the_root_pulls(tmp_path):
    origin = _repo(tmp_path / "origin")
    root = tmp_path / "root"
    _git(tmp_path, "clone", "-q", str(origin), str(root))
    wt = _worktree(root)
    d = _dr()
    out = d.note(str(wt / ".sdlc"), _rec(d))
    assert out["id"] and [r["id"] for r in _logged(root / ".sdlc")] == [out["id"]]
    slashed = d.note(str(wt / ".sdlc") + "/", _rec(d))                        # a trailing slash resolves the same
    assert slashed["id"] and len(_logged(root / ".sdlc")) == 2 and not _box(wt / ".sdlc").exists()
    _git(root, "worktree", "remove", "--force", str(wt))
    (origin / "new.txt").write_text("x")
    _git(origin, "add", "new.txt")
    _git(origin, "commit", "-qm", "more")
    _git(root, "pull", "-q", "--ff-only")
    assert (root / "new.txt").exists() and len(_logged(root / ".sdlc")) == 2
    assert _git(root, "status", "--porcelain") == ""


def test_owning_checkout_that_cannot_be_resolved_writes_nothing(tmp_path, monkeypatch):
    d = _dr()
    root = _repo(tmp_path / "root")
    wt = _worktree(root)
    assert d.note(str(wt / ".sdlc"), _rec(d))["id"]                           # control
    before = len(_logged(root / ".sdlc"))
    with monkeypatch.context() as m:                                            # git cannot run
        m.setenv("PATH", str(tmp_path / "nowhere"))
        out = d.note(str(wt / ".sdlc"), _rec(d))
    assert out["id"] is None and "decision not logged" in out["error"]
    assert not _box(wt / ".sdlc").exists() and len(_logged(root / ".sdlc")) == before

    seed = _repo(tmp_path / "seed")
    bare = tmp_path / "bare.git"
    _git(tmp_path, "clone", "-q", "--bare", str(seed), str(bare))
    bwt = tmp_path / "bwt"
    _git(bare, "worktree", "add", "-q", str(bwt), "-b", "g2")
    (bwt / ".sdlc").mkdir()
    out = d.note(str(bwt / ".sdlc"), _rec(d))
    assert out["id"] is None and out["error"] and not (bwt / ".sdlc" / "state").exists()

    sep = _repo(tmp_path / "sep", "--separate-git-dir", str(tmp_path / "sep-git"))
    (sep / ".sdlc").mkdir()
    assert d.note(str(sep / ".sdlc"), _rec(d))["id"] and len(_logged(sep / ".sdlc")) == 1
    swt = _worktree(sep, "g3")
    out = d.note(str(swt / ".sdlc"), _rec(d))
    assert out["id"] is None and out["error"] and not (swt / ".sdlc" / "state").exists()

    sup = _repo(tmp_path / "super")
    _git(sup, "submodule", "add", "-q", str(seed), "sub")
    (sup / "sub" / ".sdlc").mkdir()
    (sup / ".sdlc").mkdir()
    assert d.note(str(sup / "sub" / ".sdlc"), _rec(d))["id"]
    assert len(_logged(sup / "sub" / ".sdlc")) == 1 and not _box(sup / ".sdlc").exists()


# --- the gestures ------------------------------------------------------------------------------

def _unpark(sd, decision="unpark", cfg=None):
    u = _mod("unpark")
    run = tu._runner(views={"5": tu._view(labels=("sdlc:parked",), comments=[tu._park("x")])})
    res = u.resolve(str(sd), cfg or tu._config(), 5, {"resume": "start it again"}, decision, run=run)
    assert res["outcome"] in ("unparked", "kept-parked"), res
    return u, res, _bodies(run, 5)


def test_unpark_and_keep_parked_are_logged(tmp_path):
    (tmp_path / "a").mkdir()
    u, _res, bodies = _unpark(tmp_path / "a")
    got = _one(tmp_path / "a")
    assert (got["gesture"], got["how"], got["issue"], got["choice"]) == ("unpark", "human", 5, "start it again")
    assert bodies == [u.render_block({"resume": "start it again"})]
    (tmp_path / "b").mkdir()
    _u, _res, bodies = _unpark(tmp_path / "b", "keep-parked")
    got = _one(tmp_path / "b")
    assert (got["gesture"], got["how"]) == ("keep-parked", "human") and len(bodies) == 1
    assert "Decision record" not in bodies[0] and not (tmp_path / "b" / "decisions").exists()


def _spy_sources(module, monkeypatch):
    """Every GitHubSource `module` builds, whether it imported `sources` once or loads it per call."""
    built = []

    def spy(sources):
        real = sources.GitHubSource

        def make(*a, **k):
            built.append(real(*a, **k))
            return built[-1]
        monkeypatch.setattr(sources, "GitHubSource", make)
        return sources
    if hasattr(module, "sources"):
        spy(module.sources)
    else:
        load = module._load
        monkeypatch.setattr(module, "_load", lambda n: spy(load(n)) if n == "sources" else load(n))
    return built


def _dirs(built):
    assert built
    got = {(s.sdlc_dir, getattr(s, "record_dir", None)) for s in built}
    built.clear()
    return got


def _files(root):
    return sorted(str(p.relative_to(root)) for p in pathlib.Path(root).rglob("*") if p.is_file())


@pytest.mark.parametrize("entry", ["unpark", "sweep", "label_answer", "chain_arm", "reconcile", "apply_cmd"])
def test_a_source_learns_only_where_to_record_and_only_on_apply(tmp_path, monkeypatch, entry):
    """`sdlc_dir` also turns on caches, breaker and dependency-map state, so it stays unset; `record_dir`
    is read by the decision log alone and is set only when writing. A dry run writes no file."""
    sd = str(tmp_path)
    if entry == "unpark":
        mod = _mod("unpark")

        def call(dry):
            run = tu._runner(views={"5": tu._view(labels=("sdlc:parked",), comments=[tu._park("x")])})
            mod.resolve(sd, tu._config(), 5, {"resume": "go"}, "unpark", run=run, apply=not dry)
    elif entry == "sweep":
        mod = _mod("auto_unpark")

        def call(dry):
            run = ta._label_aware_sweep_runner(by_label={"sdlc:parked": "[]", "sdlc:blocked": "[]"}, states={})
            mod.sweep_unpark(sd, ta._config(), apply=not dry, run=run, force=True)
    elif entry == "label_answer":
        mod, sd, fk, _ = tla.env(tmp_path, [tla.issue(1, tla.LBL)], records=False)

        def call(dry):
            tla.ask(mod, sd, fk, {"label_set:" + tla.LBL: "arm them"}, dry_run=dry)
    elif entry == "chain_arm":
        mod = tca._chain()
        sd, fk = tca._scene(tmp_path)

        def call(dry):
            mod.arm(sd, 1, dry_run=dry, run=fk)
    else:
        mod = _mod("reconcile")
        monkeypatch.setattr(mod, "census", lambda *a, **k: {"complete": True})
        monkeypatch.setattr(mod, "compute_closed_state_actions", lambda *a, **k: [])
        monkeypatch.setattr(mod, "apply_closed_state_actions", lambda *a, **k: [])
        monkeypatch.setattr(mod, "_primary_labels", lambda *a, **k: [])
        monkeypatch.setattr(mod, "apply_proposal", lambda *a, **k: [])
        monkeypatch.setattr(mod, "load_proposal", lambda path: [])

        def call(dry):
            run = tu._runner()
            if entry == "reconcile":
                mod.sweep_reconcile(sd, tu._config(), apply=not dry, run=run)
            else:
                mod.apply_cmd(sd, tu._config(), ["--plan", "p.json"] + ([] if dry else ["--apply"]), run=run)
    built = _spy_sources(mod, monkeypatch)
    own_cache = "state/auto-unpark-cache.json"       # the sweep's own comment cache, written on every pass
    before = [p for p in _files(sd) if p != own_cache]
    call(True)
    assert _dirs(built) == {(None, None)}
    assert [p for p in _files(sd) if p != own_cache] == before
    call(False)
    assert (None, sd) in _dirs(built)


def test_failed_label_swap_logs_the_typed_answers(tmp_path):
    for name, cfg in (("off", tu._config()), ("on", dict(tu._config(), rulebook={"records": {"enabled": True}}))):
        sd = tmp_path / name
        sd.mkdir()
        u = _mod("unpark")
        run = tu._runner(views={"5": tu._view(labels=("sdlc:parked",), comments=[tu._park("x")])})
        source = u.sources.GitHubSource(cfg, run=run)

        def boom(*a, **k):
            raise RuntimeError("no")
        source._swap_labels = boom
        res = u.resolve(str(sd), cfg, 5, {"resume": "start it again"}, "unpark", source=source)
        assert res["outcome"] == "failed"
        got = _one(sd)
        assert (got["gesture"], got["reason"], got["choice"]) == ("unpark", "label write did not land",
                                                                  "start it again")
        assert not (sd / "decisions").exists()


def _promote(sd, demote=False):
    p = _mod("promote")
    run = tp._runner(views={"5": tp._view("sdlc:goal" if demote else "sdlc:needs-confirmation")})
    res = p.promote(str(sd), tp._off(tp._config()), ["5"], run=run, demote=demote)
    assert res["results"][0]["outcome"] == ("demoted" if demote else "promoted"), res
    return p, _bodies(run, 5)


def test_promote_and_demote_are_logged(tmp_path):
    p, bodies = _promote(tmp_path)
    assert bodies == [p.PROMOTE_COMMENT.format(goal="sdlc:goal")]
    assert [(r["gesture"], r["how"], r["issue"]) for r in _logged(tmp_path)] == [("promote", "human", 5)]
    _p, bodies = _promote(tmp_path, demote=True)
    assert len(bodies) == 1 and "Decision record" not in bodies[0]
    assert _gestures(tmp_path) == ["demote", "promote"]


def test_ack_is_logged(tmp_path, capsys):
    h = _mod("handoff")
    h.acknowledge(str(tmp_path), {}, 9, "taken", why="ok", goal="g")
    got = _one(tmp_path)
    assert (got["gesture"], got["how"], got["choice"], got["issue"]) == ("ack", "human", "taken", 9)
    assert capsys.readouterr().out == ""
    (tmp_path / "x").mkdir()
    (tmp_path / "x" / "state").mkdir()
    _box(tmp_path / "x").write_text("in the way")
    h.acknowledge(str(tmp_path / "x"), {}, 9, "taken", why="ok", goal="g")
    assert "decision not logged" in capsys.readouterr().err


def test_label_answer_is_logged(tmp_path):
    ld, base, fk, _ = tla.env(tmp_path, [tla.issue(1, tla.LBL), tla._paid(6)], records=False)
    answers = {"label_set:" + tla.LBL: "arm them", "irreversible:6": "go ahead"}
    tla.ask(ld, base, fk, answers, dry_run=True)
    assert _logged(base) == []
    res = tla.ask(ld, base, fk, answers)
    assert res["errors"] == []
    got = {r["qid"].split(":")[0]: r for r in _logged(base)}
    assert len(_logged(base)) == 2 and got["label_set"]["how"] == "human"
    assert got["label_set"]["choice"] == "arm them" and got["irreversible"]["choice"] == "go ahead"
    assert tla.records(base) == [] and fk.comments() == []


def _sweep(sd, cfg=None):
    au = _mod("auto_unpark")
    issue = ta._blocked_issue(42, body="blocked by #7 until the base lands")
    run = ta._label_aware_sweep_runner(by_label={"sdlc:parked": "[]", "sdlc:blocked": json.dumps([issue])},
                                       states={"7": "CLOSED"})
    res = au.sweep_unpark(str(sd), cfg or ta._config(), apply=True, run=run)
    assert res["unparked"] == ["42"]
    return _bodies(run, 42)


def test_sweep_unpark_is_logged(tmp_path):
    bodies = _sweep(tmp_path)
    got = _one(tmp_path)
    assert (got["gesture"], got["how"], got["issue"]) == ("sweep", "autonomous", 42)
    assert len(bodies) == 1 and "Decision record" not in bodies[0]


class Src:
    goal_label, parked_label = "sdlc:goal", "sdlc:parked"

    def __init__(self, sdlc_dir=None, lands=None):
        self.sdlc_dir, self.lands, self.parked = sdlc_dir, lands, []

    def park(self, goal, reason, tier=None):
        self.parked.append((goal, reason))
        return self.lands

    def fail(self, goal, reason):
        pass


def _park_fail_waive(sd):
    loop = _mod("loop")
    path = sd / "config.json"
    cfg = json.loads(path.read_text()) if path.exists() else {}
    cfg["action_log"] = {"enabled": True}                   # a waiver is recorded there or refused
    path.write_text(json.dumps(cfg))
    loop._record(str(sd), Src(), "7", "parked", "needs a person", config=cfg, qkind="needs_decision")
    loop._record(str(sd), Src(), "8", "failed", "tests red", config=cfg)
    assert loop.main(["loop.py", "waive-phases", str(sd), "9", "research,retro", "--reason", "trivial"]) == 0


def test_park_fail_and_waive_are_logged(tmp_path):
    _park_fail_waive(tmp_path)
    got = {r["gesture"]: r for r in _logged(tmp_path)}
    assert len(_logged(tmp_path)) == 3
    assert (got["park"]["issue"], got["park"]["reason"], got["park"]["qkind"]) == (7, "needs a person",
                                                                                    "needs_decision")
    assert (got["failed"]["issue"], got["failed"]["how"]) == (8, "autonomous")
    assert got["waive"]["issue"] == 9 and "research" in got["waive"]["choice"] and "retro" in got["waive"]["choice"]


def _chain_answered(tmp_path, issues=None):
    """plan -> answer, as `test_chain_arm._scene` does it, but not yet approved."""
    base, fk = tca._scene(tmp_path, approve=False, issues=issues)
    ch = tca._chain()
    ch.answer(base, 1, defaults=True, run=fk)
    left = {q["id"]: "leave it out" for q in ch.open_questions(tca._rec(base), {})[1] if q["kind"] == "owner_gate"}
    res = ch.answer(base, 1, dict(left, **{"cap:c1": "50"}), run=fk)
    assert res["state"] == "approved", res
    return base, fk, ch, dict(left, **{"cap:c1": "50"})


def test_chain_answer_and_approve_are_logged(tmp_path):
    base, fk, ch, last = _chain_answered(tmp_path)
    rec = tca._rec(base)
    got = _logged(base)
    assert [r["gesture"] for r in got] == ["chain-answer"] * len(rec["answers"])
    assert sorted(r["choice"] for r in got) == sorted(str(v) for v in rec["answers"].values())
    ch.answer(base, 1, dict(last), run=fk)                                    # already recorded: nothing new
    assert len(_logged(base)) == len(got)
    assert rec.get("state") == "approved" and not rec.get("approved_at")
    ch.approve(base, 1)
    ch.approve(base, 1)
    assert [r["gesture"] for r in _logged(base)].count("chain-approve") == 1


def test_a_chain_answer_that_resolves_a_park_is_logged_once(tmp_path):
    issues = [tla.issue(1, "sdlc:goal", assignees=("alice",), body="Blocked by #2\n\n" + tla.DW),
              tla.issue(2, "sdlc:parked", assignees=("alice",), body=tla.DW, comments=[tla.KIND_MC])]
    base, fk = tca._scene(tmp_path, approve=False, issues=issues)
    ch = tca._chain()
    # a member's own route question is the growth delta's shape: hand `answer` exactly that one question
    q = {"id": "merge_conflict:2", "kind": "merge_conflict", "options": ["rebase it", "start fresh"],
         "hidden": False, "ask": "rebase?", "unblocks": [2], "area": None}
    ch.open_questions = lambda rec, config=None: ([q], [q])
    res = ch.answer(base, 1, {"merge_conflict:2": "rebase it"}, run=fk)
    assert [r["outcome"] for r in res["results"]] == ["resolved"], res
    assert _gestures(base) == ["unpark"]


def test_chain_arm_resume_and_stop_are_logged(tmp_path):
    base, fk = tca._scene(tmp_path)
    ch = tca._chain()
    start = len(_logged(base))
    new = lambda: [r["gesture"] for r in _logged(base) if r["gesture"] in ("chain-arm", "chain-stop", "chain-resume")]
    ch.arm(base, 1, dry_run=True, run=fk, now=tca.NOW)
    assert len(_logged(base)) == start
    ch.arm(base, 1, run=fk, now=tca.NOW)
    ch.arm(base, 1, run=fk, now=tca.NOW)
    assert new() == ["chain-arm"]
    ch.stop(base, 1)
    ch.resume(base, 1)
    assert sorted(new()) == ["chain-arm", "chain-resume", "chain-stop"]


def test_owner_waivers_and_approvals_are_logged(tmp_path, monkeypatch, capsys):
    # quality waiver
    w = _mod("work")
    q = tmp_path / "q"
    q.mkdir()
    monkeypatch.setattr(w, "_record", lambda sd, goal: {"worktree": str(q)})
    w.quality_waive(str(q), "7", "complexity", "owner accepts it", run=lambda cwd, args: "a" * 40)
    assert [(r["gesture"], r["issue"], r["how"]) for r in _logged(q)] == [("quality-waive", 7, "human")]
    # accept-inline
    (tmp_path / "p").mkdir()
    p = trf._project(tmp_path / "p", review={"host": "inline"})
    rv = _mod("reviewer")
    sd = str(p / ".sdlc")
    rv._write_receipt(sd, trf.GOAL, "review", outcome="failed", failure="nonzero_exit")
    monkeypatch.chdir(p)
    rv.accept_inline(sd, trf.GOAL, "review", "owner chose inline")
    assert [r["gesture"] for r in _logged(sd)] == ["accept-inline"]
    # rules
    rb = _mod("rulebook")
    cfg = {"rulebook": {"rules": {"enabled": True, "auto_approve": True}, "autonomy": {"owners": ["boss"]}}}
    r = tmp_path / "r" / ".sdlc"
    r.mkdir(parents=True)

    def propose(area):
        rb.propose(str(r), {"qkind": "needs_decision", "area": area, "option": "start it again", "reason": "x"}, cfg)
        return rb.load(str(r), cfg)[-1]["id"]
    a, b, c = propose("docs"), propose("core"), propose("ui")
    rb.approve(str(r), a, "boss", cfg)
    rb.approve(str(r), b, "boss", cfg, auto=True)
    rb.retire(str(r), c, "boss", cfg, only_proposed=True)
    rb.retire(str(r), a, "boss", cfg)
    got = _logged(r)
    assert sorted(x["gesture"] for x in got) == ["rule-approve", "rule-auto-approve", "rule-reject", "rule-retire"]
    assert {x["gesture"]: x["how"] for x in got}["rule-auto-approve"] == "autonomous"
    assert all(x["issue"] is None for x in got) and all(any(i in x["choice"] for i in (a, b, c)) for x in got)
    # feature-land approval
    fla = _mod("feature_land_approval")
    land = tmp_path / "land"
    land.mkdir()
    assert fla.approve({"upkeep": {"enabled": True}}, land, "voice", "owner/repo", "a" * 40, now=1000)["ok"]
    got = _one(land)
    assert got["gesture"] == "land-approve" and "voice" in got["choice"] and "a" * 40 in got["choice"]
    # spend approval
    sa = _mod("spend_approval")
    spend = tmp_path / "spend"
    spend.mkdir()
    monkeypatch.chdir(spend)
    assert sa.check(str(spend), "7", "render #the clips", tsa.CFG, tsa.FakeSource(body="nope")).startswith("DENIED")
    assert _logged(spend) == []
    assert sa.check(str(spend), "7", "render #the clips", tsa.CFG, tsa.FakeSource()).startswith("APPROVED")
    got = _one(spend)
    assert (got["gesture"], got["issue"], got["reason"]) == ("spend-approve", 7, "render the clips")


def test_footprint_allow_is_logged(tmp_path):
    fp = _mod("footprint")
    assert fp.main(["footprint.py", "allow", str(tmp_path), "7", "--with", "#8", "--reason", "separate files"]) == 0
    got = _one(tmp_path)
    assert (got["gesture"], got["how"], got["issue"], got["reason"]) == ("footprint-allow", "human", 7,
                                                                          "separate files")
    assert "8" in got["choice"]


def _triage(sd, src):
    h = _mod("handoff")
    plan = {"kind": "park", "reason": "over the cap", "qkind": "filing_cap", "report": True}
    h._triage_finish(str(sd), {}, src, plan, 9, "k", {"warnings": []})


def test_direct_park_callers_are_logged(tmp_path, capsys):
    g, hs = _mod("gate_hold"), _mod("hard_stop_guard")

    class Verdict:
        reason, action = "foreign issue", "note"
    g.park_for_gate(Src(str(tmp_path)), "42", "scope_hold", "outside the unit")
    hs.park_issue(Src(str(tmp_path)), "43", Verdict())
    _triage(tmp_path, Src(str(tmp_path)))
    got = {r["issue"]: r for r in _logged(tmp_path)}
    assert sorted(got) == [9, 42, 43] and {r["gesture"] for r in got.values()} == {"park"}
    assert got[42]["qkind"] == "scope_hold"
    capsys.readouterr()
    g.park_for_gate(Src(None), "44", "scope_hold", "x")                       # no sdlc_dir: said, not silent
    hs.park_issue(Src(None), "45", Verdict())
    assert capsys.readouterr().err.count("not logged") == 2
    g.park_for_gate(Src(str(tmp_path), lands=False), "46", "scope_hold", "x")  # a park that did not land
    hs.park_issue(Src(str(tmp_path), lands=False), "47", Verdict())
    _triage(tmp_path, Src(str(tmp_path), lands=False))
    assert len(_logged(tmp_path)) == 3


def test_a_record_of_done_logs_nothing(tmp_path):
    """Over-recording: `done` is no decision. The same call with `parked` does log."""
    class Done(Src):
        def complete(self, goal):
            pass
    loop = _mod("loop")
    assert loop._record(str(tmp_path), Done(), "7", "done", config={}) == "done"
    assert _logged(tmp_path) == []
    loop._record(str(tmp_path), Done(), "8", "parked", "needs a person", config={})
    assert _gestures(tmp_path) == ["park"]


@pytest.mark.parametrize("how", ["parked", "failed", "blocked", "gate", "filing"])
def test_a_hard_stop_on_a_foreign_issue_is_recorded_once(tmp_path, monkeypatch, how):
    """The source diverts the write to the guard's park: one record, the guard's, not a second one."""
    cfg = dict(tu._config(), rulebook={"hard_stops": {"enabled": True}})
    loop = _mod("loop")
    run = tu._runner(views={"5": tu._view(labels=(), comments=[])})
    source = _mod("sources").GitHubSource(cfg, run=run)
    source.record_dir = str(tmp_path)
    if how == "gate":
        _mod("gate_hold").park_for_gate(source, "5", "scope_hold", "outside the unit")
    elif how == "filing":
        monkeypatch.setattr(source, "park", lambda *a, **k: "diverted")
        _triage(tmp_path, source)
        assert _logged(tmp_path) == []
        return
    else:
        loop._record(str(tmp_path), source, "5", "failed" if how == "failed" else "parked", "why", config=cfg,
                     transition="blocked" if how == "blocked" else "park")
    got = _one(tmp_path)
    assert (got["gesture"], got["issue"], got["qkind"]) == ("park", 5, _mod("hard_stop_guard").HARD_STOP_QKIND)


@pytest.mark.parametrize("result", ["failed", "parked"])
def test_a_choice_that_did_not_take_effect_is_not_logged(tmp_path, result):
    class No(Src):
        def fail(self, goal, reason):
            return False
    _mod("loop")._record(str(tmp_path), No(lands=False), "7", result, "why", config={})
    assert _logged(tmp_path) == []


def test_records_on_keeps_the_store_record_and_logs_new_kinds(tmp_path):
    cfg = dict(tu._config(), rulebook={"records": {"enabled": True}})
    (tmp_path / "u").mkdir()
    _u, _res, bodies = _unpark(tmp_path / "u", cfg=cfg)
    store = sorted(p for p in (tmp_path / "u" / "decisions").glob("*.json") if not p.name.startswith("_"))
    assert len(store) == 1 and store[0].stem in bodies[0] and _logged(tmp_path / "u") == []
    _sweep(tmp_path / "u", dict(ta._config(), rulebook={"records": {"enabled": True}}))
    h = _mod("handoff")
    h.acknowledge(str(tmp_path / "u"), cfg, 9, "taken", why="ok", goal="g")
    assert _logged(tmp_path / "u") == []
    (tmp_path / "n").mkdir()
    (tmp_path / "n" / "config.json").write_text(json.dumps(cfg))
    _park_fail_waive(tmp_path / "n")
    assert _gestures(tmp_path / "n") == ["failed", "park", "waive"]


def test_switch_off_every_gesture_writes_nothing(tmp_path, monkeypatch):
    def run(sd):
        sd.mkdir(exist_ok=True)
        _unpark(sd)
        _unpark(sd, "keep-parked")
        _promote(sd)
        _mod("handoff").acknowledge(str(sd), {}, 9, "taken", why="ok", goal="g")
        _sweep(sd)
        _park_fail_waive(sd)
        _mod("gate_hold").park_for_gate(Src(str(sd)), "42", "scope_hold", "x")
        _mod("footprint").main(["footprint.py", "allow", str(sd), "7", "--with", "8", "--reason", "r"])
        w = _mod("work")
        monkeypatch.setattr(w, "_record", lambda s, g: {"worktree": str(sd)})
        w.quality_waive(str(sd), "7", "complexity", "ok", run=lambda c, a: "a" * 40)
        assert _mod("feature_land_approval").approve({"upkeep": {"enabled": True}}, sd, "voice", "owner/repo",
                                                     "a" * 40)["ok"]
    run(tmp_path / "on")
    assert len(_logged(tmp_path / "on")) >= 9
    off = tmp_path / "off"
    off.mkdir()
    _off(off)
    run(off)
    assert not _box(off).exists()


def test_new_gesture_kinds_are_not_park_answers():
    d = _dr()
    new = {"park": "autonomous", "failed": "autonomous", "waive": "autonomous", "agent": "autonomous",
           "rule-auto-approve": "autonomous"}
    new.update({k: "human" for k in ("chain-answer", "chain-approve", "chain-arm", "chain-resume", "chain-stop",
                                     "quality-waive", "accept-inline", "rule-approve", "rule-retire",
                                     "rule-reject", "land-approve", "spend-approve", "footprint-allow")})
    for gesture, how in new.items():
        assert d.GESTURES.get(gesture) == how, gesture
        assert gesture in d.NOT_PARK_ANSWERS and not d.is_park_answer({"gesture": gesture})


# --- the verb, the doctor row, the prose -------------------------------------------------------

def test_record_verb_logs_from_a_worktree(tmp_path):
    root = _repo(tmp_path / "root")
    wt = _worktree(root)

    def verb(*args):
        return subprocess.run([sys.executable, str(S / "decisions.py"), "record", *args], cwd=wt,
                              capture_output=True, text=True)
    got = verb("2484", "--choice", "keep the old parser", "--reason", "smaller diff")
    assert got.returncode == 0, got.stderr
    rec = _one(root / ".sdlc")
    assert (rec["gesture"], rec["how"], rec["issue"], rec["choice"]) == ("agent", "autonomous", 2484,
                                                                          "keep the old parser")
    for bad in ([], ["2484"], ["2484", "--choice", "  "], ["--choice", "x"], ["2484", "--choice", "x", "--nope", "y"],
                ["2484", "--choice", "x", "--reason"]):
        got = verb(*bad)
        assert got.returncode == 2 and "usage" in got.stderr, bad
    _off(root / ".sdlc")
    got = verb("2484", "--choice", "x")
    assert got.returncode == 0 and "off" in got.stdout and len(_logged(root / ".sdlc")) == 1
    (root / ".sdlc" / "config.json").unlink()
    got = verb("2484", "--choice", "x", "--sdlc", str(root / ".sdlc"))
    assert got.returncode == 0 and len(_logged(root / ".sdlc")) == 2
    for p in _box(root / ".sdlc").iterdir():
        p.unlink()
    _box(root / ".sdlc").rmdir()
    _box(root / ".sdlc").write_text("in the way")
    got = verb("2484", "--choice", "x")
    assert got.returncode == 1 and "decision not logged" in got.stderr


def test_doctor_row_shows_count_age_and_ceiling(tmp_path, monkeypatch):
    doc = _mod("doctor", ROOT / "skills" / "sigma-doctor" / "scripts")
    sd = tmp_path / ".sdlc"
    sd.mkdir()
    (sd / "config.json").write_text("{}")

    def row():
        got = [r for r in doc.features(str(sd)) if r[0].startswith("decision log")]
        assert len(got) == 1, got
        return got[0][1]
    assert row().startswith("on") and "0 unsent" in row()
    _box(sd).mkdir(parents=True)
    (_box(sd) / "20200101T000000-aaaaaaaa.json").write_text("{}")
    (_box(sd) / "20250101T000000-bbbbbbbb.json").write_text("{}")
    assert "2 unsent" in row() and "oldest" in row() and "WARNING" not in row()
    for i in range(5000):
        (_box(sd) / ("20250101T000000-%08x.json" % i)).write_text("")
    assert "5002 unsent" in row() and "WARNING" in row()
    _off(sd)
    assert row().startswith("off")


def test_plan_and_implement_skills_name_the_record_verb():
    for skill in ("sigma-plan", "sigma-implement"):
        text = (ROOT / "skills" / skill / "SKILL.md").read_text()
        assert '"${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/decisions.py" record' in text, skill
