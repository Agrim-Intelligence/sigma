#!/usr/bin/env python3
"""Functions a goal added that resemble existing ones (#2492): a list for the reviewer, never a finding.

Read by `reuse.py resemble` and by the code-review and pr-review briefs. No exit code and no verdict depends on it.
It compares SHAPE only, so look-alikes that follow different rules are listed by design (the reader decides: if one
changes, must the other?), and the same rule rewritten in another shape is missed.

A function's fingerprint is the set of 4-grams of its AST node types, docstrings left out, identifiers and literal
values dropped, operators kept by their node type. Functions under 30 nodes are ignored; a pair is listed at
Jaccard similarity 0.8 or more. The floor and the threshold are judgements, not measured.

"Added" is a qualified name in a working-tree file that the merge base with the goal's base ref does not have in
that file (HEAD when the base does not resolve, and the output says so). Untracked files count. Only files under the
project root are read; test files and scripts under `.sdlc/` are left out on both sides.

Bounds: 200 changed files, 1 MiB per file and per base version, 20 listed pairs, and 60 seconds, which cover reading
the existing code and comparing (the changed files are parsed first). A changed file whose base version is over 1 MiB
or over the memory budget is named, and its added functions are not compared. Memory is bounded as `graph.assemble`
bounds it, by half of what the machine has available; where it cannot be read, resemblance is unavailable. A run that
stops says how many added functions it compared.
"""
import ast
import functools
import importlib.util
import os
import pathlib
import stat
import subprocess
import time
import warnings

SCRIPTS = pathlib.Path(__file__).resolve().parent
GRAPH_SCRIPTS = SCRIPTS.parent.parent / "sigma-kg" / "scripts"
HEADING = ("New functions that resemble existing ones (a list, not a finding). For each: if one changes, must the "
           "other?")
FLOOR_NODES = 30
THRESHOLD = 0.8
GRAM = 4
MAX_CHANGED = 200
MAX_FILE_BYTES = 1024 * 1024
MAX_PAIRS = 20
MAX_SECONDS = 60
MAX_NAMES = 5
NOT_A_CHECKOUT = "not a git checkout"


@functools.lru_cache(maxsize=None)
def _load(name, directory=SCRIPTS):
    spec = importlib.util.spec_from_file_location(name, directory / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _graph():
    return _load("graph", GRAPH_SCRIPTS)


def _candidates():
    return _load("reuse_candidates")


# ---------------------------------------------------------------------------------------- shape

def _node_types(function):
    """The node type names of one function, in source order."""
    found, stack = [], [function]
    while stack:
        node = stack.pop()
        if isinstance(node, ast.expr_context):
            continue
        found.append(type(node).__name__)
        children = list(ast.iter_child_nodes(node))
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) \
                    and isinstance(first.value.value, str):
                children.remove(first)
        stack.extend(reversed(children))
    return found


def fingerprint(function):
    """The set of the function's 4-grams, or None when it is under the floor."""
    types = _node_types(function)
    if len(types) < FLOOR_NODES:
        return None
    return frozenset(hash(tuple(types[i:i + GRAM])) for i in range(len(types) - GRAM + 1))


def functions_in(data, path):
    """[{path, qualname, line, print}] for the listable functions of one blob; print None under the floor.
    Raises SyntaxError or ValueError when it does not parse."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        tree = ast.parse(data)
    out, stack = [], [(tree, "")]
    while stack:
        node, prefix = stack.pop()
        inner = prefix
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            name = prefix + node.name
            inner = name + "."
            if not isinstance(node, ast.ClassDef) and _candidates().listable(path, name):
                out.append({"path": path, "qualname": name, "line": node.lineno, "print": fingerprint(node)})
        stack.extend((child, inner) for child in ast.iter_child_nodes(node))
    return sorted(out, key=lambda f: (f["line"], f["qualname"]))


def similarity(a, b):
    """Jaccard of two fingerprints, 0.0 when their sizes already rule out the threshold."""
    if min(len(a), len(b)) < THRESHOLD * max(len(a), len(b)):
        return 0.0
    both = len(a & b)
    return both / (len(a) + len(b) - both)


# ---------------------------------------------------------------------------------------- the run

class _Stop(Exception):
    pass


def _in_checkout(root):
    """True when `root` or a parent holds a `.git` entry. Read from the filesystem, not from git's exit code, so a
    git that dies or a damaged `.git` is not taken for "no checkout"."""
    here = pathlib.Path(root).resolve()
    return any(os.path.lexists(str(d / ".git")) for d in (here, *here.parents))


def _git_out(root, *args):
    done = _candidates()._git(root, *args)
    return done.stdout.decode("utf-8", "surrogateescape") if done.returncode == 0 else None


def _python_paths(text):
    return [p for p in (text or "").split("\0") if p.endswith(".py") and _candidates().code_path(p)]


def _size(root, path):
    """The size of a regular file, or None."""
    try:
        info = os.lstat(os.path.join(str(root), path))
    except OSError:
        return None
    return info.st_size if stat.S_ISREG(info.st_mode) else None


def _base(root, sdlc_dir, goal):
    """(commit to compare with, note or None)."""
    reuse = _load("reuse")
    ref, _note = reuse.base_ref(sdlc_dir, goal)
    commit, _error = reuse.resolve_commit(root, ref)
    merged = (_git_out(root, "merge-base", commit, "HEAD") or "").strip() if commit else ""
    if merged:
        return merged, None
    return "HEAD", "no merge base with %s; compared with HEAD, so committed additions are not seen" % (
        _candidates().quoted(ref, 100))


def _named(names):
    shown = ", ".join(_candidates().quoted(n, 200) for n in names[:MAX_NAMES])
    return shown + (" and %d more" % (len(names) - MAX_NAMES) if len(names) > MAX_NAMES else "")


class _Reader:
    """Reads and parses files inside the time and memory bounds."""

    def __init__(self, root, budget, clock):
        self.root, self.budget, self.clock = root, budget, clock
        self.started = clock()
        self.peak = _graph()._peak_bytes
        self.large, self.unparsed, self.unfit = [], [], []

    def skips(self):
        return len(self.large) + len(self.unparsed) + len(self.unfit)

    def fits(self, size):
        """True when parsing `size` bytes fits what is left of the memory budget."""
        return size * _graph().PARSE_COST <= self.budget - self.peak()

    def late(self):
        return self.clock() - self.started >= MAX_SECONDS

    def functions(self, path):
        """The functions of one file; [] when it is skipped. Raises _Stop when memory is used up."""
        size = _size(self.root, path)
        if size is None:
            return []
        if self.peak() >= self.budget:
            raise _Stop("memory budget")
        if size > MAX_FILE_BYTES:
            self.large.append(path)
            return []
        if not self.fits(size):
            self.unfit.append(path)
            return []
        try:
            return functions_in(_graph()._read(str(self.root), path, size), path)
        except (OSError, SyntaxError, ValueError, RecursionError, MemoryError):
            self.unparsed.append(path)
            return []


def collect(sdlc_dir, goal, clock=time.monotonic, sample=None):
    """(pair lines, notes, the line to print when there is neither, why unavailable)."""
    try:
        root = _candidates().project_dir(sdlc_dir, goal)
        if not _in_checkout(root):
            return [], [], None, NOT_A_CHECKOUT
        prefix = _git_out(root, "rev-parse", "--show-prefix")
        if prefix is None or _git_out(root, "rev-parse", "--verify", "--quiet", "HEAD") is None:
            return [], [], None, "not a git checkout with a commit"
        prefix = prefix.rstrip("\n")
        base, base_note = _base(root, sdlc_dir, goal)
        diff = _git_out(root, "diff", "--name-only", "--no-renames", "--relative", "-z", base, "--")
        untracked = _git_out(root, "ls-files", "-z", "-o", "--exclude-standard")
        tracked = _git_out(root, "ls-files", "-z")
    except (OSError, subprocess.TimeoutExpired) as exc:
        return [], [], None, "git could not run (%s)" % type(exc).__name__
    if diff is None or untracked is None or tracked is None:
        return [], [], None, "git could not list the changed files"
    changed = sorted({p for p in _python_paths(diff) + _python_paths(untracked) if _size(root, p) is not None})
    if not changed:
        return [], [], "no added function resembles an existing one (no changed Python file)", None
    graph = _graph()
    try:
        budget = graph._budget(sample)
        graph._peak_bytes()
    except (graph.Refusal, OSError) as exc:
        return [], [], None, _candidates().quoted(exc, 200)
    reader = _Reader(root, budget, clock)
    every = sorted(set(_python_paths(tracked)) | set(_python_paths(untracked)))
    notes, added, corpus, stopped, read, compared = [base_note] if base_note else [], [], [], None, 0, 0
    over, changed = changed[MAX_CHANGED:], changed[:MAX_CHANGED]
    found, base_large, base_unfit = [], [], []
    try:
        sizes = _candidates().blob_sizes(root, ["%s:%s%s" % (base, prefix, p) for p in changed])
        for path in changed:
            skips = reader.skips()
            here = reader.functions(path)
            read += 1
            corpus += here
            if reader.skips() != skips:                 # the file is named already: its old version is not needed
                continue
            then = set()
            spec = "%s:%s%s" % (base, prefix, path)
            size = sizes.get(spec)
            if size is not None:
                if size > MAX_FILE_BYTES:
                    base_large.append(path)             # without the old names nothing can be called added
                    continue
                if not reader.fits(size):
                    base_unfit.append(path)
                    continue
                then = {d["name"] for d in _candidates().defs_of(_candidates().blobs(root, [spec])[spec] or b"")}
            added += [f for f in here if f["print"] is not None and f["qualname"] not in then]
        changed_large, changed_unparsed = list(reader.large), list(reader.unparsed)
        changed_unfit = list(reader.unfit)
        if added:
            done = set(changed) | set(over)
            for path in every:
                if path in done:
                    continue
                if reader.late():
                    stopped = "%d s limit" % MAX_SECONDS
                    break
                corpus += reader.functions(path)
                read += 1
            corpus = [f for f in corpus if f["print"] is not None]
            seen = set()
            for one in added:
                if reader.late():
                    stopped = "%d s limit" % MAX_SECONDS
                    break
                best, closest = 0.0, None
                for n, other in enumerate(corpus):
                    if n % 512 == 511 and reader.late():
                        raise _Stop("%d s limit" % MAX_SECONDS)
                    if (other["path"], other["qualname"], other["line"]) == (one["path"], one["qualname"], one["line"]):
                        continue
                    score = similarity(one["print"], other["print"])
                    key = (other["path"], other["line"])
                    if score >= THRESHOLD and (score > best or (score == best and key < (closest["path"],
                                                                                        closest["line"]))):
                        best, closest = score, other
                compared += 1
                if closest is None:
                    continue
                pair = frozenset((one["path"], one["line"], one["qualname"])), \
                    frozenset((closest["path"], closest["line"], closest["qualname"]))
                if frozenset(pair) not in seen:
                    seen.add(frozenset(pair))
                    found.append((one, closest, best))
    except _Stop as exc:
        stopped = str(exc)
        changed_large, changed_unparsed = list(reader.large), list(reader.unparsed)
        changed_unfit = list(reader.unfit)
    except (OSError, subprocess.SubprocessError) as exc:
        return [], [], None, "git could not run (%s)" % type(exc).__name__
    quoted = _candidates().quoted
    pairs = ["- %s:%d %s resembles %s:%d %s (%.2f)" % (
        quoted(a["path"], 200), a["line"], quoted(a["qualname"], 100),
        quoted(b["path"], 200), b["line"], quoted(b["qualname"], 100), score) for a, b, score in found]
    if len(pairs) > MAX_PAIRS:
        pairs = pairs[:MAX_PAIRS] + ["... and %d more" % (len(pairs) - MAX_PAIRS)]
    if changed_unparsed:
        notes.append("does not parse, not compared: " + _named(changed_unparsed))
    if changed_large:
        notes.append("over 1 MiB, not compared: " + _named(changed_large))
    if changed_unfit:
        notes.append("too large for the memory budget, not compared: " + _named(changed_unfit))
    if base_large:
        notes.append("base version over 1 MiB, added functions unknown, not compared: " + _named(base_large))
    if base_unfit:
        notes.append("base version too large for the memory budget, added functions unknown, not compared: "
                     + _named(base_unfit))
    if over:
        notes.append("%d changed file(s) past the %d-file limit not compared" % (len(over), MAX_CHANGED))
    if stopped:
        notes.append("stopped at the %s: compared %d of %d added function(s), read %d of %d Python files" % (
            stopped, compared, len(added), read, len(every)))
    skipped = sum(map(len, (reader.large, reader.unparsed, reader.unfit))) - sum(
        map(len, (changed_large, changed_unparsed, changed_unfit)))
    if skipped and (pairs or notes):
        notes.append("%d existing file(s) not compared (too large or does not parse)" % skipped)
    nothing = "no added function resembles an existing one (%d added, compared with %d functions)" % (
        len(added), len(corpus) if added else 0)
    return pairs, notes, nothing, None


def report(sdlc_dir, goal, clock=time.monotonic, sample=None):
    """The lines `reuse.py resemble` prints."""
    pairs, notes, nothing, why = collect(sdlc_dir, goal, clock, sample)
    if why:
        return ["resemblance unavailable: %s" % why]
    return [HEADING] + pairs + notes if pairs or notes else [nothing]


def section(sdlc_dir, goal):
    """What the reviewer brief adds: the list, one line saying why there is none when resemblance is unavailable,
    or "" when there is nothing to say, which includes a project that is not a git checkout (no diff to compare)."""
    pairs, notes, _nothing, why = collect(sdlc_dir, goal)
    if why == NOT_A_CHECKOUT:
        return ""
    if why:
        return "## Resemblance\nresemblance unavailable: %s" % why
    if not (pairs or notes):
        return ""
    return "\n".join(["## Resemblance", HEADING] + pairs + notes)
