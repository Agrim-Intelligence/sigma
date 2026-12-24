"""Answering a question about the local graph of `graph.py` (#681): seed match, a bounded walk, a citation
for every item, the plain-search command that checks an answer, and the knowledge gap for a miss. It is
reached through `sysgraph.py query` and `graph.py find|who|why|history`; docs/knowledge-graph.md has the
gestures, exit codes and limits.

The graph is assembled from the checkout on every question, so no answer comes from a saved graph.
Absence in it is not proof: every answer says what was not indexed and prints a plain search.

Exit 0 answered (an empty answer too); 1 the assembled graph is invalid; 2 usage or refused; 3 partial
build; 4 a knowledge gap was due and not recorded (the answer is still printed); 5 `why` and `history`.
An exit of 1, 2 or 3 answers nothing and logs no gap.

Stdlib only; sibling scripts are loaded inside the functions.
"""
import functools
import importlib.util
import json
import os
import pathlib
import posixpath
import re
import shlex
import stat
import sys
import unicodedata

SCRIPTS = pathlib.Path(__file__).resolve().parent

#: (default, lowest, highest) per flag; `find` has its own depth.
DEPTH, DEPTH_RANGE = {"query": 2, "find": 1, "who": 1}, (0, 6)
BUDGET, BUDGET_RANGE = {"query": 40, "find": 50, "who": 50}, (1, 500)
MAX_SEEDS, MAX_SEED, MAX_LISTED = 20, 200, 20
GAP_PREFIX = "graph query found no node for: "
GAPS_REL = ".sdlc/knowledge/gaps.md"
FLAGS = {"query": ("--depth", "--budget", "--dir"), "find": ("--depth", "--budget", "--dir"),
         "who": ("--budget", "--dir"), "why": ("--dir",), "history": ("--dir",)}
NOT_FOLLOWED = ("loader calls given a whole path, a choice between a passed path and a name, wrappers such "
                "as _light around a loader, handle.attribute calls")
#: What makes a seed with a dot a file name and not a `Class.method`.
EXTENSIONS = frozenset({".py", ".md", ".json", ".yaml", ".yml", ".toml", ".txt", ".ini", ".cfg", ".tmpl",
                        ".mdc", ".html", ".css", ".lock"})
RELATIONS = ("imports", "planned", "reused")
#: Whole terminal sequences (CSI, OSC and the shorter escapes such as `ESC ( B`), and the same CSI without its final byte: an unfinished one must
#: not take a character of what follows it.
_ANSI = re.compile(r"(?:\x1b\[|\x9b)[0-?]*[ -/]*[@-~]|(?:\x1b\]|\x9d)[^\x07\x1b\x9c]*(?:\x07|\x1b\\|\x9c)"
                   r"|\x1b[ -/]+[0-~]")
_ANSI_OPENING = re.compile(r"(?:\x1b\[|\x9b)[0-?]*[ -/]*")


@functools.lru_cache(maxsize=None)
def _load(name, directory=SCRIPTS):
    spec = importlib.util.spec_from_file_location(name, directory / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _Usage(Exception):
    pass


# ------------------------------------------------------------------------------------------- arguments

def parse(verb, args):
    """(seeds, depth, budget, directory) for one verb, or `_Usage`."""
    seeds, values, at, options = [], {}, 0, True
    while at < len(args):
        arg = args[at]
        at += 1
        if options and arg == "--":
            options = False
        elif options and arg == "--seeds" and verb == "query":
            continue
        elif options and arg.startswith("-"):
            if arg not in FLAGS[verb] or at >= len(args):
                raise _Usage("an option is unknown to `%s` or has no value" % verb)
            values[arg] = args[at]
            at += 1
        else:
            seeds.append(arg)
    if verb == "query" and "--seeds" not in args:
        raise _Usage("query needs --seeds")
    if not seeds or len(seeds) > MAX_SEEDS:
        raise _Usage("give 1 to %d terms" % MAX_SEEDS)
    numbers = []
    for flag, default, (low, high) in (("--depth", DEPTH.get(verb, 0), DEPTH_RANGE),
                                       ("--budget", BUDGET.get(verb, 0), BUDGET_RANGE)):
        text = values.get(flag)
        if text is None:
            numbers.append(default)
        elif re.fullmatch(r"[0-9]{1,4}", text) and low <= int(text) <= high:
            numbers.append(int(text))
        else:
            raise _Usage("%s must be a whole number from %d to %d" % (flag, low, high))
    return list(dict.fromkeys(seeds)), numbers[0], numbers[1], values.get("--dir", ".")


def _usage(verb):
    name = "sysgraph.py query --seeds" if verb == "query" else "graph.py %s" % verb
    flags = " ".join("[%s %s]" % (flag, "DIR" if flag == "--dir" else "N") for flag in FLAGS[verb])
    return "usage: %s TERM... %s\n" % (name, flags)


# ------------------------------------------------------------------------------------------------ seeds

def _separates(char):
    category = unicodedata.category(char)
    return category[0] == "C" or category in ("Zl", "Zp")


def visible(text):
    """`text` with every control, format or separator character written as an escape, for a terminal."""
    return "".join("\\u%04x" % ord(c) if _separates(c) else c for c in text)


def clean(seed):
    """The only form of a seed that is ever printed or stored. Control, format, surrogate and separator
    characters come out BEFORE redaction, so a token split by one is whole when it is looked at. It is read
    as typed, without its terminal sequences, and without their openings; in each, a second reading with
    those characters as spaces catches a rule that needs a word boundary. If the readings that redact
    disagree, the whole seed goes. The length cap is last."""
    scrub = _load("scrub", SCRIPTS.parent.parent / "sigma-loop" / "scripts").scrub
    plain = "".join(c for c in seed if not _separates(c))
    redacted = []
    for reading in (seed, _ANSI.sub("", seed), _ANSI_OPENING.sub("", seed)):
        joined = "".join(c for c in reading if not _separates(c))
        spaced = "".join(" " if _separates(c) else c for c in reading)
        text = scrub(joined)
        if scrub(spaced) != spaced:
            if text == joined:
                text = scrub(spaced)
            elif text != scrub(spaced):
                text = "[REDACTED]"
        elif text == joined:
            continue
        redacted.append(text)
    if len(set(redacted)) > 1:
        return "[REDACTED]"
    return (redacted[0] if redacted else plain)[:MAX_SEED].strip()


def term_of(seed, repo):
    """A cleaned seed without the `Type:repo/` of an id."""
    found = re.match(r"(?:File|Function|Goal):", seed)
    if found:
        seed = seed[found.end():]
        if seed.startswith((repo + "/", repo + "#")):
            seed = seed[len(repo) + 1:]
    return seed


def spelled(seed, view):
    """A path seed as the graph writes it: without `./`, and relative when it is inside this checkout."""
    path, mark, name = seed.partition("::")
    if os.path.isabs(path):
        try:
            real, top = os.path.realpath(path), os.path.realpath(view)
        except ValueError:                      # a NUL byte
            return seed
        if real.startswith(top + os.sep):
            path = real[len(top) + 1:]
    while path.startswith("./"):
        path = path[2:]
    return path + mark + name


def match(nodes, seed):
    """(sorted node ids, found only by ignoring case). The first tier with a hit wins for this seed: exact
    id or path (a function also as `path::qualname`); then basename, stem, function qualname or its last part, goal number; then both again
    ignoring case. Never a substring."""
    number = seed[1:] if seed.startswith("#") else seed

    def exact(node, key, fold):
        if node["type"] == "Function" and "::" in key and fold(node["id"].split("/", 1)[-1]) == key:
            return True
        return fold(node["id"]) == key or node["type"] == "File" and fold(node["name"]) == key

    def named(node, key, fold):
        name = node["name"]
        if node["type"] == "File":
            base = posixpath.basename(name)
            return key in (fold(base), fold(posixpath.splitext(base)[0]))
        if node["type"] == "Function":
            return key in (fold(name), fold(name.rsplit(".", 1)[-1]))
        return fold(name) == (fold(number) if node["type"] == "Goal" else None)

    for folded, fold in ((False, str), (True, str.casefold)):
        key = fold(seed)
        for tier in (exact, named):
            found = sorted(node_id for node_id, node in nodes.items() if tier(node, key, fold))
            if found:
                return found, folded
    return [], False


# ------------------------------------------------------------------------------------------------- walk

def walk(graph, matched, depth, budget):
    """(kept ids, kept edge keys, {"nodes": left out, "edges": left out}). Both directions. Each seed's
    nodes are ordered by distance, then those reached only through `contains` last, then type and id; the
    budget takes one node from each seed in turn, so a common seed cannot starve a rare one."""
    near = {}
    for etype, source, target in graph.edges:
        near.setdefault(source, []).append((target, etype == "contains"))
        near.setdefault(target, []).append((source, etype == "contains"))
    queues = []
    for roots in matched:
        rank = {node: (0, False, graph.nodes[node]["type"], node) for node in roots}
        frontier = list(roots)
        for distance in range(1, depth + 1):
            reached = {}
            for node in frontier:
                for other, contains in near.get(node, ()):
                    if other not in rank:
                        reached[other] = reached.get(other, True) and contains
            for node, contains in reached.items():
                rank[node] = (distance, contains, graph.nodes[node]["type"], node)
            frontier = sorted(reached)
        queues.append(sorted(rank, key=rank.get))
    within = {node for queue in queues for node in queue}
    queues = [iter(queue) for queue in queues]
    kept = {}                                   # a dict keeps the order nodes were taken in
    while queues and len(kept) < budget:
        for queue in list(queues):
            if len(kept) >= budget:
                break
            node = next((n for n in queue if n not in kept), None)
            if node is None:
                queues.remove(queue)
            else:
                kept[node] = True
    inside = [key for key in graph.edges if key[1] in within and key[2] in within]
    edges = sorted(key for key in inside if key[1] in kept and key[2] in kept)
    return list(kept), edges, {"nodes": len(within) - len(kept), "edges": len(inside) - len(edges)}


# --------------------------------------------------------------------------------------------- citations

class Cited:
    """File, line, confidence, source and staleness for what the graph holds. Staleness is whether the
    cited file's bytes are HEAD's blob; `git diff` is not used, since it can run clean filters."""

    def __init__(self, G, made):
        self.G, self.made, self.graph = G, made, made.graph
        view = made.checkout.view
        out = G._git_out(view, ["ls-tree", "-r", "-z", "--full-tree", "HEAD"], made.checkout.runner,
                         "git ls-tree failed")
        self.head = {}
        for record in out.split(b"\0"):
            if record:
                meta, _, raw = record.partition(b"\t")
                self.head[raw.decode("utf-8", "surrogateescape")] = meta.split(b" ")[2].decode()
        self.files = {f["path"]: f for f in made.files}
        self.blobs = {f["path"]: f["blob"] for f in made.files if "blob" in f}
        self.unread = set(made.counts["not_read"])
        self.defined = {target: found for (etype, _source, target), found in self.graph.edges.items()
                        if etype == "contains"}

    def staleness(self, path):
        if path in self.unread:
            return "unread"
        if path not in self.blobs:              # a file with no parser: read it now
            listed = self.files.get(path)
            self.blobs[path] = None
            if listed and listed["size"] < (self.made.budget - self.G._peak_bytes()) // 4:
                try:
                    data = self.G._read(listed["root"], path, listed["size"])
                    self.blobs[path] = self.G.blob_id(data, self.made.algorithm)
                except OSError:
                    pass
        blob = self.blobs[path]
        if blob is None:
            return "unread"
        return "committed" if self.head.get(path) == blob else "uncommitted"

    def cite(self, file, line, confidence, source):
        item = {"file": file, "line": line, "confidence": confidence, "source": source,
                "staleness": self.staleness(file)}
        if source == "doc":
            item["note"] = "recorded, not re-verified"
        return item

    def evidence(self, key):
        """[cited evidence] in the fragment's order, and how many the graph holds beyond the 8 it keeps."""
        found = sorted(self.graph.edges[key]["evidence"])
        kept = [self.cite(file, line, confidence, source)
                for line, file, _blob, source, confidence in found[:self.G.MAX_EVIDENCE]]
        return kept, len(found) - len(kept)

    def node(self, node_id):
        node = self.graph.nodes[node_id]
        item = {"id": node_id, "type": node["type"], "name": node["name"]}
        if "kind" in node:
            item["kind"] = node["kind"]
        if node["type"] == "File":
            item.update(self.cite(node["name"], 1, "exact", "static"))
        elif node["type"] == "Function":
            line, file, _blob, source, confidence = min(self.defined[node_id]["evidence"])
            item.update(self.cite(file, line, confidence, source))
        else:
            record = min(self.graph.records[node_id])
            lines = [line for key, found in self.graph.edges.items() if key[1] == node_id
                     for line, file, *_rest in found["evidence"] if file == record]
            item.update(self.cite(record, min(lines, default=1), "resolved", "doc"))
            if node["name"].isdigit():
                item["issue"] = int(node["name"])
        return item

    def edge(self, key):
        etype, source, target = key
        evidence, more = self.evidence(key)
        item = {"type": etype, "from": source, "to": target, "evidence": evidence, "evidence_cut": more}
        capabilities = self.graph.edges[key]["capabilities"]
        if capabilities:
            item["capabilities"] = sorted(capabilities)[:self.G.MAX_CAPABILITIES]
        return item


# ---------------------------------------------------------------------------------------- check and gap

def _is_file_name(name, languages):
    """Whether a dot in `name` starts a file extension, not a method name."""
    extension = posixpath.splitext(name)[1].lower()
    return not extension or extension in EXTENSIONS or extension in languages


def search_term(term, languages):
    """What to search for when no node matched: the last part of a path, id or `Class.method`."""
    term = term.rstrip(".:/") or term
    part = term.rsplit("/", 1)[-1]
    if "::" in part:
        part = part.rsplit("::", 1)[1].split("@")[0].rsplit(".", 1)[-1]
    elif part.lower().endswith(".py"):
        part = part[:-3]
    elif not _is_file_name(part, languages):
        part = part.rsplit(".", 1)[1]           # `Class.method`
    if "/" not in term and "::" not in term:
        part = re.sub(r"^#(?=[0-9]+$)", "", part)
    return part or term


def node_term(node):
    """What to search for to check a matched file or function."""
    name = node["name"]
    if node["type"] == "Function":
        return name.rsplit(".", 1)[-1]
    base = posixpath.basename(name)
    if base == "__init__.py":
        return posixpath.basename(posixpath.dirname(name)) or "__init__"
    return base[:-3] if base.lower().endswith(".py") else base


def _git_command(view, *args):
    return shlex.join(["git", "-C", str(view), *args])


def grep(view, term, ignore_case=False):
    pieces = "".join("\n" if _separates(c) else c for c in term).split("\n")
    return _git_command(view, "grep", "-n", "-w", "-F", *(["-i"] if ignore_case else []), "-e",
                        max(pieces, key=len) or visible(term))


def grep_command(view, term, languages, ignore_case=False):
    return grep(view, search_term(term, languages), ignore_case)


def _pathspec(path):
    """A path as a pathspec; one a terminal cannot carry becomes a glob with `*` for those characters."""
    if not any(_separates(c) for c in path):
        return path
    return ":(glob)" + "".join("*" if _separates(c) else "\\" + c if c in "*?[\\" else c for c in path)


def log_paths(view, paths):
    return _git_command(view, "log", "--oneline", "--", *(_pathspec(p) for p in paths))


def records_command(view, paths):
    return _git_command(view, "ls-files", "--", *(_pathspec(p) for p in paths))


def history_command(view, term, languages):
    term = term.rstrip(".:") or term
    number = re.fullmatch(r"#?([0-9]+)", term)
    if "::" in term:
        name = term.partition("::")[2].split("@")[0].rsplit(".", 1)[-1]
        return _git_command(view, "log", "--oneline", "-S", name or term)
    if number:
        return _git_command(view, "log", "--oneline", "-F", "--grep=#" + number.group(1))
    if "/" in term:
        return log_paths(view, [term])
    if term.startswith(".") or posixpath.splitext(term)[1] and _is_file_name(term, languages):
        return _git_command(view, "log", "--oneline", "--", ":(glob)**/" + term)
    return _git_command(view, "log", "--oneline", "-S", term.rsplit(".", 1)[-1] or term)


def _names(path):
    """What a path can be asked for by: itself, its file name and its stem."""
    base = posixpath.basename(path.rstrip("/"))
    return {path.rstrip("/").lower(), base.lower(), posixpath.splitext(base)[0].lower()}


class _LeftOut:
    """Whether what the graph does not hold could hold one of the terms. One pass over each left-out place for
    all terms together; nothing outside the checkout is read, and no symlink is followed to read."""

    def __init__(self, G, made, terms):
        self.G, self.made = G, made
        self.terms = sorted(terms)
        self.wanted = {term.lower() for term in self.terms}
        either = b"|".join(re.escape(term.encode("utf-8", "surrogateescape")) for term in self.terms)
        self.word = re.compile(rb"(?<![A-Za-z0-9_])(?:" + either + rb")(?![A-Za-z0-9_])", re.I)
        self.view = os.path.realpath(made.checkout.view)
        self.limit = (made.budget - G._peak_bytes()) // 4
        self.indexed = {f["path"] for f in made.files} - set(made.counts["not_read"])

    def named(self, path):
        return bool(self.wanted & _names(path))

    def source(self, path):
        return bool(self.G._doc_kind(path)) or posixpath.splitext(path)[1].lower() in self.G.LANGUAGES

    def holds(self, root, path):
        """Whether the file has a term as a word. One that cannot be read counts: it shows nothing."""
        try:
            info = os.lstat(os.path.join(root, path))
            if info.st_size >= self.limit:
                return True
            return bool(self.word.search(self.G._read(root, path, info.st_size)))
        except OSError:
            return True

    def blobs_hold(self, root, paths):
        """The same for the index's copy of tracked files that are not on disk as they were."""
        patterns = [part for term in self.terms for part in ("-e", term)]
        for at in range(0, len(paths), 500):
            proc = self.G._git(root, ["grep", "--cached", "-q", "-w", "-F", "-i", *patterns, "--",
                                      *(":(literal)" + p for p in paths[at:at + 500])], self.made.checkout.runner)
            if proc.returncode != 1:            # 0 found; anything else showed nothing
                return True
        return False

    def link_leads_in(self, path):
        """Whether a symlink only renames a file the graph already holds."""
        real = os.path.realpath(os.path.join(self.view, path))
        return real.startswith(self.view + os.sep) and real[len(self.view) + 1:] in self.indexed

    def tracked(self):
        repo, missing, nested = self.made.checkout.repo, [], []
        unparsed = set(self.made.counts["does_not_parse"])
        unread = set(self.made.counts["not_read"])
        for raw, (mode, _oid) in sorted(self.made.checkout.tracked().items()):
            path = self.G.bad_path(raw, repo)
            if path is None:
                if self.word.search(raw):
                    return "a term names a skipped path"
            elif mode == b"160000":
                nested.append(path)
            elif mode == b"120000":
                if not self.link_leads_in(path) and self.named(path):
                    return "a term names a skipped symlink"
            elif path in unread:
                if self.holds(self.view, path):             # true of a file that cannot be read
                    return "a term is in, or could be in, a file that was not read"
                missing.append(path)                        # it changed: the index has the earlier words
            elif path not in self.indexed:
                missing.append(path)
            elif path in unparsed and self.holds(self.view, path):
                return "a term is in a file that does not parse"
        if any(self.named(p) for p in missing) or missing and self.blobs_hold(self.view, missing):
            return "a term is in a skipped tracked file"
        if any(self.word.search(name.encode("utf-8", "surrogateescape")) for name in self.made.graph.long_names):
            return "a term names a skipped definition"
        if any(self.repository(path) for path in nested):
            return "a term is in a submodule or nested repository"
        return None

    def untracked(self, listed):
        for raw in listed:
            path = raw.decode("utf-8", "surrogateescape")
            if path.endswith("/"):              # a repository of its own
                if self.repository(path.rstrip("/")):
                    return "a term is in a submodule or nested repository"
            elif self.file(self.view, path, path):
                return "a term is in an untracked file"
        return None

    def file(self, root, path, shown):
        """Whether an unindexed file in a working tree could hold a term. A symlink is judged by its name."""
        try:
            link = stat.S_ISLNK(os.lstat(os.path.join(root, path)).st_mode)
        except OSError:
            return True
        if link:
            return self.source(path) and not self.link_leads_in(shown) and self.named(shown)
        return self.source(path) and (self.named(shown) or self.holds(root, path))

    def repository(self, rel):
        """A submodule or nested repository: searched when it is checked out here, else matched by name."""
        if self.named(rel):
            return True
        full = os.path.join(self.view, rel)
        if not os.path.realpath(full).startswith(self.view + os.sep) or not os.path.exists(
                os.path.join(full, ".git")):
            return False
        runner = self.made.checkout.runner
        staged = self.G._git(full, ["ls-files", "-s", "-z"], runner)
        other = self.G._git(full, ["ls-files", "-o", "--exclude-standard", "-z"], runner)
        if staged.returncode != 0 or other.returncode != 0:
            return True
        entries = [record.partition(b"\t") for record in staged.stdout.split(b"\0") if record]
        entries = [(meta.split(b" ")[0], raw) for meta, _tab, raw in entries]
        entries += [(b"", raw) for raw in other.stdout.split(b"\0") if raw]
        missing = []
        for mode, raw in entries:
            path = raw.decode("utf-8", "surrogateescape")
            inner = rel + "/" + path.rstrip("/")
            if mode == b"160000" or path.endswith("/"):
                if self.repository(inner):
                    return True
            elif self.named(path):
                return True
            elif mode != b"120000":
                if not os.path.lexists(os.path.join(full, path)):
                    missing.append(path)
                elif self.file(full, path, inner):
                    return True
        return bool(missing) and self.blobs_hold(full, missing)


def unproven(G, made, terms, untracked):
    """Why an empty answer does not show that the graph lacks these terms, or None: one of them could be in
    something the graph left out."""
    left = _LeftOut(G, made, terms)
    return left.tracked() or left.untracked(untracked)


def record_gap(checkout, seeds):
    """(the `gap` text, whether it was recorded). The write is refused unless the file is one git ignores
    in the main checkout: anything else could stop `git pull` there."""
    main = checkout.main
    path = main / GAPS_REL
    real = os.path.realpath(main)
    if os.path.islink(path):
        why = "%s is a symlink" % GAPS_REL
    elif not os.path.realpath(path).startswith(real + os.sep):
        why = "%s leads outside %s" % (GAPS_REL, real)
    elif not checkout.ignored([GAPS_REL]):
        why = "%s is not ignored by git" % GAPS_REL
    else:
        try:
            _load("kg").gap_log(main / ".sdlc", GAP_PREFIX + ", ".join(sorted(set(seeds))))
            return "recorded", True
        except (OSError, UnicodeError) as exc:
            why = "%s could not be written (%s)" % (GAPS_REL, type(exc).__name__)
    return "not recorded: " + why, False


def gap_list_command(checkout):
    return shlex.join(["python3", str(SCRIPTS / "kg.py"), "gap", "list", str(checkout.main / ".sdlc")])


# ---------------------------------------------------------------------------------------------- answers

def _listed(items):
    return {"count": len(items), "first": sorted(items)[:MAX_LISTED]}


def _skipped(made):
    skipped = dict(made.counts["skipped"])
    if made.graph.long_qualnames:
        skipped["long_qualname"] = made.graph.long_qualnames
    return dict(sorted(skipped.items()))


def _not_indexed(made, untracked):
    return {"languages": dict(sorted(made.languages.items())),
            "files_not_parsed": _listed(made.counts["does_not_parse"]),
            "files_not_read": _listed(made.counts["not_read"]),
            "skipped": _skipped(made),
            "untracked_files": len(untracked)}


def _say(text):
    print(visible(text))


def _compact(value):
    return json.dumps(value, sort_keys=True)


def _print_json(answer):
    """One JSON document with one node or edge per line."""
    out = []
    for key, value in answer.items():
        if key in ("nodes", "edges") and value:
            rows = ",\n".join(_compact(item) for item in value)
            out.append("%s: [\n%s\n]" % (json.dumps(key), rows))
        else:
            out.append("%s: %s" % (json.dumps(key), _compact(value)))
    print("{\n%s\n}" % ",\n".join(out))


def _bare(node_id):
    return node_id.split(":", 1)[1].split("/", 1)[-1]


def _where(item):
    text = "%s:%d  confidence=%s source=%s staleness=%s" % (
        item["file"], item["line"], item["confidence"], item["source"], item["staleness"])
    return text + ("  %s" % item["note"] if "note" in item else "")


def _node_line(node):
    name = "goal #%s" % node["name"] if node["type"] == "Goal" else _bare(node["id"])
    issue = "  issue #%d" % node["issue"] if "issue" in node else ""
    return "node %s %s  %s%s" % (node["type"], name, _where(node), issue)


def _edge_line(edge):
    first = edge["evidence"][0]
    more = len(edge["evidence"]) - 1 + edge["evidence_cut"]
    ends = [("goal #" + e.split("#", 1)[1]) if e.startswith("Goal:") else _bare(e)
            for e in (edge["from"], edge["to"])]
    return "edge %s %s -> %s  %s%s" % (edge["type"], ends[0], ends[1], _where(first),
                                       "  +%d more" % more if more else "")


def _who(cited, matched, budget):
    """(lines, the `cut:` line): one line per source that imports, plans or reuses a
    matched file, its functions, or the file holding a matched function."""
    graph = cited.graph
    contained = {}
    for etype, source, target in graph.edges:
        if etype == "contains":
            contained.setdefault(source, []).append(target)

    def incoming(targets, relations, skip=()):
        found = {}
        for key in sorted(graph.edges):
            if key[2] in targets and key[0] in relations and key[1] not in skip:
                found.setdefault(key[1], []).append(key)
        return found

    def line(source, keys):
        evidence = sorted((RELATIONS.index(key[0]), found[1], found[0], found[3], found[4], key)
                          for key in keys for found in graph.edges[key]["evidence"])
        _rank, file, at, origin, confidence, _key = evidence[0]
        first = cited.cite(file, at, confidence, origin)
        relations = ",".join(sorted({k[0] for k in keys}, key=RELATIONS.index))
        targets = ", ".join(sorted({_bare(k[2]) for k in keys}))
        node = graph.nodes[source]
        head = "%s:%d  %s  %s" % (file, at, relations, targets)
        if node["type"] == "Goal":
            issue = "  issue #%s" % node["name"] if node["name"].isdigit() else ""
            head = "goal #%s  %s%s" % (node["name"], head, issue)
        tail = "  confidence=%s source=%s staleness=%s" % (confidence, origin, first["staleness"])
        tail += "  %s" % first["note"] if "note" in first else ""
        return head + tail + ("  +%d more" % (len(evidence) - 1) if len(evidence) > 1 else "")

    def record(node):
        kind = graph.nodes[node]["type"]
        return kind == "Goal" or kind == "File" and cited.G._doc_kind(graph.nodes[node]["name"]) in ("plan",
                                                                                                    "research")

    notes = []
    for node in filter(record, matched):
        name = graph.nodes[node]["name"]
        name = "#" + name if graph.nodes[node]["type"] == "Goal" else name
        notes.append("`who` takes files and functions; %s is a goal or its record. To see what it names: "
                     "graph.py find %s" % (name, shlex.quote(name)))
    matched = [n for n in matched if not record(n)]
    files = [n for n in matched if graph.nodes[n]["type"] == "File"]
    functions = [n for n in matched if graph.nodes[n]["type"] == "Function"]
    targets = set(files)
    for node in files:
        stack = [node]
        while stack:
            below = contained.get(stack.pop(), [])
            targets.update(below)
            stack.extend(below)
    sections = {"": incoming(targets, RELATIONS, skip=targets)} if files else {}
    for node in functions:                  # keyed by title, so a file with two matches is listed once
        path = node.split("::", 1)[0].replace("Function:", "File:", 1)
        sections["importers of the containing file %s (they import the file, not necessarily this "
                 "function):" % _bare(path)] = incoming({path}, ("imports",))
        sections["records that reuse %s:" % _bare(node)] = incoming({node}, ("reused",))
    lines, left, shown, dropped, cut = [], budget, set(), set(), 0
    for title, found in sections.items():
        ordered = sorted(found.items())        # by id: files (the importers) by path, then goals
        take, rest = ordered[:left], ordered[left:]
        if take:                                # no title without a line under it
            lines += [title] if title else []
            lines += [line(source, keys) for source, keys in take]
        shown.update(source for source, _keys in take)
        dropped.update(source for source, _keys in rest)
        cut += len(rest)
        left -= len(take)
    if matched and not lines and not cut:
        lines.append("no importer, planned or reused record is in the graph for these")
    hidden = len(dropped - shown)
    total = "cut: %d sources" % hidden + ("" if cut == hidden else " (%d lines)" % cut)
    return notes + lines, total


def answer(verb, seeds, depth, budget, directory, G):
    """Print one answer and return the exit code. `seeds` are raw: matching reads them, nothing else does."""
    cleaned = [clean(seed) for seed in seeds]
    if not all(cleaned):
        raise _Usage("a term is empty once control characters are removed")
    if verb in ("why", "history"):
        return _refuse(verb, seeds, cleaned, G.Checkout(directory), G)
    made = G.assemble(directory, serialise=False)
    if made.partial:
        sys.stderr.write("graph: partial build, covered %d of %d files (memory budget); nothing is answered "
                         "and no gap is logged\n" % (made.counts["covered"], made.total))
        return 3
    if made.findings:
        sys.stderr.write("\n".join(map(visible, ["graph: the assembled graph is invalid; nothing is answered"]
                                       + made.findings)) + "\n")
        return 1
    checkout, graph = made.checkout, made.graph
    cited = Cited(G, made)
    matched, unmatched, checks, functions, terms = [], [], [], [], set()
    used = {key[2] for key in graph.edges if key[0] != "contains"}         # what something imports or names
    for raw, seed in zip(seeds, cleaned):
        written = spelled(raw, checkout.view)
        found, folded = match(graph.nodes, written)
        if any(graph.nodes[n]["type"] == "Function" for n in found):
            functions.append(term_of(seed, checkout.repo))
        if found:
            matched.append(found)
            for node_id in found:
                node = graph.nodes[node_id]
                if node["type"] == "Goal":
                    checks.append(records_command(checkout.view, sorted(graph.records[node_id])))
                    continue
                record = node["type"] == "File" and G._doc_kind(node["name"]) in ("plan", "research")
                if not record:
                    checks.append(grep(checkout.view, node_term(node), folded))
                if record or node["type"] == "File" and node_id not in used:     # show that it is there
                    checks.append(records_command(checkout.view, [node["name"]]))
        else:
            unmatched.append(seed)
            term = search_term(term_of(seed, checkout.repo), G.LANGUAGES)
            checks.append(grep(checkout.view, term))
            # looked for in what was left out, never printed, so the seed as typed counts too
            typed = term_of(written, checkout.repo)
            name = typed.rstrip("/").rsplit("/", 1)[-1]             # `table.csv` is a file, not `Class.method`
            terms.update((term, search_term(typed, G.LANGUAGES), name or typed))
    checks = list(dict.fromkeys(checks))
    checks, check_cut = checks[:budget], max(0, len(checks) - budget)
    untracked = checkout.untracked()
    gap, code = None, 0
    if not matched:
        why = unproven(G, made, terms, untracked)
        if why:
            gap = "not logged: %s, so absence is not proven" % why
        else:
            gap, recorded = record_gap(checkout, cleaned)
            code = 0 if recorded else 4
    not_indexed = _not_indexed(made, untracked)
    if verb == "who":
        lines, cut = _who(cited, list(dict.fromkeys(n for found in matched for n in found)), budget)
        for name in functions:
            _say("calls are not recorded: this does not show who calls %s" % name)
        _say("who: %s (as of %s)" % (", ".join(cleaned), graph.extracted_at))
        for line in lines:
            _say(line)
        print(cut)
        print("unresolved loader calls: %s" % G._counted(
            {k: v for k, v in graph.unresolved.items() if k.endswith("_loader")}))
        print("not followed: %s; absence here is not proof" % NOT_FOLLOWED)
    else:
        nodes, edges, cut = walk(graph, matched, depth, budget)
        nodes = [cited.node(n) for n in nodes]
        edges = [cited.edge(e) for e in edges]
        if verb == "query":
            document = {"as_of": graph.extracted_at, "seeds": cleaned, "unmatched_seeds": unmatched,
                        "nodes": nodes, "edges": edges, "cut": cut, "not_indexed": not_indexed, "gap": gap,
                        "check": checks, "check_cut": check_cut}
            if gap is not None and not gap.startswith("not logged"):
                document["gap_list"] = gap_list_command(checkout)
            _print_json(document)
            return code
        _say("find: %s (as of %s)" % (", ".join(cleaned), graph.extracted_at))
        for node in nodes:
            _say(_node_line(node))
        for edge in edges:
            _say(_edge_line(edge))
        print("cut: %d nodes, %d edges" % (cut["nodes"], cut["edges"]))
    if unmatched:
        _say("unmatched terms: %s" % ", ".join(unmatched))
    print("not indexed: %s" % _compact(not_indexed))
    if gap is not None:
        _say("gap %s" % gap if gap.startswith("not ") else "gap: %s" % gap)
        if not gap.startswith("not logged"):
            _say("gap list: %s" % gap_list_command(checkout))
    for command in checks:
        _say("check: %s" % command)
    if check_cut:
        print("checks cut: %d" % check_cut)
    return code


def _checks_without_a_build(verb, raw, term, checkout, G):
    """The check for `why` or `history`, from the tracked file names: nothing is built. `raw` only matches;
    what is printed is a tracked path or the cleaned `term`."""
    term = term.rstrip(".:") or term
    number = re.fullmatch(r"#?([0-9]+)", term)
    paths = [p for p in (G.bad_path(raw, checkout.repo) for raw in checkout.tracked()) if p]
    if number and verb == "why":
        records = sorted(p for p in paths if G._doc_kind(p) in ("plan", "research")
                         and G.goal_of(posixpath.basename(p)[:-len(".md")]) == number.group(1))
        if records:
            return records_command(checkout.view, records)
    elif not number and "::" not in term:
        nodes = {"File:%s/%s" % (checkout.repo, p): {"id": "File:%s/%s" % (checkout.repo, p), "type": "File",
                                                     "name": p} for p in paths}
        written = spelled(term_of(raw.rstrip(".:") or raw, checkout.repo), checkout.view)
        found = [nodes[n] for n in match(nodes, written)[0]]
        if found and verb == "why":
            return grep(checkout.view, node_term(found[0]))
        if found and len(found) <= MAX_LISTED:
            return log_paths(checkout.view, [node["name"] for node in found])
    if verb == "why":
        return grep_command(checkout.view, term, G.LANGUAGES)
    return history_command(checkout.view, term, G.LANGUAGES)


def _refuse(verb, seeds, cleaned, checkout, G):
    if verb == "why":
        print("not answerable: the graph has no decision records (#2490)")
    else:
        print("not answerable: the graph has no changed edges (#2491)")
        print("`who` shows the goal records that planned or reused a file; a plan is not history.")
    for command in dict.fromkeys(_checks_without_a_build(verb, raw, term_of(seed, checkout.repo), checkout, G)
                                 for raw, seed in zip(seeds, cleaned)):
        _say("check: %s" % command)
    return 5


def main(verb, argv, G=None):
    """One verb of `graph.py`, or `sysgraph.py query`. `G` is the loaded `graph` module."""
    G = G or _load("graph")
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="backslashreplace")
        except (AttributeError, ValueError):
            pass
    try:
        code = answer(verb, *parse(verb, list(argv)), G)
        sys.stdout.flush()
        return code
    except BrokenPipeError:                     # the reader stopped, as `| head` does
        with open(os.devnull, "w") as sink:
            os.dup2(sink.fileno(), sys.stdout.fileno())
        return 0
    except _Usage as exc:
        sys.stderr.write("graph: %s\n%s" % (exc, _usage(verb)))
        return 2
    except G.Refusal as exc:
        sys.stderr.write("graph: %s\n" % visible(str(exc)))
        return 2
