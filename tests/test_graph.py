"""`graph.py build` and `graph.py status`: a local graph from git content, with no model (#2488).

Every test builds a throwaway git repository. Most run the real CLI as a child; the ones that inject a
memory reading or a seam call `build` in this process. On a host with no `fcntl` each test asserts the
refusal instead.
"""
import contextlib
import errno
import functools
import importlib.util
import json
import os
import pathlib
import signal
import sqlite3
import subprocess
import sys
import threading
import time
import types

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "skills" / "sigma-kg" / "scripts" / "graph.py"
SUPPORTED = importlib.util.find_spec("fcntl") is not None
EPOCH = "2026-01-02T03:04:05Z"


def _module():
    spec = importlib.util.spec_from_file_location("sigma_graph_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


G = _module() if SCRIPT.is_file() else None          # absent: every test fails, none errors at collection
S = G._load("graph_store", G.SCRIPTS) if G else None


def posix_only(test):
    """Off POSIX the command refuses; the test asserts that instead of running."""
    @functools.wraps(test)
    def wrapper(*args, **kwargs):
        if SUPPORTED:
            return test(*args, **kwargs)
        done = subprocess.run([sys.executable, str(SCRIPT), "build", str(ROOT)], capture_output=True, text=True)
        assert done.returncode == 2 and "fcntl" in done.stderr
    return wrapper


def git(root, *args, **env):
    return subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                          check=True, capture_output=True, text=True,
                          env={**os.environ, "GIT_COMMITTER_DATE": EPOCH, "GIT_AUTHOR_DATE": EPOCH, **env}).stdout


def write(root, files):
    for rel, text in files.items():
        path = pathlib.Path(root) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text if isinstance(text, bytes) else text.encode())


def commit(root, message="c"):
    git(root, "add", "-A")
    git(root, "commit", "-qm", message, "--allow-empty")


def repo(base, files, name="proj", ignore=".sdlc/state/\n", init=()):
    root = pathlib.Path(base) / name
    root.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", *init, str(root)], check=True, capture_output=True)
    write(root, {**files, **({".gitignore": ignore} if ignore is not None else {})})
    commit(root)
    return root


class Run:
    def __init__(self, code, out, err=""):
        self.code, self.out, self.err = code, out, err

    def line(self, key):
        found = [ln[len(key) + 2:] for ln in self.out.splitlines() if ln.startswith(key + ": ")]
        assert len(found) == 1, (key, self.out, self.err)
        return found[0]

    def parsed(self):
        parsed, cached = self.line("parsed").split("  cached: ")
        return int(parsed), int(cached)

    def counts(self, key):
        text = self.line(key)
        return {} if text == "none" else {k: int(v) for k, v in (part.split("=") for part in text.split())}


def cli(root, *args, env=None):
    done = subprocess.run([sys.executable, str(SCRIPT), *args], cwd=str(root), capture_output=True, text=True,
                          env={**os.environ, **(env or {})}, timeout=120)
    return Run(done.returncode, done.stdout, done.stderr)


def inproc(capsys, root, **kwargs):
    capsys.readouterr()
    code = G.build(str(root), **kwargs)
    return Run(code, capsys.readouterr().out)


def fragment(root, tmp_path, name="f.json"):
    out = tmp_path / name
    run = cli(root, "build", "--out", str(out))
    assert run.code == 0, run.out + run.err
    return run, json.loads(out.read_bytes())


def edges(frag, etype):
    return {(e["from"].split(":", 1)[1], e["to"].split(":", 1)[1]) for e in frag["edges"] if e["type"] == etype}


def store_dir(root):
    return pathlib.Path(root) / ".sdlc" / "state" / "graph"


def db(root):
    return store_dir(root) / "facts.sqlite"


def rows(root):
    with contextlib.closing(sqlite3.connect(db(root))) as con:
        return sorted(con.execute("SELECT hash, kind, payload_sha256 FROM facts").fetchall())


def sql(root, statement, *args):
    with contextlib.closing(sqlite3.connect(db(root))) as con:
        with con:
            return con.execute(statement, args).fetchall()


SIMPLE = {"a.py": "def one():\n    return 1\n", "b.py": "import a\n"}


# ------------------------------------------------------------------------------------------ AC-1

@posix_only
def test_build_makes_no_network_call(tmp_path):
    root = repo(tmp_path, SIMPLE)
    guard = tmp_path / "guard"
    write(guard, {"sitecustomize.py": (
        "import os, socket\n"
        "def _deny(*a, **k):\n"
        "    open(os.environ['GUARD_MARK'], 'a').write('attempt\\n')\n"
        "    raise OSError('network blocked')\n"
        "socket.socket = socket.create_connection = socket.getaddrinfo = _deny\n"
        "open(os.environ['GUARD_LOADED'], 'w').write('yes')\n")})
    env = {"PYTHONPATH": str(guard), "GUARD_MARK": str(tmp_path / "mark"), "GUARD_LOADED": str(tmp_path / "loaded"),
           "GIT_ALLOW_PROTOCOL": "none-such"}
    run = cli(root, "build", env=env)
    assert (tmp_path / "loaded").exists(), "the socket guard did not load"
    assert not (tmp_path / "mark").exists(), (tmp_path / "mark").read_text()
    assert run.code == 0, run.out + run.err


@posix_only
def test_planted_fsmonitor_is_not_run(tmp_path):
    root = repo(tmp_path, SIMPLE)
    mark = tmp_path / "ran"
    write(tmp_path, {"hook.sh": "#!/bin/sh\ntouch '%s'\n" % mark})
    (tmp_path / "hook.sh").chmod(0o755)
    git(root, "config", "core.fsmonitor", str(tmp_path / "hook.sh"))
    git(root, "--no-optional-locks", "ls-files", "-o", "--exclude-standard")
    assert mark.exists(), "the fixture's fsmonitor program never runs, so this test proves nothing"
    mark.unlink()
    assert cli(root, "build").code == 0
    assert cli(root, "status").code == 0
    assert not mark.exists()


@posix_only
def test_git_helper_pins_environment_and_argv(tmp_path, capsys, monkeypatch):
    root = repo(tmp_path, SIMPLE)
    other = repo(tmp_path, {"z.py": ""}, name="other")
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"):
        monkeypatch.setenv(name, str(other / ".git"))
    monkeypatch.delenv("GIT_NO_LAZY_FETCH", raising=False)
    calls = []

    def runner(argv, **kwargs):
        calls.append((argv, kwargs["env"]))
        return subprocess.run(argv, **kwargs)

    run = inproc(capsys, root, runner=runner)
    assert run.code == 0, run.out
    location = G._load("bounded_run").LOCATION_VARS
    for argv, env in calls:
        assert argv[:4] == ["git", "--no-optional-locks", "-c", "core.fsmonitor=false"], argv
        assert argv[4] == "-C"
        assert env["GIT_NO_LAZY_FETCH"] == "1", argv
        assert not location & set(env), argv
    assert {argv[6] for argv, _env in calls} == {"rev-parse", "ls-files", "cat-file", "check-ignore", "log"}
    assert [argv[7:] for argv, _env in calls if argv[6] == "cat-file"] == [["commit", "HEAD"]]
    assert os.environ["GIT_DIR"], "the process environment must be restored after project_root"

    # Smoke only: `build` reads no file blob, so a partial clone with one missing cannot make it fetch.
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"):
        monkeypatch.delenv(name)
    oid = git(root, "rev-parse", "HEAD:a.py").strip()
    for key, value in (("core.repositoryformatversion", "1"), ("extensions.partialClone", "origin"),
                       ("remote.origin.promisor", "true"), ("remote.origin.url", str(tmp_path / "nowhere"))):
        git(root, "config", key, value)
    (root / ".git" / "objects" / oid[:2] / oid[2:]).unlink()
    assert cli(root, "build").code == 0


@posix_only
def test_git_location_variables_are_ignored(tmp_path):
    root = repo(tmp_path, SIMPLE)
    other = repo(tmp_path, {"z.py": "def z():\n    pass\n"}, name="other")
    out = tmp_path / "f.json"
    run = cli(root, "build", "--out", str(out), env={
        "GIT_DIR": str(other / ".git"), "GIT_WORK_TREE": str(other), "GIT_INDEX_FILE": str(other / ".git" / "index")})
    assert run.code == 0, run.out + run.err
    frag = json.loads(out.read_bytes())
    assert frag["repo"] == "proj"
    assert "File:proj/a.py" in [n["id"] for n in frag["nodes"]]
    assert run.line("store") == str(db(root))
    assert not (other / ".sdlc").exists()


# ------------------------------------------------------------------------------------------ AC-2

@posix_only
def test_hostile_files_are_counted_not_fatal(tmp_path):
    long = "n" * 200
    files = {
        "good.py": "def ok():\n    pass\n",
        "broken.py": "def (:\n",
        "nul.py": b"x = 1\0\n",
        "deep.py": "x = " + "-" * 200000 + "1\n",
        "long.py": "class %s:\n    class %s:\n        class %s:\n            pass\n" % (long, long, long),
        "a\tb.py": "", "xx::y.py": "", "\\lead.py": "", "C:drive.py": "",
        "%s/%s/%s.py" % (long, long, "n" * 150): "",
        "gone.py": "", "pipe.py": "", "dir/inner.py": "",
    }
    root = repo(tmp_path, files)
    outside = tmp_path / "outside"
    write(outside, {"inner.py": "def secret():\n    pass\n"})
    (root / "link.py").symlink_to(outside / "inner.py")
    not_utf8 = 1                                # APFS rejects the name; `bad_path` is asserted below anyway
    try:
        with open(os.path.join(os.fsencode(str(root)), b"\xff.py"), "wb"):
            pass
    except OSError as exc:
        if exc.errno != errno.EILSEQ:
            raise
        not_utf8 = 0
    git(root, "add", "link.py", ".")
    git(root, "update-index", "--add", "--cacheinfo", "160000,%s,sub" % git(root, "rev-parse", "HEAD").strip())
    git(root, "commit", "-qm", "hostile")
    (root / "gone.py").unlink()
    (root / "pipe.py").unlink()
    (root / "pipe.py").mkdir()                 # not a regular file any more
    (root / "dir" / "inner.py").unlink()
    (root / "dir").rmdir()
    (root / "dir").symlink_to(outside)

    run, frag = fragment(root, tmp_path)
    assert run.counts("skipped") == {"symlink": 1, "submodule": 1, "bad_path": 5 + not_utf8, "missing": 1, "not_regular": 1,
                                     "outside_root": 1, "long_qualname": 1}
    assert run.line("does not parse") == "broken.py, deep.py, nul.py"
    names = [n["name"] for n in frag["nodes"]]
    assert "ok" in names and "secret" not in names
    assert {"broken.py", "deep.py", "nul.py"} <= set(names)

    facts = G._facts_of("py", ('def f(a, *b, c=1, **d):\n    """%s\n    more"""\n    print(1)\n    g()\n    h("x")\n'
                               % ("w" * 300)).encode())
    assert facts["defs"][0]["args"] == ["a", "b", "c", "d"] and facts["defs"][0]["doc"] == "w" * 200
    assert facts["calls"] == [{"name": "h", "arg": "x", "line": 6}]

    # Each clause on its own, including the two git's index will not accept.
    for raw in (b"\xff", b"a\nb", b"a\x7f", b"/abs", b"\\lead", b"C:x", b"ab::c", b"a/../b", b"a\\..\\b",
                b"n" * 500):
        assert G.bad_path(raw, "proj") is None, raw
    assert G.bad_path(b"n" * 495, "proj") is not None
    assert G.bad_path(b"a..b/c", "proj") == "a..b/c"


@posix_only
def test_invalid_fragment_is_refused(tmp_path, capsys, monkeypatch):
    root = repo(tmp_path, SIMPLE)
    real = G.Graph.fragment

    def broken(self):
        frag = real(self)
        frag["edges"].append({"type": "imports", "from": "File:proj/a.py", "to": "File:proj/b.py", "evidence": []})
        return frag

    monkeypatch.setattr(G.Graph, "fragment", broken)
    out = tmp_path / "f.json"
    run = inproc(capsys, root, out=str(out))
    assert run.code == 1 and "no evidence" in run.out, run.out
    assert not out.exists()


@posix_only
def test_two_builds_are_byte_identical(tmp_path):
    files = {"m%02d.py" % i: "import m%02d\ndef f%d():\n    pass\n" % ((i + 1) % 20, i) for i in range(20)}
    files[".sdlc/plans/7.md"] = "## Files\n- `m01.py`, `m02.py`\n"
    files["m00.py"] += "def zz():\n    pass\ndef aa():\n    pass\n"
    root = repo(tmp_path, files)
    outs = []
    for n, seed in enumerate(("1", "2", "3")):
        out = tmp_path / ("%d.json" % n)
        run = cli(root, "build", "--out", str(out), env={"PYTHONHASHSEED": seed})
        assert run.code == 0, run.out + run.err
        outs.append(out.read_bytes())
        if n == 1:
            for path in store_dir(root).iterdir():
                path.unlink()
    assert outs[0] == outs[1] == outs[2]
    frag = json.loads(outs[0])
    assert {e["extracted_at"] for edge in frag["edges"] for e in edge["evidence"]} == {EPOCH}
    assert [n["id"] for n in frag["nodes"]] == sorted(n["id"] for n in frag["nodes"])
    keys = [(e["type"], e["from"], e["to"]) for e in frag["edges"]]
    assert keys == sorted(keys)
    blob = git(root, "rev-parse", "HEAD:m00.py").strip()
    assert blob in {e["blob"] for edge in frag["edges"] for e in edge["evidence"]}

    sha256 = repo(tmp_path, SIMPLE, name="s256", init=("--object-format=sha256",))
    _run, frag = fragment(sha256, tmp_path, "s.json")
    assert git(sha256, "rev-parse", "HEAD:b.py").strip() in {e["blob"] for x in frag["edges"] for e in x["evidence"]}


@posix_only
def test_only_the_changed_file_is_parsed(tmp_path, capsys, monkeypatch):
    root = repo(tmp_path, {**SIMPLE, "bad.py": "def (:\n", ".sdlc/plans/7.md": "## Files\n- `a.py`\n"})
    assert inproc(capsys, root).parsed() == (4, 0)
    second = inproc(capsys, root)
    assert second.parsed() == (0, 4) and second.line("does not parse") == "bad.py"
    write(root, {"a.py": "def two():\n    pass\n"})
    assert inproc(capsys, root).parsed() == (1, 3)
    git(root, "mv", "b.py", "c.py")
    commit(root)
    out = tmp_path / "f.json"
    assert inproc(capsys, root, out=str(out)).parsed() == (0, 4)
    frag = json.loads(out.read_bytes())
    assert ("proj/c.py", "proj/a.py") in edges(frag, "imports")
    assert not any("b.py" in n["id"] for n in frag["nodes"])
    # A changed parser, or another Python, must not be served old facts.
    real = G._fingerprint()
    monkeypatch.setattr(G, "_fingerprint", lambda: "another parser")
    assert inproc(capsys, root).parsed() == (4, 0)
    monkeypatch.setattr(G, "_fingerprint", lambda: real)
    assert inproc(capsys, root).parsed() == (0, 4)
    monkeypatch.setattr(sys, "version_info", (3, 99, 0, "final", 0))
    assert inproc(capsys, root).parsed() == (4, 0)
    monkeypatch.undo()
    # Running out of memory on a file says something about the machine, so it is never cached.
    write(root, {"a.py": "def three():\n    pass\n"})

    def exhausted(data):
        raise MemoryError

    monkeypatch.setattr(G, "_python_facts", exhausted)
    run = inproc(capsys, root)
    assert run.code == 0 and run.line("does not parse") == "a.py, bad.py", run.out
    monkeypatch.undo()
    assert inproc(capsys, root).parsed() == (1, 3)


# ------------------------------------------------------------------------------------------ AC-3

@posix_only
def test_four_concurrent_builds_finish(tmp_path):
    """A smoke test of the whole, not the control for the locks: with a lock or the busy timeout removed it
    goes red in some runs and not in others. `test_uninitialised_store_is_created_not_rebuilt`, `test_rebuild_waits_for_other_users` and
    `test_writer_waits_for_a_held_lock` hold each lock at its seam."""
    root = repo(tmp_path, {"m%03d.py" % i: "def f%d():\n    return %d\n" % (i, i) for i in range(300)})
    builds = [subprocess.Popen([sys.executable, str(SCRIPT), "build"], cwd=str(root), stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, text=True) for _ in range(4)]
    for child in builds:
        out, err = child.communicate(timeout=120)
        run = Run(child.returncode, out, err)
        assert run.code == 0, out + err
        assert run.line("store") == str(db(root)), "fell back to memory or rebuilt"
    assert sql(root, "PRAGMA integrity_check") == [("ok",)]
    assert len(rows(root)) == 300


@posix_only
def test_writer_waits_for_a_held_lock(tmp_path, capsys, monkeypatch):
    root = repo(tmp_path, SIMPLE)
    assert inproc(capsys, root).code == 0
    holder = sqlite3.connect(db(root), check_same_thread=False, isolation_level=None)
    holder.execute("BEGIN IMMEDIATE")
    release = threading.Timer(1.0, lambda: holder.execute("COMMIT"))
    release.start()
    started = time.monotonic()
    run = inproc(capsys, root)
    release.join()
    assert time.monotonic() - started >= 0.9
    assert run.line("store") == str(db(root))
    # The control: without the wait the same lock sends the build to memory.
    holder.execute("BEGIN IMMEDIATE")
    monkeypatch.setattr(S, "BUSY_SECONDS", 0.1)
    assert "memory only" in inproc(capsys, root).line("store")
    holder.close()


@posix_only
def test_uninitialised_store_is_created_not_rebuilt(tmp_path, capsys, monkeypatch):
    root = repo(tmp_path, SIMPLE)
    store_dir(root).mkdir(parents=True)
    db(root).write_bytes(b"")
    inode = db(root).stat().st_ino
    run = inproc(capsys, root)
    assert run.line("store") == str(db(root)) and db(root).stat().st_ino == inode
    assert len(rows(root)) == 2

    db(root).unlink()
    wal, shm = store_dir(root) / "facts.sqlite-wal", store_dir(root) / "facts.sqlite-shm"
    wal.write_bytes(b"left over" * 100)
    shm.write_bytes(b"left over" * 100)
    seen, real = [], sqlite3.connect

    def connect(*args, **kwargs):
        seen.append((wal.exists(), shm.exists()))
        return real(*args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", connect)
    run = inproc(capsys, root)
    assert run.line("store") == str(db(root))
    assert seen[0] == (False, False), "a leftover log met the new database"
    monkeypatch.undo()

    # Creation is exclusive: while another user holds the lock, nothing is created.
    import fcntl
    db(root).unlink()
    holder = os.open(store_dir(root) / "build.lock", os.O_RDWR)
    fcntl.flock(holder, fcntl.LOCK_SH)
    monkeypatch.setattr(S, "BUSY_SECONDS", 0.2)
    assert "memory only" in inproc(capsys, root).line("store") and not db(root).exists()
    os.close(holder)
    monkeypatch.undo()

    # The switch to WAL can report "locked" at once; it is retried.
    left = [1]

    class Once(sqlite3.Connection):
        def execute(self, statement, *args):
            if "journal_mode" in statement and left:
                left.pop()
                raise sqlite3.OperationalError("database is locked")
            return super().execute(statement, *args)

    monkeypatch.setattr(sqlite3, "connect", lambda *a, **k: real(*a, factory=Once, **k))
    assert inproc(capsys, root).line("store") == str(db(root)) and not left


# ------------------------------------------------------------------------------------------ AC-4

def _raising(monkeypatch, error, when):
    """Make every sqlite statement that `when` picks raise `error`."""
    real = sqlite3.connect

    class Failing(sqlite3.Connection):
        def execute(self, statement, *args):
            if when in statement:
                raise error
            return super().execute(statement, *args)

        def executemany(self, statement, *args):
            if when in statement:
                raise error
            return super().executemany(statement, *args)

    monkeypatch.setattr(sqlite3, "connect", lambda *a, **k: real(*a, factory=Failing, **k))


@posix_only
def test_locked_or_read_only_store_is_kept(tmp_path, capsys, monkeypatch):
    root = repo(tmp_path, SIMPLE)
    assert inproc(capsys, root).code == 0
    before, inode = rows(root), db(root).stat().st_ino

    def kept(run):
        assert run.code == 0 and "memory only" in run.line("store"), run.out
        assert "has been rebuilt" not in run.out
        monkeypatch.undo()
        assert db(root).stat().st_ino == inode and rows(root) == before

    holder = sqlite3.connect(db(root), isolation_level=None)
    holder.execute("PRAGMA locking_mode=EXCLUSIVE")
    holder.execute("BEGIN EXCLUSIVE")
    holder.execute("COMMIT")
    monkeypatch.setattr(S, "BUSY_SECONDS", 0.2)
    run = inproc(capsys, root)
    holder.close()
    kept(run)
    for error in (sqlite3.OperationalError("attempt to write a readonly database"),
                  sqlite3.OperationalError("database or disk is full"),
                  sqlite3.OperationalError("disk I/O error"),
                  sqlite3.IntegrityError("constraint failed"),
                  sqlite3.ProgrammingError("closed")):
        _raising(monkeypatch, error, "integrity_check")
        kept(inproc(capsys, root))


@posix_only
def test_rebuild_waits_for_other_users(tmp_path, capsys, monkeypatch):
    import fcntl
    root = repo(tmp_path, SIMPLE)
    assert inproc(capsys, root).code == 0
    healthy = db(root).read_bytes()
    garbage = b"not a database " * 300
    db(root).write_bytes(garbage)
    holder = os.open(store_dir(root) / "build.lock", os.O_RDWR)
    fcntl.flock(holder, fcntl.LOCK_SH)
    monkeypatch.setattr(S, "BUSY_SECONDS", 0.3)
    run = inproc(capsys, root)
    assert "another build holds" in run.line("store"), run.out
    assert db(root).read_bytes() == garbage, "deleted under another user's lock"

    monkeypatch.setattr(S, "BUSY_SECONDS", 20)
    release = threading.Timer(0.7, lambda: fcntl.flock(holder, fcntl.LOCK_UN))
    release.start()
    started = time.monotonic()
    run = inproc(capsys, root)
    release.join()
    os.close(holder)
    assert time.monotonic() - started >= 0.6 and "has been rebuilt" in run.line("store")

    # Another builder repairs the store between our two locks: it must be looked at again, not deleted.
    db(root).write_bytes(garbage)
    real = S._flock

    def flock(fd, how):
        real(fd, how)
        if how == fcntl.LOCK_EX:
            db(root).write_bytes(healthy)

    monkeypatch.setattr(S, "_flock", flock)
    run = inproc(capsys, root)
    assert run.line("store") == str(db(root)) and run.parsed() == (0, 2), run.out


@posix_only
@pytest.mark.parametrize("verb, fragment_of_sql", [
    ("build", "WHERE key='seq'"),                   # while the store is being opened
    ("build", "SELECT payload, payload_sha256"),    # part way through a build
    ("status", "SELECT count(*) FROM facts WHERE"),  # while status looks rows up
])
def test_an_undecodable_sqlite_error_never_escapes(tmp_path, capsys, monkeypatch, verb, fragment_of_sql):
    root = repo(tmp_path, SIMPLE)
    assert inproc(capsys, root).code == 0
    real, raised = sqlite3.connect, []

    class Failing(sqlite3.Connection):
        def execute(self, statement, *args):
            if fragment_of_sql in statement:
                raised.append(statement)
                raise UnicodeDecodeError("utf-8", b"\xfa", 0, 1, "invalid start byte")
            return super().execute(statement, *args)

    monkeypatch.setattr(sqlite3, "connect", lambda *a, **k: real(*a, factory=Failing, **k))
    capsys.readouterr()
    assert getattr(G, verb)(str(root)) == 0 and raised
    if verb == "build":
        assert "memory only" in capsys.readouterr().out


@posix_only
def test_damaged_store_is_rebuilt(tmp_path, capsys, monkeypatch):
    root = repo(tmp_path, SIMPLE)
    assert inproc(capsys, root).code == 0

    def patch(offset, value):
        data = bytearray(db(root).read_bytes())
        data[offset:offset + len(value)] = value
        db(root).write_bytes(bytes(data))

    damage = {
        "not a database": lambda: db(root).write_bytes(b"garbage " * 500),
        "free page count": lambda: patch(36, b"\0\0\0\5"),          # the header claims five free pages
        "unsupported file format": lambda: patch(44, b"\0\0\0\x63"),
        "version": lambda: sql(root, "PRAGMA user_version=7"),
        "columns": lambda: sql(root, "ALTER TABLE facts ADD COLUMN extra"),
        "table": lambda: sql(root, "DROP TABLE meta"),
    }
    def undecodable_error():
        # The schema names a table with a byte that is not UTF-8 and its SQL no longer parses, so
        # sqlite's own error message cannot be decoded: sqlite3 raises UnicodeDecodeError, not DatabaseError.
        data = db(root).read_bytes()
        patch(data.index(b"tablemetameta") + 5, b"\xfa")
        patch(data.index(b"CREATE TABLE meta"), b"X")

    undecodable_error()
    status = cli(root, "status")
    assert status.code == 0 and "damaged" in status.line("state"), status.out
    assert inproc(capsys, root).code == 0
    damage["undecodable error message"] = undecodable_error

    def stale_index():
        # One key in the primary-key index no longer matches its row: quick_check does not look.
        name = "sqlite_autoindex_facts_1"
        page = sql(root, "SELECT rootpage FROM sqlite_master WHERE name='%s'" % name)[0][0]
        size = sql(root, "PRAGMA page_size")[0][0]
        key = sql(root, "SELECT min(hash) FROM facts")[0][0].encode()
        patch(db(root).read_bytes().index(key, (page - 1) * size), b"z")

    damage["stale index"] = stale_index
    # A write version this SQLite does not know: it opens the file read-only, which is not a lock or a permission.
    damage["write version"] = lambda: patch(18, b"\3")

    for name, break_it in damage.items():
        break_it()
        run = inproc(capsys, root)
        assert run.code == 0 and "has been rebuilt" in run.line("store"), (name, run.out)
        assert inproc(capsys, root).parsed() == (0, 2), name

    for message in ("unsupported file format", "Could not decode to UTF-8 column 'name'"):
        real = sqlite3.connect
        state = {"left": 2}                     # the two looks at the store before it is replaced

        class Failing(sqlite3.Connection):
            def execute(self, statement, *args):
                if "integrity_check" in statement and state["left"]:
                    state["left"] -= 1
                    raise sqlite3.OperationalError(message)
                return super().execute(statement, *args)

        monkeypatch.setattr(sqlite3, "connect", lambda *a, **k: real(*a, factory=Failing, **k))
        run = inproc(capsys, root)
        monkeypatch.undo()
        assert "has been rebuilt" in run.line("store"), (message, run.out)

    # A bad row is a miss, not damage: a corrupt byte in a TEXT column, a bad checksum, a bad shape.
    inode = db(root).stat().st_ino
    digest = sql(root, "SELECT payload_sha256 FROM facts LIMIT 1")[0][0].encode()
    patch(db(root).read_bytes().index(digest), b"\xff")
    run = inproc(capsys, root)
    assert run.line("store") == str(db(root)) and run.parsed() == (1, 1), run.out
    sql(root, "UPDATE facts SET payload=? WHERE rowid=(SELECT min(rowid) FROM facts)", b'{"defs":[]}')
    assert inproc(capsys, root).parsed() == (1, 1)
    sql(root, "UPDATE facts SET payload='text, not bytes' WHERE rowid=(SELECT min(rowid) FROM facts)")
    assert inproc(capsys, root).parsed() == (1, 1)
    for payload in (b"[1]", b'{"defs":1,"imports":[],"calls":[]}', b"not json"):
        sql(root, "UPDATE facts SET payload=?, payload_sha256=?", payload, G.hashlib.sha256(payload).hexdigest())
        run = inproc(capsys, root)
        assert run.code == 0 and run.parsed() == (2, 0), (payload, run.out)
    assert db(root).stat().st_ino == inode


KILLED = """
import importlib.util, os, signal, sys
spec = importlib.util.spec_from_file_location("g", sys.argv[1])
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)
g._load("graph_store", g.SCRIPTS).BATCH_ROWS = 1
real, seen = g._facts_of, []
def parse(kind, data):
    seen.append(1)
    if len(seen) == 3:
        if sys.argv[3] == "mid-write":
            import sqlite3
            con = sqlite3.connect(os.path.join(sys.argv[2], ".sdlc/state/graph/facts.sqlite"))
            con.execute("BEGIN IMMEDIATE")
            con.execute("DELETE FROM facts")
        os.kill(os.getpid(), signal.SIGKILL)
    return real(kind, data)
g._facts_of = parse
g.build(sys.argv[2])
"""


def _kill_builder(root, how="mid-parse"):
    done = subprocess.run([sys.executable, "-c", KILLED, str(SCRIPT), str(root), how], capture_output=True)
    assert done.returncode == -signal.SIGKILL, done.stderr


@posix_only
def test_killed_builder_leaves_a_usable_store(tmp_path):
    for how in ("mid-parse", "mid-write"):
        root = repo(tmp_path, {"m%d.py" % i: "x = %d\n" % i for i in range(5)}, name=how)
        _kill_builder(root, how)
        assert (store_dir(root) / "facts.sqlite-wal").stat().st_size > 0
        run = cli(root, "build")
        assert run.code == 0, run.out + run.err
        assert run.line("store") == str(db(root)) and run.parsed() == (3, 2), run.out
        assert sql(root, "PRAGMA integrity_check") == [("ok",)]


@posix_only
def test_unwritable_store_falls_back_to_memory(tmp_path, capsys, monkeypatch):
    root = repo(tmp_path, SIMPLE)
    write(root, {".sdlc/state/graph": "a file where the folder should be"})
    out = tmp_path / "f.json"
    run = cli(root, "build", "--out", str(out))
    assert run.code == 0 and "memory only" in run.line("store"), run.out + run.err
    assert run.parsed() == (2, 0)
    expected = out.read_bytes()
    (root / ".sdlc" / "state" / "graph").unlink()
    # A store that fails part way through: the build still finishes, from memory.
    _raising(monkeypatch, sqlite3.OperationalError("database or disk is full"), "INSERT OR REPLACE INTO facts")
    run = inproc(capsys, root, out=str(out))
    assert run.code == 0 and "the store failed" in run.line("store"), run.out
    assert run.parsed() == (2, 0) and out.read_bytes() == expected


@posix_only
def test_store_that_is_not_ignored_is_not_written(tmp_path, capsys):
    root = repo(tmp_path, SIMPLE, ignore=None)
    run = cli(root, "build")
    assert run.code == 0 and "not ignored" in run.line("store"), run.out + run.err
    assert not (root / ".sdlc").exists()
    lines = [".sdlc/state/graph/" + name for name in ("facts.sqlite", "facts.sqlite-wal", "facts.sqlite-shm",
                                                      "build.lock")]
    for n, left_out in enumerate(lines):
        part = repo(tmp_path, SIMPLE, name="p%d" % n, ignore="".join(x + "\n" for x in lines if x != left_out))
        assert "not ignored" in cli(part, "build").line("store"), left_out
        assert not (part / ".sdlc").exists()
    whole = repo(tmp_path, SIMPLE, name="whole", ignore="".join(x + "\n" for x in lines))
    assert cli(whole, "build").line("store") == str(db(whole))

    # git itself refuses a path beyond a symlink, so fake its answer to reach the second check.
    linked = repo(tmp_path, SIMPLE, name="linked")
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    (linked / ".sdlc").mkdir()
    (linked / ".sdlc" / "state").symlink_to(outside)

    def runner(argv, **kwargs):
        if "check-ignore" in argv:
            names = argv[argv.index("check-ignore") + 1:]
            return types.SimpleNamespace(returncode=0, stdout="".join(x + "\n" for x in names).encode())
        return subprocess.run(argv, **kwargs)

    run = inproc(capsys, linked, runner=runner)
    assert "leads outside" in run.line("store"), run.out
    assert not list(outside.iterdir())


@posix_only
def test_old_rows_are_pruned(tmp_path, capsys):
    root = repo(tmp_path, {"a.py": "v = 0\n", "b.py": "stable = 1\n"})
    for version in range(12):
        write(root, {"a.py": "v = %d\n" % version})
        run = inproc(capsys, root)
        assert run.code == 0 and run.parsed() == ((2, 0) if version == 0 else (1, 1)), (version, run.out)
        assert len(rows(root)) <= 8
    assert len(rows(root)) == 8
    assert inproc(capsys, root).parsed() == (0, 2)
    write(root, {"a.py": "v = 10\n"})
    assert inproc(capsys, root).parsed() == (0, 2), "a recent row was dropped"
    write(root, {"a.py": "v = 0\n"})
    assert inproc(capsys, root).parsed() == (1, 1), "the oldest row was kept"
    # A partial build prunes nothing (it saw only part of the view) and keeps what it parsed.
    before = rows(root)
    write(root, {"a.py": "v = 'new'\n", "b.py": "v = 'newer'\n"})
    calls = []

    def peak():
        calls.append(1)
        return 0 if len(calls) <= 3 else 1 << 50       # `.gitignore`, then `a.py`, then stop

    assert inproc(capsys, root, peak=peak).code == 3
    assert len(rows(root)) == len(before) + 1 and set(before) <= set(rows(root))


def _snapshot(root):
    if not store_dir(root).exists():
        return None
    return {p.name: (p.read_bytes() if not p.name.endswith("-shm") else b"") for p in store_dir(root).iterdir()}


@posix_only
def test_status_writes_nothing(tmp_path):
    import fcntl
    root = repo(tmp_path, {"m%d.py" % i: "x = %d\n" % i for i in range(5)})

    def status(state):
        before = _snapshot(root)
        run = cli(root, "status")
        assert run.code == 0, run.out + run.err
        assert run.line("state").startswith(state), run.out
        assert _snapshot(root) == before
        return run

    status("absent")
    assert not (root / ".sdlc").exists()
    assert cli(root, "build").code == 0
    idle = status("ok")
    assert idle.line("rows").startswith("5  size: ") and idle.line("cached for this view") == "5 of 5"
    write(root, {"m0.py": "x = 'new'\n"})
    assert status("ok").line("cached for this view") == "4 of 5"

    holder = os.open(store_dir(root) / "build.lock", os.O_RDWR)
    fcntl.flock(holder, fcntl.LOCK_EX)
    status("locked")
    fcntl.flock(holder, fcntl.LOCK_SH)
    status("locked")                        # a builder that has not opened the database yet
    with contextlib.closing(sqlite3.connect(db(root))) as builder:
        builder.execute("SELECT count(*) FROM facts").fetchall()
        assert status("ok").line("rows").startswith("5 ")
    os.close(holder)

    for path in store_dir(root).iterdir():
        path.unlink()
    _kill_builder(root)
    killed = status("ok")
    assert "lower bounds" in killed.line("state")

    for path in store_dir(root).iterdir():
        path.unlink()
    db(root).write_bytes(b"")
    status("uninitialised")
    db(root).write_bytes(b"garbage " * 500)
    status("damaged")

    bare = repo(tmp_path, SIMPLE, name="bare", ignore=None)
    assert cli(bare, "status").line("state").startswith("not ignored")
    assert not (bare / ".sdlc").exists()


# ------------------------------------------------------------------------------------------ AC-5

@posix_only
def test_two_worktrees_see_only_their_own_code(tmp_path):
    root = repo(tmp_path, {"a.py": "def on_main():\n    pass\n", "same.py": "x = 1\n"})
    other = tmp_path / "wt"
    git(root, "worktree", "add", "-q", "-b", "side", str(other))
    # The worktree's own ignore file says nothing: the store is judged in the main checkout.
    write(other, {"a.py": "def on_side():\n    pass\n", "only.py": "", ".gitignore": "\n"})
    commit(other)

    def names(where, out):
        run, frag = fragment(where, tmp_path, out)
        return run, {n["name"] for n in frag["nodes"]}, frag["repo"]

    _run, main_names, main_repo = names(root, "1.json")
    run, side_names, side_repo = names(other, "2.json")
    assert main_repo == side_repo == "proj"
    assert run.line("store") == str(db(root)) and run.parsed()[1] == 1, run.out
    assert "on_main" in main_names and not {"on_side", "only.py"} & main_names
    assert "on_side" in side_names and "on_main" not in side_names
    write(other, {"a.py": "def dirty_edit():\n    pass\n"})
    assert "dirty_edit" in names(other, "3.json")[1]
    assert "dirty_edit" not in names(root, "4.json")[1]
    assert not (other / ".sdlc" / "state").exists()


# ------------------------------------------------------------------------------------------ AC-6

@posix_only
def test_unresolved_and_unparsed_are_counted(tmp_path):
    files = {
        "pkg/__init__.py": "CONSTANT = 1\n",
        "pkg/x.py": "def f():\n    pass\n",
        "pkg/y/__init__.py": "",
        "pkg/a.py": ("from . import x\n"                # sibling module
                     "from . import y\n"                # sibling package
                     "from . import CONSTANT\n"         # the package itself
                     "from .x import f\n"
                     "from .nope import z\n"            # missing
                     "from ... import q\n"              # above the root: missing
                     "import os, requests\n"            # two external
                     "import pkg.missing\n"             # missing: the top name is local
                     "import dup\n"                     # ambiguous
                     "import deep.mod\n"                # unique suffix
                     "import top\n"                     # a package at the root
                     "import json\n"),                  # stdlib beats a same-named file elsewhere
        "s/helper.py": "", "helper.py": "", "s/use.py": "import helper\n",
        "t/use.py": "import helper\nfrom pkg import x\nfrom pkg import CONSTANT\nfrom os import path\n",
        "one/dup.py": "", "two/dup.py": "", "other/json.py": "",
        "src/deep/mod.py": "", "top/__init__.py": "",
        "q.py": "", "run.sh": "", "web.js": "", "types.ts": "", "README.md": "", "data.json": "{}",
    }
    root = repo(tmp_path, files)
    write(root, {"untracked.py": "def nope():\n    pass\n"})
    run, frag = fragment(root, tmp_path)
    imports = edges(frag, "imports")
    assert {t for f, t in imports if f == "proj/pkg/a.py"} == {
        "proj/pkg/x.py", "proj/pkg/y/__init__.py", "proj/pkg/__init__.py", "proj/src/deep/mod.py",
        "proj/top/__init__.py"}
    assert {t for f, t in imports if f == "proj/s/use.py"} == {"proj/s/helper.py"}
    assert {t for f, t in imports if f == "proj/t/use.py"} == {
        "proj/helper.py", "proj/pkg/x.py", "proj/pkg/__init__.py"}
    assert run.counts("unresolved") == {"missing_import": 3, "ambiguous_import": 1}
    assert run.line("external imports") == "4"
    assert run.counts("unparsed languages") == {"sh": 1, "js": 1, "ts": 1}
    assert run.line("untracked") == "1"
    assert not any("untracked" in n["id"] for n in frag["nodes"])


@posix_only
def test_a_from_import_stays_under_the_module_it_names(tmp_path):
    """`from X import name`: once X is a file of this tree, `name` is looked for only inside it."""
    files = {
        # X is a module: its names are attributes, whatever else ends in X/name.
        "util.py": "", "helper.py": "", "vendor/util/helper.py": "", "main.py": "from util import helper\n",
        # X is a package without that submodule, or with it.
        "pkg/__init__.py": "", "a/pkg/thing.py": "", "pkg/real.py": "",
        "no_sub.py": "from pkg import thing\n", "has_sub.py": "from pkg import real\n",
        # X is found only as the one path that ends that way.
        "src/lone/__init__.py": "", "src/lone/inside.py": "", "b/lone/other.py": "",
        "suffix_no.py": "from lone import other\n", "suffix_yes.py": "from lone import inside\n",
        # Relative: the same rule.
        "r/mod.py": "", "r/mod/leaf.py": "", "r/use.py": "from .mod import leaf\n",
        # A folder with no __init__.py is still looked in.
        "ns/m.py": "", "space.py": "from ns import m\n",
        "r/spc/n.py": "", "r/rel.py": "from .spc import n\n",
        # A package wins over a module of the same name, as it does in Python.
        "both.py": "", "both/__init__.py": "", "both/part.py": "",
        "sub.py": "from both import part\n", "plain.py": "import both\n",
    }
    _run, frag = fragment(repo(tmp_path, files), tmp_path)
    found = {}
    for source, target in edges(frag, "imports"):
        found.setdefault(source[len("proj/"):], set()).add(target[len("proj/"):])
    assert found == {
        "main.py": {"util.py"},
        "no_sub.py": {"pkg/__init__.py"}, "has_sub.py": {"pkg/real.py"},
        "suffix_no.py": {"src/lone/__init__.py"}, "suffix_yes.py": {"src/lone/inside.py"},
        "r/use.py": {"r/mod.py"},
        "space.py": {"ns/m.py"}, "r/rel.py": {"r/spc/n.py"},
        "sub.py": {"both/part.py"}, "plain.py": {"both/__init__.py"}}


@posix_only
def test_declared_loader_names_resolve(tmp_path):
    files = {
        "s/main.py": ('_load("helper")\n_load("only.py")\n_load("dup")\n_load("nothing")\n_load(name)\n'
                      '_load("../x")\n_load("..x")\n_load("a/b")\n_load("a\\\\b")\n_sibling("near")\nother("helper")\n'
                      'print("helper")\n'),
        "s/helper.py": "", "s/near.py": "", "elsewhere/helper.py": "", "elsewhere/only.py": "",
        "one/dup.py": "", "two/dup.py": "",
    }
    root = repo(tmp_path, files)
    run, frag = fragment(root, tmp_path)
    assert edges(frag, "imports") == set() and run.counts("unresolved") == {}

    def config(value):
        write(root, {".sdlc/config.json": json.dumps({"knowledge_graph": value})})

    config({"loaders": ["_load", "_sibling", "bad name", "print", 7]})
    run, frag = fragment(root, tmp_path)
    assert run.parsed()[0] == 0, "a config change reparses nothing"
    assert edges(frag, "imports") == {("proj/s/main.py", "proj/s/helper.py"),
                                      ("proj/s/main.py", "proj/s/near.py"),
                                      ("proj/s/main.py", "proj/elsewhere/only.py")}
    assert run.counts("unresolved") == {"ambiguous_loader": 1, "missing_loader": 1, "non_literal_loader": 1,
                                        "invalid_loader": 4}
    assert run.line("rejected loader names") == "3"
    for shape in (["_load"], "_load", 5, {"loaders": "_load"}, {"loaders": {"_load": 1}}):
        config(shape)
        run, frag = fragment(root, tmp_path)
        assert edges(frag, "imports") == set() and run.line("rejected loader names") == "1", shape
    for empty in ({}, {"loaders": []}, {"loaders": None}):
        config(empty)
        assert "rejected loader names" not in fragment(root, tmp_path)[0].out


PLAN = """# Plan

Some words above, with `src/decoy.py`.

```
a fenced line
```

## Files

- `src/m.py`: change it
- `./src/n.py` and `gone.py`, a plain `word`, and `src/`

## Other
- `src/decoy.py`
"""

RESEARCH = """# Research

```
| RU-9 | fenced | reuse | src/m.py | |
```

## Reuse
**Source:** grep

| ID | Capability | Decision | Evidence | Reason |
| --- | --- | --- | --- | --- |
| RU-1 | inner thing | reuse | src/m.py:3-4 | |
| RU-2 | whole file | extend | `src/n.py` | |
| RU-3 | vanished | reuse | src/gone.py:1 | |
| RU-4 | a library | dependency | pyproject.toml | |
| RU-5 | facts | stdlib | sqlite3 | |
| RU-6 | brand new | new | src/decoy.py | |
| RU-7 | another | dependency-new | pypi:x==1 | |
| RU-8 | across two | reuse | src/m.py:4-7 | |
"""


@posix_only
def test_plan_and_reuse_edges(tmp_path):
    source = "class C:\n    def inner(self):\n        a = 1\n        return a\n\ndef later():\n    pass\n"
    stems = ("7", "7-retro", "7-plan-review-1", "7.addendum", "895-4a2b", "0001-slug", "0001-slug-retro", "notes")
    files = {".sdlc/plans/%s.md" % stem: PLAN for stem in stems}
    files.update({".sdlc/research/7.md": RESEARCH, "src/m.py": source, "src/n.py": "", "src/decoy.py": "",
                  "pyproject.toml": ""})
    root = repo(tmp_path, files)
    run, frag = fragment(root, tmp_path)
    assert {n["name"] for n in frag["nodes"] if n["type"] == "Goal"} == {"7", "895", "0001-slug"}
    assert run.counts("skipped") == {"unnamed_doc": 1}
    planned = {t for f, t in edges(frag, "planned") if f == "proj#7"}
    assert planned == {"proj/src/m.py", "proj/src/n.py"}
    assert edges(frag, "reused") == {("proj#7", "proj/src/m.py::C.inner"), ("proj#7", "proj/src/n.py"),
                                     ("proj#7", "proj/src/m.py")}
    assert edges(frag, "contains") == {("proj/src/m.py", "proj/src/m.py::C"),
                                       ("proj/src/m.py::C", "proj/src/m.py::C.inner"),
                                       ("proj/src/m.py", "proj/src/m.py::later")}
    # planned: `gone.py` and `src/` in each of the 7 named plans; reuse: RU-3 only.
    assert run.counts("unresolved") == {"planned_path": 14, "reuse_evidence": 1}
    checked = 0
    for edge in frag["edges"]:
        if edge["type"] in ("planned", "reused"):
            for entry in edge["evidence"]:
                line = (root / entry["file"]).read_text().splitlines()[entry["line"] - 1]
                wanted = edge["to"].split("/", 1)[1].split("::")[0]
                assert entry["source"] == "doc" and wanted in line, (entry, line)
                checked += 1
    assert checked > 3
    inner = [e for e in frag["edges"] if e["type"] == "reused" and e["to"].endswith("C.inner")]
    assert inner[0]["capabilities"] == ["inner thing"]
    node = [n for n in frag["nodes"] if n["id"].endswith("::C")]
    assert node[0]["kind"] == "class"

    many = "".join("| RU-%d | %02d%s | reuse | src/n.py | |\n" % (i, i, "c" * 2100) for i in range(22))
    write(root, {".sdlc/research/8.md": "## Reuse\n\n| ID | Capability | Decision | Evidence | Reason |\n"
                                        "| --- | --- | --- | --- | --- |\n" + many})
    commit(root)
    _run, frag = fragment(root, tmp_path, "g.json")
    crowded = [e for e in frag["edges"] if e["type"] == "reused" and e["from"] == "Goal:proj#8"][0]
    assert [e["line"] for e in crowded["evidence"]] == list(range(5, 13))
    assert [c[:2] for c in crowded["capabilities"]] == ["%02d" % i for i in range(20)]
    assert {len(c) for c in crowded["capabilities"]} == {2000}

    for stem, goal in (("7", "7"), ("7-retro", "7"), ("7-controls", "7"), ("7-review", "7"),
                       ("7-plan-review", "7"), ("7-plan-review-12", "7"), ("7.addendum", "7"),
                       ("895-4a2b", "895"), ("0001-slug", "0001-slug"), ("0001-slug-retro", "0001-slug"),
                       ("0001-slug-controls", "0001-slug"), ("0001-slug-review", "0001-slug"),
                       ("0001-slug-plan-review", "0001-slug"), ("0001-slug-plan-review-2", "0001-slug"),
                       ("notes", None), ("v2-notes", None), ("7x", None)):
        assert G.goal_of(stem) == goal, stem


# ------------------------------------------------------------------------------------------ AC-7

@posix_only
def test_over_budget_or_oversize_is_partial(tmp_path, capsys, monkeypatch):
    root = repo(tmp_path, {"big.py": "x = 1\n" * 40000, "c.py": "import d\n", "d.py": "def d():\n    pass\n"},
                ignore=None)
    out = tmp_path / "f.json"
    huge = 1 << 50
    real_parse, real_read = G._facts_of, G._read
    parsed, read = [], []
    monkeypatch.setattr(G, "_facts_of", lambda kind, data: (parsed.append(1), real_parse(kind, data))[1])
    monkeypatch.setattr(G, "_read", lambda top, path, size: (read.append(path), real_read(top, path, size))[1])

    def build(peak, available=huge):
        del parsed[:], read[:]
        return inproc(capsys, root, out=str(out), peak=peak,
                      sample=lambda: types.SimpleNamespace(available=available))

    # One file too large: budget is half of `available`, and 240,000 bytes x PARSE_COST is above it.
    run = build(lambda: 0, available=2 * 10 * 1024 * 1024)
    assert run.code == 3 and "covered 2 of 3" in run.out, run.out
    assert run.counts("skipped")["too_large"] == 1 and "big.py" not in read and not out.exists()

    # Over budget before the next parse.
    run = build(lambda: huge if parsed else 0)
    assert run.code == 3 and "covered 1 of 3" in run.out and not out.exists(), run.out
    assert "too_large" not in run.counts("skipped") and len(read) == 1, "the pass did not stop"

    # Over budget only once every file is parsed: assembly checks too.
    run = build(lambda: huge if len(parsed) == 3 else 0)
    assert run.code == 3 and "covered 3 of 3" in run.out and not out.exists(), run.out

    # Over budget in the middle of assembly only: the periodic check.
    monkeypatch.setattr(G, "CHECK_EVERY", 1)
    after = []

    def spike():
        if len(parsed) < 3:
            return 0
        after.append(1)
        return huge if len(after) == 3 else 0

    run = build(spike)
    assert run.code == 3 and not out.exists(), run.out

    run = build(lambda: 0)
    assert run.code == 0 and out.exists(), run.out
    # A budget of one byte, against the real peak reading.
    out.unlink()
    run = inproc(capsys, root, out=str(out), sample=lambda: types.SimpleNamespace(available=2))
    assert run.code == 3 and "covered 0 of 3" in run.out and not out.exists()


@posix_only
def test_a_cgroup_v1_limit_is_the_build_budget(tmp_path, capsys):
    """#2565: the real reader, not an injected figure. A 20 MiB limit gives a 10 MiB budget, which big.py does not fit;
    without the v1 reader the budget is 4 GiB and this build exits 0."""
    root = repo(tmp_path, {"big.py": "x = 1\n" * 40000, "c.py": "import d\n", "d.py": "def d():\n    pass\n"},
                ignore=None)
    limit, host, out = 20 << 20, tmp_path / "host", tmp_path / "f.json"
    write(host, {"proc/meminfo": "MemTotal: 16777216 kB\nMemAvailable: 8388608 kB\n",
                 "proc/self/cgroup": "4:memory:/app\n",
                 "proc/self/mountinfo": "33 25 0:29 / /sys/fs/cgroup/memory rw - cgroup cgroup rw,memory\n",
                 "sys/fs/cgroup/memory/app/memory.limit_in_bytes": "%d\n" % limit,
                 "sys/fs/cgroup/memory/app/memory.usage_in_bytes": "0\n"})
    guard = G._load("resource_guard")
    run = inproc(capsys, root, out=str(out), peak=lambda: 0, sample=lambda: guard.linux_sample(str(host)))
    assert run.code == 3 and "covered 2 of 3" in run.out and "budget: 10 MiB" in run.out, run.out
    assert not out.exists()


@posix_only
def test_unsupported_host_refuses(tmp_path, capsys, monkeypatch):
    root = repo(tmp_path, SIMPLE)

    def refused(run, words):
        assert run.code == 2 and words in run.err, run.out + run.err

    def main(*argv):
        capsys.readouterr()
        code = G.main(list(argv))
        seen = capsys.readouterr()
        return Run(code, seen.out, seen.err)

    guard = G._load("resource_guard")

    def no_reader():
        raise guard.Unsupported("no reader for this test")

    monkeypatch.setattr(guard, "sample", no_reader)
    refused(main("build", str(root)), "no reader for this test")
    monkeypatch.undo()
    monkeypatch.delattr(sys, "stdlib_module_names")
    refused(main("build", str(root)), "3.10")
    monkeypatch.undo()

    write(tmp_path / "nofcntl", {"sitecustomize.py": "import sys\nsys.modules['fcntl'] = None\n"})
    env = {"PYTHONPATH": str(tmp_path / "nofcntl")}
    helped = cli(root, "--help", env=env)
    assert helped.code == 0 and "usage" in helped.out
    refused(cli(root, "build", env=env), "fcntl")
    refused(cli(root, "status", env=env), "fcntl")

    plain = tmp_path / "plain"
    plain.mkdir()
    refused(cli(plain, "build", env={"GIT_CEILING_DIRECTORIES": str(tmp_path)}), "not a git checkout")
    empty = tmp_path / "empty"
    subprocess.run(["git", "init", "-q", str(empty)], check=True)
    refused(cli(empty, "build"), "no commit")
    def no_committer(argv, **kwargs):
        if "cat-file" in argv:
            return types.SimpleNamespace(returncode=0, stdout=b"tree 0\n")
        return subprocess.run(argv, **kwargs)

    with contextlib.suppress(G.Refusal):
        raise AssertionError("built with no commit time: %s" % G.build(str(root), runner=no_committer))
    for argv in ((), ("nope",), ("build", "--out"), ("build", "a", "b"), ("status", "--out", "x")):
        assert main(*argv).code == 2, argv
    assert not (root / ".sdlc").exists()


# ------------------------------------------------------------------------------------------ memory, after assembly

@posix_only
def test_memory_is_checked_after_validation_and_serialisation(tmp_path, capsys, monkeypatch):
    root = repo(tmp_path, SIMPLE)
    out = tmp_path / "f.json"
    sysgraph = G._load("sysgraph", G.SCRIPTS)
    real_validate, real_canonical = sysgraph.validate, G.canonical
    seen = []

    def validate(*args):
        found = real_validate(*args)
        seen.append("validated")
        return found

    def canonical(frag, check=None):
        seen.append("serialising")
        data = real_canonical(frag, check) if check else real_canonical(frag)
        seen.append("serialised")
        return data

    monkeypatch.setattr(sysgraph, "validate", validate)
    monkeypatch.setattr(G, "canonical", canonical)

    def build(peak):
        del seen[:]
        return inproc(capsys, root, out=str(out), peak=peak,
                      sample=lambda: types.SimpleNamespace(available=20 << 20))     # budget 10 MiB

    def over_from(mark):
        return lambda: 11 << 20 if mark in seen else 1 << 20

    run = build(over_from("validated"))
    assert run.code == 3 and not out.exists() and "serialising" not in seen, run.out
    assert run.line("peak memory").startswith("11 MiB")
    assert "covered 2 of 2 files, but" in run.out

    run = build(over_from("serialised"))
    assert run.code == 3 and not out.exists() and "sha256" not in run.out, run.out

    monkeypatch.setattr(G, "CHECK_EVERY", 1)
    run = build(over_from("serialising"))
    assert run.code == 3 and "serialised" not in seen and not out.exists(), (seen, run.out)

    # The peak printed is the one read after serialisation.
    run = build(lambda: 5 << 20 if "serialised" in seen else 1 << 20)
    assert run.code == 0 and run.line("peak memory").startswith("5 MiB"), run.out


def test_canonical_is_compact_sorted_json():
    frag = {"sysgraph_version": "1.1", "repo": "p\u00e9", "edges": [],
            "nodes": [{"type": "File", "id": "File:p/a", "n": [1, {"z": 1, "a": "\u2028"}]}, {"id": "b"}]}
    assert bytes(G.canonical(frag)) == json.dumps(frag, sort_keys=True, separators=(",", ":")).encode()


# ------------------------------------------------------------------------------------------ the listing/read race

def _swap_then_read(monkeypatch, victim, swap):
    """Run `swap` between the listing's lstat and the open of `victim`."""
    real = G._read

    def read(top, path, size):
        if path == victim:
            swap()
        return real(top, path, size)

    monkeypatch.setattr(G, "_read", read)


@contextlib.contextmanager
def _deadline(seconds=10):
    def expired(*_args):
        raise AssertionError("the read blocked")

    previous = signal.signal(signal.SIGALRM, expired)
    signal.alarm(seconds)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


@posix_only
def test_a_path_swapped_after_listing_is_not_read(tmp_path, capsys, monkeypatch):
    outside = tmp_path / "outside"
    write(outside, {"v.py": "def s():0\n"})      # shorter than the listed file, so size cannot save us

    def to_link(path):
        path.unlink()
        path.symlink_to(outside / "v.py")

    def to_fifo(path):
        path.unlink()
        os.mkfifo(path)

    def to_socket(path):
        import socket
        path.unlink()
        cwd = os.getcwd()
        os.chdir(path.parent)                   # a socket path has a short length limit
        try:
            with socket.socket(socket.AF_UNIX) as sock:
                sock.bind(path.name)
        finally:
            os.chdir(cwd)

    def parent_to_link(path):
        path.unlink()
        path.parent.rmdir()
        path.parent.symlink_to(outside)

    def parent_to_file(path):
        path.unlink()
        path.parent.rmdir()
        path.parent.write_text("x")

    def grow(path):
        path.write_text("def v():\n    pass\ndef grown():\n    pass\n")

    swaps = {"link": to_link, "fifo": to_fifo, "socket": to_socket, "gone": lambda p: p.unlink(),
             "parent_link": parent_to_link, "parent_file": parent_to_file, "grown": grow}
    for name, swap in swaps.items():
        root = repo(tmp_path, {"d/v.py": "def v():\n    pass\n", "b.py": "def b():\n    pass\n"}, name=name)
        _swap_then_read(monkeypatch, "d/v.py", functools.partial(swap, root / "d" / "v.py"))
        out = tmp_path / (name + ".json")
        with _deadline():
            run = inproc(capsys, root, out=str(out))
        monkeypatch.undo()
        assert run.code == 0, (name, run.out)
        assert run.counts("skipped") == {"changed": 1}, (name, run.out)
        assert run.line("not read") == "d/v.py", name
        names = {n["name"] for n in json.loads(out.read_bytes())["nodes"]}
        assert "d/v.py" in names and "b" in names and not {"v", "s", "grown"} & names, (name, names)


@posix_only
def test_an_open_refused_as_not_supported_is_counted_as_changed(tmp_path, capsys, monkeypatch):
    """macOS answers EOPNOTSUPP to opening a socket that took a file's place; Linux answers ENXIO."""
    root = repo(tmp_path, SIMPLE)
    real = os.open

    def refuse(path, flags, *args, **kwargs):
        if path == "a.py" and kwargs.get("dir_fd") is not None:
            raise OSError(errno.EOPNOTSUPP, os.strerror(errno.EOPNOTSUPP))
        return real(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", refuse)
    run = inproc(capsys, root)
    assert run.code == 0 and run.counts("skipped") == {"changed": 1}, run.out


@posix_only
def test_a_read_is_bounded_by_the_listed_size(tmp_path, monkeypatch):
    write(tmp_path, {"f": "abcdef"})
    asked, real = [], os.fdopen

    class Spy:
        def __init__(self, handle):
            self.handle = handle

        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.handle.close()

        def read(self, *args):
            asked.append(args)
            return self.handle.read(*args)

    monkeypatch.setattr(os, "fdopen", lambda *a, **k: Spy(real(*a, **k)))
    assert G._read(str(tmp_path), "f", 6) == b"abcdef" and asked == [(7,)]


@posix_only
def test_a_tracked_file_replaced_in_the_worktree_is_not_regular(tmp_path):
    root = repo(tmp_path, {"a.py": "", "link.py": "", "pipe.py": ""})
    (root / "link.py").unlink()
    (root / "link.py").symlink_to(root / "a.py")
    (root / "pipe.py").unlink()
    os.mkfifo(root / "pipe.py")
    run, frag = fragment(root, tmp_path)
    assert run.counts("skipped") == {"not_regular": 2}
    assert not {"link.py", "pipe.py"} & {n["name"] for n in frag["nodes"]}


# ------------------------------------------------------------------------------------------ parsers, names, store

@posix_only
def test_every_parser_source_is_in_the_fingerprint(tmp_path, monkeypatch):
    copies = tmp_path / "copies"
    write(copies, {name: (G.LOOP_SCRIPTS / name).read_bytes() for name in ("zones.py", "reuse.py")})
    write(copies, {"graph.py": SCRIPT.read_bytes()})
    monkeypatch.setattr(G, "LOOP_SCRIPTS", copies)
    monkeypatch.setattr(G, "__file__", str(copies / "graph.py"))
    before = G._fingerprint()
    for name in ("graph.py", "zones.py", "reuse.py"):
        original = (copies / name).read_bytes()
        (copies / name).write_bytes(original + b"#\n")
        assert G._fingerprint() != before, name
        (copies / name).write_bytes(original)


@posix_only
def test_a_repeated_qualname_gets_its_line(tmp_path):
    root = repo(tmp_path, {"a.py": "def f():\n    pass\ndef f():\n    pass\n"})
    run, frag = fragment(root, tmp_path)
    assert {n["id"] for n in frag["nodes"] if n["type"] == "Function"} == {
        "Function:proj/a.py::f", "Function:proj/a.py::f@3"}
    assert run.counts("skipped") == {}


@posix_only
def test_an_empty_loader_literal_is_invalid(tmp_path):
    root = repo(tmp_path, {"a.py": '_load("")\n_load(".py")\n', ".py": "",
                           ".sdlc/config.json": json.dumps({"knowledge_graph": {"loaders": ["_load"]}})})
    run, frag = fragment(root, tmp_path)
    assert run.counts("unresolved") == {"invalid_loader": 2} and edges(frag, "imports") == set()


@posix_only
def test_status_reads_a_schema_that_is_only_in_the_log(tmp_path):
    root = repo(tmp_path, SIMPLE)
    made = tmp_path / "made"
    made.mkdir()
    store_dir(root).mkdir(parents=True)
    with contextlib.closing(sqlite3.connect(made / "facts.sqlite", isolation_level=None)) as con:
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA wal_autocheckpoint=0")
        con.execute("CREATE TABLE facts(hash TEXT)")
        for name in ("facts.sqlite", "facts.sqlite-wal"):     # as a killed builder leaves them
            (store_dir(root) / name).write_bytes((made / name).read_bytes())
    state = cli(root, "status").line("state")
    assert state.startswith("ok") and "lower bounds" in state, state


@posix_only
def test_a_huge_line_number_is_counted_not_fatal(tmp_path):
    digits = "9" * 5000
    root = repo(tmp_path, {"a.py": "", ".sdlc/research/7.md": (
        "## Reuse\n\n| ID | Capability | Decision | Evidence | Reason |\n| --- | --- | --- | --- | --- |\n"
        "| RU-1 | x | reuse | a.py:%s | |\n| RU-2 | y | reuse | a.py:1-%s | |\n" % (digits, digits))})
    run, frag = fragment(root, tmp_path)
    assert run.counts("unresolved") == {"reuse_evidence": 2} and edges(frag, "reused") == set()


@posix_only
def test_out_is_replaced_whole_or_not_at_all(tmp_path, capsys, monkeypatch):
    root = repo(tmp_path, SIMPLE)

    def refused(out):
        run = cli(root, "build", "--out", str(out))
        assert run.code == 4 and "cannot write --out" in run.err and "Traceback" not in run.err, run.err

    refused(tmp_path / "no" / "such" / "f.json")
    pipe = tmp_path / "pipe"
    os.mkfifo(pipe)
    refused(pipe)
    assert pipe.is_fifo()
    target, link = tmp_path / "target", tmp_path / "link"
    target.write_text("old")
    link.symlink_to(target)
    refused(link)
    assert link.is_symlink() and target.read_text() == "old"

    folder = tmp_path / "out"
    write(folder, {"f.json": "old"})

    def fail(*_args):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", fail)
    assert inproc(capsys, root, out=str(folder / "f.json")).code == 4
    monkeypatch.undo()
    assert (folder / "f.json").read_text() == "old" and os.listdir(folder) == ["f.json"]
    assert cli(root, "build", "--out", str(folder / "f.json")).code == 0
    assert os.listdir(folder) == ["f.json"] and (folder / "f.json").read_bytes().startswith(b"{")


@posix_only
def test_a_symlinked_store_file_is_refused(tmp_path):
    for n, name in enumerate(("facts.sqlite", "facts.sqlite-wal", "facts.sqlite-shm", "build.lock")):
        root = repo(tmp_path, SIMPLE, name="s%d" % n)
        target = tmp_path / ("outside%d" % n)          # dangling: a write through the link would create it
        store_dir(root).mkdir(parents=True)
        (store_dir(root) / name).symlink_to(target)
        run = cli(root, "build")
        assert run.code == 0 and "%s is a symlink" % name in run.line("store"), (name, run.out + run.err)
        assert not target.exists() and os.listdir(store_dir(root)) == [name]
        assert cli(root, "status").line("state").startswith("refused"), name


@posix_only
def test_an_unreadable_file_keeps_its_node_and_is_counted_once(tmp_path, capsys, monkeypatch):
    root = repo(tmp_path, SIMPLE)
    real = G._read

    def deny(fail_from):
        calls = []

        def read(top, path, size):
            if path == "a.py":
                calls.append(1)
                if len(calls) >= fail_from:
                    raise PermissionError(13, "denied")
            return real(top, path, size)

        monkeypatch.setattr(G, "_read", read)

    out = tmp_path / "f.json"
    deny(1)
    run = inproc(capsys, root, out=str(out))
    assert run.code == 0 and run.counts("skipped") == {"unreadable": 1} and run.line("not read") == "a.py", run.out
    frag = json.loads(out.read_bytes())
    assert ("proj/b.py", "proj/a.py") in edges(frag, "imports") and not edges(frag, "contains")
    # The store fails part way through and the build starts over: counted once, and nothing stale is kept.
    for fail_from, expected in ((1, {"unreadable": 1}), (2, {"unreadable": 1})):
        (store_dir(root) / "facts.sqlite").unlink()
        deny(fail_from)
        _raising(monkeypatch, sqlite3.OperationalError("database or disk is full"), "INSERT OR REPLACE INTO facts")
        run = inproc(capsys, root, out=str(out))
        monkeypatch.undo()
        assert "the store failed" in run.line("store"), run.out
        assert run.counts("skipped") == expected and run.line("not read") == "a.py", run.out
        assert not edges(json.loads(out.read_bytes()), "contains"), fail_from


# --------------------------------------------------------------------------- goals and changes (#2491)

def _collect_tests():
    spec = importlib.util.spec_from_file_location("sigma_dag_collect_helpers", ROOT / "tests" / "test_dag_collect.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


D = _collect_tests()
NOW = D.NOW
PLANTED = D.PLANTED
SHALLOW_LINE = "change history is partial (shallow clone)"


def map_on(root):
    write(root, {".sdlc/config.json": json.dumps(D.CONFIG)})


def refreshed(root, run, now=NOW):
    """Publish the map and the goal facts the way a real refresh does."""
    map_on(root)
    return D.dc.refresh(pathlib.Path(root) / ".sdlc", D.CONFIG, run, now)


def sidecar(root, text):
    write(root, {".sdlc/state/dag-goals.json": text})


def stored(entries, schema="dag-goals/1", **top):
    return json.dumps({"schema": schema, "repo": D.REPO, "read_at": "2026-12-01T00:00:00Z", "goals": entries, **top})


def node(frag, node_id):
    found = [n for n in frag["nodes"] if n["id"] == node_id]
    assert len(found) == 1, (node_id, found)
    return found[0]


def touch(root, subject, *names):
    for name in names:
        path = pathlib.Path(root) / name
        write(root, {name: (path.read_text() if path.is_file() else "") + "# " + subject + "\n"})
    commit(root, subject)


def changed(frag):
    return edges(frag, "changed")


def head(root):
    return git(root, "rev-parse", "HEAD").strip()


@posix_only
def test_goal_facts_reach_the_graph_offline(tmp_path):
    """controls (each alone): no title on the node; goals added before the file loop; state defaults to
    closed; no `part_of`; `blocked_by` reversed."""
    root = repo(tmp_path, {**SIMPLE, ".sdlc/plans/1.md": "# plan\n"})
    run = D.Fake([D._titled(1, "Build the thing", "Part of epic #40.\nFeature: graph\nBlocked by: #2\nBlocked by: #3"),
                  D._titled(2, "Second", "Part of epic #2."), D._issue(3, state="closed")])
    assert refreshed(root, run)["status"] == "saved"
    guard = tmp_path / "guard"
    write(guard, {"sitecustomize.py": (
        "import os, socket\n"
        "def _deny(*a, **k):\n"
        "    open(os.environ['GUARD_MARK'], 'a').write('attempt\\n')\n"
        "    raise OSError('network blocked')\n"
        "socket.socket = socket.create_connection = socket.getaddrinfo = _deny\n"
        "open(os.environ['GUARD_LOADED'], 'w').write('yes')\n"),
        "bin/gh": "#!/bin/sh\necho called >> \"$GUARD_MARK\"\n"})
    (guard / "bin" / "gh").chmod(0o755)
    env = {"PYTHONPATH": str(guard), "GUARD_MARK": str(tmp_path / "mark"), "GUARD_LOADED": str(tmp_path / "loaded"),
           "GIT_ALLOW_PROTOCOL": "none-such", "PATH": str(guard / "bin") + os.pathsep + os.environ["PATH"]}
    out = tmp_path / "f.json"
    done = cli(root, "build", "--out", str(out), env=env)
    assert done.code == 0, done.out + done.err
    assert (tmp_path / "loaded").exists(), "the socket guard did not load"
    assert not (tmp_path / "mark").exists(), (tmp_path / "mark").read_text()
    frag = json.loads(out.read_bytes())
    assert node(frag, "Goal:proj#1") == {"id": "Goal:proj#1", "type": "Goal", "name": "Build the thing",
                                         "state": "open"}
    assert node(frag, "Goal:proj#3")["state"] == "closed"
    assert node(frag, "Goal:proj#40") == {"id": "Goal:proj#40", "type": "Goal", "name": "40"}
    assert node(frag, "Feature:proj#graph")["name"] == "graph"
    assert edges(frag, "part_of") == {("proj#1", "proj#40"), ("proj#1", "proj#graph")}
    assert edges(frag, "blocked_by") == {("proj#1", "proj#2"), ("proj#1", "proj#3")}
    entry = [e for e in frag["edges"] if e["type"] == "blocked_by"][0]["evidence"]
    assert entry == [{"source": "human", "url": "https://github.com/%s/issues/1" % D.REPO,
                      "version": "2026-10-01T00:00:00Z", "extracted_at": EPOCH, "confidence": "resolved"}]
    assert done.line("goals").startswith("3, read ")
    sysgraph = G._load("sysgraph", G.SCRIPTS)
    assert sysgraph.validate(frag, sysgraph.load_schema(1)) == []
    assert json.loads(out.read_bytes()) == fragment(root, tmp_path, "again.json")[1]


@posix_only
def test_last_known_goals_are_shown_with_their_age(tmp_path, capsys):
    """controls (each alone): the age comes from HEAD's time; no age line."""
    root = repo(tmp_path, SIMPLE)
    assert refreshed(root, D.Fake([D._titled(1, "Known title")]))["status"] == "saved"

    def down(args):
        raise RuntimeError("network down")
    assert refreshed(root, D.Fake([], fail=down), NOW + 999)["status"] == "kept"
    out = tmp_path / "f.json"
    run = inproc(capsys, root, out=str(out), now=lambda: NOW + 3 * 3600 + 60)
    assert run.code == 0, run.out
    assert run.line("goals") == "1, read 3h ago"
    assert node(json.loads(out.read_bytes()), "Goal:proj#1")["name"] == "Known title"


GOOD_ENTRY = {"title": "Stored title", "epic": None, "feature": None, "url": "https://github.com/o/r/issues/1",
              "updated_at": "2026-10-01T00:00:00Z", "read_at": "2026-12-01T00:00:00Z"}


@posix_only
@pytest.mark.parametrize("text", [
    "{not json",
    stored({"1": GOOD_ENTRY}, schema="dag-goals/9"),
    stored({"1": GOOD_ENTRY}) + " " * (16 * 1024 * 1024),
    stored(["1"]),
    "[1]",
    stored({"1": GOOD_ENTRY}, read_at="2026-13-45T99:00:00Z"),
], ids=["bad-json", "schema", "oversized", "goals-list", "not-object", "impossible-date"])
def test_damaged_goal_sidecar_reads_as_none_known(tmp_path, text):
    """controls (each alone): no size limit; no schema check; bad JSON raises."""
    root = repo(tmp_path, SIMPLE)
    sidecar(root, text)
    run, frag = fragment(root, tmp_path)
    assert run.line("goals") == "none known"
    assert not [n for n in frag["nodes"] if n["type"] == "Goal"]


@posix_only
def test_hostile_sidecar_is_cleaned_before_the_graph(tmp_path):
    """controls (each alone): no re-clean of the title on load; no url check; no scrub check on the slug."""
    root = repo(tmp_path, SIMPLE)
    sidecar(root, stored({
        "1": {**GOOD_ENTRY, "title": "bad\x1b\u202etitle " + PLANTED, "epic": 40, "feature": PLANTED,
              "body": "BODY-SENTINEL"},
        "2": {**GOOD_ENTRY, "url": "https://user:pw@example.com/x", "epic": 41},
        "3": {**GOOD_ENTRY, "url": "javascript:alert(1)", "epic": 42, "title": 5},
        "5": {**GOOD_ENTRY, "epic": "43"},
        "x9": GOOD_ENTRY, "4": "not an entry"}))
    run, frag = fragment(root, tmp_path)
    text = json.dumps(frag)
    assert "ghp_" not in text and "SENTINEL" not in text and "pw@" not in text and "javascript" not in text
    assert node(frag, "Goal:proj#1")["name"] == "bad title [REDACTED:gh-token]"
    assert node(frag, "Goal:proj#3")["name"] == "3"
    assert "state" not in node(frag, "Goal:proj#1")                 # no map: the state is not guessed
    assert {n["id"] for n in frag["nodes"] if n["type"] == "Goal"} == {"Goal:proj#%d" % n for n in (1, 2, 3, 5, 40)}
    assert edges(frag, "part_of") == {("proj#1", "proj#40")}
    assert run.counts("unresolved") == {"goal_no_anchor": 2}


@posix_only
def test_commit_links_goal_not_pull_request(tmp_path):
    """controls (each alone): rule (b) takes the last number; no rule (a)."""
    root = repo(tmp_path, {**SIMPLE, "c.py": "", "d.py": ""})
    touch(root, "feat: squash (#5) (#6)", "a.py")
    squash = head(root)
    git(root, "checkout", "-qb", "side")
    touch(root, "wip (#70) (#71)", "b.py")
    git(root, "checkout", "-q", "-")
    git(root, "merge", "--no-ff", "-qm", "Merge pull request #8 from owner/sdlc/7", "side")
    touch(root, "feat: two goals (#9) (#10) (#11)", "c.py")
    touch(root, "feat: ten refs " + " ".join("(#%d)" % n for n in range(101, 111)), "d.py")
    newest = []
    for _ in range(9):
        touch(root, "again (#20) (#21)", "c.py")
        newest.insert(0, head(root))
    _run, frag = fragment(root, tmp_path)
    assert changed(frag) == {("proj#5", "proj/a.py"), ("proj#7", "proj/b.py"),
                             ("proj#9", "proj/c.py"), ("proj#10", "proj/c.py"), ("proj#20", "proj/c.py"),
                             *(("proj#%d" % n, "proj/d.py") for n in range(101, 109))}
    many = [e for e in frag["edges"] if e["type"] == "changed" and e["from"] == "Goal:proj#20"][0]
    assert [e["commit"] for e in many["evidence"]] == newest[:8]
    edge = [e for e in frag["edges"] if e["type"] == "changed" and e["from"] == "Goal:proj#5"][0]
    assert edge["evidence"] == [{"source": "human", "commit": squash, "extracted_at": EPOCH,
                                 "confidence": "resolved"}]


@posix_only
def test_unattributable_commits_are_counted_not_linked(tmp_path):
    """controls (each alone): a single unknown number is accepted; numbers need not trail; a pull request
    the map knows is kept; a path outside the view gets an edge."""
    root = repo(tmp_path, {**SIMPLE, "c.py": "", "gone.py": "", ".sdlc/acceptance/3.md": "x\n",
                           ".sdlc/evidence/goals/4/e.txt": "x\n", ".sdlc/plans/8.md": "x\n", "d.py": ""})
    assert refreshed(root, D.Fake([D._issue(1, ["sdlc:goal"], "Blocked by: #6"), D._issue(6, pr=True)],
                                  prs={6: {"state": "open", "merged": False}}))["status"] == "saved"
    touch(root, "release: 1.0 (#2480)", "a.py")
    touch(root, "fix (#1) more words", "a.py")
    touch(root, "feat: only a pull request named twice (#6) (#2)", "a.py")
    touch(root, "acceptance names it (#3)", "b.py")
    touch(root, "evidence names it (#4)", "c.py")
    touch(root, "a plan names it (#8)", "d.py")
    git(root, "rm", "-q", "gone.py")
    commit(root, "drop (#1) (#2)")
    run, frag = fragment(root, tmp_path)
    assert changed(frag) == {("proj#3", "proj/b.py"), ("proj#4", "proj/c.py"), ("proj#8", "proj/d.py")}
    assert edges(frag, "blocked_by") == set() and "Goal:proj#6" not in {n["id"] for n in frag["nodes"]}
    ids = {n["id"] for n in frag["nodes"]}
    assert all(e["from"] in ids and e["to"] in ids for e in frag["edges"] if e["type"] == "changed")
    assert "history: 8 commits, 4 linked, 4 unattributed, 1 paths not in this view" in run.out
    # A goal the stored map alone knows (no goal facts file) is linked too.
    (root / ".sdlc" / "state" / "dag-goals.json").unlink()
    touch(root, "the map alone knows it (#1)", "a.py")
    _run, frag = fragment(root, tmp_path, "g.json")
    assert ("proj#1", "proj/a.py") in changed(frag)


@posix_only
def test_only_default_branch_history_is_linked(tmp_path):
    """controls (each alone): HEAD is walked despite a default branch; no `--first-parent`; a failed
    merge-base walks HEAD."""
    root = repo(tmp_path, {**SIMPLE, "c.py": ""})
    touch(root, "landed (#1) (#2)", "a.py")
    run, frag = fragment(root, tmp_path)
    assert "history: walked from HEAD (no origin default branch); unmerged commits may count" in run.out
    assert changed(frag) == {("proj#1", "proj/a.py")}

    git(root, "checkout", "-qb", "side")
    touch(root, "on the side (#30) (#31)", "c.py")
    git(root, "checkout", "-q", "-")
    git(root, "merge", "--no-ff", "-qm", "merge the side", "side")
    git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    touch(root, "not merged (#5) (#6)", "b.py")
    run, frag = fragment(root, tmp_path, "g.json")
    assert changed(frag) == {("proj#1", "proj/a.py")}
    assert "walked from HEAD" not in run.out

    empty = subprocess.run(["git", "-C", str(root), "mktree"], input="", check=True, capture_output=True,
                           text=True).stdout.strip()
    orphan = git(root, "commit-tree", empty, "-m", "unrelated").strip()
    git(root, "update-ref", "refs/remotes/origin/main", orphan)
    run, frag = fragment(root, tmp_path, "h.json")
    assert "history: not read (no common history with origin/main)" in run.out
    assert changed(frag) == set()


@posix_only
def test_history_runs_no_configured_program(tmp_path):
    """control: no `--no-show-signature`."""
    root = repo(tmp_path, SIMPLE)
    touch(root, "signed (#5) (#6)", "a.py")
    raw = git(root, "cat-file", "commit", "HEAD")
    headers, _, message = raw.partition("\n\n")
    kept, skipping = [], False                      # a signature the host's own config added is removed
    for line in headers.split("\n"):
        skipping = line.startswith("gpgsig") or (skipping and line.startswith(" "))
        if not skipping:
            kept.append(line)
    headers = "\n".join(kept)
    signed = (headers + "\ngpgsig -----BEGIN PGP SIGNATURE-----\n \n abc\n -----END PGP SIGNATURE-----\n\n" + message)
    oid = subprocess.run(["git", "-C", str(root), "hash-object", "-t", "commit", "-w", "--stdin"], input=signed,
                         check=True, capture_output=True, text=True).stdout.strip()
    git(root, "update-ref", "HEAD", oid)
    mark = tmp_path / "ran"
    program = tmp_path / "gpg.sh"
    program.write_text("#!/bin/sh\necho ran >> '%s'\nexit 1\n" % mark)
    program.chmod(0o755)
    git(root, "config", "log.showSignature", "true")
    git(root, "config", "gpg.program", str(program))
    git(root, "log", "-1")
    assert mark.exists(), "the fixture cannot run the program"
    mark.unlink()
    _run, frag = fragment(root, tmp_path)
    assert not mark.exists()
    assert changed(frag) == {("proj#5", "proj/a.py")}


@posix_only
def test_history_is_capped_and_says_so(tmp_path, capsys, monkeypatch):
    """controls (each alone): no `--max-count`; no cap line."""
    root = repo(tmp_path, {**SIMPLE, "c.py": ""})
    for n, name in enumerate(("a.py", "b.py", "c.py"), 1):
        touch(root, "c (#%d) (#9%d)" % (n, n), name)
    monkeypatch.setattr(G._load("graph_goals", G.SCRIPTS), "HISTORY_MAX", 2)
    out = tmp_path / "f.json"
    run = inproc(capsys, root, out=str(out))
    assert run.code == 0, run.out
    assert "history: newest 2 commits only" in run.out
    assert changed(json.loads(out.read_bytes())) == {("proj#2", "proj/b.py"), ("proj#3", "proj/c.py")}


@posix_only
def test_sha256_repository_links_a_commit(tmp_path):
    """control: `_COMMIT_RE` accepts 40 hex only."""
    root = repo(tmp_path, SIMPLE, init=("--object-format=sha256",))
    touch(root, "c (#1) (#2)", "a.py")
    _run, frag = fragment(root, tmp_path)
    assert changed(frag) == {("proj#1", "proj/a.py")}
    edge = [e for e in frag["edges"] if e["type"] == "changed"][0]
    assert edge["evidence"][0]["commit"] == head(root) and len(head(root)) == 64


@posix_only
def test_shallow_clone_says_history_is_partial(tmp_path, capsys):
    """controls (each alone): a boundary commit is linked; no line from `build`; none from `status`."""
    origin = repo(tmp_path, {**SIMPLE, "c.py": ""}, name="origin")
    touch(origin, "one (#1) (#11)", "a.py")
    touch(origin, "two (#2) (#12)", "b.py")
    touch(origin, "three (#3) (#13)", "c.py")
    clones = {}
    for name, depth in (("shallow", ["--depth", "2"]), ("full", [])):
        subprocess.run(["git", "clone", "-q", *depth, "file://%s" % origin, str(tmp_path / name)], check=True,
                       capture_output=True)
        clones[name] = tmp_path / name
    before = cli(clones["shallow"], "status")                       # no store yet
    assert before.line("state") == "absent" and SHALLOW_LINE in before.out.splitlines()
    run, frag = fragment(clones["shallow"], tmp_path)
    assert SHALLOW_LINE in run.out.splitlines()
    assert changed(frag) == {("shallow#3", "shallow/c.py")}          # the boundary commit (#2) adds nothing
    assert SHALLOW_LINE in cli(clones["shallow"], "status").out.splitlines()
    partial = inproc(capsys, clones["shallow"], peak=lambda: 1 << 62)
    assert partial.code == 3 and SHALLOW_LINE in partial.out.splitlines()
    run, frag = fragment(clones["full"], tmp_path, "g.json")
    assert SHALLOW_LINE not in run.out and SHALLOW_LINE not in cli(clones["full"], "status").out
    assert len(changed(frag)) == 3


def put_map(root, nodes, edges_=(), repo_name=None):
    map_on(root)
    saved = D.ds.save(pathlib.Path(root) / ".sdlc", {"header": {"repo": repo_name or D.REPO}, "nodes": nodes,
                                                    "edges": list(edges_)}, D.CONFIG)
    assert saved == (True, "ok")


@posix_only
def test_only_stated_map_facts_reach_the_graph(tmp_path):
    """controls (each alone): any mapped state is copied; a number of unknown state counts as known; a goal
    may block itself; an edge needs no `updated_at`."""
    root = repo(tmp_path, SIMPLE)
    put_map(root, [{"number": 1, "kind": "issue", "state": "open"}, {"number": 9, "kind": "issue", "state": "unknown"}],
            [{"blocker": 1, "blocked": 1, "source": "body"}])
    sidecar(root, stored({"1": GOOD_ENTRY, "2": {**GOOD_ENTRY, "updated_at": None, "epic": 40}}))
    touch(root, "only the map names it, state unread (#9)", "a.py")
    run, frag = fragment(root, tmp_path)
    assert node(frag, "Goal:proj#1")["state"] == "open" and "state" not in node(frag, "Goal:proj#9")
    assert changed(frag) == set() and edges(frag, "blocked_by") == set() and edges(frag, "part_of") == set()
    assert run.counts("unresolved") == {"goal_no_anchor": 1}


@posix_only
def test_goals_of_another_repository_are_not_attached(tmp_path):
    """controls (each alone): no repository check on the goal facts; none on the map; the comparison is case
    sensitive; a file that names no repository is compared."""
    root = repo(tmp_path, SIMPLE)
    put_map(root, [{"number": 1, "kind": "issue", "state": "open"}, {"number": 2, "kind": "issue", "state": "open"}],
            [{"blocker": 2, "blocked": 1, "source": "body"}], repo_name="old/repo")
    sidecar(root, stored({"3": GOOD_ENTRY}, repo="old/repo"))
    run, frag = fragment(root, tmp_path)
    assert run.line("goals") == "none known"
    assert not [n for n in frag["nodes"] if n["type"] == "Goal"]
    for n, same in enumerate((D.REPO.upper(), None)):
        sidecar(root, stored({"3": GOOD_ENTRY}, repo=same))
        run, frag = fragment(root, tmp_path, "same%d.json" % n)
        assert node(frag, "Goal:proj#3")["name"] == "Stored title", same


def test_a_failing_history_call_reads_nothing():
    """control: no return code check on `git log`."""
    def failing(args):
        return subprocess.CompletedProcess(args, 1, b"", b"")
    lines = G._load("graph_goals", G.SCRIPTS).changes(None, failing, {"sidecar": None, "map": None}, False)
    assert lines == ["history: walked from HEAD (no origin default branch); unmerged commits may count",
                     "history: not read"]
