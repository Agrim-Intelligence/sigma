#!/usr/bin/env python3
"""Combine the per-worker parts of a test-dependency recording into one map (#2373).

    SIGMA_RECORD_TEST_DEPS=out/deps.json python -m pytest tests/test_x.py -n auto
    python3 tools/test_deps.py merge out/deps.json

``merge OUT`` reads every ``OUT.part.*`` file, unions the paths per test file and writes OUT as
``{"version":2,"commit":<sha>,"generated":<utc>,"files":{"tests/test_x.py":["skills/...", ...]},
"dirs":{"tests/test_y.py":["skills/", ...]}}``.
Parts are deleted only after OUT is written. No parts is an error (exit 2), never an empty map.

Universe readers (#2433, rule a2): a test that read at least ``UNIVERSE_SHARE`` (90%) of the tracked files under a
directory D that holds at least ``UNIVERSE_MIN_FILES`` (20) tracked files, measured from its own recorded edges and
``git ls-files``, is recorded under ``dirs`` with D (``"./"`` is the whole repository), and its file edges inside D are
dropped: any changed or added path under D selects it, including a path no run has recorded yet. Only the outermost
qualifying directory is recorded. Version 1 maps (no ``dirs``) are still read by ``affected_tests``.

``convert IN OUT [--ref REV]`` applies the same detection to a finished map, taking the tracked files from ``git ls-tree``
at REV (default: the map's own commit).

Function edges (#2433, rule d): when the parts carry ``funcs`` (``SIGMA_RECORD_FUNCS=1``, see ``tests/_dep_recorder.py``),
``merge`` writes ``"funcs":{"tests/test_x.py":{"skills/sigma-loop/scripts/state.py":["load","State.save"]}}`` for the hub
files only: those at least ``HUB_FANIN`` (200) test files reach, counted from the file edges before directory edges drop
any. An entry is written only where it is a complete account of what the test runs of that file: not when the test opened
the file as text (``text_reads``), and not when it handed its path to a subprocess and no Python child reported entering a
function of it (``spawned``), and not when a Python child or forked process of the test started and never reported
back (``child_start`` without ``child_done``, or more Python spawns than reports). ``import_time`` lists, per hub, the
functions entered while the hub's top-level code ran: a change to one selects every dependent. Whatever is missing stays a file-level edge, which ``affected_tests`` always selects.

A part is a journal, one JSON line per flush: ``{"version":1,"files":{test:[paths]},"ran":[test,...]}``
(an older single-document part, whole file one JSON object, is still read). After writing OUT, merge compares
the test files that ran (the union of every ``ran``) with the files that have an entry, and prints each one that
ran with no entry on stderr, so a lost recording is never silent (#2404). ``--require-complete`` also makes that
exit 1 (OUT is still written). A test file on disk that no part says ran is listed as a count only: a partial run
legitimately skips files.
"""
import datetime
import glob
import json
import os
import subprocess
import sys


def _read_part(path):
    """Yield the documents of one part: a journal of JSON lines, or one JSON document (the old shape)."""
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    try:
        docs = [json.loads(text)]
    except ValueError:
        docs = []
        for n, line in enumerate(text.splitlines(), 1):
            if not line.strip():
                continue
            try:
                docs.append(json.loads(line))
            except ValueError:
                if n == len(text.splitlines()):   # a line cut short by a killed process: drop only it
                    continue
                raise SystemExit(f"test_deps: {path} line {n} is not JSON")
    for doc in docs:
        if not isinstance(doc, dict) or doc.get("version") != 1:
            v = doc.get("version") if isinstance(doc, dict) else doc
            raise SystemExit(f"test_deps: {path} has unsupported version {v!r}")
        yield doc


def gaps(files, ran, root=None):
    """(ran-without-entry, on-disk-never-ran) test files, both sorted."""
    missing = sorted(t for t in ran if not files.get(t))
    on_disk = set()
    if root and os.path.isdir(os.path.join(root, "tests")):
        on_disk = {"tests/" + n for n in os.listdir(os.path.join(root, "tests")) if n.startswith("test_") and n.endswith(".py")}
    return missing, sorted(on_disk - set(ran) - set(files))


HUB_FANIN = 200
MODULE_CODE = "<module>"
UNIVERSE_SHARE = 0.9
UNIVERSE_MIN_FILES = 20
ROOT_DIR = "./"


def _ancestors(path):
    """Every directory holding `path`, outermost first, as `a/`, `a/b/` and the root `./`."""
    parts = path.split("/")[:-1]
    return [ROOT_DIR] + ["/".join(parts[:i]) + "/" for i in range(1, len(parts) + 1)]


def split_universe(files, tracked, share=UNIVERSE_SHARE, min_files=UNIVERSE_MIN_FILES):
    """-> (files with the universe edges removed, {test: [dir, ...]}). `files` is {test: iterable of paths}."""
    tracked = set(tracked)
    totals = {}
    for path in tracked:
        for d in _ancestors(path):
            totals[d] = totals.get(d, 0) + 1
    big = {d for d, n in totals.items() if n >= min_files}
    kept, dirs = {}, {}
    for test, deps in files.items():
        deps = set(deps)
        seen = {}
        for path in deps & tracked:
            for d in _ancestors(path):
                if d in big:
                    seen[d] = seen.get(d, 0) + 1
        chosen = []
        for d in sorted((d for d in seen if seen[d] >= share * totals[d]), key=lambda d: (d.count("/") if d != ROOT_DIR else -1, d)):
            if not any(c == ROOT_DIR or d.startswith(c) for c in chosen):   # an outer directory already covers it
                chosen.append(d)
        if chosen:
            dirs[test] = sorted(chosen)
        kept[test] = {p for p in deps if not any(c == ROOT_DIR or p.startswith(c) for c in chosen)}
    return kept, dirs


def _collect_funcs(log, data):
    child = data.get("origin") == "child"
    for test, per_file in (data.get("funcs") or {}).items():
        for path, names in per_file.items():
            log["funcs"].setdefault(test, {}).setdefault(path, set()).update(names)
            if child:
                log["child"].setdefault(test, set()).add(path)
    for path, names in (data.get("import_time") or {}).items():
        log["import_time"].setdefault(path, set()).update(names)
    for key in ("starts", "dones"):
        for test, n in (data.get("child_start" if key == "starts" else "child_done") or {}).items():
            log[key][test] = log[key].get(test, 0) + n
    for test, n in (data.get("py_spawns") or {}).items():
        log["py_spawns"][test] = max(log["py_spawns"].get(test, 0), n)       # a running total per process, one process per test file
    for key in ("text_reads", "spawned"):
        for test, paths in (data.get(key) or {}).items():
            log[key].setdefault(test, set()).update(paths)


def build_funcs(files, log, hub_fanin=HUB_FANIN):
    """-> {test: {hub: [names]}} for the hub files; see the module doc for which entries are withheld."""
    fan = {}
    for deps in files.values():
        for path in deps:
            fan[path] = fan.get(path, 0) + 1
    hubs = {p for p, n in fan.items() if n >= hub_fanin}
    out = {}
    for test, per_file in log["funcs"].items():
        if log["starts"].get(test, 0) > log["dones"].get(test, 0) or log["py_spawns"].get(test, 0) > log["dones"].get(test, 0):
            continue            # a Python child (or fork) of this test never reported back: its record is not a full account
        for path, names in per_file.items():
            if path not in hubs or path not in files.get(test, ()):
                continue
            if path in log["text_reads"].get(test, ()):
                continue                       # it reads the file's text: any change to the file concerns it
            if path in log["spawned"].get(test, ()) and path not in log["child"].get(test, ()):
                continue                       # a subprocess got the path and reported nothing: not a full account
            out.setdefault(test, {})[path] = sorted(n for n in names if n != MODULE_CODE)
    return {t: dict(sorted(v.items())) for t, v in sorted(out.items())}


def build_import_time(funcs, log):
    """-> {hub: [names]} entered while a hub's top-level code ran, for the hubs that have function edges."""
    hubs = {p for per in funcs.values() for p in per}
    return {p: sorted(n for n in log["import_time"].get(p, ()) if n != MODULE_CODE) for p in sorted(hubs)}


def _git_lines(argv, cwd):
    return subprocess.run(argv, capture_output=True, text=True, cwd=cwd, check=True).stdout.splitlines()


def merge(out, root=None):
    parts = sorted(glob.glob(glob.escape(out) + ".part.*"))
    parts = [p for p in parts if not p.endswith(".tmp")]
    if not parts:
        raise SystemExit(f"test_deps: no parts found for {out} (expected {out}.part.*)")
    files, ran = {}, set()
    func_log = {"funcs": {}, "child": {}, "text_reads": {}, "spawned": {}, "import_time": {}, "starts": {}, "dones": {},
                "py_spawns": {}}
    for p in parts:
        for data in _read_part(p):
            for test, deps in data["files"].items():
                files.setdefault(test, set()).update(deps)
            ran.update(data.get("ran", ()))
            _collect_funcs(func_log, data)
    try:
        sha = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True,
                             cwd=os.path.dirname(os.path.abspath(__file__)), check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        sha = "unknown"
    here = root or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    try:
        tracked = _git_lines(["git", "ls-files"], here)
    except (OSError, subprocess.CalledProcessError):
        tracked = []        # no git: no directory edges are derived, every file edge stays as recorded
        print(f"test_deps: WARNING cannot list tracked files in {here}; no directory edges derived", file=sys.stderr)
    funcs = build_funcs(files, func_log)
    import_time = build_import_time(funcs, func_log)
    files, dirs = split_universe(files, tracked)
    result = {"version": 2, "commit": sha,
              "generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
              "files": {k: sorted(v) for k, v in sorted(files.items())}, "dirs": dict(sorted(dirs.items()))}
    if funcs:
        result["funcs"] = funcs
        result["import_time"] = import_time
    tmp = out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=1)
        fh.write("\n")
    os.replace(tmp, out)
    for p in parts:
        os.remove(p)
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    result["missing"], result["never_ran"] = gaps(result["files"], ran, root)
    result["ran"] = len(ran)
    return result


def convert(src, dst, ref=None, root=None):
    """Rewrite the finished map `src` as a version 2 map at `dst` (see the module doc). -> the result."""
    with open(src, encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict) or data.get("version") not in (1, 2) or not isinstance(data.get("files"), dict):
        raise SystemExit(f"test_deps: {src} is not a version 1 or 2 map")
    ref = ref or data.get("commit")
    here = root or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    try:
        tracked = _git_lines(["git", "ls-tree", "-r", "--name-only", ref], here)
    except (OSError, subprocess.CalledProcessError, TypeError):
        raise SystemExit(f"test_deps: cannot list the tracked files at {ref!r}")
    files = {t: set(d) for t, d in data["files"].items()}
    if data.get("dirs"):       # the dropped inner edges cannot be recovered, so a converted map is not converted again
        raise SystemExit(f"test_deps: {src} already has directory edges; convert a map recorded before them")
    files, dirs = split_universe(files, tracked)
    result = {"version": 2, "commit": data.get("commit"), "generated": data.get("generated"),
              "files": {k: sorted(v) for k, v in sorted(files.items())}, "dirs": dict(sorted(dirs.items()))}
    if data.get("funcs"):
        result["funcs"] = data["funcs"]
        result["import_time"] = data.get("import_time", {})
    try:
        with open(dst + ".tmp", "w", encoding="utf-8") as fh:
            json.dump(result, fh, indent=1)
            fh.write("\n")
        os.replace(dst + ".tmp", dst)
    except BaseException:          # a failed write leaves no half-written sibling behind
        try:
            os.unlink(dst + ".tmp")
        except OSError:
            pass
        raise
    return result


def main(argv):
    if len(argv) == 2 and argv[1] in ("--help", "-h"):
        print("usage: test_deps.py merge [--require-complete] <path>\n"
              "       test_deps.py convert <in> <out> [--ref <rev>]\n\n" + __doc__)
        return 0
    if len(argv) >= 2 and argv[1] == "convert":
        ref = None
        if "--ref" in argv:
            i = argv.index("--ref")
            ref, argv = (argv[i + 1] if i + 1 < len(argv) else None), argv[:i] + argv[i + 2:]
            if ref is None:
                print(__doc__, file=sys.stderr)
                return 2
        if len(argv) != 4:
            print(__doc__, file=sys.stderr)
            return 2
        r = convert(argv[2], argv[3], ref)
        print(f"test_deps: {len(r['dirs'])} directory readers, {sum(map(len, r['files'].values()))} file edges left -> {argv[3]}")
        return 0
    strict = "--require-complete" in argv
    argv = [a for a in argv if a != "--require-complete"]
    if len(argv) != 3 or argv[1] != "merge":
        print(__doc__, file=sys.stderr)
        return 2
    r = merge(argv[2])
    print(f"test_deps: {len(r['files'])} test files, {sum(map(len, r['files'].values()))} edges -> {argv[2]}")
    print(f"test_deps: {r['ran']} test files ran, {len(r['missing'])} of them with no entry, "
          f"{len(r['never_ran'])} test files on disk never ran")
    if r["missing"]:
        print("test_deps: WARNING test files that ran and have no entry (their changes would select nothing):",
              file=sys.stderr)
        for t in r["missing"]:
            print(f"  {t}", file=sys.stderr)
        if strict:
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
