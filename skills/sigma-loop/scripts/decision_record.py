"""Record writers' shared core (rulebook, slice 8 of story 988; library only; no main).

A human gesture (unpark, keep-parked, promote, ack) or the automatic sweep writes ONE decision record
to the repository's store (`decision_store`) and ONE attributed issue comment that carries the same
id. Everything here is inert unless `rulebook.records.enabled` is the JSON boolean true; a
caller whose gate is closed keeps its old code path and its old bytes.

Attribution is by gesture and `how` (`human` or `autonomous`), never by person: no login is read or
written. The comment's decision lines sit INSIDE the fenced span `blocker_scan.strip_unpark_qa`
removes, so free text such as "waiting on the sign-off, see an issue number" plants no blocker edge.
Posting goes through the source's own comment method (the existing gh helper path), so this module
adds no direct gh call site. A store failure never blocks the comment: the error is reported back.
"""
import datetime
import functools
import hashlib
import importlib.util
import json
import os
import pathlib
import posixpath
import re
import stat
import sys

_HERE = pathlib.Path(__file__).resolve().parent


def _load(name):
    spec = importlib.util.spec_from_file_location(name, _HERE / f"{name}.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m


decision_store = _load("decision_store")
blocker_scan = _load("blocker_scan")
qkind = _load("qkind")
ledger_pointer = _load("ledger_pointer")

#: gesture -> how. The sweep, the rulebook's auto approval (#1555), a park and what an agent records are
#: the autonomous writers. The kinds after `approve` (#2484) are only ever written by `note`.
GESTURES = {"unpark": "human", "keep-parked": "human", "promote": "human", "demote": "human",
            "ack": "human", "sweep": "autonomous", "approve": "autonomous"}
_LOG_ONLY = {"park": "autonomous", "failed": "autonomous", "waive": "autonomous", "agent": "autonomous",
             "rule-auto-approve": "autonomous"}
_LOG_ONLY.update(dict.fromkeys(("chain-answer", "chain-approve", "chain-arm", "chain-resume", "chain-stop",
                                "quality-waive", "accept-inline", "rule-approve", "rule-retire", "rule-reject",
                                "land-approve", "spend-approve", "footprint-allow", "goal-check-resolve"), "human"))
GESTURES.update(_LOG_ONLY)


def enabled(config):
    return decision_store.enabled(config)


def how_for(gesture):
    if gesture not in GESTURES:
        raise ValueError("unknown gesture %r" % (gesture,))
    return GESTURES[gesture]


def _scrubbed(text):
    """Secret-shape scrub on the FULL text (#1631): before any cut, so a key straddling the cut cannot
    survive as a fragment below a shape's minimum length. Idempotent."""
    return decision_store.scrub_record({"v": str(text or "")})[0]["v"]


def scrub_count(*texts):
    """Substitutions the scrub makes over the untruncated texts (apply reports this in its summary,
    since build now hands back an already-scrubbed record)."""
    return sum(decision_store.scrub_record({"v": str(t or "")})[1] for t in texts)


def _flat(text, limit=300):
    flat = " ".join(_scrubbed(text).split())
    return flat if len(flat) <= limit else flat[:limit - 1].rstrip() + "…"


#: The stated area of a record whose issue carries no `area:<x>` label: the whole repository.
REPO_AREA = "repo"


def area_of(labels):
    """The first `area:<x>` label's `<x>` in sorted order, else `repo`. Labels may be names or `{"name": ...}`."""
    found = []
    for label in (labels or []):
        name = label.get("name") if isinstance(label, dict) else label
        if isinstance(name, str) and name.startswith("area:") and name[5:].strip():
            found.append(name[5:].strip())
    return sorted(found)[0] if found else REPO_AREA


def build(gesture, goal, qkind_, choice, reason, how, rule_id=None, area=None, answer=None,
          origin=None, hardstop_class=None):
    """A plain record dict. An unusable kind reads `unknown`; an empty choice gets a placeholder."""
    rec = {"gesture": gesture,
           "qkind": qkind_ if qkind_ in qkind.QKINDS else "unknown",
           "choice": _flat(choice) or "(none recorded)",
           "reason": _flat(reason),
           "how": how,
           "issue": int(goal) if str(goal).isdigit() else (str(goal) if goal else None)}
    if rule_id:
        rec["rule_id"] = str(rule_id)
    if area:
        rec["area"] = str(area)
    if hardstop_class:                                  # #1498: a deny-list park is a hard stop for the applier
        rec["hardstop_class"] = str(hardstop_class)
    if answer:
        rec["answer"] = str(answer)
    if isinstance(origin, dict):
        rec["origin"] = dict(origin)
    return rec


def _fenced(rid, record, visibility):
    shown = decision_store.redact(record, visibility)
    parts = ["Decision record `%s`" % rid, "kind: %s" % shown.get("qkind"),
             "how: %s" % shown.get("how"), "gesture: %s" % shown.get("gesture")]
    if shown.get("rule_id"):
        parts.append("rule: %s" % shown["rule_id"])
    lines = ["- " + p for p in parts]
    for key in decision_store.FREE_TEXT:
        if shown.get(key):
            lines.append("- %s: %s" % (key, shown[key]))
    return "\n".join([blocker_scan.UNPARK_QA_START] + lines + [blocker_scan.UNPARK_QA_END])


def point(sdlc_dir, rid, record, config):
    """Hand a stored record to the ledger pointer writer (inert when its gate is closed). Never raises."""
    try:
        ledger_pointer.write_pointer(sdlc_dir, [(rid, record.get("qkind"), record.get("how"))], config)
    except Exception:                                   # noqa: BLE001 - a ledger problem never touches the gesture
        pass


_UNPARK = []


def _unpark():
    """The question bank's owner, loaded once. Lazy: unpark loads this module at import."""
    if not _UNPARK:
        _UNPARK.append(_load("unpark"))
    return _UNPARK[0]


def visibility(config):
    return decision_store._visibility(config)


#: Gestures that are not an answer to a park question: they never feed a pair's answers, its
#: majority, its draft or its level (F-10 by gesture; ack records are written as kind `unknown`).
NOT_PARK_ANSWERS = ("promote", "demote", "ack", "approve") + tuple(_LOG_ONLY)

#: Keys that are never a prediction and never agreement (M-06): a non-bank answer, an unclassified kind.
UNLEARNABLE_KEYS = ("free", "unknown")


def is_park_answer(rec):
    """True for a record that answers a park once: not a promote/demote/ack gesture, not a repeat of
    an answer already counted for the same (issue, park)."""
    return (isinstance(rec, dict) and rec.get("gesture") not in NOT_PARK_ANSWERS
            and not rec.get("repeat"))


def key_of(rec):
    """The one comparison key of a record: `answer` (the route option, F-01), else the `reason` when
    it names a bank option of the record's kind (M-07, records made before `answer` existed), else
    `choice`. None when none is usable text."""
    if not isinstance(rec, dict):
        return None
    ans = rec.get("answer")
    if isinstance(ans, str) and ans:
        return ans
    kind = rec.get("qkind")
    reason = rec.get("reason")
    if isinstance(reason, str) and reason and isinstance(kind, str) and _unpark().route_slot(kind):
        opt = _unpark().bank_option(kind, reason)
        if opt:
            return opt
    ch = rec.get("choice")
    return ch if isinstance(ch, str) and ch else None


def answered_park(sdlc_dir, config, issue, park):
    """True when a counted human record already exists for (issue, park). Never raises."""
    try:
        return any(str(r.get("issue")) == str(issue) and r.get("park") == park and r.get("how") == "human"
                   and not r.get("repeat") for r in decision_store.list_by(sdlc_dir, config))
    except Exception:                                   # noqa: BLE001
        return False


def bank_key(kind, key):
    """True when `key` is publishable for `kind`: a bank option (route or closing answer)."""
    try:
        u = _unpark()
        return isinstance(key, str) and (u.bank_option(kind, key) is not None
                                         or key in [o for o in u.CLOSING_QUESTION["options"]])
    except Exception:                                   # noqa: BLE001
        return False


def _would_pick(sdlc_dir, record, config):
    """The option a sealed approved rule gives, else the unique most common earlier human choice of
    the same kind and area once `l1_min_answers` of them exist, else None."""
    au, rb = _load("autonomy"), _load("rulebook")
    kind, area = record.get("qkind"), record.get("area") or REPO_AREA
    m = rb.match(kind, area, None, rb.load(sdlc_dir, config), config) if rb.enabled(config) else None
    if m:
        return m.option
    if kind == "unknown":
        return None
    earlier = [key_of(r) for r in decision_store.list_by(sdlc_dir, config, qkind=kind)
               if r.get("how") == "human" and (r.get("area") or REPO_AREA) == area and is_park_answer(r)
               and key_of(r) and key_of(r) not in UNLEARNABLE_KEYS]
    if len(earlier) < au._pair_settings(sdlc_dir, kind, area, config)[0]["l1_min_answers"]:
        return None
    counts = {}
    for c in earlier:
        counts[c] = counts.get(c, 0) + 1
    top = sorted(counts.values(), reverse=True)
    if len(top) > 1 and top[0] == top[1]:
        return None
    return max(counts, key=counts.get)


def _safe(fn, *args):
    try:
        return fn(*args)
    except Exception:                                   # noqa: BLE001 - the watch is best-effort
        return None


def would_for(sdlc_dir, record, config):
    """What the rulebook or the earlier human answers would have chosen for this record, or None.
    Call BEFORE the record is appended so the answer is not in its own majority. Skipped (None) for a
    non-human record, closed autonomy, or a promote/demote/ack gesture. On public visibility the
    comparison is written only when both sides are bank options (M-13). Best-effort: never raises."""
    try:
        if (record.get("how") != "human" or not _load("autonomy").enabled(config)
                or record.get("gesture") in NOT_PARK_ANSWERS):
            return None
        return _would_pick(sdlc_dir, record, config)
    except Exception:                                   # noqa: BLE001 - a watch problem never touches the gesture
        return None


def record_comparison(sdlc_dir, record, would, config):
    """AFTER a successful append: write what `would` chose next to what the person chose. Never raises."""
    try:
        if would is None or record.get("repeat") or record.get("gesture") in NOT_PARK_ANSWERS:
            return
        actual = key_of(record)
        if visibility(config) == "public" and not (bank_key(record.get("qkind"), actual)
                                                   and bank_key(record.get("qkind"), would)):
            return                                      # M-13: public only ever carries enumerated keys
        _load("autonomy").record_watch(sdlc_dir, record.get("qkind"), record.get("area") or REPO_AREA,
                                       would, actual, config, shown=bool(record.get("shown")))
    except Exception:                                   # noqa: BLE001
        pass


def write_all(sdlc_dir, record, config, source, text="", poster=None):
    """Store record first, then the comment (`text` followed by the fenced decision span).

    Returns `{"id", "error", "commented"}`. Closed gate: nothing is written or posted. A store error
    leaves `id` None and the text of the error in `error`; the comment is still posted."""
    out = {"id": None, "error": None, "commented": False}
    if not enabled(config):
        return out
    try:
        would = None if record.get("repeat") else _safe(would_for, sdlc_dir, record, config)
        out["id"] = decision_store.append(sdlc_dir, record, config)
        point(sdlc_dir, out["id"], record, config)
        if out["id"]:
            _safe(record_comparison, sdlc_dir, record, would, config)
            if record.get("how") == "human":            # #1313: commit only, best effort
                res = _safe(decision_store.publish, sdlc_dir, config)
                if isinstance(res, dict) and res.get("reason") == "default-branch":   # #1947
                    print("decision records not committed on the default branch; to keep them: %s"
                          % res.get("command"), file=sys.stderr)
    except Exception as exc:                            # noqa: BLE001 - reported, never raised
        out["error"] = "decision record not stored: %s" % exc
    rid = out["id"] or "(not stored)"
    body = ((text.rstrip() + "\n\n") if text else "") + _fenced(rid, record,
                                                              decision_store._visibility(config))
    number = record.get("issue")
    try:
        (poster or source._issue_comment)(number, body)
        out["commented"] = True
    except Exception as exc:                            # noqa: BLE001 - audit trail is best-effort
        out["error"] = (out["error"] + "; " if out["error"] else "") + "comment not posted: %s" % exc
    return out


# --- #2484: the local record of every choice -----------------------------------------------------
# One exclusive file per choice under the MAIN checkout's ignored `state/`, marked `learn: false`.
# No comment, commit, ledger pointer, lock, network or `gh`. Its switch is `decision_log.enabled`,
# read here from that checkout's own config.json so no caller can override it; on when absent.

OUTBOX = ("state", "decision-outbox")


def _primary(sdlc_dir):
    """The `.sdlc` of the main checkout for `sdlc_dir`. Raises when a worktree's owner cannot be told:
    unlike `decisions.owning_sdlc` it never falls back to the worktree, which is removed with its records."""
    sdlc = os.path.abspath(str(sdlc_dir))               # also drops a trailing slash
    parent = os.path.dirname(sdlc)
    dotgit = os.path.join(parent, ".git")
    if os.path.basename(sdlc) != ".sdlc" or not os.path.lexists(dotgit) or os.path.isdir(dotgit):
        return sdlc
    out = _load("decisions")._git(parent, ["rev-parse", "--git-dir", "--git-common-dir"])
    git_dir, common = (os.path.realpath(os.path.join(parent, line))
                       for line in out.decode("utf-8", "replace").splitlines())
    if git_dir == common:                               # submodule or separate git dir: its own checkout
        return sdlc
    if os.path.basename(common) != ".git":
        raise ValueError("the main checkout of %s cannot be told (its git directory is %s)" % (parent, common))
    return os.path.join(os.path.dirname(common), ".sdlc")


def _log_on(primary):
    """`decision_log.enabled`: an absent file, key or block records; anything unreadable or odd does not."""
    path = os.path.join(primary, "config.json")
    if not os.path.lexists(path):
        return True
    try:
        config = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return False
    if not isinstance(config, dict):
        return False
    block = config.get("decision_log", {})
    return isinstance(block, dict) and block.get("enabled", True) is True


def note(sdlc_dir, record):
    """Write `record` to the outbox. -> `{"id", "error"}`; both None when nothing is to be written.
    Never raises: a choice that cannot be logged is reported and the gesture stands."""
    try:
        primary = _primary(sdlc_dir)
        if not os.path.isdir(primary) or not _log_on(primary):
            return {"id": None, "error": None}          # never create `.sdlc` in an uninitialised folder
        folder = os.path.join(primary, *OUTBOX)
        if os.path.islink(os.path.join(primary, OUTBOX[0])) or os.path.islink(folder):
            raise ValueError("%s is behind a symbolic link" % folder)
        problems = decision_store.validate(record)
        if problems:
            raise ValueError("; ".join(problems))
        body = decision_store.scrub_record(record)[0]
        if isinstance(body.get("issue"), str):          # `scrub_record` skips this key
            body["issue"] = _scrubbed(body["issue"])
        rid = decision_store.new_id()
        body.update(id=rid, time=datetime.datetime.now(datetime.timezone.utc).isoformat(), learn=False)
        decision_store.write_new(folder, rid, body)
        return {"id": rid, "error": None}
    except Exception as exc:                            # noqa: BLE001 - reported, never raised
        return {"id": None, "error": "decision not logged: %s" % exc}


def log(sdlc_dir, gesture, goal, choice, reason="", kind="unknown", area=None, report=True):
    """`build` then `note` for one gesture. With `report` the error goes to stderr. Never raises."""
    try:
        out = note(sdlc_dir, build(gesture, goal, kind, choice, reason, how_for(gesture), area=area))
    except Exception as exc:                            # noqa: BLE001 - reported, never raised
        out = {"id": None, "error": "decision not logged: %s" % exc}
    if report and out["error"]:
        print(out["error"], file=sys.stderr)
    return out


def outbox_status(sdlc_dir):
    """`(switch on, unsent count, age of the oldest in days or None)`. Lists the folder once."""
    try:
        primary = _primary(sdlc_dir)
    except Exception:                                   # noqa: BLE001 - cannot tell: report nothing on
        return False, 0, None
    try:
        names = [n for n in os.listdir(os.path.join(primary, *OUTBOX)) if n.endswith(".json")]
    except OSError:
        names = []
    times = [t for t in (decision_store._id_time(n) for n in names) if t]
    oldest = (datetime.datetime.now(datetime.timezone.utc) - min(times)).total_seconds() / 86400 if times else None
    return _log_on(primary), len(names), oldest


#: #2485: the gestures by which a person decides what a goal does; `agent` is what an agent records.
PERSON_DECISIONS = ("unpark", "keep-parked", "chain-answer")


def human_records(sdlc_dir, config):
    """#2485: (records, errors): the outbox and, with `rulebook.records` on, the store. A record is kept when a
    person decided it (`how` human and a PERSON_DECISIONS gesture) or an agent recorded it (gesture `agent`).
    A missing outbox or store reads as empty; what exists and cannot be read is named in `errors`."""
    found, errors = {}, []
    try:
        folder = os.path.join(_primary(sdlc_dir), *OUTBOX)
        for name in sorted(os.listdir(folder)) if os.path.lexists(folder) else ():
            if not name.endswith(".json"):
                continue
            try:
                record = json.loads(pathlib.Path(folder, name).read_text(encoding="utf-8"))
                found[str(record["id"])] = record
            except (OSError, ValueError, KeyError, TypeError) as exc:
                errors.append("%s: %s" % (name, type(exc).__name__))
    except Exception as exc:                            # noqa: BLE001 - said by the caller
        errors.append("decision log: %s" % exc)
    try:
        for record in decision_store.list_by(sdlc_dir, config):
            found.setdefault(str(record.get("id")), record)
    except Exception as exc:                            # noqa: BLE001 - said by the caller
        errors.append("decision store: %s" % exc)
    return [r for r in found.values()
            if (r.get("gesture") in PERSON_DECISIONS if r.get("how") == "human" else r.get("gesture") == "agent")], errors


# --- #2490: every goal decision, for the local graph and its link check -----------------------------
# Reads files only: no write, lock, network or `gh`, and nothing depends on a switch being on. A record's own text
# (`choice`, `reason`, a raw `issue`, an odd file name) is never put in a record, a fault or a message returned here.

RECORD_KIND = "GoalDecision"
RECORD_CAP = 1024 * 1024                                # one loose record; a yearly archive has the caller's bound
_RECORD_ID = re.compile(r"[0-9]{8}T[0-9]{6}-[0-9a-f]{8}")               # what `decision_store.new_id` writes
_ARCHIVE = re.compile(r"archive-[0-9]{4}\.json")
_ISSUE_NUMBER = re.compile(r"#?([1-9][0-9]{0,8})")
_LOCAL_GOAL = r"[0-9]{4,}-[A-Za-z0-9_-]{1,80}"
_LOCAL_ISSUE = re.compile(r"(%s|0[0-9]{3,80})|(?:(?:.*/)?goals/)?(%s)\.md" % (_LOCAL_GOAL, _LOCAL_GOAL))
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


class CannotTell(Exception):
    """The goal decisions could not be read. Never to be read as "there are none"."""


class _Unread(Exception):
    """One file is not read as a record (clause 1); the text says why."""


class _OverCap(Exception):
    """A regular file is larger than the bytes the caller allows."""


@functools.lru_cache(maxsize=None)
def _decisions():
    """The owner of the fault shape, loaded once. Lazy: `decisions` loads this module too."""
    return _load("decisions")


def store_folder(main_sdlc):
    """The tracked store's folder, relative to a checkout. `main_sdlc` is the MAIN checkout's `.sdlc`, whose config
    names it; an absent config means the default."""
    path = os.path.join(str(main_sdlc), "config.json")
    config = {}
    if os.path.lexists(path):
        try:
            config = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError) as exc:
            raise CannotTell("config.json is not readable JSON (%s)" % type(exc).__name__)
        if not isinstance(config, dict):
            raise CannotTell("config.json is not a JSON object")
    return ".sdlc/" + decision_store.settings(config)["store_dir"]


def _is_record_file(name):
    return name.endswith(".json") and not name.startswith("_")


def _names(sdlc, folder):
    """The record file names in `folder` (`.sdlc/...`) of the checkout holding `sdlc`; none where it does not exist."""
    here = str(sdlc)
    for part in folder.split("/")[1:]:
        here = os.path.join(here, part)
        if os.path.islink(here):
            raise CannotTell("%s is behind a symbolic link" % folder)
    if not os.path.lexists(here):
        return []
    try:
        return sorted(name for name in os.listdir(here) if _is_record_file(name))
    except OSError as exc:
        raise CannotTell("%s cannot be listed (%s)" % (folder, exc.strerror or type(exc).__name__))


def _file_bytes(full, cap):
    """The bytes of the regular file `full`, at most `cap`; a link is not followed and a FIFO is not waited on."""
    try:
        if not stat.S_ISREG(os.lstat(full).st_mode):
            raise _Unread("not a regular file")
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
        with os.fdopen(os.open(full, flags), "rb") as handle:
            if os.fstat(handle.fileno()).st_size > cap:
                raise _OverCap()
            data = handle.read(cap + 1)
    except OSError as exc:
        raise _Unread("unreadable (%s)" % (exc.strerror or type(exc).__name__))
    if len(data) > cap:
        raise _OverCap()
    return data


def _json_object(data):
    """The JSON object in `data`, or None."""
    try:
        found = json.loads(data.decode("utf-8"))
    except (ValueError, RecursionError):
        return None
    return found if isinstance(found, dict) else None


def _goal_files(folders):
    """The local goal ids that have a goal file in any of `folders`."""
    found = set()
    for folder in folders:
        if os.path.lexists(str(folder)):
            try:
                found.update(name[:-3] for name in os.listdir(str(folder)) if name.endswith(".md"))
            except OSError as exc:
                raise CannotTell("the goals folder cannot be listed (%s)" % (exc.strerror or type(exc).__name__))
    return found


def named_goal(issue):
    """(usable, goal) for a stored `issue`. Writers store what they were given: a number, that number as text or
    `#12`, a local goal id, or a goal file. `goal` is text, or None for a repository-wide record."""
    if issue is None:
        return True, None
    if isinstance(issue, int):                          # a bool becomes "True", which names nothing
        issue = str(issue)
    if not isinstance(issue, str):
        return False, None
    number = _ISSUE_NUMBER.fullmatch(issue)
    if number:
        return True, number.group(1)
    local = _LOCAL_ISSUE.fullmatch(issue)
    return (True, local.group(1) or local.group(2)) if local else (False, None)


def _odd_key(value):
    """The `key` of a record with no record id: the file name without `.json`, or an archive entry's `id` (else the
    entry). `decision_store.archive` gives a folded entry its file name as id, so both forms have one key."""
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def _blank_record(path, file, rid, name, archived=False):
    """`path` is what is printed, `file` the real file, `key` what tells the record apart in another version of the
    store (the gate's comparison). `id` is None for a file whose own name is not shown."""
    return {"kind": RECORD_KIND, "path": path, "file": file, "id": rid, "name": name, "key": rid or name,
            "archived": archived, "unread": False, "unplaced": False, "how": None, "date": None, "goal": None,
            "blob": None}


class _Reader:
    """Collects records and faults; one record per id, the first one offered wins."""

    def __init__(self, goals_dirs, bound, blob_of):
        self.goals_dirs, self.bound, self.blob_of = goals_dirs, bound, blob_of
        self.records, self.faults, self.seen = [], [], set()
        self._cap = self._goals = None

    def _fault(self, one, clause, reason, why):
        one["unplaced"] = True
        one["unread"] = one["unread"] or clause == 1
        self.faults.append(_decisions()._fault(clause, reason, [one], why))

    def _add(self, one):
        self.records.append(one)
        return one

    def loose(self, folder, name, read):
        """One record per listed file, made before the file is opened so that no parser can lose one."""
        rid, file = name[:-len(".json")], posixpath.join(folder, name)
        known = _RECORD_ID.fullmatch(rid) is not None
        if known:
            if rid in self.seen:
                return
            self.seen.add(rid)
            one = self._add(_blank_record(file, file, rid, rid))
        else:                                           # the folder is hashed too: one name in two folders is two files
            code = hashlib.sha256(os.fsencode(file)).hexdigest()[:16]
            one = self._add(_blank_record("%s/<unrecognised:%s>" % (folder, code), file, None, code))
            one["key"] = _odd_key(rid)
        try:
            data = read(RECORD_CAP)
        except _Unread as exc:
            return self._fault(one, 1, "unread", "not read as a record: %s" % exc)
        except _OverCap:
            return self._fault(one, 1, "unread", "not read as a record: over the %d-byte read cap" % RECORD_CAP)
        one["blob"] = self.blob_of(data) if self.blob_of else None
        if not known:
            return self._fault(one, 1, "name", "not read as a record: the file is not named <record id>.json")
        body = _json_object(data)
        if body is None:
            return self._fault(one, 1, "unread", "not read as a record: not a JSON object")
        if body.get("id") != rid:
            return self._fault(one, 1, "id", "not read as a record: its id is not its file name")
        self._judge(one, body)

    def archive(self, folder, name, read):
        """The entries of one yearly archive, or one record for an archive that cannot be read."""
        file = posixpath.join(folder, name)
        if self._cap is None:
            self._cap = self.bound()
            if self._cap is None:
                raise CannotTell("no memory reading on this machine, so the yearly archives are not read")
        data = body = None
        why = 'not an archive: {"records": [...]}'
        try:
            data = read(self._cap)
        except _Unread as exc:
            why = str(exc)
        except _OverCap:
            raise CannotTell("%s is over what this machine's free memory allows (%d bytes)" % (file, self._cap))
        blob = self.blob_of(data) if self.blob_of and data is not None else None
        if data is not None:
            body = _json_object(data)
        entries = body.get("records") if body else None
        if not isinstance(entries, list):
            one = self._add(dict(_blank_record(file, file, name, name, True), blob=blob))
            return self._fault(one, 1, "archive", "not read as records: %s" % why)
        for index, entry in enumerate(entries):
            rid = entry.get("id") if isinstance(entry, dict) else None
            if isinstance(rid, str) and _RECORD_ID.fullmatch(rid):
                if rid not in self.seen:
                    self.seen.add(rid)
                    one = self._add(dict(_blank_record("%s/%s" % (file, rid), file, rid, rid, True), blob=blob))
                    self._judge(one, entry)
                continue
            where = "%s/file/%d" % (name, index)
            one = self._add(dict(_blank_record("%s/%s" % (folder, where), file, where, where, True), blob=blob))
            one["key"] = _odd_key(rid if isinstance(rid, str) else entry)       # a fold moves it to another index
            self._fault(one, 1, "entry", "not read as a record: not an object with a record id")

    def _judge(self, one, body):
        when = body.get("time")
        if isinstance(when, str) and _DATE.fullmatch(when[:10]):
            one["date"] = when[:10]
        if body.get("how") not in decision_store.HOW:
            return self._fault(one, 1, "how", "not read as a record: how is not one of %s"
                               % ", ".join(decision_store.HOW))
        one["how"] = body["how"]
        usable, goal = named_goal(body["issue"]) if "issue" in body else (False, None)
        if not usable:
            return self._fault(one, 2, "issue", "its issue names no goal and is not null")
        if goal is not None and not _ISSUE_NUMBER.fullmatch(goal):      # a GitHub number is never judged: no network
            if self._goals is None:
                self._goals = _goal_files(self.goals_dirs)
            if goal not in self._goals:
                return self._fault(one, 3, "goal", "it names a local goal that has no goal file")
        one["goal"] = goal

    def read(self, folder, names, reader, store):
        """`reader(name)` gives the `read(cap)` of one file. Only the tracked `store` has archives, after its loose
        files, the lowest year first."""
        archives = [name for name in names if store and _ARCHIVE.fullmatch(name)]
        for name in names:
            if name not in archives:
                self.loose(folder, name, reader(name))
        for name in archives:
            self.archive(folder, name, reader(name))


def report(main_sdlc, store_sdlc, goals_dirs, bound, digest=None, outbox=True):
    """Every goal decision as `decisions.LinkReport`: records, faults of clauses 1 to 3, a note.

    `main_sdlc` is the MAIN checkout's `.sdlc` (config and the local outbox; `outbox=False` leaves that out),
    `store_sdlc` the view's (the tracked store). `bound()` is the most bytes one yearly archive may have, or None when
    the machine's memory cannot be read; it is asked only when there is an archive. `digest(bytes)` fills `blob`.
    Cost: one read and one parse per record. Raises CannotTell only."""
    folder, local = store_folder(main_sdlc), posixpath.join(".sdlc", *OUTBOX)
    reader = _Reader(goals_dirs, bound, digest)
    places = [(folder, store_sdlc, True)] + ([(local, main_sdlc, False)] if outbox else [])
    try:
        for where, sdlc, store in places:
            base = os.path.join(str(sdlc), *where.split("/")[1:])
            reader.read(where, _names(sdlc, where),
                        lambda name, base=base: functools.partial(_file_bytes, os.path.join(base, name)), store)
    except (OSError, ValueError, RecursionError) as exc:
        raise CannotTell("the goal decisions could not be read (%s)" % type(exc).__name__)
    return _decisions().LinkReport(reader.records, reader.faults, "")


def store_faults_at(repo_root, ref, main_sdlc, goals_dirs, bound):
    """{(clause, record key)} of the tracked store committed at `ref`, so a gate can tell an old fault from a new one."""
    decisions, folder = _decisions(), store_folder(main_sdlc)
    listed = {}
    try:
        out = decisions._git(repo_root, ["ls-tree", "-l", "-z", "--full-tree", ref, "--", folder + "/"])
        for entry in out.split(b"\0"):
            if entry:
                meta, _, path = entry.partition(b"\t")
                name = os.fsdecode(path).rsplit("/", 1)[-1]
                if _is_record_file(name):
                    listed[name] = meta.split()                         # mode, type, object id, size
        small = [name for name, (mode, _type, _oid, size) in listed.items()
                 if mode.startswith(b"100") and int(size) <= RECORD_CAP]
        blobs = dict(zip(small, decisions._cat(repo_root, [listed[name][2].decode("ascii") for name in small])))

        def committed(name, cap):
            mode, _type, oid, size = listed[name]
            if not mode.startswith(b"100"):
                raise _Unread("not a regular file")
            if int(size) > cap:
                raise _OverCap()
            return blobs[name] if name in blobs else decisions._cat(repo_root, [oid.decode("ascii")])[0]

        reader = _Reader(goals_dirs, bound, None)
        reader.read(folder, sorted(listed), lambda name: functools.partial(committed, name), True)
    except (decisions.CannotTell, OSError, ValueError, RecursionError) as exc:
        raise CannotTell("the goal decisions at the merge base could not be read (%s)" % exc)
    key_of_path = {one["path"]: one["key"] for one in reader.records}
    return {(fault.clause, key_of_path[fault.paths[0]]) for fault in reader.faults}
