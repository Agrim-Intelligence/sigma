"""#1765: every fixture repository starts with git background maintenance off, set in one place (conftest)."""
import os
import shutil
import subprocess

import pytest

import git_maintenance_support as G

GIT = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")


def _git(*args, cwd, env=None):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, stdin=subprocess.DEVNULL,
                          env=env).stdout.strip()


@GIT
def test_a_fresh_fixture_repo_reports_both_settings_off(tmp_path):
    _git("init", "-q", cwd=tmp_path)
    assert _git("config", "--get", "maintenance.auto", cwd=tmp_path) == "false"
    assert _git("config", "--get", "gc.auto", cwd=tmp_path) == "0"


@GIT
def test_the_control_without_the_helper_the_settings_are_unset(tmp_path):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_CONFIG_COUNT", "GIT_CONFIG_KEY_",
                                                                     "GIT_CONFIG_VALUE_"))}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)
    _git("init", "-q", cwd=tmp_path, env=env)
    assert _git("config", "--get", "maintenance.auto", cwd=tmp_path, env=env) == ""


def test_existing_entries_are_kept_and_ours_appended():
    env = {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "user.name", "GIT_CONFIG_VALUE_0": "x"}
    G.disable_maintenance(env)
    assert env["GIT_CONFIG_COUNT"] == "3"
    assert (env["GIT_CONFIG_KEY_0"], env["GIT_CONFIG_VALUE_0"]) == ("user.name", "x")
    assert (env["GIT_CONFIG_KEY_1"], env["GIT_CONFIG_VALUE_1"]) == ("maintenance.auto", "false")
    assert (env["GIT_CONFIG_KEY_2"], env["GIT_CONFIG_VALUE_2"]) == ("gc.auto", "0")


def test_it_is_idempotent_and_survives_a_garbage_count():
    env = G.disable_maintenance({})
    assert env["GIT_CONFIG_COUNT"] == "2"
    assert G.disable_maintenance(env)["GIT_CONFIG_COUNT"] == "2"
    assert G.disable_maintenance({"GIT_CONFIG_COUNT": "junk"})["GIT_CONFIG_COUNT"] == "2"


def test_conftest_applied_it_to_this_process():
    assert int(os.environ["GIT_CONFIG_COUNT"]) >= 2
    pairs = {os.environ["GIT_CONFIG_KEY_%d" % i]: os.environ["GIT_CONFIG_VALUE_%d" % i]
             for i in range(int(os.environ["GIT_CONFIG_COUNT"]))}
    assert pairs["maintenance.auto"] == "false" and pairs["gc.auto"] == "0"
