#!/usr/bin/env python3
"""#2509: is this goal stuck? Three consecutive red verifies with the same failure and nothing changed between them.

Pure rules only; `loop.py` reads and writes the state and does the park. An attempt continues the streak only when
its failure signature equals the stored one AND its diff before the run equals the stored diff after the previous
attempt (what a run itself writes is absorbed that way, and every edit made between two runs still shows). No path
is excluded. Anything unreadable or wrong-typed in the stored block is read as no block; nothing here raises on it.
"""
import datetime
import hashlib
import importlib.util
import json
import pathlib
import re
import tempfile

THRESHOLD = 3
TAIL_LINES = 20
MAX_IDS = 10
MAX_CHARS = 200
#: The park text opens with this, and `loop._REASON_CLASS_RULES` lists it first (-> `failing_check`).
OPENING = "No progress: three identical verify failures with an unchanged diff."

_HERE = pathlib.Path(__file__).resolve().parent


def _load(name):
    spec = importlib.util.spec_from_file_location(name, _HERE / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _digest(*parts):
    return hashlib.sha256(json.dumps(parts).encode("utf-8", "surrogateescape")).hexdigest()[:32]


_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_TIMESTAMP = re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?")
_CLOCK = re.compile(r"\b\d{1,2}:\d{2}:\d{2}(\.\d+)?\b")
_DURATION = re.compile(r"\b\d+(\.\d+)?\s?(ns|us|µs|ms|s|secs?|seconds?|m|mins?|minutes?|h)\b")
_HEX = re.compile(r"\b0x[0-9a-fA-F]+")
_PID = re.compile(r"(?i)\b(pid|process id)([ =:#]*)\d+")


def _normalise(text, root):
    """Drop what differs between two runs of the same failure. Order matters: the repo root may sit under a temp
    directory, and a timestamp contains a clock time."""
    text = _ANSI.sub("", text or "")
    for path in sorted({str(root), str(pathlib.Path(root).resolve())}, key=len, reverse=True):
        text = text.replace(path, "<root>")
    temps = {"/tmp", "/var/folders", "/private/tmp", "/private/var/folders", tempfile.gettempdir()}
    text = re.sub(r"(?:%s)/[^\s'\":,)\]]*" % "|".join(map(re.escape, sorted(temps, key=len, reverse=True))),
                  "<tmp>", text)
    text = _TIMESTAMP.sub("<time>", text)
    text = _CLOCK.sub("<time>", text)
    text = _DURATION.sub("<duration>", text)
    text = _HEX.sub("<hex>", text)
    return _PID.sub(r"\1\2<n>", text)


def signature(output, rc, root, note=None):
    """-> (signature, ids). The signature is the exit code plus the sorted failing test ids when pytest's
    summary can be trusted to list them all, else the exit code, the last lines of output (normalised) and the
    planned-test `note`. (None, []) when there is neither an id nor a line of output. No output line is returned: none may be published."""
    ids, why = _load("known_flakes").parse_failures(output)
    if why is None:
        return _digest("ids", rc, sorted(ids)), sorted(ids)
    lines = [l.strip() for l in _normalise(output, root).splitlines() if l.strip()][-TAIL_LINES:]
    if not lines:
        return None, []
    return _digest("tail", rc, lines, _normalise(note or "", root)), []


def diff_key(files, head=None):
    """A key for one `state.content_fingerprint` `files` map; None when it could not be measured. An empty map still
    has a key. With `head` (no base ref: the map is measured against HEAD) a committed change also moves it."""
    if not isinstance(files, dict):
        return None
    pairs = sorted(files.items())
    if head is None:
        return "base:" + _digest(pairs)
    return "head:" + _digest(pairs, head)


def _read(block):
    """The stored block, or None for anything missing or wrong-typed (`bool` is not a count)."""
    if not isinstance(block, dict):
        return None
    count = block.get("count")
    if (block.get("v") != 1 or type(count) is not int or count < 1
            or not isinstance(block.get("signature"), str) or not isinstance(block.get("after"), str)
            or not isinstance(block.get("parked"), bool)
            or not isinstance(block.get("attempts"), list)
            or not all(isinstance(a, dict) for a in block["attempts"])):
        return None
    return block


def advance(prev, sig, before, after, attempt):
    """-> (block, due). `sig` is what `signature` returned; `before`/`after` are this run's diff keys."""
    value, ids = sig
    old = _read(prev)
    same = bool(old and not old["parked"] and old["signature"] == value and old["after"] == before)
    count = old["count"] + 1 if same else 1
    attempts = (old["attempts"][-(THRESHOLD - 1):] if same else []) + [attempt]
    block = {"v": 1, "signature": value, "ids": ids, "after": after, "count": count,
             "attempts": attempts, "parked": False}
    return block, count >= THRESHOLD


def carry(prev, before, after):
    """A run that did not finish neither counts nor resets. If nothing was edited before it, what it half-wrote
    becomes the new `after`, so those artifacts do not reset the next attempt."""
    old = _read(prev)
    if old and before is not None and after is not None and old["after"] == before:
        return dict(old, after=after)
    return old


#: From the first `[` to the end of an id: pytest's parameter part, whose values are test input (paths, hosts,
#: addresses). An id cut short at a ` - ` inside its parameters has no closing bracket and is dropped the same way.
_PARAMS = re.compile(r"\[.*", re.S)


def _public_id(test_id):
    """A failing test id as it may be published: without its parameter part. The signature uses the full id."""
    return _PARAMS.sub("[…]", str(test_id))


def _quoted(text, scrub, redact_paths):
    """One external string for a public comment: secrets and home paths redacted, then truncated and
    backtick-quoted so an `@name` cannot notify."""
    return "`%s`" % re.sub(r"[`\r\n]+", " ", redact_paths(scrub(str(text)))[0])[:MAX_CHARS]


def _when(at):
    try:
        return datetime.datetime.fromtimestamp(at, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (TypeError, ValueError, OverflowError, OSError):
        return "?"


def detail(block, evidence, marker_re):
    """The park text: signature, the failing ids and the three attempts. It becomes a public comment, so it carries no
    output line and each id goes without its parameter part and with home paths redacted; with no ids it names `evidence`, the repo-relative local file that keeps the output's end.
    `marker_re` matches the comment markers Sigma reads back; they are defused."""
    scrub, redact_paths = _load("scrub").scrub, _load("artifact_paths").scrub_text
    lines = [OPENING, "", "Failure signature: %s" % block.get("signature")]
    ids = block.get("ids") or []
    if ids:
        lines.append("Failing tests:")
        lines += ["- " + _quoted(_public_id(i), scrub, redact_paths) for i in ids[:MAX_IDS]]
    else:
        lines.append("No failing test ids were read. The end of the output is kept locally, not here: %s"
                     % _quoted(evidence, scrub, redact_paths))
    lines.append("Attempts:")
    for number, attempt in enumerate(block.get("attempts") or [], 1):
        lines.append("- attempt %d: %s, head %s, diff %s, exit %s" % (
            number, _when(attempt.get("at")), str(attempt.get("head") or "?")[:12],
            str(attempt.get("diff") or "?")[:17], attempt.get("exit")))
    return marker_re.sub("[defused]:", "\n".join(lines))
