"""Cost and cycle counters per merged goal (#619, #2520): journal and action-log rows in, report
lines out. No I/O.

The accounting rules behind `phase_report.py cost --all`, which reads the files and prints the
lines.

Cost. A price is only ever added from an integer `cost_cents`; an attempt without one is counted as
unpriced and is in no dollar total. Nothing here guesses a price, a host or a model.

An attempt is: the rows sharing one `attempt_id`; or one `spend` row without an id (`loop.py spend`,
or a markerless `phase_report.py end`); or a `phase` start that no end closed. A markerless `end`
writes an id-less `phase` + `spend` pair, so an id-less end adds nothing when an id-less row of the
same phase has its exact token counts.

A goal is merged when this machine holds a `merge_observed` row for it, a `merged` action-log row,
or a last `recorded` result of done that follows a pull request sign with no park or failure in
between. Any other goal with a sign or a done is listed as merge state unknown, never counted.

Counters, per merged goal, from both stores. One event written to both counts once: the larger
store wins, and a `verdict` phase=review row and a post_review gate row of the same class with no
real verify run between them are one round (without verify rows a pair can merge and undercount).
`unblock` and `pass` post_review rows count as approving, so an unblock is a review round. A zero is
printed only when the action log starts at the goal's claim; otherwise the figure is `at least N`
or unavailable with its reason. Parks include dependency blocks (`loop.py`'s `mark_blocked` records
result=parked). First verify reads the first `verify_run` row that has `ok`, which is the exit
code: an UNVERIFIED first run reads pass and a PASSED-WITH-KNOWN-FLAKES one reads fail.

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


_SIGN_GATES = ("post_review", "merge")
#: `gate=merge` rows that are written without any pull request (`work.py` seal-retire and
#: quality-waive).
_NOT_A_SIGN = ("sealed acceptance retired:", "quality ratchet waiver recorded:")
_ESCALATED = "escalated: "
_NOCOVER = "action log does not cover this goal from its claim"
BAD_LOG = "action log not readable"


def _result(row):
    return _text(row.get("result"))


def _is_sign(row):
    kind = row.get("kind")
    if kind == "merge_armed" or (kind == "recorded" and _result(row) == "review"):
        return True
    if kind != "gate" or row.get("gate") not in _SIGN_GATES:
        return False
    return not (row.get("gate") == "merge" and _text(row.get("why")).startswith(_NOT_A_SIGN))


def _log_merge(log):
    """(stamps, fallback stamps, unknown reason) for one goal's action log. Merged when either
    list is non-empty; the fallback is the done row's stamp, used only when nothing observed one."""
    stamps = [_text(r.get("ts")) for r in log if r.get("kind") == "merged"]
    recorded = [i for i, r in enumerate(log) if r.get("kind") == "recorded"]
    signs = [i for i, r in enumerate(log) if _is_sign(r)]
    last = _result(log[recorded[-1]]) if recorded else ""
    before = [i for i in signs if recorded and i < recorded[-1]]
    stopped = bool(before) and any(_result(log[i]) in ("parked", "failed")
                                   for i in recorded if i > before[-1])
    if last == "done" and before and not stopped:
        return stamps, [_text(log[recorded[-1]].get("ts"))], None
    if stamps:
        return stamps, [], None
    if not signs and not any(_result(log[i]) == "done" for i in recorded):
        return [], [], None
    if last == "done":
        reason = ("parked or failed between the pull request and done" if before
                  else "done with no pull request sign")
    elif last == "review":
        reason = "awaiting merge"
    elif recorded:
        reason = f"last recorded {last}"
    else:
        reason = "pull request sign, no recorded result"
    return [], [], reason


def _merge_state(rows, stem, logs, bad, since, parse_ts):
    """(merged goals in the window, merged goals at any time, {goal: why its state is unknown})."""
    observed, journal_pr = {}, set()
    for row in rows:
        kind = row.get("kind")
        subject = _text(row.get("subject"))
        if kind == "merge_observed" and row.get("subject_kind") == "goal" and subject:
            observed.setdefault(stem(subject), []).append(_text(row.get("ts")))
        elif kind == "gate" and row.get("gate") in _SIGN_GATES and _text(row.get("goal")):
            journal_pr.add(stem(row["goal"]))
    merged, unknown = {goal: (stamps, []) for goal, stamps in observed.items()}, {}
    for goal, log in logs.items():
        stamps, fallback, reason = _log_merge(log)
        if stamps or fallback:
            own = merged.setdefault(goal, ([], []))
            merged[goal] = (own[0] + stamps, own[1] + fallback)
        elif reason:
            unknown[goal] = reason
    for goal in journal_pr:
        if goal not in unknown:
            unknown[goal] = ("journal shows a pull request, "
                             + ("the action log here shows none" if goal in logs
                                else "no action log here"))
    unknown.update({goal: BAD_LOG for goal in bad})
    unknown = {goal: why for goal, why in unknown.items() if goal not in merged}

    def recent(stamps):
        return any(at is not None and at >= since for at in map(parse_ts, stamps)) \
            if since is not None else True

    windowed = {goal for goal, (stamps, fallback) in merged.items() if recent(stamps or fallback)}
    return windowed, set(merged), unknown


def _escalated(row):
    return row.get("kind") == "model_choice" and _text(row.get("signal")).startswith(_ESCALATED)


def _action_rounds(log):
    """(plan verdicts, code rounds, post_review gate rows); each entry is True when approving."""
    plan, code, gates = [], [], []
    open_rows = {"verdict": [], "gate": []}         # unpaired, since the last real verify run
    for row in log:
        kind = row.get("kind")
        if kind == "verify_run" and row.get("ok") is not None:
            open_rows = {"verdict": [], "gate": []}
            continue
        if kind == "verdict" and row.get("phase") == "plan_review":
            plan.append(row.get("verdict") in ("pass", "warn"))
            continue
        if kind == "verdict" and row.get("phase") == "review":
            approving, other = row.get("verdict") == "approve", "gate"
        elif (kind == "gate" and row.get("gate") == "post_review"
              and row.get("verdict") in ("pass", "warn", "block")):
            approving, other = row.get("verdict") != "block", "verdict"
            gates.append(approving)
        else:
            continue
        if approving in open_rows[other]:
            open_rows[other].remove(approving)
        else:
            open_rows[kind].append(approving)
            code.append(approving)
    return plan, code, gates


def _journal_rounds(rows):
    """(plan verdicts, post-PR count, post-PR non-approving count) from one goal's journal rows."""
    def gate(name):
        return [r.get("verdict") for r in rows if r.get("kind") == "gate" and r.get("gate") == name
                and r.get("verdict") in ("pass", "warn", "block")]

    plan = [v != "block" for v in gate("plan_review")]
    post = gate("post_review")
    posted = {_text(r.get("evidence_id")) or _text(r.get("id")): r.get("verdict")
              for r in rows if r.get("kind") == "review_posted"}
    return (plan, max(len(post), len(posted)),
            max(post.count("block"), list(posted.values()).count("block")))


def counters(journal_rows, log):
    """{name: (value, reason, at_least)} for one goal. `log` is None with no action log here."""
    covered = any(r.get("kind") == "claimed" for r in log or [])
    plan, code, gates = _action_rounds(log or [])
    j_plan, j_post, j_block = _journal_rounds(journal_rows)

    def figure(value, reason):
        return (value, None, not covered) if value else (None, reason, False)

    plan_n = max(len(plan), len(j_plan))
    code_n = len(code) + max(0, j_post - len(gates))
    refused = (max(plan.count(False), j_plan.count(False))
               + code.count(False) + max(0, j_block - gates.count(False)))
    missing = [f"no {name}-review verdict recorded"
               for name, count in (("plan", plan_n), ("code", code_n)) if not count]
    if refused:
        send_backs = (refused, None, not covered or log is None)
    elif not covered:
        send_backs = (None, _NOCOVER, False)
    else:
        send_backs = (None, missing[0], False) if missing else (0, None, False)

    def events(action, journal):
        value = max(sum(map(action, log or [])), sum(map(journal, journal_rows)))
        return (0, None, False) if covered and not value else figure(value, _NOCOVER)

    first = next((r for r in log or [] if r.get("kind") == "verify_run" and r.get("ok") is not None),
                 None)
    if not covered:
        verify = (None, _NOCOVER, False)
    elif first is None:
        verify = (None, "no verify run recorded", False)
    else:
        verify = ("pass" if str(first["ok"]).lower() == "true" else "fail", None, False)
    return {
        "plan-review rounds": figure(plan_n, "no plan-review verdict recorded"),
        "code-review rounds": figure(code_n, "no code-review verdict recorded"),
        "send-backs": send_backs,
        "parks": events(lambda r: r.get("kind") == "recorded" and _result(r) == "parked",
                        lambda r: r.get("kind") == "park"),
        "escalations": events(_escalated, _escalated),
        "first verify": verify,
    }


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


def aggregate(rows, stem, since=None, parse_ts=None, logs=None, bad=None, only=None):
    """The figures for every merged goal (with `since`, merged at or after that epoch).

    `logs` is {goal: action-log rows}, `bad` {goal: why its log was not read}, and `only` a batch's
    goals: the report holds nothing about any other goal."""
    rows, logs, bad = _distinct(rows), logs or {}, bad or {}
    merged, ever, unknown = _merge_state(rows, stem, logs, bad, since, parse_ts)
    if only is not None:
        merged &= set(only)
        unknown = {goal: why for goal, why in unknown.items() if goal in only}
    by_goal = {goal: [] for goal in merged}
    mine = {}
    for row in rows:
        if _text(row.get("goal")):
            mine.setdefault(stem(row["goal"]), []).append(row)
    items = _spend_rows(rows, stem)
    for attempt in [*_identified(items), *_unidentified(items), *_unfinished(items)]:
        if attempt["goal"] in by_goal:
            by_goal[attempt["goal"]].append(attempt)
    every = [a for attempts in by_goal.values() for a in attempts]
    hosts = {goal: {_host(a["models"]) for a in attempts} or {"unknown"}
             for goal, attempts in by_goal.items()}
    return {
        "unknown": unknown,
        "missing": [goal for goal in only if goal not in ever] if only is not None else [],
        "listed": None if only is None else len(only),
        "counters": {goal: ({name: (None, bad[goal], False) for name in counters([], None)}
                            if goal in bad else counters(mine.get(goal, []), logs.get(goal)))
                     for goal in by_goal},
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


def _counter_line(figures):
    parts = []
    for name, (value, reason, at_least) in figures.items():
        shown = f"unavailable ({reason})" if value is None else f"{'at least ' if at_least else ''}{value}"
        parts.append(f"{name}: {shown}")
    return "    " + " | ".join(parts)


def lines(report, by, retention_days, window, unreadable, journal_on, bad_logs=0, supervisor=None,
          batch_problem=None, skipped=0):
    """The printed report. `by` is None (per goal and per host), `goal`, `host` or `model`.
    `supervisor` holds a batch's supervising-session lines; None means no `--batch`."""
    out = ["cost rollup: records on this machine"]
    if not journal_on:
        out.append("journal: off (journal.enabled is not true); journal not read")
    out.append(f"journal retention: {retention_days} days, approximate (whole files are dropped by "
               "age); these are not lifetime totals")
    batch = supervisor is not None
    spend = supervisor if batch else [
        "orchestrator spend: unavailable (pass --batch <name> to price a batch's supervising session)"]
    goals, unknown, missing = report["goals"], report["unknown"], report["missing"]
    if batch_problem:
        return out + [f"batch goals: unavailable ({batch_problem}); no goal figures", *spend]
    if not (journal_on or goals or unknown or batch or bad_logs):
        return out + spend
    if window is not None:
        beyond = (f" (exceeds the {retention_days}-day retention)"
                  if window > retention_days else "")
        out.append(f"window: merged in the last {window} days{beyond}")
    if unreadable:
        out.append(f"warning: {unreadable} journal file(s) unreadable; totals are incomplete")
    if bad_logs:
        out.append(f"warning: {bad_logs} action log file(s) unreadable; counters are incomplete")
    if skipped:
        out.append(f"warning: {skipped} goals.json entries without an integer goal number skipped")
    incomplete = f" (incomplete: {len(missing)} batch goal(s) have no merge record)" if missing else ""
    no_ids = bool(skipped) and report["listed"] == 0       # every entry was skipped
    nothing = no_ids or (bool(missing) and not goals)
    why = ("no goals.json entry has an integer goal number" if no_ids
           else "no batch goal has a merge record on this machine")
    out.append(f"merged goals: unavailable ({why})" if nothing
               else f"merged goals: {len(goals)}{incomplete}")
    if missing:
        named = [f"{goal} ({unknown[goal]})" if goal in unknown else goal
                 for goal in sorted(missing, key=_goal_order)]
        out.append("no merge record on this machine (cost and counters unavailable): "
                   + ", ".join(named))
    if unknown:
        out.append("merge state unknown on this machine (not counted): "
                   + ", ".join(f"{goal} ({unknown[goal]})"
                               for goal in sorted(unknown, key=_goal_order)))
    if by in (None, "goal"):
        out.append("per goal:")
        for goal in sorted(goals, key=_goal_order):
            out.append(_goal_line(goal, goals[goal]) if journal_on
                       else f"  {goal}: unavailable (journal off) | hosts: unknown")
            out.append(_counter_line(report["counters"][goal]))
    for name, key in (("host", "hosts"), ("model", "models")):
        if journal_on and (by == name or (by is None and name == "host")):
            out.append(f"per {name}:")
            out += [_section_line(label, report[key][label]) for label in sorted(report[key])]
    footer = ["counters come from records on this machine; a log resumed in another container can "
              "be partial"]
    if not journal_on:
        return out + ["priced total: unavailable (journal off)"] + spend + footer
    total = ((f"unavailable ({why})" if no_ids else "unavailable") if nothing
             else _money(report["total"]))
    return out + [
        f"priced total: {total}{incomplete}",
        f"mixed-host goals: {report['mixed']}",
        f"unpriced attempts: {report['unpriced']} (in no dollar total)",
        *spend,
        "host: inferred from the model family; Cursor is never named; unrecognised ids read unknown",
        ("complete: means complete among retained journal rows; pruning drops whole files, "
         "so early attempts can be missing"),
        "host-reported: a `loop.py spend` that restates a measured attempt is counted twice",
        "average: complete goals only; an incomplete subtotal leaves out its unpriced attempts",
        *footer,
    ]
