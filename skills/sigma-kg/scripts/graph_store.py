"""The facts store of `graph.py`: a sqlite table of parsed per-file facts, keyed by content hash.

A library, loaded by path; no CLI. It is written only when git ignores every file it creates, and only
damage ever deletes it. `fcntl` and `sqlite3` are imported inside the functions so that loading it never
fails on a host that lacks them.
"""
import contextlib
import hashlib
import json
import os
import time

#: How long to wait for the lock file or a locked store before building in memory.
BUSY_SECONDS = 30
SCHEMA_VERSION = 1
COLUMNS = {"facts": ["hash", "kind", "fingerprint", "python", "payload", "payload_sha256", "seen"],
           "meta": ["key", "value"]}
STORE_REL = ".sdlc/state/graph"
STORE_FILES = ("facts.sqlite", "facts.sqlite-wal", "facts.sqlite-shm", "build.lock")
BATCH_ROWS = 200


class _StoreUnusable(Exception):
    """The store cannot be used this time; the build runs in memory. The text is the reason."""


def _lenient_text(raw):
    """A corrupt byte in a TEXT column makes that row a miss, not an error."""
    return raw.decode("utf-8", "replace")


def _is_damage(exc):
    """Only damage may delete a store. `OperationalError` (locked, busy, full, read-only, disk I/O)
    subclasses `DatabaseError`, so the type is compared exactly."""
    import sqlite3
    if isinstance(exc, sqlite3.OperationalError):
        text = str(exc)
        return "unsupported file format" in text or "Could not decode" in text
    return type(exc) is sqlite3.DatabaseError


#: A schema error that quotes a corrupt, non-UTF-8 name reaches Python as this instead of
#: `DatabaseError` (`text_factory` does not cover error messages). It is damage.
UNDECODABLE = UnicodeDecodeError


def _foreign_header(path):
    """True when the header names a file format version that does not exist. SQLite opens such a file
    read-only, which would otherwise look like a permission problem and never be rebuilt."""
    try:
        with open(path, "rb") as handle:
            head = handle.read(20)
    except OSError:
        return False
    return head[:16] == b"SQLite format 3\0" and len(head) == 20 and not {head[18], head[19]} <= {1, 2}


def _state(con):
    """'uninitialised', 'healthy' or 'damaged', for an open connection."""
    version = con.execute("PRAGMA user_version").fetchone()[0]
    tables = {row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if version == 0 and not tables:
        return "uninitialised"
    if con.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        return "damaged"
    if version != SCHEMA_VERSION:
        return "damaged"
    for table, columns in COLUMNS.items():
        if [row[1] for row in con.execute("PRAGMA table_info(%s)" % table)] != columns:
            return "damaged"
    return "healthy"


def _connect(path):
    import sqlite3
    con = sqlite3.connect(str(path), timeout=BUSY_SECONDS, isolation_level=None)
    con.text_factory = _lenient_text
    return con


def _flock(fd, how):
    """Take `how` on the lock file within BUSY_SECONDS."""
    import fcntl
    deadline = time.monotonic() + BUSY_SECONDS
    while True:
        try:
            fcntl.flock(fd, how | fcntl.LOCK_NB)
            return
        except OSError:
            if time.monotonic() >= deadline:
                raise _StoreUnusable("another build holds the store lock")
            time.sleep(0.05)


def _ignored(checkout):
    """True only if git ignores every file the store would create."""
    rels = ["%s/%s" % (STORE_REL, name) for name in STORE_FILES]
    return set(checkout.ignored(rels)) == set(rels)


def refusal(checkout):
    """Why the store may not be written, or None."""
    if not _ignored(checkout):
        return "%s is not ignored by git" % STORE_REL
    for name in STORE_FILES:            # a planted link would have the store written somewhere else
        if os.path.islink(checkout.main / STORE_REL / name):
            return "%s/%s is a symlink" % (STORE_REL, name)
    main = os.path.realpath(checkout.main)
    if not os.path.realpath(checkout.main / STORE_REL).startswith(main + os.sep):
        return "%s leads outside %s" % (STORE_REL, main)
    return None


class Store:
    """The facts table. Every open holds a shared lock on `build.lock`; only creation and rebuild hold
    it exclusively. Raises `_StoreUnusable` when it cannot be used."""

    def __init__(self, directory, well_formed):
        import sqlite3
        self.well_formed = well_formed
        self.path = directory / STORE_FILES[0]
        self.rebuilt = False
        self.con = self.lock = None
        self.pending, self.hits = [], []
        try:
            directory.mkdir(parents=True, exist_ok=True)
            self.lock = os.open(str(directory / "build.lock"), os.O_RDWR | os.O_CREAT, 0o644)
            self._open()
            self.seq = self._next_seq()
        except (OSError, sqlite3.Error, UNDECODABLE) as exc:
            self.close()
            raise _StoreUnusable(str(exc))
        except _StoreUnusable:
            self.close()
            raise

    def _inspect(self):
        """(state, connection): the connection is kept only for a healthy store."""
        import sqlite3
        if not self.path.exists():
            return "uninitialised", None
        if _foreign_header(self.path):
            return "damaged", None
        con = None
        try:
            con = _connect(self.path)
            state = _state(con)
        except UNDECODABLE:
            state = "damaged"
        except sqlite3.DatabaseError as exc:
            if not _is_damage(exc):
                raise
            state = "damaged"
        if state != "healthy" and con is not None:
            con.close()
            con = None
        return state, con

    def _open(self):
        import fcntl
        _flock(self.lock, fcntl.LOCK_SH)
        for _attempt in range(3):
            state, self.con = self._inspect()
            if state == "healthy":
                return
            # A lock conversion is not atomic: release, take it exclusively, and look again.
            fcntl.flock(self.lock, fcntl.LOCK_UN)
            _flock(self.lock, fcntl.LOCK_EX)
            state, con = self._inspect()
            if con is not None:
                con.close()
            if state == "damaged":
                self._delete(*STORE_FILES[:3])
                self.rebuilt = True
            if state != "healthy":
                self._create()
            fcntl.flock(self.lock, fcntl.LOCK_UN)
            _flock(self.lock, fcntl.LOCK_SH)
        raise _StoreUnusable("the store could not be created")

    def _delete(self, *names):
        for name in names:
            with contextlib.suppress(FileNotFoundError):
                (self.path.parent / name).unlink()

    def _create(self):
        import sqlite3
        if not self.path.exists():
            self._delete(*STORE_FILES[1:3])     # a leftover log belongs to a database that is gone
        con = _connect(self.path)
        try:
            deadline = time.monotonic() + BUSY_SECONDS
            while True:                         # the switch to WAL can report "locked" without waiting
                try:
                    con.execute("PRAGMA journal_mode=WAL")
                    break
                except sqlite3.OperationalError:
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(0.05)
            con.execute("BEGIN IMMEDIATE")
            con.execute("CREATE TABLE facts(hash TEXT, kind TEXT, fingerprint TEXT, python TEXT, "
                        "payload BLOB, payload_sha256 TEXT, seen INTEGER, "
                        "PRIMARY KEY(hash, kind, fingerprint, python))")
            con.execute("CREATE TABLE meta(key TEXT PRIMARY KEY, value INTEGER)")
            con.execute("PRAGMA user_version=%d" % SCHEMA_VERSION)
            con.execute("COMMIT")
        finally:
            con.close()

    @contextlib.contextmanager
    def _write(self):
        self.con.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self.con.execute("ROLLBACK")
            raise
        self.con.execute("COMMIT")

    def _next_seq(self):
        with self._write():
            row = self.con.execute("SELECT value FROM meta WHERE key='seq'").fetchone()
            seq = (row[0] if row and isinstance(row[0], int) else 0) + 1
            self.con.execute("INSERT OR REPLACE INTO meta VALUES('seq', ?)", (seq,))
        return seq

    def get(self, key):
        """The cached facts for `key`; None when absent, or when its checksum or shape is wrong."""
        row = self.con.execute("SELECT payload, payload_sha256 FROM facts WHERE hash=? AND kind=? AND "
                               "fingerprint=? AND python=?", key).fetchone()
        if row is None or not isinstance(row[0], bytes) or hashlib.sha256(row[0]).hexdigest() != row[1]:
            return None
        try:
            facts = json.loads(row[0])
        except (ValueError, RecursionError):
            return None
        if not self.well_formed(key[1], facts):
            return None
        self.hits.append(key)
        return facts

    def put(self, key, facts):
        payload = json.dumps(facts, sort_keys=True, separators=(",", ":")).encode()
        self.pending.append(key + (payload, hashlib.sha256(payload).hexdigest(), self.seq))
        if len(self.pending) >= BATCH_ROWS:
            self.flush()

    def flush(self):
        if not (self.pending or self.hits):
            return
        with self._write():
            self.con.executemany("INSERT OR REPLACE INTO facts VALUES(?,?,?,?,?,?,?)", self.pending)
            self.con.executemany("UPDATE facts SET seen=%d WHERE hash=? AND kind=? AND fingerprint=? AND "
                                 "python=?" % self.seq, self.hits)
        self.pending, self.hits = [], []

    def prune(self, used):
        """Keep at most four times the rows this view used, dropping the least recently seen."""
        with self._write():
            rows = self.con.execute("SELECT count(*) FROM facts").fetchone()[0]
            if rows > 4 * used:
                self.con.execute("DELETE FROM facts WHERE rowid IN (SELECT rowid FROM facts ORDER BY seen, "
                                 "rowid LIMIT ?)", (rows - 4 * used,))

    def close(self):
        if self.con is not None:
            self.con.close()
            self.con = None
        if self.lock is not None:
            os.close(self.lock)
            self.lock = None


def open_store(checkout, well_formed):
    """(store, None), or (None, why the build runs in memory)."""
    why = refusal(checkout)
    if why:
        return None, why
    try:
        return Store(checkout.main / STORE_REL, well_formed), None
    except _StoreUnusable as exc:
        return None, str(exc)


def peek(store_dir):
    """(state, rows, note, connection, lock) of the store, creating nothing. The caller closes both."""
    import fcntl
    import sqlite3
    path = store_dir / STORE_FILES[0]
    try:
        lock = os.open(str(store_dir / "build.lock"), os.O_RDONLY)
    except OSError:
        lock = None
    immutable, note = True, ""
    if lock is not None:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            immutable = False
            try:
                fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except OSError:
                os.close(lock)
                return "locked", None, "", None, None
            # A reader of a WAL database creates these; while they are missing no build has it open.
            if not (store_dir / STORE_FILES[1]).exists() or not (store_dir / STORE_FILES[2]).exists():
                os.close(lock)
                return "locked", None, "", None, None
    wal = store_dir / STORE_FILES[1]
    pending = immutable and wal.exists() and wal.stat().st_size > 0
    if pending:
        note = " (a killed build left changes not yet folded in; the counts are lower bounds)"
    con = None
    try:
        con = sqlite3.connect(path.resolve().as_uri() + ("?mode=ro&immutable=1" if immutable else "?mode=ro"),
                              uri=True, timeout=BUSY_SECONDS, isolation_level=None)
        con.text_factory = _lenient_text
        state = _state(con)
        if state == "uninitialised" and pending:
            state = "ok"
        rows = con.execute("SELECT count(*) FROM facts").fetchone()[0] if state == "healthy" else 0
        state = "ok" if state == "healthy" else state
    except UNDECODABLE:
        state = "damaged"
        rows = None
    except sqlite3.DatabaseError as exc:
        state = "damaged" if _is_damage(exc) else "unreadable: %s" % exc
        rows = None
    return state, rows, note, con, lock
