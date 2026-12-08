#!/usr/bin/env python3
"""Print the test files of one shard of the full CI tier, one path per line (#2255).

    python3 tools/ci_shard.py <index> <count> [tests-dir] [--ignore=PATH ...]     # index is 1-based

`--ignore=PATH` drops a file before the deal (the nightly tier passes its $SLOW list, #2272), so the
remaining files are still balanced across the shards; pytest's own --ignore does not apply to a path
named on its command line.

Deterministic and balanced: each `test_*.py` under the tests directory has a weight (measured test
seconds, tools/ci_shard_weights.json; a file with no entry gets the median weight), and the files are
dealt heaviest-first to the currently lightest shard (ties broken by sorted name). Every file is in
exactly one shard, so the union of all shards is the whole suite. Read-only: writes nothing.

Refresh the weights from the junit artifacts of a full-tier run (per-file sum of testcase time) when
the shards drift apart; a stale weight costs balance, never coverage. The file's reserved key
"_generated" (YYYY-MM-DD) says when it was refreshed; the script prints a warning on stderr when that
date is more than 14 days old, missing or unreadable (#2400). File mtime and git history are not
used: a CI checkout makes the first fresh and the second shallow. The warning never changes the deal.
"""
import datetime
import json
import statistics
import sys
from pathlib import Path

STALE_DAYS = 14

WEIGHTS = Path(__file__).resolve().with_name("ci_shard_weights.json")


def _read():
    try:
        data = json.loads(WEIGHTS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def load_weights():
    """Per-file weights; reserved keys (leading underscore) are metadata, never weights."""
    return {k: v for k, v in _read().items() if not k.startswith("_")}


def staleness_warning(today=None, data=None):
    """A warning line when the weights are older than STALE_DAYS, else None."""
    data = _read() if data is None else data
    today = today or datetime.date.today()
    try:
        stamp = datetime.date.fromisoformat(str(data["_generated"]))
    except (KeyError, ValueError):
        return f"ci_shard: WARNING {WEIGHTS.name} has no readable \"_generated\" date; refresh it from a full-tier run's junit artifacts"
    age = (today - stamp).days
    if age > STALE_DAYS:
        return (f"ci_shard: WARNING {WEIGHTS.name} was generated {stamp} ({age} days ago, limit {STALE_DAYS}); "
                "refresh it from a full-tier run's junit artifacts and update \"_generated\" (balance only, never coverage)")
    return None


def shard(files, index, count, weights=None):
    """Files of shard `index` (1-based) out of `count`; `files` are paths or names."""
    if count < 1 or not 1 <= index <= count:
        raise ValueError(f"shard index {index} is outside 1..{count}")
    weights = load_weights() if weights is None else weights
    default = statistics.median(weights.values()) if weights else 1
    ordered = sorted(files, key=lambda p: Path(p).name)
    ordered.sort(key=lambda p: -weights.get(Path(p).name, default))  # stable: ties keep sorted-name order
    load = [0.0] * count
    mine = []
    for f in ordered:
        i = min(range(count), key=lambda k: (load[k], k))
        load[i] += max(weights.get(Path(f).name, default), 1)
        if i == index - 1:
            mine.append(f)
    return sorted(mine, key=lambda p: Path(p).name)


def main(argv):
    if len(argv) < 2 or argv[1] in ("-h", "--help"):
        print(__doc__)
        return 0 if argv[1:2] in (["-h"], ["--help"]) else 2
    ignored = {Path(a.split("=", 1)[1]).name for a in argv[1:] if a.startswith("--ignore=")}
    args = [a for a in argv[1:] if not a.startswith("--ignore=")]
    if len(args) < 2:
        print(__doc__)
        return 2
    index, count = int(args[0]), int(args[1])
    root = Path(args[2] if len(args) > 2 else "tests")
    warning = staleness_warning()
    if warning:
        print(warning, file=sys.stderr)
    files = [str(p) for p in root.glob("test_*.py") if p.name not in ignored]
    for f in shard(files, index, count):
        print(f)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
