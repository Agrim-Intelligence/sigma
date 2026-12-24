"""#665 AC-11: `work.py pr` refuses a branch that accepts a decision record or changes an accepted one. Real git (a bare
`origin`, a root checkout, a goal worktree); only `gh` is faked. Each clause of `decisions.change_refusals` has a case
only it decides, here as a pure rule and again through `work.pr`."""
import importlib.util
import json
import pathlib
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
LOOP = ROOT / "skills" / "sigma-loop" / "scripts"
GOAL = "0001-x.md"
BRANCH = "sdlc/0001-x"
ON = {"work": {"enabled": True}}
REC = "docs/architecture/decisions/2026-01-02-use-kafka.md"
TAIL = "Unattended: run `git fetch origin`, then park the goal; do not retry."


def _load(name):
    assert (LOOP / (name + ".py")).is_file(), "missing module: %s" % (LOOP / (name + ".py"))
    spec = importlib.util.spec_from_file_location(name + "_665", LOOP / (name + ".py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


work, state = _load("work"), _load("state")


def _text(status="accepted", body="# D\n"):
    return "---\nstatus: %s\nstatement: s\napplies_to: kafka\n---\n\n%s" % (status, body)


def _git(repo, *args):
    proc = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    return proc.stdout.strip()


def _runner(default="main", calls=None):
    def run(cwd, argv):
        argv = [str(a) for a in argv]
        if calls is not None:
            calls.append(argv)
        if argv[0] == "git":
            done = subprocess.run(["git", "-C", str(cwd), *argv[1:]], capture_output=True, text=True)
            if done.returncode:
                raise RuntimeError(" ".join(argv) + ": " + done.stderr)
            return done.stdout.strip()
        if argv[:2] == ["gh", "api"] and argv[-1] == ".default_branch":
            if default is None:
                raise RuntimeError("gh: unreachable")
            return default
        if argv[:2] == ["gh", "api"] and any("pulls?head=" in a for a in argv):
            return "9"
        if argv[:3] == ["gh", "api", "repos/{owner}/{repo}"]:
            return work._feature_sync()._slug_from_url(run(cwd, ["git", "remote", "get-url", "origin"])) or ""
        return ""
    return run


def _apply(repo, files, message):
    for rel, text in files.items():
        path = repo / rel
        if text is None:
            path.unlink()
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", message, "--allow-empty")


def _world(tmp_path, main=None, feature=None, branch=None, base="main", config=None):
    """`main` is committed on origin/main; `feature` (when given) on top of it as origin/feature/u; `branch` on the goal
    branch, cut from `origin/<base>`."""
    remote = tmp_path / "acme" / "widgets.git"
    remote.parent.mkdir()
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)], check=True)
    root = tmp_path / "root"
    subprocess.run(["git", "clone", "-q", str(remote), str(root)], check=True, capture_output=True)
    for key, value in (("user.email", "t@example.invalid"), ("user.name", "t"), ("commit.gpgsign", "false")):
        _git(root, "config", key, value)
    _apply(root, dict({".gitignore": ".sdlc/work/\n.sdlc/state/\n"}, **(main or {})), "init")
    _git(root, "push", "-q", "origin", "HEAD:main")
    if base != "main":
        _git(root, "checkout", "-qb", base)
        _apply(root, feature or {}, "feature")
        _git(root, "push", "-q", "origin", "HEAD:" + base)
        _git(root, "checkout", "-q", "main")
    _git(root, "fetch", "-q", "origin")
    sdlc = root / ".sdlc"
    (sdlc / "state").mkdir(parents=True)
    (sdlc / "config.json").write_text(json.dumps(dict(ON, **(config or {}))))
    state.start_run(str(sdlc))
    wt = sdlc / "work" / "0001-x"
    _git(root, "worktree", "add", "-q", "-b", BRANCH, str(wt), "origin/" + base)
    work._save(str(sdlc), GOAL, {"worktree": str(wt), "branch": BRANCH, "base": base, "remote": "origin", "pr": "9"})
    _apply(wt, dict({"change.txt": "c\n"}, **(branch or {})), "goal")
    return root, str(sdlc), wt


def _refusal(sdlc, run=None):
    assert hasattr(work, "_adr_record_refusal"), "missing function: work._adr_record_refusal"
    return work._adr_record_refusal(sdlc, work._record(sdlc, GOAL), run or _runner())


def _assert_refused(out):
    assert out and out.startswith("REFUSED:") and REC in out and "a person opens that PR" in out, out
    assert out.endswith(TAIL), out


def test_a_proposed_draft_passes_and_an_already_accepted_one_is_refused(tmp_path):
    _, sdlc, wt = _world(tmp_path, branch={REC: _text("proposed")})
    assert _refusal(sdlc) is None
    _apply(wt, {REC: _text()}, "accept")
    _assert_refused(_refusal(sdlc))


@pytest.mark.parametrize("change", [_text("superseded"), _text("deprecated"), _text(body="# other\n"), None,
                                    "renamed"])
def test_changing_superseding_deleting_or_renaming_an_accepted_record_is_refused(tmp_path, change):
    _, sdlc, wt = _world(tmp_path, main={REC: _text()})
    assert _refusal(sdlc) is None                                     # untouched
    if change == "renamed":
        _git(wt, "mv", REC, REC.replace("kafka", "kafka-again"))
        _apply(wt, {}, "rename")
    else:
        _apply(wt, {REC: change}, "change")
    out = _refusal(sdlc)
    assert out.startswith("REFUSED:") and REC in out and out.endswith(TAIL), out


def test_the_default_branch_copy_brought_to_a_feature_base_is_allowed(tmp_path):
    root, sdlc, wt = _world(tmp_path, base="feature/u", branch={})
    _git(root, "checkout", "-q", "main")
    _apply(root, {REC: _text()}, "accepted on main")
    _git(root, "push", "-q", "origin", "main")
    _git(root, "fetch", "-q", "origin")
    _apply(wt, {REC: _text()}, "bring the record over")
    assert _refusal(sdlc) is None
    _apply(wt, {REC: _text(body="# edited\n")}, "edit it")
    _assert_refused(_refusal(sdlc))


@pytest.mark.parametrize("change", [_text("superseded"), None], ids=["superseded", "deleted"])
def test_a_record_accepted_only_on_the_base_cannot_be_changed(tmp_path, change):
    _, sdlc, wt = _world(tmp_path, base="feature/u", feature={REC: _text()})
    assert _refusal(sdlc) is None
    _apply(wt, {REC: change}, "change")
    _assert_refused(_refusal(sdlc))


def test_a_record_accepted_only_on_the_default_branch_cannot_be_changed(tmp_path):
    _, sdlc, wt = _world(tmp_path, main={REC: _text()}, base="feature/u", feature={REC: _text("proposed")})
    assert _refusal(sdlc) is None
    _apply(wt, {REC: _text("proposed", "# rewritten\n")}, "change")
    _assert_refused(_refusal(sdlc))


def test_the_pure_rule_clause_by_clause():
    rule = _load("decisions").change_refusals
    acc, prop, other = _text().encode(), _text("proposed").encode(), _text("proposed", "x").encode()
    assert rule([("p", None, acc, acc)]) == []                        # (a) HEAD equals the default copy
    assert rule([("p", None, None, None)]) == []                      # (a) gone on both
    assert rule([("p", None, prop, None), ("p", prop, other, prop)]) == []
    for case in ((None, acc, None), (prop, acc, prop),                # (b) HEAD accepted, base not
                 (acc, prop, prop.replace(b"s", b"t")), (acc, None, None), (acc, prop, None),   # (c)
                 (prop, other, acc), (None, None, acc)):              # (d)
        assert len(rule([("p",) + case])) == 1, case
    assert rule([("p", acc, acc, None)]) == []                        # unchanged bytes (a mode change)


@pytest.mark.parametrize("break_it", ["no-default-name", "gh-fails", "default-ref-missing", "diff-fails",
                                      "oversize"])
def test_a_touched_record_that_cannot_be_judged_is_refused(tmp_path, break_it):
    text = _text("proposed") + ("x" * (1024 * 1024) if break_it == "oversize" else "")
    _, sdlc, _wt = _world(tmp_path, branch={REC: text})
    default = {"no-default-name": "", "gh-fails": None, "default-ref-missing": "trunk"}.get(break_it, "main")
    run = _runner(default)
    if break_it == "diff-fails":
        def run(cwd, argv, real=_runner()):
            if "diff" in argv:
                raise RuntimeError("diff failed")
            return real(cwd, argv)
    else:
        if break_it != "oversize":
            assert _refusal(sdlc) is None                             # judged when readable: a draft passes
    out = _refusal(sdlc, run)
    assert out and out.startswith("REFUSED:") and "cannot tell" in out and out.endswith(TAIL), out


def test_an_invalid_system_root_is_refused(tmp_path):
    _, sdlc, _wt = _world(tmp_path, config={"architecture": {"system_root": "../x"}})
    out = _refusal(sdlc)
    assert out.startswith("REFUSED:") and "architecture.system_root" in out and out.endswith(TAIL), out


def test_a_url_system_root_is_not_checked_says_so_and_skips_only_the_adr_folder(tmp_path, capsys):
    url = "https://example.com/org/arch"
    _, sdlc, _wt = _world(tmp_path, branch={REC: _text()}, config={"architecture": {"system_root": url}})
    calls = []
    assert _refusal(sdlc, _runner(calls=calls)) is None
    assert [(c[0], "diff" in c) for c in calls] == [("git", True)], calls      # #2482: the PDR folder is still diffed
    assert "decision records live at %s: not checked" % url in capsys.readouterr().err
    (pathlib.Path(sdlc) / "config.json").write_text(json.dumps(ON))
    _assert_refused(_refusal(sdlc))


def test_an_untouched_folder_costs_one_git_call(tmp_path):
    _, sdlc, wt = _world(tmp_path, main={REC: _text()})
    calls = []
    assert _refusal(sdlc, _runner(calls=calls)) is None
    assert [(c[0], "diff" in c) for c in calls] == [("git", True)], calls
    _apply(wt, {REC: None}, "delete")
    _assert_refused(_refusal(sdlc))


def test_work_pr_refuses_before_anything_is_pushed(tmp_path):
    root, sdlc, wt = _world(tmp_path, branch={REC: _text()})
    out = work.pr(sdlc, ON, GOAL, run=_runner())
    _assert_refused(out)
    assert _git(root, "ls-remote", "origin", BRANCH) == ""
    _apply(wt, {REC: _text("proposed")}, "back to a draft")
    assert work.pr(sdlc, ON, GOAL, run=_runner()) == "PR #9"
    assert _git(root, "ls-remote", "origin", BRANCH) != ""


@pytest.mark.parametrize("names", [("GIT_GLOB_PATHSPECS", "GIT_NOGLOB_PATHSPECS"),
                                   ("GIT_LITERAL_PATHSPECS", "GIT_ICASE_PATHSPECS")], ids=["glob", "literal"])
def test_inherited_pathspec_settings_do_not_change_the_refusal(tmp_path, monkeypatch, names):
    """git refuses any pathspec under these pairs: a draft must still pass and an accepted record still be refused."""
    _, sdlc, wt = _world(tmp_path, branch={REC: _text("proposed")})
    for name in names:
        monkeypatch.setenv(name, "1")
    assert _refusal(sdlc) is None
    for name in names:
        monkeypatch.delenv(name)
    _apply(wt, {REC: _text()}, "accept")
    for name in names:
        monkeypatch.setenv(name, "1")
    _assert_refused(_refusal(sdlc))


def test_a_folder_that_only_starts_with_the_same_name_is_not_the_records_folder(tmp_path):
    other = REC.replace("/decisions/", "/decisions-old/")
    _, sdlc, wt = _world(tmp_path, branch={other: _text()})
    assert _refusal(sdlc) is None
    _apply(wt, {REC: _text()}, "accept")
    _assert_refused(_refusal(sdlc))


def _commit_name(repo, name, text):
    """Commit `name` (bytes) through the index alone, so the file system never has to hold the name."""
    blob = subprocess.run(["git", "-C", str(repo), "hash-object", "-w", "--stdin"], input=text.encode(),
                          capture_output=True, check=True).stdout.strip()
    subprocess.run(["git", "-C", str(repo), "update-index", "--index-info"], capture_output=True, check=True,
                   input=b"100644 " + blob + b"\t" + name + b"\n")
    _git(repo, "commit", "-qm", "name")


def test_a_non_utf8_name_outside_the_records_folder_does_not_stop_the_branch(tmp_path):
    """Through the real runner, with a user's `core.quotePath=false`, which would print the raw bytes."""
    root, sdlc, wt = _world(tmp_path)
    _git(root, "config", "core.quotePath", "false")
    _commit_name(wt, b"src/caf\xe9.txt", "x\n")
    _commit_name(wt, "src/caf\u00e9.txt".encode(), "x\n")
    assert _refusal(sdlc, work._run) is None
    _commit_name(wt, REC.encode(), _text())
    _assert_refused(_refusal(sdlc))


def test_a_non_utf8_name_inside_the_records_folder_is_refused_as_unjudged(tmp_path):
    _, sdlc, wt = _world(tmp_path)
    assert _refusal(sdlc) is None
    _commit_name(wt, REC.rsplit("/", 1)[0].encode() + b"/caf\xe9.md", _text())
    out = _refusal(sdlc)
    assert out.startswith("REFUSED:") and "cannot tell" in out and "is not UTF-8" in out and out.endswith(TAIL), out


def test_a_records_folder_with_a_non_ascii_name_is_judged(tmp_path):
    record = "docs/\u00e1rch \"x\"/decisions/2026-01-02-use-kafka.md"
    _, sdlc, wt = _world(tmp_path, config={"architecture": {"system_root": "docs/\u00e1rch \"x\""}})
    _commit_name(wt, record.encode(), _text("proposed"))
    assert _refusal(sdlc) is None
    _commit_name(wt, record.encode(), _text())
    out = _refusal(sdlc)
    assert out and out.startswith("REFUSED:") and record in out and "accepts a record" in out, out
