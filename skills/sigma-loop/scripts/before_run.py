#!/usr/bin/env python3
"""The "before" run (#2320): the project's verify command on the UNCHANGED code, recorded before implement starts.

    before_run.py record  <sdlc> <goal> [--cannot-run "<why>"]
    before_run.py compare <sdlc> <goal>

`phase_report.py start implement` refuses without this record when `gates.phase_record` and `action_log.enabled` are
on (`phase_gate.start_refusal`), so a skipped before run is found before code is written, not at review.

WHAT RUNS: what `loop.py verify` would run for the goal (`loop.before_run_proving`): the declared verify command(s),
the `verify.affected` selection where that is on (over the planned files that already exist), the same trust (the
git-local grant, or the operator's environment approval of exactly these commands; nothing new), the same resource
guard and timeout. A RED run is a valid baseline: the exit status and, where pytest's summary can be read, the failing
ids are recorded. A run that did not finish (timeout, guard refusal, stop, exit 126/127, a signal, including
a shell's 128+N) is not one. Exit above 128 is ambiguous (#2333): a shell's 128+N for a killed child looks like a
normal `exit 137`; the refusal and the row's `exit_reading` say which reading applies (`signal` for a negative code,
`signal-or-exit` above 128, `not-run` for 126/127). Which codes count is unchanged.

REJECTED, nothing recorded: any change from the base BEFORE the run other than `.sdlc/`, `.gitignore`, documentation
and NEWLY ADDED test files; no trust; a resource hold. What the run itself then creates or changes (a lockfile an
install rewrites, a snapshot, coverage output) does not reject it: the code lists those paths in the row's `touched`.
An edit made by someone else while the run is going is indistinguishable and lands in that list too.

TYPED not-applicable kinds, decided here, never by the caller: `no-git`, `no-verify-command`, and `run-failed`
(`--cannot-run "<why>"`, accepted only after the run was attempted and did not finish; what happened is stored).

The record is `<sdlc>/state/before/<goal>.jsonl`, one row per run; `evidence_store` (#2294) carries it on the goal
branch, so it survives a fresh container once `work.py commit` has been run AND pushed, not before.

LIMITS. Documentation is judged by `red_green.docs_only` (a `.md` file counts as documentation even where it is
product). With no work record the base is HEAD, so a run taken after a change was COMMITTED is accepted, and an earlier
goal's uncommitted work refuses the run until it is committed. Unlike verify it does not rebase a stale worktree first,
keeps no `wait-call` receipt, and (like verify) has no timeout when the resource guard is off. Failing ids are read
from the retained output tail. `compare` is a command to run, not a gate. The row is a local file an agent could write
by hand, like every other phase record.

HOST-AGNOSTIC: Sigma's own Python and git; no host hook.
"""
import hashlib
import importlib.util
import json
import pathlib
import shlex
import signal
import subprocess
import sys
import time

_HERE = pathlib.Path(__file__).resolve().parent

NOT_APPLICABLE = ("no-git", "no-verify-command", "run-failed")


def _load(name):
    spec = importlib.util.spec_from_file_location(name, _HERE / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class Refused(Exception):
    """Nothing was recorded; the message says why."""


def stem_of(goal):
    s = pathlib.Path(str(goal)).stem if str(goal).endswith(".md") else str(goal)
    bad = _load("state").unsafe_goal_reason(s)
    if bad:
        raise Refused(f"unsafe goal {goal!r}: {bad}")
    return s


def path(sdlc_dir, goal):
    return pathlib.Path(sdlc_dir) / "state" / "before" / f"{stem_of(goal)}.jsonl"


def command(sdlc_dir, goal):
    """The command as printed at the implement refusal, runnable from the project root as it stands (#2338): the
    absolute path of this script, not a `${CLAUDE_SKILL_DIR}` that only a skill's own text can expand."""
    return f'python3 {shlex.quote(str(pathlib.Path(__file__).resolve()))} record {shlex.quote(str(sdlc_dir))} ' \
           f'{shlex.quote(str(goal))}'


def _git(root, *args):
    p = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=60)
    return p.returncode, p.stdout


def _base(root, rec):
    """-> the base commit sha, or None for the one case with nothing to pin: no work record and no git history."""
    if rec and rec.get("base"):
        ref = f"{rec['remote']}/{rec['base']}" if rec.get("remote") else rec["base"]
        rc, out = _git(root, "merge-base", "HEAD", ref)
        if rc:
            raise Refused(f"the base commit could not be read (git merge-base HEAD {ref} failed)")
        return out.strip()
    rc, out = _git(root, "rev-parse", "--verify", "-q", "HEAD")
    if rc:
        if rec:
            raise Refused("the goal worktree has no readable HEAD")
        return None
    return out.strip()


def _is_new_test_file(name):
    leaf = pathlib.PurePosixPath(name).name
    return (leaf.startswith("test_") and leaf.endswith(".py")) or leaf.endswith("_test.py") \
        or ".test." in leaf or ".spec." in leaf


def _changed_from(root, base_sha):
    rc1, tracked = _git(root, "diff", "--name-status", "--no-renames", "-z", base_sha)
    rc2, untracked = _git(root, "ls-files", "--others", "--exclude-standard", "-z")
    if rc1 or rc2:
        raise Refused("the changes from base could not be read")
    fields = tracked.split("\0")
    changed = [(fields[i], fields[i + 1]) for i in range(0, len(fields) - 1, 2)]
    return changed + [("A", n) for n in untracked.split("\0") if n]


def modified_paths(root, sdlc_name, base_sha):
    """Every path already differing from `base_sha`, bookkeeping aside: what a person changed before the run."""
    return sorted({n for _, n in _changed_from(root, base_sha)
                   if not n.startswith(sdlc_name + "/") and "__pycache__" not in n and ".pytest_cache" not in n})


def production_changes(root, sdlc_name, base_sha):
    """The paths changed from `base_sha` (committed, staged, unstaged, untracked) that make a run not a "before" run."""
    changed = _changed_from(root, base_sha)
    shared, docs_only = _load("affected_tests")._SHARED, _load("red_green").docs_only
    bad = []
    for status, name in changed:
        parts = pathlib.PurePosixPath(name).parts
        if name.startswith(sdlc_name + "/") or parts[-1] == ".gitignore" or "__pycache__" in parts or ".pytest_cache" in parts:
            continue
        if not shared.search(name) and (docs_only([name]) or (status == "A" and _is_new_test_file(name))):
            continue
        bad.append(name)
    return sorted(set(bad))


def _require_unchanged(root, sdlc_name, base_sha):
    bad = production_changes(root, sdlc_name, base_sha)
    if not bad:
        return
    raise Refused("files changed from base %s, so this is not a before run: %s. If a verify run rewrote a tracked "
                  "file, check `git diff -- <file>` and, only if you did not edit it, `git checkout -- <file>` restores it; if a file is test output (such as coverage.xml), add it "
                  "to .gitignore or delete it; otherwise set the change aside (commit it to another branch or move it "
                  "out), record, then bring it back" % (base_sha[:12], ", ".join(bad[:5])))


def exit_reading(returncode):
    """How the runner reads an exit status it will not accept as a baseline (#2333); '' for one it accepts.

    `signal`: a NEGATIVE return code, which only a process killed directly by a signal produces (POSIX).
    `signal-or-exit`: 128 < code < 128+NSIG, which is what a shell reports for a child killed by signal N AND what a
    process that simply exits with that code (a failure count, `exit 137`) returns; the runner cannot tell the two
    apart, so it says so. `not-run`: 126/127. The set of codes is unchanged from #2320."""
    if returncode < 0:
        return "signal"
    if 128 < returncode < 128 + signal.NSIG:
        return "signal-or-exit"
    if returncode in (126, 127):
        return "not-run"
    return ""


def unfinished(returncode, guarded):
    """'' when the run is a baseline (it finished, green or red), else what stopped it from being one."""
    result = getattr(guarded, "result", None)
    outcome = getattr(result, "outcome", None)
    if outcome is not None and outcome not in ("ok", "failed"):
        return "the verify command did not finish (%s)" % outcome
    reading = exit_reading(returncode)
    if reading == "signal":
        return ("the verify command was killed by signal %d (exit %d): the process itself died from a signal, so "
                "it did not run to completion" % (-returncode, returncode))
    if reading == "signal-or-exit":
        n = returncode - 128
        return ("the verify command exited %d, which is above 128: a shell reports a child killed by signal %d as "
                "128+%d, and the runner cannot tell that from a normal exit with code %d, so it did not count it as a "
                "finished run. If it was killed, rerun it; if the runner exits with a failure count, make it exit 1 "
                "on failures" % (returncode, n, n, returncode))
    if reading == "not-run":
        return "the verify command did not run to completion (exit %s)" % returncode
    return ""


def _prove(sdlc_dir, goal, root, files=None):
    try:
        return _load("loop").before_run_proving(sdlc_dir, goal, str(root), files)
    except (OSError, ValueError) as exc:
        raise Refused(str(exc)) from None


def _failing(done):
    ids, why = _load("known_flakes").parse_failures("\n".join(done["outputs"]))
    if done["proc"].returncode == 0:
        return [], True
    return ids, why is None


def _declared(sdlc_dir, goal):
    state = _load("state")
    return state.declared_verify_commands(goal, state.load_config(sdlc_dir), sdlc_dir)


def _same_commands(sdlc_dir, root, recorded, declared):
    """#2341: whether the recorded verify commands are the declared ones. The copy that travels on the goal branch has
    its machine-local paths scrubbed, so two lists that differ only in such a path count as the same command; any other
    difference does not."""
    if recorded == declared:
        return True
    ap = _load("artifact_paths")
    roots = (root, pathlib.Path(sdlc_dir).resolve().parent)
    canon = lambda v: ap.scrub_text(json.dumps(v, sort_keys=True), roots)[0]      # noqa: E731
    return canon(recorded) == canon(declared)


def _context(sdlc_dir, goal):
    stem, work = stem_of(goal), _load("work")
    root = pathlib.Path(work.root(sdlc_dir, stem))
    return stem, root, work._record(sdlc_dir, stem), work


def _plan_sha(sdlc_dir, stem, root, work):
    """The plan's digest AFTER the evidence scrub (#2341): the copy that comes back from the goal branch is scrubbed,
    and scrubbing is idempotent, so both give the same value."""
    plan = work.verification_plan(sdlc_dir, stem, root)
    if plan is None:
        return None
    text = pathlib.Path(plan).read_bytes().decode("utf-8")
    scrubbed = _load("artifact_paths").scrub_text(text, (pathlib.Path(sdlc_dir).resolve().parent, root))[0]
    return hashlib.sha256(scrubbed.encode("utf-8")).hexdigest()


def _same_plan(sdlc_dir, root, stem, work, recorded):
    """Whether the plan is the one the before run saw. A row written before the scrubbed digest holds the raw one."""
    if _plan_sha(sdlc_dir, stem, root, work) == recorded:
        return True
    plan = work.verification_plan(sdlc_dir, stem, root)
    return plan is not None and _load("red_green").digest(plan) == recorded


def start_command(sdlc_dir, goal):
    """The one command that makes the goal's work record (and worktree), runnable as printed (#2442)."""
    work_py = _HERE / "work.py"
    return f'python3 {shlex.quote(str(work_py))} start {shlex.quote(str(sdlc_dir))} {shlex.quote(str(goal))}'


def _require_work_record(sdlc_dir, goal, stem, root, rec, work):
    """#2442: with `work.enabled` on, a goal that has no work record, and no worktree on disk that `work.root` could
    recover, has no base. The run would then be a full suite taken from the shared checkout, and affected-only
    selection could not apply ("the goal's base is not a feature branch"). Refuse and name the command that makes it.
    Work off keeps the old behaviour: there the project root is the right place and the base is HEAD."""
    if rec or not work.enabled(_load("state").load_config(sdlc_dir)):
        return
    if pathlib.Path(root).resolve() != pathlib.Path(work.project_root(sdlc_dir)).resolve():
        return                                          # a goal worktree exists on disk, record lost: it is the place
    if _git(root, "rev-parse", "--git-dir")[0]:
        return                                          # no git: `work.py start` cannot work; the typed no-git row applies
    plain = work.conventional_path_problem(sdlc_dir, goal)         # #2443: a directory there that is not a worktree
    raise Refused((f"{plain}, so it was not used as the goal's worktree. " if plain else "")
                  + f"goal {stem} has no work record, so it has no base and the before run would be a full suite in the "
                  f"shared checkout. Make the record first: `{start_command(sdlc_dir, goal)}` (add `--session-pid "
                  f'"$PPID"` as the loop does), then run this again')


def record(sdlc_dir, goal, cannot_run=None):
    """Run (or classify) and append one row. -> the row. Raises Refused; nothing is written then."""
    stem, root, rec, work = _context(sdlc_dir, goal)
    _require_work_record(sdlc_dir, goal, stem, root, rec, work)
    sdlc_name = pathlib.Path(sdlc_dir).name
    base_sha = _base(root, rec)
    row = {"goal": stem, "at": time.time(), "base_sha": base_sha}
    if base_sha is None:
        row.update(status="not-applicable", kind="no-git", reason="no git history to pin a base commit")
        return _append(sdlc_dir, stem, row)
    _require_unchanged(root, sdlc_name, base_sha)
    before = modified_paths(root, sdlc_name, base_sha)
    try:
        commands = _declared(sdlc_dir, goal)
        row["plan_sha256"] = _plan_sha(sdlc_dir, stem, root, work)
    except (OSError, ValueError) as exc:
        raise Refused(str(exc)) from None
    row["commands"] = commands
    if not commands:
        row.update(status="not-applicable", kind="no-verify-command", reason="no verify command is declared")
        return _append(sdlc_dir, stem, row)
    done = _prove(sdlc_dir, goal, root)
    code = done["proc"].returncode
    # The tree was clean at base just above, so every change seen now is the run's own. Computed here, never passed in.
    row.update(trust=done["trust"], selection=done["selection"], selection_reason=done.get("selection_reason"), exit=code,
               touched=production_changes(root, sdlc_name, base_sha), modified_before=before)
    why = unfinished(code, done["guarded"])
    if why and exit_reading(code) and not why.startswith("the verify command did not finish"):
        row["exit_reading"] = exit_reading(code)             # not when a timeout/guard stop is what ended the run
    if why:
        if not str(cannot_run or "").strip():
            raise Refused(why + '. Fix that, or if it cannot be fixed here record why with `--cannot-run "<why>"`')
        row.update(status="not-applicable", kind="run-failed", reason=cannot_run.strip(), error=why)
        return _append(sdlc_dir, stem, row)
    ids, complete = _failing(done)
    row.update(status="ran", failing=ids, failing_complete=complete,
               tail="\n".join(done["outputs"]).strip().splitlines()[-5:])
    return _append(sdlc_dir, stem, row)


def _append(sdlc_dir, stem, row):
    target = path(sdlc_dir, stem)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, sort_keys=True) + "\n")
    return row


def latest(sdlc_dir, goal):
    """The newest row by `at`, or None when there is none. An unreadable file raises."""
    target = path(sdlc_dir, goal)
    if not target.exists():
        return None
    rows = [json.loads(x) for x in target.read_text(encoding="utf-8").splitlines() if x.strip()]
    return max(rows, key=lambda r: r.get("at", 0)) if rows else None


def problem(sdlc_dir, goal):
    """'' when the recorded before run is usable at implement start, else why not."""
    stem, root, _rec, work = _context(sdlc_dir, goal)
    row = latest(sdlc_dir, stem)
    if row is None:
        return "no before run is recorded"
    status, kind = row.get("status"), row.get("kind")
    if row.get("goal") != stem or not (
            (status == "ran" and isinstance(row.get("exit"), int))
            or (status == "not-applicable" and kind in NOT_APPLICABLE)):
        return "the recorded before run is malformed or belongs to another goal"
    if kind == "no-git":
        return "the record says there is no git history, but there is" \
            if _git(root, "rev-parse", "--verify", "-q", "HEAD")[0] == 0 else ""
    sha = row.get("base_sha")
    if not isinstance(sha, str) or _git(root, "merge-base", "--is-ancestor", sha, "HEAD")[0]:
        return "the recorded base commit is not in this branch's history"
    if not _same_commands(sdlc_dir, root, row.get("commands"), _declared(sdlc_dir, goal)):   # also the end of a true `no-verify-command`
        return "the verify command changed since the before run"
    if row.get("selection") and not _same_plan(sdlc_dir, root, stem, work, row.get("plan_sha256")):
        return "the plan changed since the before run, so its affected selection may be stale"
    return ""


def compare(sdlc_dir, goal):
    """Re-run what the before run ran. -> (exit code, lines): 1 newly failing, 3 cannot tell, 0 no new failure."""
    stem, root, _rec, _work = _context(sdlc_dir, goal)
    _load("evidence_store").restore_noted(sdlc_dir, stem)
    row = latest(sdlc_dir, stem)
    if row is None:
        raise Refused(f"no before run is recorded for goal {stem}")
    if row.get("status") != "ran":
        return 0, [f"nothing to compare: the before run is not applicable ({row.get('kind')}: {row.get('reason')})"]
    if not _same_commands(sdlc_dir, root, row.get("commands"), _declared(sdlc_dir, goal)):
        raise Refused("the verify command changed since the before run, so the two runs are not comparable")
    done = _prove(sdlc_dir, goal, root, row.get("selection") or [])
    code = done["proc"].returncode
    head = "compared with the before run at %s: exit %s before, %s now" % (
        str(row.get("base_sha"))[:12], row.get("exit"), code)
    why = unfinished(code, done["guarded"])
    if why:
        return 3, [head, "cannot tell: " + why]
    now, complete = _failing(done)
    before = row.get("failing") or []
    if code and row.get("exit") == 0:
        return 1, [head, "regressed: the command was green before"] + ["newly failing: " + n for n in now]
    both = complete and row.get("failing_complete")
    new = sorted(set(now) - set(before)) if row.get("failing_complete") else []
    fixed = sorted(set(before) - set(now)) if complete else []
    head += ", %d newly failing, %d fixed" % (len(new), len(fixed))
    lines = [head] + ["newly failing: " + n for n in new] + ["fixed: " + n for n in fixed]
    if new:
        return 1, lines
    if code and not both:
        return 3, lines + ["cannot tell: both runs are red and the failing ids could not all be read"]
    return 0, lines


_USAGE = ('usage: before_run.py record <sdlc_dir> <goal> [--cannot-run "<why>"]\n'
          "       before_run.py compare <sdlc_dir> <goal>")


def main(argv):
    if any(a in ("-h", "--help") for a in argv[1:2]):
        print(_USAGE)
        return 0
    rest, cannot = argv[1:], None
    if "--cannot-run" in rest:
        i = rest.index("--cannot-run")
        cannot = rest[i + 1] if i + 1 < len(rest) else ""
        rest = rest[:i] + rest[i + 2:]
    if len(rest) != 3 or rest[0] not in ("record", "compare") or (cannot is not None and rest[0] != "record"):
        print(_USAGE, file=sys.stderr)
        return 2
    verb, sdlc_dir, goal = rest
    try:
        if verb == "compare":
            code, lines = compare(sdlc_dir, goal)
            print("\n".join(lines))
            return code
        row = record(sdlc_dir, goal, cannot)
    except Refused as exc:
        print(f"before_run.py: REFUSED: {exc}", file=sys.stderr)
        return 2
    if row["status"] != "ran":
        print(f"BEFORE-RUN not applicable ({row['kind']}): {row['reason']}")
        return 0
    print("BEFORE-RUN recorded at %s: exit %s, %d failing id(s)%s%s" % (
        row["base_sha"][:12], row["exit"], len(row["failing"]),
        "" if row["failing_complete"] else " (not all could be read)",
        ", affected selection of %d file(s)" % len(row["selection"]) if row["selection"] else ""))
    if not row["selection"] and row.get("selection_reason"):
        print("BEFORE-RUN ran the full verify command, not a selection: %s" % row["selection_reason"])
    if row["touched"]:
        print("BEFORE-RUN the run changed: %s. Check `git diff -- <file>` first: restore a tracked file with "
              "`git checkout -- <file>` only if you did not edit it yourself (a file someone edited while the run "
              "was going lands here too); delete or .gitignore the rest" % ", ".join(row["touched"]))
    if row.get("modified_before"):
        print("BEFORE-RUN already modified before the run, not the run's change, leave alone: %s"
              % ", ".join(row["modified_before"][:10]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
