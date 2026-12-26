"""Mutation-testing gate scoped to the diff (issue #1935) -- kill rate, not coverage.

WHY KILL RATE. Line coverage says a line RAN. It does not say anything was CHECKED. Given
`def is_valid_age(age): return 0 <= age <= 120` and the test `assert is_valid_age(25) == True`,
coverage is 100% -- and `return 0 <= age <= 1200`, `return 0 < age <= 120` and `return True` all
still pass it. Coverage is the metric an agent can already game; kill rate is the one it cannot.

THE TOOL IS NOT INSTALLED HERE, AND THIS GATE DOES NOT INSTALL IT. Measured 2026-09-01: mutmut,
cosmic_ray and mutpy are all absent, and mutmut is not on PATH. `coverage` 7.10.7 and `pytest-cov`
7.1.0 ARE present, which is what the double-scoping needs. .sdlc/config.json's own `_command` note
already refuses a pip install on the verify path, and every reason it gives applies here unchanged:
build isolation fetches setuptools/wheel over the network on every invocation, so a network blip
would park every goal, and a bare pip install errors on any PEP 668 externally-managed interpreter
without --break-system-packages or a venv. Neither belongs in a must-never-flake, per-goal gate.

SO A MISSING TOOL RESOLVES TO `absent`, WHICH IS THE STATE THIS ISSUE ALREADY SPECIFIES. #1935 asks
for `mutation: not measured` to be "neither fail-open (silent pass, the exact ABSENT != PASS bug this
product exists to surface) nor fail-closed (tool outage = org-wide merge freeze)". A missing tool, a
crash and a timeout are the same fact -- nothing was measured -- and all three produce `absent`.
That is the designed behaviour exercised on day one, not a workaround for the tool being missing.
On this machine, today, the honest verdict is `absent` and not a kill-rate number.

DOUBLE-SCOPED, OR IT GETS SWITCHED OFF. Mutants x full-suite-run is hours per PR on a repo this
size, and a two-hour gate is disabled within a week -- leaving a decoration rather than a check. Both
dimensions are scoped: mutate only lines the diff CHANGED, and run only the tests that COVER those
lines. `paths_to_mutate` and `--use-coverage` are how mutmut is told each half.

EQUIVALENT MUTANTS ARE WAIVED WITH A REASON, NEVER SILENTLY. Some survivors do not change behaviour
(`x < 10` -> `x <= 9` on integers). A hard "kill 80% or no merge" rule eventually blocks a correct
change, and the rational response is to lower the threshold or switch the gate off. A waiver is
recorded as a witness (#1934) carrying its reason, so it becomes provenance -- who waived what, and
why -- rather than a line in a config file nobody reads.

TWO MUTMUT MAJORS, ONE INTERFACE (#2471). mutmut 2.x is driven by flags (`--paths-to-mutate`,
`--use-coverage`, `--runner`); a plain `pip install mutmut` now gets 3.x, which has none of them: it
takes mutant-NAME patterns as positional arguments and reads a `[mutmut]` section from setup.cfg. Both
sit behind `run()`, chosen by the major version of the tool. 3.x runs in a SCRATCH COPY of the repo
with a generated config, so the user's own config is never touched. Its scope is a FUNCTION, not a
line: 3.x has no line-level scoping, so a changed line selects the whole function that owns it, and a
change outside any function (a module constant) selects nothing and resolves to `absent`. An
unrecognised or unreadable version is `absent` and the tool is never executed.

EVERY KILLED MUTANT IS A WITNESS. Killing a mutant IS an existing test failing for the right reason,
which is exactly the evidence a behaviour-preserving refactor can never produce through red-first
TDD. That is the shared vocabulary #1934 and this module were designed against together; see
the archived 2026-09-01 test-trust shared-vocabulary spec (#1934/#1935).
"""
import ast
import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
import time

#: #1933/#1934's vocabulary, reused. `absent` IS this issue's "not measured".
VERIFIED, UNVERIFIED, ABSENT = "verified", "unverified", "absent"

#: Default minimum kill rate. Deliberately a DEFAULT and not a constant: #1935 requires the
#: threshold be configurable and the measured rate emitted "as a number, not a boolean".
DEFAULT_MIN_KILL_RATE = 0.8

#: Seconds before the run is abandoned as `absent`. A gate that hangs is a gate someone removes.
DEFAULT_TIMEOUT = 900

_TOOL = "mutmut"


def tool_available(which=None, tool=None):
    """True iff the mutation tool is actually runnable. Checked rather than assumed -- the whole
    `absent` path exists because on most machines this is False."""
    return (which or shutil.which)(tool or _TOOL) is not None


def changed_lines(diff_text):
    """{path: {line numbers ADDED or MODIFIED}} from a unified diff -- the first scope dimension.

    Reads the hunk headers' NEW-file side (`@@ -a,b +c,d @@`) and walks the body, counting only `+`
    and context lines against the new file's numbering. Deletions do not advance it, because a line
    that no longer exists cannot be mutated."""
    out, path, new_line = {}, None, None
    for line in (diff_text or "").splitlines():
        if line.startswith("diff --git "):
            path, new_line = line.split(" b/", 1)[-1], None
            continue
        m = re.match(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@", line)
        if m:
            new_line = int(m.group(1))
            continue
        if path is None or new_line is None:
            continue
        if line.startswith("+") and not line.startswith("+++"):
            out.setdefault(path, set()).add(new_line)
            new_line += 1
        elif line.startswith("-") and not line.startswith("---"):
            pass                                # removed: the new file never had this line
        elif line.startswith(" "):
            new_line += 1
    return out


#: mutmut prints one progress line per mutant, redrawn in place with carriage returns, and the LAST
#: redraw is the tally. In its default output each count FOLLOWS an emoji; with --simple-output it
#: follows a plain word. Measured on mutmut 2.5.1 (tests/fixtures/mutmut/). The emoji are written as
#: \N or \U escapes so this source stays plain ASCII and cannot be mis-encoded again.
#: DOTTED LINE FACE is \U0001FAE5, not \N: Python 3.10's name table (Unicode 13) does not have it.
_LABELS = {
    "killed": r"(?:\N{PARTY POPPER}|KILLED)",
    "timeout": r"(?:\N{ALARM CLOCK}|TIMEOUT)",
    "suspicious": r"(?:\N{THINKING FACE}|SUSPICIOUS)",
    "survived": r"(?:\N{SLIGHTLY FROWNING FACE}|SURVIVED)",
    "skipped": r"(?:\N{SPEAKER WITH CANCELLATION STROKE}|SKIPPED)",
    # mutmut 3.x only. Counted, never in the rate: a mutant no test reaches, or one a type checker
    # caught, says nothing about whether the new tests check anything.
    "no_tests": "\U0001FAE5",
    "type_check": r"\N{MAGE}",
}


def _parse_counts(output):
    """{killed, timeout, suspicious, survived, skipped, no_tests, type_check} from the LAST tally mutmut printed.

    A tally missing killed OR survived is not a tally: {} (which `run` turns into `absent`), never a
    rate computed from half of it. The legacy lowercase `N killed, M survived` wording is accepted ONLY
    when neither mutmut label appears at all, so a truncated real tally cannot fall through to it: its
    `4/4  KILLED 3` would otherwise read as 4 killed (the bug this module had)."""
    text = output or ""
    counts = {}
    for name, label in _LABELS.items():
        found = re.findall(label + r"\s+(\d+)", text)
        if found:
            counts[name] = int(found[-1])
    if counts:
        return counts if "killed" in counts and "survived" in counts else {}
    legacy = {}
    for name in ("killed", "survived"):
        m = re.search(r"(\d+) " + name + r"\b", text)
        if m:
            legacy[name] = int(m.group(1))
    return legacy if len(legacy) == 2 else {}


def _parse_results(output):
    """(killed, survived) from mutmut's own tally. A tally the parser cannot read is (0, 0), which
    `run` turns into `absent`, never into a rate."""
    c = _parse_counts(output)
    return c.get("killed", 0), c.get("survived", 0)


def parse_survivor_ids(results_text):
    """Mutant ids under the `Survived` heading of `mutmut results` (ranges like `1-4, 7` expanded)."""
    ids, in_survived = [], False
    for line in (results_text or "").splitlines():
        head = re.match(r"^(Timed out|Suspicious|Survived|Skipped)\b", line)
        if head:
            in_survived = head.group(1) == "Survived"
            continue
        if in_survived and re.fullmatch(r"[\d\s,\-]+", line) and line.strip():
            for part in line.split(","):
                lo, _, hi = part.strip().partition("-")
                if lo.isdigit():
                    ids.extend(range(int(lo), int(hi or lo) + 1))
    return ids


def parse_survivor_names(results_text):
    """Mutant names marked `survived` in mutmut 3.x's `mutmut results` (`name: survived` lines).
    `not checked`, `killed` and every other status are not survivors."""
    return re.findall(r"^\s*(\S+): survived\s*$", results_text or "", flags=re.M)


#: mutmut 3.x joins class and method names with this character in a mutant name.
_SEP = "\u01c1"


def _mutmut3_module(path):
    """`src/pk/m.py` -> `pk.m`; `pk/__init__.py` -> `pk`. Measured on 3.10.0: a leading `src/` is
    stripped from mutant names, a package directory is not."""
    parts = path.replace("\\", "/").split("/")
    if parts and parts[0] == "src":
        parts = parts[1:]
    if parts:
        parts[-1] = re.sub(r"\.py$", "", parts[-1])
        if parts[-1] == "__init__":
            parts = parts[:-1]
    return ".".join(parts)


def mutant_patterns(path, source, lines):
    """mutmut 3.x name patterns for the functions of `source` that own a changed line.

    `lines` None means no line information: the whole module. A changed line outside every function
    selects nothing, deliberately, rather than widening to the file: widening turns a one-line diff
    into a whole-module run, which is the two-hour gate that gets switched off. Nested functions
    belong to the enclosing top-level function or method, which is the unit mutmut 3 mutates."""
    mod = _mutmut3_module(path)
    if lines is None:
        return [mod + ".*"] if mod else []
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []                                   # unreadable source: nothing measured
    found = []

    def visit(body, classes):
        for node in body:
            if isinstance(node, ast.ClassDef):
                visit(node.body, classes + [node.name])
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                first = min([node.lineno] + [d.lineno for d in node.decorator_list])
                if any(first <= n <= node.end_lineno for n in lines):
                    name = ("x" + _SEP + _SEP.join(classes + [node.name])) if classes \
                        else "x_" + node.name
                    found.append("%s.%s__mutmut_*" % (mod, name) if mod else name + "__mutmut_*")

    visit(tree.body, [])
    return sorted(set(found))


def detect_version(exe, run_cmd=None):
    """(major, "x.y.z") of the mutmut at `exe`, or None when it cannot be read.

    NOT `<exe> --version`, which the issue proposed: measured 2026-12-15, mutmut 2.5.1 has no such
    option and 3.x crashes on it outside a configured project. The interpreter that runs the tool is
    asked for its package metadata first; the tool's own version output is the fallback. All probes
    run in an empty scratch directory so nothing is written into the user's checkout."""
    run_cmd = run_cmd or _default_run
    probes = []
    try:
        with open(shutil.which(exe) or exe, "rb") as fh:
            first = fh.readline(512).decode("utf-8", "replace").strip()
    except OSError:
        first = ""
    if first.startswith("#!"):
        interp = first[2:].split()
        if interp and not interp[0].endswith("/env"):
            probes.append(([interp[0], "-c", "import importlib.metadata as m;print(m.version('mutmut'))"],
                           r"^\s*(\d+)\.(\d+)(?:\.(\d+))?"))
    probes.append(([exe, "version"], r"version\s+(\d+)\.(\d+)(?:\.(\d+))?"))
    probes.append(([exe, "--version"], r"version\s+(\d+)\.(\d+)(?:\.(\d+))?"))
    with tempfile.TemporaryDirectory(prefix="sigma-mutver-") as cwd:
        for argv, pattern in probes:
            try:
                _, text = run_cmd(cwd, argv, 30)
            except Exception:                   # noqa: BLE001 - a probe that fails is just not an answer
                continue
            m = re.search(pattern, text or "", flags=re.M)
            if m:
                return int(m.group(1)), ".".join(g for g in m.groups() if g is not None)
    return None


_SCRATCH_SKIP = shutil.ignore_patterns(".git", "mutants", "__pycache__", "node_modules", ".venv",
                                       "venv", ".mypy_cache", ".pytest_cache", ".sdlc")


def _strip_toml_table(text, table):
    """`text` without the `[table]` header and its keys, up to the next header (copy only)."""
    out, skipping = [], False
    for line in text.splitlines(keepends=True):
        if re.match(r"^\s*\[", line):
            skipping = line.strip() == "[%s]" % table or line.strip().startswith("[%s." % table)
        if not skipping:
            out.append(line)
    return "".join(out)


def _write_mutmut3_config(scratch, sources, tests):
    """Generated `[mutmut]` config, in the SCRATCH copy only. pyproject.toml's `[tool.mutmut]` wins
    over setup.cfg in mutmut 3, so it is removed from the copy; the user's files are never written."""
    import configparser
    pp = os.path.join(scratch, "pyproject.toml")
    if os.path.exists(pp):
        with open(pp, encoding="utf-8") as fh:
            text = fh.read()
        with open(pp, "w", encoding="utf-8") as fh:
            fh.write(_strip_toml_table(text, "tool.mutmut"))
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.optionxform = str
    path = os.path.join(scratch, "setup.cfg")
    if os.path.exists(path):
        cfg.read(path, encoding="utf-8")
    cfg["mutmut"] = {"source_paths": "\n" + "\n".join(sources)}
    if tests:
        cfg["mutmut"]["pytest_add_cli_args_test_selection"] = "\n" + "\n".join(tests)
    with open(path, "w", encoding="utf-8") as fh:
        cfg.write(fh)


def _nothing_measured(out, code, text, counts):
    """`absent` for a run with no killed and no survived mutant. When mutants existed but no test
    reaches any of them (3.x `no tests`), say so: that is a missing test, not a broken tool."""
    if counts.get("no_tests", 0) > 0:
        return out(ABSENT, "%d mutant(s) exist but no test covers them -- not measured; the changed "
                            "code has no covering test" % counts["no_tests"], counts=counts,
                   code="no-covering-tests")
    tail = " | ".join(l.strip() for l in text.strip().splitlines()[-2:])[:200]
    return out(ABSENT, "%s produced no mutants (exit %s: %s) -- not measured"
                        % (_TOOL, code, tail), counts=counts, code="no-mutants")


def _run_mutmut3(root, targets, lines, tests, exe, timeout, run_cmd, out):
    """3.x: scratch copy + generated config + function-name patterns. -> the `run` result dict."""
    sources = sorted(targets)
    patterns = []
    for path in sources:
        try:
            with open(os.path.join(root, path), encoding="utf-8") as fh:
                src = fh.read()
        except OSError:
            continue
        patterns += mutant_patterns(path, src, None if lines is None else lines.get(path, set()))
    if not patterns:
        return out(ABSENT, "the changed lines are not inside any function, and mutmut 3 mutates "
                            "functions only -- not measured", code="no-targets")
    workers = max(1, (os.cpu_count() or 2) // 2)    # derived from the machine, never a constant
    scratch = tempfile.mkdtemp(prefix="sigma-mutmut3-")
    try:
        work = os.path.join(scratch, "repo")
        shutil.copytree(root, work, ignore=_SCRATCH_SKIP, symlinks=True)
        _write_mutmut3_config(work, sources, tests)
        code, text = run_cmd(work, [exe, "run", *patterns, "--max-children", str(workers)], timeout)
        counts = _parse_counts(text)
        killed, survived = counts.get("killed", 0), counts.get("survived", 0)
        if killed + survived == 0:
            return _nothing_measured(out, code, text, counts)
        names = []
        if survived:
            _, results = run_cmd(work, [exe, "results"], 120)
            names = parse_survivor_names(results)
        return ("measured", counts, killed, survived, names)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def run(root, targets, min_kill_rate=DEFAULT_MIN_KILL_RATE, timeout=DEFAULT_TIMEOUT,
        run_cmd=None, which=None, tool=None, runner=None, use_coverage=True,
        version=None, lines=None, tests=None):
    """-> {"verdict", "kill_rate", "killed", "survived", "reason", "ms", "counts", "code",
    "survivors"}. `survivors` is the list of surviving mutant NAMES on 3.x and [] on 2.x (2.x ids are
    read with `parse_survivor_ids` from a separate `mutmut results`).

    `code` names why nothing was measured (no-targets, tool-missing, timeout, crash, no-mutants) and
    is None when a rate was; callers branch on it, never on the wording of `reason`.

    THREE STATES, AND `absent` IS NOT A PASS:
      verified    -- measured, kill_rate >= min_kill_rate
      unverified  -- measured, kill_rate < min_kill_rate
      absent      -- NOTHING WAS MEASURED: no tool, a crash, a timeout, or nothing to mutate.

    `kill_rate` is emitted as a NUMBER whenever it was measured, per #1935's "the measured rate is
    emitted as a number, not a boolean" -- and is None, never 0.0, when it was not. A fabricated
    zero would read as "every mutant survived", which is the opposite of "we did not look".

    `kill_rate` is killed / (killed + survived). Timed-out, suspicious and skipped mutants are
    reported in `counts` and are NOT in the denominator, so a module with many of them is read with
    `counts` beside the rate.

    `tool` is the mutmut executable (a throwaway virtualenv's, never one on the verify path).
    `version` is the tool's version string when the caller already knows it; otherwise it is detected
    (`detect_version`) and a tool whose version cannot be read, or whose major is neither 2 nor 3, is
    `absent` and is never executed. 2.x takes `runner`, the shell command run per mutant, and
    `use_coverage`. 3.x takes `lines` ({path: changed line numbers}, see `changed_lines`; None means
    whole files) and `tests` (test paths for its generated config) and ignores `runner`.
    """
    started = time.perf_counter()

    def out(verdict, reason, killed=0, survived=0, rate=None, counts=None, code=None, survivors=None):
        return {"verdict": verdict, "kill_rate": rate, "killed": killed, "survived": survived,
                "reason": reason, "ms": int((time.perf_counter() - started) * 1000),
                "counts": counts or {}, "code": code, "survivors": survivors or []}

    if not targets:
        return out(ABSENT, "no changed lines to mutate", code="no-targets")
    exe = tool or _TOOL
    if not tool_available(which, exe):
        return out(ABSENT, "%s is not installed -- `pip install %s` to enable this gate"
                            % (_TOOL, _TOOL), code="tool-missing")
    run_cmd = run_cmd or _default_run
    try:
        detected = (None if version else detect_version(exe, run_cmd))
    except Exception as exc:                # noqa: BLE001 - an unreadable tool is `absent`, never a pass
        return out(ABSENT, "%s version could not be read (%s) -- not measured" % (_TOOL, exc),
                   code="version-unknown")
    if not version and detected is None:
        return out(ABSENT, "%s version could not be read -- not measured, and the tool was not run"
                            % _TOOL, code="version-unknown")
    vtext = version or detected[1]
    try:
        major = int(str(vtext).split(".")[0])
    except ValueError:
        major = None
    if major not in (2, 3):
        return out(ABSENT, "%s %s is not a version this gate supports (2.x, 3.x) -- not measured"
                            % (_TOOL, vtext), code="version-unsupported")
    survivors = []
    try:
        if major == 3:
            res = _run_mutmut3(root, targets, lines, tests, exe, timeout, run_cmd, out)
            if isinstance(res, dict):
                return res
            _, counts, killed, survived, survivors = res
            text = None
        else:
            argv = [exe, "run", "--paths-to-mutate", ",".join(sorted(targets)), "--simple-output"]
            if use_coverage:
                argv.append("--use-coverage")
            if runner:
                argv += ["--runner", runner]
            code, text = run_cmd(root, argv, timeout)
    except subprocess.TimeoutExpired:
        return out(ABSENT, "%s timed out after %ss -- not measured, deliberately neither a pass "
                            "nor a merge freeze" % (_TOOL, timeout), code="timeout")
    except Exception as exc:                # noqa: BLE001 - a tool outage is `absent`, never a pass
        return out(ABSENT, "%s could not run (%s) -- not measured" % (_TOOL, exc), code="crash")
    if text is not None:
        counts = _parse_counts(text)
        killed, survived = counts.get("killed", 0), counts.get("survived", 0)
    total = killed + survived
    if total == 0:
        return _nothing_measured(out, code, text, counts)
    rate = round(killed / total, 4)
    if rate >= min_kill_rate:
        return out(VERIFIED, "kill rate %.2f >= %.2f" % (rate, min_kill_rate),
                    killed, survived, rate, counts, survivors=survivors)
    return out(UNVERIFIED, "kill rate %.2f < %.2f -- %d mutant(s) survived"
                            % (rate, min_kill_rate, survived), killed, survived, rate, counts,
                            survivors=survivors)


def _default_run(root, argv, timeout):
    """Run in its own process group and kill the WHOLE group on overrun: mutmut applies a mutant to
    the file in place and spawns the test runner through a shell, so killing only the direct child
    would leave a mutated source file and an orphaned test run behind."""
    p = subprocess.Popen(argv, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True, errors="replace", start_new_session=True)
    try:
        text, _ = p.communicate(timeout=timeout)
    except BaseException:                   # a timeout, Ctrl-C or SIGTERM: never leave the group running
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except (OSError, AttributeError):   # no process groups on this platform: kill what we can
            p.kill()
        p.communicate()
        raise
    return (p.returncode, text or "")


#: #568: seconds the review-time run may take, when `verify.mutation.max_seconds` is not set.
DEFAULT_REVIEW_SECONDS = 300


def _is_test_path(path):
    parts = path.split("/")
    name = parts[-1]
    return (any(p in ("tests", "test") for p in parts[:-1]) or name.startswith("test_")
            or name.endswith("_test.py") or name == "conftest.py")


def _git(root, argv):
    p = subprocess.run(["git", "-C", str(root), *argv], capture_output=True, text=True,
                       errors="replace")
    return p.returncode, p.stdout


def review(root, base, config=None, run_cmd=None, which=None, version=None):
    """The review-phase entry point (#568): mutate only the production Python the diff touched.

    OFF unless `verify.mutation.enabled` is true, and it never installs anything: the operator points
    `verify.mutation.tool` at a mutmut inside a throwaway virtualenv they created. Time is bounded by
    `verify.mutation.max_seconds` (default 300). `verify.mutation.floor` overrides the kill-rate
    threshold; `verify.mutation.tests` scopes 3.x's tests; `verify.mutation.runner` is 2.x's. Anything
    but a measured rate is `absent` with a `code`, and `absent` is never a pass (see `exit_code`).

    The diff is the working tree against `base`; untracked .py files count in full, since a goal's
    new module is the commonest thing to review. Only the evidence dict is returned: recording it in
    the evidence bundle and refusing at `work.py pr` below a baseline are #568's remaining slices."""
    cfg = ((config or {}).get("verify") or {}).get("mutation") or {}

    def absent(code, reason):
        return {"verdict": ABSENT, "kill_rate": None, "killed": 0, "survived": 0, "reason": reason,
                "ms": 0, "counts": {}, "code": code, "survivors": [], "targets": []}

    if cfg.get("enabled") is not True:
        return absent("disabled", "verify.mutation.enabled is not true -- mutation was not run")
    tool = cfg.get("tool")
    if not tool:
        return absent("tool-missing", "set verify.mutation.tool to the mutmut executable of a "
                                      "throwaway virtualenv; Sigma does not install it")
    code, diff = _git(root, ["diff", "--no-renames", base])
    if code != 0:
        return absent("no-base", "could not diff against %s" % base)
    changed = changed_lines(diff)
    _, untracked = _git(root, ["ls-files", "--others", "--exclude-standard"])
    for path in untracked.splitlines():
        if path.endswith(".py"):
            try:
                with open(os.path.join(root, path), encoding="utf-8") as fh:
                    changed[path] = set(range(1, len(fh.read().splitlines()) + 1))
            except OSError:
                pass
    targets = sorted(p for p in changed if p.endswith(".py") and not _is_test_path(p)
                     and os.path.isfile(os.path.join(root, p)))
    if not targets:
        return absent("no-targets", "the diff changes no production Python -- not measured")
    kw = {"tool": tool, "run_cmd": run_cmd, "which": which, "version": version,
          "lines": {p: changed[p] for p in targets}, "tests": cfg.get("tests") or None,
          "runner": cfg.get("runner"),
          "timeout": int(cfg.get("max_seconds") or DEFAULT_REVIEW_SECONDS),
          "min_kill_rate": float(cfg.get("floor", DEFAULT_MIN_KILL_RATE))}
    r = run(root, targets, **kw)
    r["targets"] = targets
    return r


def exit_code(result):
    """0 verified, 1 unverified, 3 absent -- so a script cannot read `absent` as a pass."""
    return {VERIFIED: 0, UNVERIFIED: 1}.get(result.get("verdict"), 3)


def main(argv=None):
    """`mutation.py review <sdlc_dir> --base REF` -> one JSON object on stdout, `exit_code` as status."""
    import argparse
    ap = argparse.ArgumentParser(prog="mutation.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    rv = sub.add_parser("review")
    rv.add_argument("sdlc_dir")
    rv.add_argument("--base", required=True)
    rv.add_argument("--root", default=".")
    a = ap.parse_args(argv)
    try:
        with open(os.path.join(a.sdlc_dir, "config.json"), encoding="utf-8") as fh:
            config = json.load(fh)
    except (OSError, ValueError):
        config = {}
    result = review(a.root, a.base, config)
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return exit_code(result)


def waive(sdlc_dir, goal, mutant, reason, witness_mod):
    """Mark one surviving mutant `equivalent`, with a MANDATORY reason.

    Recorded as a witness rather than a config entry so the waiver is QUERYABLE -- who waived what
    and why -- which is what turns it into provenance instead of a silent exemption. A waiver
    without a reason is refused outright: the reason IS the artefact."""
    if not reason or not str(reason).strip():
        return None
    return witness_mod.record(sdlc_dir, goal, str(mutant), "other", None,
                               detail="equivalent-mutant waiver: %s" % reason)


if __name__ == "__main__":
    raise SystemExit(main())
