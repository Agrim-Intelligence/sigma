"""#544: hold a goal whose planned files or contracts overlap work already in flight.

A goal's FOOTPRINT is the last `## Footprint` section of its research dossier (`blast_radius:` paths and
`contracts:` names), plus, once it has commits, the files its branch actually changed. This module owns the
whole rule set: parse, match, record store, transport (one opt-in issue comment), order, shadow log and the
`report`/`baseline`/`allow` verbs. The callers are thin: the pick (`loop.py`), `phase_report.py start plan`
(through `phase_gate`), `work.py pr` and `work.py merge`, plus doctor.

Config `contention`: `mode` is `on` or `off` only when written exactly, anything else is `shadow` (log, never
hold); `share` is `comment` only when written exactly, anything else is `none` (nothing leaves this checkout);
`shared_files` defaults to `["CHANGELOG.md"]`.

A goal with no declared list is never held and never holds, whatever its diff says. Errors never stop a pick,
a phase or a merge: each is one stderr line naming what was not checked.

A goal is CLEARED once it has proceeded past `start plan` or has a PR. Order among goals that are past their
pick is (accepted, number); the record-less are last. At pick any overlap holds; at `start plan` a cleared or
earlier rival holds; at merge only a rival that is both cleared and earlier holds.

Usage:
  footprint.py report <sdlc_dir>
  footprint.py baseline <sdlc_dir> [--since YYYY-MM-DD]
  footprint.py allow <sdlc_dir> <goal> --with <other> --reason "<why>"
"""
import calendar
import functools
import importlib.util
import json
import pathlib
import re
import subprocess
import sys
import time

_HERE = pathlib.Path(__file__).resolve().parent


@functools.lru_cache(maxsize=None)
def _load(name, folder=None):
    """A sibling module, executed once per process: a pick asks for `work` and `waves` for every rival."""
    spec = importlib.util.spec_from_file_location(name, (folder or _HERE) / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


legacy = _load("legacy")
state = _load("state")

MARKER = "<!-- sigma:footprint -->"
_MARKER_RE = re.compile(r"<!--\s*%s:footprint\s*-->" % legacy.MARKER_PREFIX_RE)
_FENCE_RE = re.compile(r"```json[ \t]*\n(.*?)\n```", re.S)
_CONTRACT_RE = re.compile(r"[A-Za-z0-9_.:/-]{1,200}")
MAX_ENTRIES = 200
MAX_DOSSIER_BYTES = 1024 * 1024
MAX_COMMENT_CHARS = 60000
MAX_ENTRY_CHARS = 512           # a longer path from a comment is not one; these names are printed to an agent
_PLACEHOLDERS = ("none", "n/a", "-")
_warned = set()                 # `shared_files` entries already reported, so each is said once
STALE_SECONDS = 7 * 86400
PRUNE_SECONDS = 30 * 86400
ROTATE_BYTES = 1024 * 1024
DEFAULT_SHARED = ("CHANGELOG.md",)
TRUST_NOTE = ("footprint comments from authors other than OWNER, MEMBER or COLLABORATOR (including a bot token "
              "with no association) are ignored")
LOG = "contention-shadow.jsonl"
META = "contention-shadow.meta.json"


def _say(line):
    print("contention: " + line, file=sys.stderr)


def _name(stem):
    return "#" + stem if str(stem).isdigit() else str(stem)


# ------------------------------------------------------------------ settings, parse, match, order

def settings(config):
    block = config.get("contention") if isinstance(config, dict) else None
    block = block if isinstance(block, dict) else {}
    mode = block.get("mode")
    shared = block.get("shared_files", list(DEFAULT_SHARED))
    if not isinstance(shared, list):
        shared = list(DEFAULT_SHARED)
    return {"mode": mode if mode in ("on", "off") else "shadow",
            "share": "comment" if block.get("share") == "comment" else "none",
            "shared": [e for e in shared if isinstance(e, str) and e]}


def norm_path(path):
    """A path compared literally: only a leading `./` and a trailing `/` go."""
    while path.startswith("./"):
        path = path[2:]
    return path.rstrip("/")


def _reject_path(entry):
    if ".." in entry.split("/"):
        return "`..` in %r" % entry
    if entry.startswith("/"):
        return "absolute path %r" % entry
    if any(c.isspace() for c in entry):
        return "space in %r" % entry
    if "*" in entry or "?" in entry:
        return "glob in %r" % entry
    if norm_path(entry) in ("", "."):
        return "%r names the whole repository" % entry
    return ""


def _declared_entries(values):
    """Declared entries without surrounding backticks; `none`, `n/a` and `-` mean no entry."""
    bare = (v.strip().strip("`").strip() for v in values)
    return [v for v in bare if v and v.lower() not in _PLACEHOLDERS]


def section(text):
    """The lines of the LAST `## Footprint` section, or None when there is none."""
    lines = text.splitlines()
    starts = [i for i, l in enumerate(lines) if l.rstrip() == "## Footprint"]
    if not starts:
        return None
    out = []
    for line in lines[starts[-1] + 1:]:
        if line.startswith("## "):
            break
        out.append(line)
    return out


def _entries(lines):
    """(paths, contracts) as declared, before any entry is judged."""
    found = {"blast_radius": [], "contracts": []}
    key = None
    for line in lines:
        s = line.strip()
        if s.endswith(":") and s[:-1] in found:
            key = s[:-1]
        elif s.startswith("- ") and key:
            found[key].append(s[2:].strip())
    return _declared_entries(found["blast_radius"]), _declared_entries(found["contracts"])


def _reject_contract(entry):
    return "" if _CONTRACT_RE.fullmatch(entry) else "contract name %r" % entry


def parse_footprint(text):
    """-> (({"paths": [...], "contracts": [...]} or None), rejection or ""). The LAST `## Footprint` section.
    None with "" means no section or no entries; a rejection also means no declared list."""
    lines = section(text)
    if lines is None:
        return None, ""
    paths, contracts = _entries(lines)
    if len(paths) + len(contracts) > MAX_ENTRIES:
        return None, "more than %d entries" % MAX_ENTRIES
    for why in [_reject_path(e) for e in paths] + [_reject_contract(e) for e in contracts]:
        if why:
            return None, why
    if not (paths or contracts):
        return None, ""
    return {"paths": paths, "contracts": contracts}, ""


def valid_footprint(text):
    """#2485: -> (footprint or None, reasons). `parse_footprint`'s rules, but a bad entry is dropped and named
    instead of rejecting the list, and over MAX_ENTRIES the first MAX_ENTRIES are kept."""
    lines = section(text)
    if lines is None:
        return None, []
    paths, contracts = _entries(lines)
    reasons = []
    if len(paths) + len(contracts) > MAX_ENTRIES:
        reasons.append("entries past %d" % MAX_ENTRIES)
        paths = paths[:MAX_ENTRIES]
        contracts = contracts[:MAX_ENTRIES - len(paths)]
    kept = []
    for entries, reject in ((paths, _reject_path), (contracts, _reject_contract)):
        reasons += [why for why in map(reject, entries) if why]
        kept.append([e for e in entries if not reject(e)])
    if not (kept[0] or kept[1]):
        return None, reasons
    return {"paths": kept[0], "contracts": kept[1]}, reasons


_ID_RE = re.compile(r"[A-Za-z0-9._-]{1,200}")


def parse_goal_lines(text):
    """#2485: {"outcome": str, "decisions": [id]} from the single `outcome:` and `decisions:` lines of the LAST
    `## Footprint` section. Never bullets, so an install without this reads nothing from them."""
    out = {"outcome": "", "decisions": []}
    for line in section(text) or ():
        key, colon, value = line.strip().partition(":")
        if colon and key == "outcome":
            out["outcome"] = value.strip()[:500]
        elif colon and key == "decisions":
            ids = [v.strip().strip("`") for v in value.split(",")]
            out["decisions"] = [v for v in ids if _ID_RE.fullmatch(v) and v.lower() not in _PLACEHOLDERS]
    return out


def filter_shared(paths, shared):
    """`paths`, normalised, minus the shared files: a file entry removes that path, a `dir/` entry every path
    at or under it. A broader declared parent is not removed. A `*`/`?` entry is ignored, and said so."""
    out = [norm_path(p) for p in paths]
    for raw in shared:
        if "*" in raw or "?" in raw:
            if raw not in _warned:
                _warned.add(raw)
                _say("shared_files entry %r ignored: globs are not supported" % raw)
            continue
        entry = norm_path(raw)
        if raw.endswith("/"):
            out = [p for p in out if not (p == entry or p.startswith(entry + "/"))]
        else:
            out = [p for p in out if p != entry]
    return [p for p in out if p]


def overlap(a, b, shared):
    """The item two footprints share (the deeper path, or a contract name), else None. Shared files are
    removed from paths only, never from contracts."""
    covers = _load("waves", _HERE.parent.parent / "sigma-orchestrate" / "scripts")._covers
    xs, ys = filter_shared(a["paths"], shared), filter_shared(b["paths"], shared)
    for x in xs:
        for y in ys:
            if covers(x, y):
                return y
            if covers(y, x):
                return x
    both = [c for c in a["contracts"] if c in set(b["contracts"])]
    return both[0] if both else None


def order_key(accepted, stem):
    """Lower goes first; a goal with no record (`accepted` None) is last."""
    s = str(stem)
    return (float("inf") if accepted is None else float(accepted),
            int(s) if s.isdigit() else float("inf"), s)


def rival_goes_first(rule, rival_cleared, rival_key, my_key):
    """`rule`: "pick" any overlap; "resume" an earlier rival; "plan" a cleared or earlier one;
    "merge" a rival that is both cleared and earlier."""
    earlier = rival_key < my_key
    if rule == "pick":
        return True
    if rule == "resume":
        return earlier
    if rule == "plan":
        return rival_cleared or earlier
    return rival_cleared and earlier


# ------------------------------------------------------------------ record store

def _work():
    return _load("work")


def _stem(goal):
    return _work().stem(goal)


def _store(sdlc):
    return pathlib.Path(sdlc) / "state" / "footprints"


def _no_link(sdlc, path):
    """#708: refuse a committed symlink before writing or deleting at `path`. Needed here because
    `phase_report.py start plan` reaches these writers with no entry guard of its own."""
    state.refuse_symlinks(sdlc, path.relative_to(pathlib.Path(sdlc)), create_parents=True)


def _record_file(sdlc, goal):
    stem = _stem(goal)
    reason = state.unsafe_goal_reason(stem)
    if reason:
        raise ValueError("unsafe goal %r: %s" % (goal, reason))
    return _store(sdlc) / (stem + ".json")


def load_record(sdlc, goal):
    try:
        rec = json.loads(_record_file(sdlc, goal).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        _say("could not read the record of %s: %s" % (goal, exc))
        return {}
    return rec if isinstance(rec, dict) else {}


def save_record(sdlc, goal, rec):
    path = _record_file(sdlc, goal)
    _no_link(sdlc, path)
    path.parent.mkdir(parents=True, exist_ok=True)
    rec["touched"] = time.time()
    state.atomic_write_text(path, json.dumps(rec, sort_keys=True) + "\n")


def _prune(sdlc, keep, now):
    _no_link(sdlc, _store(sdlc))
    for path in _store(sdlc).glob("*.json"):
        try:
            if path.stem not in keep and now - path.stat().st_mtime > PRUNE_SECONDS:
                path.unlink()
        except OSError:
            continue


def _work_record(sdlc, goal):
    try:
        return json.loads(_work().record_path(sdlc, goal).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


# ------------------------------------------------------------------ dossier

def _dossier(sdlc, goal):
    """The research dossier `review_context.phase_doc_file` resolves; among slugged names of a numbered
    goal, the newest that has a `## Footprint` section."""
    first = _load("review_context").phase_doc_file(sdlc, goal, "research")
    stem = _stem(goal)
    if first is None or not stem.isdigit() or first.name == stem + ".md":
        return first
    others = sorted((pathlib.Path(sdlc) / "research").glob(stem + "-*.md"),
                    key=lambda p: p.stat().st_mtime, reverse=True)
    for path in others:
        with open(path, encoding="utf-8", errors="replace") as fh:
            if any(l.rstrip() == "## Footprint" for l in fh.read(MAX_DOSSIER_BYTES).splitlines()):
                return path
    return first


def declared(sdlc, goal):
    """The goal's declared list from its local dossier, or None."""
    path = _dossier(sdlc, goal)
    if path is None:
        return None
    if path.stat().st_size > MAX_DOSSIER_BYTES:
        _say("no declared list for %s: %s is over 1 MiB" % (goal, path.name))
        return None
    found, why = parse_footprint(path.read_text(encoding="utf-8", errors="replace"))
    if why:
        _say("no declared list for %s: %s in %s" % (goal, why, path.name))
    return found


# ------------------------------------------------------------------ transport: one issue comment

def _epoch(stamp):
    try:
        return float(calendar.timegm(time.strptime(str(stamp)[:19], "%Y-%m-%dT%H:%M:%S")))
    except (ValueError, TypeError):
        return None


def _numeric_id(comment):
    cid = comment.get("databaseId")
    if isinstance(cid, int) and not isinstance(cid, bool):
        return cid
    m = re.search(r"issuecomment-(\d+)", str(comment.get("url") or ""))
    return int(m.group(1)) if m else None


def _strings(value):
    return [v for v in value if isinstance(v, str)] if isinstance(value, list) else []


def _printable(values):
    """Entries safe to print on one line: no control or line-break characters, and not over the cap."""
    return [v for v in values if len(v) <= MAX_ENTRY_CHARS and v.isprintable()]


def read_comment(source, goal):
    """The goal's footprint comment from a TRUSTED author, parsed, or None. Raises when it cannot be read."""
    for c in source.fetch_comments_strict(goal)["comments"]:
        body = c.get("body") or ""
        if not _MARKER_RE.search(body):
            continue
        fence = _FENCE_RE.search(body)
        try:
            block = json.loads(fence.group(1)) if fence else None
        except ValueError:
            block = None
        if not isinstance(block, dict):
            _say("the footprint comment on %s is not readable; ignored" % _name(_stem(goal)))
            continue
        accepted = block["accepted"] if "accepted" in block else _epoch(c.get("createdAt"))
        contracts = _declared_entries(_strings(block.get("contracts")))
        return {"paths": _printable(_declared_entries(_strings(block.get("blast_radius")))),
                "contracts": [c for c in contracts if _CONTRACT_RE.fullmatch(c)],
                "diff": _printable(_strings(block.get("diff"))), "cleared": block.get("cleared") is True,
                "accepted": accepted if isinstance(accepted, (int, float)) else None,
                "id": _numeric_id(c)}
    return None


def _render(block):
    def body():
        return ("%s\nPlanned files and contracts of this goal, kept by Sigma and edited in place.\n"
                "```json\n%s\n```\n" % (MARKER, json.dumps(block, indent=1, sort_keys=True)))

    text = body()
    while len(text) > MAX_COMMENT_CHARS and any("/" in p.rstrip("/") for p in block["diff"]):
        block["diff"] = sorted({p.rstrip("/").rsplit("/", 1)[0] + "/" if "/" in p.rstrip("/") else p
                                for p in block["diff"]})
        text = body()
    return text


def _publish(cfg, source, goal, rec, existing):
    """Post or edit the goal's footprint comment from `rec`. Sets `rec["comment_id"]` and, on a first post,
    the server's `createdAt` as `accepted`. -> False when no comment id is known afterwards, so a caller must
    not publish again (that could post a duplicate). Never raises."""
    if cfg["share"] != "comment" or not hasattr(source, "footprint_comment"):
        return False
    try:
        # The id just read wins over the stored one. With none read, the stored id is still tried: a comment
        # the trust filter hides must be edited, not duplicated; a deleted one answers 404 below.
        cid = (existing or {}).get("id") or rec.get("comment_id")
        if existing is not None and cid is None:
            _say("the footprint comment on %s has no numeric id: not updated" % _name(_stem(goal)))
            return False
        block = {"blast_radius": rec.get("paths", []), "contracts": rec.get("contracts", []),
                 "diff": rec.get("diff", []), "cleared": bool(rec.get("cleared"))}
        first = cid is None
        if not first:
            block["accepted"] = rec.get("accepted")
        try:
            reply = source.footprint_comment(goal, _render(block), cid)
        except Exception as exc:
            if cid is None or getattr(exc, "status", None) != 404:
                raise
            rec.pop("comment_id", None)         # deleted: post it again, `accepted` kept
            cid = None
            reply = source.footprint_comment(goal, _render(block), None)
        if not reply:
            return False
        if reply.get("id") or cid:
            rec["comment_id"] = reply.get("id") or cid
        if first and _epoch(reply.get("createdAt")) is not None:
            rec["accepted"] = _epoch(reply["createdAt"])
    except Exception as exc:                    # noqa: BLE001 - sharing never stops work
        _say("could not publish the footprint of %s: %s" % (_name(_stem(goal)), exc))
    return rec.get("comment_id") is not None


def _comment_for_pick(sdlc, source, goal, updated, cache):
    """`read_comment` behind a cache keyed on the issue's `updatedAt`. Only the pick may use it."""
    path = _store(sdlc) / "_comments.cache"
    if "comments" not in cache:
        try:
            cache["comments"] = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cache["comments"] = {}
    stem = _stem(goal)
    hit = cache["comments"].get(stem)
    if updated is not None and isinstance(hit, dict) and hit.get("updated") == updated:
        return hit.get("data")
    data = read_comment(source, goal)
    if updated is not None:
        cache["comments"][stem] = {"updated": updated, "data": data}
        keep = {_stem(row["goal"]) for row in cache.get("listed", ())} | {stem}
        cache["comments"] = {k: v for k, v in cache["comments"].items() if k in keep}   # bounded by in flight
        _no_link(sdlc, path)
        path.parent.mkdir(parents=True, exist_ok=True)
        state.atomic_write_text(path, json.dumps(cache["comments"]))
    return data


# ------------------------------------------------------------------ in flight

def _source(sdlc, config):
    return _load("sources").get_source(sdlc, config)


def _awaiting(sdlc):
    return {_stem(g): g for g in _work().awaiting_merge_goals(sdlc)}


def _in_flight(sdlc, source, session_goals, cache):
    """{stem: {"ref", "body", "updated", "awaiting"}}: the source's in-progress goals, this session's
    in-flight goals and the local awaiting-merge records."""
    if "listed" not in cache:
        rows, truncated = source.list_in_flight()
        if truncated:
            _say("not all in-flight goals were checked: the list is capped at %d" % len(rows))
        cache["listed"] = rows
    out = {}
    for row in cache["listed"]:
        out[_stem(row["goal"])] = {"ref": row["goal"], "body": row.get("body") or "",
                                   "updated": _epoch(row.get("updatedAt")), "awaiting": False, "listed": True}
    extra = {"body": "", "updated": None, "awaiting": False, "listed": False}
    for goal in session_goals:
        out.setdefault(_stem(goal), dict(extra, ref=goal))
    for stem, goal in _awaiting(sdlc).items():
        out.setdefault(stem, dict(extra, ref=goal))
        out[stem]["awaiting"] = True
    return out


def _rival(sdlc, cfg, source, stem, row, cache, cached, read=None):
    """What is known about one in-flight goal, or None when it has no declared list."""
    goal = row["ref"]
    rec = load_record(sdlc, goal)
    comment = None
    if cfg["share"] == "comment" and hasattr(source, "fetch_comments_strict"):
        try:
            comment = (_comment_for_pick(sdlc, source, goal, row["updated"], cache) if cached
                       else read_comment(source, goal))
        except Exception as exc:                # noqa: BLE001
            _say("could not read the footprint comment of %s: %s" % (_name(stem), exc))
    local = (read or declared)(sdlc, goal)
    if local is None and comment and (comment["paths"] or comment["contracts"]):
        local = {"paths": comment["paths"], "contracts": comment["contracts"]}
    if local is None:
        return None
    diff = _strings(rec.get("diff")) + (comment["diff"] if comment else [])
    accepted = comment["accepted"] if comment else rec.get("accepted")
    cleared = comment["cleared"] if comment else rec.get("cleared") is True
    if _work_record(sdlc, goal).get("pr"):
        cleared = True
    updated = row["updated"]
    if not row["awaiting"] and updated is not None:
        if time.time() - max(updated, rec.get("changed", 0)) > STALE_SECONDS:
            _say("ignoring %s: its issue and footprint are unchanged for 7 days" % _name(stem))
            return None
    return {"stem": stem, "goal": goal, "fp": {"paths": local["paths"] + diff, "contracts": local["contracts"]},
            "cleared": cleared, "accepted": accepted, "body": row["body"], "awaiting": row["awaiting"]}


def _names_me(source, rival, stem):
    """Does the rival's issue or goal file carry a written `Blocked by` naming me?"""
    scan = _load("blocker_scan")
    text = rival["body"]
    if not text and str(rival["goal"]).endswith(".md"):
        try:
            text = pathlib.Path(rival["goal"]).read_text(encoding="utf-8")
        except OSError:
            return False
    if str(rival["goal"]).endswith(".md"):
        mine = {stem, str(int(m.group(0))) if (m := re.match(r"\d+", stem)) else stem}
        return any(r["ref"] in mine and r["kind"] != "foreign" for r in scan.extract_local_refs(text))
    return any(r["ref"] == stem for r in scan.extract_refs(text, self_ref=rival["stem"]))


def _judge(sdlc, cfg, source, goal, mine, rec, rule, cache, session_goals, cached):
    """[(rival, item)] for every rival that holds `goal` under `rule`, earliest first."""
    stem = _stem(goal)
    allowed = rec.get("allow") or {}
    rows = _in_flight(sdlc, source, session_goals, cache)
    holds = []
    my_key = order_key(rec.get("accepted"), stem)
    for other, row in rows.items():
        if other == stem or other in allowed:
            continue
        try:
            rival = _rival(sdlc, cfg, source, other, row, cache, cached)
        except Exception as exc:                # noqa: BLE001
            _say("could not check %s: %s" % (_name(other), exc))
            continue
        if rival is None:
            continue
        item = overlap(mine, rival["fp"], cfg["shared"])
        if item is None:
            continue
        key = order_key(rival["accepted"], other)
        if _names_me(source, rival, stem):
            if rival_goes_first("plan", rival["cleared"], key, my_key):
                _say("%s says it is blocked by %s, but the order puts %s first; %s is not held, a person "
                     "decides" % (_name(other), _name(stem), _name(other), _name(stem)))
            continue
        if rival_goes_first(rule, rival["cleared"], key, my_key):
            holds.append((key, rival, item))
    holds.sort(key=lambda h: h[0])
    return [(rival, item) for _, rival, item in holds]


# ------------------------------------------------------------------ shadow log

def _log(sdlc, stem, stage, holds, mode, now=None):
    now = time.time() if now is None else now
    try:
        d = pathlib.Path(sdlc) / "state"
        d.mkdir(parents=True, exist_ok=True)
        meta = d / META
        log = d / LOG
        for path in (meta, log):
            _no_link(sdlc, path)
        if not meta.exists():
            state.atomic_write_text(meta, json.dumps({"since": int(now)}) + "\n")
        try:
            if log.stat().st_size >= ROTATE_BYTES:
                log.replace(d / (LOG + ".1"))
        except FileNotFoundError:
            pass
        with open(log, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"t": int(now), "g": stem, "stage": stage, "mode": mode,
                                 "others": [r["stem"] for r, _ in holds],
                                 "items": [i for _, i in holds]}, sort_keys=True) + "\n")
    except Exception as exc:                    # noqa: BLE001
        _say("could not write the shadow log: %s" % exc)


def shadow_stats(sdlc, now=None):
    """None when there is no log, else checked picks (distinct goal and minute), would-be holds, days, since."""
    now = time.time() if now is None else now
    d = pathlib.Path(sdlc) / "state"
    recs = []
    for name in (LOG + ".1", LOG):
        try:
            with open(d / name, encoding="utf-8") as fh:
                for line in fh:
                    try:
                        r = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(r, dict) and isinstance(r.get("t"), int):
                        recs.append(r)
        except OSError:
            continue
    if not recs:
        return None
    try:
        since = int(json.loads((d / META).read_text(encoding="utf-8"))["since"])
    except (OSError, ValueError, KeyError, TypeError):
        since = min(r["t"] for r in recs)
    return {"checked": len({(r.get("g"), r["t"] // 60) for r in recs if r.get("stage") == "pick"}),
            "would": [r for r in recs if r.get("others")],
            "days": max(0, int((now - since) // 86400)), "since": since}


# ------------------------------------------------------------------ public seams

def _awaiting_hint(sdlc, rival):
    if not rival["awaiting"]:
        return ""
    return " (if the PR of %s has already merged, run `loop.py reconcile-merges %s` first)" % (
        _name(rival["stem"]), sdlc)


def _mine(sdlc, cfg, source, goal, rec, cached, updated, cache):
    """My declared list: the local dossier, else my own comment."""
    found = declared(sdlc, goal)
    if found is None and cfg["share"] == "comment" and hasattr(source, "fetch_comments_strict"):
        c = (_comment_for_pick(sdlc, source, goal, updated, cache) if cached else read_comment(source, goal))
        if c and (c["paths"] or c["contracts"]):
            found = {"paths": c["paths"], "contracts": c["contracts"]}
    return found


def pick_hold(sdlc, config, source, goal, cache, session_goals=()):
    """(rival stem, item, hint) when the pick must pass `goal` over, else None. Writes nothing to the
    source. `cache` is one dict for a whole pick or batch."""
    cfg = settings(config)
    if cfg["mode"] == "off":
        return None
    try:
        stem = _stem(goal)
        rec = load_record(sdlc, goal)
        mine = _mine(sdlc, cfg, source, goal, rec, True, None, cache)
        if mine is None:
            return None
        rows = _in_flight(sdlc, source, session_goals, cache)
        _prune(sdlc, set(rows) | {stem}, time.time())
        resume = stem in rows and (rows[stem]["listed"] or rows[stem]["awaiting"])
        rule = "pick"
        if resume:
            rule = "merge" if rec.get("cleared") else "resume"
            mine = {"paths": mine["paths"] + _strings(rec.get("diff")), "contracts": mine["contracts"]}
        holds = _judge(sdlc, cfg, source, goal, mine, rec, rule, cache, session_goals, True)
        _log(sdlc, stem, "pick", holds, cfg["mode"])
        if cfg["mode"] != "on" or not holds:
            return None
        rival, item = holds[0]
        return rival["stem"], item, _awaiting_hint(sdlc, rival)
    except Exception as exc:                    # noqa: BLE001
        _say("could not check %s at pick: %s" % (goal, exc))
        return None


def on_claim(sdlc, config, source, goal, resume=False):
    """A NEW claim (not a resume) forgets `cleared`, `accepted` and the diff list; `allow` pairs stay. The
    goal's footprint comment, when there is one, is edited the same way."""
    cfg = settings(config)
    if cfg["mode"] == "off" or resume:
        return
    try:
        old = load_record(sdlc, goal)
        existing = None
        if cfg["share"] == "comment" and hasattr(source, "fetch_comments_strict"):
            existing = read_comment(source, goal)
        if not old and existing is None:
            return
        rec = {"reset": True}
        if old.get("allow"):
            rec["allow"] = old["allow"]
        if old.get("comment_id"):
            rec["comment_id"] = old["comment_id"]
        if existing is not None:
            rec["paths"], rec["contracts"] = existing["paths"], existing["contracts"]
            rec["accepted"] = None
            _publish(cfg, source, goal, rec, existing)
        save_record(sdlc, goal, rec)
    except Exception as exc:                    # noqa: BLE001
        _say("could not reset the footprint of %s: %s" % (goal, exc))


def _write_mine(sdlc, goal, rec, mine, diff, cleared):
    """Update my record. `cleared` is only ever set, never taken back within a claim."""
    new = {"paths": mine["paths"], "contracts": mine["contracts"], "diff": diff}
    if any(rec.get(k) != v for k, v in new.items()):
        rec["changed"] = time.time()
    rec.update(new)
    rec["cleared"] = bool(rec.get("cleared")) or cleared
    if rec.get("accepted") is None:
        rec["accepted"] = time.time()
    save_record(sdlc, goal, rec)


def _fresh_comment(cfg, source, goal, rec):
    """My comment, read afresh, adopted into `rec` when this checkout has not reset the claim itself."""
    if cfg["share"] != "comment" or not hasattr(source, "fetch_comments_strict"):
        return None
    existing = read_comment(source, goal)
    if existing and not rec.get("reset"):
        if rec.get("accepted") is None:
            rec["accepted"] = existing["accepted"]
        if existing["cleared"]:
            rec["cleared"] = True
    return existing


def start_plan_refusal(sdlc, goal, config=None, source=None):
    """The text `phase_report.py start <goal> plan` refuses with, or None. In `shadow` it only logs."""
    try:
        config = state.load_config(sdlc) if config is None else config
        cfg = settings(config)
        if cfg["mode"] == "off":
            return None
        mine = declared(sdlc, goal)
        if mine is None:
            return None
        source = source or _source(sdlc, config)
        stem = _stem(goal)
        rec = load_record(sdlc, goal)
        existing = _fresh_comment(cfg, source, goal, rec)
        repeat = bool(rec.get("cleared") or _work_record(sdlc, goal).get("pr"))     # cleared: the merge rule
        _write_mine(sdlc, goal, rec, mine, _strings(rec.get("diff")), False)
        published = _publish(cfg, source, goal, rec, existing)      # publish FIRST, then read the rivals
        save_record(sdlc, goal, rec)
        holds = _judge(sdlc, cfg, source, goal, {"paths": mine["paths"] + rec["diff"],
                                                  "contracts": mine["contracts"]},
                       rec, "merge" if repeat else "plan", {}, (), False)
        _log(sdlc, stem, "plan", holds, cfg["mode"])
        if holds and cfg["mode"] == "on":
            rival, item = holds[0]
            other = _name(rival["stem"])
            text = ("held: shares %s with %s. Do not plan yet: run `loop.py release %s %s \"shares files with "
                    "%s\" --note \"Released after research: held for overlapping work\"`; in the loop, pick "
                    "another goal; under `--land`, end the run and run `--land %s` again after %s finishes"
                    % (item, other, sdlc, goal, other, goal, other))
            if item in mine["contracts"]:
                text += ". A contract is shared: redo research when you resume"
            return text + _awaiting_hint(sdlc, rival)
        rec["cleared"] = True
        save_record(sdlc, goal, rec)
        if published:
            _publish(cfg, source, goal, rec, existing)
            save_record(sdlc, goal, rec)
        return None
    except Exception as exc:                    # noqa: BLE001
        _say("could not check %s before planning: %s" % (goal, exc))
        return None


def changed_files(run, work_record):
    """The literal paths the goal branch changed against its base, `.sdlc/` dropped."""
    out = run(work_record["worktree"], ["git", "diff", "--name-only", "--no-renames", "-z",
                                        "%s/%s...HEAD" % (work_record["remote"], work_record["base"])])
    return [p for p in (out or "").split("\0") if p and not p.startswith(".sdlc/")]


def recheck(sdlc, config, goal, stage, work_record, run, source=None):
    """`work.py pr` (`stage="pr"`: warns, never blocks) and `work.py merge` (`stage="merge"`), with the files
    the branch really changed. -> the merge hold line, or None."""
    cfg = settings(config)
    if cfg["mode"] == "off":
        return None
    try:
        mine = declared(sdlc, goal)
        rec = load_record(sdlc, goal)
        if mine is None and rec.get("paths") is not None:
            mine = {"paths": rec["paths"], "contracts": rec.get("contracts", [])}
        if mine is None:
            return None
        source = source or _source(sdlc, config)
        stem = _stem(goal)
        try:
            diff = changed_files(run, work_record)
        except Exception as exc:                # noqa: BLE001
            _say("could not read the diff of %s; checking its declared list only: %s" % (goal, exc))
            diff = _strings(rec.get("diff"))
        existing = _fresh_comment(cfg, source, goal, rec)
        _write_mine(sdlc, goal, rec, mine, diff, stage == "pr" or bool(work_record.get("pr")))
        _publish(cfg, source, goal, rec, existing)
        save_record(sdlc, goal, rec)
        holds = _judge(sdlc, cfg, source, goal, {"paths": mine["paths"] + diff, "contracts": mine["contracts"]},
                       rec, "merge", {}, (), False)
        _log(sdlc, stem, stage, holds, cfg["mode"])
        if not holds or cfg["mode"] != "on":
            if stage == "merge" and rec.pop("held", None) is not None:
                save_record(sdlc, goal, rec)
            return None
        rival, item = holds[0]
        other = _name(rival["stem"])
        if stage == "pr":
            _say("warning: %s shares %s with %s; its merge will be held until %s finishes"
                 % (_name(stem), item, other, other) + _awaiting_hint(sdlc, rival))
            return None
        rec["held"] = {"with": rival["stem"], "item": item, "pr": str(work_record.get("pr"))}
        save_record(sdlc, goal, rec)
        return ("PR #%s opened — held: shares %s with %s; after %s finishes run %s%s"
                % (work_record.get("pr"), item, other, other, _merge_commands(sdlc, goal, rival["stem"]),
                   _awaiting_hint(sdlc, rival)))
    except Exception as exc:                    # noqa: BLE001
        _say("could not check %s at %s: %s" % (goal, stage, exc))
        return None


def _merge_commands(sdlc, goal, other):
    return ("loop.py verify %s %s then work.py merge %s %s, or footprint.py allow %s %s --with %s "
            "--reason \"...\"" % (sdlc, goal, sdlc, goal, sdlc, goal, other))


def held_prs(sdlc):
    """[(goal stem, record["held"])] for goals whose held PR is still open on record."""
    out = []
    for path in sorted(_store(sdlc).glob("*.json")):
        try:
            rec = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(rec, dict) and isinstance(rec.get("held"), dict) and _work_record(sdlc, path.stem).get("pr"):
            out.append((path.stem, rec["held"]))
    return out


def allow(sdlc, goal, other, reason):
    rec = load_record(sdlc, goal)
    rec.setdefault("allow", {})[_stem(other).lstrip("#")] = reason
    rec.pop("held", None)
    save_record(sdlc, goal, rec)
    _load("decision_record").log(sdlc, "footprint-allow", _stem(goal).lstrip("#"),
                                 "proceed beside #%s" % _stem(other).lstrip("#"), reason)


def baseline(sdlc, since=None):
    """(goals with an outcome, those parked or failed as a merge conflict) from the action log."""
    loop = _load("loop")
    goals, conflicts = set(), set()
    for path in sorted((pathlib.Path(sdlc) / "state" / "log").glob("*.jsonl")):
        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(row, dict) or row.get("kind") != "recorded":
                    continue
                if row.get("result") not in ("done", "parked", "failed"):
                    continue
                if since and str(row.get("ts") or "")[:10] < since:
                    continue
                goals.add(path.stem)
                if row["result"] != "done" and loop._reason_class(row.get("detail")) == "merge_conflict":
                    conflicts.add(path.stem)
    return len(goals), len(conflicts)


def report_text(sdlc, config):
    cfg = settings(config)
    lines = ["mode: %s, share: %s" % (cfg["mode"], cfg["share"])]
    if cfg["share"] != "comment":
        lines.append("share is none: this covers this checkout only")
    else:
        lines.append("note: " + TRUST_NOTE)
    st = shadow_stats(sdlc)
    if st is None:
        lines.append("no checks logged yet")
    else:
        lines.append("checked picks: %d, would-be holds: %d, days: %d, first day: %s"
                     % (st["checked"], len(st["would"]), st["days"],
                        time.strftime("%Y-%m-%d", time.gmtime(st["since"]))))
        for r in st["would"][-20:]:
            lines.append("  %s at %s: %s" % (_name(str(r.get("g"))), r.get("stage"),
                                             ", ".join("shares %s with %s" % (i, _name(o))
                                                       for o, i in zip(r["others"], r["items"]))))
    for stem, held in held_prs(sdlc):
        lines.append("held PR #%s (%s): shares %s with %s; run %s"
                     % (held.get("pr"), _name(stem), held.get("item"), _name(held.get("with")),
                        _merge_commands(sdlc, stem, held.get("with"))))
    return "\n".join(lines)


def _flag(argv, name):
    return argv[argv.index(name) + 1] if name in argv and argv.index(name) + 1 < len(argv) else None


def main(argv):
    if "-h" in argv[1:] or "--help" in argv[1:]:
        print(__doc__)
        return 0
    if len(argv) >= 3 and argv[1] == "report":
        print(report_text(argv[2], state.load_config(argv[2])))
        return 0
    if len(argv) >= 3 and argv[1] == "baseline":
        total, conflicts = baseline(argv[2], _flag(argv, "--since"))
        if not total:
            print("no records")
        else:
            print("%d goals with an outcome, %d parked or failed on a merge conflict: %.1f per 100"
                  % (total, conflicts, 100.0 * conflicts / total))
        return 0
    if len(argv) >= 4 and argv[1] == "allow" and _flag(argv, "--with") and _flag(argv, "--reason"):
        goal = argv[3].lstrip("#")
        allow(argv[2], goal, _flag(argv, "--with"), _flag(argv, "--reason"))
        print("allowed: %s may proceed beside %s (this checkout, until the record is pruned)"
              % (goal, _flag(argv, "--with")))
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(state.guard_argv(sys.argv, "footprint.py") or main(sys.argv))     # #708
