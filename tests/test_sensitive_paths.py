"""#2503 — flag pull requests that change agent or CI configuration.

Expected names are literals here, never read from the module: removing a rule must not remove its case.
"""

import importlib.util
import json
import re
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "sensitive_paths.py"
WORKFLOW = ROOT / ".github" / "workflows" / "sensitive-paths.yml"
MARKER = "<!-- sigma-sensitive-paths -->"
BOT = "github-actions[bot]"


def _module():
    spec = importlib.util.spec_from_file_location("sensitive_paths", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Result:
    def __init__(self, stdout="", returncode=0):
        self.stdout, self.stderr, self.returncode = stdout, "boom ::error::x", returncode


class Gh:
    """Fake `run`: records each argv and input, answers by URL, and raises on any unexpected call."""

    def __init__(self, files=(), comments=(), changed=None, fail=None, pages=None):
        self.files = [f if isinstance(f, dict) else {"filename": f, "status": "modified"} for f in files]
        self.comments = list(comments)
        self.changed = len(self.files) if changed is None else changed
        self.fail, self.pages = fail, pages
        self.calls = []

    def __call__(self, argv, **kwargs):
        assert argv[:2] == ["gh", "api"] and kwargs.get("timeout"), argv
        method = argv[3] if argv[2] == "--method" else "GET"
        url = argv[4] if argv[2] == "--method" else argv[2]
        self.calls.append((method, url, kwargs.get("input")))
        if self.fail == method:
            return Result(returncode=1)
        if method == "POST" and url == "repos/o/r/issues/7/comments":
            return Result("{}")
        if method == "PATCH" and re.fullmatch(r"repos/o/r/issues/comments/\d+", url):
            return Result("{}")
        if method == "GET" and url == "repos/o/r/pulls/7":
            return Result(json.dumps({"changed_files": self.changed}))
        page = re.fullmatch(r"repos/o/r/(pulls/7/files|issues/7/comments)\?per_page=100&page=(\d+)", url)
        if method == "GET" and page:
            rows = self.files if page.group(1).startswith("pulls") else self.comments
            k = int(page.group(2))
            assert k <= 40, "runaway paging"
            return Result(json.dumps(rows[(k - 1) * 100:k * 100]))
        raise AssertionError("unexpected call: %r" % (argv,))

    def writes(self):
        return [(m, u, json.loads(i)["body"]) for m, u, i in self.calls if m != "GET"]


def _run(gh, **env):
    return _module().main({"GITHUB_REPOSITORY": "o/r", "PR_NUMBER": "7", **env}, run=gh)


def _comment(body, login=BOT, id=11):
    return {"id": id, "body": body, "user": {"login": login}}


BASENAMES = ["agents.md", "claude.md", "gemini.md", ".mcp.json"]
DIRECTORIES = [".claude", ".cursor", ".cursor-plugin", ".codex", ".gemini", ".vscode", "hooks"]
MIXED = {"agents.md": "AGENTS.md", "claude.md": "Claude.MD", "gemini.md": "GEMINI.md", ".mcp.json": ".MCP.json",
         ".claude": ".Claude", ".cursor": ".CURSOR", ".cursor-plugin": ".Cursor-Plugin", ".codex": ".CodeX",
         ".gemini": ".Gemini", ".vscode": ".VSCode", "hooks": "Hooks"}
LISTED = [p for name in BASENAMES for p in (name, "a/b/" + name, "a/" + MIXED[name])]
LISTED += [p for name in DIRECTORIES for p in (name + "/x.py", "a/" + name, "a/%s/b/x" % MIXED[name])]
LISTED += [".github/workflows/ci.yml", ".github/workflows", ".GitHub/Workflows/x.yml"]


@pytest.mark.parametrize("path", LISTED)
def test_each_listed_path_is_flagged(path):
    assert _module().classify(path)


@pytest.mark.parametrize("path", ["docs/claude.md.bak", "myhooks/x", "hooks.md", "a/.github/workflows/x",
                                  ".github/ISSUE_TEMPLATE/x", ".claude-plugin/plugin.json",
                                  ".codex-plugin/plugin.json"])
def test_look_alikes_are_not_flagged(path):
    assert _module().classify(path) is None


@pytest.mark.parametrize("old, new", [("CLAUDE.md", "notes.md"), ("notes.md", "CLAUDE.md")])
def test_rename_is_checked_on_both_names(old, new):
    gh = Gh([{"filename": new, "previous_filename": old, "status": "renamed"}])
    assert _run(gh) == 0
    assert "%s -&gt; %s" % (old, new) in gh.writes()[0][2]


def test_removed_file_is_flagged():
    gh = Gh([{"filename": "hooks/pre.sh", "status": "removed"}])
    assert _run(gh) == 0
    assert "hooks/pre.sh" in gh.writes()[0][2]


def test_hit_posts_one_comment_naming_the_files(capsys):
    gh = Gh(["src/a.py", "AGENTS.md", ".github/workflows/ci.yml"])
    assert _run(gh) == 0
    [(method, url, body)] = gh.writes()
    assert (method, url) == ("POST", "repos/o/r/issues/7/comments")
    assert body.startswith(MARKER + "\n")
    assert "\nAGENTS.md\n" in body and "\n.github/workflows/ci.yml\n" in body and "src/a.py" not in body
    assert "- AGENTS.md" in capsys.readouterr().out


def test_no_hit_posts_nothing(tmp_path):
    gh = Gh(["src/a.py", "docs/hooks.md"])
    assert _run(gh, GITHUB_STEP_SUMMARY=str(tmp_path / "s")) == 0
    assert gh.writes() == []
    assert not (tmp_path / "s").exists()


def test_existing_comment_is_edited_not_repeated():
    gh = Gh(["AGENTS.md"], [_comment(MARKER + "\nold", id=5), _comment(MARKER + "\nnewer", id=9)])
    assert _run(gh) == 0
    assert [(m, u) for m, u, _ in gh.writes()] == [("PATCH", "repos/o/r/issues/comments/5")]


@pytest.mark.parametrize("files", [["AGENTS.md"], ["src/a.py"]])
def test_unchanged_body_writes_nothing(files):
    first = Gh(files, [] if files == ["AGENTS.md"] else [_comment(MARKER + "\nold")])
    assert _run(first) == 0
    second = Gh(files, [_comment(first.writes()[0][2])])
    assert _run(second) == 0
    assert second.writes() == []


def test_hits_gone_edits_the_old_comment():
    gh = Gh(["src/a.py"], [_comment(MARKER + "\nAGENTS.md")])
    assert _run(gh) == 0
    [(method, _, body)] = gh.writes()
    assert method == "PATCH" and "No listed paths remain" in body and "AGENTS.md" not in body


def _filler(n):
    return [_comment("hi %d" % i, "someone", 100 + i) for i in range(n)]


def test_bot_comment_quoting_the_marker_is_not_ours():
    gh = Gh(["AGENTS.md"], [_comment("> " + MARKER + "\nquoted", id=3)])
    assert _run(gh) == 0
    assert [(m, u) for m, u, _ in gh.writes()] == [("POST", "repos/o/r/issues/7/comments")]


def test_crlf_body_from_the_api_is_unchanged():
    first = Gh(["AGENTS.md"])
    assert _run(first) == 0
    body = first.writes()[0][2]
    assert "\n" in body
    second = Gh(["AGENTS.md"], [_comment(body.replace("\n", "\r\n"))])
    assert _run(second) == 0
    assert second.writes() == []


def test_marker_comment_on_page_two_is_found():
    gh = Gh(["AGENTS.md"], _filler(100) + [_comment(MARKER, id=5)])
    assert _run(gh) == 0
    assert [(m, u) for m, u, _ in gh.writes()] == [("PATCH", "repos/o/r/issues/comments/5")]


def test_marker_from_another_author_is_ignored():
    gh = Gh(["AGENTS.md"], [_comment(MARKER, "someone", 3)] + _filler(99) + [_comment(MARKER, id=5)])
    assert _run(gh) == 0
    assert [(m, u) for m, u, _ in gh.writes()] == [("PATCH", "repos/o/r/issues/comments/5")]


def test_bot_comment_without_the_marker_is_ignored():
    gh = Gh(["AGENTS.md"], [_comment("coverage report", id=3), _comment(None, id=4)] + _filler(98)
            + [_comment(MARKER, id=5)])
    assert _run(gh) == 0
    assert [(m, u) for m, u, _ in gh.writes()] == [("PATCH", "repos/o/r/issues/comments/5")]


def test_comment_search_stops_at_the_marker():
    gh = Gh(["AGENTS.md"], [_comment(MARKER, id=5)] + _filler(150))
    assert _run(gh) == 0
    assert sum("issues/7/comments?" in u for _, u, _ in gh.calls) == 1


def test_files_are_read_across_pages():
    gh = Gh(["src/%d" % i for i in range(100)] + ["AGENTS.md"])
    assert _run(gh) == 0
    assert "AGENTS.md" in gh.writes()[0][2]


def test_file_paging_stops_at_page_thirty():
    gh = Gh(["src/%d" % i for i in range(3100)])
    assert _run(gh) == 1
    assert sum("pulls/7/files?" in u for _, u, _ in gh.calls) == 30


@pytest.mark.parametrize("files, listed", [(["AGENTS.md"], True), (["src/a.py"], False)])
def test_count_mismatch_fails_loudly(files, listed):
    gh = Gh(files, changed=2)
    assert _run(gh) == 1
    [(method, _, body)] = gh.writes()
    assert method == "POST" and "not fully checked" in body and ("AGENTS.md" in body) is listed


@pytest.mark.parametrize("fail, comments", [("GET", []), ("POST", []), ("PATCH", [_comment(MARKER)])])
def test_api_error_fails_loudly(fail, comments, capsys):
    assert _run(Gh(["AGENTS.md"], comments, fail=fail)) == 1
    err = capsys.readouterr().err
    assert "sensitive_paths:" in err and "::error" not in err


@pytest.mark.parametrize("error", [OSError("::error::x"), ValueError("::error::x")])
def test_run_that_raises_fails_loudly(error, capsys):
    def boom(argv, **kwargs):
        raise error
    assert _run(boom) == 1
    err = capsys.readouterr().err
    assert "sensitive_paths:" in err and "::error" not in err


def test_step_summary_gets_the_same_body(tmp_path):
    gh = Gh(["AGENTS.md"])
    summary = tmp_path / "summary.md"
    summary.write_text("earlier\n")
    assert _run(gh, GITHUB_STEP_SUMMARY=str(summary)) == 0
    assert summary.read_text() == "earlier\n" + gh.writes()[0][2] + "\n"


HOSTILE = ["hooks/a\n::warning::x", "hooks/</pre>@octocat", "hooks/" + MARKER,
           "hooks/::warning file=a::b", "hooks/##[error]boom", "hooks/\ud800", "hooks/\x1b[31m\u202e"]


def test_hostile_names_are_escaped(capsys):
    gh = Gh(HOSTILE)
    assert _run(gh) == 0
    body = gh.writes()[0][2]
    out = capsys.readouterr().out
    assert body.count("</pre>") == 1 and body.count("<!--") == 1
    assert "@octocat" in body.split("<pre>")[1].split("</pre>")[0]
    inside = body.split("<pre>\n")[1].split("\n</pre>")[0]
    assert len(inside.split("\n")) == len(HOSTILE)
    body.encode("ascii"), out.encode("ascii")
    assert "\x1b" not in body + out
    assert "#" not in out
    assert not [line for line in out.splitlines() if line.lstrip().startswith("::")]


def test_long_line_is_cut():
    gh = Gh(["hooks/" + "a" * 5000])
    assert _run(gh) == 0
    assert max(len(line) for line in gh.writes()[0][2].split("\n")) == 1000


def test_long_listing_stays_under_the_limit():
    gh = Gh(["hooks/%04d-%s" % (i, "a" * 900) for i in range(200)])
    assert _run(gh) == 0
    body = gh.writes()[0][2]
    shown = len(re.findall(r"^hooks/", body, re.M))
    assert len(body) < 65536 and 0 < shown < 200
    assert "and %d more not shown" % (200 - shown) in body


def _padding(directory):
    return ["%s/%04d-%s" % (directory, i, "a" * 900) for i in range(200)]


@pytest.mark.parametrize("files, hidden", [
    (_padding(".claude") + [".claude/a", "hooks/evil.sh"], "hooks/evil.sh"),
    (_padding("hooks") + ["hooks/evil.sh"], "hooks/evil.sh"),
    (_padding(".claude") + [".claude/a", ".claude/hooks/evil.sh"], ".claude/hooks/evil.sh"),
    (_padding(".claude") + [".claude/a", {"filename": "notes.sh", "previous_filename": "hooks/evil.sh",
                                          "status": "renamed"}], "hooks/evil.sh -&gt; notes.sh"),
], ids=["other-directory", "shortest-in-class", "second-class-of-a-path", "old-name-of-a-rename"])
def test_long_names_cannot_crowd_out_another_listed_class(files, hidden):
    gh = Gh(files)
    assert _run(gh) == 0
    body = gh.writes()[0][2]
    assert "more not shown" in body
    assert "\n%s\n" % hidden in body


def _listed_lines(gh):
    return gh.writes()[0][2].split("<pre>\n")[1].split("\n</pre>")[0].split("\n")


def test_elided_line_keeps_the_end_of_the_path():
    gh = Gh(["top/" + "d/" * 1500 + "hooks/evil.sh"])
    assert _run(gh) == 0
    [line] = _listed_lines(gh)
    assert line.startswith("top/d/") and line.endswith("/hooks/evil.sh") and "[...]" in line
    assert len(line) <= 1000


def test_elided_rename_keeps_both_ends_of_both_names():
    gh = Gh([{"filename": "new/" + "y" * 3000 + "/notes.md", "status": "renamed",
              "previous_filename": "old/" + "x" * 3000 + "/CLAUDE.md"}])
    assert _run(gh) == 0
    [line] = _listed_lines(gh)
    old, new = line.split(" -&gt; ")
    assert old.startswith("old/x") and old.endswith("x/CLAUDE.md")
    assert new.startswith("new/y") and new.endswith("y/notes.md")
    assert len(line) <= 1000


def test_elision_does_not_split_an_entity():
    gh = Gh(["hooks/" + "&" * 3000])
    assert _run(gh) == 0
    [line] = _listed_lines(gh)
    assert re.fullmatch(r"hooks/(?:&amp;)+\[\.\.\.\](?:&amp;)+", line), line


# --- the workflow's safety rules (text only: the smoke job runs pytest before installing PyYAML) ---------

ALLOWED_EXPRESSIONS = {"github.event.repository.default_branch", "github.event.pull_request.number", "github.token"}


def _checkout_pin():
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
    return re.search(r"actions/checkout@([0-9a-f]{40})", ci).group(1)


def _block(lines, key):
    """The stripped lines under the top-level `key:`."""
    found, inside = [], False
    for line in lines:
        if line == key + ":":
            inside = True
        elif inside and line and not line[0].isspace():
            break
        elif inside and line.strip():
            found.append(line.strip())
    return found


def workflow_problems(text):
    lines = [re.sub(r"\s+#.*$", "", line) for line in text.splitlines() if not line.lstrip().startswith("#")]
    code = "\n".join(lines)

    def values(key):
        return [m.strip() for m in re.findall(r"^[ \t-]*%s[ \t]*:(.*)$" % key, code, re.M)]

    problems = []
    if _block(lines, "on") != ["pull_request_target:", "types: [opened, synchronize, reopened, edited]"]:
        problems.append("trigger")
    if values("pull_request"):
        problems.append("pull_request trigger")
    if len(values("permissions")) != 1 or _block(lines, "permissions") != ["contents: read", "pull-requests: write"]:
        problems.append("permissions")
    if values("uses") != ["actions/checkout@" + _checkout_pin()]:
        problems.append("uses")
    if values("ref") != ["${{ github.event.repository.default_branch }}"]:
        problems.append("ref")
    if values("persist-credentials") != ["false"]:
        problems.append("persist-credentials")
    if values("run") != ["python3 -I tools/sensitive_paths.py"]:
        problems.append("run")
    expressions = [e.strip() for e in re.findall(r"\$\{\{(.*?)\}\}", code, re.S)]
    if len(expressions) != code.count("${{") or set(expressions) - ALLOWED_EXPRESSIONS:
        problems.append("expression")
    if "secrets." in code:
        problems.append("secrets")
    for key in ("repository", "continue-on-error", "if"):
        if values(key):
            problems.append(key)
    # A flow mapping or sequence hides a key from the line-by-line checks above.
    plain = re.sub(r"\$\{\{.*?\}\}", "", code.replace("types: [opened, synchronize, reopened, edited]", ""))
    if "{" in plain or "[" in plain:
        problems.append("flow")
    if values("concurrency"):
        problems.append("concurrency")
    if len(values("timeout-minutes")) != 1:
        problems.append("timeout-minutes")
    return problems


def test_workflow_follows_the_safety_rules():
    assert workflow_problems(WORKFLOW.read_text()) == []


RUN = "run: python3 -I tools/sensitive_paths.py"


@pytest.mark.parametrize("rule, old, new", [
    ("trigger", "reopened, edited]", "reopened]"),
    ("trigger", "  pull_request_target:", "  push:\n  pull_request_target:"),
    ("pull_request trigger", "  pull_request_target:", "  pull_request:\n  pull_request_target:"),
    ("permissions", "  contents: read\n", "  contents: write\n"),
    ("permissions", "  pull-requests: write\n", "  pull-requests: write\n\n  actions: write\n"),
    ("permissions", "    runs-on:", "    permissions:\n      contents: write\n    runs-on:"),
    ("uses", "actions/checkout@", "actions/checkout@v4 #"),
    ("uses", "    steps:\n", "    steps:\n      - uses: actions/setup-python@v5\n"),
    ("ref", "github.event.repository.default_branch", "github.event.pull_request.head.sha"),
    ("persist-credentials", "persist-credentials: false", "persist-credentials: true"),
    ("run", "    steps:\n", "    steps:\n      - run: git fetch origin\n"),
    ("run", RUN, "run: |\n          python3 -I tools/sensitive_paths.py"),
    ("expression", "github.token", "github.event.pull_request.title"),
    ("secrets", "github.token", "secrets.PAT"),
    ("concurrency", "jobs:\n", "concurrency:\n  group: x\njobs:\n"),
    ("timeout-minutes", "timeout-minutes:", "x-timeout:"),
    ("repository", "          persist-credentials:", "          repository: o/fork\n          persist-credentials:"),
    ("continue-on-error", "    runs-on:", "    continue-on-error: true\n    runs-on:"),
    ("if", "      - name: flag", "      - if: always()\n        name: flag"),
    ("flow", "    steps:\n", "    steps:\n      - {run: git fetch origin}\n"),
    ("flow", "    steps:\n", "    steps: [run: git fetch origin]\n    x:\n"),
], ids=["no-edited", "extra-trigger", "pull-request", "write-contents", "extra-permission", "job-permissions", "unpinned", "second-action", "head-ref", "credentials", "second-run", "block-run", "expression", "secret", "concurrency", "no-timeout",
        "repository", "continue-on-error", "if", "flow-mapping", "flow-sequence"])
def test_each_safety_rule_is_seen_red(rule, old, new):
    text = WORKFLOW.read_text()
    mutated = text.replace(old, new, 1)
    assert mutated != text
    assert rule in workflow_problems(mutated)


def test_threat_model_names_the_gaps():
    text = (ROOT / "docs" / "threat-model.md").read_text()
    section = text.split("## Pull requests that change agent or CI configuration\n", 1)
    assert len(section) == 2, "section missing"
    body = " ".join(section[1].split("\n## ", 1)[0].split())
    for phrase in ("direct push", ".claude-plugin", ".codex-plugin", "pull-requests: write", "net diff",
                   "not been run on GitHub", "older run that finishes last", "shortest path", "[...]"):
        assert phrase in body, phrase
