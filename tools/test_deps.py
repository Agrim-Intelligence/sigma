#!/usr/bin/env python3
"""Combine the per-worker parts of a test-dependency recording into one map (#2373).

    SIGMA_RECORD_TEST_DEPS=out/deps.json python -m pytest tests/test_x.py -n auto
    python3 tools/test_deps.py merge out/deps.json

``merge OUT`` reads every ``OUT.part.*`` file, unions the paths per test file and writes OUT as
``{"version":1,"commit":<sha>,"generated":<utc>,"files":{"tests/test_x.py":["skills/...", ...]}}``.
Parts are deleted only after OUT is written. No parts is an error (exit 2), never an empty map.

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


def merge(out):
    parts = sorted(glob.glob(glob.escape(out) + ".part.*"))
    parts = [p for p in parts if not p.endswith(".tmp")]
    if not parts:
        raise SystemExit(f"test_deps: no parts found for {out} (expected {out}.part.*)")
    files, ran = {}, set()
    for p in parts:
        for data in _read_part(p):
            for test, deps in data["files"].items():
                files.setdefault(test, set()).update(deps)
            ran.update(data.get("ran", ()))
    try:
        sha = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True,
                             cwd=os.path.dirname(os.path.abspath(__file__)), check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        sha = "unknown"
    result = {"version": 1, "commit": sha,
              "generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
              "files": {k: sorted(v) for k, v in sorted(files.items())}}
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


def main(argv):
    if len(argv) == 2 and argv[1] in ("--help", "-h"):
        print("usage: test_deps.py merge [--require-complete] <path>\n\n" + __doc__)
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
