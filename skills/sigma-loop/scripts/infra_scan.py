#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""New infrastructure in a diff (#665): one matcher, used by `risk-detect.sh` and by the PR review gate.

    python3 skills/sigma-loop/scripts/infra_scan.py detect [--sdlc D] [--repo-root R]      # unified diff on stdin
    python3 skills/sigma-loop/scripts/infra_scan.py check --base <ref> [--head <ref>] [--body <file>]
    python3 skills/sigma-loop/scripts/infra_scan.py pathspecs      # git pathspecs of every file that can carry a hit

`infra-components.json` lists brokers, datastores, caches, queues, identity providers and observability backends.
Package names match added lines of manifests only (a `.txt` or `.in` directly in a `requirements/` folder is one); image
names match `FROM`, `image:`, `repository:` and Helm chart dependency names. UTF-16 files and a byte-order mark are read.
Kubernetes manifests are not read. `docs/**` and `.sdlc/**` are not scanned. A name also removed in the same file is a version change.
Output never carries line text. `.sdlc/config.json` `architecture.new_infra: {"extend": [], "exclude": []}` of the
owning project (`decisions.owning_sdlc`) adjusts the list. Malformed, `check` and the review gate cannot tell; `detect`
says so on stderr and uses the built-in list, as it does when the owning project cannot be told.

`detect` exit 0: one `new-infra<TAB>{hit}` line per hit; 3: the input ended without the end marker of risk-detect.sh;
2: it cannot tell. `check` exit 0: clear (or, for a repository-URL system_root, not judged and said so); 1: a hit no
accepted decision record covers; 2: cannot tell, an empty diff included.

COST: only files that can carry a hit are rendered (`pathspecs`), so time and memory grow with the bytes of changed
manifests and image files (10x/100x of those: 10x/100x), not with other changed files; one of those files that is
itself huge is rendered whole. `check` uses at most seven diff/list git processes at any size. Read-only; rerun.
"""
from __future__ import annotations

import fnmatch
import importlib.util
import json
import os
import pathlib
import posixpath
import re
import sys

_HERE = pathlib.Path(__file__).resolve().parent
DATA = _HERE / "infra-components.json"


def _load(name):
    spec = importlib.util.spec_from_file_location(name, _HERE / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


decisions = _load("decisions")
CannotTell = decisions.CannotTell

CATEGORY = "new-infra"
END_MARKER = "# risk-detect:end"
NOT_SCANNED = ("docs/", ".sdlc/")
_PYTHON = ("*requirements*.txt", "constraints*.txt", "*requirements*.in", "constraints*.in", "pyproject.toml", "setup.py",
           "setup.cfg", "Pipfile")
_MANIFESTS = _PYTHON + ("package.json", "go.mod", "Cargo.toml", "pom.xml", "*.gradle*", "Gemfile", "*.csproj",
                         "*.versions.toml", "Directory.Packages.props")
_CHART = "Chart.yaml"
_IMAGE_FILES = ("Dockerfile*", "*.Dockerfile", "*.dockerfile", "Containerfile*", "*.Containerfile", "*.containerfile",
                "docker-compose*.yml", "docker-compose*.yaml", "compose*.yml", "compose*.yaml",
                _CHART, "values*.yaml", "values*.yml")
_COMMENT = ("#", "//", "<!--", "/*", "*", ";")
_TOKEN = re.compile(r"[A-Za-z0-9@][A-Za-z0-9@._/+-]*")
_FROM = re.compile(r"(?i)^\s*FROM\s+(?:--\S+\s+)*([^\s#]+)")
_IMAGE = re.compile(r"^\s*(?:-\s+)?(?:image|repository):\s*[\"']?([^\s\"'#]+)")
_CHART_NAME = re.compile(r"^(?:\s*-\s+|\s+)name:\s*[\"']?([^\s\"'#]+)")     # a list item or indented: a dependency
_HUNK = re.compile(r"^@@ -\S+ \+([0-9]+)")
# `--text`: a `-diff`/`binary` attribute or a NUL byte would replace the added lines with "Binary files differ"; only
# ever with `pathspecs()`, or every changed binary is rendered too. Context lines from `diff.interHunkContext` would
# shift line numbers. Renames are pinned on so a user's `diff.renames=false` cannot turn a move into an addition.
_DIFF = ["-c", "core.quotePath=false", "diff", "-U0", "--inter-hunk-context=0", "--find-renames", "--no-ext-diff",
         "--no-textconv", "--no-color", "--text", "--src-prefix=a/", "--dst-prefix=b/"]
USAGE = ("usage: infra_scan.py detect [--sdlc D] [--repo-root R] | "
         "check --base <ref> [--head <ref>] [--body <file>] [--sdlc D] [--repo-root R] | pathspecs")


def _named(base, patterns):
    return any(fnmatch.fnmatchcase(base, p) for p in patterns)


def _is_python(path):
    base = posixpath.basename(path)
    return _named(base, _PYTHON) or (base.endswith((".txt", ".in")) and posixpath.basename(posixpath.dirname(path))
                                     == "requirements")


def _is_manifest(path):
    return _is_python(path) or _named(posixpath.basename(path), _MANIFESTS)


def scannable(path):
    """Whether this file can carry a hit at all."""
    base = posixpath.basename(path)
    return not path.startswith(NOT_SCANNED) and (_is_manifest(path) or _named(base, _IMAGE_FILES))


def pathspecs():
    """`scannable`, as git pathspecs: git itself then never loads another file's blobs, and renames between scannable
    files are still paired (a file renamed into one from outside shows as added)."""
    globs = ["**/" + p for p in _MANIFESTS + _IMAGE_FILES] + ["**/requirements/*.txt", "**/requirements/*.in"]
    return [":(glob)" + g for g in globs] + [":(exclude)" + folder + "**" for folder in NOT_SCANNED]


def _fold(path, name):
    name = name.casefold()
    if _is_python(path):
        name = re.sub(r"[_.]+", "-", name)
    return name


def _package_tokens(base, line):
    if line.lstrip().startswith(_COMMENT):
        return []
    tokens = _TOKEN.findall(line)
    if base == "Cargo.toml" and line.lstrip().startswith("["):
        tokens += [t.rsplit(".", 1)[-1] for t in tokens]                  # [dependencies.lapin]
    if base == "go.mod":
        tokens = [re.sub(r"/v[0-9]+$", "", t) for t in tokens]
    return tokens


def _image_names(base, line):
    refs = [m.group(1) for m in (_FROM.match(line), _IMAGE.match(line)) if m]
    if base == _CHART:
        refs += [m.group(1) for m in (_CHART_NAME.match(line),) if m]
    names = []
    for ref in refs:
        if "://" in ref:                                                   # a chart repository URL, not an image
            continue
        parts = ref.split("@")[0].split("/")
        parts[-1] = parts[-1].split(":")[0]
        if len(parts) > 1 and ("." in parts[0] or ":" in parts[0] or parts[0] == "localhost"):
            parts = parts[1:]
        names += ["/".join(parts), parts[-1]]
    return names


def _matches(path, line, catalog):
    """The (listed name, component) pairs one diff line names."""
    base = posixpath.basename(path)
    found = []
    if _is_manifest(path):
        tokens = {_fold(path, t) for t in _package_tokens(base, line)}
        found += [(_fold(path, n), e["component"]) for e in catalog for n in e["names"] if _fold(path, n) in tokens]
    if _named(base, _IMAGE_FILES):
        images = {n.casefold() for n in _image_names(base, line)}
        found += [(n.casefold(), e["component"]) for e in catalog for n in e["images"] if n.casefold() in images]
    return found


def _new_path(raw):
    raw = raw.split("\t")[0].strip().strip('"')
    return raw[2:] if raw.startswith("b/") else ""


def _sections(text):
    """(path, [(line number, added text)], [removed text]) per file section of a unified diff. NULs are dropped, so a
    UTF-16 file reads as its text, and a byte-order mark (`\ufeff`, or `\ufffd` from a UTF-16 one) is stripped from the
    start of a line."""
    path, added, removed, number, inhunk = "", [], [], 0, False
    for line in text.replace("\0", "").split("\n"):
        line = line.rstrip("\r")
        if line.startswith("diff --git "):
            yield path, added, removed
            path, added, removed, inhunk = "", [], [], False
        elif not inhunk and line.startswith("+++ "):
            path = _new_path(line[4:])
        elif line.startswith("@@ "):
            hunk = _HUNK.match(line)
            number, inhunk = int(hunk.group(1)) if hunk else 0, True
        elif inhunk and line.startswith("+"):
            added.append((number, line[1:].lstrip("\ufeff\ufffd")))
            number += 1
        elif inhunk and line.startswith("-"):
            removed.append(line[1:].lstrip("\ufeff\ufffd"))
    yield path, added, removed


def scan_diff(text, catalog):
    """The hits of a unified diff: `{category, file, line, pattern_id}`, pattern_id being the component."""
    hits, seen = [], set()
    for path, added, removed in _sections(text):
        if not scannable(path):
            continue
        gone = {name for line in removed for name, _ in _matches(path, line, catalog)}
        for number, line in added:
            for name, component in _matches(path, line, catalog):
                key = (path, number, component)
                if name not in gone and key not in seen:
                    seen.add(key)
                    hits.append({"category": CATEGORY, "file": path, "line": number, "pattern_id": component})
    return hits


def _strings(value):
    return isinstance(value, list) and all(isinstance(item, str) and item.strip() for item in value)


def _overrides(sdlc_dir):
    """(extend, exclude, problem). `problem` is None, or (path, error) for a value that cannot be read: then nothing is
    added or excluded, and the caller says so (`catalog`) or refuses (`scan`). No config file is no problem, nor is
    no `sdlc_dir` (the built-in list)."""
    if sdlc_dir is None:
        return [], [], None
    path = os.path.join(str(sdlc_dir), "config.json")
    try:
        config = json.loads(pathlib.Path(path).read_text(encoding="utf-8-sig"))
        architecture = config.get("architecture", {}) if isinstance(config, dict) else None
        block = architecture.get("new_infra", {}) if isinstance(architecture, dict) else None
        if not isinstance(block, dict):
            raise ValueError('the config, its "architecture" and "architecture.new_infra" must each be an object, '
                             'e.g. {"extend": [], "exclude": []}')
        extend, exclude = block.get("extend", []), block.get("exclude", [])
        if not _strings(extend) or not _strings(exclude):
            raise ValueError("extend and exclude must be lists of names")
    except FileNotFoundError:
        return [], [], None
    except (OSError, ValueError) as exc:
        return [], [], (path, exc)
    return extend, exclude, None


def catalog(sdlc_dir):
    try:
        entries = [{"component": str(e["component"]), "names": list(e["names"]), "images": list(e["images"])}
                   for e in json.loads(DATA.read_text(encoding="utf-8"))]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise CannotTell("the component list %s is unreadable: %s" % (DATA, exc))
    extend, exclude, problem = _overrides(sdlc_dir)
    if problem:
        print("infra_scan: architecture.new_infra in %s is ignored: %s" % problem, file=sys.stderr)
    entries += [{"component": item, "names": [item], "images": [item]} for item in extend]
    dropped = {item.casefold() for item in exclude}
    kept = [e for e in entries if e["component"].casefold() not in dropped]
    for entry in kept:
        for key in ("names", "images"):
            entry[key] = [n for n in entry[key] if n.casefold() not in dropped]
    return kept


def _untracked(repo_root):
    """(paths, an all-added diff of those that can carry a hit)."""
    listed = decisions._git(repo_root, ["ls-files", "--others", "--exclude-standard", "-z"])
    paths = [p for p in listed.decode("utf-8", "replace").split("\0") if p and not p.startswith(".sdlc/")]
    rendered = []
    for path in paths:
        full = os.path.join(str(repo_root), path)
        if not scannable(path) or os.path.islink(full) or not os.path.isfile(full):
            continue
        try:
            with open(full, "rb") as handle:
                raw = handle.read(decisions.architecture_doc.READ_CAP + 1)
        except OSError as exc:
            raise CannotTell("untracked %s is unreadable: %s" % (path, exc))
        decisions._capped(len(raw), path)
        lines = "".join("+%s\n" % line for line in raw.decode("utf-8", "replace").split("\n"))
        rendered.append("diff --git a/%s b/%s\n+++ b/%s\n@@ -0,0 +1 @@\n%s" % (path, path, path, lines))
    return paths, "".join(rendered)


def scan(repo_root, base, head, sdlc_dir):
    """(hits, empty) for `base...head`; with no `head`, the staged, unstaged and untracked change too. A malformed
    `new_infra` override is CannotTell, hits or not: the list to judge against is unknown."""
    problem = _overrides(sdlc_dir)[2]
    if problem:
        raise CannotTell("architecture.new_infra in %s is malformed, so nothing was judged: %s" % problem)
    for ref in (base, head or "HEAD"):
        decisions._git(repo_root, ["rev-parse", "--verify", "--end-of-options", ref + "^{commit}"])
    ranges = [["%s...%s" % (base, head or "HEAD")]] + ([] if head else [["--cached"], []])
    text = "".join(decisions._git(repo_root, _DIFF + extra + ["--"] + pathspecs()).decode("utf-8", "replace")
                   for extra in ranges)
    # Empty is about the whole change, not the files rendered; listing names loads no blob.
    changed = any(decisions._git(repo_root, ["diff", "--name-only", "--no-renames", "-z"] + extra + ["--"])
                  for extra in ranges)
    paths, rendered = ([], "") if head else _untracked(repo_root)
    return scan_diff(text + rendered, catalog(sdlc_dir)), not changed and not paths


def uncovered(hits, records, body):
    """(hit, ids of accepted records that apply to it) for each hit whose covering record the body does not name.
    Coverage is one accepted record that BOTH lists the component in `applies_to` and is named by id in `body`."""
    missing = []
    for hit in hits:
        component = hit["pattern_id"].casefold()
        covering = [r["id"] for r in records if component in {item.casefold() for item in r["applies_to"]}]
        if not any(re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(found), body) for found in covering):
            missing.append((hit, covering))
    return missing


def describe(hit, covering=None):
    text = "%s:%d %s" % (hit["file"], hit["line"], hit["pattern_id"])
    if covering is None:
        return text
    if covering:
        return text + ": covered by %s, not named in the body" % ", ".join(covering)
    return text + ": no accepted ADR applies_to it"


def _default_ref_name(repo_root, remote):
    """The default branch: GitHub's answer, else the remote's recorded HEAD (a host with no GitHub)."""
    work = _load("work")
    default = work._default_branch(repo_root, work._run)
    if default:
        return default
    prefix = "refs/remotes/%s/" % remote
    try:
        ref = decisions._git(repo_root, ["symbolic-ref", prefix + "HEAD"]).decode("utf-8", "replace").strip()
    except CannotTell:
        ref = ""
    if not ref.startswith(prefix):
        raise CannotTell("could not read the default branch of %s (run `git remote set-head %s --auto`)"
                         % (remote, remote))
    return ref[len(prefix):]


def _check(opts):
    repo_root = decisions._git(opts["--repo-root"] or os.getcwd(),
                               ["rev-parse", "--show-toplevel"]).decode("utf-8", "replace").rstrip("\n")
    sdlc_dir = opts["--sdlc"] or decisions.owning_sdlc(opts["--repo-root"] or os.getcwd())
    body = ""
    if opts["--body"]:
        with open(opts["--body"], encoding="utf-8", errors="replace") as handle:
            body = handle.read()
    hits, empty = scan(repo_root, opts["--base"], opts["--head"], sdlc_dir)
    if empty:
        raise CannotTell("the diff against %s is empty, so nothing was judged (run it in the goal worktree)"
                         % opts["--base"])
    if not hits:
        print("new-infra: none")
        return 0
    url, _ = decisions.records_folder(sdlc_dir, repo_root)
    if url:
        for hit in hits:
            print(describe(hit))
        print("new-infra NOT JUDGED: records live at %s" % url)
        return 0
    remotes = decisions._git(repo_root, ["remote"]).decode("utf-8", "replace").split()
    prefix = opts["--base"].partition("/")[0]
    remote = prefix if prefix in remotes else "origin"
    bound = decisions.binding(repo_root, sdlc_dir, remote, _default_ref_name(repo_root, remote))
    missing = uncovered(hits, bound.records, body)
    for hit, covering in missing:
        print(describe(hit, covering))
    if not missing:
        print("new-infra: every hit is covered by an accepted ADR named in the body")
    return 1 if missing else 0


def _detect(opts):
    text = sys.stdin.buffer.read().decode("utf-8", "replace")
    if not text.rstrip("\n").endswith(END_MARKER):
        return 3
    repo_root = opts["--repo-root"] or os.getcwd()
    sdlc_dir = opts["--sdlc"] or None
    if not sdlc_dir:
        try:
            sdlc_dir = decisions.owning_sdlc(repo_root)
        except CannotTell as exc:                        # the hook still reports; `check` and the gate refuse
            print("infra_scan: using the built-in list, no config read: %s" % exc, file=sys.stderr)
    for hit in scan_diff(text, catalog(sdlc_dir)):
        print("%s\t%s" % (CATEGORY, json.dumps(hit, separators=(",", ":"))))
    return 0


def _parse_args(args):
    known = {"pathspecs": (), "detect": ("--sdlc", "--repo-root"), "check": ("--base", "--head", "--body", "--sdlc", "--repo-root")}
    if not args or args[0] not in known:
        return None
    rest = args[1:]
    if len(rest) % 2 or any(flag not in known[args[0]] for flag in rest[::2]):
        return None
    opts = dict.fromkeys(known[args[0]], "")
    opts.update(zip(rest[::2], rest[1::2]))
    if args[0] == "check" and not opts["--base"]:
        return None
    return args[0], opts


def main(argv):
    if any(arg in ("-h", "--help") for arg in argv[1:]):
        print(USAGE)
        return 0
    parsed = _parse_args(argv[1:])
    if parsed is None:
        print(USAGE, file=sys.stderr)
        return 2
    verb, opts = parsed
    if verb == "pathspecs":
        print("\n".join(pathspecs()))
        return 0
    try:
        return _detect(opts) if verb == "detect" else _check(opts)
    except Exception as exc:          # noqa: BLE001 - an uncaught error exits 1, which reads as a finding
        print("infra_scan: cannot tell: %s" % exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
