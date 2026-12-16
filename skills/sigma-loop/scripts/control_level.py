#!/usr/bin/env python3
"""One shared control level for the goal-running skills: sigma-goal, sigma-chain, sigma-loop, sigma-orchestrate.

NOT the rulebook's trust ladder (`autonomy.py`, `rulebook.autonomy`): that derives how far a RULE may answer a
question. This is how much a PERSON approves while goals run. Page: docs/control-levels.md.

Levels (config `autonomy.level`, `autonomy.skills.<skill>.level`, run flag `--autonomy <level>`):
  step         a person says yes before each goal launches (and before each phase gate of sigma-goal), and before each merge
  checkpoint   one go-ahead per batch or wave (sigma-goal: at the plan), and merges still approved by a person
  unattended   no yes needed; the project owner has reviewed the goals

Precedence: run flag, then `autonomy.skills.<skill>.level`, then `autonomy.level`, then TODAY (level None): the
skill's own behaviour, unchanged. With no `autonomy` block and no flag every `gate` answer is `today`.

What a level never does: it never relaxes a project merge rule (`work.auto_merge`, `work.require_review`, branch
protection: `unattended` means no EXTRA yes, not "merge anyway"), never decides an `ALWAYS_ASK` kind (a cap, a paid
step, an owner gate), and never touches the person's review of each generated test (a project rule, not a setting).

The decision is code, the skill's prose calls it:
  control_level.py resolve <sdlc_dir> <skill> [--autonomy L] [--yes] [--land] [--defaults] [--no-merge] [--dry-run]
  control_level.py gate    <sdlc_dir> <skill> <launch|gate|decision|merge> [same flags] [--approved] [--name N] [--kind K]
  control_level.py report  <sdlc_dir>             # what /sigma-doctor prints
`gate` prints `ask|proceed|stop|today <reason>` and exits 0; a bad flag or unknown skill exits 2 with one line.
Standard library only. Reads config; writes nothing.
"""
import argparse
import json
import os
import pathlib
import sys

LEVELS = ("step", "checkpoint", "unattended")
SKILLS = ("sigma-goal", "sigma-chain", "sigma-loop", "sigma-orchestrate")
POINTS = ("launch", "gate", "decision", "merge")
#: Decisions no level makes for the person (sigma-chain's own rule: the cap, a paid step, an owner gate).
ALWAYS_ASK = frozenset({"cap", "irreversible", "owner_gate", "paid"})
#: sigma-goal's gate names; at `checkpoint` only the first one asks.
FIRST_GATE = "plan"

#: What each skill does with no level set. Documented in docs/control-levels.md; a test pins this table.
TODAY = {
    "sigma-goal": {"launch": "proceed", "gate": "ask", "decision": "ask", "merge": "project"},
    "sigma-chain": {"launch": "ask-batch", "gate": "n/a", "decision": "ask", "merge": "project"},
    "sigma-loop": {"launch": "proceed", "gate": "n/a", "decision": "proceed", "merge": "project"},
    "sigma-orchestrate": {"launch": "ask-batch", "gate": "n/a", "decision": "proceed", "merge": "orchestrator"},
}

#: Existing flags, mapped onto the shared words. `level` flags are run flags and win over config.
LEGACY_FLAGS = {
    "sigma-orchestrate": {"yes": "unattended"},      # --yes: no go-ahead question
    "sigma-goal": {"land": "unattended"},            # --land: no gate pauses, ends merged/parked/failed
    "sigma-chain": {"defaults": "unattended"},       # --defaults: take each recommended option (ALWAYS_ASK stay asked)
    "sigma-loop": {},
}


class ControlError(ValueError):
    pass


def _skill(skill):
    if skill not in SKILLS:
        raise ControlError("unknown skill %r (one of %s)" % (skill, ", ".join(SKILLS)))
    return skill


def parse_level(value):
    """A level name or None; anything else is None (a bad config value reads as unset)."""
    if isinstance(value, str) and value.strip().lower() in LEVELS:
        return value.strip().lower()
    return None


def load_config(sdlc_dir, blocks=("autonomy",)):
    """config.json merged with config.local.json for the named blocks only (a local override; `autonomy` by default,
    the orchestrator asks for `orchestrate` too). A missing or unreadable file reads as {}; never raises, never writes."""
    out = {}
    for name in ("config.json", "config.local.json"):
        try:
            doc = json.loads((pathlib.Path(sdlc_dir) / name).read_text())
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        if name == "config.json":
            out = doc
        else:
            for key in blocks:
                if isinstance(doc.get(key), dict):
                    out[key] = _merge(out.get(key) if isinstance(out.get(key), dict) else {}, doc[key])
    return out


def _merge(base, over):
    merged = dict(base)
    for k, v in over.items():
        merged[k] = _merge(merged[k], v) if isinstance(v, dict) and isinstance(merged.get(k), dict) else v
    return merged


def extras(config, skill):
    """The skill's own settings under `autonomy.skills.<skill>`, minus `level` (the shared word)."""
    _skill(skill)
    try:
        block = config["autonomy"]["skills"][skill]
        return {k: v for k, v in block.items() if k != "level"} if isinstance(block, dict) else {}
    except (KeyError, TypeError):
        return {}


class Resolved:
    def __init__(self, level, source, notes=()):
        self.level, self.source, self.notes = level, source, list(notes)

    def __repr__(self):
        return "Resolved(%r, %r)" % (self.level, self.source)


def resolve(config, skill, flag=None, flags=()):
    """-> Resolved(level, source). `flag` is `--autonomy <level>` (invalid raises ControlError: a person typed it);
    `flags` are the skill's legacy flags present on this run (`yes`, `land`, `defaults`). Config values that are not
    a level read as unset, with a note."""
    _skill(skill)
    notes = []
    if flag is not None:
        lvl = parse_level(flag)
        if lvl is None:
            raise ControlError("--autonomy %r is not a level (one of %s)" % (flag, ", ".join(LEVELS)))
        return Resolved(lvl, "run flag --autonomy", notes)
    for name in flags:
        lvl = LEGACY_FLAGS[skill].get(name)
        if lvl:
            return Resolved(lvl, "run flag --%s" % name, notes)
    cfg = config.get("autonomy") if isinstance(config, dict) else None
    cfg = cfg if isinstance(cfg, dict) else {}
    per = cfg.get("skills")
    per = per.get(skill) if isinstance(per, dict) else None
    if isinstance(per, dict) and "level" in per:
        lvl = parse_level(per["level"])
        if lvl:
            return Resolved(lvl, "autonomy.skills.%s.level" % skill, notes)
        notes.append("autonomy.skills.%s.level %r is not a level: ignored" % (skill, per["level"]))
    if "level" in cfg:
        lvl = parse_level(cfg["level"])
        if lvl:
            return Resolved(lvl, "autonomy.level", notes)
        notes.append("autonomy.level %r is not a level: ignored" % (cfg["level"],))
    return Resolved(None, "today", notes)


class Decision:
    def __init__(self, action, reason, resolved):
        self.action, self.reason, self.resolved = action, reason, resolved

    def line(self):
        return "%s %s" % (self.action, self.reason)

    def __repr__(self):
        return "Decision(%r, %r)" % (self.action, self.reason)


def gate(config, skill, point, flag=None, flags=(), approved=False, name=None, kind=None):
    """Does `skill` ask a person at `point` right now?  -> Decision(action in ask|proceed|stop|today).

    point `launch`: before a goal starts. step asks for each goal; checkpoint asks once per batch or wave
        (`approved` = that go-ahead was given); unattended proceeds. `dry-run` always stops here.
    point `gate`: a phase gate inside one goal (sigma-goal). step asks at every gate; checkpoint only at `plan`;
        unattended never.
    point `decision`: a question put to the person (sigma-chain's up-front sheet). step and checkpoint ask;
        unattended takes the recommended option, except an ALWAYS_ASK `kind`, which is asked at every level.
    point `merge`: before a pull request merges. step and checkpoint ask a person; unattended asks no one, and the
        project's own merge rules still decide whether the merge may happen. `no-merge` always leaves it to a person.
    With no level resolved the answer is `today`: the skill does what it did before this setting existed."""
    _skill(skill)
    if point not in POINTS:
        raise ControlError("unknown point %r (one of %s)" % (point, ", ".join(POINTS)))
    flags = set(flags)
    res = resolve(config, skill, flag, flags)
    if point == "launch" and "dry-run" in flags:
        return Decision("stop", "--dry-run: nothing is launched", res)
    if point == "merge" and "no-merge" in flags:
        return Decision("ask", "--no-merge: merges stay with a person", res)
    if point == "decision" and kind in ALWAYS_ASK:
        return Decision("ask", "%s is never decided for the person at any level" % kind, res)
    lvl = res.level
    if lvl is None:
        return Decision("today", "no autonomy level set: %s keeps its own behaviour" % skill, res)
    if point == "launch":
        if lvl == "step":
            return Decision("ask", "step: a person says yes before each goal launches", res)
        if lvl == "checkpoint":
            if approved:
                return Decision("proceed", "checkpoint: the batch go-ahead was given", res)
            return Decision("ask", "checkpoint: one go-ahead per batch or wave", res)
        return Decision("proceed", "unattended: no yes needed", res)
    if point == "gate":
        if lvl == "step":
            return Decision("ask", "step: a person approves each gate", res)
        if lvl == "checkpoint":
            if name == FIRST_GATE and not approved:
                return Decision("ask", "checkpoint: one go-ahead, at the plan", res)
            return Decision("proceed", "checkpoint: the go-ahead covers the rest", res)
        return Decision("proceed", "unattended: no gate pauses", res)
    if point == "decision":
        if lvl == "unattended":
            return Decision("proceed", "unattended: recommended option taken", res)
        return Decision("ask", "%s: decisions go to a person" % lvl, res)
    if lvl in ("step", "checkpoint"):
        return Decision("ask", "%s: a person approves each merge" % lvl, res)
    return Decision("proceed", "unattended: no extra yes; the project's merge rules still decide", res)


def describe(config, skill, flag=None, flags=()):
    """The `/sigma-doctor` row for one skill: the level, where it came from, and what it allows."""
    res = resolve(config, skill, flag, flags)
    if res.level is None:
        return "%s: today's behaviour (no autonomy level set)" % skill
    allows = {"step": "asks before each goal and each merge",
              "checkpoint": "asks once per batch or wave; merges still approved by a person",
              "unattended": "asks nothing extra; project merge rules still bind"}[res.level]
    return "%s: %s (from %s): %s" % (skill, res.level, res.source, allows)


def report(config):
    lines = [describe(config, s) for s in SKILLS]
    for s in SKILLS:
        for note in resolve(config, s).notes:
            lines.append("note: " + note)
    return list(dict.fromkeys(lines))


def _flags(args):
    return [f for f in ("yes", "land", "defaults", "no-merge", "dry-run") if getattr(args, f.replace("-", "_"))]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("resolve", "gate"):
        p = sub.add_parser(name)
        p.add_argument("sdlc")
        p.add_argument("skill")
        if name == "gate":
            p.add_argument("point")
            p.add_argument("--approved", action="store_true")
            p.add_argument("--name")
            p.add_argument("--kind")
        p.add_argument("--autonomy")
        for f in ("yes", "land", "defaults", "no-merge", "dry-run"):
            p.add_argument("--" + f, action="store_true")
    rp = sub.add_parser("report")
    rp.add_argument("sdlc")
    a = ap.parse_args(argv)
    try:
        cfg = load_config(a.sdlc)
        if a.cmd == "report":
            print("\n".join(report(cfg)))
        elif a.cmd == "resolve":
            r = resolve(cfg, a.skill, a.autonomy, _flags(a))
            print(json.dumps({"level": r.level, "source": r.source, "notes": r.notes}))
        else:
            d = gate(cfg, a.skill, a.point, a.autonomy, _flags(a), a.approved, a.name, a.kind)
            print(d.line())
    except ControlError as e:
        print("control_level.py: %s" % e, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
