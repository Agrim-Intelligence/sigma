"""#2490: every ADR and PDR file is in the local graph and attached, and `graph.py check` holds the four clauses.

Every test builds a throwaway git repository. Most run the real CLI as a child (the gesture in
docs/knowledge-graph.md); the ones that fault an internal seam call it in this process.
"""
import functools
import importlib.util
import json
import os
import pathlib
import shutil
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "skills" / "sigma-kg" / "scripts" / "graph.py"
SYSGRAPH = ROOT / "skills" / "sigma-kg" / "scripts" / "sysgraph.py"
SUPPORTED = importlib.util.find_spec("fcntl") is not None
ADR = "docs/architecture/decisions"
PDR = "docs/product/decisions"


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


G = _load(SCRIPT, "sigma_graph_decisions_under_test")
D = G._load("decisions")


def posix_only(test):
    """`build` and `status` need `fcntl`; off POSIX the refusal is asserted instead."""
    @functools.wraps(test)
    def wrapper(*args, **kwargs):
        if SUPPORTED:
            return test(*args, **kwargs)
        done = subprocess.run([sys.executable, str(SCRIPT), "build", str(ROOT)], capture_output=True, text=True)
        assert done.returncode == 2 and "fcntl" in done.stderr
    return wrapper


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.com",
                           "-c", "commit.gpgsign=false", *args], check=True, capture_output=True, text=True).stdout


def write(root, files):
    for rel, text in files.items():
        path = pathlib.Path(root) / rel
        if text is None:
            path.unlink()
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text if isinstance(text, bytes) else text.encode())


def commit(root):
    git(root, "add", "-A")
    git(root, "commit", "-qm", "c", "--allow-empty")


def repo(base, files, name="proj"):
    root = pathlib.Path(base) / name
    root.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(root)], check=True, capture_output=True)
    write(root, {".gitignore": ".sdlc/state/\n.sdlc/work/\n", "src/a.py": "x = 1\n", **files})
    commit(root)
    return root


def rec(status="accepted", applies="everything", extra=(), head=("statement: s", "must_not: m")):
    """A record; `applies=None` leaves `applies_to` out."""
    lines = ["status: %s" % status, *head]
    if applies is not None:
        lines.append("applies_to: %s" % applies)
    return "---\n" + "\n".join([*lines, *extra]) + "\n---\n\n# D\n"


def adr(stem):
    return "%s/%s.md" % (ADR, stem)


def pdr(stem):
    return "%s/%s.md" % (PDR, stem)


ONE, TWO = "2026-01-01-a", "2026-02-02-b"


def cli(root, *args):
    done = subprocess.run([sys.executable, str(SCRIPT), *args], cwd=str(root), capture_output=True, text=True,
                          errors="backslashreplace", timeout=120)
    return done.returncode, done.stdout, done.stderr


def check(root):
    """The documented gesture: `graph.py check`, run in the checkout."""
    return cli(root, "check")


def clauses(out):
    return {line.split(":", 1)[0] for line in out.splitlines() if line.startswith("clause ")}


def fails_only(root, clause, *needles):
    code, out, err = check(root)
    assert code == 1, (code, out, err)
    assert clauses(out) == {"clause %d" % clause}, out
    for needle in needles:
        assert needle in out, (needle, out)
    return out


def passes(root):
    code, out, err = check(root)
    assert code == 0, (out, err)
    assert not clauses(out), out
    return out


def built(root, tmp_path, name="f.json"):
    """`build --out`, which must exit 0, and `sysgraph.py validate` on what it wrote, which must be clean."""
    out = tmp_path / name
    code, text, err = cli(root, "build", "--out", str(out))
    assert code == 0, (text, err)
    done = subprocess.run([sys.executable, str(SYSGRAPH), "validate", str(out)], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr
    return text, json.loads(out.read_bytes())


def nodes(frag, *types):
    return {n["id"]: n for n in frag["nodes"] if n["type"] in (types or ("ADR", "PDR"))}


def links(frag, etype):
    return {(e["from"], e["to"]) for e in frag["edges"] if e["type"] == etype}


# ------------------------------------------------------------------------------------------ clause 1

@pytest.mark.parametrize("bad", ["notes.md", "2026-13-01-a.md", "2026-01-01-A.md"])
def test_a_misnamed_file_fails_clause_1_alone(tmp_path, bad):
    # its `applies_to` is dead: clauses 2 and 3 do not judge a file that is not read as a record
    root = repo(tmp_path, {"%s/%s" % (ADR, bad): rec(applies="path:gone.py")})
    fails_only(root, 1, "%s/%s" % (ADR, bad), "named YYYY-MM-DD")
    (root / ADR / bad).unlink()
    passes(root)


@pytest.mark.parametrize("kind", ["symlink", "directory"])
def test_a_record_that_is_not_a_regular_file_fails_clause_1(tmp_path, kind):
    root = repo(tmp_path, {"outside.md": rec(), ADR + "/README.md": "x\n"})
    entry = root / adr(ONE)
    if kind == "symlink":
        entry.symlink_to("../../../outside.md")
    else:
        write(root, {adr(ONE) + "/x.txt": "x\n"})
    fails_only(root, 1, adr(ONE), "a decision record is a regular file")
    shutil.rmtree(entry) if kind == "directory" else entry.unlink()
    passes(root)


def test_an_oversize_record_fails_clause_1(tmp_path):
    root = repo(tmp_path, {adr(ONE): rec() + "x" * D.architecture_doc.READ_CAP})
    fails_only(root, 1, adr(ONE), "read cap")
    write(root, {adr(ONE): rec()})
    passes(root)


def _inproc(capsys, *argv):
    capsys.readouterr()
    code = G.main(list(argv))
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_an_unreadable_record_fails_clause_1(tmp_path, capsys, monkeypatch):
    root = repo(tmp_path, {adr(ONE): rec()})

    def refuse(path):
        raise PermissionError(13, "Permission denied")

    assert _inproc(capsys, "check", str(root))[0] == 0
    monkeypatch.setattr(D, "_read_bytes", refuse)
    code, out, _ = _inproc(capsys, "check", str(root))
    assert code == 1 and clauses(out) == {"clause 1"} and adr(ONE) in out and "Permission denied" in out, out


# ------------------------------------------------------------------------------------------ clause 2

@pytest.mark.parametrize("text", [
    rec(applies="[]"), rec(applies=""), rec(applies=None), rec(applies=">-"), "# no frontmatter\n",
    "\ufeff" + rec()], ids=["empty-list", "empty", "absent", "block-scalar", "no-frontmatter", "bom"])
def test_a_record_that_declares_nothing_fails_clause_2_alone(tmp_path, text):
    root = repo(tmp_path, {pdr(ONE): text})
    fails_only(root, 2, pdr(ONE))
    write(root, {pdr(ONE): rec()})
    passes(root)


# ------------------------------------------------------------------------------------------ clause 3

def registry(sdlc, *names):
    """The feature registry as `.sdlc/features/index.json` holds it."""
    reg = G._load("feature_registry")
    folder = reg.registry_dir(sdlc)
    folder.mkdir(parents=True, exist_ok=True)
    reg.index_path(folder).write_text(reg.dumps(reg.document({name: {} for name in names})))
    assert set(reg.read(folder)) == set(names)


@pytest.mark.parametrize("applies,item", [
    ("path:src/gone.py", "path:src/gone.py"),
    ("path:src/a.py, path:gone/*", "path:gone/*"),
    ("path:src/{a,b}.py, everything", "path:src/{a"),
    ("src/*.py", "src/*.py"),
    ("foo:bar", "foo:bar"),
    ("feature:ghost", "feature:ghost"),
], ids=["dead-path", "dead-beside-live", "braces", "bare-glob", "unknown-prefix", "missing-unit"])
def test_an_item_that_resolves_to_nothing_fails_clause_3_alone(tmp_path, applies, item):
    root = repo(tmp_path, {adr(ONE): rec(applies=applies)})
    registry(root / ".sdlc", "billing")
    fails_only(root, 3, adr(ONE), item)
    write(root, {adr(ONE): rec(applies="path:src/a.py, feature:billing")})
    passes(root)


@pytest.mark.parametrize("item", ["foo:", "path:", "feature:", "contract:", ":"])
def test_an_empty_value_under_any_prefix_is_clause_3(tmp_path, item):
    root = repo(tmp_path, {adr(ONE): rec(applies='"kafka, %s"' % item)})
    fails_only(root, 3, adr(ONE), "no value")
    write(root, {adr(ONE): rec(applies="kafka")})
    passes(root)


def test_feature_items_are_not_judged_where_there_is_no_registry(tmp_path):
    passes(repo(tmp_path, {adr(ONE): rec(applies="feature:ghost")}))


def test_everything_contract_and_bare_names_are_never_faulted(tmp_path):
    passes(repo(tmp_path, {adr(ONE): rec(applies="everything, kafka, contract:/users/{id}, Everything")}))


@pytest.mark.parametrize("status", ["superseded", "deprecated"])
def test_a_retired_record_may_keep_a_dead_path(tmp_path, status):
    files = {adr(ONE): rec(status=status, applies="path:gone.py")}
    if status == "superseded":
        files[adr(TWO)] = rec(extra=["supersedes: " + ONE])
    passes(repo(tmp_path, files))


def test_a_proposed_record_with_a_dead_path_fails_clause_3(tmp_path):
    fails_only(repo(tmp_path, {adr(ONE): rec(status="proposed", applies="path:gone.py")}), 3, adr(ONE))


def test_a_renamed_governed_file_names_the_record(tmp_path):
    name = "src/caf\u00e9.py"
    root = repo(tmp_path, {name: "x = 1\n", adr(ONE): rec(applies="path:" + name),
                           adr(TWO): rec(applies="path:src/a.py")})
    passes(root)
    git(root, "mv", name, "src/tea.py")
    out = fails_only(root, 3, adr(ONE), name)
    assert adr(TWO) not in out, out


def test_a_unit_only_in_the_root_registry_resolves(tmp_path):
    root = repo(tmp_path, {adr(ONE): rec(applies="feature:Billing")})
    wt = root / ".sdlc" / "work" / "1"
    git(root, "worktree", "add", "-q", "-b", "sdlc/1", str(wt))
    registry(root / ".sdlc", "billing")
    registry(wt / ".sdlc", "other")                       # a worktree copy may be stale: it is not read
    passes(wt)
    registry(root / ".sdlc", "other")
    fails_only(wt, 3, "feature:Billing")


# ------------------------------------------------------------------------------------------ clause 4

def old(status="superseded", **more):
    return {adr(ONE): rec(status=status, **more)}


def new(status="accepted", target=ONE, path=adr(TWO)):
    return {path: rec(status=status, extra=["supersedes: " + target])}


@pytest.mark.parametrize("files,needle", [
    (old(), "no accepted, superseded or deprecated record declares"),
    ({**old(), **new(status="proposed")}, "no accepted, superseded or deprecated record declares"),
    ({**old(), **new(status="bogus")}, "no accepted, superseded or deprecated record declares"),
    (new(target="2020-01-01-gone"), "no ADR record 2020-01-01-gone"),
    ({adr(TWO): rec(extra=["supersedes: " + TWO])}, "itself"),
    ({pdr(ONE): rec(status="superseded"), **new()}, "of the other kind"),
    (old(status="accepted") | new(), "which is not superseded"),
    (old(status="proposed") | new(status="deprecated"), "which is not superseded"),
    (new(status="proposed", target="2020-01-01-gone"), "no ADR record 2020-01-01-gone"),
], ids=["no-successor", "proposed-successor", "bad-status-successor", "missing-id", "itself", "other-kind",
        "accepted-declarer", "deprecated-declarer", "proposed-missing-id"])
def test_a_supersession_that_does_not_add_up_fails_clause_4_alone(tmp_path, files, needle):
    root = repo(tmp_path, files)
    out = fails_only(root, 4, needle)
    assert any(path in out for path in files), out


@pytest.mark.parametrize("files", [
    old() | new(), old() | new(status="deprecated"), old() | new(status="superseded") | {
        "%s/2026-03-03-c.md" % ADR: rec(extra=["supersedes: " + TWO])},
    old(status="accepted") | new(status="proposed"),
    old() | {adr(TWO): rec(extra=["supersedes:", "  - " + ONE])},
], ids=["accepted", "deprecated", "chain", "proposed-draft", "block-list"])
def test_a_supersession_that_adds_up_passes(tmp_path, files):
    passes(repo(tmp_path, files))


# ------------------------------------------------------------------------------------------ no records, cannot tell

def test_check_with_no_records_passes_and_says_so(tmp_path):
    out = passes(repo(tmp_path, {ADR + "/README.md": "x\n"}))
    assert "no decision records exist" in out, out


@pytest.mark.parametrize("config_at_top", [False, True])
def test_check_does_not_report_none_over_a_config_it_did_not_read(tmp_path, config_at_top):
    """#2505's rule on this gesture: no record and an unread nested config is "cannot tell", not "none"."""
    files = {"proj/.sdlc/config.json": "{}", "proj/" + adr(ONE): rec()}
    if config_at_top:
        files[".sdlc/config.json"] = "{}"
    code, out, err = check(repo(tmp_path, files))
    if config_at_top:
        assert code == 0 and "no decision records exist" in out, (code, out, err)
    else:
        assert code == 2 and "was not read" in err, (code, out, err)


@posix_only
def test_a_query_that_reaches_decision_nodes_cites_each_one(tmp_path):
    """#681's `find` and `who` over a graph holding decision nodes: every node is printed with a file."""
    root = repo(tmp_path, {adr(ONE): rec(applies="path:src/a.py"), adr(TWO): rec(applies="everything"),
                           pdr(ONE): rec(applies="feature:voice")})
    registry(root / ".sdlc", "voice")
    write(root, {adr("2026-03-03-c"): rec(applies="path:src/a.py")})          # untracked
    for term in ("src/a.py", "ADR:proj/" + ONE, "Repo:proj", "PDR:proj/" + ONE):
        code, out, err = cli(root, "find", term, "--depth", "3")
        assert code == 0 and "node " in out, (term, code, out, err)
    code, out, err = cli(root, "find", "Feature:proj/voice")
    assert code == 0 and "node Feature " in out, (code, out, err)
    code, out, err = cli(root, "find", "src/a.py", "--depth", "2")
    lines = [line for line in out.splitlines() if line.startswith("node ")]
    assert any(line.startswith("node ADR ") and adr(ONE) + ":" in line and "staleness=committed" in line
               for line in lines), out
    drafted = [line for line in out.splitlines() if "2026-03-03-c.md:" in line]       # its node and its edge
    assert len(drafted) == 2 and all("staleness=uncommitted" in line for line in drafted), out
    code, out, err = cli(root, "who", "ADR:proj/" + ONE)
    assert code == 0, (code, out, err)


@posix_only
def test_a_query_finds_no_repo_node_where_nothing_governs_the_repository(tmp_path):
    """A `Repo` node with no edge would have no line to cite, so none is made."""
    root = repo(tmp_path, {adr(ONE): rec(applies="path:src/a.py")})
    code, out, err = cli(root, "find", "src/a.py")
    assert code == 0 and "node ADR " in out, (code, out, err)          # the record is in the graph all the same
    code, out, err = cli(root, "find", "Repo:proj")
    assert code in (0, 4) and "node Repo" not in out and "unmatched terms: Repo:proj" in out, (code, out, err)


@pytest.mark.parametrize("break_it", ["bad-config", "same-folder", "folder-is-a-file", "leaves-checkout"])
def test_check_cannot_tell_is_not_a_pass(tmp_path, break_it):
    files = {"bad-config": {".sdlc/config.json": "{"},
             "same-folder": {".sdlc/config.json": json.dumps({"product": {"decisions_dir": ADR}})},
             "folder-is-a-file": {ADR: "x\n"}, "leaves-checkout": {}}[break_it]
    root = repo(tmp_path, files)
    if break_it == "leaves-checkout":
        (tmp_path / "elsewhere").mkdir()
        (root / "docs").mkdir()
        (root / "docs" / "product").mkdir()
        (root / PDR).symlink_to(tmp_path / "elsewhere")
    code, out, err = check(root)
    assert code == 2 and "cannot tell" in err and "no decision records" not in out and "Traceback" not in err, (out, err)


def test_check_an_unlistable_folder_or_failing_git_is_cannot_tell(tmp_path, capsys, monkeypatch):
    root = repo(tmp_path, {adr(ONE): rec()})
    real = os.listdir

    def refuse(path="."):
        if str(path).endswith(ADR):
            raise PermissionError(13, "Permission denied")
        return real(path)

    with monkeypatch.context() as patch:
        patch.setattr(os, "listdir", refuse)
        code, out, err = _inproc(capsys, "check", str(root))
    assert code == 2 and "cannot tell" in err and "Permission denied" in err, (out, err)
    (root / ".git" / "index").write_bytes(b"not an index")
    code, out, err = check(root)
    assert code == 2 and "Traceback" not in err, (out, err)


def test_check_url_system_root_says_adrs_not_read(tmp_path):
    url = "https://example.com/org/arch"
    root = repo(tmp_path, {".sdlc/config.json": json.dumps({"architecture": {"system_root": url}}),
                           adr(ONE): "# not read\n"})
    out = passes(root)
    assert "architecture decision records live at %s: not read" % url in out and "no decision records" in out, out


def test_check_needs_no_fcntl_or_store(tmp_path, capsys, monkeypatch):
    root = repo(tmp_path, {adr(ONE): rec()})

    def refuse():
        raise G.Refusal("no fcntl")

    monkeypatch.setattr(G, "_require_fcntl", refuse)
    code, out, err = _inproc(capsys, "check", str(root))
    assert code == 0, (out, err)
    assert not (root / ".sdlc" / "state").exists()


def test_check_runs_no_planted_fsmonitor(tmp_path):
    root = repo(tmp_path, {adr(ONE): rec()})
    mark = tmp_path / "mark"
    hook = tmp_path / "hook.sh"
    hook.write_text("#!/bin/sh\ntouch '%s'\n" % mark)
    hook.chmod(0o755)
    git(root, "config", "core.fsmonitor", str(hook))
    passes(root)
    assert not mark.exists()


def test_check_usage(tmp_path):
    for argv in (["check", "--out", "x"], ["check", "a", "b"], ["check", "-x"]):
        code, _, err = cli(tmp_path, *argv)
        assert code == 2 and "graph.py check" in err, (argv, err)


# ------------------------------------------------------------------------------------------ nodes

def count_files(root):
    """The test's own count, independent of the listing rule under test."""
    return sum(1 for folder in (ADR, PDR) if (root / folder).is_dir()
               for name in os.listdir(root / folder) if not name.startswith(".") and name != "README.md")


def mixed(tmp_path):
    root = repo(tmp_path, {adr(ONE): rec(), adr(TWO): rec(applies="path:gone.py"), ADR + "/notes.md": "x\n",
                           ADR + "/README.md": "x\n", ADR + "/.keep": "", "outside.md": rec(),
                           pdr(ONE): "# none\n", pdr("2026-03-03-c"): rec(applies=None)})
    (root / adr("2026-04-04-link")).symlink_to("../../../outside.md")
    commit(root)
    write(root, {adr("2026-05-05-untracked"): rec()})
    return root


@posix_only
def test_graph_holds_one_node_per_decision_file(tmp_path):
    root = mixed(tmp_path)
    text, frag = built(root, tmp_path)
    assert count_files(root) == 7
    assert len(nodes(frag)) == 7, sorted(nodes(frag))
    assert "decision files: 7  nodes: 7" in text.splitlines(), text
    unplaced = {nid.split("/", 1)[1] for nid, n in nodes(frag).items() if n.get("unplaced")}
    assert unplaced == {TWO, "file/notes.md", ONE, "2026-03-03-c", "2026-04-04-link"}
    governed = {a for a, _ in links(frag, "governs")}
    assert set(nodes(frag)) == governed, "every decision is attached"


@posix_only
def test_misnamed_twin_gets_its_own_node(tmp_path):
    root = repo(tmp_path, {adr(ONE): rec(), "%s/%s" % (ADR, ONE): rec()})
    _, frag = built(root, tmp_path)
    assert set(nodes(frag)) == {"ADR:proj/" + ONE, "ADR:proj/file/" + ONE}


def test_the_name_escape():
    assert hasattr(D, "escaped"), "missing function: decisions.escaped"
    assert D.escaped("a b\u00e9") == "a b\u00e9"
    assert D.escaped("a\nb\x01\\c") == "a\\x0ab\\x01\\\\c"
    assert D.escaped("a\udcff\u200bb") == "a\\xff\\u200bb"


@posix_only
def test_a_control_character_name_builds_escaped(tmp_path):
    root = repo(tmp_path, {ADR + "/a\nclause 9.md": "x\n", ADR + "/b\x01.md": "x\n",
                           adr(ONE): rec(applies='"path:no\x01such"')})
    try:                                                   # a filesystem may refuse bytes that are not UTF-8
        with open(os.path.join(os.fsencode(root / ADR), b"c\xff.md"), "wb") as handle:
            handle.write(b"x\n")
        extra = 1
    except OSError:
        extra = 0
    text, frag = built(root, tmp_path)
    assert len(nodes(frag)) == 3 + extra
    assert "ADR:proj/file/a\\x0aclause 9.md" in nodes(frag)
    assert not links(frag, "governs") & {("ADR:proj/file/a\\x0aclause 9.md", "Repo:proj")}
    code, status, _ = cli(root, "status")
    assert code == 0
    assert [ln for ln in status.splitlines() if "a\\x0aclause 9.md" in ln and ln.startswith("unplaced: ADR ")], status
    code, out, _ = check(root)
    assert code == 1 and "b\\x01.md" in out and "path:no\\x01such" in out and "\x01" not in out, out
    assert not [ln for ln in out.splitlines() if ln.startswith("clause 9")], out


@posix_only
def test_a_very_long_name_is_cut_and_stays_unique(tmp_path):
    names = ["\x01" * 200 + "a", "\x01" * 200 + "b"]
    root = repo(tmp_path, {"%s/%s" % (ADR, name): "x\n" for name in names})
    _, frag = built(root, tmp_path)
    assert len(nodes(frag)) == 2


def test_a_file_hidden_from_the_parser_fails_clause_1(tmp_path, capsys, monkeypatch):
    root = mixed(tmp_path)
    assert hasattr(D, "_parse_file"), "missing function: decisions._parse_file"
    real = D._parse_file
    monkeypatch.setattr(D, "_parse_file", lambda full, name: (None, None) if name == ONE + ".md" else real(full, name))
    code, out, _ = _inproc(capsys, "check", str(root))
    assert code == 1
    assert [ln for ln in out.splitlines() if ln.startswith("clause 1: ADR %s:" % adr(ONE))], out
    if not SUPPORTED:
        return
    out_file = tmp_path / "hidden.json"
    code, text, _ = _inproc(capsys, "build", str(root), "--out", str(out_file))
    assert code == 0, text
    frag = json.loads(out_file.read_bytes())
    assert nodes(frag)["ADR:proj/" + ONE]["unread"] is True
    assert len(nodes(frag)) == count_files(root)
    assert "decision files: 7  nodes: 7" in text.splitlines(), text


@posix_only
def test_unplaced_decision_is_kept_marked_and_listed_by_status(tmp_path):
    many = {adr("2026-01-%02d-x" % day): rec(applies="path:gone.py") for day in range(1, 22)}
    root = repo(tmp_path, many)

    def tree():
        return sorted((str(p), p.stat().st_mtime_ns) for p in root.rglob("*") if ".git" not in p.parts)

    for store in ("absent", "ok"):
        before = tree()
        code, out, err = cli(root, "status")
        assert code == 0 and tree() == before, (out, err)
        assert "state: %s" % store in out and "decision files: 21" in out.splitlines(), out
        assert "  nodes: " not in out, "status builds no graph, so it counts none"
        listed = [ln for ln in out.splitlines() if ln.startswith("unplaced: ")]
        assert len(listed) == 21 and listed[0] == "unplaced: ADR %s (clause 3)" % adr("2026-01-01-x"), out
        _, frag = built(root, tmp_path, store + ".json")
    assert all(n["unplaced"] is True for n in nodes(frag).values())


@posix_only
def test_status_lists_decisions_before_it_gives_up_on_the_store(tmp_path):
    root = repo(tmp_path, {".gitignore": "", adr(ONE): "# x\n"})
    code, out, _ = cli(root, "status")
    assert code == 0 and "state: not ignored" in out and "unplaced: ADR %s (clause 2)" % adr(ONE) in out, out


@posix_only
def test_hostile_records_still_build(tmp_path):
    files = {pdr(ONE): rec(head=("statement: s",)), pdr(TWO): rec(status="final"),
             pdr("2026-03-03-long"): rec(head=("statement: " + "y" * 2001, "must_not: m")),
             pdr("2026-04-04-bom"): "\ufeff" + rec(), adr("2026-05-05-old"): rec(status="superseded"),
             adr("2026-06-06-self"): rec(status="superseded", extra=["supersedes: 2026-06-06-self"]),
             adr("2026-07-07-empty"): rec(status="superseded"),
             adr("2026-08-08-draft"): rec(status="proposed", extra=["supersedes: 2026-07-07-empty"]),
             adr("2026-09-09-target"): rec(status="superseded"),
             adr("2026-10-10-bad"): rec(status="bogus", extra=["supersedes: 2026-09-09-target"]),
             adr("2026-11-11-live"): rec(), adr("2026-12-12-over"): rec(extra=["supersedes: 2026-11-11-live"])}
    _, frag = built(repo(tmp_path, files), tmp_path)
    found = nodes(frag)
    assert "PDR:proj/" + ONE in found, sorted(found)
    assert found["PDR:proj/" + ONE]["incomplete"] is True and "must_not" not in found["PDR:proj/" + ONE]
    assert "status" not in found["PDR:proj/" + TWO] and found["PDR:proj/" + TWO]["incomplete"] is True
    assert found["PDR:proj/2026-03-03-long"]["statement"] == "y" * 2000
    assert found["PDR:proj/2026-04-04-bom"]["incomplete"] is True
    for stem in ("2026-05-05-old", "2026-06-06-self", "2026-07-07-empty", "2026-09-09-target"):
        node = found["ADR:proj/" + stem]
        assert node["no_successor"] is True and "status" not in node, node
    assert not links(frag, "supersedes")                    # a target that is not superseded gets no edge
    assert found["ADR:proj/2026-11-11-live"]["status"] == "accepted"
    assert found["ADR:proj/2026-08-08-draft"]["status"] == "proposed"
    assert "no_successor" not in found["ADR:proj/2026-08-08-draft"]


@posix_only
@pytest.mark.parametrize("declarer,target", [(pdr, adr), (adr, pdr)], ids=["pdr-over-adr", "adr-over-pdr"])
def test_a_cross_kind_supersedes_builds_without_an_edge(tmp_path, declarer, target):
    files = {target(ONE): rec(status="superseded"), declarer(TWO): rec(extra=["supersedes: " + ONE])}
    root = repo(tmp_path, files)
    _, frag = built(root, tmp_path)
    assert not links(frag, "supersedes")
    kind = "ADR" if target is adr else "PDR"
    assert "%s:proj/%s" % (kind, ONE) in nodes(frag), sorted(nodes(frag))
    assert nodes(frag)["%s:proj/%s" % (kind, ONE)]["no_successor"] is True
    fails_only(root, 4, "of the other kind")
    write(root, {declarer(ONE): rec(status="superseded")})          # one stem in both folders: own kind wins
    _, frag = built(root, tmp_path, "g.json")
    mine = "PDR" if declarer is pdr else "ADR"
    assert links(frag, "supersedes") == {("%s:proj/%s" % (mine, TWO), "%s:proj/%s" % (mine, ONE))}
    assert nodes(frag)["%s:proj/%s" % (mine, ONE)]["status"] == "superseded"


@posix_only
def test_governs_and_supersedes_edges(tmp_path):
    files = {"src/b.py": "y = 1\n", "src/notes.txt": "n\n",
             adr(ONE): rec(status="superseded", applies="path:src/a.py"),
             adr(TWO): rec(applies="path:src/*, feature:billing, contract:/v1, kafka", extra=["supersedes: " + ONE]),
             pdr(ONE): rec(applies="everything"), pdr(TWO): rec(applies="path:src/link"),
             pdr("2026-03-03-n"): "# none\n"}
    root = repo(tmp_path, files)
    (root / "src" / "link").symlink_to("a.py")
    git(root, "update-index", "--add", "--cacheinfo", "160000,%s,src/sub" % git(root, "rev-parse", "HEAD").strip())
    git(root, "add", "src/link")
    git(root, "commit", "-qm", "links")
    registry(root / ".sdlc", "Billing")
    text, frag = built(root, tmp_path)
    repo_id = "Repo:proj"
    two = "ADR:proj/" + TWO
    assert {b for a, b in links(frag, "governs") if a == two} == {
        "File:proj/src/a.py", "File:proj/src/b.py", "File:proj/src/notes.txt", "Feature:proj/Billing", repo_id}
    assert {b for a, b in links(frag, "governs") if a == "ADR:proj/" + ONE} == {"File:proj/src/a.py"}
    for stem in (ONE, TWO, "2026-03-03-n"):                  # everything, a symlink-only path, nothing declared
        assert {b for a, b in links(frag, "governs") if a == "PDR:proj/" + stem} == {repo_id}
    assert links(frag, "supersedes") == {(two, "ADR:proj/" + ONE)}
    assert {n["id"] for n in frag["nodes"] if n["type"] in ("Repo", "Feature")} == {repo_id, "Feature:proj/Billing"}
    assert nodes(frag)["PDR:proj/" + TWO].get("unplaced") is None, "a fallback to Repo is not unplaced"
    lines = {(e["from"], e["to"]): e["evidence"][0]["line"] for e in frag["edges"]
             if e["type"] in ("governs", "supersedes")}
    assert lines[(two, repo_id)] == 5 and lines[(two, "ADR:proj/" + ONE)] == 6
    assert lines[("PDR:proj/2026-03-03-n", repo_id)] == 1
    assert "decision_component=1" in text and "decision_contract=1" in text, text
    built(root, tmp_path, "again.json")
    assert (tmp_path / "again.json").read_bytes() == (tmp_path / "f.json").read_bytes()


@posix_only
def test_no_records_add_no_node_or_edge(tmp_path):
    text, frag = built(repo(tmp_path, {}), tmp_path)
    assert not nodes(frag, "ADR", "PDR", "Repo", "Feature") and not links(frag, "governs")
    assert "decision files: 0  nodes: 0" in text.splitlines(), text


@posix_only
def test_build_counts_the_decision_nodes_the_graph_holds(tmp_path, capsys, monkeypatch):
    root = repo(tmp_path, {adr(ONE): rec(), adr(TWO): rec()})
    real = G.Graph.assemble

    def drop_one(self, *args):
        fragment = real(self, *args)
        fragment["nodes"] = [n for n in fragment["nodes"] if n["id"] != "ADR:proj/" + ONE]
        fragment["edges"] = [e for e in fragment["edges"] if e["from"] != "ADR:proj/" + ONE]
        return fragment

    monkeypatch.setattr(G.Graph, "assemble", drop_one)
    code, out, _ = _inproc(capsys, "build", str(root))
    assert code == 0 and "decision files: 2  nodes: 1" in out.splitlines(), out


@posix_only
def test_a_build_with_no_graph_claims_no_decision_node(tmp_path, capsys, monkeypatch):
    root = repo(tmp_path, {adr(ONE): rec()})

    def over(self, *args):
        raise G._OverBudget()

    monkeypatch.setattr(G.Graph, "assemble", over)
    code, out, _ = _inproc(capsys, "build", str(root))
    assert code == 3 and "decision files: 1  nodes: none (the graph was not built)" in out.splitlines(), out


@posix_only
def test_build_and_status_report_cannot_tell(tmp_path):
    root = repo(tmp_path, {".sdlc/config.json": "{", adr(ONE): rec()})
    for command in ("build", "status"):
        code, out, err = cli(root, command)
        assert code == 0, (out, err)
        assert [ln for ln in out.splitlines() if ln.startswith("decisions: cannot tell: ")], out
        assert "Traceback" not in err
    assert "nodes: " in cli(root, "build")[1] and "state: ok" in cli(root, "status")[1]
    (root / ".sdlc" / "config.json").write_text("{}")
    write(root, {PDR: "a file\n"})                                   # the other exception class
    for command in ("build", "status"):
        code, out, err = cli(root, command)
        assert code == 0 and "decisions: cannot tell: " in out and "Traceback" not in err, (out, err)
