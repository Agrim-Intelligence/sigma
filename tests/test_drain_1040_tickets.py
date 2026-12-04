"""#2336, #2337, #2338, #2339, #2340: the five small defects of the first affected-only / before-run week.

Each test names the ticket it pins. Real git and real CLI processes where the defect lives at a process boundary
(`before_run.py` printing, `work.py commit -m`, `acceptance.py` refusal); the pure parse (`derive`) is called directly.
"""
import importlib.util
import json
import os
import pathlib
import re
import shlex
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
S = ROOT / "skills" / "sigma-loop" / "scripts"


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def script(name):
    return load(S / f"{name}.py", name)


# ------------------------------------------------------------------------------------------------ #2336

@pytest.mark.parametrize("command", [
    "pytest -q -p no:cacheprovider",
    "python -m pytest -q -p no:cacheprovider -x",
    "python3 -m pytest -p no:cacheprovider -q --tb=short",
    "pytest -n auto",
    "pytest -n 4 -q",
    "pytest -n {workers} -q",
    "python3 -m pytest -q -n logical -p xdist",
])
def test_2336_common_self_contained_options_derive_a_selection_command(command):
    assert script("affected_tests").derive(command) == command + " {files}"


@pytest.mark.parametrize("command", [
    "pytest -p",                       # -p needs its value
    "pytest -q -p",
    "pytest -p tests/test_a.py",       # a path is not a plugin name
    "pytest -p no:cacheprovider tests",  # a trailing path would run everything
    "pytest -n",
    "pytest -n tests",
    "pytest -n auto tests",
    "pytest -n -q",
    "pytest -n auto -n",
    "pytest -p $X",
    "pytest -p a;b",
])
def test_2336_a_flag_value_that_could_be_a_path_or_is_missing_still_runs_the_full_command(command):
    assert script("affected_tests").derive(command) is None


def test_2336_the_plan_skill_says_to_write_the_test_map():
    text = (ROOT / "skills/sigma-plan/SKILL.md").read_text(encoding="utf-8")
    assert "## Test map" in text
    # the instruction runs a command that exists
    m = re.search(r'sigma-loop/scripts/reuse\.py brief \.sdlc "<goal>" plan', text)
    assert m, "the skill should name the command that prints the Test map skeleton"
    assert (S / "reuse.py").is_file()


# ------------------------------------------------------------------------------------------------ #2337, #2338

def _before_module():
    spec = importlib.util.spec_from_file_location("t2320", ROOT / "tests/test_before_run_2320.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_2337_a_before_run_that_does_not_select_prints_and_records_why(tmp_path):
    t = _before_module()
    root = t.ready(tmp_path)                     # base is main, not a feature branch
    r = t.record(root)
    assert r.returncode == 0, r.stderr
    row = t.rows(root)[-1]
    assert row["selection"] is None
    assert "feature" in row["selection_reason"]
    assert "BEFORE-RUN" in r.stdout and "full" in r.stdout and row["selection_reason"] in r.stdout


def test_2337_the_reason_when_affected_only_is_off_is_that(tmp_path):
    t = _before_module()
    root = t.ready(tmp_path, verify={"affected": {"enabled": False}})
    r = t.record(root)
    assert r.returncode == 0, r.stderr
    row = t.rows(root)[-1]
    assert "off" in row["selection_reason"] and row["selection_reason"] in r.stdout


def test_2337_a_full_fallback_inside_the_selection_carries_the_selectors_own_reason(tmp_path):
    t = _before_module()
    affected = {"affected": {"enabled": True, "command": f'"{sys.executable}" -m pytest -q {{files}}'}}
    root = t.project(tmp_path, verify=affected)
    t.git(root, "branch", "feature/u")
    t.git(root, "remote", "add", "origin", str(root))
    t.git(root, "fetch", "-q", "origin")
    t.work_record(root, "feature/u", "main", remote="origin")
    (root / ".sdlc/plans/0001-x.md").write_text("# Plan\n\n## Tests\n- `tests/test_new.py`\n")   # no Test map
    t.approve_plan(root)
    r = t.record(root)
    assert r.returncode == 0, r.stderr
    row = t.rows(root)[-1]
    assert row["selection"] is None and "Test map" in row["selection_reason"]
    assert "Test map" in r.stdout


def test_2337_a_selected_run_records_no_reason_and_prints_no_full_line(tmp_path):
    t = _before_module()
    affected = {"affected": {"enabled": True, "command": f'"{sys.executable}" -m pytest -q {{files}}'}}
    root = t.project(tmp_path, verify=affected)
    (root / "tests/test_mapped.py").write_text("def test_m():\n    assert True\n")
    t.commit(root, "mapped")
    t.git(root, "branch", "feature/u")
    t.git(root, "remote", "add", "origin", str(root))
    t.git(root, "fetch", "-q", "origin")
    t.work_record(root, "feature/u", "main", remote="origin")
    (root / ".sdlc/plans/0001-x.md").write_text("# Plan\n\n## Test map\n- AC-1: tests/test_mapped.py::test_m\n")
    t.approve_plan(root)
    r = t.record(root)
    row = t.rows(root)[-1]
    assert row["selection"] == ["tests/test_mapped.py"] and row.get("selection_reason") is None
    assert "ran the full" not in r.stdout


def test_2338_the_suggested_command_is_runnable_as_printed(tmp_path):
    t = _before_module()
    root = t.ready(tmp_path)
    r = t.start(root)
    assert r.returncode == 2
    m = re.search(r"`(python3 [^`]*before_run\.py[^`]* record [^`]*)`", r.stderr)
    assert m, r.stderr
    cmd = m.group(1)
    assert "${" not in cmd and "CLAUDE_SKILL_DIR" not in cmd
    # run it exactly as printed, through a shell, in the project's directory
    p = subprocess.run(cmd, shell=True, cwd=root, capture_output=True, text=True,
                       env={k: v for k, v in t.ENV.items() if k != "CLAUDE_SKILL_DIR"})
    assert p.returncode == 0, (cmd, p.stdout, p.stderr)
    assert "BEFORE-RUN" in p.stdout
    assert t.start(root).returncode == 0


def test_2338_the_command_survives_a_path_with_spaces(tmp_path):
    cmd = script("before_run").command(".sdlc", "0001-x.md")
    parts = shlex.split(cmd)
    assert parts[0] == "python3" and pathlib.Path(parts[1]).is_file() and parts[2:] == ["record", ".sdlc", "0001-x.md"]


# ------------------------------------------------------------------------------------------------ #2339

ONE = "## Done when\n- [ ] Only one sentence.\n"


class Source:
    def __init__(self, body):
        self.body = body

    def fetch_title_body(self, goal):
        return {"title": "t", "body": self.body}

    def fetch_comments_strict(self, goal):
        return {"comments": []}

    def note(self, goal, text):
        raise AssertionError("nothing may be posted for a refusal")


def test_2339_a_short_done_when_refusal_gives_the_exact_next_command_with_draft(tmp_path):
    a = script("acceptance")
    with pytest.raises(ValueError) as err:
        a.record(tmp_path / ".sdlc", "42", source=Source(ONE), config={})
    text = str(err.value)
    m = re.search(r"`(python3 [^`]*acceptance\.py[^`]*)`", text)
    assert m, text
    argv = shlex.split(m.group(1))
    assert argv[0] == "python3" and pathlib.Path(argv[1]).is_file()
    assert argv[2:5] == ["record", str(tmp_path / ".sdlc"), "42"] and argv[5] == "--draft"
    assert "drafted" in text                         # the operator is told the record will be marked drafted
    assert not (tmp_path / ".sdlc/acceptance/42.md").exists()


def test_2339_a_missing_done_when_refusal_also_gives_the_command(tmp_path):
    a = script("acceptance")
    with pytest.raises(ValueError) as err:
        a.record(tmp_path / ".sdlc", "42", source=Source("just prose\n"), config={})
    assert "--draft" in str(err.value) and "acceptance.py" in str(err.value) and "record" in str(err.value)


def test_2339_nothing_is_invented_the_printed_command_needs_a_file_the_operator_writes(tmp_path):
    a = script("acceptance")
    with pytest.raises(ValueError):
        a.record(tmp_path / ".sdlc", "42", source=Source(ONE), config={})
    assert not (tmp_path / ".sdlc/acceptance").exists()


# ------------------------------------------------------------------------------------------------ #2340

def _work_repo(tmp_path):
    repo = tmp_path / "wrepo"
    (repo / ".sdlc" / "state").mkdir(parents=True)
    (repo / ".sdlc" / "config.json").write_text(json.dumps({"work": {"enabled": True}}))
    env = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}

    def git(*a):
        return subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True, text=True,
                              env={**os.environ, **env}).stdout.strip()
    git("init", "-q", "-b", "main")
    git("config", "user.email", "t@example.com")
    git("config", "user.name", "T")
    git("config", "commit.gpgsign", "false")
    (repo / ".gitignore").write_text(".sdlc/\n")
    (repo / "a.py").write_text("x = 1\n")
    git("add", "--", ".gitignore", "a.py")
    git("commit", "-q", "-m", "base")
    work = script("work")
    work._save(str(repo / ".sdlc"), "0001-x.md", {"worktree": str(repo), "branch": "main", "base": "main",
                                                  "remote": "origin", "pr": ""})
    (repo / "b.py").write_text("y = 2\n")
    return repo, git, env


def _commit(repo, env, *args):
    return subprocess.run([sys.executable, str(S / "work.py"), "commit", str(repo / ".sdlc"), "0001-x.md", *args],
                          capture_output=True, text=True, cwd=repo, env={**os.environ, **env, "SIGMA_ALLOW_COEXIST": "1"})


@pytest.mark.parametrize("flag", ["--message", "-m"])
def test_2340_commit_uses_the_message_given_either_way(tmp_path, flag):
    repo, git, env = _work_repo(tmp_path)
    p = _commit(repo, env, flag, "feat: the words I chose")
    assert p.returncode == 0, (p.stdout, p.stderr)
    assert git("log", "-1", "--format=%s") == "feat: the words I chose"


def test_2340_a_dangling_or_conflicting_message_option_is_refused_and_commits_nothing(tmp_path):
    repo, git, env = _work_repo(tmp_path)
    before = git("rev-parse", "HEAD")
    for args in (["-m"], ["--message"], ["-m", "one", "--message", "two"]):
        p = _commit(repo, env, *args)
        assert p.returncode == 2 and "message" in p.stderr, (args, p.stdout, p.stderr)
        assert git("rev-parse", "HEAD") == before
