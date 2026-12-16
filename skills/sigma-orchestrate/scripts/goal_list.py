#!/usr/bin/env python3
"""Goal-list builder for `/sigma-orchestrate`: blockers come from `deps.py`'s own parser, never from a hand-written one,
and a plan whose goal file disagrees with that parse is refused. Tests: tests/test_orchestrate_goal_list.py.

Why: a hand-written parser dropped the blockers of 48 goals and three goals started too early (16 Dec 2026).

facts.json (the agent reads these through REST, one row per in-scope goal; this script makes no network call)
  {"goals": [{"n": 12, "title": "...", "body": "...", "comments": ["..."], "priority": "P1", "base": "main",
              "claims": ["src/x.py"], "open_prs": [], "held": null}],
   "refs": {"34": "open", "99": "closed"}}        # state of every #ref the texts mention that is not in "goals"
A ref counts as a blocker only when `deps.analyse` reads it as `edge` (body) or `comment-edge` (comment) and the
issue is open (a goal in the batch is open by being in it). `weak` and `mention` refs are the agent's judgment: it
writes the marker with `deps.py mark`, which makes them an edge here; until then they are not blockers and a goal
file that lists one fails `verify`. In-batch blockers go to `blockers`, others to `external_blockers`.

  goal_list.py build  <facts.json>                 -> goals.json on stdout
  goal_list.py verify <goals.json> <facts.json>    exit 1 and one line per difference when they disagree
  goal_list.py plan   <goals.json> <facts.json> [--md]   verify, then `waves.py plan`; a difference refuses the plan
"""
import argparse
import importlib.util
import json
import pathlib
import sys

_HERE = pathlib.Path(__file__).resolve().parent
_LOOP = _HERE.parent.parent / "sigma-loop" / "scripts"
KEEP = ("priority", "base", "claims", "open_prs", "held")


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


_DEPS = {}


def _deps():
    if "m" not in _DEPS:
        _DEPS["m"] = _load(_LOOP / "deps.py", "deps")
    return _DEPS["m"]


def derive(facts):
    """-> {n: {"blockers": [...], "external_blockers": [...]}} from the texts, via deps.analyse."""
    rows = facts.get("goals")
    if not isinstance(rows, list):
        raise ValueError("facts.json needs a `goals` list")
    members = {int(r["n"]) for r in rows}
    states = {int(k): v for k, v in (facts.get("refs") or {}).items()}
    out = {}
    for r in rows:
        n = int(r["n"])
        found = _deps().analyse(n, r.get("title", ""), r.get("body", ""), r.get("comments") or [])
        inb, ext = [], []
        for rec in found:
            if rec["read_as"] not in ("edge", "comment-edge") or rec.get("quoted"):
                continue
            ref = int(rec["ref"])
            if ref in members:
                inb.append(ref)
            elif states.get(ref) == "open":
                ext.append(ref)
            elif ref not in states:
                raise ValueError("goal #%d names #%d, whose state facts.json does not give: read it, do not guess" % (n, ref))
        out[n] = {"blockers": sorted(set(inb)), "external_blockers": sorted(set(ext))}
    return out


def build(facts):
    got = derive(facts)
    goals = []
    for r in facts["goals"]:
        n = int(r["n"])
        row = {"n": n, "title": r.get("title", "")}
        row.update({k: r[k] for k in KEEP if k in r})
        row.update(got[n])
        goals.append(row)
    return {"goals": goals}


def diff(doc, facts):
    """Human lines, one per disagreement between the goal file and the parse; [] when they agree."""
    want = derive(facts)
    have = {int(g["n"]): g for g in doc.get("goals", [])}
    lines = []
    for n in sorted(set(want) | set(have)):
        if n not in have:
            lines.append("#%d is in the facts but not in the goal file" % n)
        elif n not in want:
            lines.append("#%d is in the goal file but not in the facts" % n)
        else:
            for key in ("blockers", "external_blockers"):
                a, b = sorted({int(x) for x in have[n].get(key) or []}), want[n][key]
                if a != b:
                    lines.append("#%d %s: goal file %s, parsed %s" % (n, key, a, b))
    return lines


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build").add_argument("facts")
    for name in ("verify", "plan"):
        p = sub.add_parser(name)
        p.add_argument("goals")
        p.add_argument("facts")
        if name == "plan":
            p.add_argument("--md", action="store_true")
    a = ap.parse_args(argv)
    try:
        facts = json.load(open(a.facts))
        if a.cmd == "build":
            print(json.dumps(build(facts), indent=2))
            return 0
        doc = json.load(open(a.goals))
        lines = diff(doc, facts)
        if lines:
            print("goal_list.py: the goal file's blockers differ from the parsed ones; no plan:", file=sys.stderr)
            for ln in lines:
                print("  " + ln, file=sys.stderr)
            return 1
        if a.cmd == "plan":
            waves = _load(_HERE / "waves.py", "waves")
            p = waves.plan(doc)
            print(waves._md(p, doc) if a.md else json.dumps(p, indent=2))
    except (OSError, ValueError, KeyError, TypeError) as e:
        print("goal_list.py: %s" % e, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
