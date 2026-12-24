"""Suite-wide fixtures for `tests/` (the sigma-loop suite; a private package's own test lane, if the
checkout has one, has its own `conftest.py` and its own invocation -- this file never runs there).

`_no_live_gh` (issue #1495): a prior blast-radius review (#1487, on PR #1493) counted **88 live
`gh` invocations** made by this suite, **68** of them not `--repo`-scoped -- so they resolve
against whatever remote the checkout happens to point at. Every module in this codebase that
shells out to `gh` keeps its own thin `_run_gh`-shaped wrapper (`ledger.py`, `cross_repo.py`,
`feature_owner.py`, `sources.py`, ...), and none of them do anything more exotic than
`subprocess.run(["gh", *args], ...)` (verified: no `Popen`/`check_call`/`check_output`/`os.system`
anywhere in `skills/` or `hooks/` ever names `gh`) -- so `subprocess.run` is the one seam every
current AND future call site shares.

The trap this closes: nearly every one of those wrappers is reached through a function that takes
an injectable `run=None` parameter and falls back to the real wrapper when a test omits it
(`ledger.actor`'s `(run or _run_gh)(...)` is the shape; dozens of others repeat it). A test that
forgets `run=<fake>` doesn't fail loudly -- it silently reaches the real network, and its outcome
now depends on GitHub's live state, on rate limits, and on which of this machine's `gh auth`
accounts happens to be active that day. The same review found this is not hypothetical: a fixture
in `test_backlog_precheck.py` whose meta lacked a `schema` key fell through, invisibly, to 12 live
`gh issue list` calls fetching up to 400 real issues.

This autouse fixture makes that trap loud instead of silent: for every test, `subprocess.run` is
replaced with a guard that raises the moment anything tries to invoke the real `gh` binary,
**naming the exact test** so the call site is never a mystery. A test that genuinely needs the
network opts in with `@pytest.mark.live_gh` -- the ONLY escape hatch, proven by
`tests/test_live_gh_guard.py::test_a_marked_test_reaches_the_real_process_for_a_gh_shaped_argv0`,
which actually reaches a process named `gh` under the marker rather than merely asserting "no
exception".

Scope, deliberately: this guards `subprocess.run` only, because that is the ONE mechanism every
call site in this repo actually uses today (see the audit above) -- not `subprocess.Popen`
directly, which the codebase does use (`loop.py`, to spawn `watch_daemon.py`) but never for `gh`. A future
call site that shells out to `gh` any other way is outside what this guard can see; the "cannot
rot" property this buys is that no NEW call site through the shared, already-universal
`subprocess.run` seam can silently reach the network either, not that every conceivable process
API is covered.
"""
import atexit
import gc
import os
import pathlib
import subprocess
import sys
import types
import weakref

import pytest
from _pytest.tmpdir import tmppath_result_key

import resource_mode
import _script_cache
import _tmp_retention
import _dep_recorder
import git_maintenance_support

_script_cache.install()   # at import, before any test module loads a script; see tests/test_script_cache.py
git_maintenance_support.disable_maintenance(os.environ)   # #1765: no background git maintenance in any fixture repo
# Opt-in (#2373): with SIGMA_RECORD_TEST_DEPS=<path> set, note which repository files each test file reaches.
# Unset: a no-op that wraps nothing. Installed after the script cache so it wraps the cache's loader too.
_dep_recorder.install_from_env(pathlib.Path(__file__).resolve().parent.parent)


def _real_outboxes():
    """This checkout's decision outbox and, from a linked worktree, the main checkout's (#2484)."""
    root = pathlib.Path(__file__).resolve().parent.parent
    roots = [root]
    try:
        common = subprocess.run(["git", "-C", str(root), "rev-parse", "--git-common-dir"], capture_output=True,
                                text=True, check=True).stdout.strip()
        roots.append((root / common).resolve().parent)
    except (OSError, subprocess.CalledProcessError):
        pass   # not a git checkout (an exported tree): only its own folder exists
    return tuple(sorted({os.path.join(os.path.realpath(r), ".sdlc", "state", "decision-outbox") + os.sep
                         for r in roots}))


_REAL_OUTBOXES = _real_outboxes()
_OUTBOX_WRITES = []


def _refuse_real_outbox(event, args):
    """An audit hook, so it sees every freshly loaded copy of the writer. Raising stops the write itself."""
    if event != "open" or not isinstance(args[0], str) or "decision-outbox" not in args[0]:
        return
    if args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT) and os.path.realpath(args[0]).startswith(_REAL_OUTBOXES):
        _OUTBOX_WRITES.append(args[0])
        raise PermissionError("a test may not write the real checkout's decision outbox: " + args[0])


sys.addaudithook(_refuse_real_outbox)


@pytest.fixture(autouse=True)
def _no_write_to_the_real_decision_outbox():
    """The writer never raises, so the refusal is reported here. A test passes a tmp `.sdlc`, never a relative
    one. NOT seen: a write by a subprocess the test starts."""
    del _OUTBOX_WRITES[:]
    yield
    found = list(_OUTBOX_WRITES)
    del _OUTBOX_WRITES[:]
    assert not found, "this test wrote to the real decision outbox (use a tmp .sdlc): %s" % found


def _first_token(cmd):
    """The thing that would actually get exec'd, from either calling convention `subprocess.run`
    accepts: a plain string (used with `shell=True`, e.g. `"gh pr list"`) or an argv sequence
    (`["gh", "pr", "list"]`, or `["/usr/bin/gh", ...]`, or a mix of `str`/`bytes`/`os.PathLike`)."""
    if cmd is None:
        return None
    if isinstance(cmd, (list, tuple)):
        if not cmd:
            return None
        token = cmd[0]
    else:
        token = cmd
    if isinstance(token, bytes):
        token = token.decode("utf-8", errors="replace")
    token = str(token)
    if isinstance(cmd, (str, bytes)):
        # a shell-string command: only its first whitespace-separated word names the program
        stripped = token.strip()
        if not stripped:
            return None
        token = stripped.split(None, 1)[0]
    return token


def _is_gh_argv(cmd):
    """True if this `subprocess.run` call would invoke the real `gh` CLI (by name, wherever on
    disk it resolves from — a bare `"gh"` found on `PATH`, or a full path ending in `/gh`)."""
    token = _first_token(cmd)
    if not token:
        return False
    name = token.replace("\\", "/").rsplit("/", 1)[-1]
    return name in ("gh", "gh.exe")


def _rss_mb():
    try:
        import resource   # POSIX only: on Windows the RSS bound is inert (0 MB), the copies ceiling still runs
    except ImportError:
        return 0.0
    r = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return r / (1024 * 1024 if sys.platform == "darwin" else 1024)


def pytest_collectstart(collector):
    if isinstance(collector, pytest.Module):
        _dep_recorder.set_current(collector.path)


def pytest_collectreport(report):
    _dep_recorder.set_current(None)


_ITEM_PATHS = {}   # nodeid -> test file, filled at collection; read by the two log hooks below


def pytest_runtest_logstart(nodeid, location):
    """Name the test file the reaches of this test belong to (#2373). A log hook, not `pytest_runtest_protocol`:
    that one is in tests/test_no_skip_hooks.py's list of hooks a conftest may not define."""
    _dep_recorder.set_current(_ITEM_PATHS.get(nodeid))


def pytest_runtest_logfinish(nodeid, location):
    """Runs after the test's teardown: clear the current file, then remove the directories of a passed test
    (#2046), now that every fixture (a `monkeypatch` of `os` among them) has been undone."""
    _dep_recorder.set_current(None)
    for path in _PENDING_REMOVAL.pop(nodeid, ()):
        if _tmp_retention.force_rmtree(path):
            _tmp_retention.remove_siblings(path)    # its numbered name is free again (#2418)


def pytest_itemcollected(item):
    """Count every collected item on its own session (not a module global: an in-process `pytest.main`
    is a second session). `-k`/`-m` deselect later, in `pytest_collection_modifyitems`, so this is the
    size of the tree whose collection the RSS guard below judges (#2225)."""
    item.session._sigma_collected = getattr(item.session, "_sigma_collected", 0) + 1
    _ITEM_PATHS[item.nodeid] = item.path


DURATIONS_FILE = pathlib.Path(__file__).resolve().parent.parent / "tools" / "test_durations.json"


def load_durations(path=None):
    """Measured seconds per test node id, from `tools/test_durations.json` (tests over 1 s; see
    `tools/test_durations.py` to regenerate). A missing, unreadable or malformed file is an empty map:
    the order is then exactly pytest's own (#2372)."""
    import json
    try:
        data = json.loads((path or DURATIONS_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {k: float(v) for k, v in data.items() if isinstance(v, (int, float)) and not isinstance(v, bool)}


def order_heaviest_first(items, durations):
    """Recorded items first, longest first; unrecorded items after them in their original order.
    `sorted` is stable, so equal durations also keep their original order. Deterministic from the file
    alone, so every xdist worker computes the same order (xdist requires identical collection)."""
    if not durations:
        return list(items)
    recorded = [i for i in items if i.nodeid in durations]
    rest = [i for i in items if i.nodeid not in durations]
    return sorted(recorded, key=lambda i: -durations[i.nodeid]) + rest


def pytest_collection_modifyitems(config, items):
    """Start the long tests first so they overlap the many short ones (with `--dist worksteal` an idle
    worker steals queued work). Reorders only; selects and deselects nothing (#2372)."""
    items[:] = order_heaviest_first(items, load_durations())


def pytest_collection_finish(session):
    _script_cache.fresh = True   # collection is over: from here every load is a fresh module
    # n = every item collected, BEFORE -k/-m deselection: the peak is the RSS of collecting all of them,
    # so dividing it by the selected few failed `pytest tests/ -k lock` on a healthy tree (#2225).
    peak, n = _rss_mb(), getattr(session, "_sigma_collected", 0)
    session.config._collect_rss_mb, session.config._collect_n = peak, n
    if n > 200:
        worst = _script_cache.worst_live_copies(pathlib.Path(__file__).resolve().parent.parent)
        if worst and worst[0][1] > _script_cache.MAX_COPIES:
            pytest.exit(f"{worst[0][1]} live copies of one script module after collection (max "
                        f"{_script_cache.MAX_COPIES}): {worst}; see tests/test_script_cache.py", returncode=3)
    if n > 200 and peak > _script_cache.rss_bound_mb(n):   # a collection of <= 200 items (one file) is too small to judge
        pytest.exit(f"collection peaked at {peak:.0f} MB for {n} tests (bound "
                    f"{_script_cache.rss_bound_mb(n):.0f}): a script is being loaded uncached; "
                    "see tests/test_script_cache.py", returncode=3)


def _ram_mb():
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) // 1024
    except OSError:
        pass
    return os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") // (1024 * 1024)


@pytest.hookimpl(optionalhook=True)   # xdist's hook: without pytest-xdist installed it is unknown and aborts pytest (exit 3)
def pytest_xdist_auto_num_workers(config):
    """`-n auto` = as many workers as fit in HALF of this machine's available RAM at SIGMA_TEST_WORKER_MB each
    (default 2500), capped by CPUs: max(1, min(cpu_count, _ram_mb() // 2 // per)). The figure is measured, not
    guessed: on 8 Dec 2026 a whole-suite run at 4 workers in a 4 CPU / 16 GB container peaked at 2,456 MB for the
    worst worker (RSS summed over its process tree) and 6,337 MB in total; 2,500 is that peak rounded up. Half of
    memory because every worker can reach its peak at the same moment and the set still fits. Not measured: PSS
    (tree RSS double-counts pages shared by fork) or any other machine. A constant `-n 4` copied from a laptop
    OOM-killed a 24 GB Mac, so the answer stays derived from RAM. `skills/sigma-doctor` prints the same figure from
    its own copy; tests/test_doctor_test_workers_2360.py pins the two to one answer.

    `PYTEST_XDIST_AUTO_NUM_WORKERS` (what the resource guard's `loop.py verify` exports) is a CEILING on that
    answer: xdist's own reader of it is `trylast` and this hook answers first, so without reading it here the
    grant never reaches this suite (#2107). A positive integer lowers the count; unset, empty, zero, negative or
    non-numeric changes nothing; it never raises it."""
    per = int(os.environ.get("SIGMA_TEST_WORKER_MB", "2500"))
    n = max(1, min(os.cpu_count() or 1, _ram_mb() // 2 // per))
    try:
        cap = int(os.environ.get("PYTEST_XDIST_AUTO_NUM_WORKERS", ""))
    except ValueError:
        return n
    return min(n, cap) if cap >= 1 else n


def pytest_runtest_teardown(item, nextitem):
    """Release per-file script caches when the run leaves a test file. A collected script copy that is a
    test-module global (`RB = _mod("rulebook")`) keeps `_BANK`, a fresh `unpark` tree loaded at test time, for
    the whole session: ~79 `legacy.py` copies per file, 99.7% of what survives gc (see
    tests/test_release_file_caches.py). Cleared at the file boundary, not per test, so a file loads it once."""
    if nextitem is not None and nextitem.module is item.module:
        return
    cleared = False
    for v in list(vars(item.module).values()):
        bank = getattr(v, "_BANK", None) if isinstance(v, types.ModuleType) else None
        if isinstance(bank, list) and bank:
            bank.clear()
            cleared = True
    if cleared:
        gc.collect()


@pytest.fixture(autouse=True)
def _scripts_load_fresh_at_test_time(request):
    """The script cache serves COLLECTION only (module-level and import-time loads, which pytest keeps alive).
    Loads made while a test runs are fresh, as before: a first full run with the cache on for those too failed
    933 tests (modules cached while a test had pathlib/sys.modules stubbed, then reused by others)."""
    _script_cache.fresh = request.node.get_closest_marker("shared_scripts") is None
    yield
    _script_cache.fresh = True


# #1939 follow-up: the per-account GraphQL bucket (gh_quota) lives in the machine-wide resource state folder, and a
# test run wrote this machine's real bucket. Set before any script is collected: every test gets a session temp
# folder unless the caller set one; tests of the default location pass their own env or monkeypatch it already.
_OWN_RESOURCE_DIR = None   # set only by the process that creates it, removed at that process's exit (#2046)
_INHERITED_ENV = "SIGMA_TEST_RESOURCE_DIR_OWNER"   # the folder a controller made, so a worker can tell it is not the caller's


def claim_resource_dir(env, make=None):
    """Return the folder this process made for itself, or None when it keeps the caller's.

    A caller-set SIGMA_RESOURCE_DIR is kept (a test of the default location passes its own). Otherwise this
    process makes a temp folder and records it in `_INHERITED_ENV`. An xdist worker inherits both
    variables, sees its SIGMA_RESOURCE_DIR equal to the recorded one, and makes its OWN folder, so no two workers
    share one per-account GraphQL bucket (a refusal one test records must not hold another's CLI, #2425)."""
    if make is None:
        import tempfile
        make = lambda: tempfile.mkdtemp(prefix="sigma-test-resource-")
    current = env.get("SIGMA_RESOURCE_DIR")
    if current and current != env.get(_INHERITED_ENV):
        return None
    mine = make()
    env["SIGMA_RESOURCE_DIR"] = mine
    env[_INHERITED_ENV] = mine   # every maker records, so a pytest started by a worker's test also separates its workers
    return mine


_OWN_RESOURCE_DIR = claim_resource_dir(os.environ)


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "timeout(seconds): per-test limit from pytest-timeout (installed in the full CI tier, #2255); declared here "
        "so a run without the plugin still knows the marker.",
    )
    config.addinivalue_line(
        "markers",
        "shared_scripts: for tests/test_script_cache.py only -- turns the collection-time script cache "
        "on for this test so the cache itself can be tested.",
    )
    config.addinivalue_line(
        "markers",
        "live_gh: this test is allowed to invoke the real `gh` CLI (network, live GitHub "
        "state) -- use only when the test genuinely needs it; see tests/conftest.py.",
    )
    config.addinivalue_line(
        "markers",
        "slow: a label for a test whose cost grows with the repository (#596); nothing deselects it, "
        "CI runs it, and it carries a large hang guard instead of a short limit.",
    )
    config.addinivalue_line(
        "markers",
        "real_atexit: this test exercises the real atexit.register; the suite otherwise unregisters every "
        "loop.py exit hook at teardown (#2081). Such a test removes its own callback.",
    )


def pytest_sessionstart(session):
    """One base temp per run, so a concurrent run's numbered-directory pruning cannot reach ours (#1868). Done here
    and not in `pytest_configure`, which tests/test_no_skip_hooks.py allows to register marker names only. The
    tmpdir plugin's factory exists by now and has not made its base yet, so its given base is set directly. An
    explicit --basetemp is kept; an xdist worker already has its own (a child of the controller's)."""
    config = session.config
    factory = getattr(config, "_tmp_path_factory", None)
    if factory is None or config.option.basetemp is not None or hasattr(config, "workerinput"):
        return
    _tmp_retention.prune_stale_bases()
    config._sigma_tmp_base = _tmp_retention.new_run_base()
    factory._given_basetemp = pathlib.Path(config._sigma_tmp_base)


def pytest_sessionfinish(session, exitstatus):
    _dep_recorder.write_part()   # no-op unless SIGMA_RECORD_TEST_DEPS is set (#2373)
    if _OWN_RESOURCE_DIR and not os.environ.get(_tmp_retention.KEEP_ENV):
        _tmp_retention.force_rmtree(_OWN_RESOURCE_DIR)
    base = getattr(session.config, "_sigma_tmp_base", None)
    if not base or os.environ.get(_tmp_retention.KEEP_ENV):
        return
    if exitstatus == 0:
        _tmp_retention.force_rmtree(base)           # also what mktemp'd and session-scoped dirs need
    else:
        _tmp_retention.make_tree_writable(base)      # kept for the failed tests; a person can rm -rf it
        _tmp_retention.remove_empty_dirs(base)


def pytest_terminal_summary(terminalreporter, exitstatus, config):
    base = getattr(config, "_sigma_tmp_base", None)
    if base and os.path.isdir(base):
        terminalreporter.write_line(f"temp directories of failed tests kept under {base}")


_PENDING_REMOVAL = {}   # nodeid -> temp directories of that test to remove once its teardown is over


@pytest.fixture
def tmp_path(tmp_path, request):
    """pytest's `tmp_path`, with its removal done by `pytest_runtest_logfinish` (#2046). pytest's own removal
    (policy "failed") runs inside this fixture's teardown, and a test that still has `os.open`, `os.unlink` or
    `os.replace` patched at that moment (its `monkeypatch` was requested before `tmp_path`, or by an autouse
    fixture) broke `shutil.rmtree` and errored a passing test. After logfinish nothing is patched. A failed
    test's directory is kept; the tree is made writable first either way, for the base's removal."""
    yield tmp_path
    _tmp_retention.make_tree_writable(tmp_path)
    if not os.environ.get(_tmp_retention.KEEP_ENV):
        passed = request.node.stash.get(tmppath_result_key, {}).get("call", True)   # pytest's own judgement
        if passed:
            _PENDING_REMOVAL.setdefault(request.node.nodeid, []).append(tmp_path)


#: the genuine builtin, captured when this file is imported, before anything wraps it
_REAL_ATEXIT_REGISTER = atexit.register


def _is_loop_exit_hook(func):
    """True for a function defined in `sigma-loop/scripts/loop.py`, whichever copy of the module it came from."""
    code = getattr(func, "__code__", None)
    return code is not None and code.co_filename.replace(os.sep, "/").endswith("sigma-loop/scripts/loop.py")


@pytest.fixture(autouse=True)
def _loop_exit_hook_is_not_kept(request, monkeypatch):
    """#2081: the first `_mark_publish` of a loaded `loop` copy arms an `atexit` hook (`loop._arm_exit_flush`). The suite
    loads a FRESH `loop` copy per test and marks in-process in hundreds of tests, so left alone every marking
    test would (a) keep its dead copy's whole namespace alive until pytest exits, because `atexit.register(fn)`
    pins `fn.__globals__` (measured on `tests/test_merge_reconcile.py`, 59 tests, serial: peak RSS 276 MB with
    no exit hook, 696 MB with the hook and no fixture, 272 MB with it; this file already records that a constant
    worker count OOM-killed a 24 GB Mac), and (b) PUBLISH its marks when pytest exits (measured:
    `ledger: published (claim of 10)` printed after the final pass line).
    So the hook of a `loop.py` copy is unregistered at the end of the test that registered it. Product code
    stays unaware of tests. Only `loop.py` callbacks are touched; a test that needs the real registration opts
    out with `@pytest.mark.real_atexit` and removes its own callback."""
    if request.node.get_closest_marker("real_atexit"):
        monkeypatch.setattr(atexit, "register", _REAL_ATEXIT_REGISTER)       # the genuine builtin, not the backstop
        yield
        return
    real = atexit.register
    remembered = []

    def register(func, *args, **kwargs):
        if _is_loop_exit_hook(func):
            remembered.append(func)
        return real(func, *args, **kwargs)

    monkeypatch.setattr(atexit, "register", register)
    yield
    for func in remembered:
        atexit.unregister(func)
    remembered.clear()


@pytest.fixture(scope="session", autouse=True)
def _loop_exit_hooks_backstop():
    """The backstop of `_loop_exit_hook_is_not_kept`. A MODULE- or SESSION-scoped fixture is set up before the
    function-scoped fixture of the first test that uses it, so a mark it makes registers an `atexit` hook the
    function-scoped fixture never sees: that hook would stay for the whole run, collect every later mark made on
    the shared `loop` copy and publish them when pytest exits. This wraps `atexit.register` for the whole
    session and, at the end of it, unregisters whatever `loop.py` hook is still alive. WEAK references on
    purpose: a strong one would pin every dead `loop` copy for the session and undo the function-scoped
    fixture's whole point (the copy's namespace is what `atexit` pins). Marks made while a test module is still
    being COLLECTED are not covered (none known)."""
    kept = []

    def register(func, *args, **kwargs):
        result = _REAL_ATEXIT_REGISTER(func, *args, **kwargs)
        if _is_loop_exit_hook(func):
            kept.append(weakref.ref(func))
        return result

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(atexit, "register", register)
        yield
        for ref in kept:
            func = ref()
            if func is not None:
                atexit.unregister(func)


@pytest.fixture(autouse=True)
def _no_host_leak_patterns(monkeypatch):
    """#375: a developer shell that exports SIGMA_LEAK_PATTERNS must not change a test's result."""
    monkeypatch.delenv("SIGMA_LEAK_PATTERNS", raising=False)


@pytest.fixture(autouse=True)
def _no_host_verify_approval(monkeypatch):
    """#2066: a shell (a cloud environment, say) that exports SIGMA_TRUSTED_VERIFY_SHA256 must not grant or reword a
    test's verify. Tests of the approval set it themselves."""
    monkeypatch.delenv("SIGMA_TRUSTED_VERIFY_SHA256", raising=False)


@pytest.fixture(autouse=True)
def _resource_guard_off_by_default(monkeypatch):
    """#1600: the picker's resource gate reads the real machine; a loaded developer machine must not
    change an unrelated test's result. Tests of the gate itself set SIGMA_RESOURCE_MODE or the config key. A test that builds
    its own subprocess env carries the mode with `resource_mode.carry(env)`."""
    monkeypatch.setenv(resource_mode.KEY, resource_mode.DEFAULT)


@pytest.fixture(autouse=True)
def _restore_sibling_modules():
    """test_resource_verify_1601.py (and 1768, which imports its `env` fixture) re-import the resource modules.
    Unrestored, a later test in the same process (test_resource_hold.py patches the module objects it imported at
    collection) patches stale objects while loop.py loads the fresh ones, so its fake machine never applies and 7
    hold tests fail (reproduced on a clean origin/main with 1601 then hold)."""
    names = ("resource_guard", "resource_lease", "bounded_run", "resource_verify")
    saved = {n: sys.modules.get(n) for n in names}
    yield
    for n, mod in saved.items():
        if mod is None:
            sys.modules.pop(n, None)
        else:
            sys.modules[n] = mod


@pytest.fixture(autouse=True)
def _no_live_gh(request, monkeypatch):
    """#1495: fail loud, naming the call site, on any `subprocess.run` that would invoke the real
    `gh` CLI -- unless this test is marked `@pytest.mark.live_gh`."""
    if request.node.get_closest_marker("live_gh") is not None:
        return  # opted in explicitly -- leave subprocess.run untouched for this test

    real_run = subprocess.run
    nodeid = request.node.nodeid

    def _guarded_run(*args, **kwargs):
        cmd = kwargs.get("args", args[0] if args else None)
        if _is_gh_argv(cmd):
            raise RuntimeError(
                "un-injected live `gh` call from %s: subprocess.run(%r, ...) would reach the "
                "real GitHub CLI (#1495). Inject this repo's `run=` convention (most functions "
                "under skills/sigma-loop/scripts/ take one) with a fake, or mark the test "
                "@pytest.mark.live_gh if it genuinely needs the network." % (nodeid, cmd)
            )
        return real_run(*args, **kwargs)

    monkeypatch.setattr(subprocess, "run", _guarded_run)

    # #229: preflight.py's runner uses `Popen` directly (it must kill a whole process group on a
    # timeout, which `subprocess.run` cannot), so the one-seam claim above no longer holds on its
    # own. Guard `Popen` for `gh` too -- a subclass, so `subprocess.run`'s own internal `Popen` and
    # every isinstance check keep working.
    real_popen = subprocess.Popen

    class _GuardedPopen(real_popen):
        def __init__(self, args, *a, **kw):
            if _is_gh_argv(args):
                raise RuntimeError(
                    "un-injected live `gh` call from %s: subprocess.Popen(%r, ...) would reach "
                    "the real GitHub CLI (#1495, #229). Inject a fake runner, or mark the test "
                    "@pytest.mark.live_gh." % (nodeid, args))
            super().__init__(args, *a, **kw)

    monkeypatch.setattr(subprocess, "Popen", _GuardedPopen)


@pytest.fixture(autouse=True)
def _offline_gh_for_child_processes(request, monkeypatch, tmp_path_factory):
    """#229: the guard above sees only THIS process. A test that runs a script as a child process
    (`/sigma-init`'s CLI now runs `gh auth status` in its preflight) would reach the developer's real,
    logged-in `gh` -- network, and an outcome that depends on whose machine it is. Every child
    therefore gets an empty gh config and no token: `gh auth status` answers "not logged in" locally
    (measured: 0.02s, no network), exactly like an unconfigured CI runner. `live_gh` tests opt out."""
    if request.node.get_closest_marker("live_gh") is not None:
        return
    monkeypatch.setenv("GH_CONFIG_DIR", str(tmp_path_factory.mktemp("gh-config")))
    for name in ("GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "GITHUB_ENTERPRISE_TOKEN"):
        monkeypatch.delenv(name, raising=False)


#: #239: the plugin's previous env prefix, from fragments (a guarded private name in this tree).
_RETIRED_ENV_PREFIX = ("LOOP" "SMITH") + "_"


@pytest.fixture(autouse=True)
def _no_host_legacy_env(monkeypatch):
    """#239: Sigma now READS operator env vars under the plugin's previous prefix when the SIGMA_
    name is unset. A developer machine still running the old plugin may export them, which would
    silently change what a test observes; every test starts without them and sets its own."""
    for name in [k for k in os.environ if k.startswith(_RETIRED_ENV_PREFIX)]:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def _no_host_plugin_inventory(monkeypatch, tmp_path_factory):
    """#240/#314: `coexist.py` prints a notice on init, loop start, claim/record and the watcher
    when the host has the plugin under the previous name ENABLED -- read from `$CLAUDE_CONFIG_DIR`
    (else `~/.claude`) and `$CODEX_HOME` (else `~/.codex`). Nothing refuses any more, but a
    developer machine that still has it enabled would put that line into every such test's
    output. Each test starts with both pointed at an empty directory (a test that needs an
    inventory builds its own); `SIGMA_ALLOW_COEXIST` is cleared too, so the tests prove the
    DEFAULT (no override needed) rather than the silenced notice."""
    empty = tmp_path_factory.mktemp("host-plugin-inventory")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(empty / "claude"))
    monkeypatch.setenv("CODEX_HOME", str(empty / "codex"))
    monkeypatch.delenv("SIGMA_ALLOW_COEXIST", raising=False)


@pytest.fixture(autouse=True)
def _no_host_session_ids(monkeypatch):
    """#2026: `loop.py next` reads the context of the host session named by these ids. Run from a
    Claude Code or Codex shell, every `next` test would otherwise read the developer's own live
    transcript or rollout. Tests that need one set their own."""
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)
    monkeypatch.delenv("CODEX_THREAD_ID", raising=False)
    monkeypatch.delenv("CODEX_SESSION_ID", raising=False)


@pytest.fixture(autouse=True)
def _restore_run_identity_env():
    """`loop.py start|next --session-pid` run in-process exports SIGMA_RUN_ID (and `start` also
    SIGMA_SESSION_GENERATION) into this process, so its own children inherit it. Unrestored, a later test in
    the same worker inherits it too: a subprocess `loop.py next` then runs as a headless worker and skips the
    knowledge-graph warning (test_kg_auto_refresh's once-a-day pick test failed after
    test_context_handoff_2027's bare-handoff test on one xdist worker). Each test ends with the values it
    started with."""
    names = ("SIGMA_RUN_ID", "SIGMA_SESSION_GENERATION")
    saved = {n: os.environ.get(n) for n in names}
    yield
    for n, value in saved.items():
        if value is None:
            os.environ.pop(n, None)
        else:
            os.environ[n] = value


@pytest.fixture(autouse=True)
def _hermetic_graphql_capability_env(monkeypatch):
    """#801: a cloud/CI shell that exports CLAUDE_CODE_REMOTE or SIGMA_GH_GRAPHQL must not add a
    capability row to (or otherwise perturb) unrelated tests. Tests that want the signal set it."""
    monkeypatch.delenv("CLAUDE_CODE_REMOTE", raising=False)
    monkeypatch.delenv("SIGMA_GH_GRAPHQL", raising=False)
    monkeypatch.delenv("SIGMA_GH_BREAKER_COOLDOWN", raising=False)   # #895: gh_api.read_issue's breaker


@pytest.fixture(autouse=True)
def _hermetic_upkeep_machine_env(monkeypatch):
    """#917: a developer shell that exports SIGMA_UPKEEP_JOB must not open the machine door of an upkeep gate under
    test. Tests that want the variable set it (or inject an `environ`)."""
    monkeypatch.delenv("SIGMA_UPKEEP_JOB", raising=False)


@pytest.fixture(autouse=True)
def _hermetic_codex_cli_resolution(monkeypatch, tmp_path_factory):
    """#1648: the shared Codex CLI resolver also looks in the ChatGPT app bundle on darwin, so on a developer
    Mac a test that resolves with the real environment would silently find /Applications. Every test starts
    with SIGMA_CODEX_BIN pointing at an absolute path that does not exist (an invalid override REFUSES, it
    never falls through to PATH or the app); a test that needs a Codex binary sets its own, and the resolver's
    own tests pass `env=` explicitly."""
    monkeypatch.setenv("SIGMA_CODEX_BIN", str(tmp_path_factory.mktemp("no-codex") / "codex"))

