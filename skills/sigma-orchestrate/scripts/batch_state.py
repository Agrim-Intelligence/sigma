#!/usr/bin/env python3
"""Portable batch state for `/sigma-orchestrate`: `goals.json`, `state.json`, `launches.jsonl`, `supervisors.jsonl`,
`decisions.json` and `tracker.md` pushed to an ops branch, so a cloud supervisor and a handoff supervisor can read what a local one wrote.
Tests: tests/test_orchestrate_batch_state.py. Standard library plus `git`.

The tracker directory `.sdlc/state/orchestrate/<batch>` is git-ignored local state a cloud session cannot see. This
copies it to `<branch>:<batch>/` (default branch `sigma-batch-state`, like `sdlc-ledger`), with git plumbing and a
temporary index: no file is ever written in the root checkout, and the checked-out branch is not touched.

  batch_state.py publish <repo> <batch> <T> [--remote origin] [--branch sigma-batch-state]
  batch_state.py fetch   <repo> <batch> <T> [--remote origin] [--branch sigma-batch-state]
  batch_state.py supervisor <T>      # add this session to supervisors.jsonl (once per id), for `cost --all --batch`
  batch_state.py rebuild <issues.json> --batch B [--base main]      # no branch: rebuild from `orchestrate:<batch>` labels

Rules: a push is never forced. When the remote moved, the branch is fetched and our files are re-applied on its tip
(`launches.jsonl` and `supervisors.jsonl` are merged as a union of rows, the rest is last writer), up to 3 tries; then it stops loudly. State
holds numbers, labels and reasons only, never a secret. UNMEASURED against a real hosted remote.
"""
import argparse
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import time

UNION = ("launches.jsonl", "supervisors.jsonl")       # appended to by every supervisor: merged, never overwritten
FILES = ("goals.json", "state.json", "decisions.json", "tracker.md") + UNION
DEFAULT_BRANCH = "sigma-batch-state"
IDENT = ["-c", "user.name=sigma-orchestrate", "-c", "user.email=sigma-orchestrate@users.noreply.github.com",
         "-c", "commit.gpgsign=false"]
TRIES = 3


class StateError(Exception):
    pass


def _git(repo, *args, env=None, inp=None, check=True):
    p = subprocess.run(["git", "-C", str(repo)] + list(args), capture_output=True, text=True, input=inp,
                       env=dict(os.environ, **(env or {})))
    if check and p.returncode != 0:
        raise StateError("git %s: %s" % (" ".join(args[:2]), (p.stderr or p.stdout).strip()[:200]))
    return p


def _tip(repo, remote, branch):
    """Fetch the branch and return its tip sha, or None when the remote has none."""
    got = _git(repo, "ls-remote", "--heads", remote, branch, check=False)
    if got.returncode != 0:
        raise StateError("cannot read remote %s: %s" % (remote, got.stderr.strip()[:200]))
    if not got.stdout.strip():
        return None
    _git(repo, "fetch", "--quiet", remote, "+refs/heads/%s:refs/sigma-orchestrate/%s" % (branch, branch))
    return _git(repo, "rev-parse", "refs/sigma-orchestrate/%s" % branch).stdout.strip()


def _show(repo, tip, path):
    p = _git(repo, "show", "%s:%s" % (tip, path), check=False)
    return p.stdout if p.returncode == 0 else None


def _union_rows(a, b):
    seen, out = set(), []
    for text in (a or "", b or ""):
        for line in text.splitlines():
            if line.strip() and line not in seen:
                seen.add(line)
                out.append(line)

    def key(line):
        try:
            return float(json.loads(line).get("at", 0))
        except (ValueError, AttributeError):
            return 0.0
    return "\n".join(sorted(out, key=key)) + ("\n" if out else "")


def record_supervisor(tdir):
    """Append {"at", "session", "host"} for this session to `tdir`/supervisors.jsonl unless its id is already there
    (the first start time is kept). -> the row kept. A host that exports no session id records an empty one."""
    claude, codex = os.environ.get("CLAUDE_CODE_SESSION_ID", ""), os.environ.get("CODEX_THREAD_ID", "")
    row = {"at": time.time(), "session": claude or codex,
           "host": "claude" if claude else "codex" if codex else "unknown"}
    path = pathlib.Path(tdir) / "supervisors.jsonl"
    text = path.read_text() if path.is_file() else ""
    for line in text.splitlines():
        try:
            old = json.loads(line)
        except ValueError:
            continue
        if isinstance(old, dict) and old.get("session") == row["session"]:
            return old
    with path.open("a") as f:
        f.write(("\n" if text and not text.endswith("\n") else "") + json.dumps(row) + "\n")
    return row


def _commit(repo, tip, batch, files, branch):
    """A commit on `tip` (or a root commit) whose tree is tip's tree with `<batch>/<name>` replaced by `files`."""
    with tempfile.TemporaryDirectory() as td:
        env = {"GIT_INDEX_FILE": os.path.join(td, "index")}
        if tip:
            _git(repo, "read-tree", tip, env=env)
        for name, text in files.items():
            sha = _git(repo, "hash-object", "-w", "--stdin", inp=text).stdout.strip()
            _git(repo, "update-index", "--add", "--cacheinfo", "100644,%s,%s/%s" % (sha, batch, name), env=env)
        tree = _git(repo, "write-tree", env=env).stdout.strip()
    args = IDENT + ["commit-tree", tree, "-m", "orchestrate state: %s" % batch]
    if tip:
        args += ["-p", tip]
    return _git(repo, *args).stdout.strip()


def publish(repo, batch, tdir, remote="origin", branch=DEFAULT_BRANCH):
    """Push the tracker files. -> the commit pushed. Raises StateError (never forces)."""
    mine = {}
    for name in FILES:
        p = pathlib.Path(tdir) / name
        if p.is_file():
            mine[name] = p.read_text()
    if not mine:
        raise StateError("nothing to publish: %s holds none of %s" % (tdir, ", ".join(FILES)))
    for attempt in range(TRIES):
        tip = _tip(repo, remote, branch)
        files = dict(mine)
        for name in UNION:
            if tip and name in mine:
                files[name] = _union_rows(_show(repo, tip, "%s/%s" % (batch, name)), mine[name])
        commit = _commit(repo, tip, batch, files, branch)
        pushed = _git(repo, "push", "--quiet", remote, "%s:refs/heads/%s" % (commit, branch), check=False)
        if pushed.returncode == 0:
            return commit
    raise StateError("the remote moved on every one of %d tries; nothing forced: %s" % (TRIES, pushed.stderr.strip()[:200]))


def fetch(repo, batch, tdir, remote="origin", branch=DEFAULT_BRANCH):
    """Write the branch's copy of the batch into `tdir`, merging the UNION files with any local rows.
    -> the file names written ([] when the branch has none for this batch)."""
    tip = _tip(repo, remote, branch)
    if not tip:
        return []
    written = []
    pathlib.Path(tdir).mkdir(parents=True, exist_ok=True)
    for name in FILES:
        text = _show(repo, tip, "%s/%s" % (batch, name))
        if text is None:
            continue
        target = pathlib.Path(tdir) / name
        if name in UNION and target.is_file():
            text = _union_rows(text, target.read_text())
        target.write_text(text)
        written.append(name)
    return written


def rebuild(issues, batch, base="main"):
    """No ops branch to read: rebuild a skeleton from the issues carrying `orchestrate:<batch>` (REST issue objects).
    -> (goals_doc, state). Blockers are NOT recovered here: run `goal_list.py build` on fresh facts. Launch rows
    cannot be rebuilt; running is read from `sdlc:in-progress`, finished from closed issues."""
    tag = "orchestrate:%s" % batch
    goals, state = [], {"finished": [], "running": [], "stopped": {}, "rebuilt": True}
    for it in issues:
        names = [lb["name"] if isinstance(lb, dict) else lb for lb in it.get("labels", [])]
        if tag not in names:
            continue
        n = int(it["number"])
        prio = next((x.split(":", 1)[1] for x in names if x.startswith("priority:")), None)
        unit = next((x.split(":", 1)[1] for x in names if x.startswith("feature:")), None)
        goals.append({"n": n, "title": it.get("title", ""), "priority": prio, "blockers": [],
                      "base": "feature/%s" % unit if unit else base, "claims": ["*"]})
        if it.get("state") == "closed":
            state["finished"].append(n)
        elif "sdlc:parked" in names:
            state["stopped"][str(n)] = "parked"
        elif "sdlc:in-progress" in names:
            state["running"].append(n)
    goals.sort(key=lambda g: g["n"])
    state["finished"].sort(); state["running"].sort()
    return {"goals": goals, "rebuilt": True}, state


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("publish", "fetch"):
        p = sub.add_parser(name)
        p.add_argument("repo"); p.add_argument("batch"); p.add_argument("tdir")
        p.add_argument("--remote", default="origin"); p.add_argument("--branch", default=DEFAULT_BRANCH)
    p = sub.add_parser("supervisor"); p.add_argument("tdir")
    p = sub.add_parser("rebuild"); p.add_argument("issues"); p.add_argument("--batch", required=True)
    p.add_argument("--base", default="main")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "publish":
            print(publish(a.repo, a.batch, a.tdir, a.remote, a.branch))
        elif a.cmd == "fetch":
            print(json.dumps(fetch(a.repo, a.batch, a.tdir, a.remote, a.branch)))
        elif a.cmd == "supervisor":
            print(json.dumps(record_supervisor(a.tdir)))
        else:
            doc, state = rebuild(json.load(open(a.issues)), a.batch, a.base)
            print(json.dumps({"goals": doc, "state": state}, indent=2))
    except (StateError, OSError, ValueError) as e:
        print("batch_state.py: %s" % e, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
