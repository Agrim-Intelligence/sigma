#!/usr/bin/env python3
"""Durable goal evidence (#2294): the witness (red) journal and the phase record, kept on the goal branch.

WHY. `.sdlc/state/` is container-local and git-ignored. A cloud container is deleted with its session, so a
goal resumed in a fresh container had no record of phases that really ran, and `phase_report start review` and
`work.py merge` refused it. Plans already survive (a `sigma:plan-copy` comment); these two files did not.

#2320 adds a third, the before run (`before_run.py`), kept the same way.

#2333 adds the goal's PLAN (`plan.md`, from `.sdlc/plans/<goal>*.md`): the review-start gate reads the plan from the
main checkout, so a fresh container with no plan used to read as "nothing to check". The plan is replaced (never
line-unioned) with the local one when there is one, and kept when there is none. Whether a goal HAD a plan is
decided in `phase_gate`, from this manifest, the goal branch's phase log and its tracked plan files.

#2341 NO MACHINE-LOCAL PATH. Everything copied here is committed, so every file passes through
`artifact_paths.scrub_text` first (home paths, this checkout's root, the goal worktree's root). A plan whose exact
bytes are bound elsewhere under `.sdlc/state` (a recorded review) is NOT copied if it holds a leak: rewriting it
would void that record. Scrubbing is idempotent, so the union with an earlier copy stays free of duplicates.

WHAT. `persist` (called by `work.py commit`, before `git add -A`) copies the local files into the goal's
WORKTREE at `.sdlc/evidence/goals/<stem>/` with a `MANIFEST.json` of sha256 digests, so the commit carries them
to the pushed goal branch. `restore` (called by the review-start and phase-record gates) reads them back from the
goal branch with `git show`, verifies every digest, and writes a local file ONLY when that file is absent or
empty. It never overwrites and never merges into a local record, so a restore cannot rewrite history that a
container still holds.

FAIL CLOSED. A missing manifest, a mismatched digest, an unreadable file or an ambiguous branch restores NOTHING and
returns a typed reason; the caller's gate then refuses exactly as before. Nothing here can make a goal with no
real evidence pass: restored rows are judged by the same checks as local ones (a witness row still has to match
the current test bytes and precede the observed green).

WHAT IT DOES NOT PROVE. The digests detect corruption and a half-written copy; they do not stop someone with
write access to the goal branch from committing a forged journal, exactly as a local file can be forged today.

SHADOWING. `.sdlc` is resolved to an absolute path. When it sits inside a LINKED git worktree (not the main
checkout) both verbs refuse with `worktree_sdlc`, rather than write the evidence into a directory the next
container will not read.

GROWTH. One directory per goal, three files, each capped at MAX_BYTES; a larger file is not copied and the note says
so. Nothing prunes merged goals' directories: the lever is `git rm -r .sdlc/evidence/goals/<stem>` in an ordinary
commit. At 100x goals that is 100x ~3 files; not measured.

HOST-AGNOSTIC: Sigma's own Python and git only, no host hook.
"""
import hashlib
import json
import pathlib
import subprocess
import sys

_HERE = pathlib.Path(__file__).resolve().parent
EVIDENCE_DIR = ".sdlc/evidence/goals"
MANIFEST = "MANIFEST.json"
MAX_BYTES = 2 * 1024 * 1024
#: stored name -> (module, function) that gives the local path
FILES = {"witness.jsonl": "witness", "phase-log.jsonl": "actionlog", "before-run.jsonl": "before_run",
         "plan.md": "plans"}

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
    if name == "plan.md":
        return pathlib.Path(sdlc_dir) / "plans" / f"{stem}.md"
    return pathlib.Path(sdlc_dir) / "state" / "log" / f"{stem}.jsonl"


def _git(cwd, *args):
    p = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, timeout=60)
    return p.returncode, p.stdout


class Unreadable(RuntimeError):
    """Git could not say what a goal branch holds. Never the same thing as "it holds nothing"."""


def _commit_of(root, rev):
    """The sha of candidate branch `rev`, or None when there is no such ref (or no repository at all)."""
    if not any((p / ".git").exists() for p in (root, *root.parents)):
        return None
    ref = ("refs/remotes/" if rev.startswith("origin/") else "refs/heads/") + rev
    rc, out = _git(root, "for-each-ref", "--format=%(refname) %(objectname)", ref)
    if rc:
        raise Unreadable("git for-each-ref %s failed (exit %s)" % (ref, rc))
    for line in out.decode("utf-8", "replace").splitlines():
        name, _, sha = line.partition(" ")
        if name == ref:
            return sha
    if (root / ".git" / ref).is_file():             # a broken ref is skipped by for-each-ref with exit 0
        raise Unreadable("%s exists but git cannot read it" % ref)
    return None


def _listed(root, sha, path):
    """The names `git ls-tree` gives for `path` at `sha` ([] when the commit does not carry it)."""
    rc, out = _git(root, "ls-tree", "--name-only", sha, path)
    if rc:
        raise Unreadable("git ls-tree %s %s failed (exit %s)" % (sha[:12], path, rc))
    return out.decode("utf-8", "replace").splitlines()


def _show(root, sha, path):
    rc, data = _git(root, "show", "%s:%s" % (sha, path))
    if rc:
        raise Unreadable("git show %s:%s failed (exit %s)" % (sha[:12], path, rc))
    return data


def _branch_manifests(sdlc_dir, stem):
    """(root, sha, directory, manifest bytes) for each candidate branch that carries one. Raises Unreadable."""
    root = pathlib.Path(sdlc_dir).resolve().parent
    base = "%s/%s" % (EVIDENCE_DIR, stem)
    for rev in _candidate_revs(sdlc_dir, stem):
        sha = _commit_of(root, rev)
        if sha and _listed(root, sha, "%s/%s" % (base, MANIFEST)):
            yield root, sha, base, _show(root, sha, "%s/%s" % (base, MANIFEST))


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


def _scrubbed(ap, raw, roots, name="plan.md"):
    """(text without a machine-local path, number of rewrites). ValueError when the bytes are not UTF-8."""
    try:
        scrub = ap.scrub_jsonl if name.endswith(".jsonl") else ap.scrub_text
        return scrub(raw.decode("utf-8"), roots)
    except UnicodeDecodeError as exc:
        raise ValueError("not UTF-8, so it cannot be checked for local paths (%s)" % exc)


def _branch_rows(sdlc_dir, raw):
    """#395: the local action-log bytes that may ride the goal branch. The local spend records are
    written whether or not `action_log` is on; unless it is, they stay on this machine."""
    actionlog = _load("actionlog")
    try:
        config = _load("state").load_config(sdlc_dir)
    except Exception:                       # noqa: BLE001 - no readable config is not an opt-in
        config = {}
    if actionlog.enabled(config):
        return raw
    try:
        raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw                          # the scrub refuses it and says why
    keep = []
    for line in raw.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and row.get("kind") not in actionlog.LOCAL_DEFAULT_KINDS:
            keep.append(line)
    return b"".join(line + b"\n" for line in keep)


def _compose(sdlc_dir, stem, name, kept, ap, roots):
    """(bytes to commit or None, note) for evidence file `name`. `kept` is what the worktree copy already holds."""
    if name == "plan.md":
        plan = _load("review_context").phase_doc_file(sdlc_dir, stem, "plans")
        if plan is None:
            return (kept or None), ""                       # no local plan: the branch's copy stays as it is
        raw = pathlib.Path(plan).read_bytes()
        text, hits = _scrubbed(ap, raw, roots)
        if hits and ap._bound_elsewhere(sdlc_dir, _sha(raw)):
            return (kept or None), ("plan.md not copied: it holds %d local path(s) and its exact bytes are bound by a "
                                    "recorded review; edit the plan, re-review it, then commit again" % hits)
        return text.encode("utf-8"), ""
    local = _local_path(sdlc_dir, stem, name)
    mine = local.read_bytes() if local.exists() else b""
    if name == "phase-log.jsonl":
        mine = _branch_rows(sdlc_dir, mine)
    if not mine and not kept:
        return None, ""
    have = _scrubbed(ap, kept, roots, name)[0].encode("utf-8").splitlines()
    seen = set(have)
    lines = list(have)
    for line in _scrubbed(ap, mine, roots, name)[0].encode("utf-8").splitlines():
        if line.strip() and line not in seen:
            seen.add(line)
            lines.append(line)
    return b"\n".join(lines) + b"\n", ""


def _unclean(ap, dest, name, roots):
    """Why the file at `dest` is not safe to commit, or '' (absent or holding no local path)."""
    if not dest.exists():
        return ""
    try:
        count = _scrubbed(ap, dest.read_bytes(), roots, name)[1]
    except (OSError, ValueError):
        return "cannot be checked for local paths"
    return "holds %d local path(s)" % count if count else ""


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
    ap = _load("artifact_paths")
    roots = (pathlib.Path(sdlc_dir).resolve().parent, worktree)
    files, notes = {}, []
    for name in FILES:
        dest = target / name
        try:
            kept = dest.read_bytes() if dest.exists() else b""
        except OSError:
            kept = b""
        try:
            data, note = _compose(sdlc_dir, stem, name, kept, ap, roots)
        except (OSError, ValueError) as exc:
            notes.append("%s not copied: %s" % (name, exc))
            continue
        if note:
            notes.append(note)
        if data is None:
            continue
        if len(data) > MAX_BYTES:
            notes.append("%s not copied: %d bytes is over the %d cap" % (name, len(data), MAX_BYTES))
            continue
        try:
            target.mkdir(parents=True, exist_ok=True)
            if data != kept:
                dest.write_bytes(data)
        except OSError as exc:
            notes.append("%s not copied: %s" % (name, exc))
            continue
        files[name] = {"sha256": _sha(data), "bytes": len(data), "lines": len(data.splitlines())}
    for name in FILES:                          # #2341: a copy this run did not rewrite may be from an older version
        why = _unclean(ap, target / name, name, roots)
        if why:
            return "; ".join(notes), ("the evidence copy %s/%s/%s %s, so it may not be committed; `git rm` it in the "
                                      "goal worktree (or edit the path out), then commit again%s" % (
                                          EVIDENCE_DIR, stem, name, why,
                                          " (%s)" % "; ".join(notes) if notes else ""))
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


#: #2355: the journals `work.py pr` holds to the commit. The phase log is NOT here: `commit` itself and every phase
#: boundary append to it after the copy, so checking it would refuse right after a successful commit.
JOURNALS_CHECKED_AT_PR = ("witness.jsonl", "before-run.jsonl")


def stale(sdlc_dir, goal, worktree):
    """#2355: the journals whose local rows the worktree's evidence copy does not hold, e.g. `["witness.jsonl"]`.

    `work.py commit` is what copies local journals into the goal branch, so a red re-recorded after it never
    reaches the branch unless commit runs again. A journal counts only when it has a non-blank local row (after the
    same scrubbing `persist` applies) that the copy lacks, or the copy is absent. A copy holding MORE than the local
    journal is not stale, which is how a fresh container's partial journal stays harmless. The plan and the phase log are
    not checked (the log is appended to after every commit). Unknown (an unreadable file) reads as not stale: this names a known hazard, it gates nothing
    alone. The caller refuses with the one fix, `work.py commit`."""
    stem = _stem(goal)
    target = pathlib.Path(worktree) / EVIDENCE_DIR / stem
    ap = _load("artifact_paths")
    roots = (pathlib.Path(sdlc_dir).resolve().parent, worktree)
    out = []
    for name in FILES:
        if name not in JOURNALS_CHECKED_AT_PR:
            continue
        try:
            local = _local_path(sdlc_dir, stem, name)
            mine = local.read_bytes() if local.exists() else b""
            dest = target / name
            kept = dest.read_bytes() if dest.exists() else b""
            have = set(_scrubbed(ap, kept, roots, name)[0].encode("utf-8").splitlines())
            rows = _scrubbed(ap, mine, roots, name)[0].encode("utf-8").splitlines()
        except (OSError, ValueError):
            continue
        if any(line.strip() and line not in have for line in rows):
            out.append(name)
    return out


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
    """#2320: the goal branch's copy of evidence file `name` (hash checked), or None when no branch has one. Writes
    NOTHING, and reads the branch even when the local file is non-empty (which `restore` leaves alone). Raises when the
    branch cannot be read: that is not "absent"."""
    stem = _stem(goal)
    if shadow_reason(sdlc_dir):
        return None
    for root, sha, base, raw in _branch_manifests(sdlc_dir, stem):
        entry = (json.loads(raw.decode("utf-8")).get("files") or {}).get(name)
        if not isinstance(entry, dict):
            continue
        data = _show(root, sha, "%s/%s" % (base, name))
        if _sha(data) == entry.get("sha256") and len(data) <= MAX_BYTES:
            return data
    return None


def branch_lists(sdlc_dir, goal, name):
    """#2333: whether a goal branch's manifest NAMES evidence file `name` (digest not checked: a damaged copy still
    proves the file existed). False when no branch carries a manifest. Raises when a branch cannot be read."""
    stem = _stem(goal)
    if shadow_reason(sdlc_dir):
        return False
    for _root, _commit, _base, raw in _branch_manifests(sdlc_dir, stem):
        try:
            if name in (json.loads(raw.decode("utf-8")).get("files") or {}):
                return True
        except ValueError:
            return True                 # a manifest that exists but cannot be read: do not call the goal plan-less
    return False


def branch_tracks_plan(sdlc_dir, goal):
    """#2333: whether the goal branch tracks a plan file of this goal under `.sdlc/plans/`, by the one naming rule
    `review_context.phase_doc_file` uses. Raises when a branch cannot be read."""
    stem = _stem(goal)
    root = pathlib.Path(sdlc_dir).resolve().parent
    exact, pattern = _load("review_context")._artifact_names(stem)
    import fnmatch
    for rev in _candidate_revs(sdlc_dir, stem):
        sha = _commit_of(root, rev)
        for line in _listed(root, sha, ".sdlc/plans/") if sha else []:
            base = line.rsplit("/", 1)[-1]
            if base in exact or (pattern and fnmatch.fnmatch(base, pattern)):
                return True
    return False


def restore(sdlc_dir, goal, revs=None):
    """Restore absent local evidence from the goal branch. -> (restored_names, reason).

    `reason` is '' when nothing needed restoring or all of it was restored; otherwise a typed string and NOTHING
    was written for the failing file. Never raises."""
    try:
        return _restore(sdlc_dir, goal, revs)
    except Exception as exc:            # noqa: BLE001 - a restore failure is a reason, never a pass
        return [], "%s: %s" % (NOT_RESTORED, exc)


def restore_noted(sdlc_dir, goal, revs=None):
    """#2353: `restore`, plus ONE stderr line naming what came back from the goal branch (never a path, never a
    value), so a phase start that restores a missing plan or journal is not silent. Silent when nothing was
    restored. Same `(restored_names, reason)` result; never raises."""
    got, reason = restore(sdlc_dir, goal, revs)
    if got:
        try:
            sys.stderr.write("sigma: restored from the goal branch (not found in this checkout): %s\n"
                             % ", ".join(sorted(got)))
        except Exception:                # noqa: BLE001 - a closed stderr must not undo a restore
            pass
    return got, reason


def _restore(sdlc_dir, goal, revs):
    stem = _stem(goal)
    missing = [n for n in FILES if _absent(sdlc_dir, stem, n)]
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


def _absent(sdlc_dir, stem, name):
    """Whether local evidence file `name` is missing or empty (the plan: no plan of this goal under any name)."""
    if name == "plan.md":
        plan = _load("review_context").phase_doc_file(sdlc_dir, stem, "plans")
        return plan is None or _empty(plan)
    return _empty(_local_path(sdlc_dir, stem, name))


def _empty(path):
    try:
        return pathlib.Path(path).stat().st_size == 0
    except OSError:
        return True
