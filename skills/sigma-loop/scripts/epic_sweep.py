"""#2274: the epic sweep. Finds open epics whose sub-issues are all closed, checks the done-when, closes or flags.

GitHub never closes a parent when its last sub-issue closes, and epics are never `sdlc:goal`, so no phase touches
them. All sub-issues closed is necessary, not sufficient: the body can name work (scope, Tracks, goals) that was
never filed under the epic, was re-parented to another epic, or closed `not_planned`. Per the product-lead ruling on
#2274, an epic whose leftover work moved to another epic stays open until that work closes.

Config `epics.auto_close`: `off` | `flag` (comment only, never close) | `close`. Opt-in: an absent or unknown value
reads as `off`. `epics.labels` lists extra epic labels beside `epic`.

Candidates: open, epic-labelled, at least one sub-issue, every sub-issue closed. Skipped, with a reason:
`no_children`, `open_children`, `open_child_epic` (a child that is itself an open epic), `keep_open` (the comment
marker `sigma:keep-open`, mirroring `sigma:keep-parked`, or a label of that name).

Checks, in order: (1) every `#N` the body names that is not a sub-issue is read; one that is still open, or cannot be
read, is a gap (`moved` when it is parented to another issue: already tracked, so no follow-up is filed; `open` or
`unreadable` otherwise). (2) the done-when judge (an independent reviewer, injected as `host.judge`) is given the
epic body, each child and how it closed, and the state of each referenced issue, and returns `{met, gaps}`.
A judge that is absent or returns nothing means the done-when was NOT checked: nothing is closed or flagged for it.
(3) any gap means the epic stays open.

Fail closed: a read error leaves that epic untouched; without a verdict nothing is filed or closed; while any named
issue is missing nothing is filed.

Before every close, comment and filing the epic (`host.read_epic`), its comments and sub-issues are read again; any
change or read error means no further write for it.

Writes (only with `apply`): `close` mode closes a met epic as `completed` with a comment naming the children, and for
each gap with no tracked home files one follow-up parented to the epic. `flag` mode posts the comment only. A gap
comment carries `sigma:epic-gaps keys=...`; a later sweep with the same keys posts nothing, a changed set posts once
more, and a follow-up is filed only for a key no earlier marker listed. Each close or flag is recorded through
`host.record` (the ledger, in the real host). The host does every read and write, so tests use fixtures only.

The real host, the judge and the periodic tick are `epic_host.py`. CLI (a dry run unless `--apply`): `USAGE`.
"""
import importlib.util
import json
import pathlib
import re
import sys

_HERE = pathlib.Path(__file__).resolve().parent

MODES = ("off", "flag", "close")
DEFAULT_MODE = "off"
KEEP_OPEN_MARKER = "sigma:keep-open"
GAPS_MARKER = "sigma:epic-gaps"
MET_MARKER = "sigma:epic-met"
CLOSED_MARKER = "sigma:epic-closed"
EPIC_LABEL = "epic"

# No leading zero (`#000000` is a colour), nothing glued on with `-letter` (a heading anchor); `\b` drops `#1e90ff`.
_REF = re.compile(r"(?<![\w/&])#([1-9]\d*)\b(?!-[A-Za-z])")
#: Link targets (`](#2-setup)`, `href="#3"`) and colour values are not issue references.
_NOT_REFS = re.compile(r"\]\([^)\s]*#[^)]*\)|\b(?:href|src)=[\"'][^\"']*[\"']"
                       r"|(?:colou?r|background|fill|stroke)\s*[:=]\s*[\"']?#[0-9A-Fa-f]{3,8}\b", re.I)
_KEEP_RE = re.compile(r"<!--\s*%s\s*-->" % re.escape(KEEP_OPEN_MARKER))
_GAPS_RE = re.compile(r"<!--\s*%s keys=([^ >]*)(?: filed=([^ >]*))?\s*-->" % re.escape(GAPS_MARKER))


def _block(config):
    b = (config or {}).get("epics")
    return b if isinstance(b, dict) else {}


def mode(config):
    v = _block(config).get("auto_close", DEFAULT_MODE)
    return v if v in MODES else DEFAULT_MODE


def epic_labels(config):
    extra = _block(config).get("labels")
    return {EPIC_LABEL, *[x for x in (extra if isinstance(extra, list) else []) if isinstance(x, str)]}


def _names(labels):
    return {(l.get("name") if isinstance(l, dict) else l) for l in (labels or [])}


#: Where an epic came from is not work it still owes (docs/dossier-pipeline.md writes this exact line).
_PROVENANCE = re.compile(r"\boriginat(?:es|ed)\s+from\s+(?:the\s+)?(?:(?:story|dossier)\s+)?#([1-9]\d*)", re.I)
#: `#12/#13/#14`: the slash would otherwise read as part of a path.
_SLASHED = re.compile(r"(#\d+)/(?=#\d)")


def provenance(body):
    return {int(n) for n in _PROVENANCE.findall(body or "")}


def referenced(body, exclude, repo=None):
    """Issue numbers the body names: `#N`, and full issue/PR URLs of `repo` when it is known."""
    body = body or ""
    found = set()
    if repo:
        url = r"github\.com/%s/(?:issues|pull)/([1-9]\d*)" % re.escape(repo)
        found |= {int(n) for n in re.findall(url, body, re.I)}
    found |= {int(n) for n in _REF.findall(_SLASHED.sub(r"\1 ", _NOT_REFS.sub(" ", body)))}
    return sorted(found - set(exclude))


def _gap(kind, ref, item):
    # A judge gap with no ref shares ONE key: reviewer wording is not stable between runs, and a key built from it
    # would re-comment and re-file on every sweep.
    return {"key": "%s:%s" % (kind, ref if ref is not None else "unnamed"),
            "kind": kind, "ref": ref, "item": item}


def _deterministic_gaps(host, epic_n, body, exclude):
    gaps, refs = [], {}
    for ref in referenced(body, set(exclude) | {epic_n}, getattr(host, "repo", None)):
        info = host.read(ref)
        refs[ref] = info
        if info is None:
            gaps.append(_gap("unreadable", ref, "#%d is named in the epic but could not be read" % ref))
        elif (info.get("state") or "").lower() != "closed":
            parent = info.get("parent")
            if parent and parent != epic_n:
                where = "#%d" % parent if isinstance(parent, int) else parent
                gaps.append(_gap("moved", ref, "#%d is still open and now lives under %s" % (ref, where)))
            else:
                gaps.append(_gap("open", ref, "#%d is named in the epic and is still open" % ref))
    return gaps, refs


def _split(text):
    return {k for k in (text or "").split(",") if k}


def _last_marker(comments):
    """(keys of the most recent gap marker, every key a follow-up was EVER filed for). Only the latest keys count
    for silence; filed is the union over all markers, so a gap that leaves and returns is never filed twice."""
    keys, filed = set(), set()
    for body in comments:
        for m in _GAPS_RE.finditer(body or ""):
            keys, filed = _split(m.group(1)), filed | _split(m.group(2))
    return keys, filed


def _gap_comment(gaps, filed):
    lines = ["Not closing this epic yet; %d item(s) are unmet:" % len(gaps)]
    lines += ["- %s" % g["item"] for g in gaps]
    lines.append("It is re-checked on every sweep and closes once these are done.")
    keys = ",".join(sorted(g["key"] for g in gaps))
    return "\n".join(lines) + "\n\n<!-- %s keys=%s filed=%s -->" % (GAPS_MARKER, keys, ",".join(sorted(filed)))


def _met_comment(children, flag_only):
    lead = ("All sub-issues are closed and the done-when is met" if not flag_only else
            "All sub-issues are closed and the done-when looks met; epics.auto_close is `flag`, so it stays open")
    rows = ["- #%d (%s)" % (c["number"], c["reason"]) for c in children]
    return "%s:\n%s\n\n<!-- %s -->" % (lead, "\n".join(rows), MET_MARKER if flag_only else CLOSED_MARKER)


def sweep(host, config, apply=False):
    m = mode(config)
    out = {"mode": m, "closed": [], "would_close": [], "flagged": [], "skipped": {}, "followups": [], "errors": {},
           "gaps": {}, "would_file": []}
    if m == "off":
        return out
    wanted = epic_labels(config)
    for epic in host.list_epics():
        try:
            _one(host, epic, m, wanted, apply, out)
        except _Changed:
            out["skipped"][epic.get("number")] = "changed"
        except Exception as exc:                          # noqa: BLE001 - one epic's failure never stops the rest
            out["errors"][epic.get("number")] = "%s: %s" % (type(exc).__name__, exc)
    return out


def _inert(text):
    """Reviewer text goes into a comment: it must not forge a marker or notify anybody."""
    return " ".join(text.split()).replace("<!--", "<! --").replace("@", "@\u200b")


class _Changed(Exception):
    """The epic is no longer what was judged: write nothing more for it."""


def _states(kids):
    return {k["number"]: ((k.get("state") or "").lower(), k.get("state_reason")) for k in kids}


def _unchanged(host, n, body, kids, closed=False):
    """Re-read just before a write: a review takes minutes and people keep working. Any difference raises
    `_Changed`; a read error propagates. `closed`: after our own close, it must still be closed as completed."""
    now = host.read_epic(n)
    state, reason = str(now.get("state") or "").lower(), str(now.get("state_reason") or "").lower()
    ok = (state, reason) == ("closed", "completed") if closed else (state == "open" and reason != "reopened")
    ok = ok and (now.get("body") or "") == body and KEEP_OPEN_MARKER not in _names(now.get("labels"))
    ok = ok and not any(_KEEP_RE.search(c or "") for c in [body, *host.comments(n)])
    if ok:
        before, after = _states(kids), _states(host.sub_issues(n))
        ours = set(getattr(host, "filed_children", ()))        # follow-ups this run parented to the epic
        ok = set(after) <= set(before) | ours             # no child we do not know
        ok = ok and all(after.get(k) == v for k, v in before.items())
    if not ok:
        raise _Changed()


def _one(host, epic, m, wanted, apply, out):
    if True:
        n, body = epic["number"], epic.get("body") or ""
        if not (_names(epic.get("labels")) & wanted):
            return
        why = str(epic.get("stateReason") or epic.get("state_reason") or "")
        if why.lower() == "reopened":                 # a person reopened it: theirs from now on
            out["skipped"][n] = "reopened"
            return
        kids = host.sub_issues(n)
        if not kids:
            out["skipped"][n] = "no_children"
            return
        if any((k.get("state") or "").lower() != "closed" for k in kids):
            out["skipped"][n] = ("open_child_epic" if any(
                (k.get("state") or "").lower() != "closed" and (_names(k.get("labels")) & wanted)
                for k in kids) else "open_children")
            return
        comments = host.comments(n)
        if any(_KEEP_RE.search(c or "") for c in [body, *comments]) or KEEP_OPEN_MARKER in _names(epic.get("labels")):
            out["skipped"][n] = "keep_open"
            return
        # Only the loop's own account can have written a state marker; anyone can type one.
        comments = getattr(host, "own_comments", host.comments)(n)
        if any(CLOSED_MARKER in (c or "") for c in comments):
            out["skipped"][n] = "closed_before"
            return
        children = [{"number": k["number"], "title": k.get("title") or "",
                     "reason": k.get("state_reason") or "completed"} for k in kids]
        upstream = provenance(body)
        parent_of = getattr(host, "parent_of", None)
        parent = parent_of(n) if parent_of else None
        if isinstance(parent, int):
            upstream.add(parent)
        gaps, refs = _deterministic_gaps(host, n, body, upstream | {c["number"] for c in children})
        try:
            verdict = host.judge({"epic": n, "body": body, "children": children,
                                  "upstream": sorted(upstream),
                                  "references": {str(r): {"state": (i or {}).get("state"),
                                                         "title": (i or {}).get("title")}
                                                 for r, i in refs.items()}})
        except Exception:                                 # noqa: BLE001 - a judge failure is "no verdict"
            verdict = None
        judged = isinstance(verdict, dict) and isinstance(verdict.get("met"), bool)
        if not judged:
            # Nothing known: do nothing. A standing comment that had reviewer items is not rewritten without them.
            if not gaps or any(k.startswith("judge:") for k in _last_marker(comments)[0]):
                out["skipped"][n] = "no_judge"
                return
        else:
            unnamed, dropped = 0, 0
            for g in verdict.get("gaps") or []:
                item = _inert(str(g.get("item") or ""))
                ref = g.get("ref")
                if ref is not None and ref in upstream:
                    dropped += 1
                    continue
                if item and not any(ref is not None and ref == d["ref"] for d in gaps):
                    gap = _gap("judge", ref, item)
                    if ref is None:                   # keyed by position, not wording: wording changes per run
                        unnamed += 1
                        if unnamed > 1:
                            gap["key"] += "-%d" % unnamed
                    gaps.append(gap)
            if not verdict["met"] and not gaps and dropped:
                out["skipped"][n] = "upstream_only"
                return
            if not verdict["met"] and not gaps:
                gaps.append(_gap("judge", None, "the reviewer judged the done-when unmet without naming an item"))
        if gaps:
            seen, filed = _last_marker(comments)
            keys = {g["key"] for g in gaps}
            # No filing without a verdict, nor while any named issue is missing.
            may_file = m == "close" and judged and getattr(host, "can_file", True) and not any(g["kind"] == "unreadable" for g in gaps)
            owed = [g for g in gaps if may_file and g["kind"] != "moved" and g["key"] not in filed]
            out["gaps"][n] = [g["item"] for g in gaps]
            if keys == seen and not owed:
                return                                  # nothing changed since the last comment: silent
            if not apply:
                out["flagged"].append(n)
                out["would_file"] += [(n, g["key"]) for g in owed]
                return
            filed = set(filed)
            for g in owed:                                # follow-ups BEFORE the marker: a failure retries next sweep
                _unchanged(host, n, body, kids)
                try:
                    new = host.file_followup(n, g)
                except Exception as exc:                  # noqa: BLE001
                    out["errors"][n] = "follow-up not filed or not parented: %s" % exc
                    continue
                filed.add(g["key"])
                if new is not False:                      # False: it already existed
                    out["followups"].append((n, g["key"]))
            if keys != seen or filed != _last_marker(comments)[1]:
                _unchanged(host, n, body, kids)
                host.comment(n, _gap_comment(gaps, filed))
                host.record(n, "epic sweep flagged #%d: %s" % (n, "; ".join(sorted(keys))))
            out["flagged"].append(n)
            return
        if m == "close":
            out["would_close"].append(n)
            if apply:
                _unchanged(host, n, body, kids)
                host.close(n, "completed")                # close first: a failed comment must not re-post forever
                out["closed"].append(n)
                host.record(n, "epic sweep closed #%d" % n)
                _unchanged(host, n, body, kids, closed=True)
                host.comment(n, _met_comment(children, False))
        elif MET_MARKER not in "\n".join(comments):
            out["would_close"].append(n)
            if apply:
                _unchanged(host, n, body, kids)
                host.comment(n, _met_comment(children, True))
                host.record(n, "epic sweep flagged #%d as ready to close" % n)
                out["flagged"].append(n)


def summary(r):
    line = "epic sweep (%s): %d closed, %d flagged, %d skipped" % (
        r["mode"], len(r["closed"]), len(r["flagged"]), len(r["skipped"]))
    return line + (", %d failed" % len(r["errors"]) if r.get("errors") else "")


def _load(name):
    spec = importlib.util.spec_from_file_location(name, _HERE / (name + ".py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _report(r, applied):
    lines = [summary(r) if applied else "epic sweep (%s): DRY RUN, nothing written" % r["mode"]]
    for key, label in (("closed", "closed"), ("would_close", "would close"),
                       ("flagged", "flagged" if applied else "would flag")):
        if r[key] and not (applied and key == "would_close"):
            lines.append("%s: %s" % (label, " ".join("#%d" % n for n in r[key])))
    lines += ["  #%d gaps: %s" % (n, "; ".join(items)) for n, items in sorted(r["gaps"].items())]
    lines += ["%s follow-up: #%d %s" % ("filed" if applied else "would file", n, key)
              for n, key in (r["followups"] if applied else r["would_file"])]
    reasons = {}
    for n, why in r["skipped"].items():
        reasons.setdefault(why, []).append(n)
    lines += ["skipped (%s): %s" % (why, " ".join("#%d" % n for n in sorted(ns)))
              for why, ns in sorted(reasons.items())]
    lines += ["failed: #%s %s" % (n, why) for n, why in sorted(r["errors"].items())]
    return "\n".join(lines)


USAGE = """usage: epic_sweep.py sweep <sdlc_dir> [--apply] [--judge] [--verdict-file F]...
       epic_sweep.py brief <sdlc_dir> <epic number>

sweep  a DRY RUN unless --apply: reads, writes nothing. --judge lets a dry run start the configured reviewer
       (--apply always may). --verdict-file reads a reviewer's answer to `brief` (the subagent route).
brief  prints the reviewer brief for one candidate epic."""


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or "-h" in argv or "--help" in argv:
        print(USAGE)
        return 0 if argv else 2
    verb, rest, files, flags = argv[0], [], [], set()
    it = iter(argv[1:])
    for arg in it:
        if arg == "--verdict-file":
            files.append(next(it, None))
        elif arg in ("--apply", "--judge"):
            flags.add(arg)
        else:
            rest.append(arg)
    ok = (verb == "sweep" and len(rest) == 1) or (verb == "brief" and len(rest) == 2 and rest[1].isdigit())
    if not ok or None in files or any(a.startswith("-") for a in rest):
        print(USAGE, file=sys.stderr)
        return 2
    sdlc_dir, apply = rest[0], "--apply" in flags and verb == "sweep"
    try:
        eh = _load("epic_host")
        config = json.loads((pathlib.Path(sdlc_dir) / "config.json").read_text(encoding="utf-8"))
        verdicts = [pathlib.Path(f).read_text(encoding="utf-8") for f in files]
        source = eh.make_source(sdlc_dir, config)
        host = eh.GitHubHost(sdlc_dir, config, source, verdicts=verdicts, apply=apply,
                             spawn=verb == "sweep" and (apply or "--judge" in flags))
        if verb == "brief":
            packets = []
            host.judge = packets.append
            number = int(rest[1])
            only = [e for e in host.list_epics() if e["number"] == number]
            host.list_epics = lambda: only
            r = sweep(host, config)
            if not packets:
                why = r["errors"].get(number) or r["skipped"].get(number)
                print("no brief for #%d: %s" % (number, why or "not an open epic, or epics.auto_close is off"),
                      file=sys.stderr)
                return 1
            print(eh.brief_of(packets[0]))
            return 0
        if apply:
            with eh.lock(sdlc_dir) as held:
                if not held:
                    print("epic sweep: another sweep holds this checkout's lock (or locking is unsupported)",
                          file=sys.stderr)
                    return 1
                result = sweep(host, config, apply=True)
        else:
            result = sweep(host, config)
    except Exception as exc:                          # noqa: BLE001 - a failed read or setup writes nothing more
        print("epic sweep failed: %s" % exc, file=sys.stderr)
        return 1
    print(_report(result, apply))
    return 1 if result["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
