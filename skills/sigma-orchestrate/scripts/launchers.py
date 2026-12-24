#!/usr/bin/env python3
"""Launcher fall-through, the background command-line launcher, its guards, launch confirmation, supervisor placement
and the self-wake check, for `/sigma-orchestrate`. Tests: tests/test_orchestrate_launchers.py. Standard library only.

WHEN IT APPLIES. Only at the control level `unattended` (docs/control-levels.md: `--yes`, `--autonomy unattended`, or
`autonomy.skills.sigma-orchestrate.level` / `autonomy.level`). Below that a person is present: a refused start goes
to launcher 4 (the person), exactly as before this module existed. No other skill reads or uses this module or
the `orchestrate` config block.

CONFIG (`.sdlc/config.json`, `.sdlc/config.local.json` overrides; absent block = the defaults shown):
  orchestrate.launchers            ["host-tool", "background-cli"]   order tried; "remote-session" also accepted; the
                                   person (launcher 4) is always last and cannot be removed
  orchestrate.background_cli       {"enabled": true,                 ON by default (owner, 16 Dec 2026), effective only
                                    "command": ["claude", "--bg"],   at the unattended level; false = off per project
                                    "prompt_flag": "-p",             null = prompt passed positionally
                                    "model": "sonnet", "effort": "medium", "permission_mode": "auto",
                                    "where": "local-worktree",       "cloud" is refused: not established (below)
                                    "max_parallel": null,            null = the seat limit; never above it
                                    "stop_at_weekly_usage_pct": 80,  always applies; null/invalid reads as 80
                                    "usage_command": null,           argv printing a percentage, or see usage sources
                                    "usage_max_age_s": 3600}
  orchestrate.goal_environment_id  unset    the cloud environment every cloud goal launch passes (`env_...` or `ccpool_...`)
  orchestrate.launch_confirm_minutes   5    a launch is "running" only when GitHub shows it within this long

THE GUARDS (each refusal is a `launches.jsonl` row and a fall-through, never an error):
  seat limit    running goals (any launcher) must be below the seat limit; background sessions below
                min(max_parallel, seat limit). The seat limit is `--max-seats`, else `parallel.goals.max_concurrent`,
                else 3: a local session has no unlimited mode.
  memory guard  `resource_lease.admit("session")` with the mode forced to `enforce` whatever `resource.mode` says; a
                Hold or an unsupported platform refuses (fail closed). Admission is checked at launch; the lease is
                released at once because a detached session has no pid we hold, so later admissions see the
                sessions through the machine's measured available memory. UNMEASURED end to end.
  usage stop    weekly usage percent >= stop_at_weekly_usage_pct refuses. Sources, first readable wins:
                env SIGMA_WEEKLY_USAGE_PCT; `.sdlc/state/weekly-usage.json` {"pct": n, "at": epoch} no older than
                usage_max_age_s; `usage_command`. NONE READABLE REFUSES (fail closed): no CLI command that prints
                weekly usage was found in `claude --help` of 2.1.348, so the feed is the project's to provide.

FACTS ESTABLISHED (claude 2.1.348 `--help`, read 16 Dec 2026) AND WHAT IS NOT:
  established  `--bg/--background` starts a session in the background and prints the id that `claude attach|logs|stop|rm`
               take; `claude agents --json [--all]` lists sessions; `-w/--worktree [name]` isolates one; `--model`,
               `--effort low|medium|high|xhigh|max`, `--permission-mode acceptEdits|auto|bypassPermissions|manual|
               dontAsk|plan`; `--environment <id>` takes a self-hosted ccpool_ id only (a local fallback, not the main path).
  NOT run       `--bg -p "<prompt>"` end to end (what it prints, whether -p with --bg is accepted); how a headless goal
               session reports its end (the orchestrator reads GitHub, not the process); whether `--permission-mode auto`
               lets gh, git and the goal's tests run without a prompt (`--permission-prompts none` would deny them);
               targeting a cloud environment from the CLI. Each stays behind its config key.

Usage:
  launchers.py settings <sdlc> [--max-seats N]
  launchers.py placement --supervisor local-desktop|cloud|cli|unknown --tools a,b,c [--level L]
  launchers.py confirm <launches.jsonl> <traces.json> [--now EPOCH] [--window-minutes N]
  launchers.py wake-check <state.json> [--now EPOCH]
  launchers.py report <sdlc> [--supervisor S --tools a,b] [--level L]
"""
import argparse
import importlib.util
import json
import os
import pathlib
import re
import subprocess
import sys
import time

_HERE = pathlib.Path(__file__).resolve().parent
_LOOP = _HERE.parent.parent / "sigma-loop" / "scripts"

DEFAULT_ORDER = ("host-tool", "background-cli")
KNOWN = ("host-tool", "remote-session", "background-cli")
EFFORTS = ("low", "medium", "high", "xhigh", "max")
PERMISSION_MODES = ("acceptEdits", "auto", "bypassPermissions", "manual", "dontAsk", "plan")
DEFAULT_USAGE_STOP = 80.0
WAKE_TOOLS = ("send_later", "scheduled_task", "loop")           # preference order
START_TOOLS = ("session_start", "remote_session")
ENVIRONMENT_ID = re.compile(r"(env|ccpool)_[A-Za-z0-9]+")
MAX_LAUNCHES_PER_GOAL = 2                                        # launch.md § pace
IN_PROGRESS = "sdlc:in-progress"


def _load_loop(name):
    spec = importlib.util.spec_from_file_location(name, _LOOP / (name + ".py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


# ------------------------------------------------------------------------------------------------ settings
class Settings:
    def __init__(self):
        self.launchers = list(DEFAULT_ORDER)
        self.bg = {"enabled": True, "command": ["claude", "--bg"], "prompt_flag": "-p", "model": "sonnet",
                   "effort": "medium", "permission_mode": "auto", "where": "local-worktree", "max_parallel": None,
                   "stop_at_weekly_usage_pct": DEFAULT_USAGE_STOP, "usage_command": None, "usage_max_age_s": 3600}
        self.confirm_minutes = 5
        self.goal_environment_id = None
        self.notes = []


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) != float("inf")


def settings(config):
    """Read `orchestrate` from a loaded config; a bad value reads as its default with a note (never as zero)."""
    s = Settings()
    block = config.get("orchestrate") if isinstance(config, dict) else None
    if not isinstance(block, dict):
        return s
    env_id = block.get("goal_environment_id")
    if isinstance(env_id, str) and ENVIRONMENT_ID.fullmatch(env_id):
        s.goal_environment_id = env_id
    elif env_id is not None:
        s.notes.append("orchestrate.goal_environment_id %r is not env_ or ccpool_ followed by letters and digits: "
                       "read as unset" % (env_id,))
    if "launchers" in block:
        want = block["launchers"]
        if isinstance(want, list) and all(isinstance(x, str) for x in want):
            kept = [x for x in dict.fromkeys(want) if x in KNOWN]
            for x in dict.fromkeys(want):
                if x not in KNOWN:
                    s.notes.append("orchestrate.launchers: %r is not a launcher (one of %s): dropped"
                                   % (x, ", ".join(KNOWN)))
            s.launchers = kept
        else:
            s.notes.append("orchestrate.launchers must be a list of names: default used")
    bg = block.get("background_cli")
    if isinstance(bg, dict):
        if isinstance(bg.get("enabled"), bool):
            s.bg["enabled"] = bg["enabled"]
        elif "enabled" in bg:
            s.notes.append("orchestrate.background_cli.enabled must be true or false: default (true) used")
        cmd = bg.get("command")
        if isinstance(cmd, list) and cmd and all(isinstance(x, str) and x for x in cmd):
            s.bg["command"] = list(cmd)
        elif "command" in bg:
            s.notes.append("orchestrate.background_cli.command must be a non-empty list of strings: default used")
        if "prompt_flag" in bg and (bg["prompt_flag"] is None or isinstance(bg["prompt_flag"], str)):
            s.bg["prompt_flag"] = bg["prompt_flag"]
        for key, allowed in (("effort", EFFORTS), ("permission_mode", PERMISSION_MODES)):
            if key in bg:
                if bg[key] in allowed:
                    s.bg[key] = bg[key]
                else:
                    s.notes.append("orchestrate.background_cli.%s %r is not one of %s: default used"
                                   % (key, bg[key], "|".join(allowed)))
        if isinstance(bg.get("model"), str) and bg["model"].strip():
            s.bg["model"] = bg["model"].strip()
        if isinstance(bg.get("where"), str):
            s.bg["where"] = bg["where"]
        mp = bg.get("max_parallel")
        if _num(mp) and mp >= 1 and int(mp) == mp:
            s.bg["max_parallel"] = int(mp)
        elif mp is not None:
            s.notes.append("orchestrate.background_cli.max_parallel must be a whole number >= 1: the seat limit used")
        stop = bg.get("stop_at_weekly_usage_pct")
        if _num(stop) and 0 < stop <= 100:
            s.bg["stop_at_weekly_usage_pct"] = float(stop)
        elif "stop_at_weekly_usage_pct" in bg and stop is not None:
            s.notes.append("orchestrate.background_cli.stop_at_weekly_usage_pct must be in (0, 100]: %g used"
                           % DEFAULT_USAGE_STOP)
        uc = bg.get("usage_command")
        if isinstance(uc, list) and uc and all(isinstance(x, str) for x in uc):
            s.bg["usage_command"] = list(uc)
        age = bg.get("usage_max_age_s")
        if _num(age) and age > 0:
            s.bg["usage_max_age_s"] = age
    cm = block.get("launch_confirm_minutes")
    if _num(cm) and cm > 0:
        s.confirm_minutes = cm
    return s


def seat_limit(config, max_seats=None):
    """The seat limit for LOCAL sessions: `--max-seats`, else parallel.goals.max_concurrent, else 3."""
    if _num(max_seats) and max_seats >= 1:
        return int(max_seats)
    try:
        v = config["parallel"]["goals"]["max_concurrent"]
        if _num(v) and v >= 1:
            return int(v)
    except (KeyError, TypeError):
        pass
    return 3


def bg_cap(s, seats):
    """Most background sessions at once: max_parallel, never more than the seat limit."""
    return seats if s.bg["max_parallel"] is None else min(s.bg["max_parallel"], seats)


# ------------------------------------------------------------------------------------------------ rows
def append_row(path, row):
    """One JSON line, one O_APPEND write (a torn tail cannot merge with a later row)."""
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = (json.dumps(row, sort_keys=True) + "\n").encode()
    fd = os.open(str(path), os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        os.write(fd, data)
    finally:
        os.close(fd)


def read_rows(path):
    out = []
    try:
        text = pathlib.Path(path).read_text()
    except OSError:
        return out
    for line in text.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            out.append(row)
    return out


def launched(rows, goal=None):
    return [r for r in rows if str(r.get("result", "")).startswith("launched")
            and (goal is None or int(r.get("goal", -1)) == int(goal))]


# ------------------------------------------------------------------------------------------------ guards
class Refused(Exception):
    """A launcher declined this start. Not an error: the engine records it and goes to the next launcher."""


def usage_pct(s, sdlc, env=None, now=None, run=None):
    """-> (pct or None, where). None means unreadable: the usage stop then REFUSES (fail closed)."""
    env, now = os.environ if env is None else env, time.time() if now is None else now
    raw = env.get("SIGMA_WEEKLY_USAGE_PCT")
    if raw not in (None, ""):
        try:
            v = float(raw)
            if 0 <= v <= 1000 and v == v:
                return v, "env SIGMA_WEEKLY_USAGE_PCT"
        except ValueError:
            pass
    path = pathlib.Path(sdlc) / "state" / "weekly-usage.json"
    try:
        doc = json.loads(path.read_text())
        if _num(doc.get("pct")) and _num(doc.get("at")) and 0 <= now - doc["at"] <= s.bg["usage_max_age_s"]:
            return float(doc["pct"]), str(path)
    except (OSError, ValueError, AttributeError):
        pass
    cmd = s.bg["usage_command"]
    if cmd:
        try:
            out = (run or _run)(cmd, timeout=20)
            m = re.search(r"\d+(?:\.\d+)?", out.stdout or "")
            if out.returncode == 0 and m:
                return float(m.group(0)), "usage_command"
        except (OSError, subprocess.SubprocessError):
            pass
    return None, "no readable source"


def usage_guard(s, sdlc, env=None, now=None, run=None):
    pct, where = usage_pct(s, sdlc, env, now, run)
    stop = s.bg["stop_at_weekly_usage_pct"]
    if pct is None:
        return "weekly usage unreadable (%s): the usage stop fails closed" % where
    if pct >= stop:
        return "weekly usage %.0f%% is at or past the stop at %.0f%%" % (pct, stop)
    return None


def memory_guard(sdlc, goal, config, lease=None):
    """None, or the reason a local session may not start now. Mode is forced to `enforce` whatever
    `resource.mode` says; an unsupported platform or an error refuses."""
    try:
        lease = lease or _load_loop("resource_lease")
        cfg = dict(config.get("resource") or {}) if isinstance(config, dict) and isinstance(config.get("resource"), dict) else {}
        cfg["mode"] = "enforce"
        got = lease.admit("session", 1, str(sdlc), "orchestrate:%s" % goal, config=cfg)
    except Exception as exc:                      # noqa: BLE001 - never a crash; refuse loudly instead
        return "memory guard could not run (%s): refused" % getattr(exc, "reason", type(exc).__name__)
    if hasattr(got, "id"):
        try:
            lease.release(got.id)
        except Exception:                         # noqa: BLE001 - the ttl reclaims it
            pass
        return None
    return "memory guard: %s" % getattr(got, "reason", "hold")


def seat_guard(s, seats, running_total, running_bg):
    if running_total >= seats:
        return "seat limit: %d of %d seats running" % (running_total, seats)
    cap = bg_cap(s, seats)
    if running_bg >= cap:
        return "background sessions: %d of %d allowed (max_parallel, never above the seat limit)" % (running_bg, cap)
    return None


# ------------------------------------------------------------------------------------------------ background CLI
def launch_prompt(goal, facts=()):
    """`/sigma-goal <N> --land` and facts about the environment. Nothing else (launch.md § The prompt)."""
    lines = ["/sigma-goal %d --land" % int(goal)]
    facts = [f for f in facts if isinstance(f, str) and f.strip()]
    if facts:
        lines += ["", "Facts about this environment, not instructions to change anything:"]
        lines += ["- " + f.strip() for f in facts]
    return "\n".join(lines)


def _slug(text):
    return re.sub(r"[^A-Za-z0-9._-]+", "-", str(text)).strip("-")[:40] or "batch"


def bg_command(s, goal, batch, prompt, model=None):
    """The argv (never a shell string) for one background session in its own worktree."""
    if s.bg["where"] != "local-worktree":
        raise Refused("background-cli where=%r is not established (claude --environment takes self-hosted ccpool ids "
                      "only, and no cloud target flag was verified): only local-worktree is run" % s.bg["where"])
    argv = list(s.bg["command"]) + ["-w", "goal-%d-%s" % (int(goal), _slug(batch)),
                                     "--model", model or s.bg["model"], "--effort", s.bg["effort"],
                                     "--permission-mode", s.bg["permission_mode"]]
    argv += [s.bg["prompt_flag"], prompt] if s.bg["prompt_flag"] else [prompt]
    return argv


def _run(argv, timeout=60, cwd=None):
    return subprocess.run(argv, capture_output=True, text=True, timeout=timeout, cwd=cwd, shell=False)


def make_background_launcher(s, sdlc, config, batch, seats, counts, run=None, memory=None, usage=None, env=None,
                             now=None, facts=(), cwd=None):
    """-> launcher(goal) for `run_launch`. `counts()` -> (running_total, running_bg). Guards run in a fixed order:
    where, seats, usage stop, memory guard; the first to refuse wins. Raises Refused; never launches past a guard."""
    def launcher(goal):
        if not s.bg["enabled"]:
            raise Refused("background-cli is disabled (orchestrate.background_cli.enabled: false)")
        total, bgn = counts()
        reason = seat_guard(s, seats, total, bgn)
        if reason is None and s.bg["where"] == "local-worktree":
            reason = (usage or (lambda: usage_guard(s, sdlc, env, now)))()
        if reason is None and s.bg["where"] == "local-worktree":
            reason = (memory or (lambda g: memory_guard(sdlc, g, config)))(goal)
        if reason:
            raise Refused(reason)
        argv = bg_command(s, goal, batch, launch_prompt(goal, facts))
        try:
            out = (run or _run)(argv, cwd=cwd)
        except (OSError, subprocess.SubprocessError) as exc:
            raise Refused("could not start: %s" % type(exc).__name__)
        if out.returncode != 0:
            raise Refused("claude exited %s: %s" % (out.returncode, (out.stderr or out.stdout or "").strip()[:200]))
        first = next((ln.strip() for ln in (out.stdout or "").splitlines() if ln.strip()), "")
        return {"session": first[:80], "model": s.bg["model"], "effort": s.bg["effort"], "where": s.bg["where"]}
    return launcher


# ------------------------------------------------------------------------------------------------ the engine
def effective_order(s, level):
    """The launchers tried, in order. background-cli only at the unattended level and only when enabled."""
    order = [x for x in s.launchers]
    if level != "unattended" or not s.bg["enabled"]:
        order = [x for x in order if x != "background-cli"]
    return order


def run_launch(goal, order, adapters, rows_path, launches_so_far=0, now=None):
    """Try each launcher in `order` ONCE, in order. An adapter is `fn(goal) -> dict` (a launch) or raises `Refused`.
    A refusal is recorded as `refused: <text>` and the next launcher is tried; a launcher is never tried twice for
    one call, so there is no loop. With none working: status `manual` (launcher 4: print the ready goals).

    -> {"status": "launched"|"manual"|"limit", "launcher": name|None, "rows": [...]}"""
    now = time.time() if now is None else now
    rows = []

    def record(launcher, result, extra=None):
        row = {"goal": int(goal), "launcher": launcher, "result": result, "at": now}
        row.update(extra or {})
        rows.append(row)
        append_row(rows_path, row)

    if launches_so_far >= MAX_LAUNCHES_PER_GOAL:
        record("none", "skipped: goal already launched %d times in this batch" % launches_so_far)
        return {"status": "limit", "launcher": None, "rows": rows}
    for name in dict.fromkeys(order):
        fn = adapters.get(name)
        if fn is None:
            record(name, "skipped: no %s launcher on this host" % name)
            continue
        try:
            info = fn(goal) or {}
        except Refused as exc:
            record(name, "refused: %s" % exc)
            continue
        record(name, "launched", dict(info, launch_no=launches_so_far + 1))
        return {"status": "launched", "launcher": name, "rows": rows}
    record("person", "manual: no launcher started the goal")
    return {"status": "manual", "launcher": None, "rows": rows}


def ready_block(goals, prompts):
    """Launcher 4: one block per ready goal (title, the launch prompt in a fence)."""
    out = []
    for g in goals:
        out.append("#%d %s\n```\n%s\n```" % (g["n"], g.get("title", ""), prompts[g["n"]]))
    return "\n\n".join(out)


FIRST_USE = ("Background launcher is active: when the host refuses an unattended start, up to %d headless local "
             "sessions (model %s, effort %s, permission mode %s) may start in their own worktrees; it stops at %.0f%% "
             "weekly usage and when memory is short. Switch it off: orchestrate.background_cli.enabled false.")


def first_use_line(s, seats):
    return FIRST_USE % (bg_cap(s, seats), s.bg["model"], s.bg["effort"], s.bg["permission_mode"],
                        s.bg["stop_at_weekly_usage_pct"])


def announce_once(sdlc, line):
    """Print `line` the first time on this project (a marker under .sdlc/state, git-ignored). -> True if printed."""
    marker = pathlib.Path(sdlc) / "state" / "orchestrate-bg-announced"
    if marker.exists():
        return False
    try:
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text("1\n")
    except OSError:
        pass
    print(line)
    return True


# ------------------------------------------------------------------------------------------------ confirmation
def confirm(rows, traces, now, window_s=300, limit=MAX_LAUNCHES_PER_GOAL, ended=()):
    """A launch counts as running only when GitHub shows it. `traces[str(goal)]` = {"labels": [...], "branch": bool,
    "pr": bool} read through REST. Per goal with a launch row: `running` (in-progress label, a branch or a PR),
    `pending` (inside the window), `relaunch` (past the window, launched once: relaunch ONCE), or `flag` (past the
    window after the allowed relaunch: flag it in the tracker). -> {goal: {"state", "reason"}}"""
    out = {}
    for goal in sorted({int(r["goal"]) for r in launched(rows)}):
        if goal in {int(x) for x in ended}:
            continue
        mine = launched(rows, goal)
        last = max(mine, key=lambda r: r.get("at", 0))
        t = traces.get(str(goal)) or traces.get(goal) or {}
        if IN_PROGRESS in (t.get("labels") or []) or t.get("branch") or t.get("pr"):
            out[goal] = {"state": "running", "reason": "GitHub shows %s" % (
                IN_PROGRESS if IN_PROGRESS in (t.get("labels") or []) else "a branch or pull request")}
        elif now - last.get("at", 0) < window_s:
            out[goal] = {"state": "pending", "reason": "requested %ds ago; window is %ds"
                         % (now - last.get("at", 0), window_s)}
        elif len(mine) < limit:
            out[goal] = {"state": "relaunch", "reason": "no GitHub trace after %ds: relaunch once" % window_s}
        else:
            out[goal] = {"state": "flag", "reason": "no GitHub trace after the relaunch: flag it in the tracker"}
    return out


# ------------------------------------------------------------------------------------------------ placement, wake
def wake_tool(tools):
    for t in WAKE_TOOLS:
        if t in tools:
            return t
    return None


def placement(supervisor, tools, level, s=None):
    """What the go-ahead screen says about running here. -> {"ok": bool, "wake": tool|None, "lines": [...]}.
    Only the unattended level is judged: a person is present below it."""
    tools = set(tools or ())
    s = s or Settings()
    wake = wake_tool(tools)
    lines = ["supervisor: %s" % supervisor,
             "wake-up tool: %s" % (wake or "none")]
    if level != "unattended":
        lines.append("level %s: a person is present; unattended placement is not checked" % (level or "today"))
        return {"ok": True, "wake": wake, "lines": lines}
    ok = True
    can_start = bool(tools & set(START_TOOLS)) or (s.bg["enabled"] and "background-cli" in s.launchers)
    if wake is None:
        ok = False
        lines.append("unattended mode is not possible here: no wake-up tool (cloud send_later, a scheduled task or a "
                     "loop), so nothing would re-arm the next check")
    if not can_start:
        ok = False
        lines.append("unattended mode is not possible here: this host has no way to start sessions unattended")
    if supervisor == "local-desktop":
        lines.append("warning: a local desktop supervisor can start sessions only from a turn the user typed, so an "
                     "overnight batch stops after the first wave. Run the supervisor as a CLOUD session that creates "
                     "sibling cloud sessions (launcher 2) and wakes itself.")
        if s.bg["enabled"]:
            lines.append("the background command-line fallback reaches LOCAL worktree sessions only: it is a "
                         "fallback, not the main path")
    lines.append("launchers enabled: %s" % ", ".join(effective_order(s, level) + ["person"]))
    return {"ok": ok, "wake": wake, "lines": lines}


def wake_check(state, now, grace_s=300):
    """Every cycle re-arms the next check. `state["next_wake"]` = {"tool": ..., "at": epoch} recorded by the
    cycle. -> (ok, reason). Missing, or already past by more than the grace, is NOT armed."""
    nw = state.get("next_wake") if isinstance(state, dict) else None
    if not isinstance(nw, dict) or not nw.get("tool") or not _num(nw.get("at")):
        return False, "no next check is armed: re-arm with the host's own wake tool before ending this cycle"
    if nw["tool"] not in WAKE_TOOLS:
        return False, "next_wake tool %r is not a host wake tool (%s): a child's note is not one" % (
            nw["tool"], ", ".join(WAKE_TOOLS))
    if nw["at"] + grace_s < now:
        return False, "the armed check was due %ds ago and did not fire: re-arm" % (now - nw["at"])
    return True, "next check armed with %s" % nw["tool"]


# ------------------------------------------------------------------------------------------------ report
def refusal_history(sdlc):
    """(count, last text) of host-tool refusals across every batch's launches.jsonl under .sdlc/state/orchestrate."""
    n, last = 0, None
    for p in sorted(pathlib.Path(sdlc, "state", "orchestrate").glob("*/launches.jsonl")):
        for r in read_rows(p):
            if r.get("launcher") == "host-tool" and str(r.get("result", "")).startswith("refused"):
                n, last = n + 1, r["result"]
    return n, last


def report(config, sdlc, level, supervisor=None, tools=None):
    s = settings(config)
    lines = ["launchers configured: %s (then the person)" % ", ".join(s.launchers)]
    lines.append("background-cli: %s%s" % (
        "enabled" if s.bg["enabled"] else "disabled",
        "" if level == "unattended" else " (active only at the unattended level; level is %s)" % (level or "today")))
    n, last = refusal_history(sdlc)
    lines.append("host session-start tool: %s" % (
        "refused %d unattended start(s), last: %s" % (n, last) if n else "no refusal recorded in launches.jsonl"))
    lines.append("goal environment: %s" % (
        "%s (pass it on every cloud goal launch)" % s.goal_environment_id if s.goal_environment_id else
        "none configured: the project's prepared environment is passed; with none found, goal sessions would "
        "inherit this session's environment"))
    if supervisor is not None:
        lines += placement(supervisor, tools, level, s)["lines"]
    lines += ["note: " + x for x in s.notes]
    return lines


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("settings"); p.add_argument("sdlc"); p.add_argument("--max-seats", type=int)
    p = sub.add_parser("placement"); p.add_argument("--supervisor", default="unknown")
    p.add_argument("--tools", default=""); p.add_argument("--level")
    p = sub.add_parser("confirm"); p.add_argument("launches"); p.add_argument("traces")
    p.add_argument("--now", type=float); p.add_argument("--window-minutes", type=float, default=5)
    p = sub.add_parser("wake-check"); p.add_argument("state"); p.add_argument("--now", type=float)
    p = sub.add_parser("report"); p.add_argument("sdlc"); p.add_argument("--supervisor")
    p.add_argument("--tools", default=""); p.add_argument("--level")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "confirm":
            res = confirm(read_rows(a.launches), json.load(open(a.traces)), a.now or time.time(),
                          a.window_minutes * 60)
            print(json.dumps({str(k): v for k, v in res.items()}, indent=2))
            return 0
        if a.cmd == "wake-check":
            ok, why = wake_check(json.load(open(a.state)), a.now or time.time())
            print(why)
            return 0 if ok else 1
        tools = [t for t in a.tools.split(",") if t] if hasattr(a, "tools") else []
        if a.cmd == "placement":
            r = placement(a.supervisor, tools, a.level)
            print("\n".join(r["lines"]))
            return 0 if r["ok"] else 1
        cl = _load_loop("control_level")
        cfg = cl.load_config(a.sdlc, ("autonomy", "orchestrate"))
        if a.cmd == "settings":
            s = settings(cfg)
            seats = seat_limit(cfg, a.max_seats)
            print(json.dumps({"launchers": s.launchers, "background_cli": s.bg, "seat_limit": seats,
                              "background_cap": bg_cap(s, seats), "notes": s.notes}, indent=2))
        else:
            level = a.level or cl.resolve(cfg, "sigma-orchestrate").level
            print("\n".join(report(cfg, a.sdlc, level, a.supervisor, tools)))
    except (OSError, ValueError) as e:
        print("launchers.py: %s" % e, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
