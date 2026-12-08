"""Heaviest-first ordering (#2372): the conftest hook, the durations loader, the generator, and the CI flag."""
import json
import pathlib
import sys
import types

import pytest

import conftest as cf

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import test_durations as td  # noqa: E402


def items(*ids):
    return [types.SimpleNamespace(nodeid=i) for i in ids]


def ids(seq):
    return [i.nodeid for i in seq]


def test_heaviest_recorded_items_come_first():
    out = cf.order_heaviest_first(items("a", "b", "c", "d"), {"b": 5.0, "d": 90.0, "c": 20.0})
    assert ids(out) == ["d", "c", "b", "a"]


def test_unrecorded_items_keep_their_original_order_after_recorded():
    out = cf.order_heaviest_first(items("u1", "r", "u2", "u3"), {"r": 2.0})
    assert ids(out) == ["r", "u1", "u2", "u3"]


def test_equal_durations_keep_original_order():
    out = cf.order_heaviest_first(items("a", "b", "c"), {"a": 3.0, "b": 3.0, "c": 3.0})
    assert ids(out) == ["a", "b", "c"]


def test_no_map_means_no_change():
    src = items("z", "a", "m")
    assert ids(cf.order_heaviest_first(src, {})) == ["z", "a", "m"]


def test_missing_or_bad_file_is_an_empty_map(tmp_path):
    assert cf.load_durations(tmp_path / "absent.json") == {}
    bad = tmp_path / "bad.json"
    bad.write_text("{not json")
    assert cf.load_durations(bad) == {}
    bad.write_text("[1, 2]")
    assert cf.load_durations(bad) == {}


def test_loader_drops_non_numeric_values(tmp_path):
    f = tmp_path / "d.json"
    f.write_text(json.dumps({"a": 3, "b": "x", "c": True, "d": 1.5}))
    assert cf.load_durations(f) == {"a": 3.0, "d": 1.5}


def test_hook_reorders_in_place_and_never_drops_items(monkeypatch, tmp_path):
    f = tmp_path / "d.json"
    f.write_text(json.dumps({"b": 9}))
    monkeypatch.setattr(cf, "DURATIONS_FILE", f)
    src = items("a", "b", "c")
    cf.pytest_collection_modifyitems(None, src)
    assert ids(src) == ["b", "a", "c"]


def test_hook_with_no_file_leaves_order(monkeypatch, tmp_path):
    monkeypatch.setattr(cf, "DURATIONS_FILE", tmp_path / "absent.json")
    src = items("c", "b", "a")
    cf.pytest_collection_modifyitems(None, src)
    assert ids(src) == ["c", "b", "a"]


def test_generator_keeps_only_tests_over_one_second_and_resolves_node_ids(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_x.py").write_text("")
    xml = tmp_path / "j.xml"
    xml.write_text(
        '<testsuites><testsuite>'
        '<testcase classname="tests.test_x" name="test_slow[a]" time="12.34"/>'
        '<testcase classname="tests.test_x.TestC" name="test_cls" time="3.0"/>'
        '<testcase classname="tests.test_x" name="test_fast" time="1.0"/>'
        '<testcase classname="tests.nope" name="test_gone" time="50"/>'
        '</testsuite></testsuites>')
    assert td.collect([xml], tmp_path) == {
        "tests/test_x.py::TestC::test_cls": 3.0, "tests/test_x.py::test_slow[a]": 12.3}


def test_ci_uses_worksteal_never_loadfile_on_the_nightly_and_full_jobs():
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    runs = [ln for ln in ci.splitlines() if "ci_shard.py" in ln and "pytest" in ln]
    assert len(runs) == 2 and all("--dist worksteal" in ln for ln in runs)
    assert "loadfile" not in ci.replace("Do not use `loadfile`", "")


@pytest.mark.skipif(not (ROOT / "tools" / "test_durations.json").exists(), reason="no durations file committed")
def test_committed_durations_file_is_a_flat_map_of_seconds():
    data = json.loads((ROOT / "tools" / "test_durations.json").read_text(encoding="utf-8"))
    assert data and all(isinstance(v, (int, float)) and v > 1 for v in data.values())


def test_the_skip_hook_pin_allows_only_a_reorder_only_body():
    import ast
    import test_no_skip_hooks as pin

    def fn(src):
        return ast.parse(src).body[0]
    ok = "def h(config, items):\n    '''d'''\n    " + pin.REORDER_ONLY_BODY + "\n"
    assert pin._only_reorders(fn(ok))
    assert not pin._only_reorders(fn(ok + "    items.remove(items[0])\n"))
    assert not pin._only_reorders(fn("def h(config, items):\n    items[:] = [i for i in items if i]\n"))
    assert not pin._only_reorders(fn("def h(config, items):\n    items.clear()\n"))
