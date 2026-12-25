"""#2532: `goal_worker.py` names the goal-slot agent type only when it may be used.

Opt-in (`goal_worker.enabled` is JSON `true`), Claude Code 2.1.248 or later, definition present.
Every other case prints nothing, and the slot is dispatched as before.
"""
import importlib.util
import json
import os
import pathlib
import re
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SKILL = ROOT / "skills" / "sigma-loop"
SCRIPT = SKILL / "scripts" / "goal_worker.py"
NAME = "sigmaloop:goal-worker"
ON = {"goal_worker": {"enabled": True}}
NEW = "2.1.248 (Claude Code)"
EXE = os.path.abspath(os.sep + "opt/claude")
CLAUDE = {"CLAUDECODE": "1"}


def _module():
    spec = importlib.util.spec_from_file_location("goal_worker", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _Run:
    """A fake `subprocess.run` that records its calls."""

    def __init__(self, stdout=NEW, code=0, raises=None):
        self.stdout, self.code, self.raises, self.calls = stdout, code, raises, []

    def __call__(self, argv, **kwargs):
        self.calls.append((argv, kwargs))
        if self.raises:
            raise self.raises
        return subprocess.CompletedProcess(argv, self.code, self.stdout, "")


@pytest.fixture
def dirs(tmp_path):
    """(sdlc dir with the key on, plugin root holding the definition)."""
    sdlc, root = tmp_path / ".sdlc", tmp_path / "plugin"
    sdlc.mkdir()
    (root / "agents").mkdir(parents=True)
    (root / "agents" / "goal-worker.md").write_text("x\n", encoding="utf-8")
    (sdlc / "config.json").write_text(json.dumps(ON), encoding="utf-8")
    return sdlc, root


def _resolve(dirs, env=CLAUDE, run=None, execpath=EXE):
    full = dict(env)
    if execpath is not None:
        full.setdefault("CLAUDE_CODE_EXECPATH", execpath)
    return _module().resolve(dirs[0], full, dirs[1], run or _Run())


@pytest.mark.parametrize("env,expected", [
    ({"CLAUDECODE": "1"}, NAME),
    ({"CLAUDE_CODE_SESSION_ID": "x"}, NAME),
    ({}, ""),
    ({"CODEX_THREAD_ID": "x"}, ""),
    ({"CLAUDECODE": "1", "SIGMA_HOST": "codex"}, ""),
    ({"CLAUDECODE": "1", "CODEX_THREAD_ID": "x"}, ""),
    ({"CLAUDECODE": "1", "SIGMA_HOST": "zzz"}, ""),
], ids=["claude", "session-id-only", "no-marker", "codex", "forced-codex", "both-markers",
        "bad-override"])
def test_only_a_claude_code_session_gets_the_type(dirs, env, expected):
    assert _resolve(dirs) == NAME, "baseline: the untouched setup gets the type"
    assert _resolve(dirs, env) == expected


def test_a_missing_definition_prints_nothing(dirs):
    assert _resolve(dirs) == NAME, "baseline: the untouched setup gets the type"
    (dirs[1] / "agents" / "goal-worker.md").unlink()
    assert _resolve(dirs) == ""


@pytest.mark.parametrize("content", [
    None, "DIRECTORY", b"{not json", b"\xff\xfe\x00{", b"[]", b"{}",
    b'{"goal_worker": true}', b'{"goal_worker": {}}',
    b'{"goal_worker": {"enabled": false}}', b'{"goal_worker": {"enabled": "true"}}',
    b'{"goal_worker": {"enabled": 1}}', b'{"goal_worker": {"enabled": null}}',
], ids=["no-file", "unreadable", "invalid-json", "not-utf8", "top-list", "key-absent",
        "not-an-object", "empty-object", "false", "string-true", "one", "null"])
def test_the_key_is_opt_in_and_only_json_true_enables_it(dirs, content):
    assert _resolve(dirs) == NAME, "baseline: the untouched setup gets the type"
    config = dirs[0] / "config.json"
    config.unlink()
    if content == "DIRECTORY":
        config.mkdir()
    elif content is not None:
        config.write_bytes(content)
    run = _Run()
    assert _resolve(dirs, run=run) == ""
    assert run.calls == [], "no subprocess for an install that did not opt in"


@pytest.mark.parametrize("stdout,expected", [
    ("2.1.248 (Claude Code)", NAME), ("2.1.1000 (Claude Code)", NAME),
    ("2.2.0 (Claude Code)", NAME), ("3.0.0 (Claude Code)", NAME),
    ("2.1.247 (Claude Code)", ""), ("2.0.999 (Claude Code)", ""), ("1.9.999 (Claude Code)", ""),
    ("", ""), ("garbage", ""), ("v22.1.0", ""), ("2.1.300", ""), ("2.1 (Claude Code)", ""),
    ("wrapper 2.1.300 (Claude Code)", ""),
])
def test_the_version_must_be_known_and_new_enough(dirs, stdout, expected):
    assert _resolve(dirs) == NAME, "baseline: the untouched setup gets the type"
    assert _resolve(dirs, run=_Run(stdout)) == expected


@pytest.mark.parametrize("execpath", [None, "", "claude"], ids=["unset", "empty", "relative"])
def test_an_unknown_binary_is_never_run(dirs, execpath):
    assert _resolve(dirs) == NAME, "baseline: the untouched setup gets the type"
    run = _Run()
    env = {"CLAUDECODE": "1", "CLAUDE_CODE_VERSION": "9.9.9"}
    assert _resolve(dirs, env, run, execpath) == ""
    assert run.calls == []


@pytest.mark.parametrize("run", [
    _Run(raises=FileNotFoundError("gone")),
    _Run(raises=subprocess.TimeoutExpired("claude", 5)),
    _Run(raises=ValueError("embedded null byte")),
    _Run("9.0.0 (Claude Code)", code=1),
], ids=["missing-binary", "hang", "null-byte", "nonzero-exit"])
def test_a_failed_version_probe_prints_nothing(dirs, run):
    assert _resolve(dirs) == NAME, "baseline: the untouched setup gets the type"
    assert _resolve(dirs, run=run) == ""


def test_the_probe_is_the_running_binary_with_a_timeout(dirs):
    run = _Run()
    assert _resolve(dirs, run=run) == NAME
    [(argv, kwargs)] = run.calls
    assert argv == [EXE, "--version"]
    assert kwargs["timeout"] == 5
    assert kwargs["stdin"] == subprocess.DEVNULL


def _fake_claude(tmp_path, version):
    exe = tmp_path / f"claude-{version}"
    exe.write_text(f"#!/bin/sh\necho '{version} (Claude Code)'\n", encoding="utf-8")
    exe.chmod(0o755)
    return str(exe)


@pytest.mark.skipif(os.name != "posix", reason="shell script executable")
def test_the_real_subprocess_path(dirs, tmp_path):
    for version, expected in (("2.1.248", NAME), ("2.1.247", "")):
        env = {"CLAUDECODE": "1", "CLAUDE_CODE_EXECPATH": _fake_claude(tmp_path, version)}
        assert _module().resolve(dirs[0], env, dirs[1]) == expected


def test_the_default_root_is_this_plugin(dirs):
    env = {"CLAUDECODE": "1", "CLAUDE_CODE_EXECPATH": EXE}
    assert _module().resolve(dirs[0], env, run=_Run()) == NAME


@pytest.mark.skipif(os.name != "posix", reason="shell script executable")
@pytest.mark.parametrize("args", [[], ["no-such-sdlc"]], ids=["no-argument", "missing-dir"])
def test_the_cli_prints_nothing_and_exits_zero(dirs, tmp_path, args):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "CODEX", "SIGMA"))}
    control = subprocess.run([sys.executable, str(SCRIPT), str(dirs[0])], cwd=tmp_path,
                             env={**env, "CLAUDECODE": "1",
                                  "CLAUDE_CODE_EXECPATH": _fake_claude(tmp_path, "2.1.248")},
                             capture_output=True, text=True, timeout=30)
    assert control.stdout.strip() == NAME, "control: the same script does print when it may"
    out = subprocess.run([sys.executable, str(SCRIPT), *args], cwd=tmp_path, env=env,
                         capture_output=True, text=True, timeout=30)
    assert (out.returncode, out.stdout) == (0, "")


@pytest.mark.skipif(os.name != "posix", reason="shell script executable")
def test_the_cli_reads_dot_sdlc_when_given_no_argument(tmp_path):
    (tmp_path / ".sdlc").mkdir()
    (tmp_path / ".sdlc" / "config.json").write_text(json.dumps(ON), encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "CODEX", "SIGMA"))}
    env.update(CLAUDECODE="1", CLAUDE_CODE_EXECPATH=_fake_claude(tmp_path, "2.1.248"))
    out = subprocess.run([sys.executable, str(SCRIPT)], cwd=tmp_path, env=env,
                         capture_output=True, text=True, timeout=30)
    assert (out.returncode, out.stdout.strip()) == (0, NAME), out.stderr


# --- the prose a goal slot is dispatched from -------------------------------------------------

LABEL_LINE = "Every goal-slot dispatch description is `#<N> goal-slot`."


def _section_1a():
    text = (SKILL / "references" / "picking.md").read_text(encoding="utf-8")
    start = text.index("**1a.")
    return text[start:text.index("**Claim ownership", start)]


def test_the_label_convention_is_unconditional():
    lines = _section_1a().splitlines()
    assert LABEL_LINE in lines
    gated = [i for i, line in enumerate(lines) if line.startswith("**Claude Code only:**")]
    assert gated and lines.index(LABEL_LINE) < gated[0]


@pytest.mark.parametrize("phrase", [
    "goal_worker.py", "subagent_type", "Claude Code only",
    "is empty or the Agent tool does not offer that type", "dispatch as before",
])
def test_the_dispatch_rule_is_stated(phrase):
    assert phrase in _section_1a()


@pytest.mark.skipif(os.name != "posix", reason="runs the documented command with bash")
@pytest.mark.parametrize("enabled,env,version,expected", [
    (True, {"CLAUDECODE": "1"}, "2.1.248", NAME),
    (True, {}, "2.1.248", ""),
    (False, {"CLAUDECODE": "1"}, "2.1.248", ""),
    (True, {"CLAUDECODE": "1"}, "2.1.247", ""),
], ids=["enabled", "scrubbed-env", "key-false", "old-version"])
def test_the_documented_command(tmp_path, enabled, env, version, expected):
    commands = [c for c in re.findall(r"`([^`\n]+)`", _section_1a()) if "goal_worker.py" in c]
    assert len(commands) == 1, "section 1a documents exactly one resolver command"
    command = commands[0]
    command = command.replace("${CLAUDE_SKILL_DIR}", str(SKILL))
    (tmp_path / ".sdlc").mkdir()
    (tmp_path / ".sdlc" / "config.json").write_text(
        json.dumps({"goal_worker": {"enabled": enabled}}), encoding="utf-8")
    full = {"PATH": os.pathsep.join([os.path.dirname(sys.executable), os.environ["PATH"]]),
            "CLAUDE_CODE_EXECPATH": _fake_claude(tmp_path, version), **env}
    out = subprocess.run(["bash", "-c", command], cwd=tmp_path, env=full, capture_output=True,
                         text=True, timeout=30)
    assert (out.returncode, out.stdout.strip()) == (0, expected), out.stderr
    if not expected:   # nothing printed means something only if the same command can print
        (tmp_path / ".sdlc" / "config.json").write_text(json.dumps(ON), encoding="utf-8")
        full.update(CLAUDECODE="1", CLAUDE_CODE_EXECPATH=_fake_claude(tmp_path, "2.1.248"))
        control = subprocess.run(["bash", "-c", command], cwd=tmp_path, env=full,
                                 capture_output=True, text=True, timeout=30)
        assert control.stdout.strip() == NAME, control.stderr


# --- the config key ---------------------------------------------------------------------------

def test_the_template_ships_it_off_and_says_what_it_costs():
    template = json.loads((ROOT / "skills" / "sigma-init" / "templates" / "config.json.tmpl")
                          .read_text(encoding="utf-8"))
    assert template.get("goal_worker") == {"enabled": False}
    note = template["_goal_worker"]
    for phrase in ("enabled", "Claude Code", "cost more"):
        assert phrase in note, phrase


def test_the_configuration_table_lists_it_as_off():
    rows = [line for line in (ROOT / "docs" / "configuration.md").read_text(encoding="utf-8")
            .splitlines() if line.startswith("| `goal_worker.enabled`")]
    assert len(rows) == 1
    assert rows[0].split("|")[2].strip() == "off"
