"""#2313: only test files the goal ADDED owe an assertion red; existing regression suites are held to green only.

Fixtures run real pytest and real git in tmp_path. Controls (each seen red): treat every file as new -> the
#4707-shaped fixture is refused; drop the fail-closed fallbacks -> the strict cases pass.
"""
import importlib.util
import pathlib
import subprocess
import sys
import types

S = pathlib.Path(__file__).resolve().parents[1] / "skills/sigma-loop/scripts"


def mod(name):
    spec = importlib.util.spec_from_file_location(name, S / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


rg, witness = mod("red_green"), mod("witness")


BODY = "def a():\n    pass\n\ndef test_a():\n    assert True\n\ndef test_b():\n    assert True\n"
UNCHANGED = rg.node_judge(lambda f: BODY, lambda f: BODY)   # #2333: the file gained nothing


def project(tmp_path, tests=("test_old.py", "test_new.py")):
    (tmp_path / "tests").mkdir()
    for t in tests:
        (tmp_path / "tests" / t).write_text("def test_a():\n    assert True\n\ndef test_b():\n    assert True\n")
    sdlc = tmp_path / ".sdlc"
    (sdlc / "plans").mkdir(parents=True)
    plan = sdlc / "plans" / "9.md"
    plan.write_text("# plan\n\n## Tests\n" + "".join(f"- `tests/{t}`\n" for t in tests))
    return sdlc, plan


def green(tmp_path, sdlc, plan):
    proof = rg.observe(sdlc, "9", tmp_path, plan, python=sys.executable)
    assert proof.get("passed"), proof
    return proof


def record_red(sdlc, proof, files):
    for node, h in proof["nodes"].items():
        if rg.node_file(node) in files:
            witness.record(sdlc, "9", node, "assertion", "h", provenance=rg.PROVENANCE, file_hash=h,
                           observed_at=proof["started_at"] - 10)


def test_split_new_from_existing():
    items = ["tests/test_old.py::a", "tests/test_new.py::a", "tests/test_new.py::b"]
    assert rg.required_red(items, {"tests/test_new.py"}, UNCHANGED) == (items[1:], items[:1])


def test_unreadable_diff_requires_every_node():
    items = ["tests/test_old.py::a", "tests/test_new.py::a"]
    assert rg.required_red(items, None) == (items, [])


def test_no_new_file_requires_every_node():
    items = ["tests/test_old.py::a"]
    assert rg.required_red(items, set()) == (items, [])
    assert rg.required_red(items, {"tests/other.py"}) == (items, [])


def test_runner_node_file_is_classified():
    assert rg.node_file("vitest: ui/a.test.tsx > suite > t") == "ui/a.test.tsx"
    assert rg.node_file("tests/t.py::c[p]") == "tests/t.py"


def test_classification_line_names_both_sides():
    line = rg.classification_line(["tests/test_old.py::a", "tests/test_new.py::a"], {"tests/test_new.py"}, UNCHANGED)
    assert "tests/test_new.py" in line.split("green only")[0] and "tests/test_old.py" in line.split("green only")[1]


def test_gate_passes_with_reds_only_on_new_files(tmp_path):
    sdlc, plan = project(tmp_path)
    proof = green(tmp_path, sdlc, plan)
    record_red(sdlc, proof, {"tests/test_new.py"})
    assert rg.refusal(sdlc, "9", tmp_path, plan, proof, new_files={"tests/test_new.py"}, judge=UNCHANGED) == ""


def test_control_treating_every_file_as_new_refuses_the_same_fixture(tmp_path):
    sdlc, plan = project(tmp_path)
    proof = green(tmp_path, sdlc, plan)
    record_red(sdlc, proof, {"tests/test_new.py"})
    out = rg.refusal(sdlc, "9", tmp_path, plan, proof, new_files=None)
    assert "no matching assertion red before green" in out and "tests/test_old.py" in out


def test_gate_still_refuses_a_new_file_with_no_red(tmp_path):
    sdlc, plan = project(tmp_path)
    proof = green(tmp_path, sdlc, plan)
    record_red(sdlc, proof, {"tests/test_old.py"})                 # a red on the EXISTING file earns nothing
    out = rg.refusal(sdlc, "9", tmp_path, plan, proof, new_files={"tests/test_new.py"})
    assert "tests/test_new.py" in out.split("(red required")[0]


def test_planned_without_red_skips_existing_files(tmp_path):
    sdlc, plan = project(tmp_path)
    proof = green(tmp_path, sdlc, plan)
    record_red(sdlc, proof, {"tests/test_new.py"})
    assert rg.planned_without_red(sdlc, "9", plan, new_files={"tests/test_new.py"}, judge=UNCHANGED) == []
    assert rg.planned_without_red(sdlc, "9", plan) == ["tests/test_old.py"]


def _repo(tmp_path):
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@t", "PATH": "/usr/bin:/bin:/usr/local/bin", "HOME": str(tmp_path)}

    def git(*a):
        return subprocess.run(["git", "-C", str(tmp_path), *a], check=True, capture_output=True, text=True,
                              env=env).stdout
    git("init", "-q", "-b", "main")
    (tmp_path / "old.py").write_text("x\n")
    git("add", "old.py"); git("commit", "-qm", "base")
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    return git


def test_goal_added_files_sees_committed_staged_and_untracked_but_not_modified(tmp_path):
    work = mod("work")
    git = _repo(tmp_path)
    (tmp_path / "c.py").write_text("c\n"); git("add", "c.py"); git("commit", "-qm", "c")
    (tmp_path / "s.py").write_text("s\n"); git("add", "s.py")
    (tmp_path / "u.py").write_text("u\n")
    (tmp_path / "old.py").write_text("changed\n")
    rec = {"worktree": str(tmp_path), "remote": "origin", "base": "main"}
    assert work.goal_added_files(rec, run=lambda cwd, argv: git(*argv[1:]) if False else subprocess.run(
        argv, cwd=cwd, capture_output=True, text=True, check=True).stdout) == {"c.py", "s.py", "u.py"}


def test_goal_added_files_is_none_when_unreadable(tmp_path):
    work = mod("work")
    assert work.goal_added_files({"worktree": str(tmp_path)}) is None
    assert work.goal_added_files({"worktree": str(tmp_path), "remote": "origin", "base": "main"},
                                 run=lambda *a: (_ for _ in ()).throw(RuntimeError("git down"))) is None


def test_no_remote_or_base_makes_no_git_call_and_is_strict(tmp_path):
    work, calls = mod("work"), []
    assert work.goal_added_files({"worktree": str(tmp_path), "remote": "origin"},
                                 run=lambda *a: calls.append(a) or "") is None
    assert calls == []


def test_missing_journal_is_a_typed_red_record_lost_not_partial(tmp_path):
    sdlc, plan = project(tmp_path)
    proof = green(tmp_path, sdlc, plan)                       # observe wrote no reds: no journal file exists
    out = rg.refusal(sdlc, "9", tmp_path, plan, proof, new_files={"tests/test_new.py"})
    assert out.startswith("red_record_lost") and "production code" in out


def test_present_journal_missing_a_node_is_not_red_record_lost(tmp_path):
    sdlc, plan = project(tmp_path)
    proof = green(tmp_path, sdlc, plan)
    record_red(sdlc, proof, {"tests/test_old.py"})
    out = rg.refusal(sdlc, "9", tmp_path, plan, proof, new_files={"tests/test_new.py"})
    assert out.startswith("no matching assertion red")
