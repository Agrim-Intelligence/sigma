#!/usr/bin/env python3
"""Combine the per-worker parts of a test-dependency recording into one map (#2373).

    SIGMA_RECORD_TEST_DEPS=out/deps.json python -m pytest tests/test_x.py -n auto
    python3 tools/test_deps.py merge out/deps.json

``merge OUT`` reads every ``OUT.part.*`` file, unions the paths per test file and writes OUT as
``{"version":1,"commit":<sha>,"generated":<utc>,"files":{"tests/test_x.py":["skills/...", ...]}}``.
Parts are deleted only after OUT is written. No parts is an error (exit 2), never an empty map.
"""
import datetime
import glob
import json
import os
import subprocess
import sys


def merge(out):
    parts = sorted(glob.glob(glob.escape(out) + ".part.*"))
    parts = [p for p in parts if not p.endswith(".tmp")]
    if not parts:
        raise SystemExit(f"test_deps: no parts found for {out} (expected {out}.part.*)")
    files = {}
    for p in parts:
        with open(p, encoding="utf-8") as fh:
            data = json.load(fh)
        if data.get("version") != 1:
            raise SystemExit(f"test_deps: {p} has unsupported version {data.get('version')!r}")
        for test, deps in data["files"].items():
            files.setdefault(test, set()).update(deps)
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
    return result


def main(argv):
    if len(argv) == 2 and argv[1] in ("--help", "-h"):
        print("usage: test_deps.py merge <path>\n\n" + __doc__)
        return 0
    if len(argv) != 3 or argv[1] != "merge":
        print(__doc__, file=sys.stderr)
        return 2
    r = merge(argv[2])
    print(f"test_deps: {len(r['files'])} test files, {sum(map(len, r['files'].values()))} edges -> {argv[2]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
