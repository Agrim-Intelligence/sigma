"""#2509: three identical verify failures with an unchanged diff park the goal.

Attempts run `loop.py verify` as a subprocess, so every count crosses a restart. The cases that need a source or a
run outcome no subprocess can produce (a park that does not land, a guard timeout) run `verify_goal` in process.
"""
import importlib.util
import json
import os
import pathlib
import subprocess
import sys
import types

import pytest

HERE = pathlib.Path(__file__).resolve().parent
S = HERE.parent / "skills" / "sigma-loop" / "scripts"
GOAL = "0001-x"

SCRIPT = """import json, pathlib, sys
mode = json.loads(pathlib.Path(sys.argv[1]).read_text())
for name, text in mode.get("append", {}).items():
    with open(name, "a") as fh:
        fh.write(text)
for name, text in mode.get("write", {}).items():
    pathlib.Path(name).write_text(text)
sys.stdout.write(mode["out"])
sys.exit(mode["rc"])
"""


def _mod(name):
    spec = importlib.util.spec_from_file_location("np2509_" + name, S / (name + ".py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


loop = _mod("loop")


def rules():
    assert (S / "no_progress.py").exists(), "no_progress.py is missing"
    return _mod("no_progress")

ENV = {"SIGMA_RESOURCE_MODE": "off"}


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True).stdout.strip()


def ids_output(*ids):
    lines = ["====== short test summary info ======"] + ["FAILED %s - AssertionError" % i for i in ids]
    return "\n".join(lines) + "\n====== %d failed, 3 passed in 1.2s ======\n" % len(ids)


class Project:
    def __init__(self, tmp_path):
        self.root = tmp_path / "repo"
        self.ext = tmp_path / "ext"
        self.sdlc = self.root / ".sdlc"
        (self.sdlc / "goals").mkdir(parents=True)
        self.ext.mkdir()
        (self.ext / "v.py").write_text(SCRIPT)
        self.mode = self.ext / "mode.json"
        self.command = "%s %s %s" % (sys.executable, self.ext / "v.py", self.mode)
        self.config({})
        (self.sdlc / "goals" / (GOAL + ".md")).write_text("---\nstatus: in_progress\n---\nfix it\n")
        (self.root / "a.txt").write_text("a\n")
        git(self.root, "init", "-q")
        git(self.root, "config", "user.email", "t@example.test")
        git(self.root, "config", "user.name", "t")
        git(self.root, "config", "commit.gpgsign", "false")
        git(self.root, "add", "a.txt")
        git(self.root, "commit", "-qm", "base")
        git(self.root, "config", "--local", "sigma.allowRepositoryShellCommands", "true")
        self.set()

    def config(self, extra):
        data = {"verify": {"command": self.command}, "resource": {"mode": "off"},
                "discovery": {"source": "local-goals"}, "work": {"enabled": False}}
        data.update(extra)
        (self.sdlc / "config.json").write_text(json.dumps(data))

    def set(self, out="boom\nAssertionError: x != y\n", rc=1, **extra):
        self.mode.write_text(json.dumps(dict({"out": out, "rc": rc}, **extra)))

    def cli(self, *args):
        return subprocess.run([sys.executable, str(S / "loop.py"), *args], capture_output=True, text=True,
                              cwd=self.root, env=dict(os.environ, **ENV), timeout=120)

    def run(self, goal=GOAL):
        return self.cli("verify", str(self.sdlc), goal)

    def evidence(self, goal=GOAL):
        return self.sdlc / "state" / "verify" / (goal + ".json")

    def block(self, goal=GOAL):
        return json.loads(self.evidence(goal).read_text()).get("repeat")

    def count(self, goal=GOAL):
        return (self.block(goal) or {}).get("count")

    def status(self):
        text = (self.sdlc / "goals" / (GOAL + ".md")).read_text()
        return [l.split(":", 1)[1].strip() for l in text.splitlines() if l.startswith("status:")][0]

    def set_status(self, status):
        (self.sdlc / "goals" / (GOAL + ".md")).write_text("---\nstatus: %s\n---\nfix it\n" % status)

    def queue(self):
        q = self.sdlc / "state" / "review-queue.md"
        found = list(self.sdlc.rglob("review-queue.md"))
        return found[0].read_text() if found else (q.read_text() if q.exists() else "")


@pytest.fixture
def p(tmp_path, monkeypatch):
    for key, value in ENV.items():
        monkeypatch.setenv(key, value)
    return Project(tmp_path)


def reds(p, n, goal=GOAL):
    done = None
    for _ in range(n):
        done = p.run(goal)
    return done


def inproc(p, goal=GOAL):
    return loop.verify_goal(str(p.sdlc), goal)


# ---- the park -------------------------------------------------------------------------------------------------

def test_third_identical_failure_parks_not_second(p):
    for n in (1, 2):
        done = p.run()
        assert done.returncode == 1, done.stderr
        assert p.count() == n and p.status() == "in_progress"
    done = p.run()
    assert done.returncode == 7, done.stdout + done.stderr
    assert p.count() == 3 and p.block()["parked"] is True and len(p.block()["attempts"]) == 3
    assert p.status() == "parked"
    assert "do NOT run loop.py record" in done.stderr


HOME = "/".join(("", "home", "jdoe"))  # assembled, so the leak scan of this tree sees no home path


def test_park_record_shows_signature_and_attempts(p):
    reds(p, 3)
    assert p.count() == 3
    block, queue = p.block(), p.queue()
    assert block["signature"] in queue
    for n, attempt in enumerate(block["attempts"], 1):
        assert "attempt %d:" % n in queue
        assert attempt["head"][:12] in queue
    assert "No failing test ids were read" in queue
    assert ".sdlc/state/verify/%s.json" % GOAL in queue


def test_park_text_never_carries_output_lines(p):
    """The park text is a public comment; output lines hold home paths and hostnames."""
    p.set(out="host build-box-17.internal\nFileNotFoundError: " + HOME + "/secret-project/x\n")
    assert reds(p, 3).returncode == 7
    queue = p.queue()
    assert "No progress" in queue
    for piece in ("build-box-17", "jdoe", "secret-project", "FileNotFoundError"):
        assert piece not in queue
        assert piece not in json.dumps(p.block())


def test_park_text_publishes_ids_without_parameters_or_home_paths(p):
    """Ids reach a public comment: the parameter part and home paths do not; the local block keeps them whole."""
    ids = ("tests/t.py::test_load[" + HOME + "/secret-project/cfg.yml]",
           HOME + "/work/acme/tests/test_y.py::test_a",
           "tests/t.py::test_h[build-box-17.internal-jdoe@corp.example]",
           "tests/t.py::test_s[build-box-18.internal - zed@corp.example]")
    p.set(out=ids_output(*ids).replace("AssertionError", "OSError: tail-marker-41 /srv/tail-dir"))
    assert reds(p, 3).returncode == 7
    queue = p.queue()
    for piece in ("jdoe", "secret-project", "acme", "build-box", "corp.example", "zed", "tail-marker-41",
                  "tail-dir"):
        assert piece not in queue
    for shown in ("tests/t.py::test_load[…]", "tests/t.py::test_h[…]", "tests/t.py::test_s[…]", "[path]"):
        assert shown in queue
    assert ids[0] in p.block()["ids"]


def test_park_text_redacts_before_truncating():
    planted = "ghp_" + "A1b2C3d4" * 5
    text = rules().detail(_block(ids=["t::" + "z" * 180 + "_" + planted]), "e.json", loop.sources._MARKER_TOKEN_RE)
    assert "t::zzz" in text and "ghp_" not in text


def test_parked_stdout_is_one_line(p, monkeypatch, capsys):
    class Noisy:
        def park(self, goal, reason):
            print("noise from the source")

    monkeypatch.setattr(loop.sources, "get_source", lambda sdlc, config: Noisy())
    monkeypatch.chdir(p.root)
    inproc(p), inproc(p)
    capsys.readouterr()
    assert inproc(p) == 7
    out = capsys.readouterr()
    assert out.out.splitlines() == ["PARKED exit=7 evidence=%s" % p.evidence()]
    assert "noise from the source" in out.err


def test_wait_call_reports_parked(p):
    reds(p, 3)
    done = p.cli("wait-call", str(p.sdlc), GOAL, "verify")
    assert done.returncode == 0, done.stderr
    assert done.stdout.startswith("PARKED exit=7")
    assert "do NOT run loop.py record" in done.stdout and "take the next goal" in done.stdout


def test_unpark_starts_at_zero(p):
    reds(p, 3)
    p.set_status("in_progress")
    done = p.run()
    assert done.returncode == 1 and p.count() == 1


@pytest.mark.parametrize("goal", ["1", GOAL])
def test_local_goal_by_number_or_stem_parks(p, goal):
    done = reds(p, 3, goal)
    assert done.returncode == 7, done.stderr
    assert p.status() == "parked"


@pytest.mark.parametrize("status", ["parked", "done"])
def test_already_terminal_goal_is_not_parked_again(p, status):
    p.set_status(status)
    done = reds(p, 3)
    assert done.returncode == 1, done.stderr
    assert p.count() == 3 and p.status() == status and p.queue().count("No progress") == 0
    assert "take the next goal" in done.stderr


@pytest.mark.parametrize("info", [{"state": "CLOSED", "labels": []},
                                  {"state": "OPEN", "labels": [{"name": "sdlc:parked"}]}])
def test_already_terminal_issue_is_not_parked_again(p, monkeypatch, info):
    parks = []

    class Issue:
        parked_label = "sdlc:parked"

        def _read_issue(self, goal, fields):
            return info

        def park(self, goal, reason):
            parks.append(goal)

    monkeypatch.setattr(loop.sources, "get_source", lambda sdlc, config: Issue())
    monkeypatch.chdir(p.root)
    codes = [inproc(p) for _ in range(3)]
    assert codes == [1, 1, 1] and parks == [] and p.count() == 3


@pytest.mark.parametrize("result", ["parked", "failed", "done"])
@pytest.mark.parametrize("goal", ["1", GOAL])
def test_terminal_record_clears_streak(p, monkeypatch, result, goal):
    reds(p, 2, goal)
    assert p.count(goal) == 2
    monkeypatch.chdir(p.root)
    path = str(p.sdlc / "goals" / (GOAL + ".md"))
    config = json.loads((p.sdlc / "config.json").read_text())
    loop._record(str(p.sdlc), loop.sources.get_source(str(p.sdlc), config), path, result, "why",
                 config=config)
    assert p.block(goal) is None
    p.set_status("in_progress")
    assert p.run(goal).returncode == 1 and p.count(goal) == 1


@pytest.mark.parametrize("mode", ["returns False", "raises"])
def test_failed_park_keeps_count_and_retries(p, monkeypatch, capsys, mode):
    parks = []

    class Broken:
        def park(self, goal, reason):
            parks.append(goal)
            if mode == "raises":
                raise RuntimeError("api down")
            return False

    monkeypatch.setattr(loop.sources, "get_source", lambda sdlc, config: Broken())
    monkeypatch.chdir(p.root)
    assert [inproc(p) for _ in range(3)] == [1, 1, 1]
    assert len(parks) == 1 and p.count() == 3 and p.block()["parked"] is False
    err = capsys.readouterr().err
    assert "--qkind failing_check" in err
    assert inproc(p) == 1
    assert len(parks) == 2 and p.count() == 4
    attempts = p.block()["attempts"]
    assert len(attempts) == 3 and attempts[-1]["at"] == max(a["at"] for a in attempts)


# ---- what resets and what does not ------------------------------------------------------------------------------

def test_different_failure_resets(p):
    reds(p, 2)
    p.set(out="boom\nAssertionError: a != b\n")
    assert p.run().returncode == 1 and p.count() == 1
    assert p.run().returncode == 1 and p.count() == 2
    p.set(out="boom\nAssertionError: a != b\n", rc=2)          # the exit code alone
    assert p.run().returncode == 1 and p.count() == 1


def test_different_failing_ids_reset(p):
    p.set(out=ids_output("t.py::a"))
    reds(p, 2)
    p.set(out=ids_output("t.py::b"))
    assert p.run().returncode == 1 and p.count() == 1


def test_exit_code_resets_with_ids(p):
    p.set(out=ids_output("t.py::a"))
    reds(p, 2)
    p.set(out=ids_output("t.py::a"), rc=2)
    assert p.run().returncode == 1 and p.count() == 1


@pytest.mark.parametrize("edit", ["tracked", "untracked"])
def test_changed_diff_resets(p, edit):
    reds(p, 2)
    (p.root / ("a.txt" if edit == "tracked" else "new.txt")).write_text("changed\n")
    assert p.run().returncode == 1 and p.count() == 1


@pytest.mark.parametrize("missing", ["before the run", "after the run"])
def test_unreadable_head_without_base_drops_streak(p, monkeypatch, capsys, missing):
    """One head read fails at a time: with both failing, either guard alone would hide the other's loss."""
    reds(p, 2)
    assert p.count() == 2
    real, calls = loop._verified_tree, []

    def tree(*args):
        calls.append(1)
        root, head, fell_back = real(*args)
        unread = len(calls) == (1 if missing == "before the run" else 2)
        return root, None if unread else head, fell_back

    monkeypatch.setattr(loop, "_verified_tree", tree)
    monkeypatch.chdir(p.root)
    assert inproc(p) == 1 and len(calls) == 2
    assert p.block() is None
    assert "diff could not be read" in capsys.readouterr().err


def test_different_planned_test_error_resets(p, monkeypatch):
    """Same output, no ids: only the planned-test error differs."""
    errors = ["planned test a is missing"]
    observe = types.SimpleNamespace(observe=lambda *a, **k: {"passed": False, "error": errors[0]})
    real = loop._load
    monkeypatch.setattr(loop, "_load", lambda name: observe if name == "red_green" else real(name))
    monkeypatch.chdir(p.root)
    assert [inproc(p), inproc(p)] == [1, 1] and p.count() == 2
    errors[0] = "planned test b is missing"
    assert inproc(p) == 1 and p.count() == 1


def test_commit_without_base_resets(p):
    reds(p, 2)
    (p.root / "a.txt").write_text("fixed\n")
    git(p.root, "commit", "-qam", "fix")
    assert p.run().returncode == 1 and p.count() == 1


def test_run_artifacts_do_not_reset(p):
    p.set(append={"cov.txt": "another line\n"})
    done = reds(p, 3)
    assert done.returncode == 7, done.stderr


def test_edit_to_run_written_file_resets(p):
    p.set(write={"gen.txt": "from the run\n"})
    reds(p, 2)
    (p.root / "gen.txt").write_text("edited by the agent\n")
    assert p.run().returncode == 1 and p.count() == 1


def test_only_consecutive_attempts_count(p):
    counts = []
    for word in ("A", "B", "A", "A"):
        p.set(out="failure %s\n" % word)
        assert p.run().returncode == 1
        counts.append(p.count())
    assert counts == [1, 1, 1, 2]


@pytest.mark.parametrize("how", ["green", "flaky", "known-flake"])
def test_pass_resets(p, monkeypatch, how):
    """`flaky` and `known-flake` stub the verdict over a red run, so only the verdict can drop the block."""
    reds(p, 2)
    assert p.count() == 2
    monkeypatch.chdir(p.root)
    if how == "green":
        p.set(out="ok\n", rc=0)
    elif how == "flaky":
        monkeypatch.setattr(loop, "_flake_verdict", lambda *a, **k: {"verdict": "unverified",
                                                                     "disagreement": "x", "ms": 0})
    else:
        monkeypatch.setattr(loop, "_known_flakes_verdict",
                            lambda *a, **k: {"accepted": True, "ids": ["t"], "base": "main"})
    assert inproc(p) == {"green": 0, "flaky": 5, "known-flake": 0}[how]
    assert p.block() is None


@pytest.mark.parametrize("rc", [127, 137])
def test_unfinished_run_neither_counts_nor_resets(p, rc):
    reds(p, 2)
    assert p.count() == 2
    before = p.block()
    p.set(out="cut off\n", rc=rc, append={"partial.log": "x\n"})
    assert p.run().returncode == 1
    after = p.block()
    assert after["count"] == 2 and after["signature"] == before["signature"]
    p.set()
    assert p.run().returncode == 7                     # the partial artifact did not reset the count


def test_edit_then_unfinished_then_red_counts_one(p):
    reds(p, 2)
    (p.root / "a.txt").write_text("edited\n")
    p.set(rc=127)
    p.run()
    p.set()
    assert p.run().returncode == 1 and p.count() == 1


@pytest.mark.parametrize("outcome", ["timeout", "stalled"])
def test_guarded_timeout_is_unfinished(p, monkeypatch, outcome):
    reds(p, 2)
    before = p.block()
    assert p.count() == 2
    guarded = types.SimpleNamespace(result=types.SimpleNamespace(outcome=outcome), hold=None, workers=1)
    monkeypatch.setattr(loop, "_execute_proving", lambda config, commands, run_commands, root, goal: (
        subprocess.CompletedProcess(commands, 1, "cut off\n", ""), ["cut off\n"], guarded))
    monkeypatch.chdir(p.root)
    assert inproc(p) == 1
    assert p.block() == before


def test_hold_and_refusal_leave_state(p, monkeypatch):
    reds(p, 2)
    assert p.count() == 2
    before = p.evidence().read_text()
    monkeypatch.chdir(p.root)
    hold = types.SimpleNamespace(reason="full", retry_after=1)
    monkeypatch.setattr(loop, "_execute_proving",
                        lambda *a: (None, [], types.SimpleNamespace(hold=hold, shed=False)))
    assert inproc(p) == 5
    assert p.evidence().read_text() == before
    git(p.root, "config", "--local", "--unset", "sigma.allowRepositoryShellCommands")
    assert p.run().returncode == 2
    assert p.evidence().read_text() == before


def test_unreadable_output_drops_streak(p):
    reds(p, 2)
    assert p.count() == 2
    p.set(out="")
    done = p.run()
    assert done.returncode == 1 and p.block() is None
    assert "no-progress count dropped" in done.stderr


def test_unreadable_diff_drops_streak(p, monkeypatch, capsys):
    reds(p, 2)
    assert p.count() == 2
    monkeypatch.setattr(loop.state, "content_fingerprint",
                        lambda *a, **k: {"fingerprint": None, "files": None, "base_ref": None, "detail": "x"})
    monkeypatch.chdir(p.root)
    assert inproc(p) == 1 and p.block() is None
    assert "no-progress count dropped" in capsys.readouterr().err


@pytest.mark.parametrize("damage", ["bad json", "evidence is a list", "block is a string", "bool count",
                                    "string count", "no parked", "bool attempts"])
def test_corrupt_evidence_starts_over(p, damage):
    reds(p, 1)
    assert p.count() == 1
    data = json.loads(p.evidence().read_text())
    if damage == "bool count":
        data["repeat"]["count"] = True
    elif damage == "string count":
        data["repeat"]["count"] = "2"
    elif damage == "no parked":
        del data["repeat"]["parked"]
    elif damage == "bool attempts":
        data["repeat"]["attempts"] = True
    elif damage == "block is a string":
        data["repeat"] = "nonsense"
    text = json.dumps([data] if damage == "evidence is a list" else data)
    p.evidence().write_text("{not json" if damage == "bad json" else text)
    done = p.run()
    assert done.returncode == 1, done.stderr
    assert p.count() == 1


def _use_base_ref(p):
    base = git(p.root, "rev-parse", "HEAD")
    git(p.root, "update-ref", "refs/remotes/origin/main", base)
    work = p.sdlc / "state" / "work"
    work.mkdir(parents=True)
    (work / (GOAL + ".json")).write_text(json.dumps({"remote": "origin", "base": "main"}))
    return base


@pytest.mark.parametrize("edit", ["tracked", "untracked"])
def test_changed_diff_resets_with_base_ref(p, edit):
    _use_base_ref(p)
    (p.root / "a.txt").write_text("my change\n")
    reds(p, 2)
    assert p.count() == 2 and p.block()["attempts"][0]["diff"].startswith("base:")
    (p.root / ("a.txt" if edit == "tracked" else "new.txt")).write_text("changed\n")
    assert p.run().returncode == 1 and p.count() == 1


def test_edit_the_run_writes_back_resets_with_base_ref(p):
    """Only the diff BEFORE the run shows this edit: the run restores the file, so the diff after it is unchanged."""
    _use_base_ref(p)
    p.set(write={"gen.txt": "from the run\n"})
    reds(p, 2)
    assert p.count() == 2
    (p.root / "gen.txt").write_text("edited by the agent\n")
    assert p.run().returncode == 1 and p.count() == 1


def test_run_artifacts_do_not_reset_with_base_ref(p):
    _use_base_ref(p)
    p.set(append={"cov.txt": "another line\n"})
    done = reds(p, 3)
    assert done.returncode == 7, done.stderr


def test_base_ref_mode(p):
    base = _use_base_ref(p)
    (p.root / "a.txt").write_text("my change\n")
    reds(p, 1)
    assert p.count() == 1
    assert p.block()["attempts"][0]["diff"].startswith("base:")
    git(p.root, "commit", "-qam", "mine")
    # an unrelated base file moves, and the unchanged change is rebased onto it
    mine = git(p.root, "rev-parse", "HEAD")
    git(p.root, "checkout", "-q", "-b", "upstream", base)
    (p.root / "unrelated.txt").write_text("u\n")
    git(p.root, "add", "unrelated.txt")
    git(p.root, "commit", "-qm", "upstream")
    git(p.root, "update-ref", "refs/remotes/origin/main", git(p.root, "rev-parse", "HEAD"))
    git(p.root, "checkout", "-q", "-b", "goal", mine)
    git(p.root, "rebase", "-q", "upstream")
    done = reds(p, 2)
    assert done.returncode == 7, done.stdout + done.stderr


# ---- the pure rules ---------------------------------------------------------------------------------------------

def test_diff_key_modes():
    files = {"a": "f1"}
    assert rules().diff_key(files).startswith("base:")
    assert rules().diff_key(files, "abc").startswith("head:")
    assert rules().diff_key(files, "abc") != rules().diff_key(files, "def")
    assert rules().diff_key({}) != rules().diff_key({"a": "f1"})
    assert rules().diff_key(None) is None


@pytest.mark.parametrize("one,two", [
    ("\x1b[31mred\x1b[0m thing", "red thing"),
    ("in /work/repo/src/x.py", "in <root>/src/x.py"),
    ("wrote /tmp/pytest-1/a/b.txt", "wrote /tmp/pytest-2/c/d.txt"),
    ("at 2026-01-02T03:04:05.123Z fail", "at 2027-05-06T07:08:09+01:00 fail"),
    ("clock 10:11:12 fail", "clock 23:59:58 fail"),
    ("took 1.23s", "took 45.6s"),
    ("took 120ms", "took 7 seconds"),
    ("<Obj at 0x7f0011aa>", "<Obj at 0x7f99bbcc>"),
    ("worker pid=123 died", "worker pid=98765 died"),
])
def test_signature_ignores_volatile_text(one, two):
    a = rules().signature(one + "\n", 1, "/work/repo")[0]
    assert a and a == rules().signature(two + "\n", 1, "/work/repo")[0]


def test_signature_keeps_real_differences():
    assert rules().signature("x != 1\n", 1, "/r")[0] != rules().signature("x != 2\n", 1, "/r")[0]
    assert rules().signature("x\n", 1, "/r", note="a")[0] != rules().signature("x\n", 1, "/r", note="b")[0]
    assert rules().signature("", 1, "/r", note="a")[0] is None
    assert rules().signature("\n  \n", 1, "/r")[0] is None


def test_signature_normalises_the_planned_test_note():
    a = rules().signature("x\n", 1, "/work/repo", note="ran 1.2s in /work/repo/t.py")[0]
    assert a == rules().signature("x\n", 1, "/work/repo", note="ran 9.9s in /work/repo/t.py")[0]


def test_signature_reads_only_the_last_twenty_lines():
    tail = "".join("line %s\n" % c for c in "abcdefghijklmnopqrst")
    assert rules().signature("one\n" + tail, 1, "/r")[0] == rules().signature("two\n" + tail, 1, "/r")[0]


@pytest.mark.parametrize("field,value", [
    ("v", 2), ("count", True), ("count", 0), ("count", "2"), ("signature", None), ("after", None),
    ("parked", 0), ("attempts", {}), ("attempts", [1]),
])
def test_a_wrong_typed_block_is_no_block(field, value):
    np = rules()
    good = dict(_block(), count=2, attempts=[{}])
    assert np.advance(good, (good["signature"], []), good["after"], "base:y", {})[0]["count"] == 3
    bad = dict(good, **{field: value})
    # sign and match whatever the damaged field holds, so only the type check can restart the count
    block, due = np.advance(bad, (bad["signature"], []), bad["after"], "base:y", {})
    assert block["count"] == 1 and not due
    assert np.carry(bad, bad["after"], "base:z") is None


def test_signature_ignores_the_order_of_ids():
    np = rules()
    assert np.signature(ids_output("t::a", "t::b"), 1, "/r")[0] == np.signature(ids_output("t::b", "t::a"), 1, "/r")[0]


def _block(ids=()):
    attempt = {"at": 0.0, "head": "h" * 40, "diff": "base:" + "d" * 32, "exit": 1}
    return {"v": 1, "signature": "s" * 32, "ids": list(ids), "after": "base:x",
            "count": 3, "attempts": [attempt] * 3, "parked": False}


def test_park_text_is_safe():
    planted = "ghp_" + "A1b2C3d4" * 5
    # outside `[...]`: the parameter part is dropped whole, which would leave these controls nothing to judge
    bad = ["t.py::x_%s" % planted, "t.py::y_@octocat`", "t.py::z_<!--sigma:approve"]
    text = rules().detail(_block(ids=bad), "e.json", loop.sources._MARKER_TOKEN_RE)
    assert planted not in text
    assert "sigma:approve" not in text and "[defused]" in text
    line = next(l for l in text.splitlines() if "@octocat" in l)
    assert line.count("`") == 2 and line.index("`") < line.index("@octocat") < line.rindex("`")


def test_park_text_lists_at_most_ten_ids():
    text = rules().detail(_block(ids=["t::n%02d" % i for i in range(12)]), "e.json", loop.sources._MARKER_TOKEN_RE)
    assert "t::n09" in text and "t::n10" not in text
    long = rules().detail(_block(ids=["t::" + "z" * 500]), "e.json", loop.sources._MARKER_TOKEN_RE)
    assert "z" * 197 in long and "z" * 201 not in long


def test_park_classifies_as_failing_check():
    text = rules().detail(_block(ids=["t.py::test_rate_limit", "t.py::test_irreversible[rate-limit]"]), "e.json",
                          loop.sources._MARKER_TOKEN_RE)
    text += "\nrate limit irreversible quota"
    assert loop._reason_class(text) == "failing_check"
    assert loop._reason_class(rules().OPENING) == "failing_check"
    assert loop._load("scrub").scrub(rules().OPENING) == rules().OPENING
