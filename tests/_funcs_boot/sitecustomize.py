"""Function recording inside a Python child a recorded test spawns (#2433). Put on ``PYTHONPATH`` only by
``tests/_dep_recorder.py``, and only while ``SIGMA_RECORD_FUNCS`` recording is on; it reads three variables the recorder
sets for that child (``SIGMA_FUNCS_OUT``, ``SIGMA_FUNCS_TEST``, ``SIGMA_FUNCS_ROOT``/``_PREFIXES``) and appends one JSON
line, marked ``"origin": "child"``, to the shared journal at exit. A child that is killed, or runs ``-I``/``-S``, writes
nothing: ``tools/test_deps.py merge`` then keeps that test's edge to the file level (the lower bound fails closed).
It chains to any other ``sitecustomize`` the interpreter would have found.
"""
import atexit
import importlib.machinery
import importlib.util
import json
import os
import sys


def _chain():
    here = os.path.dirname(os.path.abspath(__file__))
    others = [p for p in sys.path if os.path.abspath(p or ".") != here]
    spec = importlib.machinery.PathFinder.find_spec("sitecustomize", others)
    if spec is not None and spec.loader is not None:
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)


def _start():
    out, test = os.environ.get("SIGMA_FUNCS_OUT"), os.environ.get("SIGMA_FUNCS_TEST")
    root, prefixes = os.environ.get("SIGMA_FUNCS_ROOT"), os.environ.get("SIGMA_FUNCS_PREFIXES")
    if not (out and test and root and prefixes):
        return
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    spec = importlib.util.spec_from_file_location("sigma_func_trace_child", os.path.join(here, "_func_trace.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    tracer = mod.Tracer(root, [p for p in prefixes.split("\n") if p])
    if not tracer.start():
        return
    tracer.current = test

    def _append(doc):
        line = json.dumps(dict(doc, version=1, files={}, ran=[], origin="child"), separators=(",", ":")) + "\n"
        try:
            fd = os.open(out, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
            try:
                os.write(fd, line.encode("utf-8"))
            finally:
                os.close(fd)
        except OSError:
            pass
    _append({"child_start": {test: 1}})        # a start with no matching `child_done` is a child that died: merge withholds

    def _write():
        tracer.stop()
        _append({"funcs": tracer.drain(), "child_done": {test: 1}})   # no import_time: a script runs its main at top level, in a process of its own, so it is attributed to its test
    atexit.register(_write)


try:
    _chain()
finally:
    try:
        _start()
    except Exception:       # noqa: BLE001 - recording must never break the child it observes
        pass
