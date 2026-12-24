"""`reuse.py candidates` and the `new` rule (#2492): existing functions shown before new ones are written.

Every test builds a throwaway git repository. On a host with no `fcntl` or Python older than 3.10 the lookup is
unavailable by design, and the tests that need it assert exactly that instead.
"""
import importlib.util
import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "skills" / "sigma-loop" / "scripts"
SCRIPT = SCRIPTS / "reuse_candidates.py"
REUSE = SCRIPTS / "reuse.py"
SUPPORTED = importlib.util.find_spec("fcntl") is not None and sys.version_info >= (3, 10)
DASH = "\u2014"


def _load(name, path):
    assert path.is_file(), "%s does not exist" % path
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def cand():
    return _load("reuse_candidates_under_test", SCRIPT)


def reuse():
    return _load("reuse_under_candidates_test", REUSE)


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                          check=True, capture_output=True, text=True).stdout


def write(root, files):
    for rel, text in files.items():
        path = pathlib.Path(root) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def commit(root, message="c"):
    git(root, "add", "-A")
    git(root, "commit", "-qm", message, "--allow-empty")
    return git(root, "rev-parse", "HEAD").strip()


def repo(tmp_path, files, name="proj"):
    root = tmp_path / name
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True, capture_output=True)
    write(root, {".gitignore": ".sdlc/state/\n", **files})
    commit(root)
    return root


def cli(root, *args):
    done = subprocess.run([sys.executable, str(REUSE), *args], cwd=str(root), capture_output=True, text=True,
                          env={**os.environ}, timeout=120)
    return done


def ask(root, capability, goal="7", **kwargs):
    m = cand()
    result = m.lookup(str(root / ".sdlc"), goal, capability, **kwargs)
    if not SUPPORTED:
        assert result.unavailable
    return result


def names(result):
    return [c["qualname"] for c in result.candidates]


def func(name, args="value", doc="", body="    return value\n"):
    doc = '    """%s"""\n' % doc if doc else ""
    return "def %s(%s):\n%s%s" % (name, args, doc, body)


def supported(test):
    import functools

    @functools.wraps(test)
    def wrapper(*args, **kwargs):
        if SUPPORTED:
            return test(*args, **kwargs)
        tmp = kwargs.get("tmp_path") or args[0]
        root = repo(tmp, {"a.py": func("one")}, name="unsupported")
        assert ask(root, "one").unavailable
    return wrapper


# ------------------------------------------------------------------------------------------ AC-1: lookup

@supported
def test_at_most_ten_lines_each_with_name_args_purpose_and_place(tmp_path):
    body = "".join(func("retry_delay_%d" % i, "attempt, base", "Seconds to wait before retry %d" % i)
                   for i in range(12))
    root = repo(tmp_path, {"pkg/back.py": body})
    result = ask(root, "retry delay")
    assert len(result.candidates) == 10
    text = cand().render(result, "retry delay")
    lines = [ln for ln in text.splitlines() if ln[:3].rstrip(". ").isdigit()]
    assert len(lines) == 10
    assert lines[0] == "1. retry_delay_0(attempt, base) - Seconds to wait before retry 0 - pkg/back.py:1", lines[0]


@supported
def test_a_function_without_a_doc_line_says_so_and_the_plain_search_is_beside_it(tmp_path):
    root = repo(tmp_path, {"a.py": func("parse_duration")})
    text = cand().render(ask(root, "parse duration text!"), "parse duration text!")
    assert "1. parse_duration(value) - no doc line - a.py:1" in text
    assert "plain search: git grep -n -i -E 'parse|duration|text' -- '*.py'" in text


@supported
def test_names_split_on_underscore_and_camel_case(tmp_path):
    root = repo(tmp_path, {"a.py": func("parseHTTPDuration") + func("load_user_record")})
    assert names(ask(root, "parse duration")) == ["parseHTTPDuration"]
    assert names(ask(root, "user records")) == ["load_user_record"]


@supported
def test_zero_overlap_is_no_candidate(tmp_path):
    root = repo(tmp_path, {"a.py": func("parse_duration")})
    result = ask(root, "encrypt passwords")
    assert result.candidates == [] and not result.unavailable
    text = cand().render(result, "encrypt passwords")
    assert "no existing function shares a word" in text and "**Candidates:**" not in text


@supported
def test_test_files_and_dunder_functions_are_left_out(tmp_path):
    root = repo(tmp_path, {
        "tests/helpers.py": func("retry_helper"),
        "test_thing.py": func("retry_probe"),
        ".sdlc/research/1-measure.py": func("retry_record"),       # a record kept beside a report, not code
        "thing_test.py": func("retry_other"),
        "a.py": "class Retry:\n    def __init__(self, retry):\n        self.retry = retry\n\n\n"
                "    def retry_once(self):\n        return 1\n",
    })
    assert names(ask(root, "retry")) == ["Retry.retry_once"]


@supported
def test_quoted_text_is_one_line_and_secrets_are_redacted(tmp_path):
    planted = "ghp_" + "a1B2" * 9
    root = repo(tmp_path, {"a.py": func("retry_call", "value", "Retry \x1b[31m with token %s now" % planted)})
    text = cand().render(ask(root, "retry call"), "retry call")
    assert planted not in text and "\x1b" not in text
    assert "retry_call(value) - Retry" in text


@supported
def test_a_non_python_language_is_named_as_not_indexed(tmp_path):
    root = repo(tmp_path, {"a.py": func("one"), "main.go": "package main\n", "run.sh": "echo\n"})
    text = cand().render(ask(root, "one thing"), "one thing")
    assert "functions not indexed for .go, .sh" in text


def test_a_directory_that_is_not_git_says_unavailable_and_exits_zero(tmp_path):
    (tmp_path / ".sdlc").mkdir()
    done = cli(tmp_path, "candidates", ".sdlc", "7", "retry call")
    assert done.returncode == 0, done.stderr
    assert done.stdout.startswith("candidates unavailable: ") and len(done.stdout.splitlines()) == 1, done.stdout


@supported
def test_a_partial_build_is_unavailable(tmp_path):
    root = repo(tmp_path, {"a.py": func("retry_call")})

    class Tiny:
        available = 2

    result = ask(root, "retry call", sample=lambda: Tiny())
    assert result.unavailable and result.candidates == [] and "partial" in result.unavailable


def test_the_candidates_verb_through_the_command_line(tmp_path):
    root = repo(tmp_path, {"a.py": func("retry_call", "n", "Retry a call")})
    (root / ".sdlc").mkdir(exist_ok=True)
    done = cli(root, "candidates", ".sdlc", "7", "retry a call")
    assert done.returncode == 0, done.stderr
    if not SUPPORTED:
        assert done.stdout.startswith("candidates unavailable: ")
        return
    assert "1. retry_call(n) - Retry a call - a.py:1" in done.stdout
    assert "If you choose new, write under ## Reuse: **Candidates:** RU-<n>: retry_call (a.py)" in done.stdout
    assert "`retry_call`" in done.stdout
    assert cli(root, "candidates", ".sdlc", "7").returncode == 2
    assert cli(root, "candidates", ".sdlc", "7", "a", "b").returncode == 2


# ------------------------------------------------------------------------------------------ AC-2: wording

def report(rows, searched_at=None, extra=""):
    head = "# R\n**Goal**: 1\n\n## Reuse\n**Source:** grep (off)\n"
    if searched_at:
        head += "**Searched at:** %s\n" % searched_at
    head += ("**Queries (re-run at Plan-Review and Review):**\n- pattern: `x` paths: `.`\n"
             "| ID | Capability | Decision | Evidence | Reason |\n| --- | --- | --- | --- | --- |\n")
    body = "".join("| RU-%d | %s | %s | %s | %s |\n" % (i, cap, dec, ev, why) for i, (cap, dec, ev, why)
                   in enumerate(rows, 1))
    return head + body + extra


TWO = func("alpha") + "\n\n" + func("beta")          # alpha at 1-2, beta at 5-6


def recorded(tmp_path, decision="reuse", line=1, searched=True, files=None, capability="exponential backoff waiting"):
    """A repository where goal 1 recorded `capability` on the function at `line` of a.py."""
    root = repo(tmp_path, {"a.py": TWO, **(files or {})})
    at = git(root, "rev-parse", "HEAD").strip()
    write(root, {".sdlc/research/1.md": report([(capability, decision, "a.py:%d" % line, "")],
                                               at if searched else None)})
    commit(root, "research 1")
    return root, at


@supported
def test_recorded_wording_finds_a_function_with_no_word_in_common(tmp_path):
    root, _ = recorded(tmp_path)
    result = ask(root, "exponential backoff")
    assert names(result) == ["alpha"]


@supported
def test_an_extend_row_counts_and_a_new_row_does_not(tmp_path):
    root, _ = recorded(tmp_path, decision="extend")
    assert names(ask(root, "exponential backoff")) == ["alpha"]
    (tmp_path / "b").mkdir()
    other, _ = recorded(tmp_path / "b", decision="new")
    assert names(ask(other, "exponential backoff")) == []


@supported
def test_a_drifted_line_still_names_the_recorded_function(tmp_path):
    root, _ = recorded(tmp_path, line=5)          # beta
    write(root, {"a.py": func("gamma") + "\n\n" + TWO})
    commit(root, "drift")
    # the control: line 5 today is alpha, not the function the report recorded
    assert (root / "a.py").read_text().splitlines()[4].startswith("def alpha")
    assert names(ask(root, "exponential backoff")) == ["beta"]


@supported
def test_an_absent_searched_at_commit_falls_back_to_the_adding_commits_parent(tmp_path):
    root = repo(tmp_path, {"a.py": TWO})
    write(root, {".sdlc/research/1.md": report([("exponential backoff", "reuse", "a.py:5", "")], "1" * 40)})
    commit(root, "research 1")
    write(root, {"a.py": func("gamma") + "\n\n" + TWO})
    commit(root, "drift")
    assert names(ask(root, "exponential backoff")) == ["beta"]


@supported
def test_a_commit_that_cannot_be_had_gives_the_file_note_and_boosts_nothing(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True, capture_output=True)
    write(root, {"a.py": TWO,          # the report is added in the root commit, so it has no parent
                 ".sdlc/research/1.md": report([("exponential backoff", "reuse", "a.py:1", "")], "1" * 40)})
    commit(root)
    result = ask(root, "exponential backoff")
    assert names(result) == []
    text = cand().render(result, "exponential backoff")
    assert 'recorded for a.py, function unknown: "exponential backoff"' in text


@supported
def test_a_renamed_function_gives_the_file_note(tmp_path):
    root, _ = recorded(tmp_path)
    write(root, {"a.py": TWO.replace("alpha", "omega")})
    commit(root, "rename")
    result = ask(root, "exponential backoff")
    assert names(result) == []
    assert result.notes == ['recorded for a.py, function unknown: "exponential backoff waiting"']


@supported
def test_wording_with_pipes_and_regex_characters(tmp_path):
    root, _ = recorded(tmp_path, capability=r"match (a+b)* and \| pipes [x]")
    assert names(ask(root, "match pipes (a+b)*")) == ["alpha"]


@supported
def test_one_shared_word_does_not_rank_by_wording(tmp_path):
    # table_room scores higher (its name), so only the wording-first order could put alpha above it
    root, _ = recorded(tmp_path, files={"b.py": func("table_room", "x", "exponential")},
                       capability="exponential backoff")
    assert names(ask(root, "exponential table"))[0] == "table_room"
    assert names(ask(root, "exponential backoff"))[0] == "alpha"


@supported
def test_a_wording_match_ranks_before_a_higher_scoring_name(tmp_path):
    # "0b.py" sorts before a.py, so on score alone (a tie on the two words) it would come first
    root, _ = recorded(tmp_path, files={"0b.py": func("exponential_backoff_limit", "exponential, backoff",
                                                     "exponential backoff limit")})
    assert names(ask(root, "exponential backoff"))[0] == "alpha"


@supported
def test_the_goals_own_report_is_ignored(tmp_path):
    root, _ = recorded(tmp_path)
    assert names(ask(root, "exponential backoff", goal="1")) == []


# ------------------------------------------------------------------------------------------ AC-4: new

EXISTING = func("retry_call", "n", "Retry a call with delays")
ACCEPT = ('---\nkind: "acceptance"\ngoal: "7"\n---\n## Done when\n- [ ] AC-1: WHEN x, THE y SHALL z\n')
DESIGN = ("\n## Test design\n| Criterion | Behaviour | Failure path | Hostile input | Helpers |\n"
          "| --- | --- | --- | --- | --- |\n| AC-1 | does it | none: nothing can fail here | n/a | none |\n")


def dossier(root, rows, lines=(), searched_at=None, extra=""):
    at = searched_at or git(root, "rev-parse", "HEAD").strip()
    text = ("# R\n**Goal**: 7\n**Risk**: none\n\n## Reuse\n**Source:** grep (knowledge graph disabled)\n"
            "**Searched at:** %s\n**Queries (re-run at Plan-Review and Review):**\n"
            "- pattern: `retry` paths: `.`\n| ID | Capability | Decision | Evidence | Reason |\n"
            "| --- | --- | --- | --- | --- |\n" % at)
    text += "".join("| RU-%d | %s | %s | %s | %s |\n" % (i, cap, dec, ev, why) for i, (cap, dec, ev, why)
                    in enumerate(rows, 1))
    text += "".join(line + "\n" for line in lines) + extra + DESIGN
    write(root, {".sdlc/research/7.md": text})


def project(tmp_path, files=None):
    root = repo(tmp_path, {"a.py": EXISTING, **(files or {})})
    write(root, {".sdlc/acceptance/7.md": ACCEPT, ".sdlc/config.json": "{}"})
    return root


NEW = ("retry a call with delays", "new", DASH, "nothing else fits this one")
NAMED = ("retry a call with delays", "new", DASH, "`retry_call` cannot take a budget")
LINE = "**Candidates:** RU-1: retry_call (a.py)"


def check(root, at_research=True):
    done = cli(root, "check-research", ".sdlc", "7", *(["--at-research"] if at_research else []))
    return done.returncode, done.stderr + done.stdout


def test_new_with_a_candidate_and_no_line_is_refused_with_the_line_and_the_list(tmp_path):
    root = project(tmp_path)
    dossier(root, [NAMED])
    code, out = check(root)
    if not SUPPORTED:
        assert code == 0 and "candidates unavailable" in out
        return
    assert code == 2, out
    assert LINE in out and "retry_call(n) - Retry a call with delays - a.py:1" in out


@supported
def test_a_line_whose_reason_does_not_name_it_is_refused(tmp_path):
    root = project(tmp_path)
    dossier(root, [NEW], [LINE])
    code, out = check(root)
    assert code == 2 and "`retry_call`" in out, out
    dossier(root, [("retry a call with delays", "new", DASH, "retry_call is not enough here")], [LINE])
    code, out = check(root)
    assert code == 2 and "`retry_call`" in out, out


@supported
def test_a_line_and_a_named_reason_pass(tmp_path):
    root = project(tmp_path)
    dossier(root, [NAMED])                      # the control: the same row without the line is refused
    assert check(root)[0] == 2
    dossier(root, [NAMED], [LINE])
    code, out = check(root)
    assert code == 0, out


@supported
def test_a_different_closest_name_is_refused(tmp_path):
    root = project(tmp_path, {"b.py": func("unrelated_thing")})
    dossier(root, [("retry a call with delays", "new", DASH, "`unrelated_thing` differs")],
            ["**Candidates:** RU-1: unrelated_thing (b.py)"])
    code, out = check(root)
    assert code == 2 and LINE in out, out


@supported
def test_the_right_name_at_the_wrong_path_is_refused(tmp_path):
    root = project(tmp_path)
    dossier(root, [NAMED], ["**Candidates:** RU-1: retry_call (b.py)"])
    code, out = check(root)
    assert code == 2 and "not the closest" in out and LINE in out, out


@supported
def test_a_line_for_a_row_that_is_not_new_is_refused(tmp_path):
    root = project(tmp_path)
    dossier(root, [("retry a call with delays", "reuse", "a.py:1", "")], [LINE])
    code, out = check(root)
    assert code == 2 and "RU-1" in out and "not a new row" in out, out


@supported
def test_a_repeated_line_and_a_malformed_line_are_refused(tmp_path):
    root = project(tmp_path)
    dossier(root, [NAMED], [LINE, LINE])
    code, out = check(root)
    assert code == 2 and "more than one Candidates line" in out, out
    dossier(root, [NAMED], [LINE, "**Candidates:** retry_call"])
    code, out = check(root)
    assert code == 2 and "Candidates line is not" in out, out


@supported
def test_no_candidate_requires_nothing(tmp_path):
    root = project(tmp_path)
    dossier(root, [NAMED])                      # the control: a row with a candidate is held to the rule
    assert check(root)[0] == 2
    dossier(root, [("encrypt stored passwords", "new", DASH, "nothing here does it")])
    code, out = check(root)
    assert code == 0, out


def test_unavailable_requires_nothing_and_warns(tmp_path, monkeypatch):
    root = project(tmp_path)
    dossier(root, [NAMED])
    r = reuse()
    m = cand()
    monkeypatch.setattr(m, "_made", lambda *a, **k: (None, "no reading"))
    errors, warnings = m.candidate_errors(r.parse_reuse((root / ".sdlc/research/7.md").read_text()),
                                          str(root / ".sdlc"), "7", True)
    assert errors == [] and warnings == ["candidates unavailable: no reading"]


@supported
def test_the_goals_own_report_does_not_change_the_result(tmp_path):
    root = project(tmp_path)
    at = git(root, "rev-parse", "HEAD").strip()
    dossier(root, [("retry a call with delays", "reuse", "a.py:1", "")])
    commit(root, "own report")
    dossier(root, [NAMED], searched_at=at)      # the control: the lookup runs, so a missing line is refused
    assert check(root)[0] == 2
    dossier(root, [NAMED], [LINE], searched_at=at)
    code, out = check(root)
    assert code == 0, out


@supported
def test_a_function_added_after_searched_at_does_not_change_the_closest(tmp_path):
    root = project(tmp_path)
    dossier(root, [NAMED], [LINE])
    at = git(root, "rev-parse", "HEAD").strip()
    write(root, {"0new.py": func("retry_call_with_delays", "n", "Retry a call with delays, the goal's own")})
    commit(root, "the goal's own function")
    # the control: the lookup of today's tree puts the new function first
    assert names(ask(root, "retry a call with delays"))[0] == "retry_call_with_delays"
    dossier(root, [NAMED], [LINE], searched_at=at)
    code, out = check(root)
    assert code == 0, out


@supported
def test_check_plan_reads_only_recorded_lines(tmp_path):
    root = project(tmp_path)
    write(root, {".sdlc/plans/7.md": "## Reuse\n- RU-1: task 1\n\n## Test map\n- AC-1: tests/t.py\n\n"
                                      "## Tests\n- tests/t.py\n"})
    # no line, although candidates exist: nothing is required later
    dossier(root, [NEW])
    done = cli(root, "check-plan", ".sdlc", "7")
    assert done.returncode == 0, done.stderr + done.stdout
    code, out = check(root, at_research=False)
    assert code == 0, out
    # a recorded line still binds the reason
    dossier(root, [NEW], [LINE])
    done = cli(root, "check-plan", ".sdlc", "7")
    assert done.returncode == 2 and "`retry_call`" in done.stderr, done.stderr
    code, out = check(root, at_research=False)
    assert code == 2 and "`retry_call`" in out, out
    # a recorded line that is no longer the closest is not recomputed here
    dossier(root, [("retry a call with delays", "new", DASH, "`once_closest` cannot do it")],
            ["**Candidates:** RU-1: once_closest (old.py)"])
    done = cli(root, "check-plan", ".sdlc", "7")
    assert done.returncode == 0, done.stderr + done.stdout
    assert check(root, at_research=False)[0] == 0


@supported
def test_a_git_that_stops_answering_mid_lookup_is_unavailable_not_a_crash(tmp_path, monkeypatch):
    root, _ = recorded(tmp_path)
    m = cand()

    def hang(*_a, **_k):
        raise subprocess.TimeoutExpired("git", 60)

    monkeypatch.setattr(m, "attach_wording", hang)
    result = m.lookup(str(root / ".sdlc"), "7", "exponential backoff")
    assert result.unavailable and result.candidates == []
    r = reuse()
    errors, warnings = m.candidate_errors(r.parse_reuse(report([NEW])), str(root / ".sdlc"), "7", True)
    assert errors == [] and warnings[0].startswith("candidates unavailable: ")


# ------------------------------------------------------------------------- a project below its repository's top

def below(tmp_path, searched=True, capability="exponential backoff waiting"):
    """A repository whose project is `proj/`, with code outside it, and goal 1's recorded wording on proj/a.py."""
    top = repo(tmp_path, {"outer.py": func("outer_retry_call"), "outer.sh": "echo\n",
                          "proj/a.py": TWO, "proj/main.go": "package main\n",
                          "proj/.sdlc/research/1-measure.py": func("record_retry_call")}, name="mono")
    root = top / "proj"
    at = git(top, "rev-parse", "HEAD").strip()
    write(root, {".sdlc/research/1.md": report([(capability, "reuse", "a.py:1", "")], at if searched else None)})
    commit(top, "research 1")
    return top, root


@supported
def test_below_the_top_only_the_projects_own_functions_are_candidates(tmp_path):
    _top, root = below(tmp_path)
    result = ask(root, "retry call alpha")
    assert [(c["qualname"], c["path"]) for c in result.candidates] == [("alpha", "a.py")]
    assert result.unindexed == [".go"]


@supported
def test_below_the_top_recorded_wording_is_read(tmp_path):
    _top, root = below(tmp_path)
    assert names(ask(root, "exponential backoff")) == ["alpha"]


@supported
def test_below_the_top_the_adding_commits_parent_still_resolves_a_drifted_line(tmp_path):
    top, root = below(tmp_path, searched=False)
    write(root, {"a.py": func("zulu") + "\n\n" + TWO})
    commit(top, "drift")
    assert names(ask(root, "exponential backoff")) == ["alpha"]


@supported
def test_below_the_top_a_function_added_after_searched_at_does_not_change_the_closest(tmp_path):
    top = repo(tmp_path, {"proj/a.py": EXISTING}, name="mono")
    root = top / "proj"
    write(root, {".sdlc/acceptance/7.md": ACCEPT, ".sdlc/config.json": "{}"})
    at = git(top, "rev-parse", "HEAD").strip()
    write(root, {"a.py": EXISTING + "\n\n" + func("retry_a_call_with_delays")})
    commit(top, "goal work")
    dossier(root, [NAMED], lines=[LINE], searched_at=at)
    code, said = check(root)
    assert code == 0, said
    dossier(root, [NEW], searched_at=at)                    # the function that was there is still the closest
    code, said = check(root)
    assert code == 2 and LINE in said and "retry_a_call_with_delays" not in said, said


@supported
def test_below_the_top_a_goals_worktree_is_searched_in_the_project_only(tmp_path):
    top, root = below(tmp_path)
    tree = tmp_path / "wt"
    git(top, "worktree", "add", "-q", "-b", "sdlc/7", str(tree))
    write(tree / "proj", {"b.py": func("retry_in_worktree")})
    git(tree, "add", "-A")
    write(root, {".sdlc/state/work/7.json": '{"worktree": "%s"}' % tree.as_posix()})
    result = ask(root, "retry call")
    assert [(c["qualname"], c["path"]) for c in result.candidates] == [("retry_in_worktree", "b.py")]


# ---------------------------------------------------------------------------- recorded rows git cannot be given

@supported
def test_an_evidence_path_outside_the_project_does_not_drop_the_later_wording(tmp_path):
    root = repo(tmp_path, {"a.py": TWO})
    at = git(root, "rev-parse", "HEAD").strip()
    write(root, {".sdlc/research/1.md": report([("exponential backoff pause", "reuse", "../x.py:1", ""),
                                                ("exponential backoff waiting", "reuse", "a.py:1", "")], at)})
    commit(root, "research 1")
    result = ask(root, "exponential backoff")
    assert names(result) == ["alpha"]
    assert not any("x.py" in note for note in result.notes), result.notes


@supported
def test_a_cat_file_that_fails_is_reported_not_read_as_nothing_recorded(tmp_path, monkeypatch):
    root, _ = recorded(tmp_path)
    m = cand()
    real = m._git

    def dies(where, *args, **kwargs):
        if args[0] == "cat-file":
            return subprocess.CompletedProcess(args, 128, b"", b"fatal: broken")
        return real(where, *args, **kwargs)

    monkeypatch.setattr(m, "_git", dies)
    result = m.lookup(str(root / ".sdlc"), "7", "exponential backoff")
    assert result.unavailable and "git could not be read" in result.unavailable


def test_a_helper_module_is_executed_once(tmp_path):
    m = cand()
    assert m._load("tamper_scan") is m._load("tamper_scan")


def test_a_blob_over_the_limit_is_not_read(tmp_path):
    root = repo(tmp_path, {"big.py": "#" + "x" * (1024 * 1024), "small.py": "x = 1\n"})
    m = cand()
    assert m.blobs(root, ["HEAD:big.py", "HEAD:small.py", "HEAD:none.py"]) == {
        "HEAD:big.py": None, "HEAD:small.py": b"x = 1\n", "HEAD:none.py": None}
