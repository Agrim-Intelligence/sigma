#!/usr/bin/env python3
"""Name the agent type a goal slot may be dispatched as, or print nothing (#2532).

Usage: goal_worker.py [SDLC_DIR]      (default: .sdlc)

Prints `sigmaloop:goal-worker`, which asks Claude Code for a one-hour prompt cache, only when all
of these hold: a Claude Code session, `goal_worker.enabled` is JSON `true` in SDLC_DIR/config.json,
the definition ships with this plugin, and the running Claude Code is 2.1.248 or later. Otherwise
prints nothing and the slot is dispatched as before. Read-only; always exits 0.
"""
import importlib.util
import json
import os
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
AGENT_TYPE = "sigmaloop:goal-worker"
#: The first Claude Code that reads `experimental.cacheTtl` from an agent definition.
MINIMUM = (2, 1, 248)


def _codex_runtime():
    spec = importlib.util.spec_from_file_location(
        "codex_runtime", pathlib.Path(__file__).resolve().parent / "codex_runtime.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _enabled(sdlc_dir):
    try:
        config = json.loads((pathlib.Path(sdlc_dir) / "config.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    block = config.get("goal_worker") if isinstance(config, dict) else None
    return isinstance(block, dict) and block.get("enabled") is True


def _new_enough(env, run):
    # CLAUDE_CODE_EXECPATH is the running binary. CLAUDE_CODE_VERSION can be stale: never read it.
    exe = env.get("CLAUDE_CODE_EXECPATH") or ""
    if not os.path.isabs(exe):
        return False
    try:
        out = run([exe, "--version"], capture_output=True, text=True, timeout=5,
                  stdin=subprocess.DEVNULL)
    except (OSError, ValueError, subprocess.SubprocessError):
        return False
    if out.returncode != 0:
        return False
    found = re.match(r"(\d+)\.(\d+)\.(\d+) \(Claude Code\)", out.stdout)
    return bool(found) and tuple(map(int, found.groups())) >= MINIMUM


def resolve(sdlc_dir, env=None, root=ROOT, run=subprocess.run):
    env = os.environ if env is None else env
    # detect_host answers "claude" when there is no marker at all, so ask for one first.
    if not (env.get("CLAUDECODE") or env.get("CLAUDE_CODE_SESSION_ID")):
        return ""
    try:
        if _codex_runtime().detect_host(env) != "claude":
            return ""
    except ValueError:
        return ""
    if not (pathlib.Path(root) / "agents" / "goal-worker.md").is_file():
        return ""
    # The version probe is last, so only an opted-in Claude Code session starts a process.
    if not _enabled(sdlc_dir) or not _new_enough(env, run):
        return ""
    return AGENT_TYPE


def main(argv):
    if argv[1:2] in (["-h"], ["--help"]):
        print(__doc__)
        return 0
    value = resolve(argv[1] if len(argv) > 1 else ".sdlc")
    if value:
        print(value)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
