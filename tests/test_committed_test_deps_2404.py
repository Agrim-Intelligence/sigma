"""#2404: the committed `tools/test_deps.json` parses, is version 2, names test-file keys, and holds no machine path.

This deliberately does NOT require every key or target to exist in `git ls-files`. Such a check made any later PR
that deletes or renames a mapped file fail CI until the map was re-recorded, and a missing target is harmless to
selection: it never matches a changed path, so it can only select nothing extra. A stale map is already handled by
`map_max_age_days` (docs/configuration.md), so the guard stays on what would corrupt the map itself.
"""
import json
import re
import pathlib

TEST_FILE = re.compile(r"tests/(?:[\w-]+/)*test_[\w.-]+\.py")  # tests/test_*.py, and tests/e2e/test_*.py
ROOT = pathlib.Path(__file__).resolve().parent.parent
MAP = ROOT / "tools" / "test_deps.json"


def _map():
    return json.loads(MAP.read_text(encoding="utf-8"))


def test_map_parses_and_is_version_2():
    data = _map()
    assert data["version"] == 2
    assert isinstance(data["files"], dict) and data["files"]
    assert isinstance(data["dirs"], dict)
    assert isinstance(data["generated"], str) and data["generated"]


def test_every_key_is_a_test_file_pattern():
    data = _map()
    bad = [k for k in list(data["files"]) + list(data["dirs"]) if not TEST_FILE.fullmatch(k)]
    assert not bad, "map keys that are not test files (tests/**/test_*.py): %s" % sorted(bad)[:10]


def test_map_holds_no_absolute_or_temp_path():
    text = MAP.read_text(encoding="utf-8")
    for needle in ("/home/", "/root/", "/tmp/", "/Users/", "\\\\"):
        assert needle not in text, needle
