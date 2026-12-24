"""Goal facts for the local graph (#2491): the one home of the `dag-goals/1` sidecar.

The dependency map keeps numbers and codes only. This file keeps the few other facts the graph needs,
beside it in `.sdlc/state/dag-goals.json`: `{schema, repo, read_at, goals: {"<n>": {title, epic, feature,
url, updated_at, read_at}}}`. No body or comment is ever written. Only the dependency map refresh writes
it (`dag_collect.refresh`, under the refresh lock); `graph.py build` reads it, and treats it as untrusted
input (it can be hand edited).

Cost and scale: the whole file is read and rewritten on each saved refresh, at most `MAX_ENTRIES` entries
(oldest reading dropped first), so it stops growing there. Entries for closed goals keep their last title
until they are dropped. Stdlib only.
"""
import datetime
import importlib.util
import json
import pathlib
import re
import unicodedata

_HERE = pathlib.Path(__file__).resolve().parent


def _load(name):
    spec = importlib.util.spec_from_file_location(name, _HERE / f"{name}.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m


scrub = _load("scrub")
features = _load("features")
state = _load("state")

SCHEMA = "dag-goals/1"
NAME = "dag-goals.json"
MAX_ENTRIES = 5000
MAX_BYTES = 16 * 1024 * 1024
MAX_TITLE, MAX_SLUG, MAX_URL = 200, 100, 2048
_EPIC_LINE = re.compile(r"^ {0,3}Part of epic #([0-9]{1,9})\.[ \t\r]*$", re.MULTILINE)
_TS = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ\Z")
_URL = re.compile(r"https://[!-~]+\Z")                  # printable ASCII, no space
_REPO = re.compile(r"[A-Za-z0-9._-]{1,100}/[A-Za-z0-9._-]{1,100}\Z")
_NUMBER = re.compile(r"[1-9][0-9]{0,8}\Z")


def path(sdlc):
    return pathlib.Path(sdlc) / "state" / NAME


def clean_title(value):
    """One line of at most 200 characters with secrets redacted, or None. Scrubbed BEFORE the cut: cutting
    first could leave half a secret that no pattern matches."""
    if not isinstance(value, str):
        return None
    # Format characters are removed, not spaced: a zero-width space would split a secret past the patterns.
    text = "".join(" " if unicodedata.category(c).startswith("C") else c
                   for c in value if unicodedata.category(c) != "Cf")
    return scrub.scrub(" ".join(text.split()))[:MAX_TITLE] or None


def _number(value):
    return value if type(value) is int and 0 < value <= 999999999 else None


def _ts(value):
    """A stamp of that shape that is also a real date and time, else None."""
    if not isinstance(value, str) or not _TS.match(value):
        return None
    try:
        datetime.datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return None
    return value


def _slug(value):
    """A feature name from external text, or None. A name `scrub` would change is dropped whole: a redacted
    name would invent a feature."""
    if not isinstance(value, str) or len(value) > MAX_SLUG or not features._is_unit_name(value):
        return None
    return value if scrub.scrub(value) == value else None


def _url(value):
    if not isinstance(value, str) or len(value) > MAX_URL or not _URL.match(value):
        return None
    return None if any(c in value for c in "@?#") else value


def _epic(body):
    if not isinstance(body, str):
        return None
    found = {int(n) for n in _EPIC_LINE.findall(features._visible(body))}
    return _number(found.pop()) if len(found) == 1 else None


def entry(item, repo, stamp):
    """The facts kept for one issue payload. Never raises."""
    try:
        unit = features.read(item).unit
    except Exception:                                   # noqa: BLE001 - e.g. AmbiguousUnit: no feature
        unit = None
    url = _url(item.get("html_url"))
    number = _number(item.get("number"))
    if url is None and repo and number:
        url = _url("https://github.com/%s/issues/%d" % (repo, number))
    return {"title": clean_title(item.get("title")), "epic": _epic(item.get("body")), "feature": _slug(unit),
            "url": url, "updated_at": _ts(item.get("updated_at")), "read_at": stamp}


def _checked(raw):
    """A stored entry with every field validated again; unknown keys are dropped."""
    return {"title": clean_title(raw.get("title")), "epic": _number(raw.get("epic")),
            "feature": _slug(raw.get("feature")), "url": _url(raw.get("url")),
            "updated_at": _ts(raw.get("updated_at")), "read_at": _ts(raw.get("read_at"))}


def load(sdlc):
    """`{repo, read_at, goals: {number: entry}}`, or None for a missing, oversized or damaged file. Never
    raises."""
    try:
        with open(path(sdlc), "rb") as handle:
            data = handle.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            return None
        doc = json.loads(data.decode("utf-8"))
        if doc["schema"] != SCHEMA or _ts(doc["read_at"]) is None or not isinstance(doc["goals"], dict):
            return None
        goals = {int(k): _checked(v) for k, v in doc["goals"].items() if _NUMBER.match(k) and isinstance(v, dict)}
        repo = doc.get("repo")
        repo = repo if isinstance(repo, str) and _REPO.match(repo) else None
        return {"repo": repo, "read_at": doc["read_at"], "goals": goals}
    except Exception:                                   # noqa: BLE001 - untrusted file: none known
        return None


def save(sdlc, repo, entries, stamp):
    """Merge `entries` (`{number: entry}`) over the previous file of the same repository and publish it."""
    previous = load(sdlc)
    goals = dict(previous["goals"]) if previous and previous["repo"] == repo else {}
    goals.update(entries)
    keep = sorted(goals, key=lambda n: (goals[n]["read_at"] or "", n))[max(0, len(goals) - MAX_ENTRIES):]
    doc = {"schema": SCHEMA, "repo": repo, "read_at": stamp, "goals": {str(n): goals[n] for n in sorted(keep)}}
    target = path(sdlc)
    target.parent.mkdir(parents=True, exist_ok=True)
    state.atomic_write_text(target, json.dumps(doc, sort_keys=True, ensure_ascii=False,
                                               separators=(",", ":")) + "\n")
