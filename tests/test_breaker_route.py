"""#853 (slice 4A of #558) and #537: the breaker's own host table and resolver, `reviewer.resolve_breaker`.

The review table `_HOST_COMMANDS` is untouched; the breaker has a SEPARATE table.
Each control below names the break that turns its test red.
"""
import importlib.util
import json
import pathlib

S = pathlib.Path(__file__).resolve().parents[1] / "skills/sigma-loop/scripts"


def load(name):
    path = S / (name + ".py")
    assert path.exists(), "missing module %s" % path.name          # a missing module is a FAILURE, not an error
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


rv = load("reviewer")
CLAUDE = {"CLAUDECODE": "1", "PATH": "/nonexistent"}


def sdlc(tmp_path, review=None):
    d = tmp_path / ".sdlc"
    d.mkdir(exist_ok=True)
    (d / "config.json").write_text(json.dumps({"review": review or {}}))
    return d


def fake_which(name):
    return "/fake/bin/" + name


def test_real_table_has_a_toolless_claude_entry_and_review_table_is_unchanged():
    # break: drop `--tools ""` from the claude entry -> this goes red
    argv = rv._BREAKER_COMMANDS["claude"][0]
    assert argv[:2] == ["claude", "-p"] and argv[argv.index("--tools") + 1] == ""
    for flag in ("--safe-mode", "--strict-mcp-config", "--no-session-persistence"):
        assert flag in argv
    assert sorted(rv._HOST_COMMANDS) == ["codex", "cursor"]          # O05: reviews stay on a fresh subagent
    assert "--skip-git-repo-check" not in rv._HOST_COMMANDS["codex"][0]


def test_claude_code_host_resolves_to_the_claude_breaker(tmp_path):
    got = rv.resolve_breaker(sdlc(tmp_path), env=dict(CLAUDE), which=fake_which)
    assert got["host"] == "claude" and got["mechanism"] == "process" and got["verified"] is False
    assert got["command"] == rv._BREAKER_COMMANDS["claude"][0]
    assert rv.resolve(sdlc(tmp_path), env=dict(CLAUDE), which=fake_which)["mechanism"] == "subagent"


def test_review_host_claude_without_a_marker_is_an_explicit_choice(tmp_path):
    got = rv.resolve_breaker(sdlc(tmp_path, {"host": "claude"}), env={}, which=fake_which)
    assert got["mechanism"] == "process" and got["host"] == "claude"


def test_a_host_with_no_table_entry_is_refused_with_a_named_reason(tmp_path):
    got = rv.resolve_breaker(sdlc(tmp_path), env=dict(CLAUDE), which=fake_which, table={})
    assert got["mechanism"] == "refused" and "command" not in got
    assert "no breaker route" in got["reason"] and "claude" in got["reason"]


def test_cursor_and_codex_resolve_to_process_with_a_fake_which(tmp_path):
    cursor = rv.resolve_breaker(sdlc(tmp_path, {"host": "cursor"}), env={}, which=fake_which)
    assert cursor["mechanism"] == "process" and cursor["command"][0] == "cursor-agent"
    assert cursor["command"] == rv._BREAKER_COMMANDS["cursor"][0]
    codex = rv.resolve_breaker(sdlc(tmp_path, {"host": "codex"}), env={}, which=fake_which)
    assert codex["mechanism"] == "process" and codex["host"] == "codex"
    assert codex["command"][1:] == rv._BREAKER_COMMANDS["codex"][0][1:]


def test_a_missing_binary_is_a_refusal_naming_it(tmp_path):
    got = rv.resolve_breaker(sdlc(tmp_path, {"host": "cursor"}), env={}, which=lambda name: None)
    assert got["mechanism"] == "refused" and "cursor-agent" in got["reason"] and "PATH" in got["reason"]


def test_review_command_is_ignored_so_a_command_host_refuses(tmp_path):
    # break: let mechanism "command" fall through to process -> this goes red
    got = rv.resolve_breaker(sdlc(tmp_path, {"host": "command", "command": "echo hi"}), env={}, which=fake_which)
    assert got["mechanism"] == "refused" and "not a breaker route" in got["reason"]


def test_codex_argv_carries_skip_git_repo_check():
    # break: drop the flag from the codex entry -> this goes red (measured necessary for an empty cwd)
    assert "--skip-git-repo-check" in rv._BREAKER_COMMANDS["codex"][0]
    assert rv._BREAKER_COMMANDS["codex"][0][-1] == "-"          # the brief arrives on stdin
