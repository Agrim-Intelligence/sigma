#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Flag a pull request that changes agent or CI configuration (#2503).

Run by `.github/workflows/sensitive-paths.yml` from the default branch:

    GITHUB_REPOSITORY=owner/name PR_NUMBER=7 python3 -I tools/sensitive_paths.py

It lists the pull request's files over the API and, on a hit, posts or edits one comment naming them.
It reads file NAMES only: nothing from the pull request's head is checked out or run.

Exit 0: the whole list was read (hit or not). Exit 1: it was not (an API error, or a short listing), so
"no flag" is never claimed for a pull request that was not fully read.
"""

import html
import json
import os
import subprocess
import sys

MARKER = "<!-- sigma-sensitive-paths -->"
BOT = "github-actions[bot]"
NAMES = frozenset({"agents.md", "claude.md", "gemini.md", ".mcp.json"})
DIRECTORIES = frozenset({".claude", ".cursor", ".cursor-plugin", ".codex", ".gemini", ".vscode", "hooks"})
PER_PAGE = 100
MAX_FILE_PAGES = 30          # the files API stops at 3000
LINE_LIMIT = 1000
ELIDED = "[...]"
RENAMED = " -&gt; "
BODY_LIMIT = 60000           # a comment holds 65536
TIMEOUT_S = 60


def _matches(path):
    """Every listed entry `path` falls under, as (rule, entry) pairs."""
    segments = [segment.casefold() for segment in path.split("/")]
    found = [("name", segments[-1])] if segments[-1] in NAMES else []
    found += [("dir", segment) for segment in segments if segment in DIRECTORIES]
    if segments[:2] == [".github", "workflows"]:
        found.append(("workflows", ".github/workflows"))
    return found


def classify(path):
    """The rule `path` falls under (`name`, `dir`, `workflows`), or None."""
    found = _matches(path)
    return found[0][0] if found else None


def _escape(name):
    """A file name is attacker-chosen: one printable ASCII line, inert in HTML."""
    return html.escape(name.encode("unicode_escape").decode("ascii"))


def _fit(units, room):
    """As many whole units from the start of `units` as `room` characters hold."""
    kept = []
    for unit in units:
        room -= len(unit)
        if room < 0:
            break
        kept.append(unit)
    return kept


def _shorten(name, limit):
    """`name` escaped and, over `limit`, cut in the MIDDLE: the start and the basename both matter.

    Escaped one character at a time, so an entity or a backslash escape is never split.
    """
    units = [_escape(char) for char in name]
    if sum(map(len, units)) <= limit:
        return "".join(units)
    room = limit - len(ELIDED)
    start = _fit(units, room // 2)
    end = _fit(units[::-1], room - room // 2)[::-1]
    return "".join(start) + ELIDED + "".join(end)


def flagged(entries):
    """One display line per listed entry whose new or previous name is under a rule, removals included.

    The shortest line for each listed name or directory comes first, so long names cannot push every
    hit of another one past the comment's size limit.
    """
    hits = []
    for entry in entries:
        names = [name for name in (entry.get("previous_filename"), entry["filename"]) if name]
        matched = {match for name in names for match in _matches(name)}
        if matched:
            limit = (LINE_LIMIT - len(RENAMED) * (len(names) - 1)) // len(names)
            hits.append((RENAMED.join(_shorten(name, limit) for name in names), matched))
    first = set()
    for match in sorted({match for _, matched in hits for match in matched}):
        first.add(min((len(line), index) for index, (line, matched) in enumerate(hits) if match in matched)[1])
    order = sorted(range(len(hits)), key=lambda index: index not in first)
    return [hits[index][0] for index in order]


def render(lines, listed, changed):
    """The comment body: the hits, and whether the list behind them was complete."""
    body = [MARKER]
    if listed != changed:
        body.append("**The file list is incomplete, so this pull request was not fully checked** "
                    "(%d of %d files listed)." % (listed, changed))
    if lines:
        body.append("**This pull request changes agent or CI configuration.** "
                    "Read these files before merging. This flag blocks nothing.")
        body.append("<pre>")
        size = sum(len(part) + 1 for part in body)
        shown = 0
        for line in lines:
            if size + len(line) + 1 > BODY_LIMIT:
                break
            body.append(line)
            size += len(line) + 1
            shown += 1
        body.append("</pre>")
        if shown < len(lines):
            body.append("and %d more not shown" % (len(lines) - shown))
    elif listed == changed:
        body.append("No listed paths remain in this pull request.")
    return "\n".join(body)


class ApiError(Exception):
    pass


def _output(done):
    if done.returncode != 0:
        raise ApiError("gh exited %d" % done.returncode)
    return json.loads(done.stdout)


def _get(run, url):
    return _output(run(["gh", "api", url], capture_output=True, text=True, encoding="utf-8", timeout=TIMEOUT_S))


def _post(run, url, body):
    _output(run(["gh", "api", "--method", "POST", url, "--input", "-"], input=json.dumps({"body": body}),
                capture_output=True, text=True, encoding="utf-8", timeout=TIMEOUT_S))


def _patch(run, url, body):
    _output(run(["gh", "api", "--method", "PATCH", url, "--input", "-"], input=json.dumps({"body": body}),
                capture_output=True, text=True, encoding="utf-8", timeout=TIMEOUT_S))


def _files(run, repo, number):
    entries = []
    for page in range(1, MAX_FILE_PAGES + 1):
        rows = _get(run, "repos/%s/pulls/%d/files?per_page=%d&page=%d" % (repo, number, PER_PAGE, page))
        entries.extend(rows)
        if len(rows) < PER_PAGE:
            break
    return entries


def _own_comment(run, repo, number):
    """The oldest comment this workflow wrote, or None. Comments are listed oldest first."""
    page = 1
    while True:
        rows = _get(run, "repos/%s/issues/%d/comments?per_page=%d&page=%d" % (repo, number, PER_PAGE, page))
        for row in rows:
            if (row.get("body") or "").startswith(MARKER) and (row.get("user") or {}).get("login") == BOT:
                return row
        if len(rows) < PER_PAGE:
            return None
        page += 1


def check(run, repo, number, summary=None):
    changed = _get(run, "repos/%s/pulls/%d" % (repo, number))["changed_files"]
    entries = _files(run, repo, number)
    lines = flagged(entries)
    complete = len(entries) == changed
    for line in lines:
        # The runner reads `::` after leading whitespace and `##[` anywhere, so neither may survive.
        print("- " + line.replace("#", "\\x23"))
    comment = _own_comment(run, repo, number)
    if complete and not lines and comment is None:
        return 0
    body = render(lines, len(entries), changed)
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write(body + "\n")
    if comment is None:
        _post(run, "repos/%s/issues/%d/comments" % (repo, number), body)
    elif comment["body"].replace("\r\n", "\n") != body:
        _patch(run, "repos/%s/issues/comments/%d" % (repo, comment["id"]), body)
    if not complete:
        print("sensitive_paths: incomplete file list; the pull request was not fully checked", file=sys.stderr)
        return 1
    return 0


def main(env=None, run=subprocess.run):
    env = os.environ if env is None else env
    try:
        return check(run, env["GITHUB_REPOSITORY"], int(env["PR_NUMBER"]), env.get("GITHUB_STEP_SUMMARY"))
    except (ApiError, OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError) as error:
        # The type name only: an error's text can carry names from the pull request.
        print("sensitive_paths: %s; the pull request was not checked" % type(error).__name__, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
