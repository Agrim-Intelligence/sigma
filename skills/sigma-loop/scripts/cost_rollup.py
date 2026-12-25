"""Cost per merged goal per host (#619): journal rows in, report lines out. No I/O.

The accounting rules behind `phase_report.py cost --all`, which reads the files and prints the
lines. A price is only ever added from an integer `cost_cents`; an attempt without one is counted as
unpriced and is in no dollar total. Nothing here guesses a price, a host or a model.

An attempt is: the rows sharing one `attempt_id`; or one `spend` row without an id (`loop.py spend`,
or a markerless `phase_report.py end`); or a `phase` start that no end closed. A markerless `end`
writes an id-less `phase` + `spend` pair, so an id-less end adds nothing when an id-less row of the
same phase has its exact token counts.

Ceiling: one linear pass plus sorts, with every retained row held in memory."""
import json
import re

_CENTS = re.compile(r"[0-9]{1,12}")


def _text(value):
    """A field used as a key, sorted or matched; anything but a string reads as absent."""
    return value if isinstance(value, str) else ""


def _price(value):
    return int(value) if _CENTS.fullmatch(_text(value)) else None


def _partly_priced(row):
    turns = _text(row.get("unpriced_turns"))
    return bool(re.fullmatch(r"[0-9]+", turns) and re.search(r"[1-9]", turns))


def _names(row):
    return {name.strip() for name in _text(row.get("model")).split(",") if name.strip()}


def _host(models):
    if models and all(name.startswith("claude-") for name in models):
        return "claude"
    if models and all(name.startswith(("gpt-", "codex-")) for name in models):
        return "codex"
    return "unknown"


def _label(models):
    return ",".join(sorted(models)) or "unrecorded"


def _attempt(goal, cents=None, models=()):
    return {"goal": goal, "cents": cents, "models": set(models)}


def _distinct(rows):
    """Exact copies of a row (the same event in both journal directories) count once."""
    return list({json.dumps(row, sort_keys=True): row for row in rows}.values())


def _merged_goals(rows, stem, since, parse_ts):
    merged = set()
    for row in rows:
        subject = _text(row.get("subject"))
        if row.get("kind") != "merge_observed" or row.get("subject_kind") != "goal" or not subject:
            continue
        if since is not None:
            at = parse_ts(_text(row.get("ts")))
            if at is None or at < since:
                continue
        merged.add(stem(subject))
    return merged


def _spend_rows(rows, stem):
    """(goal, phase, row) for every `phase` and `spend` row, oldest first; a start sorts before an
    end of the same second."""
    out = [(stem(row["goal"]), _text(row.get("phase")), row) for row in rows
           if row.get("kind") in ("phase", "spend") and _text(row.get("goal"))]
    out.sort(key=lambda item: (_text(item[2].get("ts")), item[2].get("state") == "end"))
    return out


def _is_end(row):
    return row["kind"] == "phase" and row.get("state") == "end"


def _identified(items):
    """One attempt per `(goal, attempt_id)`, priced once, and not at all when partly priced."""
    groups = {}
    for goal, _, row in items:
        attempt_id = _text(row.get("attempt_id"))
        if attempt_id and (row["kind"] == "spend" or _is_end(row)):
            groups.setdefault((goal, attempt_id), []).append(row)
    for (goal, _), group in groups.items():
        prices = [_price(row.get("cost_cents")) for row in group if row["kind"] == "spend"]
        cents = next((price for price in prices if price is not None), None)
        if any(_is_end(row) and _partly_priced(row) for row in group):
            cents = None
        yield _attempt(goal, cents, set().union(*map(_names, group)))


def _unidentified(items):
    """Rows without an `attempt_id`: every `spend` is an attempt; an end absorbs one with its own
    token counts, so a markerless measured pair counts once and nothing else is dropped."""
    bare = [item for item in items if not _text(item[2].get("attempt_id"))]
    attempts, unclaimed = [], {}
    for goal, phase, row in bare:
        if row["kind"] != "spend":
            continue
        attempt = _attempt(goal, _price(row.get("cost_cents")), _names(row))
        attempts.append(attempt)
        tokens = (_text(row.get("tokens_in")), _text(row.get("tokens_out")))
        if all(tokens):
            unclaimed.setdefault((goal, phase) + tokens, []).append(attempt)
    for goal, phase, row in bare:
        if not _is_end(row):
            continue
        key = (goal, phase, _text(row.get("tokens_in")), _text(row.get("tokens_out")))
        if unclaimed.get(key) and not _partly_priced(row):
            unclaimed[key].pop()["models"] |= _names(row)
        else:
            attempts.append(_attempt(goal, None, _names(row)))
    return attempts


def _unfinished(items):
    """One unpriced attempt for each `phase` start that no later end closed (killed or crashed)."""
    open_starts, ended = {}, set()
    for goal, phase, row in items:
        if row["kind"] != "phase":
            continue
        key = (goal, phase)
        if row.get("state") == "start":
            open_starts[key] = open_starts.get(key, 0) + 1
        elif _is_end(row):
            attempt_id = _text(row.get("attempt_id"))
            if attempt_id and (goal, attempt_id) in ended:
                continue
            ended.add((goal, attempt_id))
            if open_starts.get(key):
                open_starts[key] -= 1
    return [_attempt(goal) for (goal, _), count in open_starts.items() for _ in range(count)]


def _complete(attempts):
    return bool(attempts) and all(a["cents"] is not None for a in attempts)


def _subtotal(attempts):
    priced = [a["cents"] for a in attempts if a["cents"] is not None]
    return sum(priced) if priced else None


def _sections(by_goal, key, empty):
    """One entry per host or model: the goals with attempts on it, each adding only its own spend."""
    out = {}
    for attempts in by_goal.values():
        mine = {}
        for attempt in attempts:
            mine.setdefault(key(attempt["models"]), []).append(attempt)
        for name, own in (mine or {empty: []}).items():
            entry = out.setdefault(name, {"attempts": [], "goals": 0, "complete": []})
            entry["attempts"] += own
            entry["goals"] += 1
            if _complete(attempts):
                entry["complete"].append(_subtotal(own))
    return out


def aggregate(rows, stem, since=None, parse_ts=None):
    """The figures for every merged goal (with `since`, merged at or after that epoch)."""
    rows = _distinct(rows)
    by_goal = {goal: [] for goal in _merged_goals(rows, stem, since, parse_ts)}
    items = _spend_rows(rows, stem)
    for attempt in [*_identified(items), *_unidentified(items), *_unfinished(items)]:
        if attempt["goal"] in by_goal:
            by_goal[attempt["goal"]].append(attempt)
    every = [a for attempts in by_goal.values() for a in attempts]
    hosts = {goal: {_host(a["models"]) for a in attempts} or {"unknown"}
             for goal, attempts in by_goal.items()}
    return {
        "goals": {goal: {"cents": _subtotal(attempts), "hosts": hosts[goal],
                         "unpriced": sum(a["cents"] is None for a in attempts)}
                  for goal, attempts in by_goal.items()},
        "hosts": _sections(by_goal, _host, "unknown"),
        "models": _sections(by_goal, _label, "unrecorded"),
        "total": _subtotal(every),
        "unpriced": sum(a["cents"] is None for a in every),
        "mixed": sum({"claude", "codex"} <= found for found in hosts.values()),
    }


def _money(cents):
    return "unavailable" if cents is None else f"${cents // 100}.{cents % 100:02d}"


def _goal_order(goal):
    return (0, len(goal), goal) if goal.isdigit() else (1, 0, goal)


def _goal_line(goal, figures):
    cost = _money(figures["cents"])
    if figures["cents"] is None:
        cost += f" ({figures['unpriced']} unpriced attempts)"
    elif figures["unpriced"]:
        cost += f" (incomplete: {figures['unpriced']} unpriced attempts)"
    return f"  {goal}: {cost} | hosts: {', '.join(sorted(figures['hosts']))}"


def _section_line(name, entry):
    complete = entry["complete"]
    # Integer half-up: money never passes through a float.
    average = (2 * sum(complete) + len(complete)) // (2 * len(complete)) if complete else None
    return (f"  {name}: priced {_money(_subtotal(entry['attempts']))} | merged goals {entry['goals']}"
            f" | complete {len(complete)} | average per complete goal {_money(average)}")


def lines(report, by, retention_days, window, unreadable, journal_on):
    """The printed report. `by` is None (per goal and per host), `goal`, `host` or `model`."""
    out = ["cost rollup: journal on this machine"]
    if not journal_on:
        out.append("journal: off (journal.enabled is not true); nothing read")
    out.append(f"journal retention: {retention_days} days, approximate (whole files are dropped by "
               "age); these are not lifetime totals")
    orchestrator = "orchestrator spend: unavailable (no orchestrator spend meter exists)"
    if not journal_on:
        return out + [orchestrator]
    if window is not None:
        beyond = (f" (exceeds the {retention_days}-day retention)"
                  if window > retention_days else "")
        out.append(f"window: merged in the last {window} days{beyond}")
    if unreadable:
        out.append(f"warning: {unreadable} journal file(s) unreadable; totals are incomplete")
    out.append(f"merged goals: {len(report['goals'])}")
    if by in (None, "goal"):
        out.append("per goal:")
        out += [_goal_line(goal, report["goals"][goal])
                for goal in sorted(report["goals"], key=_goal_order)]
    for name, key in (("host", "hosts"), ("model", "models")):
        if by == name or (by is None and name == "host"):
            out.append(f"per {name}:")
            out += [_section_line(label, report[key][label]) for label in sorted(report[key])]
    return out + [
        f"priced total: {_money(report['total'])}",
        f"mixed-host goals: {report['mixed']}",
        f"unpriced attempts: {report['unpriced']} (in no dollar total)",
        orchestrator,
        "host: inferred from the model family; Cursor is never named; unrecognised ids read unknown",
        ("complete: means complete among retained journal rows; pruning drops whole files, "
         "so early attempts can be missing"),
        "host-reported: a `loop.py spend` that restates a measured attempt is counted twice",
        "average: complete goals only; an incomplete subtotal leaves out its unpriced attempts",
    ]
