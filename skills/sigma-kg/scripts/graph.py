#!/usr/bin/env python3
"""usage: graph.py build [DIR] [--out FILE]
       graph.py status [DIR]
       graph.py check [DIR]
       graph.py find|who TERM... [--dir DIR] [--depth N] [--budget N]
       graph.py why|history TERM... [--dir DIR]
       graph.py -h | --help

Build a local graph of one git checkout: files, Python functions, imports, declared loader names, the
paths each plan and research record names, every ADR and PDR file with what it governs and supersedes,
every goal decision with the goal it was made in (never its text), the goals the dependency map last read, and the files each goal's commits changed on the default branch. No
model and no network call. DIR (default `.`) is any path in
the checkout. Tracked files are read from the working tree; untracked files are counted, not read. The
output is a sysgraph fragment (docs/system-graph.md); `--out` writes its canonical bytes.

`find` prints the cited nodes and edges around each TERM; `who` the files and goal records that import,
plan or reuse a file (`--depth` is refused: it is always 1); `why` and `history` say what the graph cannot
answer and print the command that can. `--depth` 0..6 (find: 1), `--budget` 1..500 (50), at most 20 TERMs.
For these four: exit 0 answered; 1 invalid graph; 2 usage or refused; 3 partial build; 4 a knowledge gap
was due and not recorded; 5 `why` and `history`.

Parsed facts are cached by content hash in `<main checkout>/.sdlc/state/graph/facts.sqlite`, only when git
ignores it; otherwise the build runs in memory and says why. `status` reads that store and writes nothing.
`status` also lists the decision records that are unplaced. `check` judges the decision records of DIR against
the config and feature registry of the main checkout, and the goal decisions in that checkout's local record and
DIR's tracked store; it needs only git (no `fcntl` or store; a memory reading only for a yearly archive).

Exit 0 done; 1 the produced fragment is invalid (nothing written to --out); 2 usage, or refused (not a git
checkout, no commit, no memory reading, no `fcntl`, Python older than 3.10); 3 partial, `covered N of M`
(over the memory budget at any stage, or a file too large for it; nothing written to --out); 4 --out could
not be written (what was there is left as it was).
`check` exits 0 pass, 1 faults (one line each: `clause N: <ADR|PDR|GoalDecision> <path>: <why>`), 2 usage or cannot tell.

Stdlib only. `fcntl`, `sqlite3` and sibling scripts are imported inside the commands so `--help` works
on a host that lacks them.
"""
import ast
import builtins
import contextlib
import errno
import functools
import hashlib
import importlib.util
import json
import os
import pathlib
import posixpath
import re
import stat
import subprocess
import sys
import time
import types
import warnings

SCRIPTS = pathlib.Path(__file__).resolve().parent
LOOP_SCRIPTS = SCRIPTS.parent.parent / "sigma-loop" / "scripts"

#: Bytes of memory one source byte may need while it is parsed (see docs/knowledge-graph.md, Measurements).
PARSE_COST = 100
CHECK_EVERY = 1000
GIT_TIMEOUT = 300
MAX_EVIDENCE, MAX_CAPABILITIES, MAX_TEXT, MAX_DOC_LINE = 8, 20, 2000, 200
#: sysgraph's limit for an id's name part. It is below its evidence path limit, so it covers both.
MAX_ID_REST = 500
#: An open that failed because the path is no longer what the listing saw.
CHANGED_ERRNOS = (errno.ELOOP, errno.ENOTDIR, errno.ENOENT, errno.ENXIO, errno.EOPNOTSUPP)

#: Tracked code in a language this has no parser for, counted by extension. Docs and data are not languages.
LANGUAGES = {".sh": "sh", ".bash": "sh", ".zsh": "sh", ".ps1": "powershell", ".js": "js", ".jsx": "js",
             ".mjs": "js", ".cjs": "js", ".ts": "ts", ".tsx": "ts", ".go": "go", ".rs": "rs", ".java": "java",
             ".kt": "kt", ".scala": "scala", ".rb": "rb", ".php": "php", ".c": "c", ".h": "c", ".cc": "cpp",
             ".cpp": "cpp", ".hpp": "cpp", ".cs": "cs", ".swift": "swift", ".m": "objc", ".lua": "lua",
             ".pl": "pl", ".r": "r", ".sql": "sql", ".pyi": "pyi"}

_DOC_RE = re.compile(r"\.sdlc/(plans|research)/([^/]+)\.md")
_DRIVE_RE = re.compile(r"^[A-Za-z]:")
_PASS_SUFFIX = re.compile(r"(?:-retro|-controls|-review|-plan-review(?:-[0-9]+)?)$")
_LINES_RE = re.compile(r"(.+?):([0-9]{1,9})(?:-([0-9]{1,9}))?")
_BUILTINS = frozenset(dir(builtins))


class Refusal(Exception):
    """The command cannot run on this host or in this directory (exit 2)."""


@functools.lru_cache(maxsize=None)
def _load(name, directory=LOOP_SCRIPTS):
    spec = importlib.util.spec_from_file_location(name, directory / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ------------------------------------------------------------------------------------------------ git

def _git(root, args, runner=subprocess.run):
    """One git call, bytes in and out: no lazy fetch from a partial clone, no fsmonitor program, no
    optional lock, and none of the variables that would point git at another repository."""
    env = _load("bounded_run").unattended_env()
    env["GIT_NO_LAZY_FETCH"] = "1"
    argv = ["git", "--no-optional-locks", "-c", "core.fsmonitor=false", "-C", str(root), *args]
    try:
        return runner(argv, env=env, capture_output=True, timeout=GIT_TIMEOUT)
    except (OSError, subprocess.SubprocessError) as exc:
        raise Refusal("git could not run: %s" % exc)


def _git_out(root, args, runner, refusal):
    proc = _git(root, args, runner)
    if proc.returncode != 0:
        raise Refusal(refusal)
    return proc.stdout


class Checkout:
    """The view root (the checkout DIR is in) and the main root (which holds the store and config)."""

    def __init__(self, start, runner=subprocess.run):
        out = _git_out(start, ["rev-parse", "--show-toplevel"], runner, "%s is not a git checkout" % start)
        self.view = pathlib.Path(os.fsdecode(out.rstrip(b"\n")))
        self.runner = runner
        self.main = self._main_root()
        self.repo = self.main.name

    def _main_root(self):
        # north_star runs git itself, so the location variables come out of the process for that call.
        names = _load("bounded_run").LOCATION_VARS
        saved = {key: os.environ.pop(key) for key in names if key in os.environ}
        try:
            root, why = _load("north_star").project_root(str(self.view))
        finally:
            os.environ.update(saved)
        if root is None:
            raise Refusal("cannot find the main checkout: %s" % why)
        return pathlib.Path(root)

    def ignored(self, rels):
        """Which of these paths git ignores in the main checkout, which is where the store lives."""
        proc = _git(self.main, ["check-ignore", *rels], self.runner)
        return os.fsdecode(proc.stdout).splitlines()

    def commit_time(self):
        """HEAD's committer time, the only time the graph records (never the clock)."""
        out = _git_out(self.view, ["cat-file", "commit", "HEAD"], self.runner, "this checkout has no commit")
        found = re.search(rb"^committer .*> ([0-9]+) [+-][0-9]{4}$", out, re.M)
        if not found:
            raise Refusal("cannot read HEAD's commit time")
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(int(found.group(1))))

    def tracked(self):
        """{raw path: (mode, object id)} from the index; conflict stages collapse to one."""
        out = _git_out(self.view, ["ls-files", "-s", "-z"], self.runner, "git ls-files failed")
        paths = {}
        for record in out.split(b"\0"):
            if record:
                meta, _, raw = record.partition(b"\t")
                mode, oid, _stage = meta.split(b" ")
                paths.setdefault(raw, (mode, oid))
        return paths

    def untracked_count(self):
        out = _git_out(self.view, ["ls-files", "-o", "--exclude-standard", "-z"], self.runner,
                       "git ls-files failed")
        return out.count(b"\0")


# ------------------------------------------------------------------------------------------------ tree

def bad_path(raw, repo):
    """The path as text, or None when it cannot be an id and an evidence path."""
    try:
        path = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None
    if any(ord(c) < 32 or ord(c) == 127 for c in path):
        return None
    if path.startswith(("/", "\\")) or _DRIVE_RE.match(path) or "::" in path:
        return None
    if ".." in path.replace("\\", "/").split("/"):
        return None
    if len(repo) + 1 + len(path) > MAX_ID_REST:
        return None
    return path


def _doc_kind(path):
    if path.endswith(".py"):
        return "py"
    found = _DOC_RE.fullmatch(path)
    if found:
        return "plan" if found.group(1) == "plans" else "research"
    return None


def _scan(checkout, skipped):
    """(files, languages, algorithm): every tracked regular file inside the view as {path, kind}."""
    view = os.path.realpath(checkout.view)
    parents, files, languages, algorithm = {}, [], {}, "sha1"
    for raw, (mode, oid) in sorted(checkout.tracked().items()):
        if len(oid) == 64:
            algorithm = "sha256"
        if mode in (b"120000", b"160000"):
            _count(skipped, "symlink" if mode == b"120000" else "submodule")
            continue
        path = bad_path(raw, checkout.repo)
        if path is None:
            _count(skipped, "bad_path")
            continue
        full = os.path.join(view, path)
        try:
            info = os.lstat(full)
        except OSError:
            _count(skipped, "missing")
            continue
        if not stat.S_ISREG(info.st_mode):
            _count(skipped, "not_regular")
            continue
        parent = os.path.dirname(full)
        if parent not in parents:
            parents[parent] = os.path.realpath(parent)
        if not (parents[parent] + os.sep).startswith(view + os.sep):
            _count(skipped, "outside_root")
            continue
        language = LANGUAGES.get(os.path.splitext(path)[1].lower())
        if language:
            _count(languages, language)
        files.append({"path": path, "root": view, "kind": _doc_kind(path), "size": info.st_size})
    return files, languages, algorithm


def _count(counts, key, by=1):
    counts[key] = counts.get(key, 0) + by


class _Changed(OSError):
    """The path stopped being the regular file of the size the listing saw."""


def _read(top, path, size):
    """The bytes of `top/path`. Each component is opened from its parent without following a link, so a
    file or a parent folder swapped for a link after the listing cannot lead outside; a FIFO is never
    waited on; and no more than the listed size is read."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    fd = os.open(top, os.O_RDONLY)
    try:
        for part in path.split("/"):
            try:
                child = os.open(part, flags, dir_fd=fd)
            except OSError as exc:
                if exc.errno in CHANGED_ERRNOS:
                    raise _Changed(str(exc))
                raise
            os.close(fd)
            fd = child
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise _Changed("not a regular file")
        with os.fdopen(fd, "rb", closefd=False) as handle:
            data = handle.read(size + 1)
    finally:
        os.close(fd)
    if len(data) > size:
        raise _Changed("grew while being read")
    return data


def blob_id(data, algorithm):
    """The id git would give these bytes as a blob."""
    return hashlib.new(algorithm, b"blob %d\0" % len(data) + data).hexdigest()


# ------------------------------------------------------------------------------------------------ facts

#: Calls that only convert a path, so what matters is their one argument.
_PATH_WRAPPERS = frozenset({"str", "fspath", "Path", "PurePath", "PurePosixPath"})
_PATH_METHODS = frozenset({"resolve", "absolute", "expanduser"})


def _callee(node):
    func = node.func
    return func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else None


def _leaves(expr, assigned, final=False, seen=frozenset()):
    """[(expression, is it below a path join)] that can become the last component of the path `expr`,
    following local assignments, conditionals and the wrappers that only convert a path."""
    if isinstance(expr, ast.Name) and expr.id in assigned and expr.id not in seen:
        return [leaf for value in assigned[expr.id]
                for leaf in _leaves(value, assigned, final, seen | {expr.id})]
    if isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Div):
        return _leaves(expr.right, assigned, True, seen)
    if isinstance(expr, ast.Call):
        if _callee(expr) in ("join", "joinpath") and expr.args:
            return _leaves(expr.args[-1], assigned, True, seen)
        if _callee(expr) in _PATH_METHODS and isinstance(expr.func, ast.Attribute) and not expr.args:
            return _leaves(expr.func.value, assigned, final, seen)
        if _callee(expr) in _PATH_WRAPPERS and len(expr.args) == 1:
            return _leaves(expr.args[0], assigned, final, seen)
    if isinstance(expr, ast.IfExp):
        return _leaves(expr.body, assigned, final, seen) + _leaves(expr.orelse, assigned, final, seen)
    if isinstance(expr, ast.BoolOp):
        return [leaf for value in expr.values for leaf in _leaves(value, assigned, final, seen)]
    return [(expr, final)]


def _reaching(expr, assigned, params):
    """The parameters `expr` is built from, directly or through local assignments."""
    found, seen, stack = set(), set(), [expr]
    while stack:
        for node in ast.walk(stack.pop()):
            if not isinstance(node, ast.Name):
                continue
            if node.id in params:
                found.add(node.id)
            if node.id in assigned and node.id not in seen:
                seen.add(node.id)
                stack.extend(assigned[node.id])
    return found


def _loader_shape(function):
    """What a function that loads a module from a path does with its parameters, or None. It is followed when
    exactly one parameter reaches the last component of the path given to `spec_from_file_location`; if a
    second one reaches the path at all, the name resolves only to a file name that is unique. A whole path
    passed in, or a choice of parameters for the last component, is `unfollowed`."""
    spec = function.args
    positional = [a.arg for a in spec.posonlyargs + spec.args]
    params = set(positional + [a.arg for a in spec.kwonlyargs])
    assigned, calls = {}, []
    for node in ast.walk(function):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    assigned.setdefault(target.id, []).append(node.value)
        elif isinstance(node, ast.Call) and _callee(node) == "spec_from_file_location":
            calls.append(node)
    followed, others, whole = set(), set(), False
    for call in calls:
        path = call.args[1] if len(call.args) > 1 else next(
            (k.value for k in call.keywords if k.arg == "location"), None)
        if path is None:
            continue
        for leaf, final in _leaves(path, assigned):
            if not final and isinstance(leaf, ast.Name) and leaf.id in params:
                whole = True
            else:
                followed |= _reaching(leaf, assigned, params)
        others |= _reaching(path, assigned, params)
    if not followed and not whole:
        return None
    if whole or len(followed) != 1:
        return {"name": function.name, "param": None, "pos": None, "unique": False, "unfollowed": True}
    param = followed.pop()
    return {"name": function.name, "param": param,
            "pos": positional.index(param) if param in positional else None,
            "unique": bool(others - {param}), "unfollowed": False}


def _literal(node):
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _call_fact(node):
    """One call of a plain name. `arg` is the first positional literal; `args` and `kw` are added only
    when a call has more than that."""
    positional, starred = [], False
    for value in node.args:
        starred = starred or isinstance(value, ast.Starred)
        positional.append(None if starred else _literal(value))
    fact = {"name": node.func.id, "arg": positional[0] if positional else None, "line": node.lineno}
    if len(positional) > 1:
        fact["args"] = positional
    keywords = {k.arg: _literal(k.value) for k in node.keywords if k.arg is not None}
    if keywords:
        fact["kw"] = keywords
    return fact


def _python_facts(data):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        tree = ast.parse(data)
    defs, imports, calls, loaders = [], [], [], []
    stack = [(tree, "")]
    while stack:
        node, prefix = stack.pop()
        inner = prefix
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            shape = _loader_shape(node)
            if shape:
                loaders.append(dict(shape, line=node.lineno))
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            inner = prefix + node.name + "."
            doc = (ast.get_docstring(node) or "").split("\n")[0][:MAX_DOC_LINE]
            args = []
            if not isinstance(node, ast.ClassDef):
                spec = node.args
                every = spec.posonlyargs + spec.args + [spec.vararg] + spec.kwonlyargs + [spec.kwarg]
                args = [a.arg for a in every if a is not None]
            defs.append({"name": prefix + node.name, "kind": "class" if isinstance(node, ast.ClassDef)
                         else "function", "args": args, "doc": doc, "line": node.lineno,
                         "end": node.end_lineno or node.lineno, "col": node.col_offset,
                         "parent": prefix.rstrip(".")})
        elif isinstance(node, ast.Import):
            imports += [{"module": a.name, "names": None, "level": 0, "line": node.lineno} for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            imports.append({"module": node.module or "", "names": [a.name for a in node.names],
                            "level": node.level, "line": node.lineno})
        elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id not in _BUILTINS
              and (node.args or node.keywords)):
            calls.append(_call_fact(node))
        stack.extend((child, inner) for child in ast.iter_child_nodes(node))
    defs.sort(key=lambda d: (d["line"], d["col"]))
    imports.sort(key=lambda i: (i["line"], i["module"]))
    calls.sort(key=lambda c: (c["line"], c["name"], c["arg"] or ""))
    loaders.sort(key=lambda shape: (shape["line"], shape["name"]))
    return {"defs": defs, "imports": imports, "calls": calls, "loaders": loaders}


def _facts_of(kind, data):
    """The facts of one file, or {"error": name} for a Python file that does not parse. A `MemoryError`
    or `RecursionError` is not caught here: it depends on the machine, so it is never cached."""
    if kind == "py":
        try:
            return _python_facts(data)
        except (SyntaxError, ValueError) as exc:
            return {"error": type(exc).__name__}
    text = data.decode("utf-8", "replace")
    if kind == "plan":
        return {"spans": [list(item) for item in _load("zones").files_section_spans(text) or []]}
    rows = _load("reuse").reuse_rows_with_lines(text)
    return {"rows": [{"id": row["id"], "capability": row["capability"], "decision": row["decision"],
                      "evidence": row["evidence"], "line": line} for row, line in rows]}


_SHAPES = {"py": ("defs", "imports", "calls", "loaders"), "plan": ("spans",), "research": ("rows",)}


def _well_formed(kind, facts):
    if not isinstance(facts, dict):
        return False
    if kind == "py" and isinstance(facts.get("error"), str):
        return True
    return all(isinstance(facts.get(key), list) for key in _SHAPES[kind])


def _fingerprint():
    """A change to any parser must not serve facts an older one wrote."""
    digest = hashlib.sha256()
    for path in (pathlib.Path(__file__), LOOP_SCRIPTS / "zones.py", LOOP_SCRIPTS / "reuse.py"):
        digest.update(path.read_bytes())
    return digest.hexdigest()


def _key(blob, kind, fingerprint):
    return (blob, kind, fingerprint, "%d.%d" % sys.version_info[:2])


# ------------------------------------------------------------------------------------------------ decisions

def _decision_report(checkout):
    """(`decisions.link_report` of the view, None), or (None, why it cannot be told). Config and the feature registry
    come from the main checkout; records and tracked files from the view."""
    decisions = _load("decisions")
    try:
        tracked = {os.fsdecode(raw): oid.decode("ascii") for raw, (_mode, oid) in checkout.tracked().items()}
        return decisions.link_report(str(checkout.view), str(checkout.main / ".sdlc"), tracked), None
    except (decisions.CannotTell, decisions.architecture_doc.Refusal, OSError, Refusal) as exc:
        return None, decisions.escaped(str(exc))


def _archive_bound():
    """The most bytes one yearly archive of goal decisions may have, or None when memory cannot be read."""
    try:
        return _budget(None) // PARSE_COST
    except Refusal:
        return None


def _goal_decision_report(checkout, algorithm=None):
    """(`decision_record.report`, None), or (None, why it cannot be told). The local record and config come from the
    main checkout, the tracked store from the view, goal files from both. `algorithm` fills each record's `blob`."""
    records, main, view = _load("decision_record"), checkout.main / ".sdlc", checkout.view / ".sdlc"
    digest = functools.partial(blob_id, algorithm=algorithm) if algorithm else None
    try:
        return records.report(main, view, [main / "goals", view / "goals"], _archive_bound, digest), None
    except records.CannotTell as exc:
        return None, _load("decisions").escaped(str(exc))


def decision_id(repo, record):
    """`<KIND>:<repo>/<stem>`; a misnamed file is `<KIND>:<repo>/file/<file name>`, so that it never takes a record's
    id. A name part over the limit is cut and ends in a hash of the raw file name."""
    escaped = _load("decisions").escaped
    rest = "%s/%s" % (escaped(repo), record["id"] or "file/" + escaped(record["name"]))
    if len(rest) > MAX_ID_REST:
        rest = rest[:MAX_ID_REST - 17] + "~" + hashlib.sha256(os.fsencode(record["name"])).hexdigest()[:16]
    return "%s:%s" % (record["kind"], rest)


def _goal_decision_lines(report, why, built=None):
    """`_decision_lines` for the goal decisions; nothing where there is none."""
    if report is not None and not report.records:
        return []
    return _decision_lines(report, why, built, "goal decisions", "goal decisions", ("GoalDecision",))


def _decision_lines(report, why, built=None, said="decisions", counted="decision files", types=("ADR", "PDR")):
    """What `build` and `status` print: the count, then every unplaced record (never truncated). `built` is `build`'s
    fragment, or False where it has none; the node count is read from it. `status` builds no graph and passes None."""
    if report is None:
        return ["%s: cannot tell: %s" % (said, why)]
    escaped = _load("decisions").escaped
    lines = ["%s: %s" % (said, escaped(report.note))] if report.note else []
    count = "%s: %d" % (counted, len(report.records))
    if built is False:
        count += "  nodes: none (the graph was not built)"
    elif built is not None:
        count += "  nodes: %d" % sum(node["type"] in types for node in built["nodes"])
    lines.append(count)
    clauses = {}
    for fault in report.faults:
        if fault.clause < 4:
            clauses.setdefault(fault.paths[0], set()).add(fault.clause)
    lines += ["unplaced: %s %s (%s)" % (one["kind"], escaped(one["path"]),
                                        ", ".join("clause %d" % c for c in sorted(clauses[one["path"]])))
              for one in report.records if one["unplaced"]]
    return lines


# ------------------------------------------------------------------------------------------------ connect

class Graph:
    """Nodes and edges of one view, assembled in memory from per-file facts."""

    def __init__(self, repo, extracted_at, loaders, check):
        self.repo, self.extracted_at, self.loaders, self.check = repo, extracted_at, loaders, check
        self.nodes, self.edges, self.unresolved, self.fact_edges = {}, {}, {}, {}
        self.documented = set()                     # goal numbers a plan or research file is named for
        self.records = {}               # goal or decision id -> the files that name it (a decision: its record)
        self.external, self.unnamed_docs, self.long_qualnames, self.steps = 0, 0, 0, 0

    def _tick(self):
        self.steps += 1
        if self.steps % CHECK_EVERY == 0:
            self.check()

    def file_id(self, path):
        return "File:%s/%s" % (self.repo, path)

    def fact_edge(self, etype, source_id, target_id, evidence, keep=MAX_EVIDENCE):
        """An edge whose evidence is a commit or an issue, not a file line. The first `keep` stay."""
        self._tick()
        found = self.fact_edges.setdefault((etype, source_id, target_id), [])
        if len(found) < keep and evidence not in found:
            found.append(evidence)

    def _edge(self, etype, source_id, target_id, source, file, line, blob, confidence="resolved"):
        self._tick()
        edge = self.edges.setdefault((etype, source_id, target_id), {"evidence": set(), "capabilities": set()})
        edge["evidence"].add((line, file, blob, source, confidence))
        return edge

    def assemble(self, files, after=None, report=None, algorithm="sha1", goal_report=None):
        """`files`: the parsed files as {path, kind, blob, facts}. `after(graph)` adds what is not in a file,
        before the fragment is made. `report`: the decision records, or None.
        `goal_report`: the goal decisions, or None."""
        self.check()
        self.paths = {f["path"] for f in files}
        self.functions = {}             # path -> [(start, end, id)]
        self.modules, self.local_names, self.stems = {}, set(), {}
        for f in files:
            self.nodes[self.file_id(f["path"])] = {"id": self.file_id(f["path"]), "type": "File",
                                                    "name": f["path"]}
            if f["path"].endswith(".py"):
                self._index_module(f["path"])
        for f in files:
            if f["kind"] == "py" and f["facts"] and "error" not in f["facts"]:
                self._definitions(f)
        for f in files:
            self._tick()
            if not f["facts"] or "error" in f["facts"]:
                continue
            if f["kind"] == "py":
                self._imports(f)
                self._loader_calls(f)
            elif f["kind"] in ("plan", "research"):
                self._document(f)
        if report is not None:
            self._decisions(report.records, algorithm)
        if goal_report is not None:
            self._goal_decisions(goal_report.records)
        if after is not None:
            after(self)
        self.check()
        return self.fragment()

    def _decisions(self, records, algorithm):
        """One node per file in a record folder, its `governs` edges, and the `supersedes` edges in force."""
        if not records:
            return
        decisions = _load("decisions")
        repo = decisions.escaped(self.repo)
        repo_id = "Repo:" + repo
        blobs, replaced = {}, set()
        for one in records:                        # no edge where no evidence `file` or anchor can name the record
            path = one["path"]
            if decisions.escaped(path) == path and bad_path(os.fsencode(path), self.repo) == path:
                blobs[path] = one["index_oid"] if one["data"] is None else blob_id(one["data"], algorithm)
        for declarer, target in decisions.supersede_links(records):
            blob = blobs.get(declarer["path"])
            if blob:
                target_id = decision_id(self.repo, target)
                self._edge("supersedes", decision_id(self.repo, declarer), target_id, "doc", declarer["path"],
                           declarer["lines"]["supersedes"], blob)
                replaced.add(target_id)
        for one in records:
            self._tick()
            node_id = decision_id(self.repo, one)
            node = {"id": node_id, "type": one["kind"], "name": one["id"] or decisions.escaped(one["name"])}
            if one["status"] == "superseded" and node_id not in replaced:
                node["no_successor"] = True        # `superseded` with no edge would make the fragment invalid
            elif one["status"]:
                node["status"] = one["status"]
            for key in ("statement", "must_not", "revisit_when"):
                if one[key]:
                    node[key] = one[key][:MAX_TEXT]
            if one["kind"] == "PDR" and not {"status", "statement", "must_not"} <= set(node):
                node["incomplete"] = True
            for key in ("unread", "unplaced"):
                if one[key]:
                    node[key] = True
            self.nodes[node_id] = node
            self.records.setdefault(node_id, set()).add(decisions.escaped(one["path"]))
            for kind in one["unresolved"]:
                _count(self.unresolved, kind)
            blob = blobs.get(one["path"])
            if blob:
                self._governs(node_id, repo_id, one, blob)

    def _goal_decisions(self, records):
        """One node per goal decision, with one edge: `decided_in` to its goal, else `governs` to the repository. No
        text of the record is in either."""
        goal_node = _load("graph_goals", SCRIPTS)._goal
        repo = _load("decisions").escaped(self.repo)
        cited = {}                                 # goal id -> record files, for a goal no plan or research names
        for one in records:
            self._tick()
            node_id = decision_id(self.repo, one)
            node = {"id": node_id, "type": one["kind"], "name": one["name"]}
            for key in ("how", "date", "unread", "unplaced"):
                if one[key]:
                    node[key] = one[key]
            if not one["how"]:
                node["incomplete"] = True
            self.nodes[node_id] = node
            self.records[node_id] = {one["file"] if one["id"] else one["path"]}
            # no edge where the evidence `file` would carry an odd file name, or there are no bytes to anchor on
            if one["id"] is None or not one["blob"] or bad_path(one["file"].encode(), self.repo) is None:
                continue
            if one["goal"] is None:
                target = "Repo:" + repo
                self.nodes.setdefault(target, {"id": target, "type": "Repo", "name": repo})
                self._edge("governs", node_id, target, "doc", one["file"], 1, one["blob"])
            else:
                target = goal_node(self, one["goal"])
                cited.setdefault(target, set()).add(one["file"])
                self._edge("decided_in", node_id, target, "doc", one["file"], 1, one["blob"])
        for target, paths in cited.items():
            self.records.setdefault(target, paths)

    def _governs(self, node_id, repo_id, one, blob):
        """Edges to what the record resolved to, among the nodes that exist; else to the repository."""
        targets = []
        for kind, value in one["targets"]:
            if kind == "repo":
                targets.append(repo_id)
            elif kind == "feature":
                target = "Feature:%s#%s" % (repo_id[len("Repo:"):], value)     # graph_goals' id (#2491)
                self.nodes.setdefault(target, {"id": target, "type": "Feature", "name": value})
                targets.append(target)
            elif value in self.paths:              # a tracked symlink or submodule has no File node
                targets.append(self.file_id(value))
        for target in targets or [repo_id]:
            if target == repo_id:       # only when governed: a Repo node with no edge would have no line to cite
                self.nodes.setdefault(repo_id, {"id": repo_id, "type": "Repo", "name": repo_id[len("Repo:"):]})
            self._edge("governs", node_id, target, "doc", one["path"], one["lines"]["applies_to"], blob)

    def fragment(self):
        edges = [{"type": etype, "from": source_id, "to": target_id, "evidence": list(evidence)}
                 for (etype, source_id, target_id), evidence in self.fact_edges.items()]
        for (etype, source_id, target_id), found in self.edges.items():
            evidence = [{"source": source, "file": file, "line": line, "blob": blob,
                         "extracted_at": self.extracted_at, "confidence": confidence}
                        for line, file, blob, source, confidence in sorted(found["evidence"])[:MAX_EVIDENCE]]
            edge = {"type": etype, "from": source_id, "to": target_id, "evidence": evidence}
            if found["capabilities"]:
                edge["capabilities"] = sorted(found["capabilities"])[:MAX_CAPABILITIES]
            edges.append(edge)
        edges.sort(key=lambda e: (e["type"], e["from"], e["to"]))
        return {"sysgraph_version": "1.1", "repo": self.repo,
                "nodes": [self.nodes[key] for key in sorted(self.nodes)], "edges": edges}

    def _definitions(self, f):
        path, ids, found = f["path"], {}, []
        for d in f["facts"]["defs"]:
            self._tick()
            node_id = "Function:%s/%s::%s" % (self.repo, path, d["name"])
            if node_id in self.nodes:
                node_id += "@%d" % d["line"]
            if len(node_id) - len("Function:") > MAX_ID_REST or node_id in self.nodes:
                self.long_qualnames += 1
                continue
            node = {"id": node_id, "type": "Function", "name": d["name"]}
            if d["kind"] == "class":
                node["kind"] = "class"
            self.nodes[node_id] = node
            parent = ids.get(d["parent"], self.file_id(path))
            self._edge("contains", parent, node_id, "static", path, d["line"], f["blob"], "exact")
            ids[d["name"]] = node_id
            found.append((d["line"], d["end"], node_id))
        self.functions[path] = found

    def _index_module(self, path):
        parts = path[:-len(".py")].split("/")
        self.local_names.update(parts)
        self.stems.setdefault(parts[-1], []).append(path)
        if parts[-1] == "__init__":
            parts = parts[:-1]
        for i in range(len(parts)):
            self.modules.setdefault("/".join(parts[i:]), []).append(path)

    def _at(self, base, parts):
        """The module `parts` under directory `base`: a package, else a .py file."""
        stem = "/".join([base] * bool(base) + list(parts))
        names = [stem + "/__init__.py", stem + ".py"] if parts else [posixpath.join(base, "__init__.py")]
        return next((name for name in names if name in self.paths), None)

    def _absolute(self, directory, parts):
        """(outcome, path): 'file', 'ambiguous_import', 'missing_import' or 'external'."""
        found = self._at(directory, parts) or self._at("", parts)
        if found:
            return "file", found
        if parts[0] in sys.stdlib_module_names:
            return "external", None
        matches = self.modules.get("/".join(parts), [])
        if len(matches) == 1:
            return "file", matches[0]
        if matches:
            return "ambiguous_import", None
        return ("missing_import" if parts[0] in self.local_names else "external"), None

    def _from(self, module, name):
        """The file `from X import name` reaches when X is the file `module`: `name`'s own module if X is a
        package that holds it, else X. Nothing outside X is searched."""
        if name and posixpath.basename(module) == "__init__.py":
            return self._at(posixpath.dirname(module), [name]) or module
        return module

    def _targets(self, path, imported):
        directory = posixpath.dirname(path)
        parts = imported["module"].split(".") if imported["module"] else []
        names = [n for n in imported["names"] or [] if n != "*"] or [None]
        if imported["level"]:
            up = directory.split("/") if directory else []
            if imported["level"] - 1 > len(up):
                yield "missing_import", None
                return
            base = "/".join(up[:len(up) - imported["level"] + 1])
            own = self._at(base, parts)
            for name in names:
                found = self._from(own, name) if own else name and self._at(base, parts + [name])
                yield ("file", found) if found else ("missing_import", None)
            return
        own = self._absolute(directory, parts)
        for name in names:
            if own[0] == "file":
                yield "file", self._from(own[1], name)
                continue
            if name:                            # X is no file here: a folder with no __init__.py
                outcome = self._absolute(directory, parts + [name])
                if outcome[0] in ("file", "ambiguous_import"):
                    yield outcome
                    continue
            yield own

    def _imports(self, f):
        for imported in f["facts"]["imports"]:
            for outcome, target in self._targets(f["path"], imported):
                if outcome == "file":
                    self._edge("imports", self.file_id(f["path"]), self.file_id(target), "static",
                               f["path"], imported["line"], f["blob"])
                elif outcome == "external":
                    self.external += 1
                else:
                    _count(self.unresolved, outcome)

    def _loader_target(self, path, literal, unique=False):
        """(unresolved kind, None) or (None, target path) for `loader("literal")`. With `unique` the file
        beside the caller is not preferred: the loader also takes a folder."""
        if literal is None:
            return "non_literal_loader", None
        name = literal[:-3] if literal.endswith(".py") else literal
        if not name or "/" in name or "\\" in name or ".." in name:
            return "invalid_loader", None
        sibling = posixpath.join(posixpath.dirname(path), name + ".py")
        if not unique and sibling in self.paths:
            return None, sibling
        matches = self.stems.get(name, [])
        if len(matches) == 1:
            return None, matches[0]
        return ("ambiguous_loader" if matches else "missing_loader"), None

    def _loader_calls(self, f):
        """A function the file defines itself decides what its own calls mean: a detected loader is followed
        by its parameter, anything else is not a loader. A declared name keeps the first-argument rule."""
        defs = f["facts"]["defs"]
        classes = {d["name"] for d in defs if d["kind"] == "class"}
        methods = {d["line"] for d in defs if d["parent"] in classes}      # not callable by a plain name
        own = {d["name"].rsplit(".", 1)[-1] for d in defs if d["kind"] == "function" and d["line"] not in methods}
        shapes = {}
        for shape in (s for s in f["facts"]["loaders"] if s["line"] not in methods):
            name = shape["name"]
            same = name not in shapes or all(shapes[name][k] == shape[k] for k in ("param", "pos", "unique"))
            shapes[name] = shape if same else dict(shape, unfollowed=True)
        for call in f["facts"]["calls"]:
            shape = shapes.get(call["name"])
            if shape is None:
                if call["name"] in own or call["name"] not in self.loaders:
                    continue
                kind, target = self._loader_target(f["path"], call["arg"])
            elif shape["unfollowed"]:
                kind, target = "unfollowed_loader", None
            else:
                kind, target = self._loader_target(f["path"], _argument(call, shape), shape["unique"])
            if kind:
                _count(self.unresolved, kind)
            else:
                self._edge("imports", self.file_id(f["path"]), self.file_id(target), "static", f["path"],
                           call["line"], f["blob"])

    def _document(self, f):
        goal = goal_of(posixpath.basename(f["path"])[:-len(".md")])
        if goal is None:
            self.unnamed_docs += 1
            return
        goal_id = "Goal:%s#%s" % (self.repo, goal)
        if goal.isdigit() and len(goal) <= 9:
            self.documented.add(int(goal))
        self.nodes[goal_id] = {"id": goal_id, "type": "Goal", "name": goal}
        self.records.setdefault(goal_id, set()).add(f["path"])
        if f["kind"] == "plan":
            for span, line in f["facts"]["spans"]:
                self._planned(goal_id, f, span, line)
        else:
            for row in f["facts"]["rows"]:
                self._reused(goal_id, f, row)

    def _view_path(self, written):
        """A path a record names, as a file of this view, or None."""
        path = posixpath.normpath(written)
        return path if path in self.paths else None

    def _planned(self, goal_id, f, span, line):
        if "/" not in span and not posixpath.splitext(span)[1]:
            return                              # a word in backticks, not a path
        target = self._view_path(span)
        if target is None:
            _count(self.unresolved, "planned_path")
            return
        self._edge("planned", goal_id, self.file_id(target), "doc", f["path"], line, f["blob"])

    def _reused(self, goal_id, f, row):
        if row["decision"].strip().lower() not in ("reuse", "extend"):
            return
        written = row["evidence"].strip().strip("`")
        ranged = _LINES_RE.fullmatch(written)
        path = self._view_path(ranged.group(1) if ranged else written)
        if path is None:
            _count(self.unresolved, "reuse_evidence")
            return
        target = self.file_id(path)
        if ranged:
            start = int(ranged.group(2))
            end = int(ranged.group(3) or start)
            around = [(b - a, node_id) for a, b, node_id in self.functions.get(path, ())
                      if a <= start and end <= b]
            if around:
                target = min(around)[1]
        edge = self._edge("reused", goal_id, target, "doc", f["path"], row["line"], f["blob"])
        if row["capability"]:
            edge["capabilities"].add(row["capability"][:MAX_TEXT])


def _argument(call, shape):
    """The literal a call gives the loader's parameter, or None."""
    positional = call.get("args", [call["arg"]])
    if shape["pos"] is not None and shape["pos"] < len(positional) and positional[shape["pos"]] is not None:
        return positional[shape["pos"]]
    return call.get("kw", {}).get(shape["param"])


def goal_of(stem):
    """The goal a plan or research file belongs to, from its name, or None."""
    while _PASS_SUFFIX.search(stem):
        stem = _PASS_SUFFIX.sub("", stem)
    if re.fullmatch(r"0[0-9]*-.+", stem):
        return stem                             # a local goal id is `<number>-<slug>`
    found = re.fullmatch(r"([0-9]+)(?:[-.].+)?", stem)
    return found.group(1) if found else None


def canonical(fragment, check=lambda: None):
    """The fragment as compact JSON with sorted keys, built one node or edge at a time so that the memory
    budget is checked while it grows."""
    encoder = json.JSONEncoder(sort_keys=True, separators=(",", ":"))

    def encode(value):
        return encoder.encode(value).encode()

    out, steps = bytearray(b"{"), 0
    for key in sorted(fragment):
        value = fragment[key]
        out += (b"," if len(out) > 1 else b"") + encode(key) + b":"
        if not isinstance(value, list):
            out += encode(value)
            continue
        out += b"["
        for n, item in enumerate(value):
            out += (b"," if n else b"") + encode(item)
            steps += 1
            if steps % CHECK_EVERY == 0:
                check()
        out += b"]"
    out += b"}"
    return out


# ------------------------------------------------------------------------------------------------ commands

def _store():
    return _load("graph_store", SCRIPTS)


def _require_fcntl():
    try:
        import fcntl  # noqa: F401
    except ImportError:
        raise Refusal("this host has no fcntl, so builds cannot lock the store; graph.py needs Linux or macOS")


def _peak_bytes():
    """This process's peak resident memory. Linux reads VmHWM: `ru_maxrss` survives exec there and
    would report the parent's peak."""
    if sys.platform == "darwin":
        import resource
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    with open("/proc/self/status", "rb") as handle:
        for line in handle:
            if line.startswith(b"VmHWM:"):
                return int(line.split()[1]) * 1024
    raise Refusal("cannot read this process's peak memory")


def _budget(sample):
    guard = _load("resource_guard")
    try:
        return (sample or guard.sample)().available // 2
    except guard.Unsupported as exc:
        raise Refusal("cannot read this machine's memory: %s" % exc.reason)


class _OverBudget(Exception):
    pass


def _parse_all(files, algorithm, store, budget, peak, counts):
    """Fill each parsable file's `blob` and `facts`. Returns False when the budget stopped the pass."""
    fingerprint, memo = _fingerprint(), {}
    for f in files:
        if peak() >= budget:
            return False
        if f["kind"] is None:
            continue
        if f["size"] * PARSE_COST > budget - peak():
            _count(counts["skipped"], "too_large")
            continue
        try:
            data = _read(f["root"], f["path"], f["size"])
        except OSError as exc:
            _count(counts["skipped"], "changed" if isinstance(exc, _Changed) else "unreadable")
            counts["not_read"].append(f["path"])
            continue
        f["blob"] = blob_id(data, algorithm)
        key = _key(f["blob"], f["kind"], fingerprint)
        facts = memo.get(key)
        if facts is None and store is not None:
            facts = store.get(key)
        if facts is not None:
            counts["cached"] += 1
        else:
            try:
                facts = _facts_of(f["kind"], data)
            except (RecursionError, MemoryError) as exc:
                f["facts"] = {"error": type(exc).__name__}
            else:
                counts["parsed"] += 1
                if store is not None:
                    store.put(key, facts)
        if facts is None:
            counts["does_not_parse"].append(f["path"])
            counts["covered"] += 1
            continue
        memo[key] = f["facts"] = facts
        counts["covered"] += 1
        if "error" in facts:
            counts["does_not_parse"].append(f["path"])
    counts["used"] = len(memo)
    return True


def _fresh(skipped):
    """The counts of one parsing pass, starting from what the listing skipped."""
    return {"parsed": 0, "cached": 0, "covered": 0, "used": 0, "skipped": dict(skipped), "does_not_parse": [],
            "not_read": []}


def _named(names):
    return ", ".join(names[:20]) + (" and %d more" % (len(names) - 20) if len(names) > 20 else "") or "none"


def _counted(counts):
    return " ".join("%s=%d" % item for item in sorted(counts.items())) or "none"


def _summary(fragment, counts, extra):
    lines = ["parsed: %d  cached: %d" % (counts["parsed"], counts["cached"])]
    if fragment is not None:
        kinds, types = {}, {}
        for node in fragment["nodes"]:
            _count(kinds, node["type"])
        for edge in fragment["edges"]:
            _count(types, edge["type"])
        lines = ["nodes: %d (%s)" % (len(fragment["nodes"]), _counted(kinds)),
                 "edges: %d (%s)" % (len(fragment["edges"]), _counted(types))] + lines
    lines += ["skipped: %s" % _counted(counts["skipped"]),
              "does not parse: %s" % _named(counts["does_not_parse"])]
    if counts["not_read"]:
        lines.append("not read: %s" % _named(counts["not_read"]))
    return lines + extra


def _write_out(out, data):
    """Put `data` at `out` in one step, so a failed write leaves what was there."""
    if os.path.islink(out) or (os.path.exists(out) and not os.path.isfile(out)):
        raise OSError("not a regular file")
    partial = "%s.%s.tmp" % (out, os.urandom(8).hex())
    try:
        with open(partial, "xb") as handle:
            handle.write(data)
        os.replace(partial, out)
    finally:
        with contextlib.suppress(OSError):
            os.unlink(partial)


def assemble(start, sample=None, peak=_peak_bytes, runner=subprocess.run, serialise=True,
             now=time.time):
    """Build the graph of one view and print nothing: what `build` reports and what a query reads. `data` is
    the canonical bytes when `serialise` and the fragment is valid; `complete` is False when the memory
    budget stopped any stage, and `partial` also when a file was too large for it."""
    _require_fcntl()
    import sqlite3
    if getattr(sys, "stdlib_module_names", None) is None:
        raise Refusal("this Python cannot tell standard-library imports apart; graph.py needs 3.10 or newer")
    budget = _budget(sample)
    checkout = Checkout(start, runner)
    extracted_at = checkout.commit_time()
    listed = {}
    files, languages, algorithm = _scan(checkout, listed)
    counts = _fresh(listed)
    total = sum(1 for f in files if f["kind"] is not None)
    for f in files:
        f.setdefault("facts", None)
    store, why = _store().open_store(checkout, _well_formed)
    store_line, fragment = "", None
    try:
        try:
            complete = _parse_all(files, algorithm, store, budget, peak, counts)
            if store is not None:
                store.flush()
                if complete and not counts["skipped"].get("too_large"):
                    store.prune(counts["used"])
        except (sqlite3.Error, _store().UNDECODABLE) as exc:    # a store that fails part way through costs speed
            why = "the store failed: %s" % exc
            store.close()
            store = None
            counts = _fresh(listed)
            for f in files:
                f["facts"] = None
            complete = _parse_all(files, algorithm, None, budget, peak, counts)
        if store is not None:
            store_line = "store: %s%s" % (store.path, " (it was damaged and has been rebuilt)"
                                          if store.rebuilt else "")
        else:
            store_line = "store: memory only, nothing is cached (%s)" % why
    finally:
        if store is not None:
            store.close()

    def check():
        if peak() >= budget:
            raise _OverBudget()

    goals = _load("graph_goals", SCRIPTS)

    def git(args):
        return _git(checkout.view, args, checkout.runner)

    known = goals.read(checkout, now())
    shallow = goals.shallow(git)
    history = []
    loaders, rejected = _load("kg", SCRIPTS).loader_names(checkout.main / ".sdlc")
    graph = Graph(checkout.repo, extracted_at, frozenset(loaders), check)
    decided, why_not = _decision_report(checkout)
    noted, why_not_noted = _goal_decision_report(checkout, algorithm)
    parsed_all, data, findings = complete, None, []
    if complete:
        sysgraph = _load("sysgraph", SCRIPTS)
        schema = sysgraph.load_schema(1)
        try:
            def after(assembled):
                goals.add(assembled, known)
                history.extend(goals.changes(assembled, git, known, shallow))

            fragment = graph.assemble(files, after, decided, algorithm, noted)
            if not counts["skipped"].get("too_large"):
                findings = sysgraph.validate(fragment, schema)
                check()
                if not findings and serialise:
                    data = canonical(fragment, check)
                    check()                 # the peak is a high-water mark: this sees all of the above
        except _OverBudget:
            complete = False
    return types.SimpleNamespace(
        checkout=checkout, graph=graph, fragment=fragment, data=data, findings=findings, files=files,
        counts=counts, languages=languages, algorithm=algorithm, rejected=rejected, store_line=store_line,
        known=known, history=history, shallow=shallow, total=total, budget=budget, complete=complete,
        parsed_all=parsed_all, decided=decided, why_not=why_not,
        noted=noted, why_not_noted=why_not_noted,
        partial=not complete or bool(counts["skipped"].get("too_large")))


def build(start, out=None, sample=None, peak=_peak_bytes, runner=subprocess.run, now=time.time):
    """The `build` command. `sample` and `peak` are the two memory readings, injectable for tests."""
    made = assemble(start, sample, peak, runner, now=now)
    goals, known, history, shallow = _load("graph_goals", SCRIPTS), made.known, made.history, made.shallow
    checkout, graph, fragment, counts = made.checkout, made.graph, made.fragment, made.counts
    languages, rejected, budget = made.languages, made.rejected, made.budget
    complete, parsed_all, total, findings, data = (made.complete, made.parsed_all, made.total, made.findings,
                                                   made.data)
    partial = made.partial
    if graph.long_qualnames:
        _count(counts["skipped"], "long_qualname", graph.long_qualnames)
    if graph.unnamed_docs:
        _count(counts["skipped"], "unnamed_doc", graph.unnamed_docs)

    print("graph: %s at %s" % (checkout.repo, checkout.view))
    extra = ["unresolved: %s" % _counted(graph.unresolved), "unparsed languages: %s" % _counted(languages),
             "external imports: %d" % graph.external, "untracked: %d" % checkout.untracked_count()]
    if rejected:
        extra.append("rejected loader names: %d" % rejected)
    extra += [goals.goals_line(known), *history, *([goals.SHALLOW_LINE] if shallow else [])]
    extra += ["peak memory: %d MiB  budget: %d MiB" % (peak() >> 20, budget >> 20), made.store_line]
    held = False if fragment is None else fragment
    print("\n".join(_summary(fragment, counts, extra) + _decision_lines(made.decided, made.why_not, held)
                    + _goal_decision_lines(made.noted, made.why_not_noted, held)))
    if partial:
        if not parsed_all:
            why = " (memory budget)"
        elif not complete:
            why = ", but the graph built from them went over the memory budget"
        else:
            why = " (%d too large for the memory budget)" % counts["skipped"]["too_large"]
        print("partial: covered %d of %d files%s; --out not written" % (counts["covered"], total, why))
        return 3
    if findings:
        print("\n".join(["the graph is invalid; --out not written"] + findings))
        return 1
    print("sha256: %s" % hashlib.sha256(data).hexdigest())
    if out is not None:
        try:
            _write_out(out, data)
        except OSError as exc:
            sys.stderr.write("graph: cannot write --out %s: %s\n" % (out, exc))
            return 4
    return 0


def status(start, runner=subprocess.run):
    _require_fcntl()
    import sqlite3
    checkout = Checkout(start, runner)
    print("\n".join(_decision_lines(*_decision_report(checkout)) + _goal_decision_lines(
        *_goal_decision_report(checkout))))
    stores = _store()
    store_dir = checkout.main / stores.STORE_REL
    path = store_dir / stores.STORE_FILES[0]
    print("store: %s" % path)
    goals = _load("graph_goals", SCRIPTS)
    if goals.shallow(lambda args: _git(checkout.view, args, checkout.runner)):
        print(goals.SHALLOW_LINE)
    why = stores.refusal(checkout)
    if why:
        print("state: %s (%s)" % ("not ignored" if why.endswith("ignored by git") else "refused", why))
        return 0
    if not path.is_file():
        print("state: absent")
        return 0
    state, rows, note, con, lock = stores.peek(store_dir)
    try:
        print("state: %s%s" % (state, note))
        if rows is None:
            return 0
        print("rows: %d  size: %d bytes" % (rows, path.stat().st_size))
        files, _languages, algorithm = _scan(checkout, {})
        fingerprint, cached, total = _fingerprint(), 0, 0
        for f in files:
            if f["kind"] is None:
                continue
            total += 1
            if state != "ok" or con is None:
                continue
            with contextlib.suppress(OSError, sqlite3.Error, stores.UNDECODABLE):
                key = _key(blob_id(_read(f["root"], f["path"], f["size"]), algorithm), f["kind"], fingerprint)
                cached += con.execute("SELECT count(*) FROM facts WHERE hash=? AND kind=? AND fingerprint=? "
                                      "AND python=?", key).fetchone()[0] > 0
        print("cached for this view: %d of %d" % (cached, total))
        return 0
    finally:
        if con is not None:
            con.close()
        if lock is not None:
            os.close(lock)


def check(start, runner=subprocess.run):
    """The `check` command: the four clauses over the view's decision records, and clauses 1 to 3 over the goal
    decisions. One kind that cannot be told never hides the other's faults."""
    checkout = Checkout(start, runner)
    kinds = (("decisions", "decision records", *_decision_report(checkout)),
             ("goal decisions", "goal decisions", *_goal_decision_report(checkout)))
    unknown, found, faults = False, 0, 0
    for said, counted, report, why in kinds:
        if report is None:
            unknown = True
            sys.stderr.write("graph: %s: cannot tell: %s\n" % (said, why))
            continue
        if report.note:
            print(_load("decisions").escaped(report.note))
        for fault in report.faults:
            print(fault.message)
        if report.records:
            print("%s: %d  faults: %d" % (counted, len(report.records), len(report.faults)))
        found += len(report.records)
        faults += len(report.faults)
    if unknown:
        return 2
    if not found:
        print("no decision records exist")
    return 1 if faults else 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    usage = __doc__.split("\n\n")[0] + "\n"
    if "-h" in argv or "--help" in argv:
        sys.stdout.write(__doc__)
        return 0
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, ValueError):
            stream.reconfigure(errors="backslashreplace")
    command, rest = (argv[0], argv[1:]) if argv else (None, [])
    out = None
    if command in ("find", "who", "why", "history"):
        return _load("graph_query", SCRIPTS).main(command, rest, sys.modules[__name__])
    if command == "build" and "--out" in rest:
        at = rest.index("--out")
        if at + 1 >= len(rest):
            command = None
        else:
            out = rest[at + 1]
            del rest[at:at + 2]
    if command not in ("build", "status", "check") or len(rest) > 1 or any(a.startswith("-") for a in rest):
        sys.stderr.write(usage)
        return 2
    start = rest[0] if rest else "."
    try:
        if command == "build":
            return build(start, out)
        return status(start) if command == "status" else check(start)
    except Refusal as exc:
        sys.stderr.write("graph: %s\n" % exc)
        return 2


if __name__ == "__main__":
    sys.exit(main())
