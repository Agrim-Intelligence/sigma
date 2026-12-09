"""Which functions of selected repository files a process runs, per test file (#2433, rule d).

Used by ``tests/_dep_recorder.py`` (in the pytest process) and by ``tests/_funcs_boot/sitecustomize.py`` (in a Python
child a test spawns). Standard library only, and only on Python 3.12+: ``sys.monitoring`` is the mechanism, with the
``PY_START`` event, which fires when a code object starts running, so a function that is only DEFINED (its ``def`` line,
decorators, default values and docstring run at import, in the enclosing scope) is not recorded, and one that is
entered is. Entered, not line-level: a branch of the function that did not run still counts, which can only select more.

Cost: a code object that is not a selected file is disabled after its first start (``DISABLE``), so it costs one callback
per test file (``restart_events`` re-arms them at each file boundary, which is why a selected function also fires once per
test file and then disables itself). Measured numbers are in the pull request that introduced this module.
"""
import os
import sys

TOOL_NAME = "sigma-funcs"
TOOL_ID = 3            # 0 debugger, 1 coverage, 2 profiler, 5 optimizer are conventional; 3 and 4 are free
MODULE = "<module>"    # the code object of the file's own top level: its start says "this file was loaded"


def available():
    return sys.version_info >= (3, 12) and hasattr(sys, "monitoring")


def parse_prefixes(value, default):
    """`SIGMA_RECORD_FUNCS` value -> tuple of repository-relative prefixes. `1`/`true`/`yes`/`on` -> `default`."""
    value = (value or "").strip()
    if not value or value.lower() in ("0", "false", "no", "off"):
        return ()
    if value.lower() in ("1", "true", "yes", "on"):
        return tuple(default)
    return tuple(p.strip() for p in value.split(",") if p.strip())


class Tracer:
    def __init__(self, root, prefixes):
        self.root = os.path.realpath(root)
        self.prefix = self.root + os.sep
        self.prefixes = tuple(prefixes)
        self.current = None
        self.hits = {}        # test file -> {repo file -> set(qualname)}
        self.dirty = {}       # the same, since the last drain
        self._cache = {}      # code filename -> repo-relative path or False
        self.started = False
        self._armed_for = None

    def _rel(self, filename):
        rel = self._cache.get(filename)
        if rel is None:
            rel = False
            try:
                p = os.path.realpath(filename)
                if p.startswith(self.prefix):
                    r = p[len(self.prefix):].replace(os.sep, "/")
                    if r.endswith(".py") and r.startswith(self.prefixes):
                        rel = r
            except (OSError, ValueError, TypeError):
                pass
            self._cache[filename] = rel
        return rel

    def _on_start(self, code, offset):
        rel = self._rel(code.co_filename)
        if rel is not False and self.current is not None:
            names = self.hits.setdefault(self.current, {}).setdefault(rel, set())
            name = code.co_qualname
            if name not in names:
                names.add(name)
                self.dirty.setdefault(self.current, {}).setdefault(rel, set()).add(name)
        return sys.monitoring.DISABLE

    def start(self):
        if self.started or not available() or not self.prefixes:
            return self.started
        mon = sys.monitoring
        try:
            mon.use_tool_id(TOOL_ID, TOOL_NAME)
        except ValueError:
            return False     # another tool owns the id: record nothing rather than fight it
        mon.register_callback(TOOL_ID, mon.events.PY_START, self._on_start)
        mon.set_events(TOOL_ID, mon.events.PY_START)
        self.started = True
        return True

    def stop(self):
        if self.started:
            mon = sys.monitoring
            mon.set_events(TOOL_ID, 0)
            mon.register_callback(TOOL_ID, mon.events.PY_START, None)
            mon.free_tool_id(TOOL_ID)
            self.started = False

    def set_current(self, test):
        self.current = test
        if test is not None and test != self._armed_for:
            self._armed_for = test
            if self.started:
                sys.monitoring.restart_events()     # re-arm: a function disabled under the previous file fires again

    def drain(self):
        """-> {test: {file: [names]}} noted since the last drain (names sorted), and clear it."""
        out = {t: {f: sorted(n) for f, n in sorted(fs.items())} for t, fs in sorted(self.dirty.items())}
        self.dirty = {}
        return out
