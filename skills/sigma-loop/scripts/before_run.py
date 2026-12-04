#!/usr/bin/env python3
"""The "before" run (#2320): the affected tests run on the UNCHANGED code, recorded before implement starts.

    before_run.py record  <sdlc> <goal> [--cannot-run "<why>"]
    before_run.py compare <sdlc> <goal>

`phase_report.py start implement` refuses without this record when `gates.phase_record` and `action_log.enabled` are
on (`phase_gate.start_refusal`), so a skipped before run is found before code is written, not at review.

SELECTION (`affected_tests.planned_files`, #2321's own map reading and feature group): the files the plan's `## Tests`
and `## Test map` name, plus the unit's group, that exist at the base commit. Whole files run, not the named nodes: a
planned node may not exist yet. Base is the merge base with the goal's recorded base, else HEAD with no work record.

REJECTED, nothing recorded: any change from the base, before or after the run, other than `.sdlc/`, `.gitignore`,
documentation and NEWLY ADDED test files; the git-local operator grant is missing (unless recorded, below).

TYPED not-applicable kinds, decided here, never by the caller: `no-git`, `no-existing-tests`, `unsupported-runner`
(only non-pytest test files exist), and `run-failed` (`--cannot-run "<why>"`, accepted only after the run was
attempted and failed; the error is stored beside the reason), and `no-operator-grant` (`--cannot-run`, accepted only
when the git-local grant is absent; no test ran). The environment approval of the verify command does NOT cover
this run, so a cloud container holding only that approval records `no-operator-grant`, not a before run.

The record is `<sdlc>/state/before/<goal>.jsonl`, one row per run; `evidence_store` (#2294) carries it on the goal
branch, so it survives a fresh container once `work.py commit` has been run AND pushed, not before.

LIMITS. The selection is what the plan declares, not computed from imports: a plan naming only new test files records
`no-existing-tests`. Runner (non-pytest) tests are listed as `not_run`. `compare` is a command to run, not a gate.
Documentation is judged by `red_green.docs_only` (a `.md` file counts as documentation even where it is product). With
no work record, a change already COMMITTED is not seen (the base is HEAD), and an earlier goal's uncommitted work
refuses the run until it is committed. The row is a local file an agent could
write by hand, like every other phase record. The run does not go through the resource guard (nor does `loop.py red`).

HOST-AGNOSTIC: Sigma's own Python and git; no host hook.
"""
import collections
import importlib.util
import json
import os
import pathlib
import subprocess
import sys
import time

_HERE = pathlib.Path(__file__).resolve().parent

NOT_APPLICABLE = ("no-git", "no-existing-tests", "unsupported-runner", "run-failed", "no-operator-grant")
_OUTPUT_BYTES = 4 * 1024 * 1024
_Proc = collections.namedtuple("_Proc", "returncode stdout")


def _load(name):
    spec = importlib.util.spec_from_file_location(name, _HERE / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class Refused(Exception):
    """Nothing was recorded; the message says why."""


class RunFailed(Exception):
    """The tests could not be run at all (as opposed to running and failing)."""


def stem_of(goal):
    s = pathlib.Path(str(goal)).stem if str(goal).endswith(".md") else str(goal)
    bad = _load("state").unsafe_goal_reason(s)
    if bad:
        raise Refused(f"unsafe goal {goal!r}: {bad}")
    return s


def path(sdlc_dir, goal):
    return pathlib.Path(sdlc_dir) / "state" / "before" / f"{stem_of(goal)}.jsonl"


def command(sdlc_dir, goal):
    return f'python3 "${{CLAUDE_SKILL_DIR}}/scripts/before_run.py" record {sdlc_dir} {goal}'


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


def production_changes(root, sdlc_name, base_sha):
    """The paths changed from `base_sha` (committed, staged, unstaged, untracked) that make a run not a "before" run."""
    rc1, tracked = _git(root, "diff", "--name-status", "--no-renames", "-z", base_sha)
    rc2, untracked = _git(root, "ls-files", "--others", "--exclude-standard", "-z")
    if rc1 or rc2:
        raise Refused("the changes from base could not be read")
    fields = tracked.split("\0")
    changed = [(fields[i], fields[i + 1]) for i in range(0, len(fields) - 1, 2)]
    changed += [("A", n) for n in untracked.split("\0") if n]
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


def _require_unchanged(root, sdlc_name, base_sha, after_run=False):
    bad = production_changes(root, sdlc_name, base_sha)
    if not bad:
        return
    names = ", ".join(bad[:5])
    if after_run:
        raise Refused("the test run itself created or changed %s, so files changed from base %s and nothing was "
                      "recorded. If it is test output (such as coverage.xml), add it to .gitignore or delete it, "
                      "then record again" % (names, base_sha[:12]))
    raise Refused("files changed from base %s, so this is not a before run: %s. If it is test output (such as "
                  "coverage.xml), add it to .gitignore or delete it; otherwise set the change aside (commit it to "
                  "another branch or move it out), record, then bring it back" % (base_sha[:12], names))


def _granted(root):
    """The operator's git-local grant only. The environment approval is documented to cover `loop.py verify` and
    `loop.py red` and nothing else, so this module never asks it (widening it is the owner's decision)."""
    return _load("shell_policy").repository_shell_commands_allowed(root)


def run_tests(root, files, config):
    """-> (exit code, {node: passed|failed|error|xfail|xpass|not-reported}, [files that hold no test]). A helper,
    `__init__.py` or `conftest.py` is returned as holding no test instead of failing the selection. The inherited
    PYTEST_ADDOPTS is dropped: it could break or narrow the run. Raises RunFailed."""
    bounded, rg = _load("bounded_run"), _load("red_green")
    minutes = ((config or {}).get("verify") or {}).get("timeout_minutes")
    budget = (minutes if isinstance(minutes, int) and not isinstance(minutes, bool) and 1 <= minutes <= 1440
              else 60) * 60
    env = {**os.environ, "COLUMNS": rg.WIDE_COLUMNS}
    env.pop("PYTEST_ADDOPTS", None)

    def run(argv):
        done = bounded.run_group(argv, root, min(budget, bounded.MAX_SECONDS), shell=False, merge=True,
                                 tail_bytes=_OUTPUT_BYTES, env=bounded.unattended_env(env))
        if done.outcome not in ("ok", "failed") or done.code is None:
            raise RunFailed("%s: %s" % (done.outcome, done.detail or "no exit status"))
        return _Proc(done.code, done.out or "")

    nodes, tested = [], []
    try:
        python = _load("goal_python").resolve(root, budget=budget).path
        pytest = [python, "-m", "pytest", "--color=no", "--rootdir=" + str(root)]
        found = run(pytest + ["--collect-only", "-q", *files])
        if found.returncode not in (0, 5):
            raise RunFailed("pytest collection exited %s: %s" % (found.returncode, found.stdout[-400:]))
        nodes = sorted({x.strip() for x in found.stdout.splitlines() if "::" in x and rg._selected(x.strip(), files)})
        if found.returncode == 0 and not nodes:      # e.g. an ini `-q` that turns the ids into counts
            raise RunFailed("pytest collected tests but printed no node ids: %s" % found.stdout[-400:])
        tested = [f for f in files if any(rg._selected(n, [f]) for n in nodes)]
        empty = sorted(set(files) - set(tested))
        if not tested:
            return 0, {}, empty
        proc = run(pytest + ["-q", "-rA", "--tb=no", *tested])
    except (OSError, ValueError) as exc:
        raise RunFailed(str(exc)) from None
    if proc.returncode not in (0, 1):
        raise RunFailed("pytest exited %s: %s" % (proc.returncode, proc.stdout[-400:]))
    summary = proc.stdout.rsplit("short test summary info", 1)[-1]
    outcomes = {n: "not-reported" for n in nodes}             # a skipped node has no node id in the summary
    words = {"PASSED": "passed", "FAILED": "failed", "ERROR": "error", "XFAIL": "xfail", "XPASS": "xpass"}
    for line in summary.splitlines():
        word, _, rest = line.partition(" ")
        if word in words:
            node = rest if rest in outcomes else rest.partition(" - ")[0].strip()
            if node in outcomes and outcomes[node] != "failed":
                outcomes[node] = words[word]
    return proc.returncode, outcomes, empty


def _context(sdlc_dir, goal):
    stem, work = stem_of(goal), _load("work")
    root = pathlib.Path(work.root(sdlc_dir, stem))
    return stem, root, work._record(sdlc_dir, stem), work


def record(sdlc_dir, goal, cannot_run=None):
    """Run (or classify) and append one row. -> the row. Raises Refused / RunFailed; nothing is written then."""
    stem, root, rec, work = _context(sdlc_dir, goal)
    config = _load("state").load_config(sdlc_dir)
    sdlc_name = pathlib.Path(sdlc_dir).name
    try:
        plan = work.verification_plan(sdlc_dir, stem, root)
    except ValueError as exc:
        raise Refused(str(exc)) from None
    if plan is None:
        raise Refused(f"no plan for goal {stem}; the selection comes from its `## Tests` / `## Test map`")
    base_sha = _base(root, rec)
    row = {"goal": stem, "at": time.time(), "base_sha": base_sha,
           "plan_sha256": _load("red_green").digest(plan), "selection": [], "not_run": []}
    if base_sha is None:
        row.update(status="not-applicable", kind="no-git", reason="no git history to pin a base commit")
        return _append(sdlc_dir, stem, row)
    _require_unchanged(root, sdlc_name, base_sha)
    affected = _load("affected_tests")
    named = affected.planned_files(pathlib.Path(plan).read_text(encoding="utf-8"), root, sdlc_name,
                                   (rec or {}).get("base"))
    existing = [n for n in named if _git(root, "cat-file", "-e", f"{base_sha}:{n}")[0] == 0]
    row["selection"] = [n for n in existing if n.endswith(".py")]
    row["not_run"] = [n for n in existing if not n.endswith(".py")]
    if not row["selection"]:
        kind = "unsupported-runner" if row["not_run"] else "no-existing-tests"
        row.update(status="not-applicable", kind=kind,
                   reason="no existing %s test file is named by the plan or its feature group"
                          % ("pytest" if row["not_run"] else "pytest or runner"))
        return _append(sdlc_dir, stem, row)
    if not _granted(root):
        refusal = _load("shell_policy").refusal_message()
        if not str(cannot_run or "").strip():
            raise Refused(refusal + '. If this environment cannot have that grant, record it with `--cannot-run '
                          '"<why>"` (kept as `no-operator-grant`: no test ran)')
        row.update(status="not-applicable", kind="no-operator-grant", reason=cannot_run.strip(), error=refusal)
        return _append(sdlc_dir, stem, row)
    try:
        code, outcomes, empty = run_tests(root, row["selection"], config)
    except RunFailed as exc:
        if not str(cannot_run or "").strip():
            raise
        _require_unchanged(root, sdlc_name, base_sha, after_run=True)
        row.update(status="not-applicable", kind="run-failed", reason=cannot_run.strip(), error=str(exc)[:2000])
        return _append(sdlc_dir, stem, row)
    _require_unchanged(root, sdlc_name, base_sha, after_run=True)   # a run that edits the tree proves nothing
    row["selection"] = [n for n in row["selection"] if n not in empty]
    row["not_run"] = sorted(row["not_run"] + empty)
    if not row["selection"]:
        row.update(status="not-applicable", kind="no-existing-tests",
                   reason="the planned existing files hold no test")
        return _append(sdlc_dir, stem, row)
    row.update(status="ran", exit=code, outcomes=outcomes)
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
    status = row.get("status")
    if row.get("goal") != stem or not (
            (status == "ran" and isinstance(row.get("outcomes"), dict) and row["outcomes"])
            or (status == "not-applicable" and row.get("kind") in NOT_APPLICABLE)):
        return "the recorded before run is malformed or belongs to another goal"
    if row.get("kind") != "no-git":
        sha = row.get("base_sha")
        if not isinstance(sha, str) or _git(root, "merge-base", "--is-ancestor", sha, "HEAD")[0]:
            return "the recorded base commit is not in this branch's history"
    elif _git(root, "rev-parse", "--verify", "-q", "HEAD")[0] == 0:
        return "the record says there is no git history, but there is"
    plan = work.verification_plan(sdlc_dir, stem, root)
    if plan is None or _load("red_green").digest(plan) != row.get("plan_sha256"):
        return "the plan changed since the before run, so its selection may be stale"
    return ""


def compare(sdlc_dir, goal):
    """Re-run the before run's selection. -> (exit code, lines): 1 when a test that passed before no longer does."""
    stem, root, _rec, _work = _context(sdlc_dir, goal)
    _load("evidence_store").restore(sdlc_dir, stem)
    row = latest(sdlc_dir, stem)
    if row is None:
        raise Refused(f"no before run is recorded for goal {stem}")
    if row.get("status") != "ran":
        return 0, [f"nothing to compare: the before run is not applicable ({row.get('kind')}: {row.get('reason')})"]
    config = _load("state").load_config(sdlc_dir)
    if not _granted(root):
        raise Refused(_load("shell_policy").refusal_message())
    present = [n for n in row["selection"] if (root / n).is_file()]
    after = run_tests(root, present, config)[1] if present else {}
    before, good = row["outcomes"], ("passed", "xfail", "xpass")
    regressed, fixed = [], []
    for node, was in sorted(before.items()):
        now = after.get(node, "missing")
        if was in good and now not in good:
            regressed.append(f"regressed: {node} ({was} -> {now})")
        elif was in ("failed", "error") and now in good:
            fixed.append(f"fixed: {node} ({was} -> {now})")
    head = "compared %d test(s) with the before run at %s: %d regressed, %d fixed, %d added" % (
        len(before), str(row.get("base_sha"))[:12], len(regressed), len(fixed), len(set(after) - set(before)))
    return (1 if regressed else 0), [head] + regressed + fixed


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
    except RunFailed as exc:
        print(f"before_run.py: REFUSED: the tests could not be run on the base: {exc}\nbefore_run.py: fix that, or if "
              'it cannot be fixed here record why with `--cannot-run "<why>"`', file=sys.stderr)
        return 2
    if row["status"] != "ran":
        print(f"BEFORE-RUN not applicable ({row['kind']}): {row['reason']}")
        return 0
    counts = collections.Counter(row["outcomes"].values())
    print("BEFORE-RUN recorded at %s: %d file(s), %s%s" % (
        row["base_sha"][:12], len(row["selection"]), ", ".join(f"{v} {k}" for k, v in sorted(counts.items())),
        "; not run: " + ", ".join(row["not_run"]) if row["not_run"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
