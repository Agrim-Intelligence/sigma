"""Bounded, cited questions on the local graph: `sysgraph.py query` and `graph.py find|who|why|history` (#681).

Every test builds a throwaway git repository. On a host with no `fcntl` the graph refuses to build, and each
test that needs a build asserts that refusal instead (`posix_only`, as in test_graph.py).
"""
import importlib.util
import json
import os
import pathlib
import re
import shlex
import subprocess
import sys

import pytest

from test_graph import G, commit, git, posix_only, repo, write

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "skills" / "sigma-kg" / "scripts"
SYSGRAPH, GRAPH, KG = SCRIPTS / "sysgraph.py", SCRIPTS / "graph.py", SCRIPTS / "kg.py"
QUERY = SCRIPTS / "graph_query.py"
DOC = ROOT / "docs" / "knowledge-graph.md"
IGNORE = ".sdlc/state/\n.sdlc/knowledge/\n"
NONSENSE = "zzz_no_such_thing_zzz"


def Q():
    assert QUERY.is_file(), "no graph_query.py"
    spec = importlib.util.spec_from_file_location("sigma_graph_query_under_test", QUERY)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run(script, root, *args, env=None):
    return subprocess.run([sys.executable, str(script), *args], cwd=str(root), capture_output=True, text=True,
                          env={**os.environ, **(env or {})}, timeout=180)


def query(root, *seeds, flags=(), code=0, env=None):
    done = run(SYSGRAPH, root, "query", "--seeds", *seeds, *flags, env=env)
    assert done.returncode == code, (done.returncode, done.stdout, done.stderr)
    return json.loads(done.stdout)


def verb(root, name, *args, code=0):
    done = run(GRAPH, root, name, *args)
    assert done.returncode == code, (done.returncode, done.stdout, done.stderr)
    return done.stdout


def gaps(root):
    path = root / ".sdlc" / "knowledge" / "gaps.md"
    if not path.exists():
        return []
    return [ln[2:] for ln in path.read_text().splitlines() if ln.startswith("- ")]


def ids(answer):
    return [node["id"].split(":", 1)[1] for node in answer["nodes"]]


def pairs(answer, etype):
    return {(e["from"].split(":", 1)[1], e["to"].split(":", 1)[1]) for e in answer["edges"] if e["type"] == etype}


# a chain a.py <- b.py <- c.py <- d.py, and a common module every one of many files imports
CHAIN = {"a.py": "def one():\n    return 1\n", "b.py": "import a\n", "c.py": "import b\n", "d.py": "import c\n",
         "common.py": "X = 1\n", "rare.py": "Y = 1\n", "uses_rare.py": "import rare\n",
         **{"u%02d.py" % n: "import common\n" for n in range(30)}}


@posix_only
def test_query_stays_within_depth_and_budget_and_counts_cuts(tmp_path):
    root = repo(tmp_path, CHAIN, ignore=IGNORE)
    zero = query(root, "a.py", flags=("--depth", "0"))
    assert ids(zero) == ["proj/a.py"] and zero["edges"] == [] and zero["cut"] == {"nodes": 0, "edges": 0}
    one = query(root, "a.py", flags=("--depth", "1"))
    assert set(ids(one)) == {"proj/a.py", "proj/b.py", "proj/a.py::one"}
    assert set(ids(query(root, "a.py"))) == {"proj/a.py", "proj/b.py", "proj/c.py", "proj/a.py::one"}  # default 2

    full = query(root, "common.py", flags=("--depth", "1", "--budget", "500"))
    assert len(full["nodes"]) == 31 and len(full["edges"]) == 30
    cut = query(root, "common.py", flags=("--depth", "1", "--budget", "5"))
    assert len(cut["nodes"]) == 5 and cut["cut"] == {"nodes": 26, "edges": 26}
    kept = {n["id"] for n in cut["nodes"]}
    assert all(e["from"] in kept and e["to"] in kept for e in cut["edges"])

    # a very common seed cannot starve a rare one
    both = query(root, "common.py", "rare.py", flags=("--depth", "1", "--budget", "4"))
    assert {"proj/rare.py", "proj/uses_rare.py", "proj/common.py"} <= set(ids(both))
    assert len(both["nodes"]) == 4


@posix_only
def test_a_node_reached_only_by_contains_is_taken_last(tmp_path):
    root = repo(tmp_path, {"lib.py": "def add():\n    pass\n", ".sdlc/plans/7.md": "## Files\n\n- `lib.py`\n"},
                ignore=IGNORE)
    assert ids(query(root, "lib.py", flags=("--depth", "1", "--budget", "2"))) == ["proj/lib.py", "proj#7"]


def test_matches_come_back_sorted():
    nodes = {i: {"id": i, "type": "File", "name": i[len("File:p/"):]} for i in ("File:p/d%d/x.py" % n for n in range(40))}
    assert Q().match(nodes, "x.py") == (sorted(nodes), False)


@posix_only
def test_query_rejects_out_of_range_limits(tmp_path):
    root = repo(tmp_path, {"a.py": "x = 1\n"}, ignore=IGNORE)
    bad = [("--depth", "7"), ("--depth", "-1"), ("--depth", "x"), ("--depth", "1.5"), ("--depth", "\u00b2"),
           ("--budget", "0"), ("--budget", "501"), ("--budget", "99999999999"), ("--budget",), ("--nope",)]
    for flags in bad:
        done = run(SYSGRAPH, root, "query", "--seeds", "a.py", *flags)
        assert done.returncode == 2 and done.stdout == "" and "usage" in done.stderr, (flags, done.stderr)
    for flags in (("--depth", "6"), ("--budget", "500"), ("--depth", "0"), ("--budget", "1")):
        query(root, "a.py", flags=flags)
    for args in (("query", "--seeds"), ("query",), ("query", "--seeds", *["a.py"] * 21),
                 ("query", "--seeds", "\x01\u200b")):
        done = run(SYSGRAPH, root, *args)
        assert done.returncode == 2 and done.stdout == "", (args, done.stdout, done.stderr)
    query(root, *["a.py"] * 20)
    done = run(GRAPH, root, "who", "a.py", "--depth", "1")          # who is always depth 1
    assert done.returncode == 2 and done.stdout == ""
    for name in ("why", "history"):
        for flags in (("--depth", "1"), ("--budget", "1")):
            assert run(GRAPH, root, name, "a.py", *flags).returncode == 2
    plain = tmp_path / "plain"
    plain.mkdir()
    for name in ("find", "why", "history"):
        done = run(GRAPH, plain, name, "a")
        assert done.returncode == 2 and "not a git checkout" in done.stderr
    assert gaps(root) == []


PLAN = "## Files\n\n- `lib.py`\n- `use.py`\n"
RESEARCH = ("## Reuse\n\n| ID | Capability | Decision | Evidence | Reason |\n| --- | --- | --- | --- | --- |\n"
            "| RU-1 | adding | reuse | `lib.py:1-2` | |\n")
CITED = {"lib.py": "def add(a, b):\n    return a + b\n", "use.py": "import lib\n", "notes.md": "n\n",
         ".sdlc/plans/7.md": PLAN, ".sdlc/research/7.md": RESEARCH}


@posix_only
def test_every_node_and_edge_has_evidence_and_staleness(tmp_path):
    root = repo(tmp_path, CITED, ignore=IGNORE)
    answer = query(root, "lib.py", "notes.md")
    assert re.fullmatch(r"2026-01-02T03:04:05Z", answer["as_of"])

    def check(answer):
        assert answer["nodes"] and answer["edges"]
        for item in answer["nodes"] + [ev for e in answer["edges"] for ev in e["evidence"]]:
            assert item["file"] and type(item["line"]) is int and item["line"] >= 1, item
            assert item["confidence"] in ("exact", "resolved"), item
            assert item["source"] in ("static", "doc"), item
            assert item["staleness"] in ("committed", "uncommitted", "unread"), item
            assert (item.get("note") == "recorded, not re-verified") == (item["source"] == "doc"), item
        assert all(e["evidence"] and e["evidence_cut"] == 0 for e in answer["edges"])
        return {n["id"].split(":", 1)[1]: n for n in answer["nodes"]}

    nodes = check(answer)
    assert (nodes["proj/lib.py"]["file"], nodes["proj/lib.py"]["line"]) == ("lib.py", 1)
    assert (nodes["proj/lib.py::add"]["file"], nodes["proj/lib.py::add"]["line"]) == ("lib.py", 1)
    assert nodes["proj#7"]["issue"] == 7 and nodes["proj#7"]["file"].startswith(".sdlc/")
    assert {n["staleness"] for n in nodes.values()} == {"committed"}

    write(root, {"lib.py": "def add(a, b):\n    return b + a\n", "notes.md": "changed\n", "new.py": "import lib\n"})
    git(root, "add", "new.py")
    answer = query(root, "lib.py", "notes.md")
    nodes = check(answer)
    assert nodes["proj/lib.py"]["staleness"] == "uncommitted"
    assert nodes["proj/notes.md"]["staleness"] == "uncommitted"          # not a parsed file
    assert nodes["proj/use.py"]["staleness"] == "committed"
    assert nodes["proj/new.py"]["staleness"] == "uncommitted"            # in the index, not in HEAD
    stale = {(e["type"], ev["file"]): ev["staleness"] for e in answer["edges"] for ev in e["evidence"]}
    assert stale[("contains", "lib.py")] == "uncommitted" and stale[("imports", "use.py")] == "committed"


@posix_only
def test_seed_match_tiers(tmp_path):
    files = {"pkg/Thing.py": "class Box:\n    def open(self):\n        pass\n", "other/thing.txt": "t\n",
             "deep/open.py": "x = 1\n", "add.py": "def helper():\n    pass\n", "m.py": "def add():\n    pass\n",
             "x/m.py": "y = 1\n", ".sdlc/plans/681.md": "## Files\n\n- `m.py`\n"}
    root = repo(tmp_path, files, ignore=IGNORE)

    def matched(seed):
        return sorted(ids(query(root, seed, flags=("--depth", "0", "--budget", "500"), code=0)))

    assert matched("add.py") == ["proj/add.py"]                                   # exact path
    assert matched("File:proj/add.py") == ["proj/add.py"]                         # exact id
    assert matched("m.py") == ["proj/m.py"]                        # the exact path, not every file of that name
    assert matched("add") == ["proj/add.py", "proj/m.py::add"]                    # stem and qualname
    assert matched("Thing.py") == ["proj/pkg/Thing.py"]                           # basename
    assert matched("Box.open") == ["proj/pkg/Thing.py::Box.open"]                 # qualname
    assert matched("open") == ["proj/deep/open.py", "proj/pkg/Thing.py::Box.open"]  # last part of qualname
    assert matched("681") == ["proj#681", "proj/.sdlc/plans/681.md"]              # goal number, and a stem
    assert matched("#681") == ["proj#681"]
    assert matched("thing") == ["proj/other/thing.txt"]                           # exact case wins for this seed
    assert matched("THING") == ["proj/other/thing.txt", "proj/pkg/Thing.py"]      # ignoring case, all kept
    assert matched("PKG/thing.PY") == ["proj/pkg/Thing.py"]
    assert query(root, "hin", flags=("--depth", "0"))["nodes"] == []              # no substring match
    # each seed is matched on its own: a first-tier hit does not stop another seed's later tier
    assert sorted(ids(query(root, "add.py", "Box.open", flags=("--depth", "0")))) == \
        ["proj/add.py", "proj/pkg/Thing.py::Box.open"]
    before = gaps(root)                                  # "hin" matched nothing and was logged
    mixed = query(root, "add.py", "nothing_here", flags=("--depth", "0"))
    assert mixed["unmatched_seeds"] == ["nothing_here"] and mixed["gap"] is None and gaps(root) == before
    # a match found only by ignoring case needs -i on the printed check
    assert " -i " in query(root, "THING")["check"][0] and " -i " not in query(root, "thing")["check"][0]


@posix_only
def test_no_match_logs_one_gap_and_returns_empty(tmp_path):
    root = repo(tmp_path, {"a.py": "x = 1\n"}, ignore=IGNORE)
    answer = query(root, NONSENSE)
    assert answer["nodes"] == [] and answer["edges"] == [] and answer["gap"] == "recorded"
    assert answer["unmatched_seeds"] == [NONSENSE]
    line = "graph query found no node for: " + NONSENSE
    assert gaps(root) == [line]
    assert query(root, NONSENSE)["gap"] == "recorded" and gaps(root) == [line]   # already known: still one
    argv = shlex.split(answer["gap_list"])
    assert argv[1:] == [str(KG), "gap", "list", str(root.resolve() / ".sdlc")]
    listed = subprocess.run([sys.executable] + argv[1:], capture_output=True, text=True, cwd=str(tmp_path))
    assert line in listed.stdout
    for name in ("find", "who"):
        out = verb(root, name, "nothing_" + name)
        assert "gap: recorded" in out and "graph query found no node for: nothing_" + name in gaps(root)[-1]
    assert len(gaps(root)) == 3
    # a worktree's miss lands in the main checkout
    git(root, "worktree", "add", "-q", str(tmp_path / "wt"))
    query(tmp_path / "wt", "from_the_worktree")
    assert len(gaps(root)) == 4 and not (tmp_path / "wt" / ".sdlc" / "knowledge").exists()


@posix_only
def test_an_unread_file_reads_unread_and_logs_no_gap(tmp_path, capsys, monkeypatch):
    """The read itself is made to fail, so this holds for a user who can read every file."""
    root = repo(tmp_path, {"a.py": "x = 1\n", "locked.py": "def hidden():\n    pass\n"}, ignore=IGNORE)
    real = G._read

    failed = []

    def refuse(top, path, size):                    # the build's read fails; a later read would succeed
        if path == "locked.py" and len(failed) < 1:
            failed.append(path)
            raise OSError("no")
        return real(top, path, size)

    monkeypatch.setattr(G, "_read", refuse)

    def ask(seed):
        capsys.readouterr()
        assert Q().main("query", ["--seeds", seed, "--dir", str(root)], G) == 0
        return json.loads(capsys.readouterr().out)

    answer = ask("hidden")
    assert answer["nodes"] == [] and answer["gap"].startswith("not logged: ") and gaps(root) == []
    assert answer["not_indexed"]["files_not_read"] == {"count": 1, "first": ["locked.py"]}
    failed.clear()
    assert ask("locked.py")["nodes"][0]["staleness"] == "unread"


def token():
    return "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"        # built at run time, never in the file


@posix_only
def test_gap_text_is_scrubbed_capped_and_open(tmp_path):
    root = repo(tmp_path, {"a.py": "x = 1\n"}, ignore=IGNORE)
    secret = token()
    for split in ("\x01", "\u200b", "\n", "\u2028", "\t"):
        seed = "look " + secret[:10] + split + secret[10:]
        done = run(SYSGRAPH, root, "query", "--seeds", seed)
        assert done.returncode == 0, done.stderr
        everything = done.stdout + done.stderr + "\n".join(gaps(root))
        assert secret not in everything and secret[10:] not in everything and "REDACTED" in everything, split
    bearer = "Zq9xW8vU7tS6rR5qP4oN3mL2kJ1hG0fE"
    for seed in ("use\nBearer " + bearer, "use\tBearer\t" + bearer):
        done = run(SYSGRAPH, root, "query", "--seeds", seed)
        assert done.returncode == 0 and bearer not in done.stdout + "\n".join(gaps(root)), seed
    # one reading finds the joined token, the other the bearer: neither half of either may show
    seed = "x\nBearer " + bearer + " " + secret[:10] + "\x01" + secret[10:]
    done = run(SYSGRAPH, root, "query", "--seeds", seed)
    everything = done.stdout + "\n".join(gaps(root))
    assert done.returncode == 0 and bearer not in everything and secret[10:] not in everything, everything
    for name, extra in (("find", ()), ("who", ()), ("why", ()), ("history", ())):
        done = run(GRAPH, root, name, secret[:10] + "\x02" + secret[10:], *extra)
        assert secret not in done.stdout + done.stderr and secret[10:] not in done.stdout + done.stderr, name

    path = root / ".sdlc" / "knowledge" / "gaps.md"
    path.unlink()
    long = "q" * 500
    answer = query(root, "[x] a", long, "new\nline")
    assert answer["unmatched_seeds"] == ["[x] a", "q" * 200, "newline"]
    assert gaps(root) == ["graph query found no node for: [x] a, newline, " + "q" * 200]
    listed = run(KG, root, "gap", "list", str(root / ".sdlc"))
    assert "[x] a" in listed.stdout                       # the prefix keeps it open, not read as resolved


@posix_only
@pytest.mark.parametrize("case", ["not_ignored", "symlink", "outside", "not_utf8", "write_fails"])
def test_gap_not_written_when_git_does_not_ignore_it(tmp_path, case):
    root = repo(tmp_path, {"a.py": "x = 1\n"}, ignore=".sdlc/state/\n" if case == "not_ignored" else IGNORE)
    knowledge = root / ".sdlc" / "knowledge"
    outside = tmp_path / "outside"
    outside.mkdir()
    watched, before = None, None
    if case == "symlink":
        knowledge.mkdir(parents=True)
        (knowledge / "gaps.md").symlink_to(knowledge / "elsewhere.md")
        watched, reason = knowledge / "elsewhere.md", "symlink"
    elif case == "outside":
        (root / ".sdlc").mkdir()
        knowledge.symlink_to(outside)
        watched, reason = outside / "gaps.md", "leads outside"
    elif case == "not_utf8":
        knowledge.mkdir(parents=True)
        (knowledge / "gaps.md").write_bytes(b"\xff\xfe\n")
        watched, before, reason = knowledge / "gaps.md", b"\xff\xfe\n", "could not be written"
    elif case == "write_fails":
        (knowledge / "gaps.md").mkdir(parents=True)
        reason = "could not be written"
    else:
        watched, reason = knowledge / "gaps.md", "not ignored"
    done = run(SYSGRAPH, root, "query", "--seeds", NONSENSE)
    assert done.returncode == 4 and done.stderr == "", (done.returncode, done.stdout, done.stderr)
    answer = json.loads(done.stdout)
    assert answer["gap"].startswith("not recorded: ") and reason in answer["gap"], answer["gap"]
    if watched is not None:
        assert (watched.read_bytes() if before else not watched.exists()) == (before or True)
    done = run(GRAPH, root, "find", NONSENSE)
    assert done.returncode == 4 and "gap not recorded: " in done.stdout, done.stdout + done.stderr
    query(root, "a.py")                                      # no gap due: nothing to complain about


@posix_only
def test_partial_build_answers_nothing_and_logs_no_gap(tmp_path, capsys, monkeypatch):
    root = repo(tmp_path, {"a.py": "x = 1\n"}, ignore=IGNORE)
    monkeypatch.setattr(G, "_budget", lambda sample: 1)
    for args in (("query", ["--seeds", NONSENSE]), ("find", [NONSENSE]), ("who", [NONSENSE])):
        capsys.readouterr()
        assert Q().main(args[0], args[1] + ["--dir", str(root)], G) == 3
        got = capsys.readouterr()
        assert got.out == "" and "partial" in got.err
    assert gaps(root) == []


@posix_only
def test_invalid_graph_answers_nothing_and_logs_no_gap(tmp_path, capsys, monkeypatch):
    root = repo(tmp_path, {"a.py": "x = 1\n", "b.py": "import a\n"}, ignore=IGNORE)
    real = G.Graph.fragment

    def broken(self):
        frag = real(self)
        frag["edges"].append({"type": "imports", "from": "File:proj/a.py", "to": "File:proj/b.py", "evidence": []})
        return frag

    monkeypatch.setattr(G.Graph, "fragment", broken)
    for args in (("query", ["--seeds", NONSENSE]), ("who", ["a.py"])):
        capsys.readouterr()
        assert Q().main(args[0], args[1] + ["--dir", str(root)], G) == 1
        got = capsys.readouterr()
        assert got.out == "" and "no evidence" in got.err
    assert gaps(root) == []


@posix_only
def test_same_query_twice_prints_identical_bytes(tmp_path):
    root = repo(tmp_path, {**CHAIN, **CITED}, ignore=IGNORE)
    for seeds in (("common", "a", "lib", "7"), (NONSENSE, "also_nothing")):
        outs = []
        for seed in ("1", "2", "3"):
            done = run(SYSGRAPH, root, "query", "--seeds", *seeds, "--budget", "12",
                       env={"PYTHONHASHSEED": seed})
            assert done.returncode == 0, done.stderr
            outs.append(done.stdout)
        assert outs[0] == outs[1] == outs[2]
    for name in ("find", "who"):
        outs = {run(GRAPH, root, name, "lib.py", "common.py", env={"PYTHONHASHSEED": s}).stdout for s in "123"}
        assert len(outs) == 1
    # one node or edge per line
    text = run(SYSGRAPH, root, "query", "--seeds", "lib.py").stdout
    answer = json.loads(text)
    lines = [ln.strip().rstrip(",") for ln in text.splitlines()]
    rows = [json.loads(ln) for ln in lines if ln.startswith('{"') and ln.endswith("}")]
    assert [r for r in rows if "id" in r] == answer["nodes"]
    assert [r for r in rows if "from" in r] == answer["edges"]


def documented_query():
    found = re.findall(r"^python3 <installed-sigma>/skills/sigma-kg/scripts/sysgraph\.py query --seeds <term>$",
                       DOC.read_text(), re.M)
    assert len(found) == 1, found
    return found[0]


@posix_only
def test_documented_query_gesture_logs_a_gap(tmp_path):
    root = repo(tmp_path, {"a.py": "x = 1\n"}, ignore=IGNORE)
    argv = shlex.split(documented_query().replace("<installed-sigma>", str(ROOT)).replace("<term>", NONSENSE))
    done = subprocess.run([sys.executable] + argv[1:], cwd=str(root), capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    listed = run(KG, root, "gap", "list", str(root / ".sdlc"))
    assert listed.stdout.splitlines() == ["- graph query found no node for: " + NONSENSE]


NINE = ["skills/sigma-doctor/scripts/doctor.py"] + [
    "skills/sigma-loop/scripts/%s.py" % name for name in
    ("applier", "autonomy", "decision_import", "decision_record", "drift_shadow", "label_drain",
     "rule_draft", "rulebook")]


@posix_only
def test_who_lists_the_nine_loaders_of_decision_store_on_a_fresh_copy(tmp_path):
    def listed(*paths):
        out = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z", "--", *paths], check=True,
                             capture_output=True).stdout
        return [p.decode() for p in out.split(b"\0") if p]

    files = listed("skills/**/*.py", "tests/**/*.py", "tests/*.py")
    files += [p for p in listed(".sdlc/plans", ".sdlc/research")
              if b"decision_store.py" in (ROOT / p).read_bytes()]
    root = repo(tmp_path, {p: (ROOT / p).read_bytes() for p in files}, name="sigma", ignore=None)
    write(root, {".gitignore": IGNORE})
    git(root, "add", "-f", "-A")
    commit(root)
    out = verb(root, "who", "decision_store.py")
    lines = out.splitlines()
    for path in NINE:
        assert [ln for ln in lines if re.match(r"%s:[0-9]+  imports  " % re.escape(path), ln)], (path, out)
    assert [ln for ln in lines if ln.startswith("tests/")] and [ln for ln in lines if ln.startswith("goal ")]
    assert "cut: 0 sources" in lines, out


LOADERS = '''\
import importlib.util
import os
import pathlib

HERE = pathlib.Path(__file__).parent


def _one(name):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + ".py"))


def _sibling(skill, name):
    path = HERE.parent / skill / "scripts" / (name + ".py")
    return importlib.util.spec_from_file_location(name, str(path))


def _within(directory, name):
    file_name = name + ".py"
    return importlib.util.spec_from_file_location(name, os.path.join(directory, file_name))


def _joined(name, extra=None):
    return importlib.util.spec_from_file_location("m", location=HERE.joinpath("x", f"{name}.py"))


def _whole(path, name):
    return importlib.util.spec_from_file_location(name, path)


def _either(name, given=None):
    path = given or HERE / (name + ".py")
    return importlib.util.spec_from_file_location(name, path)


def _two(prefix, name):
    return importlib.util.spec_from_file_location(name, HERE / (prefix + name + ".py"))


def _data(name):
    return name


_one("t_one")
_one(name="t_keyword")
_sibling("sigma-loop", "t_sibling")
_within(HERE, "t_within")
_within(name="t_within_kw", directory=HERE)
_joined("t_joined")
_whole("t_whole", "t_whole")
_either("t_either")
_two("t_", "two")
_data("t_data")
_far("t_far")
'''

TARGETS = ["one", "keyword", "sibling", "within", "within_kw", "joined", "whole", "either", "two", "data", "far"]


@posix_only
def test_loader_detection_rules(tmp_path):
    files = {"s/main.py": LOADERS, **{"s/t_%s.py" % n: "x = 1\n" for n in TARGETS},
             # a second file of the same name: unique-stem loaders must not prefer the sibling
             "o/t_sibling.py": "x = 1\n", "o/t_one.py": "x = 1\n",
             # another file's `_one` is not this file's: nothing is followed there
             "s/elsewhere.py": '_one("t_one")\n_far("t_far")\n',
             ".sdlc/config.json": json.dumps({"knowledge_graph": {"loaders": ["_far", "_data"]}})}
    root = repo(tmp_path, files, ignore=IGNORE)
    done = run(GRAPH, root, "build", "--out", str(tmp_path / "f.json"))
    assert done.returncode == 0, done.stdout + done.stderr
    frag = json.loads((tmp_path / "f.json").read_bytes())
    found = {(e["from"].split("/", 1)[1], e["to"].split("/", 1)[1]) for e in frag["edges"] if e["type"] == "imports"
             and not e["to"].endswith(("util", "os", "pathlib"))}
    assert {t for f, t in found if f == "s/main.py"} == \
        {"s/t_%s.py" % n for n in ("one", "keyword", "within", "within_kw", "joined", "far")}
    # `_far` is declared, so it applies repo-wide; `_one` is not
    assert {t for f, t in found if f == "s/elsewhere.py"} == {"s/t_far.py"}
    unresolved = re.search(r"^unresolved: (.*)$", done.stdout, re.M).group(1)
    counts = dict(part.split("=") for part in unresolved.split())
    assert counts["unfollowed_loader"] == "3"                 # _whole, _either, _two
    assert counts["ambiguous_loader"] == "1"                  # _sibling: two t_sibling.py, unique stem only
    out = verb(root, "who", "t_keyword.py")
    assert "unfollowed_loader=3" in out and "not followed: " in out and "_light" in out


@posix_only
def test_methods_and_path_methods_are_not_read_as_loaders_by_name(tmp_path):
    files = {"s/main.py": "import importlib.util, pathlib\nHERE = pathlib.Path(__file__).parent\n\n\n"
             "class K:\n    def _far(self, name):\n"
             "        importlib.util.spec_from_file_location(name, HERE / (name + '.py'))\n\n\n"
             "def _resolved(path):\n"
             "    importlib.util.spec_from_file_location('m', str(pathlib.Path(path).resolve()))\n\n\n"
             "_far('t_far')\n_resolved('t_far')\n",
             "s/t_far.py": "x = 1\n", ".sdlc/config.json": json.dumps({"knowledge_graph": {"loaders": ["_far"]}})}
    root = repo(tmp_path, files, ignore=IGNORE)
    out = verb(root, "who", "t_far.py")
    assert "s/main.py:14  imports  " in out, out          # the method does not take the declared name over
    assert "unfollowed_loader=1" in out, out              # a whole path, however it is tidied, is not a name


@posix_only
def test_loader_facts_keep_the_one_argument_call_shape():
    facts = G._facts_of("py", b'h("x")\ng("a", "b", k="c")\n')
    assert facts["calls"] == [{"name": "h", "arg": "x", "line": 1},
                              {"name": "g", "arg": "a", "line": 2, "args": ["a", "b"], "kw": {"k": "c"}}]


@posix_only
def test_text_verbs_cite_count_cuts_and_print_a_runnable_check(tmp_path):
    many = "".join("_load(\"lib\")\n" for _ in range(11))
    files = {"pkg/lib.py": "def add(a, b):\n    return a + b\n", "pkg/use.py": "def _load(name):\n    import "
             "importlib.util, pathlib\n    importlib.util.spec_from_file_location(name, pathlib.Path(__file__)."
             "parent / (name + '.py'))\n" + many,
             "pkg/plain.py": "import lib\n", ".sdlc/plans/681.md": "## Files\n\n- `pkg/lib.py`\n"}
    root = repo(tmp_path, files, ignore=IGNORE)
    write(root, {"pkg/lib.py": "def add(a, b):\n    return b + a  # add\n"})   # `-S add` needs a new "add"
    git(root, "commit", "-qam", "Fix add order for #681")

    out = verb(root, "who", "pkg/lib.py")
    lines = out.splitlines()
    sources = [ln for ln in lines if re.match(r"(pkg/|goal )", ln)]
    assert [ln.split()[0] for ln in sources] == ["pkg/plain.py:1", "pkg/use.py:4", "goal"]
    assert sources[1].endswith("+10 more"), sources[1]          # 11 call lines, above the 8 the fragment keeps
    assert all("confidence=" in ln and "staleness=" in ln for ln in sources)
    assert "issue #681" in sources[2] and ".sdlc/plans/681.md:3" in sources[2] and \
        "recorded, not re-verified" in sources[2]
    assert "cut: 0 sources" in lines
    cut = verb(root, "who", "pkg/lib.py", "--budget", "1").splitlines()
    assert "cut: 2 sources" in cut and len([ln for ln in cut if re.match(r"(pkg/|goal )", ln)]) == 1

    found = verb(root, "find", "lib.py").splitlines()
    for ln in found:
        if ln.startswith(("node ", "edge ")):
            assert re.search(r"(\S+:[0-9]+|#[0-9]+)", ln) and "confidence=" in ln, ln
    assert any(ln.startswith("edge imports") and ln.endswith("+10 more") for ln in found), found
    assert "cut: 0 nodes, 0 edges" in found
    small = verb(root, "find", "lib.py", "--budget", "1").splitlines()
    assert re.fullmatch(r"cut: [1-9][0-9]* nodes, [1-9][0-9]* edges", [l for l in small if l.startswith("cut: ")][0])

    def checked(out, cwd=root / "pkg"):
        """Run each printed check from a subdirectory, argv from shlex; return all its output."""
        commands = [ln.split(": ", 1)[1] for ln in out.splitlines() if ln.startswith("check: ")]
        assert commands, out
        text = ""
        for command in commands:
            done = subprocess.run(shlex.split(command), capture_output=True, text=True, cwd=str(cwd))
            assert done.returncode == 0, (command, done.stderr)
            text += done.stdout
        return text

    assert "pkg/plain.py:1:import lib" in checked(out)
    assert "pkg/use.py:4:_load(\"lib\")" in checked(verb(root, "find", "lib"))
    assert "pkg/lib.py:1:def add(a, b):" in checked(verb(root, "find", "Function:proj/pkg/lib.py::add"))
    assert "pkg/plain.py:1:import lib" in checked(verb(root, "find", "File:proj/pkg/lib.py"))
    assert "pkg/plain.py:1:import lib" in checked(verb(root, "find", "LIB.PY"))
    checks = query(root, "pkg/lib.py")["check"]
    assert "pkg/plain.py:1:import lib" in checked("\n".join("check: " + c for c in checks))
    assert "pkg/lib.py:1:def add" in checked(verb(root, "why", "add", code=5))
    for seed in ("pkg/lib.py", "lib.py", "681", "#681", "add", "Goal:proj#681", "File:proj/pkg/lib.py",
                 "Function:proj/pkg/lib.py::add"):
        out = verb(root, "history", seed, code=5)
        assert "Fix add order for #681" in checked(out), (seed, out)
    assert "-- pkg/lib.py" in verb(root, "history", "lib.py", code=5)          # the file the name matched
    assert "-- pkg/lib.py" in verb(root, "history", "pkg/lib.py", code=5)
    assert "-F '--grep=#681'" in verb(root, "history", "681", code=5)
    assert " -S add" in verb(root, "history", "add", code=5)


def test_check_terms_keep_file_names_and_strip_what_a_search_cannot_match():
    q = Q()
    grep = lambda term: shlex.split(q.grep_command("/r", term, G.LANGUAGES))[-1]
    for term, want in (("skills/x/lib.py", "lib"), ("lib.PY", "lib"), ("run.sh", "run.sh"), ("a.tsx", "a.tsx"),
                       ("Box.open", "open"), ("pkg/lib.py::Box.open@4", "open"), ("notes.md", "notes.md"),
                       (".gitignore", ".gitignore"), ("#681", "681"), ("/", "/")):
        assert grep(term) == want, term
    assert grep("x.") == "x" and grep("x::") == "x" and grep("add.") == "add"
    for path, want in (("a/data.csv", "data.csv"), ("a/run.sh", "run.sh"), ("a/lib.PY", "lib"),
                       ("a/pkg/__init__.py", "pkg"), ("__init__.py", "__init__")):
        assert q.node_term({"type": "File", "name": path}) == want, path
    log = lambda term: shlex.split(q.history_command("/r", term, G.LANGUAGES))[5:]
    assert log("run.sh") == ["--", ":(glob)**/run.sh"] and log("Box.open") == ["-S", "open"]
    assert log("pkg/lib.py::Box.open@4") == ["-S", "open"] and log("681") == ["-F", "--grep=#681"]
    assert log(".gone") == ["--", ":(glob)**/.gone"] and log("x::") == ["-S", "x"] and log("x.") == ["-S", "x"]


@posix_only
def test_why_and_history_refuse_and_log_nothing(tmp_path):
    root = repo(tmp_path, {"a.py": "x = 1\n"}, ignore=IGNORE)
    out = verb(root, "why", NONSENSE, code=5)
    assert "not answerable: the graph has no decision records (#2490)" in out and "check: git -C " in out
    out = verb(root, "history", NONSENSE, code=5)
    assert "not answerable: the graph has no changed edges (#2491)" in out and "`who`" in out
    assert gaps(root) == [] and not (root / ".sdlc").exists()          # nothing is built either


@posix_only
def test_who_on_a_function_says_calls_are_not_recorded(tmp_path):
    files = {"lib.py": "def add():\n    pass\n", "use.py": "import lib\n", ".sdlc/research/7.md": RESEARCH}
    root = repo(tmp_path, files, ignore=IGNORE)
    out = verb(root, "who", "add")
    lines = out.splitlines()
    assert lines[0] == "calls are not recorded: this does not show who calls add", out
    assert any("importers of the containing file lib.py" in ln and "not necessarily" in ln for ln in lines)
    assert any(ln.startswith("use.py:1  imports  ") for ln in lines)
    assert any(ln.startswith("goal ") and "reused" in ln and "lib.py::add" in ln for ln in lines), out
    assert any(ln.startswith("check: ") for ln in lines)
    assert "calls are not recorded" not in verb(root, "who", "lib.py")


# ---------------------------------------------------------------- review fixes: absence, feedback, checks

def _syntax_error(root):
    write(root, {"broken.py": "def hidden_one():\n    pass\n\n\ndef (:\n"})
    commit(root)


def _removed(root):
    git(root, "update-index", "--skip-worktree", "gone.py")
    (root / "gone.py").unlink()


def _untracked(root):
    write(root, {"new.py": "def hidden_one():\n    pass\n"})


@posix_only
@pytest.mark.parametrize("hide,why", [(_syntax_error, "parse"), (_removed, "skipped"), (_untracked, "untracked")])
def test_partial_data_means_no_gap(tmp_path, hide, why):
    root = repo(tmp_path, {"a.py": "x = 1\n", "gone.py": "def hidden_one():\n    pass\n"} if hide is _removed
                else {"a.py": "x = 1\n"}, ignore=IGNORE)
    hide(root)
    for seed in ("hidden_one", "HIDDEN_ONE"):
        answer = query(root, seed)
        assert answer["nodes"] == [] and answer["gap"].startswith("not logged: ") and why in answer["gap"], answer
        assert "gap_list" not in answer
    out = verb(root, "find", "hidden_one")
    assert "gap not logged: " in out and gaps(root) == []
    if hide is _removed:
        assert answer["not_indexed"]["skipped"] == {"missing": 1}


@posix_only
def test_an_untracked_file_without_the_term_still_logs_the_gap(tmp_path):
    root = repo(tmp_path, {"a.py": "x = 1\n"}, ignore=IGNORE)
    write(root, {"new.py": "def hidden_one():\n    pass\n", "scratch.bin": "nowhere_else\n"})
    assert query(root, "nowhere_else")["gap"] == "recorded"            # not a source file
    assert query(root, "hidden")["gap"] == "recorded"                  # a whole word, not a substring
    assert query(root, "one")["gap"] == "recorded"
    assert query(root, "new.py")["gap"].startswith("not logged: ")     # named, though its text never says so


def _link_to_indexed(root, outside):
    write(root, {"AGENTS.md": "rules\n"})
    (root / "CLAUDE.md").symlink_to("AGENTS.md")
    commit(root)


def _broken_fixture(root, outside):
    write(root, {"tests/fixtures/broken.py": "def (:\n"})
    commit(root)


def _rm_uncommitted(root, outside):
    write(root, {"old.py": "def gone_def():\n    pass\n"})
    commit(root)
    (root / "old.py").unlink()


@posix_only
@pytest.mark.parametrize("state", [_link_to_indexed, _broken_fixture, _rm_uncommitted])
def test_something_left_out_does_not_silence_other_terms(tmp_path, state):
    root = repo(tmp_path, {"a.py": "x = 1\n"}, ignore=IGNORE)
    state(root, tmp_path)
    assert query(root, NONSENSE)["gap"] == "recorded"


@posix_only
def test_left_out_content_withholds_the_gap_for_its_own_terms(tmp_path):
    outside = tmp_path / "outside.py"
    outside.write_text("def far_away():\n    pass\n")
    root = repo(tmp_path, {"a.py": "x = 1\n", "broken.py": "def inside_broken():\n    pass\n\n\ndef (:\n",
                           "old.py": "def gone_def():\n    pass\n", "AGENTS.md": "linked_word\n"}, ignore=IGNORE)
    (root / "old.py").unlink()
    (root / "CLAUDE.md").symlink_to("AGENTS.md")
    (root / "away.py").symlink_to(outside)
    (root / "dangling_name.py").symlink_to("nowhere")
    git(root, "add", "CLAUDE.md", "away.py", "dangling_name.py")
    git(root, "commit", "-qm", "links")
    (root / "untracked_link.py").symlink_to(outside)
    for seed, withheld in (("inside_broken", True), ("INSIDE_BROKEN", True), ("gone_def", True), ("old.py", True),
                           ("away", True), ("away.py", True), ("dangling_name", True), ("untracked_link", True),
                           ("far_away", False), ("CLAUDE.md", False), ("inside_brok", False), ("gone", False)):
        answer = query(root, seed)
        assert answer["nodes"] == [] and answer["gap"].startswith("not logged: ") == withheld, (seed, answer["gap"])
    # one unmatched term in what was left out is enough
    assert query(root, NONSENSE, "gone_def")["gap"].startswith("not logged: ")


def _make_repo(path, files):
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    write(path, files)
    commit(path)


@posix_only
def test_submodules_and_nested_repositories_are_searched(tmp_path):
    other = tmp_path / "other"
    _make_repo(other, {"lib/in_sub.py": "def only_in_submodule():\n    pass\n", "lib/table.csv": "a\n"})
    root = repo(tmp_path, {"a.py": "x = 1\n"}, ignore=IGNORE)
    git(root, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(other), "vendor/sub")
    git(root, "commit", "-qm", "sub")
    _make_repo(root / "nested", {"n.py": "def only_in_nested():\n    pass\n"})
    write(root / "nested", {"untracked_inside.py": "def only_untracked_in_nested():\n    pass\n"})
    for seed in ("only_in_submodule", "in_sub.py", "table.csv", "only_in_nested", "only_untracked_in_nested"):
        gap = query(root, seed)["gap"]
        assert gap.startswith("not logged: ") and "repository" in gap, (seed, gap)
    assert query(root, NONSENSE)["gap"] == "recorded"
    git(root, "submodule", "deinit", "-q", "-f", "vendor/sub")
    assert query(root, "sub")["gap"].startswith("not logged: ")           # not checked out: its name only
    assert query(root, "only_in_submodule")["gap"] == "recorded"


@posix_only
def test_skipped_names_are_compared_with_the_term(tmp_path):
    long_name = "very_long_" + "n" * 600
    root = repo(tmp_path, {"a.py": "def %s():\n    pass\n" % long_name, "odd::name.txt": "t\n"}, ignore=IGNORE)
    assert query(root, long_name)["gap"].startswith("not logged: ")
    assert query(root, "odd")["gap"].startswith("not logged: ")
    assert query(root, NONSENSE)["gap"] == "recorded"


def test_an_unreadable_file_always_withholds_and_untracked_files_are_read_once(tmp_path, capsys, monkeypatch):
    if importlib.util.find_spec("fcntl") is None:
        return
    root = repo(tmp_path, {"a.py": "x = 1\n", "locked.py": "y = 2\n"}, ignore=IGNORE)
    write(root, {"u1.py": "one\n", "u2.py": "two\n"})
    real_read, real_list, reads, lists = G._read, G.Checkout.untracked, [], []

    def read(top, path, size):
        reads.append(path)
        if path == "locked.py" and refuse:
            raise OSError("no")
        return real_read(top, path, size)

    def listed(self):
        lists.append(1)
        return real_list(self)

    monkeypatch.setattr(G, "_read", read)
    monkeypatch.setattr(G.Checkout, "untracked", listed)
    for refuse, want in ((False, "recorded"), (True, "not logged: ")):
        del reads[:], lists[:]
        capsys.readouterr()
        assert Q().main("query", ["--seeds", NONSENSE, "also_no", "third_no", "--dir", str(root)], G) == 0
        answer = json.loads(capsys.readouterr().out)
        assert answer["gap"].startswith(want), answer["gap"]
        assert reads.count("u1.py") <= 1 and reads.count("u2.py") <= 1 and len(lists) == 1, (reads, lists)
    assert answer["not_indexed"]["untracked_files"] == 2


@posix_only
def test_a_leaf_file_has_a_check_that_shows_it_and_records_have_no_failing_grep(tmp_path):
    root = repo(tmp_path, {"alone.py": "x = 1\n", "lib.py": "y = 1\n", "use.py": "import lib\n",
                           ".sdlc/plans/31.md": "## Files\n\n- `lib.py`\n"}, ignore=IGNORE)
    for args in (("find", "alone.py"), ("who", "alone.py")):
        out = verb(root, *args)
        assert any(ln.startswith("check: ") and " ls-files -- alone.py" in ln for ln in out.splitlines()), out
    for seed in ("31", "#31", ".sdlc/plans/31.md"):
        out = verb(root, "find", seed)
        assert " grep " not in out, out
        assert ".sdlc/plans/31.md" in run_checks(out, root)
    assert " ls-files " not in verb(root, "find", "lib.py")


@posix_only
def test_check_lines_are_bounded_by_the_budget_and_the_cut_is_counted(tmp_path):
    root = repo(tmp_path, {"a.py": "x = 1\n"}, ignore=IGNORE)
    seeds = ["none_%d" % n for n in range(5)]
    answer = query(root, *seeds, flags=("--budget", "2"))
    assert len(answer["check"]) == 2 and answer["check_cut"] == 3
    assert query(root, *seeds)["check_cut"] == 0
    for name in ("find", "who"):
        out = verb(root, name, *seeds, "--budget", "2")
        assert len([ln for ln in out.splitlines() if ln.startswith("check: ")]) == 2
        assert "checks cut: 3" in out.splitlines(), out
        assert "checks cut" not in verb(root, name, *seeds)


@posix_only
def test_the_answers_own_spellings_match_again(tmp_path):
    root = repo(tmp_path, {"pkg/b.py": "def run():\n    pass\n\n\ndef run():\n    pass\n", "c.py": "def run():\n    pass\n"},
                ignore=IGNORE)

    def matched(seed, cwd=None):
        return ids(query(root, seed, flags=("--depth", "0")))

    assert matched("pkg/b.py::run") == ["proj/pkg/b.py::run"]
    assert matched("pkg/b.py::run@5") == ["proj/pkg/b.py::run@5"]
    assert matched("./pkg/b.py") == ["proj/pkg/b.py"]
    assert matched(str(root / "pkg" / "b.py")) == ["proj/pkg/b.py"]
    assert matched(str(root / "pkg" / "b.py") + "::run") == ["proj/pkg/b.py::run"]
    link = tmp_path / "alias"
    link.symlink_to(root)
    assert matched(str(link / "pkg" / "b.py")) == ["proj/pkg/b.py"]
    assert gaps(root) == []
    for line in verb(root, "find", "c.py").splitlines():                 # what `find` prints, typed back
        if line.startswith("node Function "):
            assert matched(line.split()[2]) == ["proj/c.py::run"]


@posix_only
def test_who_function_prints_no_bare_header_and_budget_bounds_sections(tmp_path):
    files = {"m%02d.py" % n: "def main():\n    pass\n" for n in range(30)}
    files.update({"use%02d.py" % n: "import m%02d\n" % n for n in range(0, 30, 2)})
    files["both.py"] = "import m00\nimport m02\n"
    root = repo(tmp_path, files, ignore=IGNORE)

    def parts(out):
        lines = out.splitlines()
        body = lines[1 + [i for i, ln in enumerate(lines) if ln.startswith("who: ")][0]:]
        body = body[:[i for i, ln in enumerate(body) if ln.startswith("cut: ")][0]]
        for number, line in enumerate(body):
            if line.endswith(":") or line.endswith("function):"):
                assert number + 1 < len(body) and "  imports  " in body[number + 1], (line, out)
        return body, [ln for ln in lines if ln.startswith("cut: ")][0]

    body, cut = parts(verb(root, "who", "main", "--budget", "1"))
    assert len(body) <= 3, body
    # 16 distinct importers (use00..use28 and both.py); one is shown, 15 never are; 16 lines are left out
    assert cut == "cut: 15 sources (16 lines)", cut
    body, cut = parts(verb(root, "who", "main", "--budget", "500"))
    assert cut == "cut: 0 sources" and len([ln for ln in body if "  imports  " in ln]) == 17, (cut, body)
    body, cut = parts(verb(root, "who", "m01.py::main"))
    assert body == ["no importer, planned or reused record is in the graph for these"] and cut == "cut: 0 sources"


@posix_only
def test_who_on_a_goal_or_record_says_what_who_takes(tmp_path):
    root = repo(tmp_path, {"lib.py": "x = 1\n", ".sdlc/plans/7.md": "## Files\n\n- `lib.py`\n"}, ignore=IGNORE)
    for seed in ("#7", ".sdlc/plans/7.md"):
        out = verb(root, "who", seed)
        assert "`who` takes files and functions" in out and "find " in out, out
    assert "takes files and functions" not in verb(root, "who", "lib.py")


@posix_only
def test_who_lists_sources_in_id_order(tmp_path):
    reuse = ("## Reuse\n\n| ID | Capability | Decision | Evidence | Reason |\n| --- | --- | --- | --- | --- |\n"
             "| RU-1 | x | reuse | `lib.py:1` | |\n")
    root = repo(tmp_path, {"lib.py": "x = 1\n", ".sdlc/plans/2.md": "## Files\n\n- `lib.py`\n",
                           ".sdlc/research/1.md": reuse}, ignore=IGNORE)
    lines = [ln.split()[1] for ln in verb(root, "who", "lib.py").splitlines() if ln.startswith("goal ")]
    assert lines == ["#1", "#2"]                  # the graph's own edge order would list `planned` first


def run_checks(out, cwd):
    commands = [ln.split(": ", 1)[1] for ln in out.splitlines() if ln.startswith("check: ")]
    assert commands, out
    text = ""
    for command in commands:
        done = subprocess.run(shlex.split(command), capture_output=True, text=True, cwd=str(cwd))
        assert done.returncode == 0, (command, done.stdout, done.stderr)
        text += done.stdout
    return text


@posix_only
def test_checks_come_from_the_matched_node_and_confirm_it(tmp_path):
    root = repo(tmp_path, {"data.csv": "a,b\n", "load.py": "open('data.csv')\n", "pkg/__init__.py": "x = 1\n",
                           "use.py": "import pkg\n", "conf/.gitignore": "*.tmp\n", "n.txt": "x\n",
                           "lib.py": "def add():\n    pass\n",
                           ".sdlc/plans/31.md": "## Files\n\n- `lib.py`\n"}, ignore=IGNORE)
    assert "load.py:1:open('data.csv')" in run_checks(verb(root, "find", "data.csv"), root / "pkg")
    assert "use.py:1:import pkg" in run_checks(verb(root, "who", "pkg/__init__.py"), root)
    assert "use.py:1:import pkg" in run_checks(verb(root, "why", "pkg/__init__.py", code=5), root)
    for seed, subject_path in (("data.csv", "data.csv"), ("pkg/__init__.py", "pkg/__init__.py"),
                               (".gitignore", ".gitignore"), ("conf/.gitignore", "conf/.gitignore"),
                               ("__init__.py", "pkg/__init__.py")):
        out = verb(root, "history", seed, code=5)
        assert "-- " in out and subject_path in out and " c\n" in run_checks(out, root / "pkg"), (seed, out)
    # the plan never says "31": the goal's check still finds its record
    assert ".sdlc/plans/31.md" in run_checks(verb(root, "find", "#31"), root / "pkg")
    assert ".sdlc/plans/31.md" in run_checks(query_checks(root, "#31"), root)
    assert ".sdlc/plans/31.md" in run_checks(verb(root, "why", "#31", code=5), root / "pkg")
    for seed in ("x.", "x::", "::", "add.", "lib.py::"):
        for name, code in (("history", 5), ("why", 5)):
            out = verb(root, name, seed, code=code)
            command = shlex.split([ln for ln in out.splitlines() if ln.startswith("check: ")][0][7:])
            assert "" not in command, (seed, command)
    assert "-S x" in verb(root, "history", "x::", code=5) and "-S x" in verb(root, "history", "x.", code=5)


def query_checks(root, seed):
    return "\n".join("check: " + command for command in query(root, seed)["check"])


@posix_only
def test_control_characters_from_the_tree_do_not_print_raw(tmp_path):
    name = "a\u202eb\u009bc.py"
    root = repo(tmp_path, {name: "def f():\n    pass\n", "use.py": "import f\n",
                           ".sdlc/plans/5.md": "## Files\n\n- `%s`\n" % name}, ignore=IGNORE)
    for args in (("find", "f"), ("who", name), ("why", name), ("history", name), ("find", "#5")):
        done = run(GRAPH, root, *args)
        assert done.returncode in (0, 5) and "\u202e" not in done.stdout and "\u009b" not in done.stdout, args
        assert args[0] not in ("find",) or "\\u202e" in done.stdout, done.stdout
    out = verb(root, "history", name, code=5)
    assert " c\n" in run_checks(out, root)                     # the command still finds the file


@posix_only
def test_an_ansi_sequence_does_not_hide_a_token(tmp_path):
    root = repo(tmp_path, {"a.py": "x = 1\n"}, ignore=IGNORE)
    secret = token()
    for sequence in ("\x1b[31m", "\x1b[0;1m", "\x1b]8;;x\x07", "\u009b31m", "\x1b(B", "\x1b(B\x1b[m"):
        seed = "look " + secret[:10] + sequence + secret[10:]
        done = run(SYSGRAPH, root, "query", "--seeds", seed)
        everything = done.stdout + done.stderr + "\n".join(gaps(root))
        assert done.returncode == 0 and secret[10:] not in everything and "REDACTED" in everything, repr(sequence)
    # an unfinished sequence must not eat a character of the token and so hide it from redaction
    for at in (2, 10):                      # at 2 the eaten character is part of the prefix that is recognised
        done = run(SYSGRAPH, root, "query", "--seeds", secret[:at] + "\x1b[" + secret[at:])
        assert secret[at + 1:] not in done.stdout + "\n".join(gaps(root)), (at, done.stdout)
    # the readings redact different parts: none of them alone may be printed
    bearer = "Zq9xW8vU7tS6rR5qP4oN3mL2kJ1hG0fE"
    done = run(SYSGRAPH, root, "query", "--seeds", "use\nBearer " + bearer + " " + secret[:10] + "\x1b[31m" + secret[10:])
    everything = done.stdout + "\n".join(gaps(root))
    assert bearer not in everything and secret[10:] not in everything, everything


@posix_only
def test_a_closed_pipe_leaves_no_traceback(tmp_path):
    root = repo(tmp_path, {"c.py": "x = 1\n", **{"u%03d.py" % n: "import c\n" for n in range(60)}}, ignore=IGNORE)
    for script, args in ((SYSGRAPH, ("query", "--seeds", "c.py", "--budget", "500")),
                         (GRAPH, ("who", "c.py", "--budget", "500"))):
        child = subprocess.Popen([sys.executable, str(script), *args], cwd=str(root), stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE)
        child.stdout.close()
        err = child.stderr.read().decode()
        assert child.wait(timeout=120) == 0 and err == "", (child.returncode, err)
