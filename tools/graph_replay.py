#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Replay past goals and measure whether the local graph helps find reused code (#2489, stage 1).

USAGE
    python3 tools/graph_replay.py snapshot --source FULL --tip TIP --repo OWNER/NAME --out SNAP
    python3 tools/graph_replay.py control  --source FULL --tip TIP
    python3 tools/graph_replay.py timing   --source FULL --commit SHA
    python3 tools/graph_replay.py run      --source FULL --tip TIP --snapshot SNAP --out DIR [--max-seconds N]
    python3 tools/graph_replay.py stage2

The method and the stop rule are in docs/graph-measurement.md. No model is called anywhere.

SAFETY. `--source` is only read: every checkout happens in a clone this tool makes under the system temp
directory and removes. A shallow or partial source, and an `--out` inside this repository's main working
tree, are refused. Only `snapshot` uses the network (`gh api`, GET). Output holds numbers, areas and months,
never issue text or machine paths.

EXIT. 0 done; 1 a leak plant got through, or the leak guard aborted a run; 2 a refusal or usage error;
3 `stage2` with a recorded approval (not implemented); 4 `run` stopped at --max-seconds: run it again.
"""
import argparse
import ast
import collections
import contextlib
import hashlib
import importlib.util
import json
import math
import os
import pathlib
import posixpath
import random
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import warnings

sys.dont_write_bytecode = True

ROOT = pathlib.Path(__file__).resolve().parent.parent
KG_SCRIPTS = ROOT / "skills" / "sigma-kg" / "scripts"
LOOP_SCRIPTS = ROOT / "skills" / "sigma-loop" / "scripts"

# The frozen method. docs/graph-measurement.md states each of these; a test ties the two together.
TIP = "950957edd29a6f5860efaed3eeec740c51d69f4a"
TOP, FEW = 10, 5
MIN_GOALS = 30
THRESHOLD = 10.0
MAX_SOURCE_FILES = 40
MAX_PARTIAL = 0.05
K1, B = 1.2, 0.75
MAX_QUERY = 20
SEED, RESAMPLES = 2489, 10000
STOPWORDS = frozenset((
    "and are but can cannot does for from has have into its make not one only should that the their them "
    "then there these this use was when where which while will with without").split())
NON_GRAPH = ("n1", "n2", "n3", "n4")
ARMS = NON_GRAPH + ("graph",)

DOC = "docs/graph-measurement.md"
TOOL = "tools/graph_replay.py"
SCHEMA_DIR = "skills/sigma-kg/schema"        # every file in it is frozen; in the script folders, the .py files
FROZEN_DIRS = ("skills/sigma-kg/scripts", "skills/sigma-loop/scripts", SCHEMA_DIR)
APPROVAL = "docs/graph-stage2-approval.json"
STORE = ".sdlc/state/graph/"
RECORD_DIRS = (".sdlc/plans", ".sdlc/research", ".sdlc/acceptance")
MANIFESTS = {"plugin.json", "marketplace.json", "package.json", "pyproject.toml", "VERSION", "CHANGELOG.md"}
RECORD_REFUSAL = "goal record found in base tree"

# The subject shapes that make a commit a goal's; the one group that matched is the goal number.
PRIMARY_SUBJECT = re.compile("|".join((
    r"\(#([0-9]+)\) \(#[0-9]+\)$",                                   # title (#G) (#PR)
    r"\(#([0-9]+),? part [0-9]+\) \(#[0-9]+\)$",                      # title (#G, part N) (#PR)
    r"^#([0-9]+)(?![0-9]).*\(#[0-9]+\)$",                              # #G title (#PR)
    r"^Merge pull request #[0-9]+ from [^ ]+/sdlc/([0-9]+)$",           # merge of the goal branch
    r"^sdlc: ([0-9]+)\b")))

Commit = collections.namedtuple("Commit", "sha parent time subject")
Candidate = collections.namedtuple("Candidate", "path name line end text")


class Refusal(Exception):
    """The command does not run (exit 2)."""


class LeakError(Exception):
    """The checkout could show the answer. `clause` names which guard clause refused it."""

    def __init__(self, clause, detail):
        super().__init__("leak guard (%s): %s" % (clause, detail))
        self.clause = clause


def _load(name, directory):
    key = "_graph_replay_" + name
    if key not in sys.modules:
        spec = importlib.util.spec_from_file_location(key, directory / (name + ".py"))
        module = importlib.util.module_from_spec(spec)
        sys.modules[key] = module
        spec.loader.exec_module(module)
    return sys.modules[key]


def _graph():
    return _load("graph", KG_SCRIPTS)


# ------------------------------------------------------------------------------------------------ git

def _env():
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["GIT_NO_LAZY_FETCH"] = "1"
    return env


def _git_proc(repo, *args, data=None):
    argv = ["git", "-c", "core.hooksPath=" + os.devnull, "-c", "core.fsmonitor=false", "-c", "core.autocrlf=false",
            "-c", "commit.gpgsign=false", "-c", "user.name=graph-replay", "-c", "user.email=replay@example.invalid",
            "-C", str(repo), *args]
    return subprocess.run(argv, env=_env(), input=data, capture_output=True, timeout=600)


def _git(repo, *args):
    done = _git_proc(repo, *args)
    if done.returncode != 0:
        raise Refusal("git %s failed: %s" % (args[0], done.stderr.decode("utf-8", "replace").strip()[:300]))
    return done.stdout.decode("utf-8", "surrogateescape")


def _ancestor(repo, sha):
    """Whether `sha` is HEAD or an ancestor of it. Anything but yes or no is a refusal."""
    code = _git_proc(repo, "merge-base", "--is-ancestor", sha, "HEAD").returncode
    if code not in (0, 1):
        raise Refusal("cannot tell whether %s is an ancestor of HEAD" % sha)
    return code == 0


def iso(seconds):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(seconds))


class Blobs:
    """Trees and blob bytes of one repository, read without a checkout."""

    def __init__(self, repo):
        self.repo = repo
        self.proc = None
        self.facts, self.bodies, self.wordsets = {}, {}, {}

    def close(self):
        if self.proc is not None:
            self.proc.stdin.close()
            self.proc.stdout.close()
            self.proc.wait()
            self.proc = None

    def tree(self, rev):
        """{path: blob id} of the regular files at `rev`."""
        found = {}
        for record in _git(self.repo, "ls-tree", "-r", "-z", "--full-tree", rev).split("\0"):
            if record:
                meta, _, path = record.partition("\t")
                mode, kind, sha = meta.split()
                if kind == "blob" and mode.startswith("100"):
                    found[path] = sha
        return found

    def read(self, sha):
        if self.proc is None:
            self.proc = subprocess.Popen(["git", "-C", str(self.repo), "cat-file", "--batch"], env=_env(),
                                         stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.proc.stdin.write(sha.encode() + b"\n")
        self.proc.stdin.flush()
        header = self.proc.stdout.readline().split()
        if len(header) != 3:
            raise Refusal("object %s is missing from the clone" % sha)
        data = self.proc.stdout.read(int(header[2]) + 1)
        return data[:-1]

    def functions(self, sha):
        """[(qualname, line, end, source text)] of one Python blob, from graph.py's own parser."""
        if sha not in self.facts:
            data = self.read(sha)
            lines = re.split(r"\r\n|\r|\n", data.decode("utf-8", "replace"))
            try:
                defs = _graph()._python_facts(data)["defs"]
            except (SyntaxError, ValueError, RecursionError):
                defs = []
            self.facts[sha] = [(d["name"], d["line"], d["end"], "\n".join(lines[d["line"] - 1:d["end"]]))
                               for d in defs if d["kind"] == "function"]
        return self.facts[sha]

    def body_dumps(self, sha):
        if sha not in self.bodies:
            tree = _parse(self.read(sha))
            self.bodies[sha] = frozenset(_body(node) for node in ast.walk(tree)
                                         if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))) if tree else frozenset()
        return self.bodies[sha]

    def wordset(self, sha):
        if sha not in self.wordsets:
            self.wordsets[sha] = frozenset(words(self.read(sha).decode("utf-8", "replace")))
        return self.wordsets[sha]


# ------------------------------------------------------------------------------------------------ paths

def is_test(path):
    parts = path.split("/")
    name = parts[-1]
    return "tests" in parts[:-1] or name.endswith("_test.py") or name.startswith("test_") and name.endswith(".py")


def excluded(path):
    name = posixpath.basename(path)
    return path.startswith(".sdlc/") or name in MANIFESTS or "release-notes" in path.lower()


def is_source(path):
    return path.endswith(".py") and not is_test(path) and not excluded(path)


def is_test_source(path):
    return path.endswith(".py") and is_test(path) and not excluded(path)


def area_of(paths):
    """The most common area of the changed source files: `skills/<name>`, else the top folder."""
    def one(path):
        parts = path.split("/")
        if len(parts) == 1:
            return "(root)"
        return "/".join(parts[:2]) if parts[0] == "skills" and len(parts) > 2 else parts[0]
    counts = collections.Counter(map(one, paths))
    return min(counts, key=lambda a: (-counts[a], a))


# ------------------------------------------------------------------------------------------------ words

def _camel(part):
    return re.sub(r"([A-Z])([A-Z][a-z])", r"\1 \2", re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", part)).split()


def words(text):
    """Every run of letters, digits and `_`, lower-cased, then its snake and camel parts. Camel case is
    split BEFORE lower-casing. Parts and runs shorter than 3 are dropped."""
    found = []
    for run in re.findall(r"[A-Za-z0-9_]+", text):
        full = run.lower()
        snake = [p for p in run.split("_") if p]
        out = [full]
        out += [p.lower() for p in snake if p.lower() != full]
        for part in snake:
            split = _camel(part)
            if len(split) > 1:
                out += [p.lower() for p in split]
        found += [w for w in out if len(w) >= 3]
    return found


def query_words(title, body=""):
    text = re.sub(r"#[0-9]+", " ", "%s\n%s" % (title or "", body or ""))
    return list(dict.fromkeys(w for w in words(text) if w not in STOPWORDS))[:MAX_QUERY]


def title_at(issue, base_time):
    """The title as it read at `base_time`: what the first later rename replaced, else the current one."""
    for rename in sorted(issue.get("renames") or [], key=lambda r: r["at"]):
        if rename["at"] > base_time:
            return rename["from"]
    return issue.get("title") or ""


# ------------------------------------------------------------------------------------------------ goals

def discover(repo, tip):
    """{goal: [its commits, oldest first]} from `tip`'s first-parent line. A commit is a goal's when its
    subject matches PRIMARY_SUBJECT; an EARLIER commit that names #G counts too. A number taken for a goal
    may be a pull request: `measure` excludes it from the snapshot's `is_pr`."""
    log = []
    out = _git(repo, "log", "--first-parent", "--format=%H%x00%P%x00%ct%x00%s", tip)
    for line in out.split("\n"):
        if line:
            sha, parents, stamp, subject = line.split("\0", 3)
            log.append(Commit(sha, parents.split(" ")[0], int(stamp), subject))
    log.reverse()
    primary = collections.defaultdict(list)
    for index, commit in enumerate(log):
        found = PRIMARY_SUBJECT.search(commit.subject)
        if found:
            primary[int(next(filter(None, found.groups())))].append(index)
    goals = {}
    for goal, indexes in sorted(primary.items(), key=lambda item: (item[1][0], item[0])):
        named = re.compile(r"#%d(?![0-9])" % goal)
        earlier = [i for i in range(indexes[0]) if named.search(log[i].subject)]
        goals[goal] = [log[i] for i in earlier + indexes]
    return goals


def changes(repo, commit):
    """[(status letter, old path, new path)] of one commit against its first parent, renames followed."""
    out = _git(repo, "diff-tree", "-r", "-M", "--no-commit-id", "--name-status", "-z", commit.parent, commit.sha)
    fields, found = [f for f in out.split("\0") if f], []
    while fields:
        status = fields.pop(0)[0]
        old = fields.pop(0)
        new = fields.pop(0) if status in "RC" else old
        found.append((status, old, new))
    return found


def changed_files(repo, commits):
    """Base paths the goal changed (source, test) and the number of source files it added."""
    to_base, source, tests, added, touched = {}, set(), set(), set(), set()
    for commit in commits:
        for status, old, new in changes(repo, commit):
            origin = to_base.get(old, old)
            if status == "R":
                to_base.pop(old, None)
                to_base[new] = origin
            if status == "A" and is_source(new):
                added.add(new)
            if status in "AMRD":
                if is_source(new):
                    touched.add(new)
                    source.add(origin)
                elif is_test_source(new):
                    tests.add(origin)
    return {"source": source, "test": tests, "new": len(added), "touched": touched}


# ------------------------------------------------------------------------------------------------ truth

def _parse(data):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            return ast.parse(data)
        except (SyntaxError, ValueError, RecursionError):
            return None


def _body(node):
    return "\n".join(ast.dump(item) for item in node.body)


def _dotted(node):
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return None
    return ".".join([node.id] + parts[::-1])


def _loaded(node):
    """The module name of a `_load("M")` call, or None."""
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "_load" and node.args
            and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
        return node.args[0].value
    return None


def references(data, path, resolve):
    """[((target path, name), bodies of the enclosing functions)] that `ast` alone can follow."""
    tree = _parse(data)
    if tree is None:
        return []
    functions = (ast.FunctionDef, ast.AsyncFunctionDef)
    own = {n.name for n in tree.body if isinstance(n, functions)}
    aliases = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                aliases[alias.asname or alias.name] = resolve(alias.name)
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                aliases.setdefault(alias.asname or alias.name, resolve(alias.name))
        elif isinstance(node, ast.Assign) and _loaded(node.value) is not None:
            for target in node.targets:
                if isinstance(target, ast.Name):
                    aliases[target.id] = resolve(_loaded(node.value))
    found = []
    stack = [(tree, (), "", None)]          # node, enclosing bodies, qualname prefix, (class, its methods)
    while stack:
        node, inside, prefix, owner = stack.pop()
        if isinstance(node, functions):
            inside, prefix = inside + (_body(node),), prefix + node.name + "."
        elif isinstance(node, ast.ClassDef):
            prefix = prefix + node.name + "."
            owner = (prefix, {n.name for n in node.body if isinstance(n, functions)})
        elif isinstance(node, ast.ImportFrom):
            module = resolve(node.module) if node.module else None
            if module:
                found += [((module, alias.name), inside) for alias in node.names]
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and node.id in own:
            found.append(((path, node.id), inside))
        elif isinstance(node, ast.Attribute):
            module = _loaded(node.value)
            base = _dotted(node.value)
            if module is not None and resolve(module):
                found.append(((resolve(module), node.attr), inside))
            elif base in ("self", "cls") and owner and node.attr in owner[1]:
                found.append(((path, owner[0] + node.attr), inside))
            elif base and aliases.get(base):
                found.append(((aliases[base], node.attr), inside))
        stack.extend((child, inside, prefix, owner) for child in ast.iter_child_nodes(node))
    return found


def candidates(blobs, tree, keep=is_source):
    """Every function and method (no classes) of the files `keep` accepts, in path then line order."""
    return [Candidate(path, name, line, end, text) for path in sorted(tree) if keep(path)
            for name, line, end, text in blobs.functions(tree[path])]


def ground_truth(blobs, base, commits):
    """Base candidates (path, qualname) that the goal's commits newly reference and that still exist."""
    tree = blobs.tree(base)
    known = {(c.path, c.name) for c in candidates(blobs, tree)}
    stems = collections.defaultdict(list)
    for path in tree:
        if is_source(path):
            stems[posixpath.basename(path)[:-3]].append(path)
    moved = set()
    for path, sha in tree.items():
        if is_source(path):
            moved |= blobs.body_dumps(sha)
    truth, to_base = set(), {}
    for commit in commits:
        before_tree, after_tree = blobs.tree(commit.parent), blobs.tree(commit.sha)
        edits = changes(blobs.repo, commit)
        origins = []
        for status, old, new in edits:
            origins.append(to_base.get(old, old))
            if status == "R":
                to_base.pop(old, None)
                to_base[new] = origins[-1]
        now = {origin: path for path, origin in to_base.items()}
        for (status, old, new), origin in zip(edits, origins):
            if status not in "AMR" or not is_source(new) or new not in after_tree:
                continue

            def resolve(module, folder=posixpath.dirname(origin)):
                stem = module.split(".")[-1]
                beside = posixpath.join(folder, stem + ".py")
                if beside in tree and is_source(beside):
                    return beside
                found = stems.get(stem, [])
                return found[0] if len(found) == 1 else None

            before = set()
            if status != "A" and old in before_tree:
                before = {t for t, _ in references(blobs.read(before_tree[old]), origin, resolve)}
            after = {t for t, inside in references(blobs.read(after_tree[new]), origin, resolve)
                     if not moved.intersection(inside)}
            for path, name in (after - before) & known:
                current = now.get(path, path)
                if current in after_tree and any(f[0] == name for f in blobs.functions(after_tree[current])):
                    truth.add((path, name))
    return truth


# ------------------------------------------------------------------------------------------------ scores

def bm25(cands, query, others=()):
    """BM25 scores of `cands` then `others`; the corpus statistics come from `cands` alone."""
    def document(c):
        counts = collections.Counter(words(c.text))
        named, placed = set(words(c.name.rsplit(".", 1)[-1])), set(words(c.path))
        for word in query:
            counts[word] += 2 * (word in named) + (word in placed)
        return counts, c.end - c.line + 1

    docs = [document(c) for c in cands]
    n = len(docs)
    mean = sum(length for _, length in docs) / n if n else 1
    idf = {w: math.log(1 + (n - df + 0.5) / (df + 0.5))
           for w in query for df in [sum(1 for counts, _ in docs if counts[w] > 0)]}
    scores = []
    for counts, length in docs + [document(c) for c in others]:
        norm = K1 * (1 - B + B * length / mean)
        scores.append(sum(idf[w] * counts[w] * (K1 + 1) / (counts[w] + norm) for w in query if counts[w] > 0))
    return scores


def _scaled(scores, top):
    return [s / top if top else 0.0 for s in scores]


def _files_of(blobs, tree, keep, query):
    """(function candidates, S' per candidate, F per file) over the files `keep` accepts. A file with no
    function is scored on its own text and path."""
    cands = candidates(blobs, tree, keep)
    having = {c.path for c in cands}
    bare = []
    for path in sorted(tree):
        if keep(path) and path not in having:
            text = blobs.read(tree[path]).decode("utf-8", "replace")
            bare.append(Candidate(path, "", 1, len(re.split(r"\r\n|\r|\n", text)), text))
    raw = bm25(cands, query, bare)
    top = max(raw[:len(cands)], default=0) or max(raw, default=0)
    scaled = _scaled(raw, top)
    files = {}
    for c, score in zip(cands + bare, scaled):
        files[c.path] = max(score, files.get(c.path, 0.0))
    return cands, scaled[:len(cands)], files


def neighbours(graph):
    """{path: paths} joined by an `imports` edge either way, or `planned`/`reused` by the same Goal node."""
    prefix = "File:%s/" % graph.repo
    near, records = collections.defaultdict(set), collections.defaultdict(set)

    def path_of(node_id):
        return node_id.split(":", 1)[1].split("/", 1)[1].split("::", 1)[0]

    for etype, source, target in graph.edges:
        if etype == "imports":
            a, b = source[len(prefix):], target[len(prefix):]
            near[a].add(b)
            near[b].add(a)
        elif etype in ("planned", "reused"):
            records[source].add(path_of(target))
    for group in records.values():
        for path in group:
            near[path] |= group
    for path, found in near.items():
        found.discard(path)
    return near


def arm_scores(blobs, tree, graph, query):
    """(candidates, {arm: scores}, F per source file, N per file)."""
    cands, plain, files = _files_of(blobs, tree, is_source, query)
    near = neighbours(graph)
    linked = {path: max((files.get(other, 0.0) for other in near.get(path, ())), default=0.0) for path in tree}
    holding = collections.defaultdict(set)
    names = {c.name.rsplit(".", 1)[-1].lower() for c in cands}
    for path, sha in tree.items():
        if is_source(path):
            for name in names & blobs.wordset(sha):
                holding[name].add(path)
    counts = [math.log(1 + len(holding.get(c.name.rsplit(".", 1)[-1].lower(), set()) - {c.path})) for c in cands]
    popular = _scaled(counts, max(counts, default=0))
    arms = {arm: [] for arm in ARMS}
    for c, s, r in zip(cands, plain, popular):
        f = files.get(c.path, 0.0)
        arms["n1"].append(s)
        arms["n2"].append(s + 0.5 * f)
        arms["n3"].append(s + 0.25 * r)
        arms["n4"].append(s + 0.5 * f + 0.25 * r)
        arms["graph"].append(s + 0.5 * f + 0.25 * linked.get(c.path, 0.0))
    return cands, arms, files, linked


def top_keys(cands, scores):
    order = sorted(range(len(cands)), key=lambda i: (-scores[i], cands[i].path, cands[i].line))
    return [(cands[i].path, cands[i].name) for i in order]


def recall(ranked, truth):
    return [len(set(ranked[:k]) & truth) / len(truth) for k in (TOP, FEW)]


def shipped_find(graph, query, cands):
    """The shipped `find`, word by word: its Function nodes that are candidates, lists merged round-robin."""
    G = _load("graph_query", KG_SCRIPTS)
    known = {(c.path, c.name) for c in cands}
    lists = []
    for word in query:
        found = G.match(graph.nodes, word)[0]
        kept = []
        for node_id in G.walk(graph, [found], 2, 10000)[0] if found else []:
            if node_id.startswith("Function:"):
                path, _, name = node_id.split(":", 1)[1].split("/", 1)[1].partition("::")
                key = (path, re.sub(r"@[0-9]+$", "", name))
                if key in known:                        # no classes, no test files
                    kept.append(key)
        lists.append(kept)
    merged = {}
    for rank in range(max(map(len, lists), default=0)):
        for kept in lists:
            if rank < len(kept):
                merged[kept[rank]] = True
    return list(merged)[:TOP]


def recorded_reuse(blobs, tip_tree, goal, cands):
    """Candidates the goal's own research record marks reuse or extend, by evidence line range."""
    sha = tip_tree.get(".sdlc/research/%d.md" % goal)
    if sha is None:
        return set()
    rows = _load("reuse", LOOP_SCRIPTS).reuse_rows_with_lines(blobs.read(sha).decode("utf-8", "replace"))
    found = set()
    for row, _line in rows:
        written = re.fullmatch(r"(.+?):([0-9]{1,9})(?:-([0-9]{1,9}))?", row["evidence"].strip().strip("`"))
        if row["decision"].strip().lower() in ("reuse", "extend") and written:
            start, end = int(written.group(2)), int(written.group(3) or written.group(2))
            around = [(c.end - c.line, c.line, c.name) for c in cands
                      if c.path == written.group(1) and c.line <= start and end <= c.end]
            if around:
                found.add((written.group(1), min(around)[2]))
    return found


# ------------------------------------------------------------------------------------------------ guard

def check_base(clone, goal, base, commits):
    """Refuse a checkout that could show the goal's answer. Four clauses, each able to refuse alone."""
    head = _git(clone, "rev-parse", "HEAD").strip()
    if head != base:
        raise LeakError("head", "HEAD is not the base commit")
    listed = _git(clone, "status", "--porcelain", "-z", "--ignored", "--untracked-files=all").split("\0")
    stray = [entry for entry in listed if entry and not entry[3:].startswith(STORE)]
    if stray:
        raise LeakError("dirty", "the checkout holds changed or extra files")
    for sha in commits:
        if _ancestor(clone, sha):
            raise LeakError("ancestor", "a goal commit is in the checked out history")
    tracked = _git(clone, "ls-tree", "-r", "-z", "--name-only", base, "--", *RECORD_DIRS).split("\0")
    own = [p for p in tracked if p and _graph().goal_of(posixpath.splitext(posixpath.basename(p))[0]) == str(goal)]
    if own:
        raise LeakError("record", RECORD_REFUSAL)


def _prepare(clone, rev):
    keep = "/" + STORE.rstrip("/")
    _git(clone, "clean", "-xfdq", "-e", keep)
    _git(clone, "checkout", "-q", "-f", "--detach", rev)
    _git(clone, "clean", "-xfdq", "-e", keep)


def check_source(source):
    if _git(source, "rev-parse", "--is-shallow-repository").strip() != "false":
        raise Refusal("the source is a shallow clone; use a full clone")
    promised = _git_proc(source, "config", "--get-regexp",
                         r"^(remote\..*\.(promisor|partialclonefilter)|extensions\.partialclone)$")
    common = pathlib.Path(source, _git(source, "rev-parse", "--git-common-dir").strip())
    if promised.stdout.strip() or list(common.glob("objects/pack/*.promisor")):
        raise Refusal("the source is a partial clone; use a full clone")


def check_outside(out):
    common = os.path.join(str(ROOT), _git(ROOT, "rev-parse", "--git-common-dir").strip())
    main = os.path.dirname(os.path.realpath(common))
    real = os.path.realpath(out)
    if (real + os.sep).startswith(main + os.sep):
        raise Refusal("--out is inside this repository's working tree; choose a scratch directory")


@contextlib.contextmanager
def scratch_clone(source):
    """A private clone of `source` under the temp directory, removed on the way out."""
    top = tempfile.mkdtemp(prefix="graph-replay-")
    try:
        clone = pathlib.Path(top) / "clone"
        _git(top, "clone", "-q", "--no-hardlinks", "--no-checkout", os.path.realpath(source), str(clone))
        with open(clone / ".git" / "info" / "exclude", "a", encoding="utf-8") as exclude:
            exclude.write("\n" + STORE + "\n")      # so the graph's cache is used at bases that do not ignore it
        yield clone
    finally:
        shutil.rmtree(top, ignore_errors=True)


# ------------------------------------------------------------------------------------------------ freeze

def _frozen_problem(root, rel):
    """Why `rel` is not exactly what HEAD holds, or None."""
    top = os.path.realpath(root)
    path = os.path.join(top, rel)
    if os.path.realpath(path) != os.path.join(top, rel):
        return "a symlink"
    tracked = _git_proc(root, "ls-files", "--error-unmatch", "--", rel).returncode == 0
    if not tracked:
        return "not tracked"
    if _git_proc(root, "diff", "--quiet", "--no-ext-diff", "--no-textconv", "HEAD", "--", rel).returncode != 0:
        return "not committed"
    return None


def _frozen_file(rel):
    return rel.endswith(".py") or rel.startswith(SCHEMA_DIR + "/")


def check_frozen(root):
    """Refuse unless the rule, this tool and the code it loads are committed; return what was frozen."""
    listed = _git_proc(root, "ls-files", "-z", "--", *FROZEN_DIRS).stdout.decode("utf-8", "replace")
    rels = {p for p in listed.split("\0") if p and _frozen_file(p)}
    for folder in FROZEN_DIRS:
        found = {p.relative_to(root).as_posix() for p in (root / folder).rglob("*") if p.is_file()}
        rels |= {p for p in found if _frozen_file(p)}
    for rel in [DOC, TOOL] + sorted(rels):
        why = _frozen_problem(root, rel)
        if why:
            raise Refusal("the rule is not frozen: %s is %s" % (rel, why))
    return {"rule_commit": _git(root, "log", "-1", "--format=%H", "--", DOC).strip(),
            "hashes": {rel: _git(root, "rev-parse", "HEAD:" + rel).strip() for rel in (DOC, TOOL) + FROZEN_DIRS}}


# ------------------------------------------------------------------------------------------------ one goal

def _usable(clone, commits):
    """The reason a goal cannot be measured from its commits alone, or None."""
    if not commits[0].parent:
        return "no parent commit"
    count = len(changed_files(clone, commits)["touched"])
    if not count:
        return "no non-test .py change"
    if count > MAX_SOURCE_FILES:
        return "more than %d non-test .py files" % MAX_SOURCE_FILES
    return None


def measure(clone, blobs, tip_tree, goal, commits, issue):
    """One goal's record: an exclusion with its reason, or its figures."""
    if issue is None:
        raise Refusal("the snapshot has no entry for goal %d; take a new snapshot" % goal)
    why = ("issue not found (404)" if issue.get("missing") else "not an issue" if issue.get("is_pr")
           else _usable(clone, commits))
    if why:
        return {"goal": goal, "excluded": why}
    base = commits[0].parent
    try:
        _prepare(clone, base)
        check_base(clone, goal, base, [c.sha for c in commits])
    except LeakError as leak:
        if leak.clause != "record":
            raise
        return {"goal": goal, "excluded": RECORD_REFUSAL}
    made = _graph().assemble(str(clone), serialise=False)
    if made.partial or made.findings or made.fragment is None:
        return {"goal": goal, "excluded": "partial build"}
    tree = blobs.tree(base)
    files = changed_files(clone, commits)
    truth = ground_truth(blobs, base, commits)
    base_time = iso(int(_git(clone, "log", "-1", "--format=%ct", base).strip()))
    first = iso(commits[0].time)
    record = {"goal": goal, "excluded": None, "late": issue["created_at"] > first,
              "before_base": issue["created_at"] < base_time, "month": first[:7],
              "area": area_of(files["touched"]), "truth_n": len(truth), "new_files": files["new"],
              "arms": {}, "body": {}, "find": None, "files": {}, "recorded": None}
    title = title_at(issue, base_time)
    query = query_words(title)
    for name, asked in (("arms", query), ("body", query_words(title, issue.get("body")))):
        cands, scores, source_files, linked = arm_scores(blobs, tree, made.graph, asked)
        ranked = {arm: top_keys(cands, scores[arm]) for arm in ARMS}
        if truth:
            record[name] = {arm: recall(ranked[arm], truth) for arm in ARMS}
        if name == "body":
            continue
        if truth:
            record["find"] = recall(shipped_find(made.graph, asked, cands), truth)[0]
        written = recorded_reuse(blobs, tip_tree, goal, cands)
        if written:
            record["recorded"] = {arm: recall(ranked[arm], written) for arm in ARMS}
        test_files = _files_of(blobs, tree, is_test_source, asked)[2]
        for kind, scored in (("source", source_files), ("test", test_files)):
            wanted = {p for p in files[kind] if p in scored}
            if wanted:
                plain = sorted(scored, key=lambda p: (-scored[p], p))
                joined = sorted(scored, key=lambda p: (-scored[p] - 0.25 * linked.get(p, 0.0), p))
                record["files"][kind] = {"plain": recall(plain, wanted), "graph": recall(joined, wanted)}
    return record


# ------------------------------------------------------------------------------------------------ report

def verdict(n, partial, built, points, tip):
    if tip != TIP:
        return "no verdict (tip is not the frozen TIP)"
    if n < MIN_GOALS or (built and partial / built > MAX_PARTIAL):
        return "no verdict (do not push)"
    if round(points, 9) >= THRESHOLD:
        return "function candidates may be pushed"
    return "do not push"


def _mean(values):
    return sum(values) / len(values) if values else 0.0


def _pct(value):
    return "%.1f" % (100 * value)


def _means(records, field, lines):
    for arm in ARMS:
        lines.append("| %s | %s | %s |" % (arm, _pct(_mean([r[field][arm][0] for r in records])),
                                          _pct(_mean([r[field][arm][1] for r in records]))))


def _table(lines, title, records, field="arms"):
    lines += ["", "## %s" % title, "", "n = %d" % len(records)]
    if records:
        lines += ["", "| arm | recall@10 | recall@5 |", "| --- | --- | --- |"]
        _means(records, field, lines)


def render_report(records, header):
    reasons = collections.Counter(r["excluded"] for r in records if r["excluded"])
    measured = [r for r in records if not r["excluded"]]
    empty = [r for r in measured if not r["truth_n"]]
    if empty:
        reasons["no reused function"] = len(empty)
    primary = [r for r in measured if r["truth_n"] and not r["late"]]
    late = [r for r in measured if r["truth_n"] and r["late"]]
    n, partial = len(primary), reasons.get("partial build", 0)
    means = {arm: _mean([r["arms"][arm][0] for r in primary]) for arm in ARMS}
    best = max(NON_GRAPH, key=lambda arm: means[arm])
    diffs = [100 * (r["arms"]["graph"][0] - r["arms"][best][0]) for r in primary]
    points = 100 * (means["graph"] - means[best])
    said = verdict(n, partial, len(measured) + partial, points, header["tip"])
    lines = ["# Graph replay report", "", "**Verdict: %s**" % said, "",
             "The verdict is about this exact ranker only. The shipped `find` does not rank.", "",
             "- tip: %s" % header["tip"], "- rule commit: %s" % header["rule_commit"],
             "- snapshot sha256: %s" % header["snapshot_sha256"]]
    lines += ["- %s: %s" % item for item in sorted(header["hashes"].items())]
    _table(lines, "Primary: reused functions", primary)
    if primary:
        lines += ["", "Strongest non-graph arm: %s" % best,
                  "graph minus %s, in points of recall@10: mean %.1f, median %.1f" % (best, points,
                                                                                  statistics.median(diffs))]
        if n > 1:
            low, mid, high = statistics.quantiles(diffs, n=4)
            rng = random.Random(SEED)
            boots = sorted(_mean(rng.choices(diffs, k=n)) for _ in range(RESAMPLES))
            lines.append("quartiles %.1f / %.1f / %.1f" % (low, mid, high))
            lines.append("95%% interval (bootstrap, %d resamples, seed %d): %.1f to %.1f"
                         % (RESAMPLES, SEED, boots[int(0.025 * RESAMPLES)], boots[int(0.975 * RESAMPLES) - 1]))
        lines.append("wins/ties/losses: %d/%d/%d" % (sum(d > 0 for d in diffs), sum(d == 0 for d in diffs),
                                                     sum(d < 0 for d in diffs)))
        lines.append("median reused functions per goal: %g" % statistics.median(r["truth_n"] for r in primary))
        lines.append("shipped find, recall@10: %s" % _pct(_mean([r["find"] for r in primary])))
        for key, title in (("area", "By area"), ("month", "By month")):
            lines += ["", "## %s" % title, "", "| %s | n | graph | %s | difference |" % (key, best),
                      "| --- | --- | --- | --- | --- |"]
            for value in sorted({r[key] for r in primary}):
                group = [r for r in primary if r[key] == value]
                a, b = (_mean([r["arms"][arm][0] for r in group]) for arm in ("graph", best))
                lines.append("| %s | %d | %s | %s | %.1f |" % (value, len(group), _pct(a), _pct(b), 100 * (a - b)))
    _table(lines, "Secondary: title and body (may contain later edits)", primary, "body")
    lines += ["", "## Filed after the goal's first commit", "", "Filed after the goal's first commit: %d" % len(late)]
    if late:
        lines += ["", "| arm | recall@10 | recall@5 |", "| --- | --- | --- |"]
        _means(late, "arms", lines)
    _table(lines, "Filed before the base commit (descriptive)", [r for r in primary if r["before_base"]])
    lines += ["", "## Changed files that existed at base (all measured goals)", ""]
    for kind in ("source", "test"):
        group = [r["files"][kind] for r in measured if kind in r["files"]]
        for name in ("plain", "graph"):
            lines.append("- %s files, %s, n = %d: recall@10 %s, recall@5 %s" % (
                kind, name, len(group), _pct(_mean([g[name][0] for g in group])),
                _pct(_mean([g[name][1] for g in group]))))
    lines.append("- new files (unfindable, not scored): %d" % sum(r["new_files"] for r in measured))
    _table(lines, "Recorded reuse and extend rows", [r for r in measured if r["recorded"]], "recorded")
    lines += ["", "## Exclusions", "", "goals seen: %d" % len(records)]
    lines += ["- %s: %d" % item for item in sorted(reasons.items())]
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------------------------------------ commands

def _require_host():
    if os.name != "posix" or sys.version_info < (3, 10):
        raise Refusal("this tool needs Linux or macOS and Python 3.10 or newer")


def cmd_snapshot(args):
    name = re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*/([A-Za-z0-9_.-]+)", args.repo)
    if not name or name.group(1) in (".", ".."):
        raise Refusal("--repo must be OWNER/NAME")
    check_source(args.source)
    check_outside(args.out)

    def get(path, goal):
        done = subprocess.run(["gh", "api", path], capture_output=True, timeout=120)
        if done.returncode != 0:
            if b"HTTP 404" in done.stderr:
                return None
            raise Refusal("gh api failed for issue %d; nothing is written" % goal)
        return json.loads(done.stdout)

    issues = {}
    for goal in discover(args.source, args.tip):
        path = "repos/%s/issues/%d" % (args.repo, goal)
        issue = get(path, goal)
        if issue is None:
            issues[str(goal)] = {"missing": True}
            continue
        renames, page = [], 1
        while "pull_request" not in issue:
            events = get("%s/timeline?per_page=100&page=%d" % (path, page), goal)
            if events is None:
                raise Refusal("the timeline of issue %d is missing; nothing is written" % goal)
            renames += [{"at": e["created_at"], "from": e["rename"]["from"]}
                        for e in events if e.get("event") == "renamed"]
            if len(events) < 100:
                break
            page += 1
        issues[str(goal)] = {"title": issue.get("title") or "", "body": issue.get("body") or "",
                             "created_at": issue["created_at"], "is_pr": "pull_request" in issue,
                             "renames": renames}
    out = pathlib.Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"repo": args.repo, "tip": args.tip, "issues": issues}), encoding="utf-8")
    print("snapshot: %d goals" % len(issues))
    return 0


def cmd_control(args):
    """Plant one leak per guard clause on the first usable goal; each must be refused by its own clause."""
    check_source(args.source)
    with scratch_clone(args.source) as clone:
        for goal, commits in discover(clone, args.tip).items():
            base, shas = commits[0].parent, [c.sha for c in commits]
            if _usable(clone, commits) or _git_proc(clone, "rev-parse", "--verify", "-q", base + "^").returncode:
                continue
            _prepare(clone, base)
            try:
                check_base(clone, goal, base, shas)
            except LeakError as leak:
                if leak.clause == "record":
                    continue
                print("control: the honest base of goal %d was refused: %s" % (goal, leak), file=sys.stderr)
                return 1
            break
        else:
            raise Refusal("no usable goal to plant a leak on")

        def committed(path=None):
            if path:
                _write(path)
                _git(clone, "add", "-f", "--", path)
            _git(clone, "commit", "-q", "--allow-empty", "--no-verify", "-m", "planted")
            return _git(clone, "rev-parse", "HEAD").strip()

        def _write(path):
            (clone / path).parent.mkdir(parents=True, exist_ok=True)
            (clone / path).write_text("## Files\n", encoding="utf-8")

        def older():
            _prepare(clone, base + "^")
            return base

        def untracked():
            _prepare(clone, base)
            _write(str(pathlib.Path(".sdlc", "plans", "answers.md")))
            return base

        def after():
            _prepare(clone, commits[0].sha)
            return committed()                   # a child of a goal commit: not itself in the goal's list

        def record():
            _prepare(clone, base)
            return committed(".sdlc/plans/%d-pass2.md" % goal)

        print("control: goal %d" % goal)
        failed = 0
        for name, clause, plant in (("older-ancestor", "head", older), ("untracked-answers", "dirty", untracked),
                                    ("after-goal-commit", "ancestor", after),
                                    ("committed-record", "record", record)):
            claimed = plant()
            try:
                check_base(clone, goal, claimed, shas)
            except LeakError as leak:
                if leak.clause == clause:
                    print("%s: refused by %s" % (name, clause))
                    continue
                print("control: plant %s was refused by %s, not by %s" % (name, leak.clause, clause),
                      file=sys.stderr)
            else:
                print("control: plant %s got through" % name, file=sys.stderr)
            failed = 1
        return failed


def cmd_timing(args):
    _require_host()
    check_source(args.source)
    with scratch_clone(args.source) as clone:
        _prepare(clone, args.commit)
        started = time.monotonic()
        made = _graph().assemble(str(clone), serialise=False)
        print("build seconds: %.1f (files: %d, partial: %s)" % (time.monotonic() - started, made.total,
                                                                made.partial))
    return 0


def _finished(path, header):
    """The goals already in `path`. A line cut off by a kill is dropped; other inputs are refused."""
    records, lines = [], []
    if path.exists():
        for line in path.read_text(encoding="utf-8").split("\n"):
            try:
                records.append(json.loads(line))
            except ValueError:
                break
            lines.append(line)
    if records and records[0] != {"header": header}:
        raise Refusal("inputs changed since %s was started; use a new --out" % path.name)
    if not records:
        lines = [json.dumps({"header": header}, sort_keys=True)]
    temp = path.with_name(path.name + ".tmp")          # a kill mid-write must not lose the finished goals
    temp.write_text("".join(line + "\n" for line in lines), encoding="utf-8")
    os.replace(temp, path)
    return records[1:]


def cmd_run(args):
    _require_host()
    started = time.monotonic()
    frozen = check_frozen(ROOT)
    check_source(args.source)
    check_outside(args.out)
    raw = pathlib.Path(args.snapshot).read_bytes()
    snapshot = json.loads(raw)
    if snapshot.get("tip") != args.tip:
        raise Refusal("the snapshot was taken for another tip")
    header = dict(frozen, tip=args.tip, snapshot_sha256=hashlib.sha256(raw).hexdigest())
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    log = out / "goals.jsonl"
    records = _finished(log, header)
    done = {r["goal"] for r in records}
    with scratch_clone(args.source) as clone, contextlib.closing(Blobs(clone)) as blobs:
        tip_tree = blobs.tree(args.tip)
        goals = discover(clone, args.tip)
        for goal, commits in goals.items():
            if goal in done:
                continue
            if time.monotonic() - started >= args.max_seconds:
                print("stopped after %d of %d goals; run again with the same --out" % (len(records), len(goals)))
                return 4
            record = measure(clone, blobs, tip_tree, goal, commits, snapshot["issues"].get(str(goal)))
            records.append(record)
            with open(log, "a", encoding="utf-8") as handle:
                handle.write(json.dumps(record, sort_keys=True) + "\n")
                handle.flush()
                os.fsync(handle.fileno())
    report = render_report(sorted(records, key=lambda r: r["goal"]), header)
    (out / "report.md").write_text(report, encoding="utf-8")
    print("report.md written for %d goals" % len(records))
    return 0


def cmd_stage2(_args):
    """Stage 2 is not built. The only approval read is the committed file; nothing else counts."""
    data = {}
    if _frozen_problem(ROOT, APPROVAL) is None:
        try:
            loaded = json.loads((ROOT / APPROVAL).read_text(encoding="utf-8"))
            data = loaded if isinstance(loaded, dict) else {}
        except (OSError, ValueError):
            pass
    approved = isinstance(data.get("approved_by"), str) and bool(data["approved_by"].strip())
    limit = data.get("spending_limit_usd")
    limited = type(limit) in (int, float) and 0 < limit < math.inf
    if not approved:
        print("stage2: no recorded approval", file=sys.stderr)
        return 2
    if not limited:
        print("stage2: no spending limit", file=sys.stderr)
        return 2
    print("stage2: stage 2 is not implemented", file=sys.stderr)
    return 3


def main(argv=None):
    parser = argparse.ArgumentParser(description="Replay past goals against the local graph (no model).")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, handler, flags in (("snapshot", cmd_snapshot, ("source", "tip", "repo", "out")),
                                 ("control", cmd_control, ("source", "tip")),
                                 ("timing", cmd_timing, ("source", "commit")),
                                 ("run", cmd_run, ("source", "tip", "snapshot", "out")),
                                 ("stage2", cmd_stage2, ())):
        command = commands.add_parser(name)
        command.set_defaults(handler=handler)
        for flag in flags:
            command.add_argument("--" + flag, required=True)
        if name == "run":
            command.add_argument("--max-seconds", type=float, default=6000)
    args = parser.parse_args(argv)
    for flag in ("tip", "commit"):
        if getattr(args, flag, "x").startswith("-"):
            parser.error("--%s must be a commit" % flag)
    for name in [k for k in os.environ if k.startswith("GIT_")]:
        del os.environ[name]
    try:
        return args.handler(args)
    except LeakError as leak:
        print("graph_replay: %s; the run is aborted" % leak, file=sys.stderr)
        return 1
    except Refusal as refusal:
        print("graph_replay: %s" % refusal, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
