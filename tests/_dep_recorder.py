"""Opt-in recorder of which repository files each test FILE really reaches (#2373, slice T2).

Active only when ``SIGMA_RECORD_TEST_DEPS=<output path>`` is set; ``install_from_env()`` returns None and
touches nothing otherwise. A static import graph cannot see these dependencies (scripts are loaded by path,
launched as subprocesses, and files are read), so three seams record them at run time:

* ``loader``     -- ``importlib.util.spec_from_file_location`` (every helper, ``_script_cache`` included,
                    calls it through the module attribute, so one wrapper covers them all);
* ``subprocess`` -- ``subprocess.Popen.__init__`` (``subprocess.run``, ``check_output`` and ``Popen`` all
                    pass through it, and the conftest ``gh`` guards subclass it, so they stay in line);
* ``open``       -- ``builtins.open`` and ``io.open`` (``Path.read_text``/``read_bytes``/``open`` go
                    through ``io.open``, except on 3.10, where ``pathlib._NormalAccessor.open`` is replaced too); only read modes are noted.

Paths outside the repository, temp paths, ``.git`` and bytecode are ignored. Each pytest process appends to the
journal of its worker name, ``<output>.part.<worker>``, one JSON line per flush (when a test or collection ends, and at
session end), so a worker killed mid-run (a ``--timeout-method=thread`` timeout calls ``os._exit``) loses at most
the test in flight, and two processes that share a name (a replaced xdist worker, a test that runs pytest in a subprocess
and so inherits the variable) append to one file, one line each, instead of replacing each other's. Each line also lists the test files that ran (``ran``), which is what lets
``tools/test_deps.py merge <output>`` name a test file that ran and has no entry.
Attribution: the module being collected, then the test item's file while it runs.

Function edges (#2433, rule d), opt-in on top of the above with ``SIGMA_RECORD_FUNCS=1`` (or a comma list of path
prefixes): per test file, the qualified names of the functions of files under those prefixes that it ENTERED
(``tests/_func_trace.py``, ``sys.monitoring``, Python 3.12+; elsewhere it says so on stderr and records none), in the
pytest process and in Python children it spawns (``tests/_funcs_boot/sitecustomize.py`` via ``PYTHONPATH``). Each journal
line may carry ``funcs`` ``{test: {file: [names]}}``, ``text_reads`` ``{test: [file]}`` (the test opened the file: it
depends on its text, whatever it runs) and ``spawned`` ``{test: [file]}`` (a subprocess was given the file's path), and a
child's line carries ``"origin": "child"``. ``merge`` decides from these which edges may be narrowed to functions.
"""
import builtins
import importlib.util
import io
import json
import os
import pathlib
import subprocess
import sys

ENV = "SIGMA_RECORD_TEST_DEPS"
FUNCS_ENV = "SIGMA_RECORD_FUNCS"     # #2433: `1`, or comma-separated repository-relative prefixes (default: the hub directory)
DEFAULT_FUNC_PREFIXES = ("skills/sigma-loop/scripts/",)
CHILD_PART = "children"              # the journal every Python child of a recorded test appends to
ALL_HOOKS = ("loader", "subprocess", "open")
_SKIP_PARTS = {".git", "__pycache__", ".pytest_cache"}

_state = None   # None when not recording


class _State:
    def __init__(self, root, out, hooks):
        self.root = os.path.realpath(root)
        self.prefix = self.root + os.sep
        self.out = out
        self.current = None
        self.edges = {}
        self.ran = set()
        self.dirty_edges = {}   # edges noted since the last flush
        self.dirty_ran = set()
        self.tracer = None       # a `_func_trace.Tracer` when function recording is on
        self.func_prefixes = ()
        self.text_reads, self.dirty_text_reads = {}, {}
        self.spawned, self.dirty_spawned = {}, {}
        self.py_spawns, self.dirty_py_spawns = {}, {}   # Python children handed the boot directory, per test file
        self.hooks = hooks
        self.originals = {}
        self.wrappers = {}   # hook -> (owner, attribute name, our wrapper), for reassert()


def _rel(st, path):
    """Repository-relative posix path of an existing file, or None."""
    try:
        p = os.fspath(path)
        if isinstance(p, bytes):
            p = os.fsdecode(p)
        if not os.path.isabs(p):
            p = os.path.join(os.getcwd(), p)
        p = os.path.normpath(p)
        if not p.startswith(st.prefix):
            p = os.path.realpath(p)
            if not p.startswith(st.prefix):
                return None
        rel = p[len(st.prefix):].replace(os.sep, "/")
        if _SKIP_PARTS.intersection(rel.split("/")) or rel.endswith((".pyc", ".pyo")):
            return None
        return rel if os.path.isfile(p) else None
    except (TypeError, ValueError, OSError):
        return None


def _mark(table, dirty, test, rel):
    seen = table.setdefault(test, set())
    if rel not in seen:
        seen.add(rel)
        dirty.setdefault(test, set()).add(rel)


def note(path, kind=None):
    """Record that the current test file reaches `path`. `kind` is `open` (read as text) or `spawn` (named in a
    subprocess's arguments) for the function-edge bookkeeping; the file edge itself is the same for every kind."""
    st = _state
    if st is None or st.current is None:
        return
    rel = _rel(st, path)
    if rel is not None and rel != st.current:
        known = st.edges.setdefault(st.current, set())
        if rel not in known:
            known.add(rel)
            st.dirty_edges.setdefault(st.current, set()).add(rel)
        if st.tracer is not None and rel.startswith(st.func_prefixes):
            if kind == "open":
                _mark(st.text_reads, st.dirty_text_reads, st.current, rel)
            elif kind == "spawn":
                _mark(st.spawned, st.dirty_spawned, st.current, rel)


def set_current(path):
    """Name the test file the next reaches belong to (None between files)."""
    st = _state
    if st is None:
        return
    if path is None:
        st.current = None
        if st.tracer is not None:
            st.tracer.set_current(None)
        flush()
        return
    try:
        p = os.path.realpath(os.fspath(path))
    except (TypeError, ValueError, OSError):
        st.current = None
        if st.tracer is not None:
            st.tracer.set_current(None)
        return
    st.current = p[len(st.prefix):].replace(os.sep, "/") if p.startswith(st.prefix) else None
    if st.tracer is not None:
        st.tracer.set_current(st.current)
    reassert()
    if st.current is not None and st.current not in st.ran:
        st.ran.add(st.current)
        st.dirty_ran.add(st.current)


def reassert():
    """Put back any of our wrappers something replaced since install (#2404). tests/conftest.py is executed a
    second time by a test, and its `_script_cache.install()` assigns the loader again, silently dropping ours:
    every later test file in that worker then lost its loader edges. Called at the start of each test."""
    st = _state
    if st is None:
        return
    for owner, attr, wrapper in st.wrappers.values():
        if getattr(owner, attr) is not wrapper:
            # `_NormalAccessor.open` is a plain function in a class body: keep it a staticmethod.
            setattr(owner, attr, staticmethod(wrapper) if owner is getattr(pathlib, "_NormalAccessor", None) else wrapper)


def _read_mode(mode, kw_flags=None):
    return isinstance(mode, str) and not any(c in mode for c in "wax+")


def _boot_dir():
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "_funcs_boot")


def _after_fork():
    """A forked child (multiprocessing, os.fork) shares the tracer but usually leaves through os._exit, so what it
    entered is lost: say it started and never that it finished, and `merge` withholds the test's function edges."""
    st = _state
    if st is None or st.tracer is None or not st.current:
        return
    line = json.dumps({"version": 1, "files": {}, "ran": [], "origin": "child", "child_start": {st.current: 1}},
                      separators=(",", ":")) + "\n"
    try:
        fd = os.open(part_path(st.out, CHILD_PART), os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
        try:
            os.write(fd, line.encode("utf-8"))
        finally:
            os.close(fd)
    except OSError:
        pass


def _python_like(args, kw):
    """True when the command's program is a Python interpreter (a shell command line, whose children we cannot tell,
    counts too): the children the boot directory can make report, so each must answer with a `child_done`."""
    try:
        first = args[0] if isinstance(args, (list, tuple)) else str(args).split()[0]
        if kw.get("shell") or (isinstance(first, str) and os.path.basename(first) in ("sh", "bash", "zsh", "env")):
            return True
        return os.path.basename(os.fsdecode(first)).lower().startswith("python")
    except (IndexError, TypeError, ValueError):
        return True


def _child_env(st, env):
    """`env` (or the current environment) with what a Python child needs to record its function entries."""
    env = dict(os.environ if env is None else env)
    env["SIGMA_FUNCS_OUT"] = part_path(st.out, CHILD_PART)
    env["SIGMA_FUNCS_TEST"] = st.current
    env["SIGMA_FUNCS_ROOT"] = st.root
    env["SIGMA_FUNCS_PREFIXES"] = "\n".join(st.func_prefixes)
    boot = _boot_dir()
    old = env.get("PYTHONPATH")
    env["PYTHONPATH"] = boot + (os.pathsep + old if old else "")
    return env


def install(root, out, hooks=ALL_HOOKS, func_prefixes=()):
    global _state
    uninstall()
    st = _state = _State(root, out, tuple(hooks))
    if func_prefixes:
        import _func_trace   # tests/ is on sys.path (conftest imports this module as `_dep_recorder`)
        if not _func_trace.available():
            print("_dep_recorder: %s needs Python 3.12 or newer (sys.monitoring); no function edges are recorded"
                  % FUNCS_ENV, file=sys.stderr)
        else:
            st.tracer = _func_trace.Tracer(st.root, func_prefixes)
            st.func_prefixes = tuple(func_prefixes)
            st.tracer.start()
            if hasattr(os, "register_at_fork"):
                os.register_at_fork(after_in_child=_after_fork)
    if "loader" in hooks:
        real = st.originals["loader"] = importlib.util.spec_from_file_location

        def spec_from_file_location(name, location=None, *a, **k):
            if location is not None:
                note(location)
            return real(name, location, *a, **k)
        importlib.util.spec_from_file_location = spec_from_file_location
        st.wrappers["loader"] = (importlib.util, "spec_from_file_location", spec_from_file_location)
    if "subprocess" in hooks:
        real_init = st.originals["subprocess"] = subprocess.Popen.__init__

        def __init__(self, args, *a, **k):
            if _state is not None and _state.current is not None:
                if _state.tracer is not None and _state.current:
                    if _python_like(args, k):
                        _state.py_spawns[_state.current] = _state.py_spawns.get(_state.current, 0) + 1
                        _state.dirty_py_spawns[_state.current] = _state.py_spawns[_state.current]
                    if len(a) > 9:      # `env` given positionally
                        a = list(a)
                        a[9] = _child_env(_state, a[9])
                    else:
                        k["env"] = _child_env(_state, k.get("env"))
                cwd = k.get("cwd")
                items = args if isinstance(args, (list, tuple)) else str(args).split()
                for item in items:
                    if isinstance(item, (str, bytes, os.PathLike)):
                        s = os.fsdecode(item) if not isinstance(item, str) else item
                        if cwd is not None and not os.path.isabs(s) and not isinstance(item, bytes):
                            cand = os.path.join(os.fspath(cwd), s)
                            if _rel(_state, cand):
                                note(cand, "spawn")
                                continue
                        note(s, "spawn")
            return real_init(self, args, *a, **k)
        subprocess.Popen.__init__ = __init__
        st.wrappers["subprocess"] = (subprocess.Popen, "__init__", __init__)
    if "open" in hooks:
        real_open = st.originals["open"] = (builtins.open, io.open)

        def open_(file, mode="r", *a, **k):
            if _state is not None and _state.current is not None and not isinstance(file, int) and _read_mode(mode):
                note(file, "open")
            return real_open[0](file, mode, *a, **k)
        builtins.open = open_
        io.open = open_
        st.wrappers["open"] = (builtins, "open", open_)
        st.wrappers["io.open"] = (io, "open", open_)
        accessor = getattr(pathlib, "_NormalAccessor", None)
        if accessor is not None and "open" in vars(accessor):
            # Python 3.10 only: pathlib binds `io.open` into `_NormalAccessor` at import, so `Path.read_text`,
            # `read_bytes` and `Path.open` bypass the patched `io.open`. 3.11+ has no accessor and calls
            # `io.open` by name, so this branch never runs there and nothing is counted twice.
            st.originals["accessor_open"] = vars(accessor)["open"]
            accessor.open = staticmethod(open_)
            st.wrappers["pathlib.accessor.open"] = (accessor, "open", open_)
    return st


def uninstall():
    global _state
    st = _state
    if st is None:
        return
    if st.tracer is not None:
        st.tracer.stop()
    if "loader" in st.originals:
        importlib.util.spec_from_file_location = st.originals["loader"]
    if "subprocess" in st.originals:
        subprocess.Popen.__init__ = st.originals["subprocess"]
    if "open" in st.originals:
        builtins.open, io.open = st.originals["open"]
    if "accessor_open" in st.originals:
        pathlib._NormalAccessor.open = st.originals["accessor_open"]
    _state = None


def install_from_env(root, environ=None):
    environ = os.environ if environ is None else environ
    out = environ.get(ENV)
    if not out:
        return None
    if _state is not None and _state.out == out:
        # Idempotent (#2404): a test that executes tests/conftest.py a second time as a module (the doctor's
        # worker-figure test loads it to compare answers) lands here. A second `install` discarded every edge
        # the worker had recorded so far and wrapped `Popen.__init__` of the guard subclass that was patched in
        # at that moment, so the worker lost its earlier test files and, after the test, its subprocess hook.
        reassert()
        return _state
    prefixes = ()
    wanted = environ.get(FUNCS_ENV)
    if wanted:
        import _func_trace
        prefixes = _func_trace.parse_prefixes(wanted, DEFAULT_FUNC_PREFIXES)
    return install(root, out, func_prefixes=prefixes)


def part_path(out, worker=None):
    worker = worker or os.environ.get("PYTEST_XDIST_WORKER") or "main"
    return f"{out}.part.{worker}"


def flush():
    """Append what was noted since the last flush as one JSON line. A single ``os.write`` on an ``O_APPEND``
    descriptor: it bypasses the wrapped ``open``, cannot interleave with another process, and survives a
    ``os._exit`` right after. Returns the journal path, or None when nothing was pending."""
    st = _state
    funcs = st.tracer.drain() if st is not None and st.tracer is not None else {}
    imports = st.tracer.drain_import() if st is not None and st.tracer is not None else {}
    if st is None or not (st.dirty_edges or st.dirty_ran or funcs or imports or st.dirty_text_reads or st.dirty_spawned
                          or st.dirty_py_spawns):
        return None
    path = part_path(st.out)
    doc = {"version": 1, "files": {k: sorted(v) for k, v in sorted(st.dirty_edges.items())},
           "ran": sorted(st.dirty_ran)}
    if funcs:
        doc["funcs"] = funcs
    if imports:
        doc["import_time"] = imports
    if st.dirty_py_spawns:
        doc["py_spawns"] = st.dirty_py_spawns
    if st.dirty_text_reads:
        doc["text_reads"] = {k: sorted(v) for k, v in sorted(st.dirty_text_reads.items())}
    if st.dirty_spawned:
        doc["spawned"] = {k: sorted(v) for k, v in sorted(st.dirty_spawned.items())}
    line = json.dumps(doc, separators=(",", ":")) + "\n"
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        os.write(fd, line.encode("utf-8"))
    finally:
        os.close(fd)
    st.dirty_edges, st.dirty_ran = {}, set()
    st.dirty_text_reads, st.dirty_spawned, st.dirty_py_spawns = {}, {}, {}
    return path


def write_part(worker=None):
    """Session end: flush whatever is pending. Kept under its old name for the conftest hook."""
    return flush()
