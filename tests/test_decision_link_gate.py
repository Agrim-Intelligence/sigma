"""#2490: `work.py pr` refuses a branch that breaks a decision link, and only that branch. Real git (the fixtures of
test_adr_pr_refusal: a bare `origin`, a root checkout, a goal worktree); only `gh` is faked. Records are `proposed`,
`deprecated` or `superseded`, so the two older record gates have nothing to say and the refusal seen is this gate's."""
import importlib.util
import os
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("adr_pr_fixtures_2490", ROOT / "tests" / "test_adr_pr_refusal.py")
F = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(F)

work = F.work
ADR = "docs/architecture/decisions"
PDR = "docs/product/decisions"
ONE, TWO = ADR + "/2026-01-01-a.md", ADR + "/2026-02-02-b.md"
SRC = {"src/a.py": "x = 1\n"}
REFUSED = "REFUSED: this branch breaks a decision link"
CANNOT = "REFUSED: cannot tell whether this branch breaks a decision link"


def rec(status="proposed", applies="everything", extra=""):
    return "---\nstatus: %s\nstatement: s\napplies_to: %s\n%s---\n\n# D\n" % (status, applies, extra)


DEAD = rec(applies="path:gone.py")
OLD = rec(status="superseded")
NEW = rec(status="deprecated", extra="supersedes: 2026-01-01-a\n")


def gate(sdlc, run=None):
    assert hasattr(work, "_decision_link_refusal"), "missing function: work._decision_link_refusal"
    return work._decision_link_refusal(sdlc, work._record(sdlc, F.GOAL), run or F._runner())


def refused_and_not_pushed(root, sdlc, *needles):
    out = work.pr(sdlc, F.ON, F.GOAL, run=F._runner())
    assert out and out.startswith(REFUSED) and out.endswith(F.TAIL), out
    for needle in needles:
        assert needle in out, (needle, out)
    assert F._git(root, "ls-remote", "origin", F.BRANCH) == ""


def pushed(root, sdlc):
    assert work.pr(sdlc, F.ON, F.GOAL, run=F._runner()) == "PR #9"
    assert F._git(root, "ls-remote", "origin", F.BRANCH) != ""


def test_a_branch_adding_a_dead_link_is_refused_and_nothing_is_pushed(tmp_path):
    root, sdlc, wt = F._world(tmp_path, main=SRC, branch={ONE: DEAD})
    refused_and_not_pushed(root, sdlc, "clause 3: ADR " + ONE, "path:gone.py")
    F._apply(wt, {ONE: rec(applies="path:src/a.py")}, "repair")
    pushed(root, sdlc)


def test_a_branch_renaming_a_governed_file_warns_and_pushes(tmp_path, capsys):
    root, sdlc, wt = F._world(tmp_path, main=dict(SRC, **{ONE: rec(applies="path:src/a.py")}))
    F._git(wt, "mv", "src/a.py", "src/b.py")
    F._apply(wt, {}, "rename")
    capsys.readouterr()
    pushed(root, sdlc)
    err = capsys.readouterr().err
    assert "warning, on a record this branch did not change: clause 3: ADR " + ONE in err, err
    assert "not from this branch" not in err, err


def _main_link(root, wt, at, target, files):
    """Commit `files` and the link `at` -> `target` on origin/main, and bring the goal branch up to it."""
    (root / at).parent.mkdir(parents=True, exist_ok=True)
    os.symlink(target, root / at)
    F._apply(root, files, "link")
    F._git(root, "push", "-q", "origin", "HEAD:main")
    F._git(root, "fetch", "-q", "origin")
    F._git(wt, "reset", "-q", "--hard", "origin/main")


def test_a_record_added_in_the_real_folder_behind_a_symlinked_folder_is_refused(tmp_path):
    root, sdlc, wt = F._world(tmp_path, main=SRC)
    _main_link(root, wt, ADR, "../adr", {"docs/adr/README.md": "x\n"})
    F._apply(wt, {"docs/adr/2026-01-01-a.md": DEAD}, "record")
    refused_and_not_pushed(root, sdlc, "clause 3: ADR " + ONE)


@pytest.mark.parametrize("at,old,new,inner", [
    (ADR, "../adr", "../other", ""),
    ("docs/architecture", "adr", "other", "/decisions"),
], ids=["the-folder", "a-parent"])
def test_pointing_a_symlinked_record_folder_elsewhere_is_refused(tmp_path, at, old, new, inner):
    root, sdlc, wt = F._world(tmp_path, main=SRC)
    _main_link(root, wt, at, old, {"docs/adr%s/2026-01-01-a.md" % inner: rec(),
                                   "docs/other%s/2026-01-01-a.md" % inner: DEAD})
    assert gate(sdlc) is None
    (wt / at).unlink()
    os.symlink(new, wt / at)
    F._apply(wt, {}, "retarget")
    refused_and_not_pushed(root, sdlc, "clause 3: ADR " + ONE)


LINKS = pytest.mark.parametrize("at,target,real", [
    (ADR, "../adr", "docs/adr"),
    ("docs/architecture", "adr", "docs/adr/decisions"),
], ids=["the-folder", "a-parent"])


@LINKS
def test_an_old_supersession_fault_behind_a_symlink_does_not_stop_a_goal(tmp_path, capsys, at, target, real):
    root, sdlc, wt = F._world(tmp_path, main=SRC)
    _main_link(root, wt, at, target, {real + "/2026-01-01-a.md": OLD})
    F._apply(wt, {real + "/2026-02-02-b.md": rec()}, "add")
    capsys.readouterr()
    assert gate(sdlc) is None
    assert "clause 4: ADR " + ONE in capsys.readouterr().err
    pushed(root, sdlc)


@LINKS
def test_breaking_a_supersession_behind_a_symlink_is_refused(tmp_path, at, target, real):
    root, sdlc, wt = F._world(tmp_path, main=SRC)
    _main_link(root, wt, at, target, {real + "/2026-01-01-a.md": OLD, real + "/2026-02-02-b.md": NEW})
    assert gate(sdlc) is None
    F._apply(wt, {real + "/2026-02-02-b.md": None}, "delete")
    refused_and_not_pushed(root, sdlc, "clause 4: ADR " + ONE)


def test_a_symlink_the_branch_introduces_does_not_let_a_new_fault_through(tmp_path):
    root, sdlc, wt = F._world(tmp_path, main={ONE: rec(), "docs/other/2026-01-01-a.md": OLD})
    (wt / ONE).unlink()
    (wt / ADR).rmdir()
    os.symlink("../other", wt / ADR)
    F._apply(wt, {}, "link")
    refused_and_not_pushed(root, sdlc, "clause 4: ADR " + ONE)


@pytest.mark.parametrize("hop", [False, True], ids=["the-folder", "a-middle-link"])
def test_a_symlink_the_branch_retargets_does_not_let_a_new_fault_through(tmp_path, hop):
    root, sdlc, wt = F._world(tmp_path, main=SRC)
    files = {"docs/adr/2026-01-01-a.md": rec(), "docs/other/2026-01-01-a.md": OLD}
    if hop:                                                  # ADR -> ../hop -> adr, and only `hop` moves
        os.makedirs(root / "docs", exist_ok=True)
        os.symlink("adr", root / "docs" / "hop")
    _main_link(root, wt, ADR, "../hop" if hop else "../adr", files)
    assert gate(sdlc) is None
    link, new = (wt / "docs" / "hop", "other") if hop else (wt / ADR, "../other")
    link.unlink()
    os.symlink(new, link)
    F._apply(wt, {}, "retarget")
    refused_and_not_pushed(root, sdlc, "clause 4: ADR " + ONE)


def test_changing_only_the_target_of_an_old_two_record_fault_is_refused(tmp_path):
    declarer = rec(status="deprecated", extra="supersedes: 2026-01-01-a\n")
    root, sdlc, wt = F._world(tmp_path, main={ONE: rec(), TWO: declarer})
    assert gate(sdlc) is None
    F._apply(wt, {ONE: rec(status="deprecated")}, "target")
    refused_and_not_pushed(root, sdlc, "clause 4: ADR " + TWO, "which is not superseded")


def test_a_touched_name_that_a_record_path_begins_with_does_not_touch_it(tmp_path, capsys):
    stub = ADR + "/2026-01-01"
    root, sdlc, wt = F._world(tmp_path, main={ONE: DEAD, stub: "x\n"})
    F._apply(wt, {stub: None}, "tidy")
    capsys.readouterr()
    pushed(root, sdlc)
    assert "clause 3: ADR " + ONE in capsys.readouterr().err


def test_a_touched_name_that_only_begins_like_a_record_does_not_touch_it(tmp_path, capsys):
    root, sdlc, wt = F._world(tmp_path, main={ONE: DEAD, ONE + ".bak": "x\n"})
    F._apply(wt, {ONE + ".bak": None}, "tidy")
    capsys.readouterr()
    pushed(root, sdlc)
    assert "clause 3: ADR " + ONE in capsys.readouterr().err


def test_a_second_missing_target_of_an_untouched_declarer_is_refused(tmp_path):
    two = rec(status="deprecated", extra="supersedes: [2020-01-01-gone, 2026-01-01-a]\n")
    root, sdlc, wt = F._world(tmp_path, main={ONE: OLD, TWO: two})
    assert gate(sdlc) is None
    F._apply(wt, {ONE: None}, "delete")
    refused_and_not_pushed(root, sdlc, "there is no ADR record 2026-01-01-a")


def test_an_unrelated_goal_passes_with_an_old_broken_link(tmp_path, capsys):
    root, sdlc, _wt = F._world(tmp_path, main={ONE: OLD, TWO: DEAD})
    capsys.readouterr()
    pushed(root, sdlc)
    err = capsys.readouterr().err
    assert "clause 3: ADR " + TWO in err and "clause 4: ADR " + ONE in err, err


def test_an_old_supersession_fault_does_not_stop_a_goal_that_adds_a_good_record(tmp_path, capsys):
    root, sdlc, _wt = F._world(tmp_path, main={ONE: OLD}, branch={TWO: rec()})
    assert gate(sdlc) is None
    assert "clause 4: ADR " + ONE in capsys.readouterr().err
    pushed(root, sdlc)


@pytest.mark.parametrize("change", [rec(status="deprecated"), None], ids=["supersedes-line-removed", "deleted"])
def test_breaking_a_supersession_is_refused_though_the_faulted_record_is_untouched(tmp_path, change):
    root, sdlc, wt = F._world(tmp_path, main={ONE: OLD, TWO: NEW})
    assert gate(sdlc) is None
    F._apply(wt, {TWO: change}, "break")
    refused_and_not_pushed(root, sdlc, "clause 4: ADR " + ONE)


def test_a_fault_on_a_folder_entry_counts_as_touched(tmp_path):
    _, sdlc, _wt = F._world(tmp_path, branch={ONE + "/x.txt": "x\n"})
    out = gate(sdlc)
    assert out and out.startswith(REFUSED) and "clause 1" in out, out


def test_no_record_files_costs_no_run_call(tmp_path):
    _, sdlc, _wt = F._world(tmp_path, main={ADR + "/README.md": "x\n"})
    calls = []
    assert gate(sdlc, F._runner(calls=calls)) is None
    assert calls == [], calls


def _leaving(wt, tmp_path):
    """A PDR folder that is a link out of the checkout: listing it cannot be done safely."""
    (tmp_path / "elsewhere").mkdir()
    (wt / "docs" / "product").mkdir(parents=True)
    os.symlink(tmp_path / "elsewhere", wt / PDR)


@pytest.mark.parametrize("cause", ["folder-leaves-checkout", "same-folder"])
def test_cannot_tell_refuses_only_a_branch_that_touches_records(tmp_path, capsys, cause):
    config = {"product": {"decisions_dir": ADR}} if cause == "same-folder" else None
    _, sdlc, wt = F._world(tmp_path, main={ONE: rec()}, config=config)
    if cause == "folder-leaves-checkout":
        _leaving(wt, tmp_path)
    capsys.readouterr()
    assert gate(sdlc) is None
    assert "cannot tell" in capsys.readouterr().err
    F._apply(wt, {TWO: rec()}, "touch")
    out = gate(sdlc)
    assert out and out.startswith(CANNOT) and out.endswith(F.TAIL), out


def test_a_failing_diff_is_refused(tmp_path):
    _, sdlc, _wt = F._world(tmp_path, main={ONE: rec()})

    def run(cwd, argv, real=F._runner()):
        if "diff" in argv:
            raise RuntimeError("diff failed")
        return real(cwd, argv)

    assert gate(sdlc) is None
    out = gate(sdlc, run)
    assert out and out.startswith(CANNOT) and "diff failed" in out, out


@pytest.mark.parametrize("config", [{"architecture": {"system_root": "../x"}},
                                    {"product": {"decisions_dir": "../x"}}], ids=["system-root", "pdr-folder"])
def test_a_record_folder_that_cannot_be_named_is_refused(tmp_path, config):
    _, sdlc, _wt = F._world(tmp_path, main={ONE: rec()}, config=config)
    out = gate(sdlc)
    assert out and out.startswith(CANNOT) and out.endswith(F.TAIL), out


def test_a_non_utf8_name_in_a_record_folder_is_cannot_tell(tmp_path):
    _, sdlc, wt = F._world(tmp_path, main={ONE: rec()})
    F._commit_name(wt, ADR.encode() + b"/caf\xe9.md", "x\n")
    out = gate(sdlc)
    assert out and out.startswith(CANNOT) and "not UTF-8" in out, out
