#!/usr/bin/env python3
"""Durable goal evidence (#2294): the witness (red) journal and the phase record, kept on the goal branch.

WHY. `.sdlc/state/` is container-local and git-ignored. A cloud container is deleted with its session, so a
goal resumed in a fresh container had no record of phases that really ran, and `phase_report start review` and
`work.py merge` refused it. Plans already survive (a `sigma:plan-copy` comment); these two files did not.

#2320 adds a third, the before run (`before_run.py`), kept the same way.

WHAT. `persist` (called by `work.py commit`, before `git add -A`) copies the local files into the goal's
WORKTREE at `.sdlc/evidence/goals/<stem>/` with a `MANIFEST.json` of sha256 digests, so the commit carries them
to the pushed goal branch. `restore` (called by the review-start and phase-record gates) reads them back from the
goal branch with `git show`, verifies every digest, and writes a local file ONLY when that file is absent or
empty. It never overwrites and never merges into a local record, so a restore cannot rewrite history that a
container still holds.

FAIL CLOSED. A missing manifest, a digest mismatch, an unreadable file or an ambiguous branch restores NOTHING and
returns a typed reason; the caller's gate then refuses exactly as before. Nothing here can make a goal with no
real evidence pass: restored rows are judged by the same checks as local ones (a witness row still has to match
the current test bytes and precede the observed green).

WHAT IT DOES NOT PROVE. The digests detect corruption and a half-written copy; they do not stop someone with
write access to the goal branch from committing a forged journal, exactly as a local file can be forged today.

SHADOWING. `.sdlc` is resolved to an absolute path. When it sits inside a LINKED git worktree (not the main
checkout) both verbs refuse with `worktree_sdlc`, rather than write the evidence into a directory the next
container will not read (onshot-ai#5768).

GROWTH. One directory per goal, three files, each capped at MAX_BYTES; a larger file is not copied and the note says
so. Nothing prunes merged goals' directories: the lever is `git rm -r .sdlc/evidence/goals/<stem>` in an ordinary
commit. At 100x goals that is 100x ~3 files; not measured.

HOST-AGNOSTIC: Sigma's own Python and git only, no host hook.
"""
import hashlib
import json
import pathlib
import subprocess

_HERE = pathlib.Path(__file__).resolve().parent
EVIDENCE_DIR = ".sdlc/evidence/goals"
MANIFEST = "MANIFEST.json"
MAX_BYTES = 2 * 1024 * 1024
#: stored name -> (module, function) that gives the local path
FILES = {"witness.jsonl": "witness", "phase-log.jsonl": "actionlog", "before-run.jsonl": "before_run"}

# Typed reasons (the first word of every refusal string).
WORKTREE_SDLC = "worktree_sdlc"
NO_EVIDENCE = "no_durable_evidence"
BAD_DIGEST = "digest_mismatch"
NOT_RESTORED = "not_restored"


def _load(name):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, _HERE / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _stem(goal):
    s = pathlib.Path(str(goal)).stem if str(goal).endswith(".md") else str(goal)
    s = s.replace("/", "_").replace("..", "_")
    return s


def _local_path(sdlc_dir, goal, name):
    stem = _stem(goal)
    bad = _load("state").unsafe_goal_reason(stem)
    if bad:
        raise ValueError(f"unsafe goal {goal!r}: {bad}")
    if name == "witness.jsonl":
        return _load("witness").path(sdlc_dir, stem)
    if name == "before-run.jsonl":
        return _load("before_run").path(sdlc_dir, stem)
    return pathlib.Path(sdlc_dir) / "state" / "log" / f"{stem}.jsonl"


def _git(cwd, *args):
    p = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, timeout=60)
    return p.returncode, p.stdout


def shadow_reason(sdlc_dir):
    """`worktree_sdlc: ...` when `sdlc_dir` sits inside a linked worktree, else ''. Unknown (not a repo, git
    missing) reads as not shadowed: this guard names a known hazard, it does not demand a repository."""
    root = pathlib.Path(sdlc_dir).resolve().parent
    try:
        rc1, gitdir = _git(root, "rev-parse", "--absolute-git-dir")
        rc2, common = _git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")
    except (OSError, subprocess.SubprocessError):
        return ""
    if rc1 or rc2:
        return ""
    if pathlib.Path(gitdir.decode().strip()).resolve() != pathlib.Path(common.decode().strip()).resolve():
        return ("%s: %s is inside a linked git worktree (%s), not the main checkout; evidence written here would be "
                "lost with the worktree. Pass the main checkout's absolute .sdlc path." % (
                    WORKTREE_SDLC, pathlib.Path(sdlc_dir).resolve(), root))
    return ""


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def persist(sdlc_dir, goal, worktree):
    """Copy the local evidence into `worktree`'s `.sdlc/evidence/goals/<stem>/`. -> (note, refusal).

    `refusal` is non-empty only for the shadow hazard. Otherwise best-effort: a file already carried by the
    worktree copy is extended with the local rows it lacks (both are append-only, exact-line union), so a fresh
    container's partial journal never shrinks what the branch holds."""
    reason = shadow_reason(sdlc_dir)
    if reason:
        return "", reason
    stem = _stem(goal)
    target = pathlib.Path(worktree) / EVIDENCE_DIR / stem
    files, notes = {}, []
    for name in FILES:
        local = _local_path(sdlc_dir, stem, name)
        try:
            mine = local.read_bytes() if local.exists() else b""
        except OSError:
            mine = b""
        dest = target / name
        try:
            kept = dest.read_bytes() if dest.exists() else b""
        except OSError:
            kept = b""
        if not mine and not kept:
            continue
        have = kept.splitlines()
        seen = set(have)
        lines = list(have) + [l for l in mine.splitlines() if l.strip() and l not in seen]
        data = b"\n".join(lines) + b"\n"
        if len(data) > MAX_BYTES:
            notes.append("%s not copied: %d bytes is over the %d cap" % (name, len(data), MAX_BYTES))
            continue
        try:
            target.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        except OSError as exc:
            notes.append("%s not copied: %s" % (name, exc))
            continue
        files[name] = {"sha256": _sha(data), "bytes": len(data), "lines": len(lines)}
    if not files:
        return "; ".join(notes), ""
    try:
        (target / MANIFEST).write_text(json.dumps({"goal": stem, "files": files}, indent=2, sort_keys=True) + "\n",
                                       encoding="utf-8")
    except OSError as exc:
        notes.append("manifest not written: %s" % exc)
    try:
        rc, _ = _git(worktree, "check-ignore", "-q", "--", f"{EVIDENCE_DIR}/{stem}/{MANIFEST}")
    except (OSError, subprocess.SubprocessError):
        rc = 1
    if rc == 0:
        notes.append("NOT DURABLE: %s is git-ignored in this repository, so `git add -A` will not carry the "
                     "evidence; un-ignore it" % EVIDENCE_DIR)
    return "; ".join(["evidence copied: " + ", ".join(sorted(files))] + notes), ""


def _candidate_revs(sdlc_dir, goal):
    stem = _stem(goal)
    revs = []
    try:
        rec = _load("work")._record(sdlc_dir, stem)
    except Exception:                   # noqa: BLE001 - no record is the fresh-container case
        rec = None
    if rec and rec.get("branch"):
        revs += ["origin/" + rec["branch"], rec["branch"]]
    else:
        revs += ["origin/sdlc/" + stem, "sdlc/" + stem]
    return revs


def branch_copy(sdlc_dir, goal, name):
    """#2320: the goal branch's copy of evidence file `name`, digest verified, or None. Writes NOTHING, and reads
    the branch even when the local file is non-empty (which `restore` leaves alone). Raises when git cannot run."""
    stem = _stem(goal)
    if shadow_reason(sdlc_dir):
        return None
    root = pathlib.Path(sdlc_dir).resolve().parent
    for rev in _candidate_revs(sdlc_dir, stem):
        base = f"{rev}:{EVIDENCE_DIR}/{stem}"
        rc, raw = _git(root, "show", f"{base}/{MANIFEST}")
        if rc:
            continue
        entry = (json.loads(raw.decode("utf-8")).get("files") or {}).get(name)
        if not isinstance(entry, dict):
            continue
        rc, data = _git(root, "show", f"{base}/{name}")
        if not rc and _sha(data) == entry.get("sha256") and len(data) <= MAX_BYTES:
            return data
    return None


def restore(sdlc_dir, goal, revs=None):
    """Restore absent local evidence from the goal branch. -> (restored_names, reason).

    `reason` is '' when nothing needed restoring or all of it was restored; otherwise a typed string and NOTHING
    was written for the failing file. Never raises."""
    try:
        return _restore(sdlc_dir, goal, revs)
    except Exception as exc:            # noqa: BLE001 - a restore failure is a reason, never a pass
        return [], "%s: %s" % (NOT_RESTORED, exc)


def _restore(sdlc_dir, goal, revs):
    stem = _stem(goal)
    missing = [n for n in FILES if _empty(_local_path(sdlc_dir, stem, n))]
    if not missing:
        return [], ""
    reason = shadow_reason(sdlc_dir)
    if reason:
        return [], reason
    root = pathlib.Path(sdlc_dir).resolve().parent
    why = "%s: no goal branch carries .sdlc/evidence/goals/%s" % (NO_EVIDENCE, stem)
    for rev in (revs or _candidate_revs(sdlc_dir, stem)):
        base = f"{rev}:{EVIDENCE_DIR}/{stem}"
        rc, raw = _git(root, "show", f"{base}/{MANIFEST}")
        if rc:
            continue
        try:
            files = json.loads(raw.decode("utf-8")).get("files") or {}
        except ValueError:
            return [], "%s: manifest on %s is not valid JSON" % (BAD_DIGEST, rev)
        got, staged = [], {}
        for name in missing:
            entry = files.get(name)
            if not isinstance(entry, dict):
                continue
            rc, data = _git(root, "show", f"{base}/{name}")
            if rc or _sha(data) != entry.get("sha256") or len(data) > MAX_BYTES:
                return [], "%s: %s on %s does not match its manifest digest; nothing restored" % (BAD_DIGEST, name, rev)
            staged[name] = data
        for name, data in staged.items():
            dest = _local_path(sdlc_dir, stem, name)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            got.append(name)
        if got:
            return got, ""
        why = "%s: %s carries no copy of %s" % (NO_EVIDENCE, rev, ", ".join(missing))
    return [], why


def _empty(path):
    try:
        return pathlib.Path(path).stat().st_size == 0
    except OSError:
        return True
