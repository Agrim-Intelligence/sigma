"""Affected-only verify on a feature branch (#2321). On by default; every doubt runs the full suite and says why.

Only `verify.affected.enabled: false` turns it off. A goal whose base is `feature/<unit>` runs
`verify.affected.command` (holding `{files}`) over a selection instead of the whole `verify.command`; with none
configured the command is derived from a plain pytest `verify.command` (`derive`), else the full command runs:

  selection = the test files named by the plan's `## Test map`  +  the per-feature group  +  the always-run set
              (+ when a recorded dependency map exists, #2399: every changed test file and every test file whose recorded
              dependencies include a changed path).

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
a command without `{files}`, none configured and none derivable, a trust source other than the git-local grant (the environment approval hashes the
verify command alone, so it cannot cover this one), or any exception.

FUNCTION EDGES (#2433, rule d, off unless `verify.affected.functions: true`). A version 2 map may carry `funcs`
`{test: {hub file: [function, ...]}}` for the hub files (see `tools/test_deps.py`). For a changed hub file the diff hunks
are mapped (`changed_functions`) to the functions whose BODY they touch, and a dependent is kept only if it entered one of
them. Everything else about the file stays as before: a hunk on a `def` line, decorator, docstring, import, class body or
any other module-level line, a file that does not parse, a deleted or new file, a changed function no recorded test entered
(new, renamed, moved or never run), a hub the map has no function edges for, and a dependent with no function entry for
that hub (it read the file as text, or its subprocess reported nothing) select every dependent, as without the flag.

LIMITS (stated, not measured). Impact is the plan's declared Test map plus the group, not computed from imports: a
coupling the plan did not declare is caught at the full landing run, not before. No speedup has been measured on a
large suite. The evidence this produces carries `scope: "affected"`, which `state.done_refusal` refuses off a
feature base, and `feature_land` re-runs the whole `verify.command` regardless of this setting.
"""
import ast
import datetime
import importlib.util
import json
import pathlib
import re
import shlex

FEATURE_PREFIX = "feature/"
_SAFE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
#: Paths whose change can alter how every test runs; an edit to one is never judged, it runs everything.
_SHARED = re.compile(r"(^|/)(conftest\.py|pyproject\.toml|setup\.cfg|setup\.py|pytest\.ini|tox\.ini|noxfile\.py|"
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
    return command.strip() + " {files}", None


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
    return "the goal's base is not a feature branch (base: %s)" % (base or "none")


def _full(reason):
    return {"full": True, "files": [], "omitted": 0, "command": None, "reason": reason, "group": 0,
            "always": 0, "from_map": None, "from_dirs": None, "by_function": None}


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
    """-> (None, None, None, None) when there is no map to consult (nothing configured, no file at the default path),
    (files {test: set(paths)}, dirs {test: [dir/]}, funcs {test: {hub: set(names)}} with `import_time` folded in as
    funcs[""] = {hub: set(names)}, None) for a fresh readable map, or
    (None, None, None, reason) when the selection must be full. Version 1 maps have no `dirs`; version 2 maps (#2433) add
    directory edges and optionally `funcs`."""
    path = pathlib.Path(root) / name
    if not explicit and not path.exists():
        return None, None, None, None
    why = listed_problem(root, name)
    if why:
        return None, None, None, "the recorded dependency map is unusable: %s (%s)" % (why, name)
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
        raw_funcs = data.get("funcs", {}) if data["version"] == 2 else {}
        if not isinstance(raw_funcs, dict):
            raise ValueError("a malformed funcs entry")
        funcs = {}
        for test, per_file in raw_funcs.items():
            if not isinstance(per_file, dict) or not all(
                    isinstance(f, str) and isinstance(n, list) and all(isinstance(x, str) for x in n) for f, n in per_file.items()):
                raise ValueError("a malformed function edge")
            funcs[pathlib.PurePosixPath(test).as_posix()] = {pathlib.PurePosixPath(f).as_posix(): set(n) for f, n in per_file.items()}
        raw_imp = data.get("import_time")
        if funcs and (not isinstance(raw_imp, dict) or not all(isinstance(f, str) and isinstance(n, list) and
                                                               all(isinstance(x, str) for x in n) for f, n in raw_imp.items())):
            raise ValueError("function edges without a valid import_time entry")
        if funcs:
            funcs[""] = {pathlib.PurePosixPath(f).as_posix(): set(n) for f, n in raw_imp.items()}   # the key "" is no test
        files = {}
        for test, deps in data["files"].items():
            if not isinstance(deps, list) or not all(isinstance(d, str) for d in deps):
                raise ValueError("a malformed entry")
            files[pathlib.PurePosixPath(test).as_posix()] = {pathlib.PurePosixPath(d).as_posix() for d in deps}
        made = datetime.datetime.strptime(data.get("generated"), _STAMP).replace(tzinfo=datetime.timezone.utc)
    except (OSError, ValueError, TypeError) as exc:
        return None, None, None, "the recorded dependency map is unreadable (%s: %s)" % (type(exc).__name__, name)
    age = (_now() - made).total_seconds() / 86400.0
    if age < -1:
        return None, None, None, "the recorded dependency map is dated in the future (%s)" % data["generated"]
    if age > max_age:
        return None, None, None, "the recorded dependency map is %.1f days old, older than verify.affected.map_max_age_days (%g)" % (
            age, max_age)
    return files, dirs, funcs, None


def _under(path, directory):
    return directory == "./" or path.startswith(directory)


def _from_map(files, changed, name, root, dirs=None, funcs=None, scopes=None, stats=None):
    """-> (set of selected paths, None, set of those only a directory edge selected) or (None, reason, None).
    A changed (or added) test file selects itself; a changed path selects every test whose recorded dependencies
    include it and, with a directory edge (#2433), every test with an edge to a directory holding it, a path no run has
    recorded yet included. A production path no FILE edge reaches is never ignored: a directory edge selects but does
    not excuse it. With `funcs` and `scopes` ({changed hub path: frozenset of changed function names}, from
    `changed_functions`), a dependent of a scoped path is kept only if its function entry for that path names one of them;
    a dependent with no entry for the path is kept, and so is every dependent when a changed function was entered by no
    recorded test. `stats["narrowed"]` receives the number of dependents left out that way."""
    picked, by_dir = set(), set()
    narrowed = set()
    for path in changed:
        path = pathlib.PurePosixPath(path).as_posix()
        by_dir |= {test for test, ds in (dirs or {}).items() if any(_under(path, d) for d in ds)}
        is_test = path in files or (path.startswith("tests/") and pathlib.PurePosixPath(path).name.startswith("test_")
                                    and path.endswith(".py"))
        if is_test:
            picked.add(path)
        dependents = {test for test, deps in files.items() if path in deps}
        scope = (scopes or {}).get(path)
        kept = dependents
        if scope and funcs:
            entered = set()
            for per_file in funcs.values():
                entered |= per_file.get(path, set())
            # whole file when a changed function was entered by no test (new, renamed, moved, never run), or ran while
            # the file loaded (import_time: it reaches every dependent, not just the file that imported it first).
            if scope <= entered and not scope & funcs.get("", {}).get(path, set()):
                kept = {t for t in dependents if path not in funcs.get(t, {}) or funcs[t][path] & scope}
                narrowed |= dependents - kept
        picked |= kept
        live = {test for test in dependents if listed_problem(root, test) is None}   # a deleted dependent runs nothing
        if is_test or live or path == name:
            continue
        if path.startswith(_PRODUCTION_ROOTS):     # a known dependency target always has a dependent, so is selected above
            return None, "no recorded dependents for %s" % path, None
    if stats is not None:
        stats["narrowed"] = len(narrowed - picked - by_dir)
    return picked | by_dir, None, by_dir - picked


_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", re.M)


def parse_hunks(diff_text):
    """`git diff -U0` text of ONE file -> [(old_start, old_count, new_start, new_count)], or None when it has no
    hunk (binary, mode-only) so the caller does not judge it."""
    hunks = [(int(a), 1 if b == "" else int(b), int(c), 1 if d == "" else int(d)) for a, b, c, d in _HUNK.findall(diff_text or "")]
    return hunks or None


def _function_bodies(source):
    """-> [(qualname, first body line, last line)] for every function in `source`, or None when it does not parse.
    The body is what runs on a call: the lines after the signature and the docstring. The decorators, the `def` line, the
    default values and the docstring run when the enclosing scope does, so they are not in it. A one-line `def f(): ...`
    has an empty body here, so a change to it is a change to the definition."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError):
        return None
    found = []

    def walk(node, prefix, in_function):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                qual = prefix + child.name
                body = child.body
                first = body[0]
                docstring = isinstance(first, ast.Expr) and isinstance(getattr(first, "value", None), ast.Constant) \
                    and isinstance(first.value.value, str)
                start = (first.end_lineno + 1) if docstring else first.lineno
                if first.lineno == child.lineno or start > child.end_lineno:
                    start = child.end_lineno + 1             # empty body: nothing in it to change
                found.append((qual, start, child.end_lineno))
                walk(child, qual + ".<locals>.", True)
            elif isinstance(child, ast.ClassDef):
                walk(child, prefix + child.name + ".", in_function)
            else:
                walk(child, prefix, in_function)

    walk(tree, "", False)
    return found


def _owner(bodies, line):
    """The innermost function whose body holds `line`, or None (a module-level or class-level line)."""
    best = None
    for qual, start, end in bodies:
        if start <= line <= end and (best is None or start >= best[1]):
            best = (qual, start)
    return best[0] if best else None


def changed_functions(old_source, new_source, hunks):
    """-> frozenset of the qualified names of the functions whose body a diff touches, or None when any touched line is not
    inside a function body (module level, a class body, a decorator, a `def` line, a docstring, an import), when either
    version does not parse or is missing, or when there is nothing to judge. None means: judge the file as a whole.
    Both versions are read: a removed line is placed in the old file, an added line in the new one."""
    if old_source is None or new_source is None or not hunks:
        return None
    old_bodies, new_bodies = _function_bodies(old_source), _function_bodies(new_source)
    if old_bodies is None or new_bodies is None:
        return None
    names = set()
    for old_start, old_count, new_start, new_count in hunks:
        if old_count == 0 and new_count == 0:
            return None
        for bodies, start, count in ((old_bodies, old_start, old_count), (new_bodies, new_start, new_count)):
            for line in range(start, start + count):
                owner = _owner(bodies, line)
                if owner is None:
                    return None
                names.add(owner)
    return frozenset(names) or None


def changed_hunks(root, base_ref, run, paths):
    """-> {path: (old_source or None, new_source or None, hunks or None)} for each of `paths`, from `git diff -U0` against
    `base_ref` with renames off, or None when git cannot say. `run(argv, cwd)` -> (returncode, stdout)."""
    if not base_ref:
        return None
    found = {}
    for path in paths:
        rc, text = run(["git", "diff", "-U0", "--no-renames", "--no-color", base_ref, "--", path], root)
        if rc != 0:
            return None
        rc_old, old = run(["git", "show", "%s:%s" % (base_ref, path)], root)
        try:
            new = (pathlib.Path(root) / path).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            new = None
        found[path] = (old if rc_old == 0 else None, new, parse_hunks(text))
    return found


def unit_of(base):
    if not isinstance(base, str) or not base.startswith(FEATURE_PREFIX):
        return None
    unit = base[len(FEATURE_PREFIX):]
    return unit if _SAFE.fullmatch(unit) else ""


def _group_dir(root, sdlc_name, unit):
    return pathlib.Path(root) / sdlc_name / "affected" / unit


def record_group(root, sdlc_name, unit, goal, files):
    """Write this goal's tests into the unit's group (one file per goal, sorted, deduplicated). -> the path."""
    if not _SAFE.fullmatch(str(unit)) or not _SAFE.fullmatch(str(goal)):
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
        for part in (p.strip().strip("`").strip() for p in value.split(",")):   # #2358: `path::name` keeps its ticks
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


def functions_enabled(config):
    """`verify.affected.functions: true` turns function-level narrowing on; anything else, absent included, is off."""
    block = ((config or {}).get("verify") or {}).get("affected")
    return isinstance(block, dict) and block.get("functions") is True


def _scopes(funcs, changed, diff):
    """-> {changed hub path: frozenset of changed function names} for each changed path the map has function edges for and
    whose diff `changed_functions` could place in function bodies; a path left out is judged as a whole."""
    hubs = {f for per_file in (funcs or {}).values() for f in per_file}
    wanted = sorted({pathlib.PurePosixPath(p).as_posix() for p in changed} & hubs)
    if not wanted or diff is None:
        return {}
    got = diff(wanted)
    if not got:
        return {}
    scopes = {}
    for path in wanted:
        if path in got:
            old, new, hunks = got[path]
            names = changed_functions(old, new, hunks)
            if names:
                scopes[path] = names
    return scopes


def select(config, plan, root, sdlc_name, base, changed, trust, missing_ok=False, diff=None):
    """-> None when the feature does not apply (`applies`); else a dict `{full, files, omitted, command, reason, group}`.
    `changed` is the list of paths the goal changed (None when it could not be read); `trust` the verify trust source."""
    try:
        conf = applies(config, base)
        if conf is None:
            return None
        if "error" in conf:
            return _full(conf["error"])
        unit = unit_of(base)
        if unit is None:
            return _full("the goal's base is not a feature branch")
        if unit == "":
            return _full("the feature unit name is not a plain name")
        if trust != "git-local":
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
        recorded, dir_edges, func_edges, why = _load_map(root, mapname, explicit, max_age)
        if why:
            return _full(why)
        stats = {}
        if recorded is not None:
            scopes = _scopes(func_edges, changed, diff) if functions_enabled(config) else {}
            picked, why, by_dir = _from_map(recorded, changed, pathlib.PurePosixPath(mapname).as_posix(), root, dir_edges,
                                            func_edges, scopes, stats)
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
        return {"full": False, "files": files, "omitted": len(gone), "omitted_why": gone, "reason": "affected-only",
                "command": conf["command"].replace("{files}", shlex.join(files)), "group": len(group),
                "always": len(always), "mapped": sorted(mapped), "from_map": from_map, "from_dirs": from_dirs,
                "by_function": stats.get("narrowed") if stats.get("narrowed") else None}
    except Exception as exc:                         # noqa: BLE001 - every doubt is the full suite
        return _full("the selection failed (%s)" % type(exc).__name__)


def changed_paths(root, base_ref, run):
    """The paths the goal changed against `base_ref` (tracked edits and untracked files), or None when git cannot say.
    `run(argv, cwd)` -> (returncode, stdout)."""
    if not base_ref:
        return None
    rc1, out1 = run(["git", "diff", "--name-only", base_ref], root)
    rc2, out2 = run(["git", "ls-files", "--others", "--exclude-standard"], root)
    if rc1 != 0 or rc2 != 0:
        return None
    return sorted({line.strip() for line in (out1 + "\n" + out2).splitlines() if line.strip()})


def describe(selection, seconds):
    """The one line verify prints: what was selected, what was left out, why, and the time."""
    if selection["full"]:
        return "affected-tests: full suite (%s); %.1fs" % (selection["reason"], seconds)
    mapped = selection.get("from_map")
    return ("affected-tests: affected-only, selected %d file(s) (%d from the feature group, %d from "
            "always.txt%s), left out %d listed file(s) (missing, outside the repository, or not a regular file); %.1fs. Not a full green." % (
                len(selection["files"]), selection["group"], selection.get("always", 0),
                "" if mapped is None else ", %d from the recorded dependency map%s" % (
                    mapped, ("" if selection.get("from_dirs") is None else " (%d of them by a directory edge)" % selection["from_dirs"])
                    + ("" if not selection.get("by_function") else "; %d dependent(s) left out because they never ran a changed function" % selection["by_function"])),
                selection["omitted"],
                seconds))
