#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Technology decision records (#665): the one record parser and the one default-branch reader.

A record is `<architecture.system_root>/decisions/YYYY-MM-DD-<slug>.md`; the format is in `docs/architecture-doc.md`.
ONLY the default branch's copy binds, so `binding` reads `refs/remotes/<remote>/<default>` through git and never the
working tree. The ref is as fresh as the last fetch; nothing here fetches. Every failure raises `CannotTell`: "no
records" is only ever said about a ref that was read.

    python3 skills/sigma-loop/scripts/decisions.py binding [--base <ref>] [--sdlc D] [--repo-root R]
    python3 skills/sigma-loop/scripts/decisions.py check-design <artifact> --component <name> [--component <name>]

`check-design` reports each component of a design that is not ring `adopt` in the Technology inventory, has no accepted
record listing it in `applies_to`, and is not named under the artifact's `## Blockers`. Exit 0: `binding` listed the
records, or `check-design` found nothing to report; 1: it did; 2: usage, or it cannot tell.

COST: the reader is two git processes at any record count; the bytes read grow linearly with the records, each capped
at the linter's READ_CAP. No lock, table, network write or background process; recovery is "run it again".
"""
from __future__ import annotations

import datetime
import importlib.util
import os
import pathlib
import posixpath
import re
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
         "check-design <artifact> --component <name> [--component <name> ...]")


class CannotTell(Exception):
    """The records could not be read. Never to be read as "there are none"."""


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


def _unquote(value):
    return value.strip().strip("\"'").strip()


def _text_field(values, key):
    """None when the key is absent; "" when it is empty or a block scalar (the flat reader cannot read one)."""
    if key not in values:
        return None
    value = _unquote(values[key])
    return "" if _BLOCK_SCALAR.fullmatch(value) else value


def _block_list(head):
    """The `- item` lines under `applies_to:`, which the flat reader reads as an empty value."""
    lines = head.splitlines()
    keys = [i for i, line in enumerate(lines) if line.partition(":")[0].strip() == "applies_to"]
    items = []
    for line in lines[keys[-1] + 1:]:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if not stripped.startswith("- "):
            break
        items.append(stripped[2:])
    return items


def _applies_to(text, values):
    if "applies_to" not in values:
        return []
    value = values["applies_to"].strip()
    if not value:
        items = _block_list(text[:len(text) - len(frontmatter.strip(text))])
    elif _BLOCK_SCALAR.fullmatch(value):
        items = []
    else:
        if value.startswith("[") and value.endswith("]"):
            value = value[1:-1]
        items = value.split(",")
    return [_unquote(item) for item in items if _unquote(item)]


def record(name, text):
    """One record as `{id, status, statement, must_not, applies_to, revisit_when}`; the id is the file stem. A status
    outside STATUSES is None and never binds; so is every field of a file with no frontmatter (a byte-order mark
    included)."""
    values = frontmatter.parse(text)
    status = _unquote(values.get("status", "")).casefold()
    stem = posixpath.basename(name)
    return {"id": stem[:-3] if stem.endswith(".md") else stem,
            "status": status if status in STATUSES else None,
            "statement": _text_field(values, "statement"),
            "must_not": _text_field(values, "must_not"),
            "applies_to": _applies_to(text, values),
            "revisit_when": _text_field(values, "revisit_when")}


def records_folder(sdlc_dir, repo_root):
    """(url, None) for a repository-URL system_root, else (None, the repository-relative `decisions` folder)."""
    resolved = architecture_doc.resolve_system_root(str(sdlc_dir), str(repo_root))
    if resolved.form == "invalid":
        raise CannotTell(resolved.error)
    if resolved.form == "url":
        return resolved.value, None
    return None, posixpath.normpath(posixpath.join(resolved.value, "decisions"))


def _git(repo_root, args, data=None):
    env = {k: v for k, v in os.environ.items() if k not in _LOCATION_VARS | PATHSPEC_VARS}
    try:
        proc = subprocess.run(["git", "-C", str(repo_root), *args], input=data, capture_output=True, env=env)
    except OSError as exc:
        raise CannotTell("git could not run: %s" % exc)
    if proc.returncode != 0:
        raise CannotTell("git %s failed: %s" % (args[0], proc.stderr.decode("utf-8", "replace").strip()))
    return proc.stdout


def owning_sdlc(repo_root):
    """The `.sdlc` of the checkout that owns this worktree (the config is not in a goal worktree)."""
    try:
        common = _git(repo_root, ["rev-parse", "--git-common-dir"]).decode("utf-8", "replace").strip()
    except CannotTell:
        return os.path.join(str(repo_root), ".sdlc")
    common = os.path.abspath(os.path.join(str(repo_root), common))
    root = os.path.dirname(common) if os.path.basename(common) == ".git" else str(repo_root)
    return os.path.join(root, ".sdlc")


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


def binding(repo_root, sdlc_dir, remote, default):
    """The accepted records on `refs/remotes/<remote>/<default>`. An absent folder on a readable ref is no records."""
    url, folder = records_folder(sdlc_dir, repo_root)
    if url:
        return Binding([], "decision records live at %s: not read" % url)
    ref = "refs/remotes/%s/%s" % (remote, default)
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
    records = [record(name, blob.decode("utf-8", "replace")) for name, blob in zip(names, _cat(repo_root, oids))]
    return Binding([r for r in records if r["status"] == ACCEPTED], "")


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
    """(verb, options, artifact, components), or None for a usage error."""
    opts = {"--base": "", "--sdlc": "", "--repo-root": ""}
    if not args or args[0] not in ("binding", "check-design"):
        return None
    verb, rest, artifact, components = args[0], args[1:], "", []
    if verb == "check-design":
        if not rest or rest[0].startswith("-"):
            return None
        artifact, rest = rest[0], rest[1:]
        opts["--component"] = ""
    if len(rest) % 2 or any(flag not in opts for flag in rest[::2]):
        return None
    for flag, value in zip(rest[::2], rest[1::2]):
        opts[flag] = value
        if flag == "--component" and value.strip():
            components.append(value)
    if verb == "check-design" and not components:
        return None
    return verb, opts, artifact, components


def main(argv):
    if any(arg in ("-h", "--help") for arg in argv[1:]):
        print(USAGE)
        return 0
    parsed = _parse_args(argv[1:])
    if parsed is None:
        print(USAGE, file=sys.stderr)
        return 2
    verb, opts, artifact, components = parsed
    try:
        repo_root = opts["--repo-root"] or _git(os.getcwd(), ["rev-parse", "--show-toplevel"]).decode(
            "utf-8", "replace").rstrip("\n")
        sdlc_dir = opts["--sdlc"] or owning_sdlc(repo_root)
        work = _load("work")
        remotes = _git(repo_root, ["remote"]).decode("utf-8", "replace").split()
        prefix = opts["--base"].partition("/")[0]
        remote = prefix if prefix in remotes else "origin"
        default = work._default_branch(repo_root, work._run)
        if not default:
            raise CannotTell("could not read the default branch of %s" % remote)
        bound = binding(repo_root, sdlc_dir, remote, default)
        if verb == "check-design":
            text = pathlib.Path(artifact).read_text(encoding="utf-8", errors="replace")
            missing = missing_blockers(text, components, rings(repo_root, sdlc_dir), bound.records)
    except (CannotTell, OSError) as exc:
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
