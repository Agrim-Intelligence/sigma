"""Opt-in recorder of which repository files each test FILE really reaches (#2373, slice T2).

Active only when ``SIGMA_RECORD_TEST_DEPS=<output path>`` is set; ``install_from_env()`` returns None and
touches nothing otherwise. A static import graph cannot see these dependencies (scripts are loaded by path,
launched as subprocesses, and files are read), so three seams record them at run time:

* ``loader``     -- ``importlib.util.spec_from_file_location`` (every helper, ``_script_cache`` included,
                    calls it through the module attribute, so one wrapper covers them all);
* ``subprocess`` -- ``subprocess.Popen.__init__`` (``subprocess.run``, ``check_output`` and ``Popen`` all
                    pass through it, and the conftest ``gh`` guards subclass it, so they stay in line);
* ``open``       -- ``builtins.open`` and ``io.open`` (``Path.read_text``/``read_bytes``/``open`` go
                    through ``io.open``); only read modes are noted.

Paths outside the repository, temp paths, ``.git`` and bytecode are ignored. Each pytest process writes its own
part, ``<output>.part.<worker>``, at session end; ``tools/test_deps.py merge <output>`` combines the parts.
Attribution: the module being collected, then the test item's file while it runs.
"""
import builtins
import importlib.util
import io
import json
import os
import subprocess

ENV = "SIGMA_RECORD_TEST_DEPS"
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
        self.hooks = hooks
        self.originals = {}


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


def note(path):
    st = _state
    if st is None or st.current is None:
        return
    rel = _rel(st, path)
    if rel is not None and rel != st.current:
        st.edges.setdefault(st.current, set()).add(rel)


def set_current(path):
    """Name the test file the next reaches belong to (None between files)."""
    st = _state
    if st is None:
        return
    if path is None:
        st.current = None
        return
    try:
        p = os.path.realpath(os.fspath(path))
    except (TypeError, ValueError, OSError):
        st.current = None
        return
    st.current = p[len(st.prefix):].replace(os.sep, "/") if p.startswith(st.prefix) else None


def _read_mode(mode, kw_flags=None):
    return isinstance(mode, str) and not any(c in mode for c in "wax+")


def install(root, out, hooks=ALL_HOOKS):
    global _state
    uninstall()
    st = _state = _State(root, out, tuple(hooks))
    if "loader" in hooks:
        real = st.originals["loader"] = importlib.util.spec_from_file_location

        def spec_from_file_location(name, location=None, *a, **k):
            if location is not None:
                note(location)
            return real(name, location, *a, **k)
        importlib.util.spec_from_file_location = spec_from_file_location
    if "subprocess" in hooks:
        real_init = st.originals["subprocess"] = subprocess.Popen.__init__

        def __init__(self, args, *a, **k):
            if _state is not None and _state.current is not None:
                cwd = k.get("cwd")
                items = args if isinstance(args, (list, tuple)) else str(args).split()
                for item in items:
                    if isinstance(item, (str, bytes, os.PathLike)):
                        s = os.fsdecode(item) if not isinstance(item, str) else item
                        if cwd is not None and not os.path.isabs(s) and not isinstance(item, bytes):
                            cand = os.path.join(os.fspath(cwd), s)
                            if _rel(_state, cand):
                                note(cand)
                                continue
                        note(s)
            return real_init(self, args, *a, **k)
        subprocess.Popen.__init__ = __init__
    if "open" in hooks:
        real_open = st.originals["open"] = (builtins.open, io.open)

        def open_(file, mode="r", *a, **k):
            if _state is not None and _state.current is not None and not isinstance(file, int) and _read_mode(mode):
                note(file)
            return real_open[0](file, mode, *a, **k)
        builtins.open = open_
        io.open = open_
    return st


def uninstall():
    global _state
    st = _state
    if st is None:
        return
    if "loader" in st.originals:
        importlib.util.spec_from_file_location = st.originals["loader"]
    if "subprocess" in st.originals:
        subprocess.Popen.__init__ = st.originals["subprocess"]
    if "open" in st.originals:
        builtins.open, io.open = st.originals["open"]
    _state = None


def install_from_env(root, environ=None):
    environ = os.environ if environ is None else environ
    out = environ.get(ENV)
    return install(root, out) if out else None


def part_path(out, worker=None):
    worker = worker or os.environ.get("PYTEST_XDIST_WORKER") or "main"
    return f"{out}.part.{worker}"


def write_part(worker=None):
    st = _state
    if st is None:
        return None
    path = part_path(st.out, worker)
    data = {"version": 1, "files": {k: sorted(v) for k, v in sorted(st.edges.items())}}
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1)
    os.replace(tmp, path)
    return path
