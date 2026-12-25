"""#2490 slice 2: every goal decision (the local outbox and the tracked store) is in the local graph and attached,
`graph.py check` holds clauses 1 to 3 over them, and `work.py pr` refuses a branch that adds a bad tracked one.

Every test builds a throwaway git repository; none touches a real outbox. Most run the real CLI as a child (the
gesture in docs/knowledge-graph.md); the ones that fault an internal seam call it in this process. A test marked
`pin:` was green before the code and guards what must not change."""
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys

import pytest

import test_decision_link_gate as gate
import test_decision_links as L

F, work = gate.F, gate.work
G, posix_only, repo, write, check, cli, built = L.G, L.posix_only, L.repo, L.write, L.check, L.cli, L.built
LOOP = L.ROOT / "skills" / "sigma-loop" / "scripts"
OUT, STORE = ".sdlc/state/decision-outbox", ".sdlc/decisions"
ONE, TWO, THREE, FOUR = ("20260101T000000-0000000a", "20260102T000000-0000000b", "20260103T000000-0000000c",
                         "20260104T000000-0000000d")
GOAL_FILE = ".sdlc/goals/0001-x.md"
BAD_ISSUE = "please look at the billing thing"


def body(rid, **over):
    """What `decision_record.note` stores."""
    made = {"id": rid, "time": "2026-01-01T00:00:00+00:00", "gesture": "park", "qkind": "unknown", "choice": "park",
            "reason": "", "how": "autonomous", "issue": 12, "learn": False}
    made.update(over)
    return made


def text(rid, **over):
    return json.dumps(body(rid, **over), sort_keys=True, indent=1) + "\n"


def without(rid, key):
    return json.dumps({k: v for k, v in body(rid).items() if k != key})


def at(folder, rid):
    return "%s/%s.json" % (folder, rid)


def archive(*entries):
    return json.dumps({"records": list(entries)})


def reader():
    """The module `graph.py` reads goal decisions with, in this process."""
    module = G._load("decision_record")
    assert hasattr(module, "report"), "missing function: decision_record.report"
    return module


def fails_only(root, clause, *needles):
    out = L.fails_only(root, clause, "clause %d: GoalDecision " % clause, *needles)
    assert not [ln for ln in out.splitlines() if ln.startswith("clause ") and "GoalDecision" not in ln], out
    return out


def passes(root, count):
    """`check` passes and says it judged `count` goal decisions, so a pass is never "nothing was read"."""
    out = L.passes(root)
    assert "goal decisions: %d  faults: 0" % count in out.splitlines(), out
    return out


def decisions(frag):
    return L.nodes(frag, "GoalDecision")


def node_id(rid):
    return "GoalDecision:proj/" + rid


def held(root, tmp_path, rid, clause, shown, name="held.json"):
    """The faulted record is still one marked node, and `build` and `status` list it."""
    out, frag = built(root, tmp_path, name)
    node = decisions(frag)[node_id(rid)]
    assert node["unplaced"] is True and node.get("unread", False) is (clause == 1), node
    line = "unplaced: GoalDecision %s (clause %d)" % (shown, clause)
    code, status, err = cli(root, "status")
    assert code == 0 and line in status.splitlines() and line in out.splitlines(), (status, out, err)
    return out, frag


# ------------------------------------------------------------------------------------------ clause 1

@posix_only
@pytest.mark.parametrize("kind", ["symlink", "directory", "oversize", "truncated", "not-an-object", "too-deep",
                                  "not-utf-8"])
def test_clause_1_unreadable_file_is_named_and_kept(tmp_path, kind):
    path = at(OUT, ONE)
    root = repo(tmp_path, {"elsewhere.json": text(ONE), at(OUT, TWO): text(TWO)})
    entry = root / path
    if kind == "symlink":
        entry.symlink_to("../../../elsewhere.json")
    elif kind == "directory":
        entry.mkdir()
    else:
        write(root, {path: {"oversize": text(ONE) + " " * (1024 * 1024), "truncated": text(ONE)[:40],
                            "not-an-object": "[1]", "too-deep": "[" * 200000,
                            "not-utf-8": text(ONE).encode() + b"\xff"}[kind]})
    fails_only(root, 1, path)
    out, frag = held(root, tmp_path, ONE, 1, path)
    assert "goal decisions: 2  nodes: 2" in out.splitlines(), out
    assert decisions(frag)[node_id(ONE)]["incomplete"] is True
    shutil.rmtree(entry) if kind == "directory" else entry.unlink()
    write(root, {path: text(ONE)})
    passes(root, 2)


@posix_only
def test_clause_1_id_differs_from_file_name(tmp_path):
    root = repo(tmp_path, {at(OUT, ONE): text(TWO)})
    fails_only(root, 1, at(OUT, ONE), "file name")
    held(root, tmp_path, ONE, 1, at(OUT, ONE))
    write(root, {at(OUT, ONE): without(ONE, "id")})
    fails_only(root, 1, at(OUT, ONE), "file name")
    write(root, {at(OUT, ONE): text(ONE)})
    passes(root, 1)


@posix_only
@pytest.mark.parametrize("how", ["robot", "Human", None, ["human"], 1])
def test_clause_1_bad_how(tmp_path, how):
    root = repo(tmp_path, {at(OUT, ONE): text(ONE, how=how)})
    fails_only(root, 1, at(OUT, ONE), "how")
    held(root, tmp_path, ONE, 1, at(OUT, ONE))
    for good in ("autonomous", "human", "imported"):
        write(root, {at(OUT, ONE): text(ONE, how=good)})
        passes(root, 1)


@posix_only
@pytest.mark.parametrize("bad", ["[]", '{"records": {}}', '{"records": [', "{}"])
def test_clause_1_unreadable_archive(tmp_path, bad):
    path = STORE + "/archive-2025.json"
    root = repo(tmp_path, {path: bad, at(OUT, TWO): text(TWO)})
    fails_only(root, 1, path)
    out, _ = held(root, tmp_path, "archive-2025.json", 1, path)
    assert "goal decisions: 2  nodes: 2" in out.splitlines(), out
    write(root, {path: archive(body(ONE))})
    passes(root, 2)


@posix_only
@pytest.mark.parametrize("entry", ["prose", {"id": "nope", "how": "human", "issue": 1}, {"how": "human"}, None])
def test_clause_1_unreadable_archive_entry(tmp_path, entry):
    path = STORE + "/archive-2025.json"
    root = repo(tmp_path, {path: archive(body(ONE), entry, body(TWO))})
    fails_only(root, 1, path + "/file/1")
    out, _ = held(root, tmp_path, "archive-2025.json/file/1", 1, path + "/file/1")
    assert "goal decisions: 3  nodes: 3" in out.splitlines(), out
    write(root, {path: archive(body(ONE), body(TWO))})
    passes(root, 2)


@posix_only
def test_unrecognised_file_name_never_reaches_output(tmp_path):
    odd = "why we fired billing.json"
    root = repo(tmp_path, {at(OUT, ONE): text(ONE), OUT + "/" + odd: text(ONE), STORE + "/" + odd: text(ONE),
                           STORE + "/archive-billing.json": archive(body(TWO)),
                           OUT + "/_index.json": "{", OUT + "/notes.txt": "x\n"})
    out = fails_only(root, 1, OUT + "/<unrecognised:", STORE + "/<unrecognised:")
    assert len([ln for ln in out.splitlines() if ln.startswith("clause 1: ")]) == 3, out
    shown, frag = built(root, tmp_path)
    assert "goal decisions: 4  nodes: 4" in shown.splitlines(), shown
    mine = [key for key in decisions(frag) if key.startswith(node_id("file/"))]
    code = hashlib.sha256((OUT + "/" + odd).encode()).hexdigest()[:16]
    assert len(mine) == 3 and node_id("file/" + code) in mine, mine
    assert not [pair for pair in L.links(frag, "governs") | L.links(frag, "decided_in") if pair[0] in mine]
    for said in (out, shown, cli(root, "status")[1], cli(root, "find", "Repo:proj", "--depth", "3")[1]):
        assert "billing" not in said, said
    kept = [n for n in frag["nodes"] if n["type"] != "File"]          # a tracked file is a File node, as any other
    assert "billing" not in json.dumps([kept, frag["edges"]])


def test_clause_1_symlink_is_named_where_open_cannot_refuse_one(tmp_path, capsys, monkeypatch):
    """Windows has no `O_NOFOLLOW`: only the check made before the open sees the link there."""
    root = repo(tmp_path, {"elsewhere.json": text(ONE), at(OUT, TWO): text(TWO)})
    (root / at(OUT, ONE)).symlink_to("../../../elsewhere.json")
    monkeypatch.delattr(os, "O_NOFOLLOW", raising=False)
    code, out, err = L._inproc(capsys, "check", str(root))
    assert code == 1 and "clause 1: GoalDecision %s: not read as a record: not a regular file" % at(OUT, ONE) in out, (
        out, err)


# ------------------------------------------------------------------------------------------ clause 2

@posix_only
@pytest.mark.parametrize("issue", [BAD_ISSUE, "owner/repo#1", True, 0, -1, 1.5, [], 10 ** 10, "", "#012", "012", "12\n",
                                   "0001-x y", "goals/0001-x", "notes/0001-x.md", "0001-" + "a" * 81, "missing"])
def test_clause_2_unusable_issue(tmp_path, issue):
    root = repo(tmp_path, {at(OUT, ONE): without(ONE, "issue") if issue == "missing" else text(ONE, issue=issue)})
    fails_only(root, 2, at(OUT, ONE))
    _, frag = held(root, tmp_path, ONE, 2, at(OUT, ONE))
    assert L.links(frag, "governs") == {(node_id(ONE), "Repo:proj")} and not L.links(frag, "decided_in")
    write(root, {at(OUT, ONE): text(ONE)})
    passes(root, 1)


FORMS = {"int": (12, "12"), "text": ("12", "12"), "hash": ("#12", "12"), "id": ("0001-x", "0001-x"),
         "file": ("0001-x.md", "0001-x"), "path": (GOAL_FILE, "0001-x")}


@posix_only
@pytest.mark.parametrize("form", sorted(FORMS) + ["absolute"])
def test_issue_forms_from_real_writers_are_normalised(tmp_path, form):
    root = repo(tmp_path, {GOAL_FILE: "x\n"})
    given, wanted = FORMS.get(form) or (str(root / GOAL_FILE), "0001-x")
    writer = L._load(LOOP / "decision_record.py", "real_writer_2490")
    made = writer.log(str(root / ".sdlc"), "park", given, "park", "why")
    assert made["id"] and not made["error"], made
    done = subprocess.run([sys.executable, str(LOOP / "decisions.py"), "record", str(given), "--choice", "c", "--sdlc",
                           str(root / ".sdlc")], cwd=str(root), capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    passes(root, 2)
    _, frag = built(root, tmp_path)
    assert {b for _, b in L.links(frag, "decided_in")} == {"Goal:proj#" + wanted} and len(decisions(frag)) == 2
    assert not L.links(frag, "governs")


@posix_only
def test_null_issue_is_repository_level_and_placed(tmp_path):
    root = repo(tmp_path, {at(OUT, ONE): text(ONE, issue=None)})
    passes(root, 1)
    out, frag = built(root, tmp_path)
    assert "unplaced" not in decisions(frag)[node_id(ONE)] and "unplaced:" not in out, out
    assert L.links(frag, "governs") == {(node_id(ONE), "Repo:proj")} and not L.links(frag, "decided_in")


# ------------------------------------------------------------------------------------------ clause 3

@posix_only
@pytest.mark.parametrize("issue", ["0001-x", "0001"])
def test_clause_3_missing_local_goal(tmp_path, issue):
    root = repo(tmp_path, {at(OUT, ONE): text(ONE, issue=issue)})
    out = fails_only(root, 3, at(OUT, ONE))
    assert issue + " " not in out and issue + "\n" not in out, "a fault never quotes the record"
    _, frag = held(root, tmp_path, ONE, 3, at(OUT, ONE))
    assert not L.nodes(frag, "Goal") and L.links(frag, "governs") == {(node_id(ONE), "Repo:proj")}
    wt = root / ".sdlc" / "work" / "1"
    L.git(root, "worktree", "add", "-q", "-b", "sdlc/1", str(wt))
    write(wt, {".sdlc/goals/%s.md" % issue: "x\n"})                  # the goal file is only on the branch
    passes(wt, 1)
    fails_only(root, 3, at(OUT, ONE))
    (wt / (".sdlc/goals/%s.md" % issue)).unlink()
    write(root, {".sdlc/goals/%s.md" % issue: "x\n"})                # and only in the main checkout
    passes(wt, 1)


def test_github_number_is_never_judged(tmp_path):
    passes(repo(tmp_path, {at(OUT, ONE): text(ONE, issue=999999999), at(OUT, TWO): text(TWO, issue="#7"),
                           GOAL_FILE: "x\n"}), 2)


@posix_only
def test_local_goal_id_gets_decided_in_edge(tmp_path):
    root = repo(tmp_path, {GOAL_FILE: "x\n", at(STORE, ONE): text(ONE, issue="0001-x")})
    _, frag = built(root, tmp_path)
    assert L.links(frag, "decided_in") == {(node_id(ONE), "Goal:proj#0001-x")}
    edge = next(e for e in frag["edges"] if e["type"] == "decided_in")
    blob = L.git(root, "hash-object", at(STORE, ONE)).strip()
    (found,) = edge["evidence"]
    assert (found["source"], found["file"], found["line"], found["blob"]) == ("doc", at(STORE, ONE), 1, blob), found
    assert L.nodes(frag, "Goal")["Goal:proj#0001-x"]["name"] == "0001-x"


# ------------------------------------------------------------------------------------------ the graph

@posix_only
def test_unplaced_is_kept_and_listed_by_status(tmp_path):
    root = repo(tmp_path, {at(OUT, ONE): "{", at(OUT, TWO): text(TWO, issue=BAD_ISSUE),
                           at(STORE, THREE): text(THREE, issue="0009-gone"), at(OUT, FOUR): text(FOUR)})
    _, frag = built(root, tmp_path)
    found = decisions(frag)
    assert {key for key, node in found.items() if node.get("unplaced")} == {node_id(r) for r in (ONE, TWO, THREE)}
    code, out, err = cli(root, "status")
    assert code == 0 and "goal decisions: 4" in out.splitlines(), (out, err)
    assert [ln for ln in out.splitlines() if ln.startswith("unplaced: ")] == [
        "unplaced: GoalDecision %s (clause 3)" % at(STORE, THREE),
        "unplaced: GoalDecision %s (clause 1)" % at(OUT, ONE),
        "unplaced: GoalDecision %s (clause 2)" % at(OUT, TWO)], out


@posix_only
def test_node_count_equals_record_count_with_one_hidden(tmp_path, capsys, monkeypatch):
    root = repo(tmp_path, {at(OUT, ONE): text(ONE), at(OUT, TWO): text(TWO), at(STORE, THREE): text(THREE)})
    module = reader()
    real = module._json_object
    monkeypatch.setattr(module, "_json_object", lambda data: None if TWO.encode() in data else real(data))
    code, out, _ = L._inproc(capsys, "build", str(root), "--out", str(tmp_path / "f.json"))
    assert code == 0 and "goal decisions: 3  nodes: 3" in out.splitlines(), out
    found = decisions(json.loads((tmp_path / "f.json").read_bytes()))
    assert set(found) == {node_id(r) for r in (ONE, TWO, THREE)} and found[node_id(TWO)]["unread"] is True
    code, out, _ = L._inproc(capsys, "check", str(root))
    assert code == 1 and L.clauses(out) == {"clause 1"} and at(OUT, TWO) in out, out


@posix_only
def test_one_node_per_id_and_which_copy_wins(tmp_path):
    old, late = STORE + "/archive-2024.json", STORE + "/archive-2025.json"
    root = repo(tmp_path, {at(STORE, ONE): text(ONE, issue=1), old: archive(body(ONE, issue=2)),
                           late: archive(body(ONE, issue=3), body(ONE, issue=5)), at(OUT, ONE): text(ONE, issue=4)})
    for n, gone in enumerate((at(STORE, ONE), old, late, at(OUT, ONE)), 1):
        out, frag = built(root, tmp_path, "%d.json" % n)
        assert "goal decisions: 1  nodes: 1" in out.splitlines(), out
        assert L.links(frag, "decided_in") == {(node_id(ONE), "Goal:proj#%d" % n)}
        (root / gone).unlink()
    write(root, {at(STORE, ONE): text(ONE), at(OUT, ONE): "{"})       # the losing copy is not judged
    passes(root, 1)


def test_large_yearly_archive_is_read(tmp_path):
    entries = [body("20250101T%06d-0000000a" % n, reason="r" * 300) for n in range(4000)]
    root = repo(tmp_path, {STORE + "/archive-2025.json": archive(*entries)})
    assert (root / STORE / "archive-2025.json").stat().st_size > 1024 * 1024
    passes(root, 4000)


@posix_only
def test_fragment_with_every_fault_validates(tmp_path):
    ids = ["202602%02dT000000-0000000a" % n for n in range(1, 12)]
    files = {at(OUT, ids[0]): "{", at(OUT, ids[1]): text(ONE), at(OUT, ids[2]): text(ids[2], how="robot"),
             at(OUT, ids[3]): text(ids[3], issue=BAD_ISSUE), at(OUT, ids[4]): text(ids[4], issue="0009-gone"),
             at(OUT, ids[5]): text(ids[5], time="yesterday"), at(OUT, ids[6]): text(ids[6], time=7),
             at(OUT, ids[7]): without(ids[7], "time"), at(OUT, ids[8]): text(ids[8], time="2026/01/01"),
             OUT + "/odd name.json": "x", STORE + "/archive-2024.json": "[]",
             STORE + "/archive-2025.json": archive("prose", body(ids[9])), at(STORE, ids[10]): text(ids[10])}
    out, frag = built(repo(tmp_path, files), tmp_path)               # `built` runs `sysgraph.py validate`
    found = decisions(frag)
    assert "goal decisions: 14  nodes: 14" in out.splitlines(), out
    assert "how" not in found[node_id(ids[2])] and found[node_id(ids[2])]["incomplete"] is True
    for rid in ids[5:9]:
        assert "date" not in found[node_id(rid)] and "unplaced" not in found[node_id(rid)], found[node_id(rid)]
    assert found[node_id(ids[10])] == {"id": node_id(ids[10]), "type": "GoalDecision", "name": ids[10],
                                       "how": "autonomous", "date": "2026-01-01"}


@posix_only
def test_no_record_text_reaches_the_fragment(tmp_path):
    mark = "ZEBRA"
    more = dict(choice=mark + "c", reason=mark + "r", rule_id=mark, answer=mark, area=mark, gesture=mark, qkind=mark,
                origin={"project": mark})
    root = repo(tmp_path, {at(OUT, ONE): text(ONE, **more), at(OUT, TWO): text(TWO, issue=mark + " said so", **more),
                           at(OUT, THREE): text(THREE, issue="0001-" + mark, **more),
                           at(OUT, FOUR): text(FOUR, how=mark, time=mark, **more)})
    shown, frag = built(root, tmp_path)
    assert len(decisions(frag)) == 4, frag
    code, out, _ = check(root)
    assert code == 1 and L.clauses(out) == {"clause 1", "clause 2", "clause 3"}, out
    for said in (json.dumps(frag), shown, out, cli(root, "status")[1], cli(root, "find", "Repo:proj", "--depth", "3")[1]):
        assert mark not in said, said


@posix_only
def test_tracked_store_is_read_from_the_view_and_outbox_from_main(tmp_path):
    root = repo(tmp_path, {"x.txt": "x\n"})
    wt = root / ".sdlc" / "work" / "1"
    L.git(root, "worktree", "add", "-q", "-b", "sdlc/1", str(wt))
    write(root, {at(OUT, ONE): text(ONE), at(STORE, TWO): text(TWO)})
    write(wt, {at(OUT, THREE): text(THREE), at(STORE, FOUR): text(FOUR)})
    _, frag = built(wt, tmp_path)
    assert set(decisions(frag)) == {node_id(ONE), node_id(FOUR)}
    _, frag = built(root, tmp_path, "g.json")
    assert set(decisions(frag)) == {node_id(ONE), node_id(TWO)}
    write(root, {".sdlc/config.json": json.dumps({"rulebook": {"records": {"store_dir": "kept"}}})})
    write(wt, {"%s/%s.json" % (".sdlc/kept", TWO): text(TWO)})       # `store_dir` is the main checkout's setting
    _, frag = built(wt, tmp_path, "h.json")
    assert set(decisions(frag)) == {node_id(ONE), node_id(TWO)}


# ------------------------------------------------------------------------------------------ cannot tell

def cannot(root, capsys, why, commands=("build", "status")):
    capsys.readouterr()
    code, out, err = L._inproc(capsys, "check", str(root))
    assert code == 2 and "goal decisions: cannot tell: " in err and why in err, (code, out, err)
    assert "no decision records exist" not in out and "Traceback" not in err, (out, err)
    for command in commands if L.SUPPORTED else ():
        code, out, err = L._inproc(capsys, command, str(root))
        assert code == 0, (code, out, err)
        assert [ln for ln in out.splitlines() if ln.startswith("goal decisions: cannot tell: ") and why in ln], out


@pytest.mark.parametrize("case", ["config-not-json", "config-not-an-object", "config-unreadable", "state-link",
                                  "outbox-link", "store-link", "outbox-is-a-file", "unlistable", "goals-unlistable",
                                  "archive-over-bound", "no-memory-reading"])
def test_cannot_tell(tmp_path, capsys, monkeypatch, case):
    root = repo(tmp_path, {STORE + "/archive-2025.json": archive(body(ONE))} if case in (
        "archive-over-bound", "no-memory-reading") else {"elsewhere/x.txt": "x\n"})
    sdlc, why = root / ".sdlc", "symbolic link"
    if case.startswith("config-"):
        why = "config.json"
        (sdlc / "config.json").mkdir(parents=True) if case == "config-unreadable" else write(
            root, {".sdlc/config.json": "{" if case == "config-not-json" else "[]"})
    elif case == "state-link":
        sdlc.mkdir()
        (sdlc / "state").symlink_to("../elsewhere")
    elif case == "outbox-link":
        (sdlc / "state").mkdir(parents=True)
        (sdlc / "state" / "decision-outbox").symlink_to("../../elsewhere")
    elif case == "store-link":
        sdlc.mkdir()
        (sdlc / "decisions").symlink_to("../elsewhere")
    elif case == "outbox-is-a-file":
        write(root, {OUT: "x\n"})
        why = OUT
    elif case in ("unlistable", "goals-unlistable"):
        write(root, {at(OUT, ONE): text(ONE, issue="0001-x"), GOAL_FILE: "x\n"})
        real, why = os.listdir, "Permission denied"
        shut = OUT if case == "unlistable" else ".sdlc/goals"

        def refuse(path="."):
            if str(path).endswith(shut):
                raise PermissionError(13, "Permission denied")
            return real(path)

        monkeypatch.setattr(os, "listdir", refuse)
    elif case == "archive-over-bound":
        why = "memory"
        real_budget = G._budget                                     # only the archive bound shrinks, not the build's
        monkeypatch.setattr(G, "PARSE_COST", real_budget(None) // 10)
    else:
        why = "memory"

        def unread(sample):
            raise G.Refusal("cannot read this machine's memory: test")

        monkeypatch.setattr(G, "_budget", unread)
    # with no memory reading `build` itself refuses, as it did before; with a huge PARSE_COST it is `partial`
    commands = {"no-memory-reading": ("status",), "archive-over-bound": ("status",)}.get(case, ("build", "status"))
    cannot(root, capsys, why, commands)


def test_no_memory_reading_is_needed_without_an_archive(tmp_path, capsys, monkeypatch):
    root = repo(tmp_path, {at(OUT, ONE): text(ONE)})

    def unread(sample):
        raise AssertionError("memory was read")

    monkeypatch.setattr(G, "_budget", unread)
    code, out, err = L._inproc(capsys, "check", str(root))
    assert code == 0 and "goal decisions: 1  faults: 0" in out.splitlines(), (code, out, err)


def test_a_fault_is_still_printed_beside_a_cannot_tell(tmp_path):
    root = repo(tmp_path, {L.adr(L.ONE): L.rec(applies="path:gone.py"), OUT: "a file\n"})
    code, out, err = check(root)
    assert code == 2 and "clause 3: ADR" in out and "goal decisions: cannot tell" in err, (code, out, err)


# ------------------------------------------------------------------------------------------ no records

def test_records_present_never_print_no_records(tmp_path):
    for folder in (OUT, STORE):
        root = repo(tmp_path, {at(folder, ONE): text(ONE)}, folder.rsplit("/", 1)[1])
        out = passes(root, 1)
        assert "no decision records exist" not in out, out


@posix_only
def test_no_records_passes_and_says_so(tmp_path):
    """pin: the slice 1 output, unchanged where there is no goal decision."""
    root = repo(tmp_path, {OUT + "/_index.json": "{}", STORE + "/README.md": "x\n"})
    out = L.passes(root)
    assert out.splitlines() == ["no decision records exist"], out
    shown, frag = built(root, tmp_path)
    assert "goal decisions" not in shown and not decisions(frag), shown
    assert "goal decisions" not in cli(root, "status")[1]


# ------------------------------------------------------------------------------------------ `work.py pr`

def old_and_new(tmp_path, main, branch):
    """A repository with goal records and no ADR or PDR, where the older gate returns early."""
    return F._world(tmp_path, main=main, branch=branch)


def test_work_pr_refuses_a_bad_tracked_record(tmp_path):
    root, sdlc, wt = old_and_new(tmp_path, {}, {at(STORE, ONE): text(ONE, issue=BAD_ISSUE)})
    gate.refused_and_not_pushed(root, sdlc, "clause 2: GoalDecision " + at(STORE, ONE))
    F._apply(wt, {at(STORE, ONE): text(ONE)}, "repair")
    gate.pushed(root, sdlc)


def test_work_pr_refuses_changing_a_tracked_record_into_a_bad_one(tmp_path):
    root, sdlc, wt = old_and_new(tmp_path, {at(STORE, ONE): text(ONE)}, {})
    assert gate.gate(sdlc) is None
    F._apply(wt, {at(STORE, ONE): text(ONE, how="robot")}, "break")
    gate.refused_and_not_pushed(root, sdlc, "clause 1: GoalDecision " + at(STORE, ONE))


def test_work_pr_only_warns_on_an_old_bad_tracked_record(tmp_path, capsys):
    root, sdlc, _wt = old_and_new(tmp_path, {at(STORE, ONE): text(ONE, issue=BAD_ISSUE)}, {at(STORE, TWO): text(TWO)})
    capsys.readouterr()
    gate.pushed(root, sdlc)
    err = capsys.readouterr().err
    assert "warning" in err and "clause 2: GoalDecision " + at(STORE, ONE) in err, err


def test_work_pr_lets_a_fold_move_old_faults_and_refuses_a_new_one(tmp_path, capsys):
    path = STORE + "/archive-2026.json"
    bad = body(ONE, issue=BAD_ISSUE)
    junk = {"id": "nope"}
    root, sdlc, wt = old_and_new(tmp_path, {at(STORE, ONE): json.dumps(bad), path: archive(junk)}, {})
    F._apply(wt, {at(STORE, ONE): None, path: archive(bad, junk)}, "fold")
    capsys.readouterr()
    assert gate.gate(sdlc) is None                                    # the junk entry moved from 0 to 1 too
    err = capsys.readouterr().err
    assert path + "/" + ONE in err and path + "/file/1" in err, err
    F._apply(wt, {path: archive(bad, junk, body(TWO, issue=BAD_ISSUE))}, "add")
    out = gate.gate(sdlc)
    assert out and out.startswith(gate.REFUSED) and TWO in out and ONE not in out and "/file/" not in out, out
    F._apply(wt, {path: archive(bad, junk)}, "take it back")
    gate.pushed(root, sdlc)


def test_work_pr_lets_a_real_fold_move_a_file_with_a_non_standard_name(tmp_path, capsys):
    """`decision_store.archive` also folds a file whose name only starts with a time, and sets its id to the name."""
    import datetime
    odd = "20250101T000000-by-hand"
    root, sdlc, wt = old_and_new(tmp_path, {at(STORE, odd): text(odd), at(STORE, ONE): text(ONE)}, {})
    config = {"rulebook": {"enabled": True, "records": {"enabled": True}}}
    now = datetime.datetime(2026, 1, 2, tzinfo=datetime.timezone.utc)
    folded = L._load(LOOP / "decision_store.py", "real_store_2490").archive(str(wt / ".sdlc"), 180, config, now=now)
    assert folded == 1 and not (wt / at(STORE, odd)).exists()
    F._apply(wt, {}, "fold")
    capsys.readouterr()
    assert gate.gate(sdlc) is None
    assert STORE + "/archive-2025.json/file/0" in capsys.readouterr().err
    path = STORE + "/archive-2025.json"
    entries = json.loads((wt / path).read_text())["records"]
    F._apply(wt, {path: archive(*entries, dict(entries[0], id="20250102T000000-another"))}, "add")
    out = gate.gate(sdlc)
    assert out and "/file/1" in out and "/file/0" not in out, out


def test_work_pr_tells_two_entries_without_an_id_apart(tmp_path):
    path, old = STORE + "/archive-2026.json", {"how": "human", "issue": 1}
    root, sdlc, wt = old_and_new(tmp_path, {path: archive(old)}, {})
    F._apply(wt, {path: archive(old, body(ONE))}, "a good entry")
    assert gate.gate(sdlc) is None
    F._apply(wt, {path: archive(old, {"how": "human", "issue": 2})}, "another entry with no id")
    gate.refused_and_not_pushed(root, sdlc, "clause 1: GoalDecision " + path + "/file/1")


def test_work_pr_refuses_a_store_file_name_that_is_not_utf_8(tmp_path):
    _, sdlc, wt = old_and_new(tmp_path, {at(STORE, ONE): text(ONE)}, {})
    assert gate.gate(sdlc) is None
    F._commit_name(wt, STORE.encode() + b"/caf\xe9.json", "x\n")
    out = gate.gate(sdlc)
    assert out and out.startswith(gate.CANNOT) and "not UTF-8" in out, out


def test_the_merge_base_store_is_read_within_the_size_caps(tmp_path, monkeypatch):
    path = STORE + "/archive-2026.json"
    root = repo(tmp_path, {at(STORE, ONE): text(ONE) + " " * (1024 * 1024), path: archive(body(TWO, issue=BAD_ISSUE))})
    module, asked = reader(), []
    owner = module._decisions()
    real = owner._cat
    monkeypatch.setattr(owner, "_cat", lambda at_root, specs: asked.extend(specs) or real(at_root, specs))

    def faults(bound):
        return module.store_faults_at(str(root), "HEAD", str(root / ".sdlc"), [], lambda: bound)

    assert faults(1 << 20) == {(1, ONE), (2, TWO)}
    assert L.git(root, "rev-parse", "HEAD:" + at(STORE, ONE)).strip() not in asked, "an oversize blob was read"
    with pytest.raises(module.CannotTell, match="memory"):
        faults(10)


def test_work_pr_refuses_the_same_id_failing_another_clause(tmp_path):
    path = STORE + "/archive-2026.json"
    root, sdlc, wt = old_and_new(tmp_path, {path: archive(body(ONE, issue=BAD_ISSUE))}, {})
    assert gate.gate(sdlc) is None
    F._apply(wt, {path: archive(body(ONE, how="robot"))}, "worse")
    gate.refused_and_not_pushed(root, sdlc, "clause 1: GoalDecision " + path)


def test_work_pr_cannot_tell_refuses_only_a_branch_that_touches_the_store(tmp_path, capsys):
    _, sdlc, wt = old_and_new(tmp_path, {"elsewhere/x.txt": "x\n"}, {})
    shutil.rmtree(wt / STORE, ignore_errors=True)
    (wt / ".sdlc").mkdir(exist_ok=True)
    (wt / STORE).symlink_to("../elsewhere")                           # not committed: the branch does not touch it
    capsys.readouterr()
    assert gate.gate(sdlc) is None
    assert "cannot tell" in capsys.readouterr().err
    F._apply(wt, {}, "commit the link")
    out = gate.gate(sdlc)
    assert out and out.startswith(gate.CANNOT) and out.endswith(F.TAIL), out


def test_work_pr_costs_no_run_call_without_a_tracked_record(tmp_path):
    """pin: a repository with no tracked goal record pays nothing."""
    _, sdlc, _wt = old_and_new(tmp_path, {STORE + "/README.md": "x\n"}, {})
    calls = []
    assert gate.gate(sdlc, F._runner(calls=calls)) is None and calls == [], calls


def test_work_pr_accepts_a_goal_file_only_on_the_branch(tmp_path):
    root, sdlc, wt = old_and_new(tmp_path, {}, {at(STORE, ONE): text(ONE, issue="0002-y")})
    gate.refused_and_not_pushed(root, sdlc, "clause 3: GoalDecision " + at(STORE, ONE))
    F._apply(wt, {".sdlc/goals/0002-y.md": "x\n"}, "goal")
    gate.pushed(root, sdlc)


def test_work_pr_never_blocks_on_a_local_record(tmp_path, capsys):
    """pin: the gate never reads the outbox, beside a tracked record or alone."""
    root, sdlc, wt = old_and_new(tmp_path, {}, {at(STORE, TWO): text(TWO)})
    write(root, {at(OUT, ONE): text(ONE, issue=BAD_ISSUE)})
    write(wt, {at(OUT, ONE): text(ONE, issue=BAD_ISSUE)})
    capsys.readouterr()
    gate.pushed(root, sdlc)
    assert ONE not in capsys.readouterr().err


def test_renamed_governed_file_names_no_goal_decision(tmp_path):
    """pin: slice 1 names the ADR; a goal decision governs no file, so a rename never faults one."""
    record = gate.ONE
    root, sdlc, wt = F._world(tmp_path, main={"src/a.py": "x = 1\n", record: gate.rec(applies="path:src/a.py"),
                                              at(STORE, ONE): text(ONE)})
    F._git(wt, "mv", "src/a.py", "src/b.py")
    F._apply(wt, {}, "rename")
    code, out, err = check(wt)
    assert code == 1 and "clause 3: ADR " + record in out and "clause 3: GoalDecision" not in out, (out, err)
    gate.pushed(root, sdlc)


# ------------------------------------------------------------------------------------------ query

@posix_only
def test_query_reports_untracked_record_citation(tmp_path):
    root = repo(tmp_path, {at(OUT, ONE): text(ONE), at(STORE, TWO): text(TWO), at(OUT, THREE): "{"})
    code, out, err = cli(root, "find", node_id(ONE), "--depth", "2")
    assert code == 0, (code, out, err)
    lines = [line for line in out.splitlines() if line.startswith(("node ", "edge "))]
    mine = [line for line in lines if at(OUT, ONE) + ":1" in line]
    assert len(mine) >= 2 and all("staleness=uncommitted" in line for line in mine), out      # its node and its edge
    assert [ln for ln in lines if ln.startswith("node GoalDecision " + TWO) and "staleness=committed" in ln], out
    code, out, err = cli(root, "find", "12")                          # the goal, though no plan names it
    assert code == 0 and "node Goal goal #12" in out, (code, out, err)
    code, out, err = cli(root, "find", node_id(THREE))
    assert code == 0 and "staleness=unread" in out, (code, out, err)
