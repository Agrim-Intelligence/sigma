#!/usr/bin/env python3
"""Existing functions ranked against a capability, shown before a new one is written (#2492).

Read by `reuse.py candidates` and by the `new` rule of `reuse.py check-research --at-research`. The function list
comes from `graph.assemble` (the local graph of the goal's checkout, no model and no network); loading it may
update the ignored graph fact store and writes no tracked file. Where the graph cannot be built, or is built only
in part, candidates are reported unavailable and nothing is required of anyone.

The ranking rules below were fixed before `tools/reuse_recall.py` measured them and are not tuned on it:
tokens split on non-alphanumerics and camelCase, lower case, one trailing `s` dropped from words over three
letters, stop words and one-letter words dropped. A function's score is, for each distinct query token, the
largest weight of a field holding it (wording 3, name 3, doc line 2, arguments 1, path 1) times the token's IDF
over the functions listed. No shared token means no candidate. Functions whose recorded wording shares at least
two query tokens (one, for a one-token query) come first, then by score, path and line.

Why not `backlog_check.py`'s `_tokens`/`_idf`/`_cosine`: `_tokens` splits neither camelCase nor snake_case
words from a name and carries a stop list for issue prose, and cosine compares one bag of words, where this needs
a weight per field and a name that counts more than a path.

Recorded wording: `reuse` and `extend` rows of tracked research reports, never the current goal's. A row's line is
read in the file at the report's `**Searched at:**` commit, else at the first parent of the commit that added the
report, so a line that has drifted since still names the function it meant; that function is then found today
by qualified name. A row that cannot be resolved is printed as a note on its file and ranks no function.
"""
import functools
import importlib.util
import math
import os
import pathlib
import posixpath
import re
import subprocess
import types

SCRIPTS = pathlib.Path(__file__).resolve().parent
GRAPH_SCRIPTS = SCRIPTS.parent.parent / "sigma-kg" / "scripts"
LIMIT = 10
MAX_NOTES = 5
MAX_LINE = 300
GIT_TIMEOUT = 60
MAX_BLOB = 1024 * 1024                    # a larger old version is never read or parsed
WEIGHTS = {"wording": 3, "name": 3, "doc": 2, "args": 1, "path": 1}
_WORD = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|[0-9]+")
_STOP = frozenset("a an and are as at be by for from in into is it of on or that the this to with".split())
_LINES = re.compile(r"(.+?):([0-9]{1,9})(?:-([0-9]{1,9}))?")
_REPORT = re.compile(r"\.sdlc/research/([^/]+)\.md")
_CANDIDATE_LINE = re.compile(r"(RU-[0-9]+): (\S+) \((.+)\)")


@functools.lru_cache(maxsize=None)
def _load(name, directory=SCRIPTS):
    spec = importlib.util.spec_from_file_location(name, directory / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def quoted(text, limit=MAX_LINE):
    """Repository text made safe to print: secrets redacted first (a cut could leave half of one unmatched), then
    one line."""
    return _load("reuse")._one_line(_load("scrub").scrub(str(text)), limit)


# ---------------------------------------------------------------------------------------- ranking (pure)

def tokens(text):
    """The words of `text`, in order, as the ranking compares them."""
    found = []
    for word in _WORD.findall(str(text or "")):
        word = word.lower()
        if len(word) > 3 and word.endswith("s"):
            word = word[:-1]
        if len(word) > 1 and word not in _STOP:
            found.append(word)
    return found


def index(functions):
    """[(function, {field: words}, [words of each recorded wording])]: what `rank` compares, computed once."""
    out = []
    for f in functions:
        wordings = [set(tokens(w)) for w in f.get("wording", ())]
        fields = {"wording": set().union(*wordings) if wordings else set(), "name": set(tokens(f["qualname"])),
                  "doc": set(tokens(f["doc"])), "args": set(tokens(" ".join(f["args"]))),
                  "path": set(tokens(f["path"]))}
        out.append((f, fields, wordings))
    return out


def rank(indexed, capability, limit=LIMIT):
    """The functions of `index()` that share a word with `capability`, best first, at most `limit`."""
    query = sorted(set(tokens(capability)))
    count = len(indexed)
    idf = {}
    for t in query:
        holding = sum(1 for _f, fields, _w in indexed if any(t in words for words in fields.values()))
        idf[t] = math.log((count + 1) / (holding + 1)) + 1.0
    need = min(2, len(query))
    scored = []
    for f, fields, wordings in indexed:
        score = sum(idf[t] * max((WEIGHTS[name] for name, words in fields.items() if t in words), default=0)
                    for t in query)
        if score > 0:
            matched = any(len(words.intersection(query)) >= need for words in wordings)
            scored.append(((not matched, -score, f["path"], f["line"]), f))
    scored.sort(key=lambda pair: pair[0])
    return [f for _key, f in scored[:limit]]


def listable(path, name):
    """True for a function that can be a candidate: not in a test file, not a script kept among `.sdlc/` records,
    not a dunder."""
    last = name.rsplit(".", 1)[-1]
    return not (code_path(path) is False or (last.startswith("__") and last.endswith("__")))


def code_path(path):
    """True unless `path` is a test file or lies under `.sdlc/`."""
    return not (path.startswith(".sdlc/") or _load("tamper_scan")._TEST_PATH.search(path))


def functions_of(path, defs):
    """The candidate functions among one file's parsed definitions."""
    return [{"path": path, "qualname": d["name"], "args": d["args"], "doc": d["doc"], "line": d["line"],
             "end": d["end"], "wording": []}
            for d in defs if d["kind"] == "function" and listable(path, d["name"])]


# ---------------------------------------------------------------------------------------- git

def _git(root, *args, data=None):
    env = _load("reuse")._git_env()
    env["GIT_NO_LAZY_FETCH"] = "1"
    return subprocess.run(["git", "--no-optional-locks", "-c", "core.fsmonitor=false", "-C", str(root), *args],
                          input=data, capture_output=True, timeout=GIT_TIMEOUT, env=env)


def _prefix(directory):
    """Where `directory` sits below the top of its repository, "" at the top or outside git, else ending in "/"."""
    done = _git(directory, "rev-parse", "--show-prefix")
    return done.stdout.decode("utf-8", "surrogateescape").rstrip("\n") if done.returncode == 0 else ""


def project_dir(sdlc_dir, goal):
    """The project's directory in the goal's checkout. A goal worktree is a checkout of the whole repository, so a
    project below the repository's top sits at the same place below the worktree's."""
    root = _load("review_tests")._root(sdlc_dir, goal)
    home = pathlib.Path(sdlc_dir).resolve().parent
    if root != home and home.is_dir():
        below = root / _prefix(home)
        if below.is_dir():
            return below
    return root


def _cat_file(root, mode, specs):
    done = _git(root, "cat-file", mode, data=("\n".join(specs) + "\n").encode("utf-8", "surrogateescape"))
    if done.returncode != 0:                        # a dead git must not read as "nothing recorded"
        raise subprocess.CalledProcessError(done.returncode, "git cat-file")
    return done.stdout


def blob_sizes(root, specs):
    """{spec: size in bytes, or None when the object is not on this machine}, without reading any content."""
    specs = list(dict.fromkeys(s for s in specs if "\n" not in s))
    if not specs:
        return {}
    lines = _cat_file(root, "--batch-check", specs).split(b"\n")
    out = {}
    for n, spec in enumerate(specs):
        head = lines[n] if n < len(lines) else b""
        found = head and not head.endswith((b" missing", b" ambiguous"))
        out[spec] = int(head.rsplit(b" ", 1)[1]) if found else None
    return out


def blobs(root, specs):
    """{spec: bytes, or None when the object is not on this machine or is over MAX_BLOB}. Sizes are asked first,
    so an oversize object is never read; the rest come from one `git cat-file --batch`."""
    sizes = blob_sizes(root, specs)
    out = dict.fromkeys(sizes)
    wanted = [spec for spec, size in sizes.items() if size is not None and size <= MAX_BLOB]
    if not wanted:
        return out
    data, at = _cat_file(root, "--batch", wanted), 0
    for spec in wanted:
        end = data.find(b"\n", at)
        if end < 0:
            out[spec] = None
            continue
        head, at = data[at:end], end + 1
        if head.endswith((b" missing", b" ambiguous")):
            out[spec] = None
            continue
        size = int(head.rsplit(b" ", 1)[1])
        out[spec], at = data[at:at + size], at + size + 1
    return out


def adding_commits(root):
    """{research report path: the oldest commit that added it}."""
    done = _git(root, "log", "--diff-filter=A", "--no-renames", "--relative", "--format=%x01%H", "--name-only",
                "--", ".sdlc/research")
    found, commit = {}, None
    for line in done.stdout.decode("utf-8", "replace").splitlines():
        if line.startswith("\x01"):
            commit = line[1:]
        elif line:
            found[line] = commit                        # newest first, so the oldest is written last
    return found


def defs_of(data):
    """The parsed definitions of one Python blob, [] when it does not parse."""
    try:
        return _load("graph", GRAPH_SCRIPTS)._python_facts(data)["defs"]
    except (SyntaxError, ValueError, RecursionError):
        return []


def enclosing(defs, start, end):
    """The qualified name of the smallest function around lines `start`..`end`, or None."""
    around = [(d["end"] - d["line"], d["name"]) for d in defs
              if d["kind"] == "function" and d["line"] <= start and end <= d["end"]]
    return min(around)[1] if around else None


def reused_rows(rows):
    """(capability, path, start, end) of each `reuse` or `extend` row that has a capability; start None when the
    evidence names no line."""
    out = []
    for row in rows:
        if row["decision"].strip().lower() not in ("reuse", "extend") or not row["capability"]:
            continue
        written = row["evidence"].strip().strip("`")
        ranged = _LINES.fullmatch(written)
        path = posixpath.normpath(ranged.group(1) if ranged else written)
        start = int(ranged.group(2)) if ranged else None
        end = int(ranged.group(3) or ranged.group(2)) if ranged else None
        out.append((row["capability"], path, start, end))
    return out


def attach_wording(root, reports, functions, query, prefix=""):
    """Add to each function of `functions` the wording recorded on it, and return the notes for rows that name a
    file but no function. `reports` is [(report path, report text, rows)]; only rows sharing a word of `query` are
    resolved. `root` is the project directory and `prefix` its place below the repository's top. A row whose path
    leaves the project is skipped: git dies on one, and every later object would go unread."""
    reuse = _load("reuse")
    wanted = []
    for report, text, rows in reports:
        searched = reuse.parse_reuse(text)["searched_at"] or ""
        searched = searched if reuse.SEARCHED_AT.fullmatch(searched) else None
        wanted += [(report, searched) + row for row in reused_rows(rows)
                   if query.intersection(tokens(row[0])) and not reuse._path_error(row[1])]
    if not wanted:
        return []
    added = adding_commits(root)

    def specs(report, searched, path):
        first = added.get(report)
        return ([searched + "^{commit}", "%s:%s%s" % (searched, prefix, path)] if searched else []) + \
               (["%s~1:%s%s" % (first, prefix, path)] if first else [])

    read = blobs(root, [s for r, sa, _c, path, _s, _e in wanted for s in specs(r, sa, path)])
    parsed, today, notes = {}, {}, []
    for f in functions:
        today.setdefault((f["path"], f["qualname"]), f)
    for report, searched, capability, path, start, end in wanted:
        if searched and read.get(searched + "^{commit}") is not None:
            spec = "%s:%s%s" % (searched, prefix, path)
        else:
            spec = "%s~1:%s%s" % (added.get(report), prefix, path)
        name = None
        if start is not None and read.get(spec) is not None:
            if spec not in parsed:
                parsed[spec] = defs_of(read[spec])
            name = enclosing(parsed[spec], start, end)
        function = today.get((path, name))
        if function is None:
            note = 'recorded for %s, function unknown: "%s"' % (quoted(path, 200), quoted(capability, 200))
            if note not in notes:
                notes.append(note)
        else:
            function["wording"].append(capability)
    return notes


def existing_at(root, commit, functions, prefix=""):
    """`functions` less those that `commit` does not hold, so a goal's own new function cannot change which one was
    closest when its research was done. Only files that differ from `commit` are read."""
    done = _git(root, "diff", "--name-only", "--no-renames", "--relative", "-z", commit, "--")
    changed = set(done.stdout.decode("utf-8", "replace").split("\0"))
    paths = sorted({f["path"] for f in functions if f["path"] in changed})
    read = blobs(root, ["%s:%s%s" % (commit, prefix, p) for p in paths])
    then = {p: {d["name"] for d in defs_of(read["%s:%s%s" % (commit, prefix, p)] or b"")} for p in paths}
    return [f for f in functions if f["path"] not in then or f["qualname"] in then[f["path"]]]


# ---------------------------------------------------------------------------------------- lookup

def _made(start, sample=None):
    """(the built graph of `start`, None), or (None, why candidates are unavailable)."""
    try:
        graph = _load("graph", GRAPH_SCRIPTS)
        made = graph.assemble(str(start), sample=sample, serialise=False)
    except Exception as exc:                            # noqa: BLE001 - unavailable, never a refusal
        return None, quoted(str(exc) or type(exc).__name__, 200)
    if made.partial:
        return None, "partial build, covered %d of %d files" % (made.counts["covered"], made.total)
    made.project, made.prefix = start, _prefix(start)
    return made, None


def _project_files(made, prefix):
    """[(the path from the project root, file)] for the tracked files of the graph that lie in the project."""
    return [(f["path"][len(prefix):], f) for f in made.files if f["path"].startswith(prefix)]


def _corpus(files):
    out = []
    for path, f in files:
        if f["kind"] == "py" and f["facts"] and "error" not in f["facts"]:
            out += functions_of(path, f["facts"]["defs"])
    return out


def _reports(files, goal):
    """The tracked research reports of other goals that have rows. Read here, not taken from the graph's facts:
    the graph knows `.sdlc/` records only at the repository's top."""
    graph, reuse = _load("graph", GRAPH_SCRIPTS), _load("reuse")
    out = []
    for path, f in files:
        named = _REPORT.fullmatch(path)
        if not named or graph.goal_of(named.group(1)) == str(goal):
            continue
        try:
            text = graph._read(f["root"], f["path"], f["size"]).decode("utf-8", "replace")
        except OSError:
            continue
        rows = [row for row, _line in reuse.reuse_rows_with_lines(text)]
        if rows:
            out.append((path, text, rows))
    return out


def _unindexed(files):
    graph = _load("graph", GRAPH_SCRIPTS)
    found = {os.path.splitext(path)[1].lower() for path, _f in files}
    return sorted(found & set(graph.LANGUAGES))


def _result(made, goal, capability, commit=None):
    files = _project_files(made, made.prefix)
    functions = _corpus(files)
    if commit:
        functions = existing_at(made.project, commit, functions, made.prefix)
    notes = attach_wording(made.project, _reports(files, goal), functions, set(tokens(capability)), made.prefix)
    return types.SimpleNamespace(candidates=rank(index(functions), capability), notes=notes,
                                 unindexed=_unindexed(files), unavailable=None)


def _unavailable(why):
    return types.SimpleNamespace(candidates=[], notes=[], unindexed=[], unavailable=why)


def _looked_up(made, goal, capability, commit=None):
    """`_result`, with a git that fails or stops answering reported as unavailable: it never blocks anyone."""
    try:
        return _result(made, goal, capability, commit)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        return _unavailable("git could not be read (%s)" % type(exc).__name__)


def lookup(sdlc_dir, goal, capability, sample=None):
    """The candidates for one capability in the project, in the goal's checkout (its worktree, else this one)."""
    made, why = _made(project_dir(sdlc_dir, goal), sample)
    if why:
        return _unavailable(why)
    return _looked_up(made, goal, capability)


# ---------------------------------------------------------------------------------------- output

def line_for(function):
    return "%s (%s)" % (quoted(function["qualname"], 200), quoted(function["path"], 200))


def listing(candidates):
    return [quoted("%d. %s(%s) - %s - %s:%d" % (n, f["qualname"], ", ".join(f["args"]), f["doc"] or "no doc line",
                                               f["path"], f["line"]))
            for n, f in enumerate(candidates, 1)]


def render(result, capability):
    """What `reuse.py candidates` prints."""
    if result.unavailable:
        return "candidates unavailable: %s" % result.unavailable
    lines = listing(result.candidates) or ["no existing function shares a word with this capability"]
    lines += result.notes[:MAX_NOTES]
    if len(result.notes) > MAX_NOTES:
        lines.append("... and %d more recorded row(s) with no function" % (len(result.notes) - MAX_NOTES))
    if result.unindexed:
        lines.append("functions not indexed for %s" % ", ".join(result.unindexed))
    words = list(dict.fromkeys(tokens(capability)))
    if words:
        lines.append("plain search: git grep -n -i -E '%s' -- '*.py'" % "|".join(words))
    if result.candidates:
        first = result.candidates[0]
        lines.append("If you choose new, write under ## Reuse: **Candidates:** RU-<n>: %s" % line_for(first))
        lines.append("and name `%s` in that row's Reason." % quoted(first["qualname"], 200))
    return "\n".join(lines)


# ---------------------------------------------------------------------------------------- the `new` rule

def candidate_errors(parsed, sdlc_dir, goal, at_research):
    """(errors, warnings) for the `**Candidates:**` lines of a report's `## Reuse` section. Without `at_research`
    only the recorded lines are read, so a later merge cannot turn an approved report red; with it each `new` row
    is also looked up, and a row with a candidate must record the closest one and name it."""
    errors, warnings, recorded = [], [], {}
    rows = {row["id"]: row for row in parsed["rows"]}
    for text in parsed.get("candidates", ()):
        found = _CANDIDATE_LINE.fullmatch(text)
        if not found:
            errors.append("Reuse: a Candidates line is not **Candidates:** RU-<n>: <qualname> (<path>)")
            continue
        rid = found.group(1)
        if rid in recorded:
            errors.append("%s: more than one Candidates line" % rid)
        elif rows.get(rid, {}).get("decision") != "new":
            errors.append("%s: a Candidates line for a row that is not a new row" % rid)
        else:
            recorded[rid] = (found.group(2), found.group(3))
    new = [row for row in parsed["rows"] if row["decision"] == "new"]
    closest = {}
    if at_research and new:
        made, why = _made(project_dir(sdlc_dir, goal))
        if why:
            warnings.append("candidates unavailable: %s" % why)
        else:
            reuse = _load("reuse")
            commit = parsed["searched_at"] or ""
            held = reuse.SEARCHED_AT.fullmatch(commit) and reuse.commit_exists(made.checkout.view, commit)
            for row in new:
                found = _looked_up(made, goal, row["capability"], commit if held else None)
                if found.unavailable:
                    warnings.append("candidates unavailable: %s" % found.unavailable)
                    break
                if found.candidates:
                    closest[row["id"]] = found.candidates
    for row in new:
        rid, reason = row["id"], row["reason"]
        if rid in closest:
            first = closest[rid][0]
            wanted = (quoted(first["qualname"], 200), quoted(first["path"], 200))
            paste = "write under ## Reuse: **Candidates:** %s: %s and name `%s` in the Reason" % (
                rid, line_for(first), wanted[0])
            shown = "\n  " + "\n  ".join(listing(closest[rid]))
            if rid not in recorded:
                errors.append("%s: new, but %s is the closest existing function; %s%s" % (rid, wanted[0], paste, shown))
            elif recorded[rid] != wanted:
                errors.append("%s: the Candidates line is not the closest existing function; %s%s" % (rid,
                              paste, shown))
        if rid in recorded and "`%s`" % recorded[rid][0] not in reason:
            errors.append("%s: the Reason must name the closest function as `%s`" % (rid, recorded[rid][0]))
    return errors, warnings
