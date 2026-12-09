"""#2429: the linked-worktree proof for `test_dep_recorder.py`.

A separate file on purpose: the test-first gate binds a red to the whole test file's bytes, and the fix for #2429
lives in `test_dep_recorder.py`, so a test added there could never be red on its final bytes."""
import pathlib
import shutil
import subprocess
import sys

from test_dep_recorder import ROOT, TESTS, _clean_env  # noqa: F401  (ROOT: the checkout under test)


def test_the_git_ignored_read_test_passes_in_a_linked_worktree(tmp_path):
    """#2429: the only proof of the linked-worktree path. In a worktree `<root>/.git` is a file, so a test that
    opens `<root>/.git/HEAD` raised NotADirectoryError. This builds a throwaway repository (never the checkout's),
    commits the recorder test and a stub CHANGELOG.md, adds a linked worktree, and runs that one test inside it."""
    import git_maintenance_support
    env = {k: v for k, v in _clean_env().items()
           if not k.startswith(("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_CONFIG"))}
    git_maintenance_support.disable_maintenance(env)
    main, linked = tmp_path / "main", tmp_path / "linked"
    (main / "tests").mkdir(parents=True)
    for name in ("test_dep_recorder.py", "_dep_recorder.py"):
        shutil.copy(TESTS / name, main / "tests" / name)
    (main / "CHANGELOG.md").write_text("stub\n")

    def git(*args, cwd=main):
        p = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                            "-c", "commit.gpgsign=false", *args], cwd=cwd, env=env, capture_output=True, text=True)
        assert p.returncode == 0, (args, p.stderr)

    git("init", "-q")
    git("add", "-A")
    git("commit", "-q", "-m", "fixture")
    git("worktree", "add", "-q", "--detach", str(linked))
    assert (linked / ".git").is_file()                    # the shape that broke the test
    node = "tests/test_dep_recorder.py::test_writes_outside_paths_temp_and_git_are_ignored"
    p = subprocess.run([sys.executable, "-m", "pytest", node, "-q", "-p", "no:cacheprovider", "-p", "no:xdist"],
                       cwd=linked, env=env, capture_output=True, text=True)
    assert p.returncode == 0, p.stdout[-1500:] + p.stderr[-500:]
