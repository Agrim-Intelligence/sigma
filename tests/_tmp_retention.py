"""Temp-directory hygiene for the test suite (#2046, #1868). Imported by `tests/conftest.py`.

#2046: pytest keeps every test's numbered temp directory, and a test that plants a read-only directory
or a mode-000 file makes pytest's own `rmtree(ignore_errors=True)` give up silently, so 45 directories
once filled a disk. #1868: concurrent runs on one machine shared one `pytest-of-<user>` base and one
numbered-directory pruner. So: every run gets its OWN base under the machine's temp folder, a passed
test's directory is removed at its teardown after being made writable, and a clean run removes its base.
A failed test's directory is kept (that is its use); `SIGMA_TEST_KEEP_TMP=1` keeps everything.

Growth ceiling: a failing or interrupted run leaves its base behind. A stale base (older than
STALE_DAYS, ours by owner) is removed by the next run's start, so leftovers are bounded by a week of
failed runs, not unbounded.
"""
import os
import re
import shutil
import stat
import tempfile
import time

BASE_PREFIX = "sigma-pytest-"
STALE_DAYS = 7
KEEP_ENV = "SIGMA_TEST_KEEP_TMP"


def make_tree_writable(path):
    """chmod `path` and everything below it so it can be listed and removed. Never follows a symlink;
    best effort (an OSError on one entry does not stop the walk)."""
    try:
        mode = os.lstat(path).st_mode
    except OSError:
        return
    if stat.S_ISLNK(mode):
        return
    try:
        os.chmod(path, stat.S_IMODE(mode) | (0o700 if stat.S_ISDIR(mode) else 0o600))
    except OSError:
        pass
    if not stat.S_ISDIR(mode):
        return
    try:
        names = os.listdir(path)
    except OSError:
        return
    for name in names:
        make_tree_writable(os.path.join(path, name))


def force_rmtree(path):
    """Remove a tree whatever modes its entries carry. Best effort; returns True when it is gone."""
    make_tree_writable(path)
    shutil.rmtree(path, ignore_errors=True)
    return not os.path.lexists(path)


def remove_siblings(path):
    """Remove the entries beside `path` (in its parent) that are named after it: a test that keeps a
    victim or an out-of-tree directory as `<tmp_path.name>-outdir` leaves it in the shared base, and once
    `path` itself is removed pytest hands the same numbered name to the next test, whose
    `mkdir()` then raises FileExistsError (#2418). `path.name` must not be followed by a digit in the entry's name,
    so `x_1` never reaches `x_10`'s entries. Returns the names removed. Best effort."""
    path = os.fspath(path)
    parent, name = os.path.split(path)
    pattern = re.compile(re.escape(name) + r"(?!\d)")
    removed = []
    try:
        entries = os.listdir(parent)
    except OSError:
        return removed
    for entry in entries:
        full = os.path.join(parent, entry)
        if full == path or not pattern.search(entry):
            continue
        if os.path.isdir(full) and not os.path.islink(full):
            force_rmtree(full)
        else:
            try:
                os.unlink(full)
            except OSError:
                continue
        removed.append(entry)
    return removed


def new_run_base():
    """A fresh private directory for this run, in the machine's temp folder. Not shared with any
    other run, so no other run's pruning can reach it."""
    return tempfile.mkdtemp(prefix=BASE_PREFIX)


def prune_stale_bases(now=None, max_age_days=STALE_DAYS, root=None):
    """Remove run bases of ours older than `max_age_days` (by directory mtime). Returns the names removed."""
    root = root or tempfile.gettempdir()
    cutoff = (time.time() if now is None else now) - max_age_days * 86400
    removed = []
    try:
        names = os.listdir(root)
    except OSError:
        return removed
    uid = os.getuid() if hasattr(os, "getuid") else None
    for name in names:
        if not name.startswith(BASE_PREFIX):
            continue
        path = os.path.join(root, name)
        try:
            st = os.lstat(path)
        except OSError:
            continue
        if not stat.S_ISDIR(st.st_mode) or (uid is not None and st.st_uid != uid):
            continue
        if st.st_mtime < cutoff and force_rmtree(path):
            removed.append(name)
    return removed


def remove_empty_dirs(path):
    """Remove empty directories below and including `path` (xdist leaves an empty popen-gwN per worker)."""
    try:
        names = os.listdir(path)
    except OSError:
        return
    for name in names:
        child = os.path.join(path, name)
        if os.path.isdir(child) and not os.path.islink(child):
            remove_empty_dirs(child)
    try:
        os.rmdir(path)
    except OSError:
        pass
