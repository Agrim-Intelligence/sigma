#!/usr/bin/env python3
"""Measure characters per token, per model, from local session records (#2521).

Reads records only when you run it. No network, and it writes nothing: it prints JSON to stdout.

METHOD. For each pair of consecutive assistant calls A and B in one record:
    new tokens = (input + cache creation + cache read of B)
               - (input + cache creation + cache read of A) - (output of A)
    ratio      = characters of the tool results between them / new tokens
The interval runs from the FIRST line of call A to the first line of call B, because lines of one
message id resume after the results of parallel tool calls have appeared. Repeated usage snapshots of
one id are merged as `phase_report.py` does (latest non-null value wins), and an id counts once across
all files. A model's figure is its accepted characters over its accepted new tokens, pooled.

REJECTED: an interval holding an attachment, a queued command, user text, a snapshot, a compaction, an
unreadable line, a tool result with any non-text block, a model switch, a call with no usage (never
bridged), a non-positive delta, or fewer than 6,000 characters.

LIMITS. The samples are mixed tool output, not skill prose; read output carries line-number prefixes;
thinking retained in later contexts can bias the subtraction.

USAGE
    python3 evals/chars_per_token.py                  # scans ~/.claude/projects, subagents included
    python3 evals/chars_per_token.py --records <dir>
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

MIN_CHARS = 6000
PROVISIONAL_BELOW = 20
CONTEXT_KEYS = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
#: Line types that put something other than a tool result into the next request.
REJECTING_TYPES = ("attachment", "file-history-snapshot", "summary", "queued_command")


def _lines(path: pathlib.Path):
    """Each line as a dict, or None for one that cannot be read."""
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                value = json.loads(line)
            except ValueError:
                value = None
            yield value if isinstance(value, dict) else None


def _message(line):
    message = line.get("message")
    return message if isinstance(message, dict) else {}


def _merged_usage(paths):
    usage = {}
    for path in paths:
        for line in _lines(path):
            if line is None or line.get("type") != "assistant":
                continue
            message = _message(line)
            mid, new = message.get("id"), message.get("usage")
            if isinstance(mid, str) and isinstance(new, dict):
                usage.setdefault(mid, {}).update({k: v for k, v in new.items() if v is not None})
    return usage


def _tool_result_chars(line):
    """Characters of a user line made of text-only tool results; None when anything else is in it."""
    if line.get("isCompactSummary") or line.get("isMeta"):
        return None
    content = _message(line).get("content")
    if not isinstance(content, list):
        return None
    chars = 0
    for block in content:
        if not isinstance(block, dict) or block.get("type") != "tool_result":
            return None
        body = block.get("content")
        if isinstance(body, str):
            chars += len(body)
        elif isinstance(body, list):
            for part in body:
                if not isinstance(part, dict) or part.get("type") != "text":
                    return None
                chars += len(part.get("text") or "")
        else:
            return None
    return chars


def _intervals(path):
    """(call A, call B, characters between them or None when the interval is not clean)."""
    previous, chars, dirty, seen = None, 0, False, set()
    for line in _lines(path):
        if line is None:
            dirty = True
            continue
        kind = line.get("type")
        if kind == "assistant":
            message = _message(line)
            mid = message.get("id") if isinstance(message.get("id"), str) else None
            if mid is not None and mid in seen:
                continue
            seen.add(mid)
            call = {"id": mid, "model": message.get("model"), "ts": line.get("timestamp") or ""}
            if previous is not None:
                yield previous, call, None if dirty else chars
            previous, chars, dirty = call, 0, False
        elif kind == "user":
            found = _tool_result_chars(line)
            if found is None:
                dirty = True
            else:
                chars += found
        elif kind in REJECTING_TYPES or (kind == "system" and line.get("subtype") == "compact_boundary"):
            dirty = True


def _context(usage):
    if not usage or not isinstance(usage.get("input_tokens"), int):
        return None
    return sum(usage.get(key) or 0 for key in CONTEXT_KEYS)


def measure(records: pathlib.Path) -> dict:
    """{model id: figures} for every model that made a call in any record under `records`."""
    paths = sorted(records.rglob("*.jsonl"))
    usage = _merged_usage(paths)
    found, counted = {}, set()
    for path in paths:
        source = "subagent" if "subagents" in path.relative_to(records).parts else "main"
        for a, b, chars in _intervals(path):
            model = b["model"]
            if not isinstance(model, str) or model.startswith("<"):
                continue
            row = found.setdefault(model, {"chars": 0, "tokens": 0, "days": [], "sources": {}, "ratios": []})
            if b["id"] is None or b["id"] in counted:
                continue
            counted.add(b["id"])
            before, after = _context(usage.get(a["id"])), _context(usage.get(b["id"]))
            output = (usage.get(a["id"]) or {}).get("output_tokens")
            if chars is None or a["model"] != model or before is None or after is None:
                continue
            if not isinstance(output, int) or chars < MIN_CHARS or after - before - output <= 0:
                continue
            tokens = after - before - output
            row["chars"] += chars
            row["tokens"] += tokens
            row["ratios"].append(chars / tokens)
            row["days"].append(b["ts"][:10])
            row["sources"][source] = row["sources"].get(source, 0) + 1
    out = {}
    for model, row in sorted(found.items()):
        samples = len(row["ratios"])
        out[model] = {
            "chars_per_token": round(row["chars"] / row["tokens"], 2) if samples else None,  # None is unmeasured
            "samples": samples,
            "provisional": samples < PROVISIONAL_BELOW,
            "first": min(row["days"], default=None),
            "last": max(row["days"], default=None),
            "lowest_sample": round(min(row["ratios"]), 2) if samples else None,
            "highest_sample": round(max(row["ratios"]), 2) if samples else None,
            "sources": row["sources"],
        }
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--records", type=pathlib.Path,
                        default=pathlib.Path.home() / ".claude" / "projects")
    args = parser.parse_args(argv)
    if not args.records.is_dir():
        print("chars_per_token: %s is not a folder of session records" % args.records, file=sys.stderr)
        return 2
    print(json.dumps(measure(args.records), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
