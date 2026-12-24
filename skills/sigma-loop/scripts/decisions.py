#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Decision records (#665, #2482): the one record parser, the one default-branch reader and the one answer check.

An ADR is `<architecture.system_root>/decisions/YYYY-MM-DD-<slug>.md`, a PDR `<product.decisions_dir>/` the same; the
format, the `applies_to` forms and the answer lines are in `docs/architecture-doc.md`.
ONLY the default branch's copy binds, so `binding` reads `refs/remotes/<remote>/<default>` through git and never the
working tree. The ref is as fresh as the last fetch; nothing here fetches. Every failure raises `CannotTell`: "no
records" is only ever said about a ref that was read.

    python3 skills/sigma-loop/scripts/decisions.py binding [--base <ref>] [--sdlc D] [--repo-root R]
    python3 skills/sigma-loop/scripts/decisions.py check-design <artifact> --component <name> [--component <name>]
    python3 skills/sigma-loop/scripts/decisions.py brief <goal> | check <goal> [--stage research|plan] | lint
        [--sdlc D] [--repo-root R]
    python3 skills/sigma-loop/scripts/decisions.py record <goal> --choice <text> [--reason <text>] [--sdlc D]
        [--repo-root R]

`record` (#2484) logs a choice an agent made that no code can see, in the local decision log of the main checkout
(`decision_record.note`; nothing is sent). Exit 0: recorded, or the log is off; 1: it could not be written; 2: usage.

`brief` prints the records that apply to a goal in full, a title line for every other accepted one, and the answer
format; `check` judges the goal's `## Governing decisions` answers; `lint` lints the PDR folder in the working tree.
Exit 0: clean; 1: findings; 2: usage, or it cannot tell. `check-design` reports each component of a design that is not ring `adopt` in the Technology inventory, has no accepted
record listing it in `applies_to`, and is not named under the artifact's `## Blockers`. Exit 0: `binding` listed the
records, or `check-design` found nothing to report; 1: it did; 2: usage, or it cannot tell.

COST: at any record or branch count, resolving the ref is three git processes (the remotes, the ref listing and, when
the default cannot be settled, one probe of every fetched ref) and each record folder two more, plus one `gh`
default-branch read per gate. Finding the owning `.sdlc` is one git process, plus one per folder above a linked
worktree that holds a config; the nested-project check is one more per read, two for a nested project. A read that
finds no record and no config at the owning `.sdlc` adds up to two per checkout (two checkouts at most), one of them a
listing that grows with the tree. The listing, the probe input (refs x 2 lines), the bytes read and the brief's title
lines grow linearly; each record is capped at the linter's READ_CAP. No lock, table, network write or background process;
recovery is "run it again".
"""
from __future__ import annotations

import datetime
import fnmatch
import importlib.util
import json
import os
import pathlib
import posixpath
import re
import stat
import subprocess
import sys
from typing import List, NamedTuple

_HERE = pathlib.Path(__file__).resolve().parent


def _load(name, folder=_HERE):
    spec = importlib.util.spec_from_file_location(name, folder / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


frontmatter = _load("frontmatter")
architecture_doc = _load("architecture_doc", _HERE.parent.parent / "sigma-init" / "scripts")
#: A stray GIT_DIR must not choose the repository read. bounded_run.LOCATION_VARS, duplicated because only its
#: registered callers may load that module (a test pins the two equal).
_LOCATION_VARS = frozenset((
    "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE", "GIT_PREFIX"))

#: Inherited, these change what a pathspec means (`:(glob)` turns literal) or make git refuse it, so a hit or a record
#: is silently missed.
PATHSPEC_VARS = frozenset(("GIT_LITERAL_PATHSPECS", "GIT_GLOB_PATHSPECS", "GIT_NOGLOB_PATHSPECS",
                           "GIT_ICASE_PATHSPECS"))

STATUSES = ("proposed", "accepted", "superseded", "deprecated")
ACCEPTED = "accepted"
_RECORD_NAME = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})-[a-z0-9]+(?:-[a-z0-9]+)*\.md")
_BLOCK_SCALAR = re.compile(r"[|>][0-9+-]*(?:\s+#.*)?")
USAGE = ("usage: decisions.py binding [--base <ref>] [--sdlc D] [--repo-root R] | "
         "check-design <artifact> --component <name> [--component <name> ...] | "
         "brief <goal> | check <goal> [--stage research|plan] | lint [--sdlc D] [--repo-root R] | "
         "record <goal> --choice <text> [--reason <text>] [--sdlc D] [--repo-root R]")

PDR_DEFAULT = "docs/product/decisions"
_PARK_TIMEOUT_S = 180
HEADING = "Governing decisions"
#: A unit or a goal text that could not be read. Never "none": the records that would depend on it apply.
UNREADABLE = object()
_ANSWER = re.compile(r"- ([^\s:]+):(?:[ \t](.*))?")
_PATHISH = re.compile(r"[A-Za-z0-9_./@+-]+")


class CannotTell(Exception):
    """The records could not be read. Never to be read as "there are none"."""


class Accepted(NamedTuple):
    records: List[dict]      # accepted ADRs and PDRs, each with `kind` and `text`
    note: str


class Judged(NamedTuple):
    applicable: List[dict]
    errors: List[str]
    conflicts: List[str]
    note: str
    without_paths: List[dict] = []     # those that apply with no diff path: what a plan-review could have listed


class Binding(NamedTuple):
    records: List[dict]      # accepted records on the default branch
    note: str                # why the list is not the whole story, else ""


def is_record_name(name):
    """`YYYY-MM-DD-<slug>.md` with a real calendar date and a lowercase slug."""
    match = _RECORD_NAME.fullmatch(name)
    if not match:
        return False
    try:
        datetime.date(*(int(part) for part in match.groups()))
    except ValueError:
        return False
    return True


def _uncomment(value):
    """`value` without a trailing ` # ...` comment; a `#` inside quotes, or with no space before it, is kept."""
    return re.sub(r"""("[^"]*"|'[^']*')|(?:^|\s+)#.*""", lambda m: m.group(1) or "", value).strip()


def _unquote(value):
    return value.strip().strip("\"'").strip()


def _scalar(raw):
    """A raw frontmatter value without quotes or comment. The comment is cut BEFORE the quotes: `frontmatter.parse`
    strips the line's first and last quote, which unbalances `"a" # the "b"`. Then again, for `"a # c"`."""
    return _uncomment(_unquote(_uncomment(raw)))


def _head(text):
    return text[:len(text) - len(frontmatter.strip(text))].splitlines()


def _raw(text, key):
    """`key`'s value as written (the last one, as `frontmatter.parse` takes it); "" when absent."""
    found = [value for name, _, value in (line.partition(":") for line in _head(text)) if name.strip() == key]
    return found[-1].strip() if found else ""


def _text_field(values, key):
    """None when the key is absent; "" when it is empty or a block scalar (the flat reader cannot read one)."""
    if key not in values:
        return None
    value = _unquote(values[key])
    return "" if _BLOCK_SCALAR.fullmatch(value) else value


def _block_list(lines, key):
    """The `- item` lines under `<key>:`, which the flat reader reads as an empty value."""
    keys = [i for i, line in enumerate(lines) if line.partition(":")[0].strip() == key]
    items = []
    for line in lines[keys[-1] + 1:]:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if not stripped.startswith("- "):
            break
        items.append(_uncomment(stripped[2:]))
    return items


def _list_field(text, values, key):
    """`applies_to` and `supersedes`: one item, a comma list, `[a, b]` or a block list; [] when absent or unreadable."""
    if key not in values:
        return []
    value = _scalar(_raw(text, key))
    if not value:
        items = _block_list(_head(text), key)
    elif _BLOCK_SCALAR.fullmatch(value):
        items = []
    else:
        if value.startswith("[") and value.endswith("]"):
            value = value[1:-1]
        items = value.split(",")
    return [_unquote(item) for item in items if _unquote(item)]


def record(name, text):
    """One record as `{id, status, statement, must_not, applies_to, revisit_when, supersedes}`; the id is the file
    stem. A status outside STATUSES is None and never binds; so is every field of a file with no frontmatter (a
    byte-order mark included)."""
    values = frontmatter.parse(text)
    status = _scalar(_raw(text, "status")).casefold()
    stem = posixpath.basename(name)
    return {"id": stem[:-3] if stem.endswith(".md") else stem,
            "status": status if status in STATUSES else None,
            "statement": _text_field(values, "statement"),
            "must_not": _text_field(values, "must_not"),
            "applies_to": _list_field(text, values, "applies_to"),
            "revisit_when": _text_field(values, "revisit_when"),
            "supersedes": _list_field(text, values, "supersedes")}


def records_folder(sdlc_dir, repo_root):
    """(url, None) for a repository-URL system_root, else (None, the repository-relative `decisions` folder)."""
    resolved = architecture_doc.resolve_system_root(str(sdlc_dir), str(repo_root))
    if resolved.form == "invalid":
        raise CannotTell(resolved.error)
    if resolved.form == "url":
        return resolved.value, None
    return None, posixpath.normpath(posixpath.join(resolved.value, "decisions"))


def _git(repo_root, args, data=None, quiet=False):
    """`quiet`: any stderr is a failure too, since git skips a broken ref with a warning and exit 0. Tracing is
    therefore switched off (`GIT_TRACE2*=0` also overrides a `trace2.*` config target)."""
    env = {k: v for k, v in os.environ.items()
           if k not in _LOCATION_VARS | PATHSPEC_VARS and not k.startswith("GIT_TRACE")}
    env.update(GIT_TRACE2="0", GIT_TRACE2_PERF="0", GIT_TRACE2_EVENT="0")
    try:
        proc = subprocess.run(["git", "-C", str(repo_root), *args], input=data, capture_output=True, env=env)
    except OSError as exc:
        raise CannotTell("git could not run: %s" % exc)
    if proc.returncode != 0:
        raise CannotTell("git %s failed: %s" % (args[0], proc.stderr.decode("utf-8", "replace").strip()))
    if quiet and proc.stderr:
        raise CannotTell("git %s warned: %s" % (args[0], proc.stderr.decode("utf-8", "replace").strip()))
    return proc.stdout


def _holds_git(folder):
    """A `.git` entry at `folder` or above it: git should answer here, so its failure is not "no repository"."""
    folder = pathlib.Path(folder)
    return any((one / ".git").exists() for one in (folder, *folder.parents))


def _has_config(folder):
    return os.path.isfile(os.path.join(folder, ".sdlc", "config.json"))


def _common_dir(folder):
    out = _git(folder, ["rev-parse", "--git-common-dir"]).decode("utf-8", "replace").rstrip("\n")
    return os.path.realpath(os.path.join(folder, out))


def _nearest(folder, root):
    """The first folder from `folder` up to and including `root` that holds `.sdlc/config.json`, else None."""
    while not _has_config(folder):
        if folder == root or folder == os.path.dirname(folder):
            return None
        folder = os.path.dirname(folder)
    return folder


def owning_sdlc(start):
    """The `.sdlc` of the project that owns the directory `start` (the config is not in a goal worktree).

    Outside a linked worktree: the nearest config from `start` to the top level, else the top level's `.sdlc`. In one:
    the same subdirectory of the main checkout (below its top), then a folder above the worktree that holds a config and
    shares its git common dir, then the main checkout if it holds a config, then the worktree's own nearest config,
    then the main checkout's `.sdlc` (the defaults). The main checkout is only known when the common dir is named
    `.git`; for a bare clone at `.git` it is just the folder around it. CannotTell when none of these names an owner."""
    start = os.path.realpath(str(start))
    try:
        out = _git(start, ["rev-parse", "--git-dir", "--git-common-dir", "--show-toplevel"])
    except CannotTell:
        if _holds_git(start):
            raise
        return os.path.join(start, ".sdlc")
    git_dir, common, top = (os.path.realpath(os.path.join(start, line))
                            for line in out.decode("utf-8", "replace").splitlines())
    if git_dir == common:
        return os.path.join(_nearest(start, top) or top, ".sdlc")
    main = os.path.dirname(common) if os.path.basename(common) == ".git" else None
    inside = os.path.commonpath([start, top]) == top     # not so when `core.worktree` points elsewhere
    if main and inside:
        folder = os.path.normpath(os.path.join(main, os.path.relpath(start, top)))
        while folder != main:
            if _has_config(folder):
                return os.path.join(folder, ".sdlc")
            folder = os.path.dirname(folder)
    for above in pathlib.Path(top).parents:
        if not _has_config(str(above)):
            continue
        try:
            owns = _common_dir(str(above)) == common
        except CannotTell:
            continue
        if owns:
            return os.path.join(str(above), ".sdlc")
    if main and _has_config(main):
        return os.path.join(main, ".sdlc")
    own = _nearest(start if inside else top, top)
    if own or main:
        return os.path.join(own or main, ".sdlc")
    raise CannotTell("cannot tell which checkout owns this worktree; pass --sdlc <project>/.sdlc")


def _prefix(sdlc_dir):
    """The project folder of `sdlc_dir` below its top level, as `proj/`; "" at the top level or with no git."""
    project = pathlib.Path(os.path.abspath(str(sdlc_dir))).parent
    if not _holds_git(project):
        return ""
    return _git(project, ["rev-parse", "--show-prefix"]).decode("utf-8", "replace").rstrip("\n")


def _searched(sdlc_dir, folders):
    """`folders`, plus the same folders under a nested project: what a probe must look in before saying "none"."""
    prefix = _prefix(sdlc_dir)
    return folders + [(kind, prefix + folder) for kind, folder in folders] if prefix else folders


def _refuse_nested(repo_root, sdlc_dir, ref, folders):
    """Records are read from the repository top level. A nested project that holds them under its own folder is told
    so, never answered "none"."""
    prefix = _prefix(sdlc_dir)
    nested = [(kind, prefix + folder) for kind, folder in folders] if prefix else []
    if _probe(repo_root, [ref], nested):
        raise CannotTell("%s holds decision records under %s, but records are read from the repository top level: set "
                         "architecture.system_root / product.decisions_dir to the top-level path (under %s)"
                         % (ref, " or ".join(folder for _, folder in nested), prefix))


def _refuse_unread_config(repo_root, sdlc_dir):
    """Before "no record": with no config at `sdlc_dir` or at a top level, a nested project's config (which may name the
    records folder) was not read, so say so. A git-ignored one is not seen. The checkout that owns `sdlc_dir` is listed
    too: a goal worktree does not hold the main checkout's untracked files."""
    if os.path.isfile(os.path.join(str(sdlc_dir), "config.json")):
        return
    owner = pathlib.Path(os.path.abspath(str(sdlc_dir))).parent
    for checkout in (repo_root, owner):
        try:
            top = _git(checkout, ["rev-parse", "--show-toplevel"]).decode("utf-8", "replace").rstrip("\n")
        except CannotTell:
            continue                        # no work tree there (a bare layout): no files to list
        if _has_config(top):
            return
        listed = _git(top, ["-c", "core.fsmonitor=false", "ls-files", "-z", "-c", "-o", "--exclude-standard", "--",
                            ":(glob)**/.sdlc/config.json"])     # -o would run a planted fsmonitor program
        for path in listed.decode("utf-8", "replace").split("\0"):
            project = path.split("/")[:-2]
            if ".sdlc" in project or "worktrees" in project or not os.path.isfile(os.path.join(top, path)):
                continue
            nested = os.path.join(top, *project)
            raise CannotTell("no config.json at %s, but %s holds .sdlc/config.json, which was not read: run from %s or "
                             "pass --sdlc %s; if that one is only an example or fixture, create %s holding {}"
                             % (sdlc_dir, nested, nested, os.path.join(nested, ".sdlc"),
                                os.path.join(str(sdlc_dir), "config.json")))


def _capped(size, what):
    if size > architecture_doc.READ_CAP:
        raise CannotTell("%s is %d bytes, over the %d-byte read cap" % (what, size, architecture_doc.READ_CAP))


def _cat(repo_root, specs):
    """The bytes of each object spec (None when it is not a readable file), with one `git cat-file --batch`."""
    out = _git(repo_root, ["cat-file", "--batch"], "".join(spec + "\n" for spec in specs).encode("utf-8"))
    blobs, pos = [], 0
    for _ in specs:
        end = out.index(b"\n", pos)
        header, pos = out[pos:end], end + 1
        if header.endswith(b" missing"):
            blobs.append(None)
            continue
        _oid, kind, size = header.split()
        blobs.append(out[pos:pos + int(size)] if kind == b"blob" else None)
        pos += int(size) + 1
    return blobs


def read_blobs(repo_root, specs):
    """`_cat` for `<rev>:<path>` specs, sizes checked first so an oversize object is never read. The CALLER must have
    resolved every rev: git answers "missing" for an unknown rev and for an absent path alike."""
    if any("\n" in spec for spec in specs):
        raise CannotTell("a path holds a newline")
    checked = _git(repo_root, ["cat-file", "--batch-check"], "".join(s + "\n" for s in specs).encode("utf-8"))
    for spec, line in zip(specs, checked.split(b"\n")):
        if not line.endswith(b" missing"):
            _capped(int(line.split()[-1]), spec)
    return _cat(repo_root, specs)


def _read_folder(repo_root, ref, folder):
    """[(name, text)] of the record files directly in `folder` at `ref`; an absent folder is no records."""
    listing = _git(repo_root, ["ls-tree", "-l", "-z", "--full-tree", ref, "--", folder + "/"])
    names, oids = [], []
    for entry in listing.split(b"\0"):
        if not entry:
            continue
        meta, path = entry.split(b"\t", 1)
        mode, _kind, oid, size = meta.split()
        name = posixpath.basename(path.decode("utf-8", "replace"))
        if mode not in (b"100644", b"100755") or not is_record_name(name):
            continue
        _capped(int(size), "%s:%s/%s" % (ref, folder, name))
        names.append(name)
        oids.append(oid.decode("ascii"))
    return [(name, blob.decode("utf-8", "replace")) for name, blob in zip(names, _cat(repo_root, oids))]


def binding(repo_root, sdlc_dir, remote, default):
    """The accepted ADRs on `refs/remotes/<remote>/<default>` (PDRs never count here: the infra gate asks for a
    technology record). An absent folder on a readable ref is no records."""
    url, folder = records_folder(sdlc_dir, repo_root)
    if url:
        return Binding([], "decision records live at %s: not read" % url)
    ref = "refs/remotes/%s/%s" % (remote, default)
    _refuse_nested(repo_root, sdlc_dir, ref, [("ADR", folder)])
    records = [record(name, text) for name, text in _read_folder(repo_root, ref, folder)]
    records = [r for r in records if r["status"] == ACCEPTED]
    if not records:
        _refuse_unread_config(repo_root, sdlc_dir)
    return Binding(records, "")


def pdr_folder(sdlc_dir):
    """`product.decisions_dir`, repository-relative. A config that cannot be read is CannotTell, not the default."""
    config, reason = architecture_doc._read_config(str(sdlc_dir))
    if config is None and reason != "missing":
        raise CannotTell("the config is %s, so product.decisions_dir is unknown" % reason)
    product = (config or {}).get("product", {})
    value = product.get("decisions_dir", PDR_DEFAULT) if isinstance(product, dict) else None
    if (not isinstance(value, str) or not value.strip() or os.path.isabs(value)
            or ".." in value.replace("\\", "/").split("/") or any(ord(c) < 32 or ord(c) == 127 for c in value)):
        raise CannotTell("product.decisions_dir must be a relative folder inside the repository (got %r)" % (value,))
    folder = posixpath.normpath(value.replace("\\", "/"))
    if folder == ".":
        raise CannotTell("product.decisions_dir must be a folder, not the repository root")
    return folder


def record_folders(sdlc_dir, repo_root):
    """([(kind, folder)], note): the folders records are read from. A repository-URL system_root has no local ADRs."""
    folder = pdr_folder(sdlc_dir)
    url, adr = records_folder(sdlc_dir, repo_root)
    if url:
        return [("PDR", folder)], "architecture decision records live at %s: not read" % url
    if posixpath.normpath(adr) == folder:
        raise CannotTell("product.decisions_dir is the ADR folder %s: point it at its own folder" % adr)
    return [("ADR", adr), ("PDR", folder)], ""


def _tree_holds_record(oid, data):
    """True when a raw tree object lists a regular file named like a record."""
    pos, width = 0, len(oid) // 2
    while pos < len(data):
        nul = data.index(b"\0", pos)
        mode, _, name = data[pos:nul].partition(b" ")
        pos = nul + 1 + width
        if mode in (b"100644", b"100755") and is_record_name(name.decode("utf-8", "replace")):
            return True
    return False


def _probe(repo_root, refs, folders):
    """The first ref whose record folder holds a record, else None. One `cat-file --batch` for every ref and folder."""
    specs = ["%s:%s" % (ref, folder) for ref in refs for _, folder in folders]
    if not specs:
        return None
    if any("\n" in spec for spec in specs):
        raise CannotTell("a path holds a newline")
    out = _git(repo_root, ["cat-file", "--batch"], "".join(spec + "\n" for spec in specs).encode("utf-8"))
    pos = 0
    for spec in specs:
        end = out.index(b"\n", pos)
        header, pos = out[pos:end], end + 1
        if header.endswith(b" missing"):
            continue
        oid, kind, size = header.split()
        if kind == b"tree" and _tree_holds_record(oid, out[pos:pos + int(size)]):
            return spec.partition(":")[0]
        pos += int(size) + 1
    return None


def _listed(repo_root, prefix):
    """[(refname, symref target)] under `prefix`."""
    out = _git(repo_root, ["for-each-ref", "--format=%(objecttype) %(refname) %(symref)", prefix], quiet=True)
    return [(parts[1], parts[2] if len(parts) > 2 else "")
            for parts in (line.split(" ") for line in out.decode("utf-8", "replace").splitlines())]


def default_ref(repo_root, sdlc_dir, remote, ask, strict=False):
    """(the ref of the default branch, or None; note): the ONE resolver for every gate and CLI verb. `ask()` names the
    default branch ("" when it cannot). `strict` (`work.py pr`, which has just fetched) takes only that name.
    None means nothing can bind; CannotTell means a record may exist and the default cannot be settled."""
    root = pathlib.Path(repo_root).resolve()
    if not any((folder / ".git").exists() for folder in (root, *root.parents)):
        return None, "no git repository at %s, so there is no default branch and no record binds" % root
    remotes = _git(repo_root, ["remote"]).decode("utf-8", "replace").split()
    if not remotes:
        return None, "no git remote, so there is no default branch and no record binds"
    folders, _ = record_folders(sdlc_dir, repo_root)
    if remote not in remotes:
        hit = _probe(repo_root, [ref for ref, _ in _listed(repo_root, "refs/remotes/")],
                     _searched(sdlc_dir, folders))
        missing = "%s is not a configured remote (remotes: %s)" % (remote, ", ".join(remotes))
        if hit:
            raise CannotTell("%s but %s holds decision records: set work.remote, so that refs/remotes/%s/%s exists"
                             % (missing, hit, remote, ask() or "<default>"))
        _refuse_unread_config(repo_root, sdlc_dir)
        return None, "%s and no fetched remote ref holds a decision record, so none binds" % missing
    prefix = "refs/remotes/%s/" % remote
    listing = _listed(repo_root, prefix)
    refs = [ref for ref, _ in listing]
    head = next((target[len(prefix):] for ref, target in listing
                 if ref == prefix + "HEAD" and target.startswith(prefix)), "")
    name = ask()
    if strict:
        settled = name
    elif name and head:
        settled = name if name == head else ""
    else:
        settled = name or head
    if settled and prefix + settled in refs:
        return prefix + settled, ""
    if strict and name:
        raise CannotTell("%s%s is not there: the default branch %r was not fetched" % (prefix, name, name))
    if settled:
        why = "%s%s was not fetched" % (prefix, settled)
    elif name and head:
        why = "gh says the default branch is %r and %sHEAD says %r: they disagree" % (name, prefix, head)
    else:
        why = "the default branch of %s could not be named" % remote
    hit = _probe(repo_root, refs, _searched(sdlc_dir, folders))
    if hit:
        raise CannotTell("%s, and %s holds decision records; run `git fetch %s %s` and "
                         "`git remote set-head %s --auto`" % (why, hit, remote, name or "<default>", remote))
    _refuse_unread_config(repo_root, sdlc_dir)
    return None, ("the default branch of %s was not read (%s); no fetched ref holds a decision record, so none binds"
                  % (remote, why))


def accepted(sdlc_dir, repo_root, remote, ask, strict=False):
    """The accepted ADRs and PDRs on the default branch. The ref is resolved first: where nothing can bind (no git,
    no remote) the config is not read at all."""
    ref, why = default_ref(repo_root, sdlc_dir, remote, ask, strict=strict)
    if ref is None:
        return Accepted([], why)
    folders, note = record_folders(sdlc_dir, repo_root)
    _refuse_nested(repo_root, sdlc_dir, ref, folders)
    found, seen = [], {}
    for kind, folder in folders:
        for name, text in _read_folder(repo_root, ref, folder):
            one = record(name, text)
            if one["status"] != ACCEPTED:
                continue
            if one["id"] in seen:
                raise CannotTell("%s is accepted in both %s and %s: rename one" % (one["id"], seen[one["id"]], folder))
            seen[one["id"]] = folder
            found.append(dict(one, kind=kind, text=text))
    if not found:
        _refuse_unread_config(repo_root, sdlc_dir)
        note = "; ".join(x for x in (note, "no accepted record in %s at %s" % (
            " or ".join(folder for _, folder in folders), ref)) if x)
    return Accepted(found, note)


def _without_answers(text):
    """`text` without any `## Governing decisions` section: an answer is not evidence that a record applies."""
    kept, fenced, inside = [], None, False
    for line in text.splitlines():
        fence = architecture_doc._FENCE.match(line)
        if fence:
            char = fence.group(1)[0]
            fenced = None if fenced == char else char if fenced is None else fenced
        elif not fenced and line.startswith("## "):
            inside = line == "## " + HEADING
        if not inside:
            kept.append(line)
    return "\n".join(kept)


def _word_in(name, text):
    return re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(name.casefold()), text) is not None


def _path_glob(value):
    """A `path:` value as git spells a path: no leading `./` or `/`, and a trailing `/` covers the directory."""
    value = re.sub(r"^(?:\./|/)+", "", value)
    return value + "*" if value.endswith("/") else value


def _unmatchable(item):
    """True for an item that could never match anything as written. No value and `everything` are not: they already
    apply."""
    prefix, colon, value = item.partition(":")
    if not colon:
        return any(char in item for char in "*{}[]\\")
    value = value.strip()
    if not value:
        return False
    if prefix in ("path", "contract") and any(char in value for char in "\"'"):
        return True
    if prefix == "path":
        parts = _path_glob(value).split("/")
        return any(char in value for char in "{}\\") or any(part in ("", ".", "..") for part in parts)
    if prefix == "contract":
        return any(char in value for char in "*\\")
    if prefix == "feature":
        return not _load("features")._is_unit_name(value.casefold())
    return True


def unmatchable_items(items):
    """The items that apply everywhere because nothing could match them; `lint` reports each."""
    return [item for item in items if _unmatchable(item)]


def _zero_dirs(glob):
    """`glob` with each `**/` segment kept or dropped, since it may match no directory. 2^n patterns for n separate
    such segments (a run counts once); a written glob has one or two."""
    parts = re.split(r"(?<![^/])(?:\*\*/)+", glob)
    globs = [parts[0]]
    for part in parts[1:]:
        globs = [made + gap + part for made in globs for gap in ("**/", "")]
    return globs


def _path_patterns(glob):
    """`glob` as written; `**/` as no directory; a path under it (a directory named without `/`); `[id]` in a real
    file name."""
    return list(dict.fromkeys(pattern for one in _zero_dirs(glob) for made in (one, one.replace("[", "[[]"))
                              for pattern in (made, made + "/*")))


def _path_matches(path, glob):
    return any(fnmatch.fnmatchcase(path, pattern) for pattern in _path_patterns(glob))


def _item_applies(item, unit, words, paths):
    """One `applies_to` item. No value, an unknown prefix or an unmatchable item applies: a record is never silently
    skipped."""
    if _unmatchable(item):
        return True
    prefix, colon, value = item.partition(":")
    if not colon:
        return item.casefold() == "everything" or words is UNREADABLE or _word_in(item, words)
    value = value.strip()
    if not value:
        return True
    if prefix == "feature":
        return unit is UNREADABLE or (unit or "").casefold() == value.casefold()
    if prefix == "path":
        return words is UNREADABLE or any(_path_matches(path, _path_glob(value)) for path in paths)
    if prefix == "contract":
        return words is UNREADABLE or _word_in(value, words)
    return True


def applicable(records, unit, text, paths=()):
    """The records that apply to a goal of `unit` whose text (goal, dossier, plan: one string, or one per document)
    is `text`, touching `paths`."""
    words, named = text, list(paths)
    if text is not UNREADABLE:
        # each document on its own: an answers section that ends one must not hide the next
        clean = "\n\n".join(map(_without_answers, [text] if isinstance(text, str) else text))
        words = clean.casefold()
        named += [token.rstrip(".").removeprefix("./") for token in _PATHISH.findall(clean)]
    return [one for one in records
            if not one["applies_to"] or any(_item_applies(i, unit, words, named) for i in one["applies_to"])]


def _goal_file(sdlc_dir, goal):
    stem = _load("work").stem(goal)
    for path in (pathlib.Path(sdlc_dir, "goals", str(goal)), pathlib.Path(sdlc_dir, "goals", stem + ".md"),
                 pathlib.Path(str(goal))):
        if path.is_file():
            return path
    return None


def goal_unit(config, sdlc_dir, goal, run, cwd):
    """The goal's declared feature, None, or UNREADABLE."""
    try:
        work = _load("work")
        if work._reads_a_declaration(config, goal):
            unit, _, read_ok = work._declared_unit(config, goal, run, cwd)
            return unit if read_ok else UNREADABLE
        path = _goal_file(sdlc_dir, goal)
        return UNREADABLE if path is None else _load("features").parse_body(path.read_text(encoding="utf-8"))
    except Exception:                       # noqa: BLE001 - an unread unit applies every feature record
        return UNREADABLE


def goal_text(config, sdlc_dir, goal):
    """The goal's own words: the local goal file, or the issue. UNREADABLE when neither can be read."""
    try:
        if _load("work")._reads_a_declaration(config, goal):
            rc = _load("review_context")
            return rc._issue_text(rc._fetch_issue(sdlc_dir, _load("work").stem(goal))) or UNREADABLE
        path = _goal_file(sdlc_dir, goal)
        return UNREADABLE if path is None else path.read_text(encoding="utf-8")
    except Exception:                       # noqa: BLE001 - unreadable text applies every word-matched record
        return UNREADABLE


def _context(sdlc_dir, goal, records, documents, extra_paths, repo_root, run, config):
    """(`applicable` over the goal's unit and text, the same without `extra_paths`). Each is read only when a record
    depends on it."""
    items = [i for one in records for i in one["applies_to"]]
    unit = (goal_unit(config, sdlc_dir, goal, run, repo_root)
            if any(i.startswith("feature:") for i in items) else None)
    text = ""
    if any(i != "everything" and not i.startswith("feature:") for i in items):
        rc = _load("review_context")
        parts = [_load("reuse").dossier_text(sdlc_dir, goal), rc._phase_doc(sdlc_dir, goal, "plans"), *documents]
        own = goal_text(config, sdlc_dir, goal)
        text = UNREADABLE if own is UNREADABLE else [own, *parts]
    return applicable(records, unit, text, extra_paths), applicable(records, unit, text)


def _config_of(sdlc_dir):
    try:
        return _load("state").load_config(sdlc_dir)
    except Exception:                       # noqa: BLE001 - no config is the default config here; pdr_folder refuses
        return {}                           # an unreadable one


def read_applicable(sdlc_dir, goal, documents=(), extra_paths=(), repo_root=None, remote=None, run=None,
                    strict=False, ask=None):
    """(all accepted, those that apply, those that apply without `extra_paths`, note) for one goal. `ask` names the
    default branch when the caller has already read it."""
    work = _load("work")
    config = _config_of(sdlc_dir)
    repo_root = str(repo_root or work.project_root(sdlc_dir))
    remote = remote or (config.get("work") or {}).get("remote") or "origin"
    run = run or work._run
    ask = ask or (lambda: work._default_branch(repo_root, run))
    found = accepted(sdlc_dir, repo_root, remote, ask, strict=strict)
    records = found.records
    apply, plain = (_context(sdlc_dir, goal, records, documents, extra_paths, repo_root, run, config)
                    if records else ([], []))
    return records, apply, plain, found.note


def answers(text):
    """[(id, verdict, reason, rest)] of EVERY `## Governing decisions` section, fences ignored."""
    reuse = _load("reuse")
    lines = reuse._section_lines(text or "", HEADING, every=True)
    found = []
    for rid, rest in reuse._bullets(lines or (), _ANSWER):
        verdict, _, reason = rest.partition(" -- ")
        found.append((rid, " ".join(verdict.split()), reason.strip()))
    return found


def _squash(text):
    return " ".join(text.split())


def _quoted(reason, text):
    """(quote, the reason after it), the quote being the longest `"..."` prefix found in the record; else None."""
    if not reason.startswith('"'):
        return None
    record_text = _squash(text)
    for end in [i for i, char in enumerate(reason) if char == '"' and i][::-1]:
        quote = _squash(reason[1:end])
        if quote and quote in record_text:
            return quote, reason[end + 1:].strip()
    return None


def _answer_findings(rid, verdict, reason, text):
    """(error or None, conflict or None) for one answer about the record whose text is `text`."""
    if verdict.casefold().startswith("conflict"):
        quoted = _quoted(reason, text)
        conflict = "%s: conflicts with this decision record: %s" % (rid, reason or "(nothing quoted)")
        if verdict != "conflicts":
            return "%s: unknown verdict %r" % (rid, verdict), conflict
        if quoted is None:
            return "%s: a conflicts answer must quote a sentence of the record, in double quotes" % rid, conflict
        if not quoted[1]:
            return "%s: the answer has no reason" % rid, conflict
        return None, '%s: "%s" %s' % (rid, quoted[0], quoted[1])
    if verdict not in ("complies", "not relevant"):
        return "%s: unknown verdict %r (complies, conflicts or not relevant, then ' -- <reason>')" % (rid, verdict), None
    return (None if reason else "%s: the answer has no reason" % rid), None


def judge(sdlc_dir, goal, documents, extra_paths=(), repo_root=None, remote=None, run=None, strict=False,
          unmatched=(), ask=None):
    """(applicable, errors, conflicts, note): the ONE check behind every gate. `documents` is
    [(label, text, required)]: every answer is judged for form and conflict, and a `required` group (same label) must
    answer every applicable id between its texts. Texts whose label is in `unmatched` do not decide what applies. Every exception becomes one `could not read decisions` error."""
    try:
        records, found, plain, note = read_applicable(
            sdlc_dir, goal, [text for label, text, _ in documents if label not in unmatched], extra_paths,
            repo_root, remote, run, strict, ask)
        if not records:
            note = "no decision records exist (%s)" % note
        by_id = {one["id"]: one for one in records}
        wanted = {one["id"] for one in found}
        errors, conflicts, answered = [], [], {}
        for label, text, required in documents:
            given = answered.setdefault(label, set()) if required else set()
            for rid, verdict, reason in answers(text):
                given.add(rid)
                if rid not in by_id:
                    continue
                error, conflict = _answer_findings(rid, verdict, reason, by_id[rid]["text"])
                if conflict:
                    conflicts.append(conflict)
                if error and (rid in wanted or conflict):
                    errors.append("%s (%s)" % (error, label))
        for label, given in answered.items():
            errors += ["%s: no answer under ## %s (%s)" % (one["id"], HEADING, label)
                       for one in found if one["id"] not in given]
        return Judged(found, errors, list(dict.fromkeys(conflicts)), note, plain)
    except Exception as exc:                # noqa: BLE001 - unreadable is a refusal, never an empty list
        return Judged([], ["could not read decisions: %s" % exc], [], "")


def plan_documents(sdlc_dir, goal, plan_path):
    """The `judge` documents for the plan side. A plan whose bytes already carry a recorded review need not change for
    a record accepted since: the dossier's answer then counts for it, and a fresh review of the same plan covers it."""
    plan = pathlib.Path(plan_path).read_text(encoding="utf-8") if plan_path else ""
    documents = [("the plan", plan, True)]
    try:
        recorded = json.loads(_load("work").plan_review_record_path(sdlc_dir, goal).read_text(encoding="utf-8"))
        if recorded["plan_hash"] == _load("review_context").plan_sha256(plan_path):
            documents.append(("the plan", _load("reuse").dossier_text(sdlc_dir, goal), True))
    except Exception:                       # noqa: BLE001 - no readable record: the plan alone answers
        pass
    return documents


def park(sdlc_dir, goal, conflicts):
    """Park the goal for its owner through `loop.py record`, with the quoted sentences. Raises when it did not land."""
    ref = goal
    if not _load("work")._reads_a_declaration(_config_of(sdlc_dir), goal):
        ref = str(_goal_file(sdlc_dir, goal) or goal)        # the local backlog parks a goal file
    proc = subprocess.run(
        [sys.executable, str(_HERE / "loop.py"), "record", str(sdlc_dir), ref, "parked",
         " ".join("; ".join(conflicts).split()), "--qkind", "needs_decision"],
        capture_output=True, text=True, timeout=_PARK_TIMEOUT_S)
    if proc.returncode != 0:
        lines = (proc.stderr or proc.stdout).strip().splitlines()
        raise RuntimeError(lines[-1] if lines else "loop.py record exit %d" % proc.returncode)


ANSWER_FORMAT = """## Required answers
Write a `## Governing decisions` section with one bullet per record id above:
- <id>: complies -- <reason>
- <id>: not relevant -- <reason>
- <id>: conflicts -- "<one sentence quoted from the record>" <reason>
A conflict parks the goal for its owner. Read the north-star (`.sdlc/context/north-star.md`) too."""


def brief(sdlc_dir, goal, repo_root=None, remote=None, run=None):
    """(state, text): state is "records" (some apply), "rest" (none of them apply), "none" or "unreadable"."""
    try:
        records, found, _, note = read_applicable(sdlc_dir, goal, (), (), repo_root, remote, run)
    except Exception as exc:                # noqa: BLE001 - unreadable is never "none"
        return "unreadable", "could not read decisions: %s" % exc
    if not records:
        return "none", "no decision records exist\n(%s)" % note if note else "no decision records exist"
    parts = ["## Decision records that apply to goal %s (accepted on the default branch)" % goal]
    parts += ["### %s (%s)\n%s" % (one["id"], one["kind"], one["text"].strip()) for one in found]
    if not found:
        parts.append("No record applies to this goal by its `applies_to`.")
    wanted = {one["id"] for one in found}
    others = ["- %s (%s): %s" % (one["id"], one["kind"], one["statement"] or "")
              for one in records if one["id"] not in wanted]
    if others:
        parts.append("## Other accepted decision records\n" + "\n".join(others))
    if note:
        parts.append(note)
    parts.append(ANSWER_FORMAT if found else "If one of the other records does apply, answer it anyway.")
    return ("records" if found else "rest"), "\n\n".join(parts)


def lint(sdlc_dir, repo_root):
    """Findings for the PDR folder in the working tree, or [] when there is none."""
    folder = os.path.join(str(repo_root), pdr_folder(sdlc_dir))
    return architecture_doc._check_record_folder(str(repo_root), folder, need_must_not=True)


def _accepted(data):
    return data is not None and record("", data.decode("utf-8", "replace"))["status"] == ACCEPTED


def change_refusals(changes):
    """The pure rule over `(path, base_bytes, head_bytes, default_bytes)` (None: the file is not there) -> the reasons
    a `work.py pr` branch may not carry them. HEAD equal to the default branch's copy is always allowed: that
    decision was already taken there."""
    refused = []
    for path, base, head, default in changes:
        if head is not None and head == default:     # absent on both is not "equal": it may be a delete
            continue
        if _accepted(head) and not _accepted(base):
            refused.append("%s (accepts a record)" % path)
        elif _accepted(base) and head != base:
            refused.append("%s (changes a record accepted on the PR base)" % path)
        elif _accepted(default):
            refused.append("%s (changes a record accepted on the default branch)" % path)
    return refused


# ------------------------------------------------------------------------ the link check (#2490)
#
# Every ADR and PDR file in a working tree, what each `applies_to` and `supersedes` item resolves to, and the four
# clauses of docs/knowledge-graph.md: 1 a file that is not read as a record, 2 a record that declares nothing, 3 a
# declared item that resolves to nothing, 4 a supersession that does not add up. `graph.py` and `work.py pr` consume
# this; neither matches a path or an id itself. It changes nothing about what binds.

#: A record in one of these has been decided: it counts as a successor and its `supersedes` is an edge.
DECIDED = ("accepted", "superseded", "deprecated")
#: Clause 3 is not asked of a record that no longer governs.
RETIRED = ("superseded", "deprecated")


class Fault(NamedTuple):
    clause: int
    reason: str
    paths: tuple        # the record(s) it names, repository-relative
    item: str
    message: str        # the whole output line, escaped


class LinkReport(NamedTuple):
    records: List[dict]     # one per file in a record folder
    faults: List[Fault]
    note: str


def escaped(text):
    """`text` safe on one output line and in a node id: control, unprintable and undecodable characters escaped."""
    out = []
    for char in text:
        code = ord(char)
        if char == "\\":
            out.append("\\\\")
        elif 0xDC80 <= code <= 0xDCFF:                     # an undecodable byte, as surrogateescape carries it
            out.append("\\x%02x" % (code - 0xDC00))
        elif char.isprintable():
            out.append(char)
        else:
            out.append(("\\x%02x" if code < 0x80 else "\\u%04x" if code <= 0xFFFF else "\\U%08x") % code)
    return "".join(out)


def _fault(clause, reason, records, why, item=""):
    first = records[0]
    return Fault(clause, reason, tuple(one["path"] for one in records), item,
                 "clause %d: %s %s: %s" % (clause, first["kind"], escaped(first["path"]), why))


def _key_line(text, key):
    """The 1-based line that declares `key` (the last one wins, as the reader takes it), else 1."""
    found = [n for n, line in enumerate(_head(text), 1) if line.partition(":")[0].strip() == key]
    return found[-1] if found else 1


def _read_bytes(path):
    """At most READ_CAP + 1 bytes of the regular file at `path`, never following a link or waiting on a FIFO."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(path, flags), "rb") as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            raise OSError("not a regular file")
        return handle.read(architecture_doc.READ_CAP + 1)


def _parsed(name, data):
    """The parsed fields of one record's bytes. A byte-order mark is kept, as the binding reader keeps it."""
    text = data.decode("utf-8", "replace")
    return dict(record(name, text), data=data,
                lines={key: _key_line(text, key) for key in ("applies_to", "supersedes")})


def _parse_file(full, name):
    """(parsed fields, None), or (None, why) for a file that cannot be read."""
    try:
        data = _read_bytes(full)
    except OSError as exc:
        return None, "unreadable (%s)" % (exc.strerror or exc)
    if len(data) > architecture_doc.READ_CAP:
        return None, "over the %d-byte read cap" % architecture_doc.READ_CAP
    return _parsed(name, data), None


def _blank(kind, path, name):
    return {"kind": kind, "path": path, "name": name, "id": name[:-3] if is_record_name(name) else None,
            "unread": True, "unplaced": False, "data": None, "status": None, "statement": None, "must_not": None,
            "revisit_when": None, "applies_to": [], "supersedes": [], "targets": [], "unresolved": [],
            "lines": {"applies_to": 1, "supersedes": 1}}


def _tracked(repo_root):
    out = _git(repo_root, ["-c", "core.fsmonitor=false", "ls-files", "-s", "-z"])
    found = {}
    for entry in out.split(b"\0"):
        if entry:
            meta, _, path = entry.partition(b"\t")
            found.setdefault(os.fsdecode(path), meta.split()[1].decode("ascii"))
    return found


def _units(sdlc_dir):
    """{folded unit name: registry spelling}, or None where there is no registry folder to judge `feature:` against."""
    registry = _load("feature_registry")
    folder = registry.registry_dir(sdlc_dir)
    if not os.path.isdir(folder):
        return None
    return {registry.unit_key(name): name for name in registry.read(folder)}


def _resolve(item, tracked, units):
    """(targets, unresolved kind or None, why it is a fault or None) for one `applies_to` item. A target is
    ("repo", ""), ("feature", name) or ("path", tracked path)."""
    repo = [("repo", "")]
    prefix, colon, value = item.partition(":")
    value = value.strip()
    if colon and not value:
        return [], None, "has no value"
    if _unmatchable(item):
        return [], None, "can never match"
    if not colon:
        return repo, None if item.casefold() == "everything" else "decision_component", None
    if prefix == "contract":
        return repo, "decision_contract", None
    if prefix == "path":
        patterns = _path_patterns(_path_glob(value))        # once per item, not once per tracked file
        found = [("path", path) for path in tracked if any(fnmatch.fnmatchcase(path, p) for p in patterns)]
        return found, None, None if found else "matches no tracked file"
    if units is None:                                       # `feature:`, with no registry to judge it by
        return repo, None, None
    name = units.get(_load("feature_registry").unit_key(value))
    if name is None:
        return [], None, "names no unit in the feature registry"
    return [("feature", name)], None, None


def _declarations(records):
    """(declarer, item, target): every `supersedes` item of a read record. The target is the record of that id and the
    declarer's OWN kind, else None."""
    by_id = {(one["kind"], one["id"]): one for one in records if not one["unread"]}
    for one in records:
        for item in one["supersedes"]:
            yield one, item, by_id.get((one["kind"], item))


def supersede_links(records):
    """[(declarer, target)]: the supersessions that are in force, one `supersedes` edge each."""
    return [(one, target) for one, _, target in _declarations(records)
            if target is not None and target is not one and one["status"] in DECIDED
            and target["status"] == "superseded"]


def supersession_faults(records):
    """Clause 4, over parsed records only, so `work.py pr` can run it on the merge base too."""
    faults, succeeded = [], set()
    ids = {(one["kind"], one["id"]) for one in records if not one["unread"]}
    for one, item, target in _declarations(records):
        said = "supersedes %s" % escaped(item)
        if target is one:
            faults.append(_fault(4, "self", [one], "%s: a record cannot supersede itself" % said, item))
        elif target is None:
            other = "PDR" if one["kind"] == "ADR" else "ADR"
            if (other, item) in ids:
                faults.append(_fault(4, "other-kind", [one], "%s, which is of the other kind (%s)" % (said, other),
                                     item))
            else:
                faults.append(_fault(4, "missing", [one], "%s: there is no %s record %s"
                                     % (said, one["kind"], escaped(item)), item))
        elif one["status"] in DECIDED:
            succeeded.add((target["kind"], target["id"]))
            if target["status"] != "superseded":
                faults.append(_fault(4, "not-superseded", [one, target], "%s (%s), which is not superseded"
                                     % (said, escaped(target["path"])), item))
    for one in records:
        if one["status"] == "superseded" and (one["kind"], one["id"]) not in succeeded:
            faults.append(_fault(4, "no-successor", [one], "status is superseded but no accepted, superseded or "
                                 "deprecated record declares supersedes: %s" % escaped(one["id"])))
    return faults


def link_report(repo_root, sdlc_dir, tracked=None):
    """The records of the working tree at `repo_root`, their resolved targets and the faults. `sdlc_dir` is the OWNING
    checkout's `.sdlc` (config and feature registry). `tracked` is {path: blob id}; by default git's index is read.
    Cost: records x applies_to items x tracked files. Raises CannotTell, architecture_doc.Refusal or OSError."""
    folders, note = record_folders(sdlc_dir, repo_root)
    tracked = _tracked(repo_root) if tracked is None else tracked
    records, faults, units, seen = [], [], _units(sdlc_dir), {}
    for kind, folder in folders:
        entries = architecture_doc.record_entries(str(repo_root), os.path.join(str(repo_root), folder))
        parsed = {name: _parse_file(full, name) for name, full, problem in entries if problem is None}
        for name, _full, problem in entries:
            path = posixpath.join(folder, name)
            one = _blank(kind, path, name)
            one["index_oid"] = tracked.get(path)
            records.append(one)
            # every listed file must come back parsed: one the parser does not return is clause 1, not forgotten
            fields, why = (None, problem) if problem else parsed.get(name) or (None, None)
            if fields is None:
                one["unplaced"] = True
                faults.append(_fault(1, "unread", [one], "not read as a record: %s" % (why or "it was not parsed")))
                continue
            one.update(fields, id=one["id"], unread=False)
            if not one["applies_to"]:
                one["unplaced"] = True
                faults.append(_fault(2, "declares-nothing", [one], "it declares nothing under applies_to"))
            for item in one["applies_to"]:
                if item not in seen:
                    seen[item] = _resolve(item, tracked, units)
                targets, unresolved, why = seen[item]
                one["targets"] += targets
                if unresolved:
                    one["unresolved"].append(unresolved)
                if why and one["status"] not in RETIRED:
                    one["unplaced"] = True
                    faults.append(_fault(3, "item", [one], "applies_to item %s %s" % (escaped(item), why), item))
    faults += supersession_faults([one for one in records if not one["unread"]])
    if not records:
        _refuse_unread_config(repo_root, sdlc_dir)                              # #2505: never "none" unread
    return LinkReport(records, faults, note)


def follow(path, link_of):
    """(the real path behind the repository-relative `path`, [the links passed on the way]). `link_of(p)` is the target
    of the link at `p`, else None. The real path is None when it leaves the repository, is absolute or loops."""
    done, todo, links = [], path.split("/"), []
    while todo:
        part = todo.pop(0)
        if part == "..":
            if not done:
                return None, links
            done.pop()
        elif part not in ("", "."):
            here = "/".join(done + [part])
            target = link_of(here)
            if target is None:
                done.append(part)
                continue
            links.append(here)
            if len(links) > 40 or posixpath.isabs(target):
                return None, links
            todo = target.split("/") + todo
    return "/".join(done), links


def _link_at(repo_root, ref, path):
    """The target of the symlink committed as `path` at `ref`, or None when `path` is not one there."""
    entry = _git(repo_root, ["ls-tree", "-z", "--full-tree", ref, "--", path]).split(b"\0")[0]
    if not entry.startswith(b"120000 "):
        return None
    return _cat(repo_root, [entry.split()[2].decode("ascii")])[0].decode("utf-8", "replace")


def records_at(repo_root, ref, folders):
    """The parsed records committed at `ref`, for `supersession_faults` on a merge base. A folder is read behind the
    symlinks `ref` holds (git lists nothing through one); each record's path keeps the configured folder name."""
    found = []
    for kind, folder in folders:
        real = follow(folder, lambda part: _link_at(repo_root, ref, part))[0]
        for name, text in _read_folder(repo_root, ref, real) if real else []:
            path = posixpath.join(folder, name)
            found.append(dict(_blank(kind, path, name), unread=False, **{
                key: value for key, value in record(name, text).items() if key != "id"}))
    return found


def rings(repo_root, sdlc_dir):
    """{case-folded Container or Technology name: True when every inventory row naming it is ring `adopt`}. No document,
    no table, no Ring column or a blank cell is not `adopt`; a repository-URL system_root has no local document."""
    url, folder = records_folder(sdlc_dir, repo_root)
    if url:
        return {}
    path = os.path.join(str(repo_root), posixpath.dirname(folder), architecture_doc.DOC_NAME)
    if not os.path.lexists(path):
        return {}
    try:
        text = architecture_doc._read_bounded(path, os.path.dirname(path))
    except architecture_doc.Refusal as exc:
        raise CannotTell("the architecture document is unreadable: %s" % exc)
    table = architecture_doc._parse(text.split("\n")).table
    rows = [[architecture_doc._cell_name(cell) for cell in row.strip("|").split("|")]
            for row in table[:1] + architecture_doc._body_rows(table)]
    found = {}
    if rows and "ring" in rows[0]:
        column = rows[0].index("ring")
        for cells in rows[1:]:
            adopt = column < len(cells) and cells[column] == "adopt"
            for name in cells[:2]:
                found[name] = found.get(name, True) and adopt
    return found


def _blockers(text):
    """The case-folded text under the artifact's `## Blockers` heading(s)."""
    kept, inside = [], False
    for line in text.split("\n"):
        heading = architecture_doc._HEADING.match(line)
        if heading:
            inside = architecture_doc._norm_heading(architecture_doc._heading_text(heading.group(1))) == "blockers"
        elif inside:
            kept.append(line)
    return "\n".join(kept).casefold()


def missing_blockers(artifact_text, components, ring_of, records):
    """The components that need a Blocker: not ring `adopt`, in no accepted record's `applies_to` (a mention in prose
    does not count) and not named under `## Blockers`."""
    recorded = {item.casefold() for found in records for item in found["applies_to"]}
    blockers = _blockers(artifact_text)
    missing = []
    for component in components:
        name = component.strip().casefold()
        if ring_of.get(name) or name in recorded:
            continue
        if not re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(name), blockers):
            missing.append(component)
    return missing


def _parse_args(args):
    """(verb, options, artifact or goal, components), or None for a usage error."""
    opts = {"--base": "", "--sdlc": "", "--repo-root": ""}
    if not args or args[0] not in ("binding", "check-design", "brief", "check", "lint"):
        return None
    verb, rest, artifact, components = args[0], args[1:], "", []
    if verb in ("check-design", "brief", "check"):
        if not rest or rest[0].startswith("-"):
            return None
        artifact, rest = rest[0], rest[1:]
    if verb == "check-design":
        opts["--component"] = ""
    if verb == "check":
        opts["--stage"] = ""
    if len(rest) % 2 or any(flag not in opts for flag in rest[::2]):
        return None
    for flag, value in zip(rest[::2], rest[1::2]):
        opts[flag] = value
        if flag == "--component" and value.strip():
            components.append(value)
    if verb == "check-design" and not components:
        return None
    if opts.get("--stage") not in (None, "", "research", "plan"):
        return None
    return verb, opts, artifact, components


def _record_verb(args):
    """`record <goal> --choice <text> [--reason <text>]` -> exit code."""
    opts = {"--choice": "", "--reason": "", "--sdlc": "", "--repo-root": ""}
    goal, rest = (args[0], args[1:]) if args and not args[0].startswith("-") else ("", args)
    if not goal or len(rest) % 2 or any(flag not in opts for flag in rest[::2]):
        print(USAGE, file=sys.stderr)
        return 2
    opts.update(zip(rest[::2], rest[1::2]))
    if not opts["--choice"].strip():
        print(USAGE, file=sys.stderr)
        return 2
    sdlc_dir = opts["--sdlc"]
    if not sdlc_dir:                # `note` finds the main checkout itself; `owning_sdlc` would fall back silently
        try:
            root = opts["--repo-root"] or _git(os.getcwd(), ["rev-parse", "--show-toplevel"]).decode(
                "utf-8", "replace").rstrip("\n")
        except CannotTell as exc:
            print("decision not logged: %s" % exc, file=sys.stderr)
            return 1
        sdlc_dir = os.path.join(root, ".sdlc")
    out = _load("decision_record").log(sdlc_dir, "agent", goal, opts["--choice"], opts["--reason"])
    if out["error"]:
        return 1
    print("recorded decision %s" % out["id"] if out["id"]
          else "not recorded: the decision log is off (decision_log.enabled) or there is no .sdlc here")
    return 0


def _goal_documents(sdlc_dir, goal, stage):
    dossier = _load("reuse").dossier_text(sdlc_dir, goal)
    plan = _load("review_context")._phase_doc(sdlc_dir, goal, "plans")
    if stage == "research":
        return [("dossier", dossier, True)]
    if stage == "plan":
        return [("plan", plan, True), ("dossier", dossier, False)]
    return [("dossier or plan", dossier, True), ("dossier or plan", plan, True)]


def _records_verb(verb, opts, goal, sdlc_dir, repo_root):
    if verb == "lint":
        findings = lint(sdlc_dir, repo_root)
        for path, line, _, message in findings:
            print("%s:%d: %s" % (path, line, message))
        print("decisions lint: %d finding(s)" % len(findings))
        return 1 if findings else 0
    if verb == "brief":
        state, text = brief(sdlc_dir, goal, repo_root)
        print(text, file=sys.stderr if state == "unreadable" else sys.stdout)
        return 2 if state == "unreadable" else 0
    judged = judge(sdlc_dir, goal, _goal_documents(sdlc_dir, goal, opts["--stage"]), repo_root=repo_root)
    for line in judged.errors + judged.conflicts:
        print(line)
    if any(line.startswith("could not read decisions") for line in judged.errors):
        return 2
    if judged.errors or judged.conflicts:
        return 1
    print("check: %d applicable record(s) answered" % len(judged.applicable) if judged.applicable
          else judged.note or "no decision record applies")
    return 0


def main(argv):
    if any(arg in ("-h", "--help") for arg in argv[1:]):
        print(USAGE)
        return 0
    if argv[1:2] == ["record"]:
        return _record_verb(argv[2:])
    parsed = _parse_args(argv[1:])
    if parsed is None:
        print(USAGE, file=sys.stderr)
        return 2
    verb, opts, artifact, components = parsed
    try:
        repo_root = opts["--repo-root"] or _git(os.getcwd(), ["rev-parse", "--show-toplevel"]).decode(
            "utf-8", "replace").rstrip("\n")
        sdlc_dir = opts["--sdlc"] or owning_sdlc(opts["--repo-root"] or os.getcwd())
        if verb in ("brief", "check", "lint"):
            return _records_verb(verb, opts, artifact, sdlc_dir, repo_root)
        work = _load("work")
        remotes = _git(repo_root, ["remote"]).decode("utf-8", "replace").split()
        prefix = opts["--base"].partition("/")[0]
        remote = prefix if prefix in remotes else "origin"
        ref, why = default_ref(repo_root, sdlc_dir, remote, lambda: work._default_branch(repo_root, work._run))
        if ref is None:
            raise CannotTell(why)
        default = ref[len("refs/remotes/%s/" % remote):]
        bound = binding(repo_root, sdlc_dir, remote, default)
        if verb == "check-design":
            text = pathlib.Path(artifact).read_text(encoding="utf-8", errors="replace")
            missing = missing_blockers(text, components, rings(repo_root, sdlc_dir), bound.records)
    except (CannotTell, architecture_doc.Refusal, OSError) as exc:
        print("decisions: cannot tell which records are accepted: %s" % exc, file=sys.stderr)
        return 2
    if bound.note:
        print(bound.note)
    if verb == "check-design":
        for component in missing:
            print("%s: not ring adopt, no accepted ADR applies_to it, not named under ## Blockers" % component)
        if not missing:
            print("check-design: every component is adopt, recorded or a Blocker")
        return 1 if missing else 0
    if bound.note:
        return 0
    print("accepted records at refs/remotes/%s/%s (as fresh as the last fetch; nothing was fetched): %d"
          % (remote, default, len(bound.records)))
    for found in bound.records:
        print("%s  applies_to: %s" % (found["id"], ", ".join(found["applies_to"])))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
