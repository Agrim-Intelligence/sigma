"""#2274: the epic sweep. Finds open epics whose sub-issues are all closed, checks the done-when, closes or flags.

GitHub never closes a parent when its last sub-issue closes, and epics are never `sdlc:goal`, so no phase touches
them. All sub-issues closed is necessary, not sufficient: the body can name work (scope, Tracks, goals) that was
never filed under the epic, was re-parented to another epic, or closed `not_planned`. Per the product-lead ruling on
#2274, an epic whose leftover work moved to another epic stays open until that work closes.

Config `epics.auto_close`: `off` | `flag` (comment only, never close; the default) | `close`. An unknown value reads
as `off`. `epics.labels` lists extra epic labels beside `epic`.

Candidates: open, epic-labelled, at least one sub-issue, every sub-issue closed. Skipped, with a reason:
`no_children`, `open_children`, `open_child_epic` (a child that is itself an open epic), `keep_open` (the comment
marker `sigma:keep-open`, mirroring `sigma:keep-parked`, or a label of that name).

Checks, in order: (1) every `#N` the body names that is not a sub-issue is read; one that is still open, or cannot be
read, is a gap (`moved` when it is parented to another issue: already tracked, so no follow-up is filed; `open` or
`unreadable` otherwise). (2) the done-when judge (an independent reviewer, injected as `host.judge`) is given the
epic body, each child and how it closed, and the state of each referenced issue, and returns `{met, gaps}`.
A judge that is absent or returns nothing means the done-when was NOT checked: nothing is closed or flagged for it.
(3) any gap means the epic stays open.

Writes (only with `apply`): `close` mode closes a met epic as `completed` with a comment naming the children, and for
each gap with no tracked home files one follow-up parented to the epic. `flag` mode posts the comment only. A gap
comment carries `sigma:epic-gaps keys=...`; a later sweep with the same keys posts nothing, a changed set posts once
more, and a follow-up is filed only for a key no earlier marker listed. Each close or flag is recorded through
`host.record` (the ledger, in the real host). The host does every read and write, so tests use fixtures only.

    python3 epic_sweep.py sweep <sdlc_dir> [--apply]    # real host; the judge is not wired here, see `main`
"""
import hashlib
import json
import pathlib
import re
import sys

MODES = ("off", "flag", "close")
DEFAULT_MODE = "flag"
KEEP_OPEN_MARKER = "sigma:keep-open"
GAPS_MARKER = "sigma:epic-gaps"
MET_MARKER = "sigma:epic-met"
EPIC_LABEL = "epic"

_REF = re.compile(r"(?<![\w/&])#(\d+)\b")
_KEEP_RE = re.compile(r"<!--\s*%s\s*-->" % re.escape(KEEP_OPEN_MARKER))
_GAPS_RE = re.compile(r"<!--\s*%s keys=([^ >]*)(?: filed=([^ >]*))?\s*-->" % re.escape(GAPS_MARKER))


def _block(config):
    b = (config or {}).get("epics")
    return b if isinstance(b, dict) else {}


def mode(config):
    v = _block(config).get("auto_close", DEFAULT_MODE)
    return v if v in MODES else "off"


def epic_labels(config):
    extra = _block(config).get("labels")
    return {EPIC_LABEL, *[x for x in (extra if isinstance(extra, list) else []) if isinstance(x, str)]}


def _names(labels):
    return {(l.get("name") if isinstance(l, dict) else l) for l in (labels or [])}


def referenced(body, exclude):
    return sorted({int(n) for n in _REF.findall(body or "")} - set(exclude))


def _gap(kind, ref, item):
    # A judge gap with no ref shares ONE key: reviewer wording is not stable between runs, and a key built from it
    # would re-comment and re-file on every sweep.
    return {"key": "%s:%s" % (kind, ref if ref is not None else "unnamed"),
            "kind": kind, "ref": ref, "item": item}


def _deterministic_gaps(host, epic_n, body, child_numbers):
    gaps, refs = [], {}
    for ref in referenced(body, set(child_numbers) | {epic_n}):
        info = host.read(ref)
        refs[ref] = info
        if info is None:
            gaps.append(_gap("unreadable", ref, "#%d is named in the epic but could not be read" % ref))
        elif (info.get("state") or "").lower() != "closed":
            parent = info.get("parent")
            if parent and parent != epic_n:
                gaps.append(_gap("moved", ref, "#%d is still open and now lives under #%d" % (ref, parent)))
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
    return "%s:\n%s" % (lead, "\n".join(rows)) + ("\n\n<!-- %s -->" % MET_MARKER if flag_only else "")


def sweep(host, config, apply=False):
    m = mode(config)
    out = {"mode": m, "closed": [], "would_close": [], "flagged": [], "skipped": {}, "followups": [], "errors": {}}
    if m == "off":
        return out
    wanted = epic_labels(config)
    for epic in host.list_epics():
        try:
            _one(host, epic, m, wanted, apply, out)
        except Exception as exc:                          # noqa: BLE001 - one epic's failure never stops the rest
            out["errors"][epic.get("number")] = "%s: %s" % (type(exc).__name__, exc)
    return out


def _one(host, epic, m, wanted, apply, out):
    if True:
        n, body = epic["number"], epic.get("body") or ""
        if not (_names(epic.get("labels")) & wanted):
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
        if any(_KEEP_RE.search(c or "") for c in comments) or KEEP_OPEN_MARKER in _names(epic.get("labels")):
            out["skipped"][n] = "keep_open"
            return
        children = [{"number": k["number"], "reason": k.get("state_reason") or "completed"} for k in kids]
        gaps, refs = _deterministic_gaps(host, n, body, [c["number"] for c in children])
        try:
            verdict = host.judge({"epic": n, "body": body, "children": children,
                                  "references": {r: (i or {}).get("state") for r, i in refs.items()}})
        except Exception:                                 # noqa: BLE001 - a judge failure is "no verdict"
            verdict = None
        if not isinstance(verdict, dict) or not isinstance(verdict.get("met"), bool):
            if not gaps:                              # done-when unchecked and nothing else known: do nothing
                out["skipped"][n] = "no_judge"
                return
        else:
            for g in verdict.get("gaps") or []:
                item = str(g.get("item") or "").strip()
                if item and not any(g.get("ref") is not None and g.get("ref") == d["ref"] for d in gaps):
                    gaps.append(_gap("judge", g.get("ref"), item))
            if not verdict["met"] and not gaps:
                gaps.append(_gap("judge", None, "the reviewer judged the done-when unmet without naming an item"))
        if gaps:
            seen, filed = _last_marker(comments)
            keys = {g["key"] for g in gaps}
            owed = [g for g in gaps if m == "close" and g["kind"] not in ("moved", "unreadable")
                    and g["key"] not in filed]
            if keys == seen and not owed:
                return                                  # nothing changed since the last comment: silent
            if not apply:
                out["flagged"].append(n)
                return
            filed = set(filed)
            for g in owed:                                # follow-ups BEFORE the marker: a failure retries next sweep
                try:
                    host.file_followup(n, g)
                except Exception:                         # noqa: BLE001
                    continue
                filed.add(g["key"])
                out["followups"].append((n, g["key"]))
            if keys != seen or filed != _last_marker(comments)[1]:
                host.comment(n, _gap_comment(gaps, filed))
                host.record(n, "epic sweep flagged #%d: %s" % (n, "; ".join(sorted(keys))))
            out["flagged"].append(n)
            return
        if m == "close":
            out["would_close"].append(n)
            if apply:
                host.close(n, "completed")                # close first: a failed comment must not re-post forever
                host.comment(n, _met_comment(children, False))
                host.record(n, "epic sweep closed #%d" % n)
                out["closed"].append(n)
        elif MET_MARKER not in "\n".join(comments):
            out["would_close"].append(n)
            if apply:
                host.comment(n, _met_comment(children, True))
                host.record(n, "epic sweep flagged #%d as ready to close" % n)
                out["flagged"].append(n)


def summary(r):
    return "epic sweep (%s): %d closed, %d flagged, %d skipped" % (
        r["mode"], len(r["closed"]), len(r["flagged"]), len(r["skipped"]))


def main(argv):
    sys.stderr.write("epic_sweep.py: the real GitHub host is not wired in this release; call sweep() with a host\n")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
