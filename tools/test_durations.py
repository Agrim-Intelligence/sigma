#!/usr/bin/env python3
"""Write tools/test_durations.json from JUnit files (#2372).

    python3 tools/test_durations.py <junit.xml> [<junit.xml> ...] > tools/test_durations.json

Keeps only tests that took over 1 s (keeps the file small), keyed by pytest node id; when a test appears
in several files the largest time is kept. The ordering hook in tests/conftest.py reads the result; with
no file present the suite order is unchanged. Source: the weekly full-tier `junit-*` artifacts
(`gh run download <run-id> -R Agrim-Intelligence/sigma`). A stale entry costs ordering quality, never coverage.
"""
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
THRESHOLD = 1.0


def node_id(classname, name, root=ROOT):
    """`tests.test_x.TestC` + `test_y[1]` -> `tests/test_x.py::TestC::test_y[1]`: the longest dotted
    prefix naming an existing .py file is the module, the rest are classes."""
    parts = classname.split(".")
    for n in range(len(parts), 0, -1):
        rel = "/".join(parts[:n]) + ".py"
        if (root / rel).is_file():
            return "::".join([rel] + parts[n:] + [name])
    return None


def collect(paths, root=ROOT):
    out = {}
    for p in paths:
        for case in ET.parse(p).getroot().iter("testcase"):
            t = float(case.get("time") or 0)
            if t <= THRESHOLD:
                continue
            nid = node_id(case.get("classname", ""), case.get("name", ""), root)
            if nid:
                out[nid] = max(out.get(nid, 0.0), round(t, 1))
    return dict(sorted(out.items()))


def main(argv):
    if not argv:
        print(__doc__, file=sys.stderr)
        return 2
    json.dump(collect(argv), sys.stdout, indent=0, sort_keys=True)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
