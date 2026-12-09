"""#2350: with `discovery.github.repo` unset and `gh repo view` unable to answer (a REST-only cloud session), the
repository comes from the `origin` remote; and a deterministic configuration error is never retried nor reported as
a retried-out failure ("after 7 attempts over ~63s").

Controls (each seen red): drop the origin fallback; drop one URL form; let the escalation claim attempts for a
config error; sleep before giving up.
"""
import importlib.util
import json
import pathlib
import re
import subprocess
import sys
import time

import pytest

from sleep_support import own_sleeps

S = pathlib.Path(__file__).resolve().parents[1] / "skills/sigma-loop/scripts"
sys.path.insert(0, str(S))
spec = importlib.util.spec_from_file_location("sources", S / "sources.py")
src = importlib.util.module_from_spec(spec)
spec.loader.exec_module(src)


LOCATION_VARS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE")


def repo_with_origin(path, url):
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "-C", str(path), "init", "-q"], check=True)
    if url:
        subprocess.run(["git", "-C", str(path), "remote", "add", "origin", url], check=True)
    return path


def runner(labels=("sdlc:goal", "sdlc:in-progress", "sdlc:parked")):
    """A `gh` that cannot `repo view` (GraphQL blocked) but answers REST and the three swap queries."""
    calls = {"mutations": 0, "all": []}

    def run(args):
        calls["all"].append(list(args))
        if list(args[:2]) == ["repo", "view"]:
            raise RuntimeError("HTTP 403: graphql is not available")
        doc = next((a[len("query="):] for a in args if str(a).startswith("query=")), "")
        if doc.startswith("mutation"):
            calls["mutations"] += 1
            return json.dumps({"data": {"a": {"clientMutationId": None}}})
        if "label(name:" in doc:
            fields = {a: {"id": "L" + re.sub(r"[^A-Za-z0-9]", "", n), "name": n}
                      for a, n in re.findall(r'(a\d+): label\(name: "([^"]*)"\)', doc)}
            return json.dumps({"data": {"repository": fields}})
        if "issue(number" in doc:
            return json.dumps({"data": {"repository": {"issue": {"id": "I_1"}}}})
        return "[]" if args and args[0] == "api" else ""
    run.calls = calls
    return run


def source(run, tmp_path, url, monkeypatch):
    for name in LOCATION_VARS:       # a checkout exported by the host must not stand in for the one built here
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(repo_with_origin(tmp_path / "r", url))
    gh = src.GitHubSource({"discovery": {"source": "github"}}, run=run)
    gh._CLAIM_LABEL_RETRY_BASE = 0
    return gh


@pytest.mark.parametrize("url", [
    "https://github.com/acme/widget.git", "https://github.com/acme/widget", "git" + "@github.com:acme/widget.git",
    "ssh://git" + "@github.com/acme/widget.git", "https://x-access-token:tok" + "@github.com/acme/widget.git",
    "https://github.com/acme/widget/"])
def test_every_origin_url_form_names_owner_and_repo(url):
    """Pure parse: a host's `url.<base>.insteadOf` rewrite (this container has one) must not mask a form."""
    assert src.GitHubSource._parse_origin(url) == ("acme", "widget")


def test_another_host_is_not_guessed_as_github():
    assert src.GitHubSource._parse_origin("https://gitlab.com/acme/widget.git") == (None, None)


def test_owner_and_name_come_from_origin_when_gh_cannot_say(tmp_path, monkeypatch):
    gh = source(runner(), tmp_path, "https://github.com/acme/widget.git", monkeypatch)
    assert gh._owner_name() == ("acme", "widget")


def test_claim_lands_from_origin_alone(tmp_path, monkeypatch):
    run = runner()
    gh = source(run, tmp_path, "https://github.com/acme/widget.git", monkeypatch)
    assert gh.mark_in_progress("5") is True and run.calls["mutations"] == 1


def test_a_configured_repo_still_wins_over_origin(tmp_path, monkeypatch):
    monkeypatch.chdir(repo_with_origin(tmp_path / "r", "https://github.com/other/thing.git"))
    gh = src.GitHubSource({"discovery": {"source": "github", "github": {"repo": "acme/widget"}}}, run=runner())
    assert gh._owner_name() == ("acme", "widget")


@pytest.mark.parametrize("url", [None, "not a url", "https://github.com/onlyone"])
def test_no_usable_origin_is_still_unidentified(tmp_path, monkeypatch, url):
    assert source(runner(), tmp_path, url, monkeypatch)._owner_name() == (None, None)


def test_another_threads_sleep_is_not_a_retry(monkeypatch):
    """#2391 control: a `time.sleep` from code that is not `sources.py` must not reach the recorder."""
    slept = []
    own_sleeps(monkeypatch, src, slept)
    time.sleep(0.001)
    assert slept == []
    src.time.sleep(0.5)
    assert slept == [0.5]


def test_a_config_error_is_not_retried_and_does_not_claim_it_was(tmp_path, monkeypatch, capsys):
    slept = []
    own_sleeps(monkeypatch, src, slept)
    run = runner()
    gh = source(run, tmp_path, None, monkeypatch)
    gh._CLAIM_LABEL_RETRY_BASE = 1.0                      # the real base: any retry would sleep
    assert gh.mark_in_progress("5") is False
    err = capsys.readouterr().err
    assert run.calls["mutations"] == 0 and slept == []
    assert "CLAIM-LABEL-WRITE-FAILED" in err                # still loud: the claim did not land
    assert "attempts over" not in err and "not retried" in err and "discovery.github.repo" in err


def test_a_host_exported_checkout_does_not_leak_its_origin(tmp_path, monkeypatch):
    """#2391: with `GIT_DIR` exported at a checkout whose `origin` is a GitHub repository, a repository built
    here with NO origin must still read as unidentified."""
    host = repo_with_origin(tmp_path / "host", "https://github.com/acme/widget.git")
    monkeypatch.setenv("GIT_DIR", str(host / ".git"))
    assert source(runner(), tmp_path, None, monkeypatch)._owner_name() == (None, None)
