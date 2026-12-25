"""Goals and what they changed, for `graph.py` (#2491).

Reads two local files of the main checkout (the goal facts sidecar and the stored dependency map) and the
git history of the view. It runs no git itself: `graph.py` passes its one runner in as `git(args)`. No
network call. Titles, subjects and URLs are external text: the sidecar re-cleans what it loads, and a
commit subject is only matched for goal numbers, never stored.

Attribution of a commit, in order: a `Merge pull request #P from <owner>/sdlc/N` subject gives goal N; a
trailing run of two or more `(#N)` gives all but the last (the pull request); a single trailing `(#N)`
counts only when N is already a known goal. Anything else is counted as unattributed, never guessed.

Cost and scale: one `git log` of at most `HISTORY_MAX` first-parent commits, buffered whole, so its bytes
grow with commits times changed paths (see docs/knowledge-graph.md, Measurements).
"""
import importlib.util
import pathlib
import re

LOOP_SCRIPTS = pathlib.Path(__file__).resolve().parent.parent.parent / "sigma-loop" / "scripts"


def _load(name):
    spec = importlib.util.spec_from_file_location(name, LOOP_SCRIPTS / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


dag_goals = _load("dag_goals")
dag_store = _load("dag_store")

HISTORY_MAX = 20000
MAX_CHANGED_EVIDENCE = 8
MAX_REFS = 8
BASES = ("origin/HEAD", "origin/main", "origin/master")
SHALLOW_LINE = "change history is partial (shallow clone)"
NOT_READ = "history: not read"
_MERGE = re.compile(r"Merge pull request #[0-9]{1,9} from [^/\s]+/sdlc/([0-9]{1,9})\Z")
_TRAIL = re.compile(r"(?:\s*\(#[0-9]{1,9}\))+\s*\Z")
_REF = re.compile(r"\(#([0-9]{1,9})\)")
_TRACKED = re.compile(r"\.sdlc/(?:acceptance/([0-9]{1,9})\.md|evidence/goals/([0-9]{1,9})/.+)\Z")


# ------------------------------------------------------------------------------------------------ goals

def _configured_repo(sdlc):
    try:
        return dag_store._cfg(sdlc, None)["discovery"]["github"]["repo"]
    except Exception:                                   # noqa: BLE001 - none configured
        return None


def _other_repo(configured, stated):
    """True when both name a repository and they differ. GitHub names ignore case."""
    return isinstance(configured, str) and isinstance(stated, str) and configured.lower() != stated.lower()


def read(checkout, now):
    """`{sidecar, map, age}` from the main checkout's files. A missing or damaged file is None, and so is one
    written for another repository than the configured one: its numbers name other issues."""
    sdlc = checkout.main / ".sdlc"
    sidecar = dag_goals.load(sdlc)
    found, _why = dag_store.load(sdlc)
    configured = _configured_repo(sdlc)
    if sidecar and _other_repo(configured, sidecar["repo"]):
        sidecar = None
    if found and _other_repo(configured, found["header"].get("repo")):
        found = None
    age = None
    if sidecar:
        age = max(0, int(now - dag_store.parse_ts(sidecar["read_at"])))
    return {"sidecar": sidecar, "map": found, "age": age}


def _age(seconds):
    for unit, size in (("d", 86400), ("h", 3600), ("m", 60)):
        if seconds >= size:
            return "%d%s" % (seconds // size, unit)
    return "%ds" % seconds


def goals_line(data):
    sidecar = data["sidecar"]
    if not sidecar or not sidecar["goals"]:
        return "goals: none known"
    return "goals: %d, read %s ago" % (len(sidecar["goals"]), _age(data["age"]))


def _goal(graph, number):
    """The id of goal `number` (or a local goal id), adding a node only if none is there."""
    node_id = "Goal:%s#%s" % (graph.repo, number)
    graph.nodes.setdefault(node_id, {"id": node_id, "type": "Goal", "name": str(number)})
    return node_id


def _map_nodes(data):
    """{number: node} of the stored map's issues (not its pull requests)."""
    return {n["number"]: n for n in (data["map"] or {}).get("nodes", ()) if n.get("kind", "issue") == "issue"}


def add(graph, data):
    """Goal and Feature nodes, `part_of` and `blocked_by`. Run after the file loop, so a goal a plan or
    research record made is updated, not replaced."""
    entries = data["sidecar"]["goals"] if data["sidecar"] else {}
    mapped = _map_nodes(data)
    for number in sorted(set(entries) | set(mapped)):
        node = graph.nodes[_goal(graph, number)]
        title = (entries.get(number) or {}).get("title")
        if title:
            node["name"] = title
        if (mapped.get(number) or {}).get("state") in ("open", "closed"):
            node["state"] = mapped[number]["state"]
    for number, entry in sorted(entries.items()):
        source = _goal(graph, number)
        if entry["epic"] and entry["epic"] != number:
            _stated(graph, "part_of", source, lambda: _goal(graph, entry["epic"]), entry)
        if entry["feature"]:
            _stated(graph, "part_of", source, lambda: _feature(graph, entry["feature"]), entry)
    for edge in (data["map"] or {}).get("edges", ()):
        blocker, blocked = edge.get("blocker"), edge.get("blocked")
        if blocker in mapped and blocked in mapped and blocker != blocked:
            _stated(graph, "blocked_by", _goal(graph, blocked), lambda: _goal(graph, blocker), entries.get(blocked))


def _feature(graph, slug):
    node_id = "Feature:%s#%s" % (graph.repo, slug)
    graph.nodes.setdefault(node_id, {"id": node_id, "type": "Feature", "name": slug})
    return node_id


def _stated(graph, etype, source_id, target, entry):
    """An edge the issue states, anchored on the issue's URL at the revision that was read. `target()` adds
    the target node, so nothing is added for an edge that is skipped."""
    if not entry or not entry["url"] or not entry["updated_at"]:
        graph.unresolved["goal_no_anchor"] = graph.unresolved.get("goal_no_anchor", 0) + 1
        return
    graph.fact_edge(etype, source_id, target(), {"source": "human", "url": entry["url"],
                    "version": entry["updated_at"], "extracted_at": graph.extracted_at, "confidence": "resolved"})


# ------------------------------------------------------------------------------------------------ history

def shallow(git):
    proc = git(["rev-parse", "--is-shallow-repository"])
    return proc.returncode == 0 and proc.stdout.strip() == b"true"


def _base(git):
    """(revision to walk or None, lines). Unmerged commits are never linked silently."""
    for ref in BASES:
        if git(["rev-parse", "-q", "--verify", "refs/remotes/%s^{commit}" % ref]).returncode != 0:
            continue
        proc = git(["merge-base", "HEAD", "refs/remotes/" + ref])
        if proc.returncode != 0:
            return None, ["%s (no common history with %s)" % (NOT_READ, ref)]
        return proc.stdout.strip().decode("ascii"), []
    return "HEAD", ["history: walked from HEAD (no origin default branch); unmerged commits may count"]


def parse_log(out):
    """(sha, parents, subject, [path bytes]) of `git log -z --name-only --format=%x00%H%x00%P%x00%s`."""
    tokens, at = out.split(b"\0"), 0
    while at + 2 < len(tokens):
        if not tokens[at]:
            at += 1
            continue
        sha, parents, subject = tokens[at:at + 3]
        at += 3
        files = []
        while at < len(tokens) and tokens[at]:
            files.append(tokens[at] if files else tokens[at].lstrip(b"\n"))
            at += 1
        yield sha.decode("ascii"), parents, subject.decode("utf-8", "replace"), files


def _goals_of(subject, known, pulls):
    merged = _MERGE.match(subject)
    if merged:
        return [int(merged.group(1))]
    trail = _TRAIL.search(subject)
    refs = [int(n) for n in _REF.findall(trail.group(0))] if trail else []
    if len(refs) > 1:
        return [n for n in refs[:-1][:MAX_REFS] if n not in pulls]
    return [n for n in refs if n in known]


def _known(graph, data):
    known = set(data["sidecar"]["goals"]) if data["sidecar"] else set()
    known.update(n for n, node in _map_nodes(data).items() if node.get("state") in ("open", "closed"))
    known.update(graph.documented)
    for path in graph.paths:
        found = _TRACKED.match(path)
        if found:
            known.add(int(found.group(1) or found.group(2)))
    return known


def changes(graph, git, data, is_shallow):
    """`changed` edges from the default branch's history; returns the lines `build` prints."""
    try:
        rev, lines = _base(git)
        if rev is None:
            return lines
        proc = git(["log", "--no-show-signature", "--no-ext-diff", "--no-textconv", "--encoding=UTF-8",
                    "--max-count=%d" % HISTORY_MAX, "--first-parent", "--diff-merges=first-parent",
                    "--no-renames", "--name-only", "-z", "--format=%x00%H%x00%P%x00%s", rev, "--"])
    except Exception:                                   # noqa: BLE001 - the runner's refusal (timeout)
        return [NOT_READ]
    if proc.returncode != 0:
        return lines + [NOT_READ]
    known = _known(graph, data)
    pulls = {n["number"] for n in (data["map"] or {}).get("nodes", ()) if n.get("kind") == "pr"}
    read, walked, linked, outside = 0, 0, 0, set()
    for sha, parents, subject, files in parse_log(proc.stdout):     # newest first
        read += 1
        if is_shallow and not parents:
            continue                                    # a boundary commit diffs as the whole tree
        walked += 1
        goals = _goals_of(subject, known, pulls)
        if not goals:
            continue
        linked += 1
        for raw in files:
            name = raw.decode("utf-8", "surrogateescape")
            if name not in graph.paths:
                outside.add(raw)
                continue
            for number in goals:
                graph.fact_edge("changed", _goal(graph, number), graph.file_id(name),
                                {"source": "human", "commit": sha, "extracted_at": graph.extracted_at,
                                 "confidence": "resolved"}, MAX_CHANGED_EVIDENCE)
    if read >= HISTORY_MAX:
        lines.append("history: newest %d commits only" % HISTORY_MAX)
    lines.append("history: %d commits, %d linked, %d unattributed, %d paths not in this view"
                 % (walked, linked, walked - linked, len(outside)))
    return lines
