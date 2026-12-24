"""`tools/reuse_recall.py` (#2492): the candidate list against plain search, on recorded reuse rows.

Every test builds a throwaway git repository with its own research reports.
"""
import importlib.util
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools" / "reuse_recall.py"


def tool():
    assert TOOL.is_file(), "tools/reuse_recall.py does not exist"
    spec = importlib.util.spec_from_file_location("reuse_recall_under_test", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                          check=True, capture_output=True, text=True).stdout.strip()


def write(root, files):
    for rel, text in files.items():
        path = pathlib.Path(root) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def commit(root, files):
    write(root, files)
    git(root, "add", "-A")
    git(root, "commit", "-qm", "c", "--allow-empty")
    return git(root, "rev-parse", "HEAD")


def func(name, doc="", body="    return 1\n"):
    return 'def %s():\n%s%s' % (name, '    """%s"""\n' % doc if doc else "", body)


def report(rows, at):
    head = "# R\n\n## Reuse\n**Source:** grep (off)\n**Searched at:** %s\n" % at
    head += "| ID | Capability | Decision | Evidence | Reason |\n| --- | --- | --- | --- | --- |\n"
    return head + "".join("| RU-%d | %s | %s | %s | |\n" % (i, cap, dec, ev)
                          for i, (cap, dec, ev) in enumerate(rows, 1))


def built(tmp_path):
    """alpha has no word in common with the wording recorded on it; goal 2281 reused it under that wording, and
    goal 1981 later looks for it with the same words."""
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q")
    first = commit(root, {"lib/a.py": func("alpha"), "lib/b.py": func("retry_budget", "Retry budget"),
                          "notes.md": "exponential backoff\n"})
    commit(root, {".sdlc/research/2281.md": report([("exponential backoff", "reuse", "lib/a.py:1")], first)})
    at = git(root, "rev-parse", "HEAD")
    commit(root, {".sdlc/research/1981.md": report([
        ("exponential backoff", "reuse", "lib/a.py:1"), ("retry budget", "extend", "lib/b.py:1"),
        ("exponential backoff notes", "reuse", "notes.md:1"), ("not gold", "new", "-")], at)})
    return root, first, at


def rows_of(root):
    m = tool()
    return m, m.measure(root)


def row(results, goal, capability):
    found = [r for r in results.rows if r["goal"] == goal and r["capability"] == capability]
    assert len(found) == 1, (goal, capability, results.rows)
    return found[0]


def test_gold_rows_are_the_reuse_and_extend_rows_and_non_python_is_counted_apart(tmp_path):
    root, _first, _at = built(tmp_path)
    m, results = rows_of(root)
    assert sorted((r["goal"], r["capability"]) for r in results.rows) == [
        ("1981", "exponential backoff"), ("1981", "exponential backoff notes"), ("1981", "retry budget"),
        ("2281", "exponential backoff")]
    assert [r["python"] for r in results.rows if r["capability"].endswith("notes")] == [False]
    text = m.render(results)
    assert "headline (gold is a non-test .py file): 3 rows" in text
    assert "all gold rows: 4 rows (1 not a non-test .py file)" in text


def test_wording_comes_only_from_earlier_other_goals(tmp_path):
    root, _first, _at = built(tmp_path)
    m, results = rows_of(root)
    later = row(results, "1981", "exponential backoff")
    assert later["list+wording"]["top10"] and not later["list"]["top10"]
    # 2281 searched before any report existed: neither its own nor a later one is used
    earlier = row(results, "2281", "exponential backoff")
    assert earlier["reports"] == [] and not earlier["list+wording"]["top10"]
    assert later["reports"] == [".sdlc/research/2281.md"]


def test_the_goals_own_earlier_report_is_not_wording(tmp_path):
    root, _first, at = built(tmp_path)
    again = git(root, "rev-parse", "HEAD")
    commit(root, {".sdlc/research/1981.md": report([("exponential backoff", "reuse", "lib/a.py:1")], again)})
    m, results = rows_of(root)
    assert row(results, "1981", "exponential backoff")["reports"] == [".sdlc/research/2281.md"]


def test_a_planted_later_report_is_caught_as_a_leak(tmp_path, capsys):
    root, _first, _at = built(tmp_path)
    m = tool()
    assert m.main([str(root)]) == 0
    real = m.wording_reports

    def planted(root_, commit_, goal):
        found = real(root_, commit_, goal)
        head = m._git_text(root_, "rev-parse", "HEAD")
        text = m._git_text(root_, "show", head + ":.sdlc/research/1981.md")
        return found + [(".sdlc/research/1981.md", text, [])]

    m.wording_reports = planted
    capsys.readouterr()
    assert m.main([str(root)]) == 1
    assert "LEAK: .sdlc/research/1981.md" in capsys.readouterr().err


def test_a_row_whose_commit_cannot_be_had_is_excluded_and_counted(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q")
    commit(root, {"lib/a.py": func("alpha"),           # the report is added in the root commit: no parent
                  ".sdlc/research/535.md": report([("alpha thing", "reuse", "lib/a.py:1")], "1" * 40)})
    m, results = rows_of(root)
    assert results.rows == [] and results.excluded == 1
    assert "excluded, no commit to search: 1 row(s)" in m.render(results)


def test_plain_search_ranks_by_distinct_words_not_by_hits(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q")
    head = commit(root, {"a.py": "x = 'retry'\n" * 10, "b.py": "y = 'retry budget'\n",
                         "tests/test_c.py": "retry budget delay\n"})
    m = tool()
    assert m.plain_search(root, head, ["retry", "budget"], {"a.py", "b.py"}) == ["b.py", "a.py"]


def test_top5_and_top10_are_counted_from_the_lines_the_product_shows(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q")
    files = {"m%d.py" % i: func("widget_%d" % i) for i in range(12)}
    head = commit(root, files)
    commit(root, {".sdlc/research/535.md": report([("widget", "reuse", "m6.py:1")], head)})
    m, results = rows_of(root)
    only = results.rows[0]
    order = sorted(files)                                   # equal scores are ranked by path
    assert order.index("m6.py") == 8
    assert only["list"] == {"top5": False, "top10": True, "function5": False, "function10": True}
    assert only["plain"] == {"top5": False, "top10": True}


def test_areas_are_fixed_and_fewer_than_five_is_stated(tmp_path):
    root, _first, _at = built(tmp_path)
    m, results = rows_of(root)
    text = m.render(results)
    assert "| graph | 2 |" in text and "| reuse tooling | 1 |" in text
    assert "only 2 area(s) named above have headline rows: fewer than five" in text
    assert m.area_of("681") == "graph" and m.area_of("2504") == "doctor" and m.area_of("9") == "other"


def test_the_stop_rule_is_stated_and_judged_at_top_ten(tmp_path):
    root, _first, _at = built(tmp_path)
    m, results = rows_of(root)
    assert "at least 10 points at top 10" in " ".join(m.__doc__.split())
    assert "stop rule" in m.render(results).lower()
    assert m.verdict(70, 60) == "met" and m.verdict(69, 60) == "not met"
