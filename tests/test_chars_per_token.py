"""#2521 — the characters-per-token method, on hand-built session records.

Every ratio asserted here is hand-computed from the fixture numbers. Each rejection rule has its own
case, built from the same clean interval with exactly one thing added, so disabling one rule turns
its own case red and nothing else.
"""
import json
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
MODULE = ROOT / "evals" / "chars_per_token.py"
RATIOS = ROOT / "evals" / "token_ratios.json"
MODEL = "claude-test-1"


def _call(mid, total=None, output=None, model=MODEL, ts="2026-01-02T03:04:05Z", tool="t"):
    message = {"id": mid, "model": model, "role": "assistant",
               "content": [{"type": "tool_use", "id": tool, "name": "Read", "input": {}}]}
    if total is not None:
        message["usage"] = {"input_tokens": 2, "cache_creation_input_tokens": total - 2,
                            "cache_read_input_tokens": 0, "output_tokens": output}
    return {"type": "assistant", "timestamp": ts, "message": message}


def _result(chars, tool="t", content=None):
    return {"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": tool, "content": "x" * chars if content is None else content}]}}


def _record(root, name, *lines):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join((l if isinstance(l, str) else json.dumps(l)) + "\n" for l in lines),
                    encoding="utf-8")


def _clean(*between, chars=9000, a_total=1000, a_out=100, b_total=4100, **b):
    """chars / (b_total - a_total - a_out) = 9000 / 3000 = 3.0 by default."""
    return [_call("a", a_total, a_out), _result(chars), *between, _call("b", b_total, 50, **b)]


def _measure(root):
    """Through the command line, so a missing or broken script is a failed assertion, not an error."""
    result = subprocess.run([sys.executable, str(MODULE), "--records", str(root)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_a_clean_interval_is_counted_with_the_hand_computed_ratio(tmp_path):
    _record(tmp_path, "s.jsonl", *_clean())
    row = _measure(tmp_path)[MODEL]
    assert row["samples"] == 1
    assert row["chars_per_token"] == 3.0
    assert (row["first"], row["last"]) == ("2026-01-02", "2026-01-02")
    assert row["provisional"] is True


def test_the_ratio_pools_characters_over_tokens_and_twenty_samples_is_not_provisional(tmp_path):
    lines = [_call("c0", 1000, 0)]
    total = 1000
    for i in range(1, 21):
        total += 3000
        lines += [_result(9000), _call("c%d" % i, total, 0)]
    _record(tmp_path, "s.jsonl", *lines)
    row = _measure(tmp_path)[MODEL]
    assert (row["samples"], row["chars_per_token"], row["provisional"]) == (20, 3.0, False)


def test_parallel_tool_calls_whose_id_lines_resume_after_results_are_counted_whole(tmp_path):
    _record(tmp_path, "s.jsonl", _call("a", 1000, 100, tool="t1"), _result(4000, "t1"),
            _call("a", 1000, 100, tool="t2"), _result(5000, "t2"), _call("b", 4100, 50))
    row = _measure(tmp_path)[MODEL]
    assert (row["samples"], row["chars_per_token"]) == (1, 3.0)


def test_text_blocks_in_a_tool_result_are_counted(tmp_path):
    _record(tmp_path, "s.jsonl", _call("a", 1000, 100),
            _result(0, content=[{"type": "text", "text": "x" * 9000}]), _call("b", 4100, 50))
    assert _measure(tmp_path)[MODEL]["chars_per_token"] == 3.0


def _attachment(kind):
    return {"type": "attachment", "attachment": {"type": kind}}


@pytest.mark.parametrize("between", [
    _attachment("total_tokens_reminder"),
    _attachment("queued_command"),
    {"type": "user", "message": {"role": "user", "content": "please also do this"}},
    {"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": "hi"}]}},
    {"type": "file-history-snapshot"},
    {"type": "system", "subtype": "compact_boundary"},
    "{not json",
    {"type": "summary"},
    {"type": "queued_command"},
    {**_result(5), "isMeta": True},
    {**_result(5), "isCompactSummary": True},
    {"type": "user", "message": {"role": "user", "content": [{"type": "other_result", "content": "hi"}]}},
], ids=["attachment", "queued-command", "user-string", "user-text", "snapshot", "compaction", "unreadable",
        "summary", "queued-command-line", "meta", "compact-summary", "other-block"])
def test_anything_else_entering_the_interval_rejects_it(tmp_path, between):
    _record(tmp_path, "s.jsonl", *_clean(between))
    assert _measure(tmp_path)[MODEL]["samples"] == 0


def test_a_model_switch_rejects_the_interval(tmp_path):
    _record(tmp_path, "s.jsonl", *_clean(model="claude-other-2"))
    assert all(row["samples"] == 0 for row in _measure(tmp_path).values())


@pytest.mark.parametrize("block", ["image", "document", "tool_reference"])
def test_a_tool_result_with_a_non_text_block_rejects_the_interval(tmp_path, block):
    _record(tmp_path, "s.jsonl", _call("a", 1000, 100),
            _result(0, content=[{"type": "text", "text": "x" * 9000}, {"type": block}]),
            _call("b", 4100, 50))
    assert _measure(tmp_path)[MODEL]["samples"] == 0


def test_a_non_positive_delta_rejects_the_interval(tmp_path):
    _record(tmp_path, "s.jsonl", *_clean(b_total=1100))
    assert _measure(tmp_path)[MODEL]["samples"] == 0


def test_fewer_than_6000_characters_rejects_the_interval(tmp_path):
    _record(tmp_path, "s.jsonl", *_clean(chars=5999))
    assert _measure(tmp_path)[MODEL]["samples"] == 0


def test_a_call_with_no_usage_rejects_the_intervals_and_is_never_bridged(tmp_path):
    _record(tmp_path, "s.jsonl", _call("a", 1000, 100), _result(9000), _call("x"), _result(9000),
            _call("b", 4100, 50))
    assert _measure(tmp_path)[MODEL]["samples"] == 0


def test_a_call_whose_usage_has_no_input_count_is_not_read_as_an_empty_context(tmp_path):
    partial = _call("x")
    partial["message"]["usage"] = {"output_tokens": 10}
    _record(tmp_path, "s.jsonl", _call("a", 1000, 100), _result(9000), partial, _result(9000),
            _call("b", 4100, 50))
    assert _measure(tmp_path)[MODEL]["samples"] == 0


def test_a_repeated_id_merges_its_usage_and_counts_once_across_two_files(tmp_path):
    early = _call("b", 4100, 1)
    early["message"]["usage"]["cache_creation_input_tokens"] = 1
    late = _call("b", 4100, 50)
    late["message"]["usage"]["input_tokens"] = None  # a later null must not erase the earlier value
    lines = [_call("a", 1000, 100), _result(9000), early, late]
    _record(tmp_path, "s.jsonl", *lines)
    _record(tmp_path, "s/subagents/agent-1.jsonl", *lines)
    row = _measure(tmp_path)[MODEL]
    assert (row["samples"], row["chars_per_token"]) == (1, 3.0)


def test_subagent_records_are_scanned_recursively(tmp_path):
    _record(tmp_path, "s/subagents/agent-1.jsonl", *_clean())
    row = _measure(tmp_path)[MODEL]
    assert row["samples"] == 1 and row["sources"] == {"subagent": 1}


def test_the_command_line_prints_the_figures_and_writes_nothing(tmp_path):
    _record(tmp_path, "s.jsonl", *_clean())
    before = sorted(p.as_posix() for p in tmp_path.rglob("*"))
    result = subprocess.run([sys.executable, str(MODULE), "--records", str(tmp_path)],
                            capture_output=True, text=True, cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)[MODEL]["chars_per_token"] == 3.0
    assert sorted(p.as_posix() for p in tmp_path.rglob("*")) == before


def test_a_missing_records_folder_is_refused_not_reported_as_empty(tmp_path):
    result = subprocess.run([sys.executable, str(MODULE), "--records", str(tmp_path / "nowhere")],
                            capture_output=True, text=True)
    assert result.returncode == 2 and result.stdout == ""
    assert "not a folder" in result.stderr


def test_the_committed_ratios_state_the_sample_each_figure_came_from():
    """AC-1. A figure without its sample is the thing this file exists to prevent."""
    assert RATIOS.is_file(), "no ratios are committed"
    models = json.loads(RATIOS.read_text(encoding="utf-8"))["models"]
    assert {"claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5"} <= set(models)
    for name, entry in models.items():
        assert entry["method"] and entry["limits"] and entry["samples_from"], name
        assert isinstance(entry["samples"], int), name
        assert entry["provisional"] is (entry["samples"] < 20), name
        if entry["chars_per_token"] is None:
            assert entry["samples"] == 0, name
            assert "no accepted sample" in entry["samples_from"], name
        else:
            assert entry["chars_per_token"] > 0 and entry["samples"] > 0, name
            assert len(entry["date_range"]) == 2 and all(entry["date_range"]), name
    for required in ("claude-opus-5-6", "claude-sonnet-5-6"):
        assert models[required]["chars_per_token"] is not None, required
