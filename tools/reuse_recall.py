#!/usr/bin/env python3
"""usage: reuse_recall.py [repo]

Does the candidate list of `reuse.py candidates` find the reused code better than plain search? (#2492, AC-5.)
No model and no network: it reads git objects and prints to stdout. It never fetches.

STOP RULE, written before the first run: if the function list does not beat plain search by at least 10 points at
top 10 (headline table, the list with recorded wording, as the product shows it), function candidates are not
pushed; the lookup stays something asked for. Numbers are published whichever way they fall.

Definitions, fixed before the first run:
  gold rows   the `reuse` and `extend` rows of the research reports tracked at HEAD; the query is the Capability cell
  corpus      the tree at the report's `**Searched at:**` commit, else at the first parent of the commit that added
              the report; a row with neither is excluded and counted
  wording     recorded wording only from other goals' reports present in that tree; a report not added by an
              ancestor of that commit is a leak (exit 1)
  list        the 10 function lines the product shows; a file counts for top 5 (top 10) when it is among the files
              of the first 5 (10) lines
  plain       `git grep -l -i -F` for each query word over the same files; ranked by distinct words, then path;
              top 5 (top 10) are the first 5 (10) files
  headline    rows whose gold is a non-test `.py` file; the second table counts every gold row, with plain search
              over all tracked files outside `.sdlc/` and the list scoring nothing on other files
"""
import importlib.util
import pathlib
import sys
import types

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "skills" / "sigma-loop" / "scripts"
AREAS = {"graph": ("1981", "2487", "2488", "681"),
         "reuse tooling": ("2281", "2282", "2283", "2285", "2286", "2290"),
         "decision records": ("665", "2482"), "doctor": ("2504",), "acceptance criteria": ("535",),
         "parallel holds": ("544",)}
MARGIN = 10
METHODS = ("list", "list+wording", "plain")


def _load(name, directory=SCRIPTS):
    spec = importlib.util.spec_from_file_location(name, directory / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


C = _load("reuse_candidates")
REUSE = _load("reuse")
GRAPH = _load("graph", ROOT / "skills" / "sigma-kg" / "scripts")


def _git(root, *args):
    return C._git(root, *args)


def _git_text(root, *args):
    return _git(root, *args).stdout.decode("utf-8", "replace").strip()


def area_of(goal):
    return next((area for area, goals in AREAS.items() if goal in goals), "other")


def tree(root, commit):
    """{path: object id} of the regular files at `commit`."""
    out = {}
    for record in _git(root, "ls-tree", "-r", "-z", "--full-tree", commit).stdout.split(b"\0"):
        if record:
            meta, _, raw = record.partition(b"\t")
            mode, kind, oid = meta.split(b" ")
            if kind == b"blob" and mode != b"120000":
                out[raw.decode("utf-8", "replace")] = oid.decode()
    return out


def report_paths(files):
    return sorted(p for p in files if p.startswith(".sdlc/research/") and p.endswith(".md") and p.count("/") == 2)


def goal_of(path):
    return GRAPH.goal_of(path.rsplit("/", 1)[1][:-len(".md")])


def reports_at(root, commit):
    """[(path, text, rows)] for every research report in the tree at `commit`."""
    files = tree(root, commit)
    paths = report_paths(files)
    read = C.blobs(root, [files[p] for p in paths])
    out = []
    for path in paths:
        text = (read.get(files[path]) or b"").decode("utf-8", "replace")
        out.append((path, text, [dict(row, line=line) for row, line in REUSE.reuse_rows_with_lines(text)]))
    return out


def wording_reports(root, commit, goal):
    """The reports a goal searching at `commit` could have read: those of other goals in that tree."""
    return [r for r in reports_at(root, commit) if goal_of(r[0]) != goal]


def leaks(root, commit, reports):
    """The reports among `reports` that `commit` did not yet hold: added by a commit that is not its ancestor. Kept
    apart from the collection above, so a fault there cannot also pass here."""
    added = C.adding_commits(root)
    return [path for path, _text, _rows in reports
            if path not in added or _git(root, "merge-base", "--is-ancestor", added[path], commit).returncode != 0]


def corpus_commit(root, path, text, added):
    searched = REUSE.parse_reuse(text)["searched_at"] or ""
    for spec in ([searched] if REUSE.SEARCHED_AT.fullmatch(searched) else []) + \
            (["%s~1" % added[path]] if path in added else []):
        found = _git(root, "rev-parse", "--verify", "--quiet", "--end-of-options", spec + "^{commit}")
        if found.returncode == 0:
            return found.stdout.decode().strip()
    return None


def plain_search(root, commit, words, paths):
    """The files among `paths` that hold any of `words`, ranked by how many distinct words they hold, then path."""
    held = {}
    for word in dict.fromkeys(words):
        done = _git(root, "grep", "-l", "-z", "-I", "-i", "-F", "-e", word, commit, "--")
        for name in done.stdout.decode("utf-8", "replace").split("\0"):
            path = name.split(":", 1)[-1]
            if path in paths:
                held[path] = held.get(path, 0) + 1
    return sorted(held, key=lambda p: (-held[p], p))


def _hits(files, gold):
    return {"top5": gold in files[:5], "top10": gold in files[:10]}


def _list_hits(found, gold, name):
    out = {}
    for top in (5, 10):
        shown = found[:top]
        out["top%d" % top] = gold in [f["path"] for f in shown]
        out["function%d" % top] = bool(name) and any((f["path"], f["qualname"]) == (gold, name) for f in shown)
    return out


def measure(root):
    """.rows (one dict per gold row that has a corpus), .excluded, .leaks."""
    root = pathlib.Path(root).resolve()
    head = _git_text(root, "rev-parse", "HEAD")
    added = C.adding_commits(root)
    rows, excluded, leaked, parsed, trees = [], 0, [], {}, {}
    for path, text, report_rows in reports_at(root, head):
        goal = goal_of(path)
        gold = [g for g in C.reused_rows(report_rows)]
        if goal is None or not gold:
            continue
        commit = corpus_commit(root, path, text, added)
        if commit is None:
            excluded += len(gold)
            continue
        if commit not in trees:
            files = tree(root, commit)
            code = {p: oid for p, oid in files.items() if p.endswith(".py") and not p.startswith(".sdlc/")
                    and not C._load("tamper_scan")._TEST_PATH.search(p)}
            missing = [oid for oid in code.values() if oid not in parsed]
            for oid, data in C.blobs(root, missing).items():
                parsed[oid] = C.defs_of(data or b"")
            trees[commit] = (files, code)
        files, code = trees[commit]
        functions = [f for p, oid in sorted(code.items()) for f in C.functions_of(p, parsed[oid])]
        plain_index = C.index(functions)
        others = wording_reports(root, commit, goal)
        leaked += [p for p in leaks(root, commit, others) if p not in leaked]
        everything = {p for p in files if not p.startswith(".sdlc/")}
        for capability, gold_path, start, end in gold:
            words = C.tokens(capability)
            name = C.enclosing(parsed[code[gold_path]], start, end) if gold_path in code and start else None
            worded = [dict(f, wording=[]) for f in functions]
            C.attach_wording(root, others, worded, set(words))
            python = gold_path.endswith(".py") and not C._load("tamper_scan")._TEST_PATH.search(gold_path)
            row = {"goal": goal, "capability": capability, "area": area_of(goal), "python": bool(python),
                   "resolved": bool(name), "reports": [r[0] for r in others],
                   "list": _list_hits(C.rank(plain_index, capability), gold_path, name),
                   "list+wording": _list_hits(C.rank(C.index(worded), capability), gold_path, name),
                   "plain": _hits(plain_search(root, commit, words, set(code)), gold_path),
                   "plain-all": _hits(plain_search(root, commit, words, everything), gold_path)}
            rows.append(row)
    return types.SimpleNamespace(rows=rows, excluded=excluded, leaks=leaked, head=head)


def _share(rows, method, key):
    hits = sum(1 for r in rows if r[method][key])
    return "%d/%d (%.0f%%)" % (hits, len(rows), 100.0 * hits / len(rows)) if rows else "-"


def _table(rows, methods, label="area"):
    lines = ["| %s | rows | %s |" % (label, " | ".join("%s top %d" % (m, k) for m in methods for k in (5, 10))),
             "| --- | --- |%s" % (" --- |" * (2 * len(methods)))]
    for area in list(AREAS) + ["other", "all"]:
        chosen = [r for r in rows if area == "all" or r["area"] == area]
        if chosen:
            lines.append("| %s | %d | %s |" % (area, len(chosen), " | ".join(
                _share(chosen, m, "top%d" % k) for m in methods for k in (5, 10))))
    return lines


def verdict(list_percent, plain_percent):
    return "met" if list_percent - plain_percent >= MARGIN else "not met"


def render(results):
    rows = results.rows
    headline = [r for r in rows if r["python"]]
    lines = ["measured at %s" % results.head, "excluded, no commit to search: %d row(s)" % results.excluded, "",
             "headline (gold is a non-test .py file): %d rows, files, top 5 and top 10" % len(headline)]
    lines += _table(headline, METHODS)
    resolved = [r for r in headline if r["resolved"]]
    lines += ["", "the list by function (%d headline rows whose line lies in a function):" % len(resolved)]
    for method in ("list", "list+wording"):
        lines.append("%s: top 5 %s, top 10 %s" % (method, _share(resolved, method, "function5"),
                                                  _share(resolved, method, "function10")))
    lines += ["", "all gold rows: %d rows (%d not a non-test .py file)" % (len(rows), len(rows) - len(headline))]
    lines += _table([dict(r, plain=r["plain-all"]) for r in rows], METHODS)
    named = sorted({r["area"] for r in headline} - {"other"})
    if len(named) < 5:
        lines += ["", "only %d area(s) named above have headline rows: fewer than five" % len(named)]
    if headline:
        percent = {m: 100.0 * sum(r[m]["top10"] for r in headline) / len(headline) for m in METHODS}
        difference = percent["list+wording"] - percent["plain"]
        lines += ["", "stop rule (beat plain search by %d points at top 10): the list with wording is %+.1f points; "
                  "%s" % (MARGIN, difference, verdict(percent["list+wording"], percent["plain"]))]
    lines += ["", "Biases: each Capability cell was written by an agent that had already found the code, so the query "
                  "favours both methods; rows cluster by area; the scoring was not tuned on these rows."]
    return "\n".join(lines)


def main(argv):
    if len(argv) > 1 or argv[:1] in (["-h"], ["--help"]):
        print(__doc__)
        return 0 if argv[:1] in (["-h"], ["--help"]) else 2
    results = measure(argv[0] if argv else ROOT)
    if results.leaks:
        for path in results.leaks:
            print("LEAK: %s was not yet written when its corpus was" % path, file=sys.stderr)
        return 1
    print(render(results))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
