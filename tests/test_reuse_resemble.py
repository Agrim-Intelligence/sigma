"""`reuse.py resemble` and the reviewer brief's list (#2492): new functions that resemble existing ones.

A list, never a finding: no test here expects a non-zero exit from a resemblance. Every test builds a throwaway
git repository with an `origin/main` ref, unless it is about the fallback when there is none.
"""
import importlib.util
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "skills" / "sigma-loop" / "scripts"
SCRIPT = SCRIPTS / "reuse_resemble.py"
REUSE = SCRIPTS / "reuse.py"
HEADING = "New functions that resemble existing ones (a list, not a finding). For each: if one changes, must the other?"


def _load(name, path):
    assert path.is_file(), "%s does not exist" % path
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def mod():
    return _load("reuse_resemble_under_test", SCRIPT)


def context():
    return _load("review_context_under_resemble_test", SCRIPTS / "review_context.py")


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


def func(name, limit=10, op=">", item="item", total="total"):
    """A function large enough to pass the floor; same shape for every argument."""
    return ('def %s(%ss):\n    """Doc."""\n    %s = 0\n    for %s in %ss:\n        if %s %s %d:\n'
            '            %s = %s + %s * 2\n        else:\n            %s -= 1\n    return str(%s), len(%ss)\n'
            % (name, item, total, item, item, item, op, limit, total, total, item, total, total, item))


OTHER = ('def fetch_page(url, timeout):\n    with open(url) as handle:\n        data = handle.read()\n'
         '    try:\n        return {"status": int(data[:3]), "body": data[3:].strip()}\n'
         '    except ValueError:\n        raise RuntimeError("bad page %s" % url) from None\n')
SMALL = "def tiny_one(a):\n    return a + 1\n"


def repo(tmp_path, files, base_ref=True, name="proj"):
    root = tmp_path / name
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True, capture_output=True)
    write(root, {".gitignore": ".sdlc/state/\n", **files})
    commit(root)
    if base_ref:
        git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
        git(root, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    (root / ".sdlc").mkdir(exist_ok=True)
    return root


def report(root, **kwargs):
    return mod().report(str(root / ".sdlc"), "7", **kwargs)


def pairs(lines):
    return [ln for ln in lines if ln.startswith("- ") and " resembles " in ln]


def near_copy(tmp_path, **kwargs):
    root = repo(tmp_path, {"a.py": func("total_over") + "\n\n" + OTHER}, **kwargs)
    write(root, {"b.py": func("sum_above", item="entry", total="acc")})
    commit(root, "copy")
    return root


# ------------------------------------------------------------------------------------------ what is listed

def test_a_renamed_near_copy_is_listed_with_both_places(tmp_path):
    lines = report(near_copy(tmp_path))
    assert lines[0] == HEADING
    assert pairs(lines) == ["- b.py:1 sum_above resembles a.py:1 total_over (1.00)"], lines


def test_a_look_alike_with_different_rules_is_listed_and_nothing_is_refused(tmp_path):
    # a longer body: in a 35-node function one changed operator already moves 4 of 32 grams (0.78, not listed)
    extra = "    report = {name: count for name, count in pairs if count}\n    return sorted(report, key=str)\n"
    root = repo(tmp_path, {"a.py": func("adult_total", limit=18) + extra})
    write(root, {"b.py": func("discount_total", limit=65, op=">=") + extra})
    commit(root, "rule")
    lines = report(root)
    assert len(pairs(lines)) == 1 and "discount_total resembles a.py:1 adult_total" in pairs(lines)[0], lines
    done = subprocess.run([sys.executable, str(REUSE), "resemble", ".sdlc", "7"], cwd=str(root),
                          capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    assert HEADING in done.stdout


def test_changed_literals_alone_leave_the_shape_identical(tmp_path):
    root = repo(tmp_path, {"a.py": func("total_over", limit=10)})
    write(root, {"b.py": func("sum_above", limit=99999, item="entry", total="acc").replace(
        '"""Doc."""', '"""Other words."""').replace("* 2", "* 7")})
    assert pairs(report(root)) == ["- b.py:1 sum_above resembles a.py:1 total_over (1.00)"]


def test_an_unrelated_function_and_one_under_the_floor_are_not_listed(tmp_path):
    root = repo(tmp_path, {"a.py": func("total_over") + "\n\n" + SMALL})
    write(root, {"b.py": OTHER + "\n\n" + SMALL.replace("tiny_one", "tiny_two")})
    commit(root, "new")
    lines = report(root)
    assert pairs(lines) == [], lines
    assert lines == ["no added function resembles an existing one (1 added, compared with 2 functions)"]


def test_uncommitted_and_untracked_files_are_seen(tmp_path):
    root = repo(tmp_path, {"a.py": func("total_over"), "c.py": "x = 1\n"})
    write(root, {"b.py": func("untracked_copy"), "c.py": "x = 1\n\n\n" + func("edited_copy")})
    found = " ".join(pairs(report(root)))
    assert "untracked_copy" in found and "edited_copy" in found, found


def test_an_unchanged_pair_already_on_the_base_is_not_listed(tmp_path):
    root = repo(tmp_path, {"a.py": func("total_over"), "b.py": func("sum_above")})
    write(root, {"b.py": func("sum_above") + "\n\nX = 1\n"})
    assert pairs(report(root)) == []


def test_a_moved_file_does_not_list_against_its_deleted_self(tmp_path):
    root = repo(tmp_path, {"a.py": func("total_over")})
    git(root, "mv", "a.py", "moved.py")
    commit(root, "move")
    assert pairs(report(root)) == []


def test_test_files_are_ignored_on_both_sides(tmp_path):
    root = repo(tmp_path, {"tests/helpers.py": func("existing_in_tests")})
    write(root, {"b.py": func("new_in_code")})
    commit(root, "new")
    assert pairs(report(root)) == []
    other = repo(tmp_path, {"a.py": func("existing_in_code")}, name="second")
    write(other, {"test_b.py": func("new_in_tests"), "test_broken.py": "def (:\n"})
    lines = report(other)
    assert lines == ["no added function resembles an existing one (no changed Python file)"], lines


def test_scripts_kept_beside_sdlc_records_are_not_compared(tmp_path):
    root = repo(tmp_path, {".sdlc/research/1-measure.py": func("existing_in_records")})
    write(root, {"b.py": func("new_in_code")})
    assert pairs(report(root)) == []


def test_two_new_copies_are_listed_once(tmp_path):
    root = repo(tmp_path, {"c.py": "x = 1\n"})
    write(root, {"a.py": func("first_copy"), "b.py": func("second_copy")})
    assert len(pairs(report(root))) == 1


def test_only_files_inside_the_project_root_are_read(tmp_path):
    top = repo(tmp_path, {"outside.py": func("total_over"), "proj/inner.py": "x = 1\n"}, name="mono")
    write(top, {"proj/b.py": func("sum_above"), "also_outside.py": func("sum_outside")})
    (top / "proj" / ".sdlc").mkdir()
    lines = mod().report(str(top / "proj" / ".sdlc"), "7")
    assert pairs(lines) == [] and "outside" not in " ".join(lines), lines
    # a committed change under the root is seen, against code under the root only
    write(top, {"proj/inner.py": func("inner_total")})
    commit(top, "committed copy")
    found = " ".join(pairs(mod().report(str(top / "proj" / ".sdlc"), "7")))
    assert "inner.py:1 inner_total" in found and "outside" not in found, found


def test_a_goals_worktree_of_a_project_below_the_top_is_read_in_the_project_only(tmp_path):
    top = repo(tmp_path, {"outside.py": func("total_over"), "proj/inner.py": "x = 1\n"}, name="mono")
    tree = tmp_path / "wt"
    git(top, "worktree", "add", "-q", "-b", "sdlc/7", str(tree))
    write(tree, {"proj/b.py": func("sum_above"), "also_outside.py": func("sum_outside")})
    write(top, {"proj/.sdlc/state/work/7.json": '{"worktree": "%s"}' % tree.as_posix()})
    lines = mod().report(str(top / "proj" / ".sdlc"), "7")
    assert pairs(lines) == [] and "outside" not in " ".join(lines), lines
    write(tree, {"proj/inner.py": func("inner_total")})
    found = " ".join(pairs(mod().report(str(top / "proj" / ".sdlc"), "7")))
    assert "inner.py:1 inner_total" in found and "outside" not in found, found


def test_a_cat_file_that_fails_is_reported_not_compared_as_all_new(tmp_path, monkeypatch):
    root = near_copy(tmp_path)
    m = mod()
    candidates = m._candidates()
    real = candidates._git

    def dies(where, *args, **kwargs):
        if args[0] == "cat-file":
            return subprocess.CompletedProcess(args, 128, b"", b"fatal: broken")
        return real(where, *args, **kwargs)

    monkeypatch.setattr(candidates, "_git", dies)
    lines = m.report(str(root / ".sdlc"), "7")
    assert lines == ["resemblance unavailable: git could not run (CalledProcessError)"], lines

# ------------------------------------------------------------------------------------------ bounds and failures

def test_a_file_that_does_not_parse_is_named_and_the_rest_is_compared(tmp_path):
    root = near_copy(tmp_path)
    write(root, {"broken.py": "def (:\n"})
    lines = report(root)
    assert len(pairs(lines)) == 1
    assert "does not parse, not compared: broken.py" in lines


def test_an_oversize_file_is_named_and_not_read(tmp_path):
    root = near_copy(tmp_path)
    write(root, {"huge.py": func("huge_copy") + "#" + "x" * (1024 * 1024)})
    lines = report(root)
    assert "over 1 MiB, not compared: huge.py" in lines
    assert "huge_copy" not in " ".join(pairs(lines))


def test_more_than_200_changed_files_says_how_many_were_not_read(tmp_path):
    root = repo(tmp_path, {"a.py": func("total_over")})
    write(root, {"n%03d.py" % i: "x = 1\n" for i in range(203)})
    assert "3 changed file(s) past the 200-file limit not compared" in report(root)


def test_more_than_20_pairs_are_cut_with_the_count(tmp_path):
    root = repo(tmp_path, {"a.py": func("total_over")})
    write(root, {"b.py": "\n\n".join(func("copy_%02d" % i) for i in range(23))})
    lines = report(root)
    assert len(pairs(lines)) == 20 and "... and 3 more" in lines, lines


def test_the_time_limit_says_how_far_it_got(tmp_path):
    root = near_copy(tmp_path)
    now = iter([0.0] + [61.0] * 1000)
    lines = report(root, clock=lambda: next(now))
    assert pairs(lines) == []
    assert any(ln.startswith("stopped at the 60 s limit: compared 0 of 1 added function(s)") for ln in lines), lines


def test_the_memory_budget_of_the_machine_stops_the_comparison(tmp_path):
    root = near_copy(tmp_path)

    class Tiny:
        available = 2

    lines = report(root, sample=lambda: Tiny())
    assert pairs(lines) == []
    assert any(ln.startswith("stopped at the memory budget: compared 0 of ") for ln in lines), lines


def test_a_file_too_large_for_the_memory_budget_is_skipped_and_named(tmp_path):
    root = near_copy(tmp_path)
    write(root, {"wide.py": func("wide_copy") + "#" + "x" * (900 * 1024)})      # 900 KiB needs 90 MiB
    m = mod()
    peak = m._graph()._peak_bytes()

    class Small:
        available = 2 * (peak + 60 * 1024 * 1024)

    lines = m.report(str(root / ".sdlc"), "7", sample=lambda: Small())
    assert "too large for the memory budget, not compared: wide.py" in lines, lines
    assert len(pairs(lines)) == 1, lines


def test_an_unreadable_memory_reading_is_unavailable(tmp_path):
    root = near_copy(tmp_path)
    m = mod()
    guard = m._graph()._load("resource_guard")

    def refuse():
        raise guard.Unsupported("no /proc")

    lines = m.report(str(root / ".sdlc"), "7", sample=refuse)
    assert len(lines) == 1 and lines[0].startswith("resemblance unavailable: cannot read this machine's memory"), lines


def test_no_base_ref_falls_back_to_head_and_says_so(tmp_path):
    root = repo(tmp_path, {"a.py": func("total_over")}, base_ref=False)
    write(root, {"b.py": func("sum_above")})
    lines = report(root)
    assert len(pairs(lines)) == 1
    assert any("compared with HEAD" in ln for ln in lines), lines


def test_a_directory_that_is_not_git_is_unavailable_and_exits_zero(tmp_path):
    (tmp_path / ".sdlc").mkdir()
    done = subprocess.run([sys.executable, str(REUSE), "resemble", ".sdlc", "7"], cwd=str(tmp_path),
                          capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    assert done.stdout.startswith("resemblance unavailable: ")
    usage = subprocess.run([sys.executable, str(REUSE), "resemble", ".sdlc"], cwd=str(tmp_path),
                           capture_output=True, text=True, timeout=120)
    assert usage.returncode == 2


def spy_reads(m, monkeypatch):
    """The specs whose content git was asked for (`cat-file --batch`, not `--batch-check`)."""
    asked = []
    candidates = m._candidates()
    real = candidates._git

    def watch(where, *args, **kwargs):
        if args == ("cat-file", "--batch"):
            asked.extend(kwargs["data"].decode().split())
        return real(where, *args, **kwargs)

    monkeypatch.setattr(candidates, "_git", watch)
    return asked


def test_a_huge_base_version_is_named_and_never_read(tmp_path, monkeypatch):
    big = func("total_over") + "#" + "x" * (1024 * 1024)
    root = repo(tmp_path, {"a.py": big, "c.py": func("kept_total")})
    write(root, {"a.py": func("sum_above")})             # shrunk to one small function
    m = mod()
    asked = spy_reads(m, monkeypatch)
    lines = m.report(str(root / ".sdlc"), "7")
    assert "base version over 1 MiB, added functions unknown, not compared: a.py" in lines, lines
    assert pairs(lines) == [], lines                     # what was added cannot be known: nothing is claimed
    assert not [s for s in asked if s.endswith(":a.py")], asked


def test_a_modified_file_that_stays_huge_is_named_once_and_neither_side_is_read(tmp_path, monkeypatch):
    big = func("total_over") + "#" + "x" * (1024 * 1024)
    root = repo(tmp_path, {"a.py": big})
    write(root, {"a.py": big + "\n\n" + func("sum_above")})
    m = mod()
    asked = spy_reads(m, monkeypatch)
    lines = m.report(str(root / ".sdlc"), "7")
    assert "over 1 MiB, not compared: a.py" in lines, lines
    assert not any("base version" in ln for ln in lines), lines
    assert asked == [], asked


def test_a_base_version_too_large_for_the_memory_budget_is_named_and_never_read(tmp_path, monkeypatch):
    root = repo(tmp_path, {"a.py": func("total_over") + "#" + "x" * (900 * 1024)})      # 900 KiB needs 90 MiB
    write(root, {"a.py": func("sum_above")})
    m = mod()
    asked = spy_reads(m, monkeypatch)
    peak = m._graph()._peak_bytes()

    class Small:
        available = 2 * (peak + 60 * 1024 * 1024)

    lines = m.report(str(root / ".sdlc"), "7", sample=lambda: Small())
    assert ("base version too large for the memory budget, added functions unknown, not compared: a.py"
            in lines), lines
    assert asked == [], asked


def test_a_docstring_on_one_side_only_does_not_change_the_shape(tmp_path):
    root = repo(tmp_path, {"a.py": func("total_over")})
    write(root, {"b.py": func("sum_above").replace('    """Doc."""\n', "")})
    assert pairs(report(root)) == ["- b.py:1 sum_above resembles a.py:1 total_over (1.00)"]


EXTRA = "    report = {name: count for name, count in pairs if count}\n    return sorted(report, key=str)\n"


def test_the_closest_match_is_the_one_listed_wherever_it_sits(tmp_path):
    exact, near = func("exact") + EXTRA, func("near", op=">=") + EXTRA
    for name, files in (("near_first", {"a.py": near, "b.py": exact}), ("near_last", {"a.py": exact, "b.py": near})):
        root = repo(tmp_path, files, name=name)
        write(root, {"n.py": func("added") + EXTRA})
        found = pairs(report(root))
        assert len(found) == 1 and " exact (1.00)" in found[0], (name, found)


def test_equal_matches_list_the_first_by_path(tmp_path):
    # z.py is changed, so it is read before the unchanged a.py
    root = repo(tmp_path, {"a.py": func("first_by_path"), "z.py": func("later_by_path")})
    write(root, {"z.py": func("later_by_path") + "\n\n" + func("added")})
    assert pairs(report(root)) == ["- z.py:12 added resembles a.py:1 first_by_path (1.00)"]


def test_the_time_limit_is_checked_while_one_function_is_being_compared(tmp_path):
    root = repo(tmp_path, {"a.py": "\n\n".join(func("old_%03d" % i) for i in range(600))})
    write(root, {"b.py": func("added")})
    # started, one existing file, one added function: all in time; then the limit passes
    now = iter([0.0, 0.0, 0.0] + [61.0] * 100)
    lines = report(root, clock=lambda: next(now))
    assert pairs(lines) == []
    assert any(ln.startswith("stopped at the 60 s limit: compared 0 of 1 added function(s)") for ln in lines), lines


# ------------------------------------------------------------------------------------------ the review brief

def brief(root, phase):
    return context().brief(str(root / ".sdlc"), "7", phase, repo_root=str(root))


def test_the_review_brief_holds_the_list_for_code_and_pr_review_only(tmp_path):
    root = near_copy(tmp_path)
    for phase in ("code-review", "pr-review"):
        text = brief(root, phase)
        assert HEADING in text and "sum_above resembles a.py:1 total_over" in text, phase
        assert "if one changes, must the other?" in text
    assert HEADING not in brief(root, "plan-review")


def test_the_review_brief_holds_nothing_when_there_is_nothing(tmp_path):
    root = repo(tmp_path, {"a.py": func("total_over")})
    assert "resemble" not in brief(root, "code-review")
    write(root, {"b.py": OTHER})
    assert "resemble" not in brief(root, "code-review")
    plain = tmp_path / "plain"
    (plain / ".sdlc").mkdir(parents=True)
    write(root, {"b.py": func("sum_above")})       # the control: with something to say, it is said
    assert "resemble" in brief(root, "code-review")


def test_the_review_brief_survives_a_raising_module(tmp_path):
    root = near_copy(tmp_path)
    assert "sum_above resembles" in brief(root, "code-review")      # the control: the unbroken brief says it
    m = context()
    real = m._load

    def load(name):
        if name == "reuse_resemble":
            raise RuntimeError("boom")
        return real(name)

    m._load = load
    text = m.brief(str(root / ".sdlc"), "7", "code-review", repo_root=str(root))
    assert "# Independent review brief" in text and "sum_above resembles" not in text
    assert "## Resemblance\nresemblance unavailable: RuntimeError\n" in text + "\n", text


def test_the_review_brief_says_when_resemblance_is_unavailable_and_why(tmp_path):
    fresh = tmp_path / "fresh"
    (fresh / ".sdlc").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(fresh)], check=True, capture_output=True)     # a checkout, no commit
    damaged = tmp_path / "damaged"
    (damaged / ".sdlc").mkdir(parents=True)
    (damaged / ".git").write_text("gitdir: %s\n" % (tmp_path / "gone"), encoding="utf-8")   # git dies on it
    for root in (fresh, damaged):
        for phase in ("code-review", "pr-review"):
            text = brief(root, phase)
            assert "## Resemblance\nresemblance unavailable: not a git checkout with a commit" in text, (root, phase)


def test_the_review_brief_says_when_git_times_out(tmp_path, monkeypatch):
    root = near_copy(tmp_path)
    m = mod()

    def hangs(where, *args, **kwargs):
        raise subprocess.TimeoutExpired("git", 1)

    monkeypatch.setattr(m._candidates(), "_git", hangs)
    assert m.section(str(root / ".sdlc"), "7") == "## Resemblance\nresemblance unavailable: git could not run (TimeoutExpired)"


def test_the_review_brief_holds_nothing_outside_a_git_checkout_and_the_command_says_why(tmp_path):
    plain = tmp_path / "plain"
    (plain / ".sdlc").mkdir(parents=True)
    write(plain, {"a.py": func("total_over")})
    for phase in ("code-review", "pr-review"):
        assert "resembl" not in brief(plain, phase).lower(), phase
    assert report(plain) == ["resemblance unavailable: not a git checkout"]
