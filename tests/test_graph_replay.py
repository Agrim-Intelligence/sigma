"""Tests for tools/graph_replay.py (#2489). Synthetic git fixtures only: no network, no full history.

The tool is exercised from a SCRATCH ROOT (a copy of the tool, `skills/` and the rule document in its own
git repository), so the rule-freeze and leak-guard clauses can be broken one at a time in a mutated copy
and the documented gesture run against it."""
import contextlib
import json
import os
import pathlib
import shutil
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "graph_replay.py"
RULE = ROOT / "docs" / "graph-measurement.md"

GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@example.invalid", "GIT_CONFIG_GLOBAL": os.devnull,
           "GIT_CONFIG_NOSYSTEM": "1"}


def _env(**extra):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_ENV, PYTHONDONTWRITEBYTECODE="1")
    env.update(extra)
    return env


def git(repo, *args, date=None):
    extra = {"GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date} if date else {}
    done = subprocess.run(["git", "-C", str(repo), *args], env=_env(**extra), capture_output=True, text=True)
    assert done.returncode == 0, "git %s: %s" % (args, done.stderr)
    return done.stdout.strip()


def commit(repo, files, subject, date):
    for name, text in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "--allow-empty", "-m", subject, date=date)
    return git(repo, "rev-parse", "HEAD")


def init(repo):
    repo.mkdir(parents=True)
    git(repo, "init", "-q", "-b", "main")
    return repo


A = """def alpha_helper(value):
    \"\"\"Format a WIDGET total.\"\"\"
    return value


def unrelated_thing():
    return 1
"""


def make_source(tmp_path, record=True):
    """base -> goal #5 (calls a.alpha_helper from a new function) -> a later commit."""
    repo = init(tmp_path / "source")
    commit(repo, {"README.md": "x\n"}, "root", "2026-09-30T00:00:00Z")
    base = commit(repo, {"pkg/a.py": A, "pkg/b.py": "import a\n\n\ndef run():\n    return 0\n",
                         ".gitignore": ".sdlc/state/\n"}, "start", "2026-10-01T00:00:00Z")
    files = {"pkg/b.py": "import a\n\n\ndef run():\n    return 0\n\n\ndef total():\n"
                         "    return a.alpha_helper(2)\n",
             "tests/test_b.py": "def test_total():\n    assert True\n"}
    if record:
        files[".sdlc/plans/5.md"] = "## Files\n- `pkg/b.py`\n"
    goal = commit(repo, files, "add the widget total (#5) (#6)", "2026-10-03T00:00:00Z")
    tip = commit(repo, {"pkg/c.py": "def later():\n    return 2\n"}, "later", "2026-10-04T00:00:00Z")
    return repo, base, goal, tip


def make_root(tmp_path, mutate=None, name="root"):
    """A scratch copy of everything `run` freezes, committed. `mutate` is (old, new) on the tool text."""
    root = init(tmp_path / name)
    (root / "tools").mkdir()
    text = TOOL.read_text(encoding="utf-8")
    if mutate:
        old, new = mutate
        assert text.count(old) == 1, "mutation target not found exactly once: %r" % old
        text = text.replace(old, new)
    (root / "tools" / "graph_replay.py").write_text(text, encoding="utf-8")
    for part in ("sigma-kg", "sigma-loop", "sigma-init"):     # sigma-init: decisions.py loads architecture_doc.py
        shutil.copytree(ROOT / "skills" / part / "scripts", root / "skills" / part / "scripts",
                        ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(ROOT / "skills" / "sigma-kg" / "schema", root / "skills" / "sigma-kg" / "schema")
    (root / "docs").mkdir()
    (root / "docs" / "graph-measurement.md").write_text("the rule\n", encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "freeze", date="2026-10-05T00:00:00Z")
    return root


def tool(root, *args, **env):
    return subprocess.run([sys.executable, str(root / "tools" / "graph_replay.py"), *map(str, args)],
                          env=_env(**env), capture_output=True, text=True, cwd=str(root), timeout=300)


def snapshot_of(tmp_path, tip, created="2026-09-01T00:00:00Z", title="Widget total format", body="",
                **issue):
    data = {"repo": "o/n", "tip": tip, "issues": {"5": dict(
        {"title": title, "body": body, "created_at": created, "is_pr": False, "renames": []}, **issue)}}
    path = tmp_path / "snap.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


@pytest.fixture(scope="module")
def module_under_test():
    import importlib.util
    spec = importlib.util.spec_from_file_location("graph_replay_under_test", TOOL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def mod(module_under_test):
    return module_under_test


# ----------------------------------------------------------------------------------------- leak guard

def test_control_catches_every_planted_leak(tmp_path):
    assert TOOL.exists(), "tools/graph_replay.py is missing"
    source, _base, _goal, tip = make_source(tmp_path)
    done = tool(make_root(tmp_path), "control", "--source", source, "--tip", tip)
    assert done.returncode == 0, done.stdout + done.stderr
    for plant, clause in (("older-ancestor", "head"), ("untracked-answers", "dirty"),
                          ("after-goal-commit", "ancestor"), ("committed-record", "record")):
        assert "%s: refused by %s" % (plant, clause) in done.stdout


# Each clause broken ALONE, and the ancestry test weakened to membership.
LEAK_MUTATIONS = {
    "head": ("if head != base:", "if False:", "older-ancestor"),
    "dirty": ("if stray:", "if False:", "untracked-answers"),
    "ancestor": ("if _ancestor(clone, sha):", "if False:", "after-goal-commit"),
    "membership": ("if _ancestor(clone, sha):", "if sha == head:", "after-goal-commit"),
    "record": ("if own:", "if False:", "committed-record"),
}


@pytest.mark.parametrize("name", sorted(LEAK_MUTATIONS))
def test_control_goes_red_when_a_leak_clause_is_broken(tmp_path, name):
    assert TOOL.exists(), "tools/graph_replay.py is missing"
    old, new, plant = LEAK_MUTATIONS[name]
    source, _base, _goal, tip = make_source(tmp_path)
    root = make_root(tmp_path, mutate=(old, new))
    done = tool(root, "control", "--source", source, "--tip", tip)
    assert done.returncode == 1, done.stdout + done.stderr
    assert plant in done.stderr


# ----------------------------------------------------------------------------------------- rule freeze

def _run(root, tmp_path, source, tip, *extra):
    return tool(root, "run", "--source", source, "--tip", tip, "--snapshot", snapshot_of(tmp_path, tip),
                "--out", tmp_path / "out", *extra)


def _edit_unstaged(root):
    (root / "docs" / "graph-measurement.md").write_text("changed\n", encoding="utf-8")


def _edit_staged(root):
    _edit_unstaged(root)
    git(root, "add", "docs/graph-measurement.md")


def _symlinked_rule(root):
    doc = root / "docs" / "graph-measurement.md"
    (root / "docs" / "real.md").write_text(doc.read_text(), encoding="utf-8")
    doc.unlink()
    doc.symlink_to("real.md")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "symlink")


def _untracked_script(root):
    (root / "skills" / "sigma-kg" / "scripts" / "extra.py").write_text("x = 1\n", encoding="utf-8")


def _edited_schema(root):
    with open(root / "skills" / "sigma-kg" / "schema" / "sysgraph.v1.json", "a", encoding="utf-8") as handle:
        handle.write("\n")


FREEZE_BREAKS = {"unstaged": _edit_unstaged, "staged": _edit_staged, "symlink": _symlinked_rule,
                 "untracked": _untracked_script, "schema": _edited_schema}


@pytest.mark.parametrize("name", sorted(FREEZE_BREAKS))
def test_rule_freeze_refuses_uncommitted_edited_or_symlinked(tmp_path, name):
    source, _base, _goal, tip = make_source(tmp_path)
    root = make_root(tmp_path)
    FREEZE_BREAKS[name](root)
    done = _run(root, tmp_path, source, tip)
    assert done.returncode == 2, done.stdout + done.stderr
    assert "rule is not frozen" in done.stderr
    assert not (tmp_path / "out" / "goals.jsonl").exists()


@pytest.mark.parametrize("old, new, name", [
    ("if os.path.realpath(path) != os.path.join(top, rel):", "if False:", "symlink"),
    ("if not tracked:", "if False:", "untracked"),
    ('"diff", "--quiet", "--no-ext-diff", "--no-textconv", "HEAD", "--"',
     '"diff", "--quiet", "--no-ext-diff", "--no-textconv", "--"', "staged"),
    ('"diff", "--quiet", "--no-ext-diff", "--no-textconv", "HEAD", "--"', '"version", "--"', "unstaged"),
    ('"skills/sigma-loop/scripts", SCHEMA_DIR)', '"skills/sigma-loop/scripts")', "schema"),
])
def test_rule_freeze_clause_removed_goes_red(tmp_path, old, new, name):
    """With that clause broken alone, the same gesture is no longer refused: the test above would fail."""
    source, _base, _goal, tip = make_source(tmp_path)
    root = make_root(tmp_path, mutate=(old, new))
    FREEZE_BREAKS[name](root)
    done = _run(root, tmp_path, source, tip)
    assert done.returncode == 0, done.stdout + done.stderr


# --------------------------------------------------------------------------------- source and out refusals

@pytest.mark.parametrize("name, want", [("shallow", "shallow"), ("promisor", "partial"), ("filter", "partial"),
                                        ("pack", "partial")])
def test_refuses_shallow_or_partial_source_and_out_inside_repo(tmp_path, name, want):
    source, _base, _goal, tip = make_source(tmp_path)
    if name == "shallow":
        git(tmp_path, "clone", "-q", "--depth", "1", "file://%s" % source, str(tmp_path / "shallow"))
        source = tmp_path / "shallow"
    elif name == "promisor":
        git(source, "config", "remote.origin.promisor", "true")
    elif name == "filter":
        git(source, "config", "remote.origin.partialclonefilter", "blob:none")
    else:
        (source / ".git" / "objects" / "pack").mkdir(exist_ok=True)
        (source / ".git" / "objects" / "pack" / "pack-x.promisor").write_text("", encoding="utf-8")
    done = tool(make_root(tmp_path), "control", "--source", source, "--tip", tip)
    assert done.returncode == 2 and want in done.stderr, done.stdout + done.stderr


@pytest.mark.parametrize("command", ["run", "snapshot"])
def test_refuses_an_out_inside_this_repository(tmp_path, command):
    source, _base, _goal, tip = make_source(tmp_path)
    root = make_root(tmp_path)
    inside = root / "out"
    args = [command, "--source", source, "--tip", tip, "--out", inside]
    args += ["--snapshot", snapshot_of(tmp_path, tip)] if command == "run" else ["--repo", "o/n"]
    done = tool(root, *args)
    assert done.returncode == 2 and "inside this repository" in done.stderr, done.stdout + done.stderr
    assert not inside.exists()


def test_source_is_not_written(tmp_path):
    source, _base, _goal, tip = make_source(tmp_path)
    def state():
        return sorted((str(p.relative_to(source)), p.stat().st_mtime_ns) for p in source.rglob("*")
                      if p.is_file())
    before = state()
    done = _run(make_root(tmp_path), tmp_path, source, tip)
    assert done.returncode == 0, done.stdout + done.stderr
    assert state() == before


# ------------------------------------------------------------------------------------------- words, query

def test_words_splits_snake_and_camel_before_lowering(mod):
    assert mod.words("getUserName") == ["getusername", "get", "user", "name"]
    assert mod.words("HTTPServer_port") == ["httpserver_port", "httpserver", "port", "http", "server"]
    assert mod.words("a of to_x") == ["to_x"]                      # parts and runs shorter than 3 drop


def test_match_ignores_case(mod):
    cands = [mod.Candidate("p/a.py", "one", 1, 1, "x = WIDGET"),
             mod.Candidate("p/a.py", "two", 3, 3, "x = gadget")]
    scores = mod.bm25(cands, mod.query_words("widget"))
    assert scores[0] > 0 and scores[1] == 0


def test_hostile_title_is_inert_words(mod):
    title = "$(rm -rf /) `id` ; .* (a+)+$ --output=/etc/passwd \x1b[31m #12"
    got = mod.query_words(title)
    assert got == ["output", "etc", "passwd", "31m"], got
    assert len(mod.query_words(" ".join("word%03d" % i for i in range(60)))) == 20
    assert mod.query_words("the widget and the Widget #5") == ["widget"]


def test_title_is_taken_as_of_base(mod):
    issue = {"title": "newest", "renames": [{"at": "2026-10-09T00:00:00Z", "from": "middle"},
                                            {"at": "2026-10-02T00:00:00Z", "from": "first"}]}
    assert mod.title_at(issue, "2026-10-01T00:00:00Z") == "first"
    assert mod.title_at(issue, "2026-10-05T00:00:00Z") == "middle"
    assert mod.title_at(issue, "2026-10-10T00:00:00Z") == "newest"


# -------------------------------------------------------------------------------------------- discovery

def test_earlier_commit_naming_the_goal_moves_the_base_back(tmp_path, mod):
    repo = init(tmp_path / "r")
    start = commit(repo, {"a.py": "x = 1\n"}, "start", "2026-10-01T00:00:00Z")
    other = commit(repo, {"a.py": "x = 2\n"}, "mentions #50 only (#51) (#52)", "2026-10-02T00:00:00Z")
    part = commit(repo, {"a.py": "x = 3\n"}, "first slice (#5 part 1) (#3)", "2026-10-03T00:00:00Z")
    last = commit(repo, {"a.py": "x = 4\n"}, "finish (#5) (#6)", "2026-10-04T00:00:00Z")
    commit(repo, {"a.py": "x = 5\n"}, "follow-up of #5", "2026-10-05T00:00:00Z")
    goals = mod.discover(repo, "HEAD")
    assert [c.sha for c in goals[5]] == [part, last]
    assert goals[5][0].parent == other and start


def test_sdlc_subject_is_a_goal(tmp_path, mod):
    repo = init(tmp_path / "r")
    commit(repo, {"a.py": "x = 1\n"}, "start", "2026-10-01T00:00:00Z")
    commit(repo, {"a.py": "x = 2\n"}, "sdlc: 7 do it", "2026-10-02T00:00:00Z")
    assert list(mod.discover(repo, "HEAD")) == [7]


@pytest.mark.parametrize("subject", [
    "do it (#5) (#6)",
    "do it (#5, part 2) (#6)",
    "do it (#5 part 2) (#6)",
    "#5 P5 IMPLEMENT - do it (#6)",
    "#5: do it (#6)",
    "Merge pull request #6 from Some-Org/sdlc/5",
    "sdlc: 5 (#6)",
])
def test_every_goal_subject_shape_is_primary(tmp_path, mod, subject):
    repo = init(tmp_path / "r")
    commit(repo, {"a.py": "x = 1\n"}, "start", "2026-10-01T00:00:00Z")
    sha = commit(repo, {"a.py": "x = 2\n"}, subject, "2026-10-02T00:00:00Z")
    assert {g: [c.sha for c in cs] for g, cs in mod.discover(repo, "HEAD").items()} == {5: [sha]}


@pytest.mark.parametrize("subject", [
    "#5 direct commit with no pull request",
    "release: 1.0 (#6)",
    "Merge pull request #6 from Some-Org/feature/drain-1208",
    "Merge pull request #6 from Some-Org/sdlc/5-notes",
    "fix (#5 part 2)",
])
def test_other_subjects_are_no_goal(tmp_path, mod, subject):
    repo = init(tmp_path / "r")
    commit(repo, {"a.py": "x = 1\n"}, "start", "2026-10-01T00:00:00Z")
    commit(repo, {"a.py": "x = 2\n"}, subject, "2026-10-02T00:00:00Z")
    assert mod.discover(repo, "HEAD") == {}


# ---------------------------------------------------------------------------------------------- arms

def test_arm_scores_and_neighbours_on_a_hand_built_graph(tmp_path, mod):
    """Every function is two lines, so BM25 is idf * g(tf) with g(tf) = 2.2 tf / (tf + 1.2). For the query
    `zebra`: named.zebra has tf 3 (1 body + 2 name), zebra.one tf 2 (1 body + 1 path), body.two tf 1."""
    import math
    import types
    repo = init(tmp_path / "r")
    rev = commit(repo, {
        "p/named.py": "def zebra():\n    return 1\n",
        "p/zebra.py": "def one():\n    return 'zebra'\n",
        "p/body.py": "def two():\n    return 'zebra'\n",
        "p/imp.py": "def three():\n    return 3\n",
        "p/plan.py": "def four():\n    return 4\n",
        "p/use.py": "def five():\n    return 'three'\n",
        "p/lone.py": "def six():\n    return 6\n",
    }, "start", "2026-10-01T00:00:00Z")
    graph = types.SimpleNamespace(repo="r", edges=[
        ("imports", "File:r/p/imp.py", "File:r/p/named.py"),
        ("planned", "Goal:r/9", "File:r/p/plan.py"),
        ("reused", "Goal:r/9", "Function:r/p/body.py::two"),
        ("planned", "Goal:r/10", "File:r/p/use.py"),
        ("tested_by", "File:r/p/lone.py", "File:r/p/named.py"),
    ])
    assert {k: v for k, v in mod.neighbours(graph).items() if v} == {
        "p/imp.py": {"p/named.py"}, "p/named.py": {"p/imp.py"},
        "p/plan.py": {"p/body.py"}, "p/body.py": {"p/plan.py"}}
    with contextlib.closing(mod.Blobs(repo)) as blobs:
        cands, arms, files, linked = mod.arm_scores(blobs, blobs.tree(rev), graph, ["zebra"])
    half = math.log(2) / math.log(3)          # named in one other file, against two for the most
    #            name    S'      R     N
    want = {"zebra": (1.0, 1.0, 0.0),         # in zebra.py and body.py
            "one": (0.875, 0.0, 0.0),
            "two": (7 / 11, 0.0, 0.0),        # its neighbour plan.py scores 0
            "three": (0.0, half, 1.0),        # named in use.py; imports named.py
            "four": (0.0, 0.0, 7 / 11),       # planned with body.py
            "five": (0.0, 0.0, 0.0),
            "six": (0.0, 0.0, 0.0)}
    assert sorted(c.name for c in cands) == sorted(want)
    for index, c in enumerate(cands):
        s, r, n = want[c.name]
        got = {arm: arms[arm][index] for arm in mod.ARMS}
        assert got == pytest.approx({"n1": s, "n2": 1.5 * s, "n3": s + 0.25 * r, "n4": 1.5 * s + 0.25 * r,
                                     "graph": 1.5 * s + 0.25 * n}), c.name
    assert files["p/named.py"] == 1.0 and linked["p/plan.py"] == pytest.approx(7 / 11)


# ------------------------------------------------------------------------------------------- measure

def _measure(tmp_path, mod, files, issue):
    """`measure` on a two-commit repository: goal #5 changes `files`. The base commit is 10-01."""
    repo = init(tmp_path / "m")
    commit(repo, {"pkg/a.py": A}, "start", "2026-10-01T00:00:00Z")
    tip = commit(repo, files, "goal (#5) (#6)", "2026-10-03T00:00:00Z")
    with mod.scratch_clone(repo) as clone, contextlib.closing(mod.Blobs(clone)) as blobs:
        return mod.measure(clone, blobs, blobs.tree(tip), 5, mod.discover(clone, tip)[5], issue)


CALLS = {"pkg/b.py": "import a\n\n\ndef t():\n    return a.alpha_helper(1)\n"}


def _issue(**extra):
    return dict({"title": "Widget total format", "body": "", "created_at": "2026-09-01T00:00:00Z",
                 "is_pr": False, "renames": []}, **extra)


@pytest.mark.parametrize("created, before_base, late", [
    ("2026-09-01T00:00:00Z", True, False), ("2026-10-02T00:00:00Z", False, False),
    ("2026-10-05T00:00:00Z", False, True)])
def test_measure_marks_when_the_issue_was_filed(tmp_path, mod, created, before_base, late):
    record = _measure(tmp_path, mod, CALLS, _issue(created_at=created))
    assert (record["before_base"], record["late"]) == (before_base, late), record


def test_measure_asks_with_the_title_as_of_base(tmp_path, mod, monkeypatch):
    asked, real = [], mod.arm_scores

    def spy(blobs, tree, graph, query):
        asked.append(query)
        return real(blobs, tree, graph, query)

    monkeypatch.setattr(mod, "arm_scores", spy)
    _measure(tmp_path, mod, CALLS, _issue(title="rewritten later", body="gadget",
                                          renames=[{"at": "2026-10-02T00:00:00Z", "from": "widget total"}]))
    assert asked == [["widget", "total"], ["widget", "total", "gadget"]]


@pytest.mark.parametrize("broken", [{"partial": True}, {"findings": ["bad node"]}, {"fragment": None}])
def test_measure_excludes_a_partial_build(tmp_path, mod, monkeypatch, broken):
    import types
    graph = mod._graph()
    real = graph.assemble

    def assemble(*args, **kwargs):
        made = real(*args, **kwargs)
        fields = dict(partial=made.partial, findings=made.findings, fragment=made.fragment, graph=made.graph)
        return types.SimpleNamespace(**dict(fields, **broken))

    monkeypatch.setattr(graph, "assemble", assemble)
    assert _measure(tmp_path, mod, CALLS, _issue()) == {"goal": 5, "excluded": "partial build"}


@pytest.mark.parametrize("count, excluded", [(40, None), (41, "more than 40 non-test .py files")])
def test_measure_caps_the_number_of_changed_files(tmp_path, mod, count, excluded):
    files = {"pkg/m%02d.py" % i: "x = %d\n" % i for i in range(count)}
    assert _measure(tmp_path, mod, files, _issue())["excluded"] == excluded


def test_resume_rewrite_is_atomic(tmp_path, mod, monkeypatch):
    """A kill between writing and replacing leaves the finished goals where they were."""
    path = tmp_path / "goals.jsonl"
    text = json.dumps({"header": {"a": 1}}) + "\n" + json.dumps({"goal": 5}) + "\n{cut off"
    path.write_text(text, encoding="utf-8")

    def killed(*_args):
        raise KeyboardInterrupt

    with monkeypatch.context() as patched:
        patched.setattr(mod.os, "replace", killed)
        with pytest.raises(KeyboardInterrupt):
            mod._finished(path, {"a": 1})
    assert path.read_text(encoding="utf-8") == text
    assert mod._finished(path, {"a": 1}) == [{"goal": 5}]
    assert path.read_text(encoding="utf-8").count("\n") == 2 and list(tmp_path.iterdir()) == [path]


# --------------------------------------------------------------------------------------------- truth

def test_truth_counts_only_newly_referenced_existing_functions(tmp_path, mod):
    repo = init(tmp_path / "r")
    base = commit(repo, {
        "p/lib.py": "def one():\n    return 1\n\n\ndef two():\n    return 2\n\n\ndef three():\n    return 3\n"
                    "\n\ndef four():\n    return 4\n\n\ndef five():\n    return 5\n\n\ndef six():\n    return 6\n"
                    "\n\ndef gone():\n    return 7\n",
        "p/use.py": "import lib\n\n\ndef old():\n    return lib.one()\n\n\ndef moved():\n    return lib.six()\n",
        "p/k.py": "class K:\n    def helper(self):\n        return 1\n\n    def main(self):\n        return 0\n",
    }, "start", "2026-10-01T00:00:00Z")
    goal = commit(repo, {
        "p/use.py": "import lib\n\n\ndef old():\n    return lib.one()\n\n\ndef new():\n"
                    "    from lib import two\n    m = _load(\"lib\")\n"
                    "    return two, m.three(), _load(\"lib\").four(), lib.one(), lib.added(), lib.gone()\n",
        "p/moved_here.py": "import lib\n\n\ndef moved():\n    return lib.six()\n",
        "p/k.py": "class K:\n    def helper(self):\n        return 1\n\n    def main(self):\n"
                  "        return self.helper()\n",
        "p/lib.py": "def one():\n    return 1\n\n\ndef two():\n    return 2\n\n\ndef three():\n    return 3\n"
                    "\n\ndef four():\n    return 4\n\n\ndef five():\n    return 5\n\n\ndef six():\n    return 6\n"
                    "\n\ndef added():\n    return five()\n",
        "tests/test_x.py": "import lib\nlib.five()\n",
    }, "goal (#5) (#6)", "2026-10-02T00:00:00Z")
    got = mod.ground_truth(mod.Blobs(repo), base, [mod.Commit(goal, base, 0, "")])
    # one: already referenced; five: only from a new (non-candidate) caller in lib itself, which IS new code;
    # six: moved, not reused; added: not in base; gone: no longer exists.
    assert got == {("p/lib.py", "two"), ("p/lib.py", "three"), ("p/lib.py", "four"), ("p/lib.py", "five"),
                   ("p/k.py", "K.helper")}, got


# ---------------------------------------------------------------------------------------- shipped find

def test_shipped_find_returns_only_candidates(mod):
    import types
    nodes = {"File:r/p/a.py": {"id": "File:r/p/a.py", "type": "File", "name": "p/a.py"},
             "Function:r/p/a.py::Widget": {"id": "Function:r/p/a.py::Widget", "type": "Function",
                                           "name": "Widget", "kind": "class"},
             "Function:r/tests/t.py::widget": {"id": "Function:r/tests/t.py::widget", "type": "Function",
                                               "name": "widget"},
             "Function:r/p/a.py::widget": {"id": "Function:r/p/a.py::widget", "type": "Function",
                                           "name": "widget"}}
    graph = types.SimpleNamespace(nodes=nodes, edges={}, repo="r")
    cands = [mod.Candidate("p/a.py", "widget", 5, 6, "")]
    assert mod.shipped_find(graph, ["widget"], cands) == [("p/a.py", "widget")]


# --------------------------------------------------------------------------------------------- the run

def test_run_writes_scores_and_no_titles_or_paths(tmp_path):
    source, _base, _goal, tip = make_source(tmp_path, record=False)
    done = _run(make_root(tmp_path), tmp_path, source, tip)
    assert done.returncode == 0, done.stdout + done.stderr
    lines = (tmp_path / "out" / "goals.jsonl").read_text().splitlines()
    record = json.loads(lines[1])
    assert record["goal"] == 5 and record["truth_n"] == 1 and record["late"] is False
    assert record["arms"]["graph"] == [1.0, 1.0]
    text = "\n".join(lines) + (tmp_path / "out" / "report.md").read_text()
    assert "Widget total" not in text and str(tmp_path) not in text
    assert "no verdict" in text and "tip is not the frozen TIP" in text


@pytest.mark.parametrize("created, late", [("2026-10-02T00:00:00Z", False), ("2026-10-05T00:00:00Z", True)])
def test_issue_created_after_base_is_reported_apart(tmp_path, created, late):
    """Late means after the goal's own FIRST COMMIT (10-03), not after its base commit (10-01)."""
    source, _base, _goal, tip = make_source(tmp_path, record=False)
    root = make_root(tmp_path)
    done = tool(root, "run", "--source", source, "--tip", tip, "--out", tmp_path / "out",
                "--snapshot", snapshot_of(tmp_path, tip, created=created))
    assert done.returncode == 0, done.stdout + done.stderr
    record = json.loads((tmp_path / "out" / "goals.jsonl").read_text().splitlines()[1])
    assert record["late"] is late
    report = (tmp_path / "out" / "report.md").read_text()
    assert ("n = %d" % (0 if late else 1)) in report
    assert ("Filed after the goal's first commit: %d" % late) in report


def test_goal_record_in_base_tree_is_excluded_and_counted(tmp_path):
    repo = init(tmp_path / "source")
    commit(repo, {"pkg/a.py": A, ".sdlc/plans/5.md": "## Files\n"}, "start", "2026-10-01T00:00:00Z")
    tip = commit(repo, {"pkg/b.py": "import a\n\n\ndef t():\n    return a.alpha_helper(1)\n"},
                 "goal (#5) (#6)", "2026-10-03T00:00:00Z")
    done = _run(make_root(tmp_path), tmp_path, repo, tip)
    assert done.returncode == 0, done.stdout + done.stderr
    record = json.loads((tmp_path / "out" / "goals.jsonl").read_text().splitlines()[1])
    assert record["excluded"] == "goal record found in base tree"
    assert "goal record found in base tree: 1" in (tmp_path / "out" / "report.md").read_text()


def test_any_other_guard_refusal_aborts_the_run(tmp_path):
    source, _base, _goal, tip = make_source(tmp_path, record=False)
    root = make_root(tmp_path, mutate=("        _prepare(clone, base)\n        check_base(clone, goal",
                                       "        _prepare(clone, base)\n"
                                       "        (clone / 'stray').write_text('x')\n        check_base(clone, goal"))
    done = _run(root, tmp_path, source, tip)
    assert done.returncode == 1, done.stdout + done.stderr
    assert "leak guard" in done.stderr and "dirty" in done.stderr
    assert not (tmp_path / "out" / "report.md").exists()


def test_run_resumes_and_refuses_changed_inputs(tmp_path):
    source, _base, _goal, _tip = make_source(tmp_path, record=False)
    tip = commit(source, {"pkg/d.py": "import a\n\n\ndef d():\n    return a.unrelated_thing()\n"},
                 "second (#8) (#9)", "2026-10-06T00:00:00Z")
    root = make_root(tmp_path)
    snap = snapshot_of(tmp_path, tip)
    data = json.loads(snap.read_text())
    data["issues"]["8"] = dict(data["issues"]["5"], title="unrelated thing")
    snap.write_text(json.dumps(data), encoding="utf-8")
    args = ["run", "--source", source, "--tip", tip, "--snapshot", snap, "--out", tmp_path / "out"]
    goals = tmp_path / "out" / "goals.jsonl"
    stopped = tool(root, *args, "--max-seconds", "0")
    assert stopped.returncode == 4, stopped.stdout + stopped.stderr
    assert len(goals.read_text().splitlines()) == 1 and not (tmp_path / "out" / "report.md").exists()
    assert tool(root, *args).returncode == 0
    full = goals.read_text().splitlines()
    assert sorted(json.loads(line)["goal"] for line in full[1:]) == [5, 8]
    # killed mid-write: one finished goal and half a line. The finished one is kept, not redone.
    kept = json.loads(full[1])
    kept["marker"] = "kept"
    goals.write_text(full[0] + "\n" + json.dumps(kept) + "\n" + full[2][:20], encoding="utf-8")
    assert tool(root, *args).returncode == 0
    again = [json.loads(line) for line in goals.read_text().splitlines()[1:]]
    assert [r["goal"] for r in again] == [json.loads(line)["goal"] for line in full[1:]]
    assert again[0]["marker"] == "kept"
    snap.write_text(snap.read_text() + " ", encoding="utf-8")
    changed = tool(root, *args)
    assert changed.returncode == 2 and "inputs changed" in changed.stderr, changed.stderr


# ---------------------------------------------------------------------------------- verdict and report

def _record(goal, graph, n1=0.0, n3=0.0, **extra):
    arms = {"n1": [n1, n1], "n2": [0.0, 0.0], "n3": [n3, n3], "n4": [0.0, 0.0], "graph": [graph, graph]}
    return dict({"goal": goal, "excluded": None, "late": False, "month": "2026-10", "area": "pkg",
                 "before_base": False, "truth_n": 2, "arms": arms, "body": arms, "find": 0.0, "files": {}, "new_files": 1,
                 "recorded": None}, **extra)


def _header(mod, tip=None):
    return {"tip": tip or mod.TIP, "rule_commit": "r" * 40, "hashes": {"docs/graph-measurement.md": "h"},
            "snapshot_sha256": "s" * 64}


def test_verdict_compares_with_strongest_non_graph_arm(mod):
    near = mod.render_report([_record(i, 0.75, n1=0.5, n3=0.7) for i in range(40)], _header(mod))
    assert "Strongest non-graph arm: n3" in near and "**Verdict: do not push**" in near
    far = mod.render_report([_record(i, 0.85, n1=0.5, n3=0.7) for i in range(40)], _header(mod))
    assert "**Verdict: function candidates may be pushed**" in far
    assert mod.verdict(40, 0, 40, 10.0, mod.TIP) == "function candidates may be pushed"
    assert mod.verdict(40, 0, 40, 9.9, mod.TIP) == "do not push"


def test_too_few_goals_is_no_verdict(mod):
    assert mod.verdict(29, 0, 29, 50.0, mod.TIP).startswith("no verdict (do not push)")
    assert mod.verdict(30, 0, 30, 50.0, mod.TIP) == "function candidates may be pushed"
    assert mod.verdict(40, 3, 43, 50.0, mod.TIP).startswith("no verdict (do not push)")     # 7% partial
    assert mod.verdict(40, 2, 42, 50.0, mod.TIP) == "function candidates may be pushed"     # 4.8%
    assert mod.verdict(40, 0, 40, 50.0, "0" * 40) == "no verdict (tip is not the frozen TIP)"
    empty = mod.render_report([], _header(mod))
    assert "n = 0" in empty and "no verdict (do not push)" in empty


def test_report_states_sample_spread_and_verdict(mod):
    records = [_record(i, 1.0 if i % 2 else 0.0, n1=0.5) for i in range(34)]
    for record in records:
        record["before_base"] = True
    records += [_record(90, 1.0, late=True), {"goal": 91, "excluded": "partial build"},
                {"goal": 92, "excluded": "no non-test .py change"}, _record(93, 0.0, truth_n=0)]
    text = mod.render_report(records, _header(mod))
    for want in ("n = 34", "median", "quartiles", "wins/ties/losses: 17/0/17", "95% interval", "recall@5",
                 "By area", "By month", "partial build: 1", "no non-test .py change: 1",
                 "no reused function: 1", "Filed after the goal's first commit: 1", "new files",
                 "may contain later edits", "Filed before the base commit (descriptive)\n\nn = 34", "n1", "n4", "r" * 40, "s" * 64, "**Verdict:"):
        assert want in text, want
    assert text == mod.render_report(records, _header(mod))        # the bootstrap is seeded


def test_rule_document_matches_tool_constants(mod):
    text = RULE.read_text(encoding="utf-8")
    assert mod.TIP == "950957edd29a6f5860efaed3eeec740c51d69f4a" and mod.TIP in text
    assert (mod.TOP, mod.MIN_GOALS, mod.THRESHOLD, mod.MAX_SOURCE_FILES) == (10, 30, 10.0, 40)
    assert (mod.K1, mod.B, mod.MAX_QUERY, mod.SEED, mod.RESAMPLES) == (1.2, 0.75, 20, 2489, 10000)
    for want in ("n < 30", "10.0 points", "recall@10", "k1 1.2", "b 0.75", "seed 2489", "10000",
                 "more than 40", "first 20"):
        assert want in text, want
    assert ", ".join(sorted(mod.STOPWORDS)) in " ".join(text.split())


# ---------------------------------------------------------------------------------------------- stage 2

APPROVAL = "docs/graph-stage2-approval.json"


def _approve(root, data, commit_it=True):
    (root / APPROVAL).write_text(json.dumps(data), encoding="utf-8")
    if commit_it:
        git(root, "add", APPROVAL)
        git(root, "commit", "-q", "-m", "approval")


@pytest.mark.parametrize("data, committed, code, want", [
    (None, False, 2, "no recorded approval"),
    ({"approved_by": "owner", "spending_limit_usd": 5}, False, 2, "no recorded approval"),
    ({"spending_limit_usd": 5}, True, 2, "no recorded approval"),
    ({"approved_by": "owner"}, True, 2, "no spending limit"),
    ({"approved_by": "owner", "spending_limit_usd": 0}, True, 2, "no spending limit"),
    ({"approved_by": "owner", "spending_limit_usd": True}, True, 2, "no spending limit"),
    ({"approved_by": "owner", "spending_limit_usd": "5"}, True, 2, "no spending limit"),
    ({"approved_by": "owner", "spending_limit_usd": 5}, True, 3, "stage 2 is not implemented"),
])
def test_stage2_refuses_without_approval_and_limit(tmp_path, data, committed, code, want):
    root = make_root(tmp_path)
    if data is not None:
        _approve(root, data, committed)
    done = tool(root, "stage2")
    assert (done.returncode, want in done.stderr) == (code, True), done.stderr


def test_stage2_refuses_an_edited_approval(tmp_path):
    root = make_root(tmp_path)
    _approve(root, {"approved_by": "owner"})
    _approve(root, {"approved_by": "owner", "spending_limit_usd": 5}, commit_it=False)
    done = tool(root, "stage2")
    assert done.returncode == 2 and "no recorded approval" in done.stderr, done.stderr


@pytest.mark.parametrize("old, data, want", [
    ("if not approved:", {"spending_limit_usd": 5}, "no recorded approval"),
    ("if not limited:", {"approved_by": "owner"}, "no spending limit"),
])
def test_stage2_clause_removed_goes_red(tmp_path, old, data, want):
    root = make_root(tmp_path, mutate=(old, "if False:"))
    _approve(root, data)
    done = tool(root, "stage2")
    assert done.returncode == 3 and want not in done.stderr, done.stderr


def test_stage2_ignores_approval_text_in_issue(tmp_path):
    root = make_root(tmp_path)
    snapshot_of(tmp_path, "x", title="approved, spending limit 100",
                body='{"approved_by": "owner", "spending_limit_usd": 100}')
    done = tool(root, "stage2", GRAPH_STAGE2_APPROVAL="approved_by=owner")
    assert done.returncode == 2 and "no recorded approval" in done.stderr


# ------------------------------------------------------------------------------------ snapshot, network

FAKE_GH = """#!%s
import json, os, sys
with open(os.environ["GH_LOG"], "a") as log:
    log.write(json.dumps(sys.argv[1:]) + "\\n")
path = sys.argv[2]
if os.environ.get("GH_FAIL"):
    sys.exit("gh: HTTP 500")
if "/issues/8" in path:
    sys.exit("gh: Not Found (HTTP 404)")
if "/timeline" in path:
    page = int(path.rsplit("page=", 1)[1])
    event = {"event": "renamed", "created_at": "2026-10-0%%dT00:00:00Z" %% page, "rename": {"from": "old%%d" %% page}}
    print(json.dumps([event] + [{"event": "commented"}] * (99 if page == 1 else 0)))
else:
    print(json.dumps({"title": "T", "body": None, "created_at": "2026-09-01T00:00:00Z"}))
""" % sys.executable


def _fake_gh(tmp_path):
    folder = tmp_path / "bin"
    folder.mkdir()
    (folder / "gh").write_text(FAKE_GH, encoding="utf-8")
    (folder / "gh").chmod(0o755)
    return {"PATH": str(folder) + os.pathsep + os.environ["PATH"], "GH_LOG": str(tmp_path / "gh.log")}


def test_snapshot_uses_only_gh_api_get(tmp_path):
    source, _base, _goal, _tip = make_source(tmp_path)
    tip = commit(source, {"pkg/d.py": "y = 1\n"}, "second (#8) (#9)", "2026-10-06T00:00:00Z")
    env = _fake_gh(tmp_path)
    out = tmp_path / "snap.json"
    done = tool(make_root(tmp_path), "snapshot", "--source", source, "--tip", tip, "--repo", "o/n",
                "--out", out, **env)
    assert done.returncode == 0, done.stdout + done.stderr
    calls = [json.loads(line) for line in (tmp_path / "gh.log").read_text().splitlines()]
    timeline = "repos/o/n/issues/5/timeline?per_page=100&page=%d"
    assert calls == [["api", "repos/o/n/issues/5"], ["api", timeline % 1], ["api", timeline % 2],
                     ["api", "repos/o/n/issues/8"]]
    data = json.loads(out.read_text())
    assert data["issues"]["8"] == {"missing": True}
    assert [r["from"] for r in data["issues"]["5"]["renames"]] == ["old1", "old2"]
    assert "T" not in done.stdout.split() and "old1" not in done.stdout + done.stderr


@pytest.mark.parametrize("repo", ["o/n/../x", "o", "o/n?x=1", "-X/n", "o/..", "o /n"])
def test_snapshot_refuses_a_bad_repo_name(tmp_path, repo):
    source, _base, _goal, tip = make_source(tmp_path)
    env = _fake_gh(tmp_path)
    done = tool(make_root(tmp_path), "snapshot", "--source", source, "--tip", tip, "--repo=" + repo,
                "--out", tmp_path / "snap.json", **env)
    assert done.returncode == 2 and not (tmp_path / "gh.log").exists(), done.stderr


def test_snapshot_aborts_on_an_error_that_is_not_404(tmp_path):
    source, _base, _goal, tip = make_source(tmp_path)
    env = _fake_gh(tmp_path)
    done = tool(make_root(tmp_path), "snapshot", "--source", source, "--tip", tip, "--repo", "o/n",
                "--out", tmp_path / "snap.json", GH_FAIL="1", **env)
    assert done.returncode != 0 and not (tmp_path / "snap.json").exists(), done.stderr


def test_no_model_or_network_client():
    import ast
    tree = ast.parse(TOOL.read_text(encoding="utf-8"))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            names.add((node.module or "").split(".")[0])
    assert names <= set(sys.stdlib_module_names), names
    assert not names & {"urllib", "http", "socket", "ssl", "smtplib", "ftplib", "asyncio", "requests"}


def test_timing_prints_seconds_and_no_scores(tmp_path):
    source, _base, goal, _tip = make_source(tmp_path)
    done = tool(make_root(tmp_path), "timing", "--source", source, "--commit", goal)
    assert done.returncode == 0 and "build seconds:" in done.stdout, done.stdout + done.stderr
    assert "recall" not in done.stdout


def test_run_refuses_a_snapshot_of_another_tip(tmp_path):
    source, _base, _goal, tip = make_source(tmp_path, record=False)
    done = tool(make_root(tmp_path), "run", "--source", source, "--tip", tip, "--out", tmp_path / "out",
                "--snapshot", snapshot_of(tmp_path, "0" * 40))
    assert done.returncode == 2 and "another tip" in done.stderr, done.stdout + done.stderr


@pytest.mark.parametrize("target, value", [("os.name", "nt"), ("sys.version_info", (3, 9, 0))])
def test_refuses_an_unsupported_host(mod, monkeypatch, target, value):
    owner, name = target.split(".")
    with monkeypatch.context() as patched:
        patched.setattr(getattr(mod, owner), name, value)
        with pytest.raises(mod.Refusal):
            mod._require_host()
    mod._require_host()
