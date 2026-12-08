"""Affected-only verify on a feature branch (#2321). On by default; every doubt runs the full suite and says why.

Only `verify.affected.enabled: false` turns it off. A goal whose base is `feature/<unit>` runs
`verify.affected.command` (holding `{files}`) over a selection instead of the whole `verify.command`; with none
configured the command is derived from a plain pytest `verify.command` (`derive`), else the full command runs:

  selection = the test files named by the plan's `## Test map`  +  the per-feature group  +  the always-run set.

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

LIMITS (stated, not measured). Impact is the plan's declared Test map plus the group, not computed from imports: a
coupling the plan did not declare is caught at the full landing run, not before. No speedup has been measured on a
large suite. The evidence this produces carries `scope: "affected"`, which `state.done_refusal` refuses off a
feature base, and `feature_land` re-runs the whole `verify.command` regardless of this setting.
"""
import importlib.util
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
            "always": 0}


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


def select(config, plan, root, sdlc_name, base, changed, trust, missing_ok=False):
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
        group, gone = set(), {}
        directory = _group_dir(root, sdlc_name, unit)
        for member in sorted(directory.glob("*.txt")) if directory.is_dir() else ():
            for line in member.read_text(encoding="utf-8").splitlines():
                name = line.strip()
                if not name or name in mapped or name in group or name in gone:
                    continue
                why = listed_problem(root, name)
                if why:
                    gone[name] = why
                else:
                    group.add(pathlib.PurePosixPath(name).as_posix())
        always = _always(root, sdlc_name, mapped | group, gone)
        files = sorted(mapped | group | always)
        if not files:
            return _full("nothing in the selection exists yet")
        return {"full": False, "files": files, "omitted": len(gone), "omitted_why": gone, "reason": "affected-only",
                "command": conf["command"].replace("{files}", shlex.join(files)), "group": len(group),
                "always": len(always), "mapped": sorted(mapped)}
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
    return ("affected-tests: affected-only, selected %d file(s) (%d from the feature group, %d from "
            "always.txt), left out %d listed file(s) (missing, outside the repository, or not a regular file); %.1fs. Not a full green." % (
                len(selection["files"]), selection["group"], selection.get("always", 0), selection["omitted"],
                seconds))
