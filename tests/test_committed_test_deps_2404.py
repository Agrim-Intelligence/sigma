"""#2404: the committed `tools/test_deps.json` parses, is version 2, and names only repository paths that exist.

A path the map lists that a later change deletes fails here until the map is refreshed (docs/configuration.md);
that is deliberate, so a stale edge is never silently carried.
"""
import json
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).resolve().parent.parent
MAP = ROOT / "tools" / "test_deps.json"


def _map():
    return json.loads(MAP.read_text(encoding="utf-8"))


def _tracked():
    out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    return set(out.splitlines())


def test_map_parses_and_is_version_2():
    data = _map()
    assert data["version"] == 2
    assert isinstance(data["files"], dict) and data["files"]
    assert isinstance(data["dirs"], dict)
    assert isinstance(data["generated"], str) and data["generated"]


def test_map_lists_only_paths_that_exist():
    data, tracked = _map(), _tracked()
    missing = []
    for test, deps in data["files"].items():
        if test not in tracked:
            missing.append(test)
        missing += [d for d in deps if d not in tracked]
    for test, dirs in data["dirs"].items():
        if test not in tracked:
            missing.append(test)
        for d in dirs:
            if d != "./" and not (ROOT / d).is_dir():
                missing.append(d)
    assert not missing, "stale map entries (refresh tools/test_deps.json): %s" % sorted(set(missing))[:10]


def test_map_holds_no_absolute_or_temp_path():
    text = MAP.read_text(encoding="utf-8")
    for needle in ("/home/", "/root/", "/tmp/", "/Users/", "\\\\"):
        assert needle not in text, needle
