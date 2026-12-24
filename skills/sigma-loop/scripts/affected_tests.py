"""Affected-only verify on a feature branch (#2321). On by default; every doubt runs the full suite and says why.

Only `verify.affected.enabled: false` turns it off. A goal whose base is `feature/<unit>` runs
`verify.affected.command` (holding `{files}`) over a selection instead of the whole `verify.command`; with none
configured the command is derived from a plain pytest `verify.command` (`derive`), else the full command runs:

  selection = the test files named by the plan's `## Test map`  +  the per-feature group  +  the always-run set
              (+ when a recorded dependency map exists, #2399: every changed test file and every test file whose recorded
              dependencies include a changed path; and, #2454, every test file on disk that is no key in the map: it ran with no
              entry or was added after the map was recorded, so nothing says what it depends on and it fails closed).

The recorded map is `tools/test_deps.json` (or `verify.affected.map`), the file `tools/test_deps.py merge` writes. It is read
only; it FAILS CLOSED to a full run when it is unreadable, older than `verify.affected.map_max_age_days` (default 7), or a
changed production file (under `skills/`, `hooks/`, `tools/`, or any path the map knows as a dependency target) has no
recorded dependent. No map file at the default path: selection is exactly as above.

The always-run set is `<sdlc>/affected/always.txt` (one path per line, `#` comments): inventory and ratchet tests no plan
names. Each listed file that exists joins every selection; a missing one is counted in `omitted`, never a full-suite
fallback. All three lists pass `listed_problem` (#2390): a path must resolve inside the repository and be a regular file. It is read-only here: this module never writes it.

The group is `<sdlc>/affected/<unit>/<goal>.txt` in the goal's worktree, one file per goal so concurrent goals never
conflict on a line; a green affected run writes the goal's own file and `work.py commit` stages it with the rest, so
new tests join the group when the goal lands on the feature branch. Nothing is written in the root checkout.

FAIL CLOSED: anything this module cannot judge returns `full: True` with a reason. Not a feature base, no plan or
`## Test map`, a map entry that is UNTESTABLE / runner-form / missing on disk, a change to shared test or build config,
a command without `{files}`, none configured and none derivable, no verify trust, or any exception.

Under the git-local grant the selection runs as above. Under the environment approval alone (#2535) it runs only with a
SECOND, separate operator approval of the affected template (`shell_policy.affected_refusal`), only when every selected
file is a plain `tests/.../test_*.py` path and the approved `verify.command` line does not leave it out
(`environment_problem`). Without all of that: "the environment approval cannot cover the affected command" (or the
specific doubt) and the full command. `addopts`/`testpaths` exclusions in pytest's ini files are not read.

LIMITS (stated, not measured). Impact is the plan's declared Test map plus the group, not computed from imports: a
coupling the plan did not declare is caught at the full landing run, not before. No speedup has been measured on a
large suite. The evidence this produces carries `scope: "affected"`, which `state.done_refusal` refuses off a
feature base, and `feature_land` re-runs the whole `verify.command` regardless of this setting.
"""
import collections
import datetime
import fnmatch
import importlib.util
import json
import pathlib
import posixpath
import re
import shlex
import subprocess
import urllib.parse

FEATURE_PREFIX = "feature/"
_SAFE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
#: Paths whose change can alter how every test runs; an edit to one is never judged, it runs everything.
_SHARED = re.compile(r"(^|/)(conftest\.py|pyproject\.toml|setup\.cfg|setup\.py|pytest\.ini|\.pytest\.ini|\.?pytest\.toml|tox\.ini|noxfile\.py|"
                     r"requirements[^/]*\.txt|package\.json|package-lock\.json|Pipfile(\.lock)?|poetry\.lock)$")


def _reuse():
    spec = importlib.util.spec_from_file_location("reuse_for_affected", pathlib.Path(__file__).with_name("reuse.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_FLAG = re.compile(r"--?[A-Za-z][A-Za-z0-9_=.,:+/-]*")


#: Options whose value is the NEXT word, with the only shape that value may take. A value that could be a path would
#: change what pytest collects (`-n auto tests` runs `tests`), so each is closed to a plugin name or a worker count.
_VALUE_FLAGS = {"-p": re.compile(r"(no:)?[A-Za-z_][A-Za-z0-9_.]*"), "-n": re.compile(r"auto|logical|[0-9]+")}


#: Words after which pytest still reads the next word as a path: clustered booleans, `-r<chars>`, and an option with its
#: value attached. Any other option may take the next word (`--cov` takes an optional one), so it would eat a test file.
_SELF_CONTAINED = re.compile(r"-[qvxsl]+|-r[A-Za-z]+|-[npkmWco].+|--[^=]+=.*")


def _takes_next(word):
    return word.startswith("-") and word != "--" and _SELF_CONTAINED.fullmatch(word) is None


def _derive(command):
    """-> (`<command> {files}`, None) or (None, the real reason `command` cannot be derived from, #2351)."""
    if not isinstance(command, str) or not command.strip():
        return None, "verify.command is not set"
    if "\n" in command or "\r" in command:
        return None, "verify.command spans more than one line"
    words = command.split()
    if words[:1] == ["pytest"]:
        flags = words[1:]
    elif words[:1] in (["python"], ["python3"]) and words[1:3] == ["-m", "pytest"]:
        flags = words[3:]
    else:
        return None, "verify.command is not `pytest` or `python -m pytest`"
    pending = None
    for flag in flags:
        flag = flag.replace("{workers}", "1")
        if pending is not None:
            if not pending.fullmatch(flag):
                return None, "the value `%s` after the option is not a plugin name or a worker count" % flag
            pending = None
        elif flag in _VALUE_FLAGS:
            pending = _VALUE_FLAGS[flag]
        elif not _FLAG.fullmatch(flag):
            return None, ("verify.command has a word that is not a flag (`%s`): a path pytest would run alone, or an option's "
                          "value (as in `-k foo`) that narrows what it runs, so it runs in full" % flag)
    if pending is not None:
        return None, "an option at the end of verify.command is missing its value"
    end = " -- {files}" if flags and _takes_next(flags[-1]) else " {files}"
    return command.strip() + end, None


def derive(command):
    """-> `<command> {files}` when `command` is `pytest` or `python[3] -m pytest` followed only by self-contained
    flags, else None. `-p <plugin>` and `-n <workers>` take their value as the next word, accepted only in the shape
    in `_VALUE_FLAGS`; any other separate value reads like a path, so it is not derived (#2336)."""
    return _derive(command)[0]


def settings(config):
    """-> None when off (`enabled: false`, or `verify` is not an object), else {"command": str} or {"error": str}."""
    verify = (config or {}).get("verify")
    if not isinstance(verify, dict):
        return None
    block = verify.get("affected", {})
    if not isinstance(block, dict):
        return {"error": "verify.affected is not an object"}
    if block.get("enabled") is False:
        return None
    if block.get("enabled", True) is not True:
        return {"error": "verify.affected.enabled is neither true nor false"}
    command = block.get("command")
    if command in (None, ""):
        command, why = _derive(verify.get("command"))
        if command is None:
            return {"error": "no verify.affected.command, and " + why}
    if not isinstance(command, str) or "{files}" not in command:
        return {"error": "verify.affected.command must be a string containing {files}"}
    return {"command": command}


def applies(config, base):
    """`settings`, but None off a feature base unless `enabled: true` is written: the default says nothing there."""
    conf = settings(config)
    if conf is None or unit_of(base) is not None:
        return conf
    block = config["verify"].get("affected")
    return conf if isinstance(block, dict) and block.get("enabled") is True else None


def not_applicable_reason(config, base):
    """Why `applies` said nothing (#2337): the line a before run prints when it did not select."""
    if settings(config) is None:
        return "verify.affected is off (enabled: false, or no verify block)"
    return ("the goal's base is not a feature branch (base: %s); write verify.affected.enabled: true to select there"
            % (base or "none"))


# ---------------------------------------------------------------- #2535: the run under the environment approval only

_APPENDABLE = re.compile(r"tests/(?:[A-Za-z0-9._-]+/)*test_[A-Za-z0-9._-]*\.py")
#: pytest options that take their value as the NEXT word, so it is not read as a test path. An option missing here
#: has its value read as a path, which can only force the full run.
_TAKES_VALUE = frozenset(("-n", "-p", "-k", "-m", "-c", "-o", "-W", "-r", "--tb", "--maxfail", "--durations",
                          "--rootdir", "--confcutdir", "--junitxml", "--cov", "--cov-report", "--timeout", "--dist",
                          "--color", "--import-mode", "--log-level", "--capture", "--basetemp"))
_EXCLUDERS = ("--ignore", "--ignore-glob", "--deselect")


#: Directory names pytest's default `norecursedirs` skips (with any starting `.`); naming a file would run it anyway.
_NOT_COLLECTED = frozenset(("build", "dist", "venv", "node_modules", "_darcs", "CVS", "{arch}"))


def appendable(name):
    """Whether `name` may be appended to a command run under the environment approval: a plain test module under
    `tests/`, with nothing a shell or pytest reads as anything else."""
    return (_APPENDABLE.fullmatch(name) is not None
            and not any(part.startswith(".") or part in _NOT_COLLECTED or part.endswith(".egg")
                        for part in name.split("/")))


def _under_path(name, path):
    path = posixpath.normpath(path)
    return path == "." or name == path or name.startswith(path + "/")


def _excluded(files, command):
    """-> why appending `files` could run what the approved `command` leaves out, else None. Reads the command line
    only: an `addopts` or `testpaths` exclusion in pytest's ini files is NOT seen (docs/threat-model.md)."""
    if not isinstance(command, str) or not command or re.search(r"[;&|<>$`()#\r\n\x00]", command):
        return "the approved verify command could not be read for exclusions"
    try:
        words = shlex.split(command)
    except ValueError:
        return "the approved verify command could not be split"
    if words[:1] == ["pytest"]:
        rest = words[1:]
    elif len(words) > 2 and re.fullmatch(r"python[0-9.]*", words[0]) and words[1:3] == ["-m", "pytest"]:
        rest = words[3:]
    else:
        return "the approved verify command is not a plain pytest call, so what it leaves out is unknown"
    if any(key in word for word in rest for key in ("addopts", "testpaths", "norecursedirs")):
        return "the approved verify command overrides what pytest collects"
    paths, excluded = [], []
    queue = collections.deque(rest)

    def skip_value():                      # as argparse does, never take a following option for a value
        if queue and not queue[0].startswith("-"):
            queue.popleft()

    while queue:
        word = queue.popleft()
        if word == "--":
            paths.extend(queue)
            break
        elif word.startswith("@"):
            return "the approved verify command reads arguments from a file"
        elif word.startswith("--"):
            flag, eq, value = word.partition("=")
            if flag in _EXCLUDERS:
                excluded.append((flag, value if eq else (queue.popleft() if queue else "")))
            elif any(full.startswith(flag) for full in _EXCLUDERS):
                return "the approved verify command abbreviates an exclusion option"
            elif not eq and flag in _TAKES_VALUE:
                skip_value()
        elif word.startswith("-"):
            if word in _TAKES_VALUE:
                skip_value()
        else:
            paths.append(word)
    for name in files:
        if paths and not any(_under_path(name, p) for p in paths):
            return "a selected file is outside the paths the approved verify command names (%s)" % name
        parts = name.split("/")
        prefixes = ["/".join(parts[:n]) for n in range(1, len(parts) + 1)]
        for flag, value in excluded:
            if not value or value.startswith("/"):
                return "the approved verify command has an exclusion that cannot be compared"
            if flag == "--ignore":
                hit = _under_path(name, value)
            elif flag == "--deselect":
                hit = _under_path(name, value.split("::")[0])
            else:
                glob = value[2:] if value.startswith("./") else value
                hit = any(fnmatch.fnmatch(p, glob) or fnmatch.fnmatch("/root/" + p, glob) for p in prefixes)
            if hit:
                return "the approved verify command leaves a selected file out (%s)" % name
    return None


def environment_problem(template, files, approval, command):
    """-> None when the affected run may happen on the environment approval alone, else why the full run is used.
    `approval` is `shell_policy.affected_refusal` bound to the repository, `command` the approved verify.command. A
    doubt about ONE file makes the whole run full: a file is never dropped from a run that still says affected-only."""
    why = approval(template)
    if why:
        return why
    try:
        before = shlex.split(template)[:-1]                  # the shell's words: `'--cov'` is `--cov`
    except ValueError:
        return "the affected command does not parse as shell words"
    if before and _takes_next(before[-1]):
        return "the affected command's last option could take a test file as its value; end it in `-- {files}`"
    bad = [name for name in files if not appendable(name)]
    if bad:
        return "a selected file is not a plain test module under tests/ (%r)" % bad[0]
    return _excluded(files, command)


def _full(reason):
    return {"full": True, "files": [], "omitted": 0, "command": None, "reason": reason, "group": 0,
            "always": 0, "from_map": None, "from_dirs": None, "unmapped": None}


DEFAULT_MAP = "tools/test_deps.json"
DEFAULT_MAP_MAX_AGE_DAYS = 7
#: A changed path under one of these roots is production code: with no recorded dependent it is never ignored.
_PRODUCTION_ROOTS = ("skills/", "hooks/", "tools/")
_STAMP = "%Y-%m-%dT%H:%M:%SZ"


def _now():
    return datetime.datetime.now(datetime.timezone.utc)


def _map_settings(config):
    """-> (relative map path, explicit?, max age in days, None) or (None, None, None, why not)."""
    block = ((config or {}).get("verify") or {}).get("affected")
    block = block if isinstance(block, dict) else {}
    name = block.get("map")
    if name is not None and (not isinstance(name, str) or not name.strip()):
        return None, None, None, "verify.affected.map is not a path"
    age = block.get("map_max_age_days", DEFAULT_MAP_MAX_AGE_DAYS)
    if isinstance(age, bool) or not isinstance(age, (int, float)) or age <= 0:
        return None, None, None, "verify.affected.map_max_age_days is not a positive number"
    return (name or DEFAULT_MAP), name is not None, age, None


def _load_map(root, name, explicit, max_age):
    """-> (None, None) when there is no map to consult (nothing configured, no file at the default path),
    (files {test: set(paths)}, dirs {test: [dir/]}, None) for a fresh readable map, or (None, None, reason) when the
    selection must be full. Version 1 maps have no `dirs`; version 2 maps (#2433) add directory edges."""
    path = pathlib.Path(root) / name
    if not explicit and not path.exists():
        return None, None, None
    why = listed_problem(root, name)
    if why:
        return None, None, "the recorded dependency map is unusable: %s (%s)" % (why, name)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("version") not in (1, 2) or not isinstance(data.get("files"), dict):
            raise ValueError("not a version 1 or 2 map")
        raw_dirs = data.get("dirs", {}) if data["version"] == 2 else {}
        if not isinstance(raw_dirs, dict):
            raise ValueError("a malformed dirs entry")
        dirs = {}
        for test, ds in raw_dirs.items():
            if not isinstance(ds, list) or not all(isinstance(d, str) and d.endswith("/") and not d.startswith("/") and ".." not in d.split("/") for d in ds):
                raise ValueError("a malformed directory edge")
            dirs[pathlib.PurePosixPath(test).as_posix()] = ["./" if d == "./" else pathlib.PurePosixPath(d).as_posix() + "/"
                                                           for d in ds]
        files = {}
        for test, deps in data["files"].items():
            if not isinstance(deps, list) or not all(isinstance(d, str) for d in deps):
                raise ValueError("a malformed entry")
            files[pathlib.PurePosixPath(test).as_posix()] = {pathlib.PurePosixPath(d).as_posix() for d in deps}
        made = datetime.datetime.strptime(data.get("generated"), _STAMP).replace(tzinfo=datetime.timezone.utc)
    except (OSError, ValueError, TypeError) as exc:
        return None, None, "the recorded dependency map is unreadable (%s: %s)" % (type(exc).__name__, name)
    age = (_now() - made).total_seconds() / 86400.0
    if age < -1:
        return None, None, "the recorded dependency map is dated in the future (%s)" % data["generated"]
    if age > max_age:
        return None, None, "the recorded dependency map is %.1f days old, older than verify.affected.map_max_age_days (%g)" % (
            age, max_age)
    return files, dirs, None


def _is_test_file(path):
    return path.startswith("tests/") and pathlib.PurePosixPath(path).name.startswith("test_") and path.endswith(".py")


def _tracked_tests(root):
    """-> sorted tracked test files (`git ls-files tests/`; every file on disk under `tests/` when git cannot say, as in
    a tree that is not a repository), using the test-file naming `_from_map` applies to a changed path."""
    try:
        done = subprocess.run(["git", "ls-files", "-z", "--", "tests/"], cwd=str(root), capture_output=True, timeout=60)
        names = done.stdout.decode("utf-8", "replace").split("\0") if done.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        names = None
    if names is None:
        base = pathlib.Path(root)
        names = [p.relative_to(base).as_posix() for p in (base / "tests").rglob("test_*.py")] if (base / "tests").is_dir() else []
    return sorted({pathlib.PurePosixPath(n).as_posix() for n in names if n and _is_test_file(n)})


def _unmapped(root, files, dirs, taken):
    """#2454: every test file on disk that is no key in the map (it ran with no entry when the map was recorded, or was
    added after), not already in `taken`. Nothing is known about what it depends on, so it fails closed: it runs. A
    tracked file deleted in the worktree has nothing to run and is skipped."""
    keys = set(files) | set(dirs or ())
    return {n for n in _tracked_tests(root) if n not in keys and n not in taken and listed_problem(root, n) is None}


def _under(path, directory):
    return directory == "./" or path.startswith(directory)


def _from_map(files, changed, name, root, dirs=None):
    """-> (set of selected paths, None, set of those only a directory edge selected) or (None, reason, None).
    A changed (or added) test file selects itself; a changed path selects every test whose recorded dependencies
    include it and, with a directory edge (#2433), every test with an edge to a directory holding it, a path no run has
    recorded yet included. A production path no FILE edge reaches is never ignored: a directory edge selects but does
    not excuse it."""
    picked, by_dir = set(), set()
    for path in changed:
        path = pathlib.PurePosixPath(path).as_posix()
        by_dir |= {test for test, ds in (dirs or {}).items() if any(_under(path, d) for d in ds)}
        is_test = path in files or _is_test_file(path)
        if is_test:
            picked.add(path)
        dependents = {test for test, deps in files.items() if path in deps}
        picked |= dependents
        live = {test for test in dependents if listed_problem(root, test) is None}   # a deleted dependent runs nothing
        if is_test or live or path == name:
            continue
        if path.startswith(_PRODUCTION_ROOTS):     # a known dependency target always has a dependent, so is selected above
            return None, "no recorded dependents for %s" % path, None
    return picked | by_dir, None, by_dir - picked


def unit_of(base):
    if not isinstance(base, str) or not base.startswith(FEATURE_PREFIX):
        return None
    unit = base[len(FEATURE_PREFIX):]
    return unit if _SAFE.fullmatch(unit) else ""


#: A trunk base's group directory is `TRUNK_PREFIX + quote(base)`. A unit name must match `_SAFE`, which starts with a
#: letter or digit, so no `feature/<unit>` can equal a name starting `_`; percent-encoding is injective, so two
#: different bases never share a directory and the key holds no `/`. Chosen over the bare base name (`main`), which
#: would equal the group of a unit called `main`.
TRUNK_PREFIX = "_base-"
_TRUNK_KEY = re.compile(re.escape(TRUNK_PREFIX) + r"[A-Za-z0-9._~%-]+")


def group_key(base):
    """The group directory name for `base`: the unit for `feature/<unit>`, `""` for an unsafe unit, a reserved
    `_base-<encoded base>` for any other named base (#2456), None when there is no base."""
    unit = unit_of(base)
    if unit is not None:
        return unit
    if not isinstance(base, str) or not base:
        return None
    return TRUNK_PREFIX + urllib.parse.quote(base, safe="")


def _group_dir(root, sdlc_name, unit):
    return pathlib.Path(root) / sdlc_name / "affected" / unit


def record_group(root, sdlc_name, unit, goal, files):
    """Write this goal's tests into the unit's group (one file per goal, sorted, deduplicated). -> the path."""
    if not (_SAFE.fullmatch(str(unit)) or _TRUNK_KEY.fullmatch(str(unit))) or not _SAFE.fullmatch(str(goal)):
        raise ValueError("unsafe unit or goal name for the affected group")
    directory = _group_dir(root, sdlc_name, unit)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / (str(goal) + ".txt")
    path.write_text("".join(f + "\n" for f in sorted(set(files))), encoding="utf-8")
    return path


def listed_problem(root, name):
    """The one check every list reader shares (#2390): None when `name` resolves inside `root` and is a regular file,
    else why not. `resolve()` follows `..` and symlinks, so neither can lead a listed path out of the repository."""
    try:
        base = pathlib.Path(root).resolve()
        target = (base / name).resolve()      # an absolute `name` replaces `base`, then fails containment below
        if not target.is_relative_to(base):
            return "outside the repository"
        if not target.exists():
            return "missing on disk"
        if not target.is_file():
            return "not a regular file"
    except (OSError, ValueError, RuntimeError) as exc:
        return "unreadable (%s)" % type(exc).__name__
    return None


def _always(root, sdlc_name, taken, gone):
    """-> files from `<sdlc>/affected/always.txt` not already in `taken`; each unusable path is added to `gone`
    ({name: reason}, shared with the group reader so a path listed in both counts once).
    One path per line; blank lines and `#` comments are ignored. A bad file is counted, never a fallback."""
    path = pathlib.Path(root) / sdlc_name / "affected" / "always.txt"
    if not path.is_file():
        return set()
    found = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        name = line.split("#", 1)[0].strip()
        if not name or name in taken or name in found or name in gone:
            continue
        why = listed_problem(root, name)
        if why:
            gone[name] = why
        else:
            found.add(pathlib.PurePosixPath(name).as_posix())
    return found


def _map_files(plan, root, missing_ok=False):
    """-> (files, None) or (None, reason). One file per `path::name` part; any other form is not judged."""
    reuse = _reuse()
    lines = reuse._section_lines(plan, "Test map")
    if lines is None:
        return None, "the plan has no ## Test map"
    bullets = reuse._bullets(lines, reuse._AC_BULLET)
    if not bullets:
        return None, "the plan's ## Test map has no criterion bullets"
    files = set()
    for _cid, value in bullets:
        if not value or re.match(r"(?i)(none|untestable)\b", value):
            return None, "a ## Test map entry is %s, so the impact is not declared" % (value.split(":")[0] or "empty")
        for part in reuse.map_parts(value):
            if ">" in part or re.match(r"[a-z][a-z0-9_-]*:\s", part):
                return None, "a ## Test map entry is runner-form (%s), which this selection does not judge" % part[:40]
            name = part.split("::")[0].strip()
            why = listed_problem(root, name) if name else "empty"
            if why == "missing on disk" and missing_ok:
                continue                  # #2320: before implementation, a planned new test is not there yet
            if why:
                return None, "a ## Test map file is unusable: %s (%s)" % (why, name or "empty")
            files.add(pathlib.PurePosixPath(name).as_posix())
    return files, None


def select(config, plan, root, sdlc_name, base, changed, trust, missing_ok=False, approval=None):
    """-> None when the feature does not apply (`applies`); else a dict `{full, files, omitted, command, reason, group}`.
    `changed` is the list of paths the goal changed (None when it could not be read); `trust` the verify trust source.
    `approval` (#2535) is `shell_policy.affected_refusal` bound to this repository: under `environment` trust the
    selection is used only when it and `environment_problem` both return None."""
    try:
        conf = applies(config, base)
        if conf is None:
            return None
        if "error" in conf:
            return _full(conf["error"])
        unit = group_key(base)
        if unit is None:
            return _full("the goal has no base branch")
        if unit == "":
            return _full("the feature unit name is not a plain name")
        by_environment = trust == "environment" and approval is not None
        if by_environment:
            why = approval(conf["command"])
            if why:
                return _full(why)
        elif trust != "git-local":
            return _full("the affected command runs only under the git-local grant (trust: %s)" % (trust or "none"))
        if plan is None:
            return _full("the goal has no plan")
        if changed is None:
            return _full("the changed paths could not be read")
        shared = [p for p in changed if _SHARED.search(p)]
        if shared:
            return _full("the change touches shared test or build config (%s)" % shared[0])
        mapped, why = _map_files(plan, root, missing_ok)
        if mapped is None:
            return _full(why)
        gone = {}
        extra, from_map, from_dirs, mapped_all = set(), None, None, mapped
        mapname, explicit, max_age, bad = _map_settings(config)
        if bad:
            return _full(bad)
        recorded, dir_edges, why = _load_map(root, mapname, explicit, max_age)
        if why:
            return _full(why)
        if recorded is not None:
            picked, why, by_dir = _from_map(recorded, changed, pathlib.PurePosixPath(mapname).as_posix(), root, dir_edges)
            if why:
                return _full(why)
            for name in sorted(picked - mapped):
                bad = listed_problem(root, name)
                if bad == "missing on disk" and name in {pathlib.PurePosixPath(c).as_posix() for c in changed}:
                    continue                   # a deleted changed test has nothing to run
                if bad:
                    gone[name] = bad
                else:
                    extra.add(name)
            from_map = len(extra)
            from_dirs = len(extra & by_dir)
            mapped_all = mapped | extra
        unmapped = None
        if recorded is not None:
            found = _unmapped(root, recorded, dir_edges, mapped_all)
            unmapped = len(found)
            mapped_all = mapped_all | found
        group = set()
        directory = _group_dir(root, sdlc_name, unit)
        for member in sorted(directory.glob("*.txt")) if directory.is_dir() else ():
            for line in member.read_text(encoding="utf-8").splitlines():
                name = line.strip()
                if not name or name in mapped_all or name in group or name in gone:
                    continue
                why = listed_problem(root, name)
                if why:
                    gone[name] = why
                else:
                    group.add(pathlib.PurePosixPath(name).as_posix())
        always = _always(root, sdlc_name, mapped_all | group, gone)
        files = sorted(mapped_all | group | always)
        if not files:
            return _full("nothing in the selection exists yet")
        if by_environment:
            why = environment_problem(conf["command"], files, approval, (config.get("verify") or {}).get("command"))
            if why:
                return _full(why)
        return {"full": False, "files": files, "omitted": len(gone), "omitted_why": gone, "reason": "affected-only",
                "command": conf["command"].replace("{files}", shlex.join(files)), "group": len(group),
                "always": len(always), "mapped": sorted(mapped), "from_map": from_map, "from_dirs": from_dirs,
                "unmapped": unmapped}
    except Exception as exc:                         # noqa: BLE001 - every doubt is the full suite
        return _full("the selection failed (%s)" % type(exc).__name__)


def changed_paths(root, base_ref, run):
    """The paths the goal changed against `base_ref` (tracked edits and untracked files), or None when git cannot say.
    `run(argv, cwd)` -> (returncode, stdout)."""
    if not base_ref:
        return None
    rc1, out1 = run(["git", "diff", "--name-only", "--no-renames", "-z", base_ref], root)
    rc2, out2 = run(["git", "ls-files", "--others", "--exclude-standard", "-z"], root)
    if rc1 != 0 or rc2 != 0:
        return None
    return sorted({name for name in (out1 + out2).split("\0") if name})


def describe(selection, seconds):
    """The one line verify prints: what was selected, what was left out, why, and the time."""
    if selection["full"]:
        return "affected-tests: full suite (%s); %.1fs" % (selection["reason"], seconds)
    mapped = selection.get("from_map")
    return ("affected-tests: affected-only, selected %d file(s) (%d from the feature group, %d from "
            "always.txt%s%s), left out %d listed file(s) (missing, outside the repository, or not a regular file); %.1fs. Not a full green." % (
                len(selection["files"]), selection["group"], selection.get("always", 0),
                "" if mapped is None else ", %d from the recorded dependency map%s" % (
                    mapped, "" if selection.get("from_dirs") is None else " (%d of them by a directory edge)" % selection["from_dirs"]),
                "" if selection.get("unmapped") is None else ", %d with no entry in the map" % selection["unmapped"],
                selection["omitted"],
                seconds))
