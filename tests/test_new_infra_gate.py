"""#665 AC-3, AC-5: `infra_scan.py check`, the review gesture copied out of `sigma-review`, and the review gate in
`work._write_review_result`. Real git (a bare `origin`, a root checkout, a goal worktree); only `gh` is a stub on PATH."""
import importlib.util
import json
import os
import pathlib
import re
import shlex
import shutil
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
LOOP = ROOT / "skills" / "sigma-loop" / "scripts"
SCAN = LOOP / "infra_scan.py"
REVIEW = ROOT / "skills" / "sigma-review" / "SKILL.md"
GOAL = "0001-x.md"
KAFKA, RABBIT = "2026-01-02-use-kafka", "2026-01-03-use-rabbitmq"
DECISIONS = "docs/architecture/decisions"
TAIL = "Unattended: run `git fetch origin`, then park the goal; do not retry."
ARCH = "# A\n\n## Technology inventory\n\n| Container | Technology | Ring |\n| --- | --- | --- |\n| Bus | Kafka | adopt |\n"


def _load(name):
    spec = importlib.util.spec_from_file_location(name + "_665g", LOOP / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _adr(applies_to, status="accepted"):
    return "---\nstatus: %s\nstatement: s\napplies_to: %s\n---\n\n# D\n" % (status, applies_to)


def _git(repo, *args):
    proc = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    return proc.stdout.strip()


def _apply(repo, files, message=None):
    for rel, text in files.items():
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    if message:
        _git(repo, "add", "-A")
        _git(repo, "commit", "-qm", message, "--allow-empty")


_GH = """#!%s
import json, os, sys
here = os.path.dirname(os.path.abspath(__file__))
args = sys.argv[1:]
with open(os.path.join(here, "calls"), "a") as handle:
    handle.write(json.dumps(args) + "\\n")
def out(name):
    path = os.path.join(here, name)
    if not os.path.exists(path):
        sys.exit(1)
    sys.stdout.buffer.write(open(path, "rb").read())
    sys.exit(0)
if args == ["api", "repos/{owner}/{repo}", "--jq", ".default_branch"]:
    out("default")
if args == ["api", "repos/{owner}/{repo}", "--jq", ".full_name"]:
    out("full_name")
if args == ["api", "repos/acme/widgets/pulls/9", "--jq", ".body"]:
    out("body")
sys.exit(1)
"""


class World:
    def __init__(self, tmp_path, monkeypatch, config=None, records=None):
        remote = tmp_path / "acme" / "widgets.git"
        remote.parent.mkdir()
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)], check=True)
        self.root = tmp_path / "root"
        subprocess.run(["git", "clone", "-q", str(remote), str(self.root)], check=True, capture_output=True)
        for key, value in (("user.email", "t@example.invalid"), ("user.name", "t"), ("commit.gpgsign", "false")):
            _git(self.root, "config", key, value)
        if records is None:
            records = {KAFKA: _adr("kafka"), RABBIT: _adr("rabbitmq")}
        files = {"%s/%s.md" % (DECISIONS, name): text for name, text in records.items()}
        files.update({".gitignore": ".sdlc/\n", "requirements.txt": "flask\n",
                      "docs/architecture/architecture.md": ARCH})
        _apply(self.root, files, "init")
        _git(self.root, "push", "-q", "origin", "HEAD:main")
        _git(self.root, "fetch", "-q", "origin")
        self.sdlc = self.root / ".sdlc"
        (self.sdlc / "state").mkdir(parents=True)
        self.config = dict({"work": {"enabled": True}}, **(config or {}))
        (self.sdlc / "config.json").write_text(json.dumps(self.config))
        self.tree = self.sdlc / "work" / "0001-x"
        _git(self.root, "worktree", "add", "-q", "-b", "sdlc/0001-x", str(self.tree), "origin/main")
        self.stub = tmp_path / "stub"
        self.stub.mkdir()
        (self.stub / "gh").write_text(_GH % sys.executable)
        (self.stub / "gh").chmod(0o755)
        (self.stub / "default").write_text("main")
        (self.stub / "full_name").write_text("acme/widgets")
        self.body("")
        monkeypatch.setenv("PATH", "%s%s%s" % (self.stub, os.pathsep, os.environ["PATH"]))
        monkeypatch.setenv("PYTHONDONTWRITEBYTECODE", "1")
        real = work._run

        def run(cwd, argv, **kwargs):             # the gate runs in-process: its `gh` goes to the same stub
            if str(argv[0]) == "gh":              # through the real runner, so its decoding is the one under test
                argv = [sys.executable, str(self.stub / "gh"), *argv[1:]]
            return real(cwd, argv, **kwargs)
        monkeypatch.setattr(work, "_run", run)

    def body(self, text):
        (self.stub / "body").write_text(text)

    def calls(self):
        path = self.stub / "calls"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def pika(self, message=None):
        _apply(self.tree, {"requirements.txt": "flask\npika\n"}, message)

    def check(self, body=None, *extra, cwd=None):
        args = [sys.executable, str(SCAN), "check", "--base", "origin/main", *extra]
        if body is not None:
            (self.stub / "bodyfile").write_text(body)
            args += ["--body", str(self.stub / "bodyfile")]
        proc = subprocess.run(args, cwd=str(cwd or self.tree), capture_output=True, text=True, timeout=120)
        return proc.returncode, proc.stdout, proc.stderr


@pytest.fixture
def world(tmp_path, monkeypatch):
    return World(tmp_path, monkeypatch)


def _risk(world):
    proc = subprocess.run([shutil.which("bash"), str(LOOP / "risk-detect.sh"), "--base", "origin/main"],
                          cwd=str(world.tree), capture_output=True, text=True, timeout=120,
                          env=dict(os.environ, CLAUDE_PROJECT_DIR=str(world.tree)))
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout), proc.stderr


def _shim(world, tool, body):
    """A wrapper for `tool` on the stub's PATH; `body` sees $real and $log."""
    log = world.stub / (tool + ".log")
    (world.stub / tool).write_text("#!/bin/sh\nreal='%s'\nlog='%s'\n%s" % (shutil.which(tool), log, body))
    (world.stub / tool).chmod(0o755)
    return log


# Keeps what every `--text` diff rendered: what was loaded into memory.
_GIT_TEXT = '''for a in "$@"; do [ "$a" = --text ] && { "$real" "$@" | tee -a "$log"; exit 0; }; done
exec "$real" "$@"
'''


def _upstream(world, files):
    _apply(world.root, files, "upstream")
    _git(world.root, "push", "-q", "origin", "HEAD:main")
    _git(world.root, "fetch", "-q", "origin")
    _git(world.tree, "reset", "-q", "--hard", "origin/main")


def _binary(world, name):
    (world.tree / name).write_bytes(b"\0\npassword=UNSCANNED\n")


def _unscannable_in_every_range(world):
    """A binary committed, staged and left unstaged, beside a manifest hit."""
    _binary(world, "committed.bin")
    _apply(world.tree, {"docs/requirements.txt": "UNSCANNED docs\n", "requirements.txt": "flask\npika\n"}, "add")
    _apply(world.tree, {".sdlc/requirements.txt": "UNSCANNED sdlc\n"})
    _git(world.tree, "add", "-f", ".sdlc/requirements.txt")
    _binary(world, "staged.bin")
    _git(world.tree, "add", "staged.bin")
    (world.tree / "committed.bin").write_bytes(b"\0\npassword=UNSCANNED again\n")


@pytest.mark.parametrize("gesture", ["check", "risk-detect"])
def test_only_files_that_can_hit_are_rendered_as_text(world, gesture):
    _unscannable_in_every_range(world)
    log = _shim(world, "git", _GIT_TEXT)
    if gesture == "check":
        assert world.check()[0] == 1
    else:
        assert "new-infra" in _risk(world)[0]["matched"]
    rendered = log.read_bytes() if log.exists() else b""
    assert b"+pika" in rendered and b"UNSCANNED" not in rendered, rendered


@pytest.mark.parametrize("where", ["committed", "staged", "unstaged"])
def test_binary_bytes_never_reach_the_content_patterns(world, where):
    (world.tree / "blob.bin").write_bytes(b"\0\n")
    _git(world.tree, "add", "-A")
    _git(world.tree, "commit", "-qm", "blob")
    (world.tree / "blob.bin").write_bytes(b"\0\npassword=x\nCREATE TABLE t\n")
    if where != "unstaged":
        _git(world.tree, "add", "-A")
    if where == "committed":
        _git(world.tree, "commit", "-qm", "secret bytes")
    world.pika()
    out, _ = _risk(world)
    assert out["matched"] == ["new-infra"], out


def test_an_untracked_file_that_cannot_hit_is_not_read_for_new_infra(world):
    _apply(world.tree, {"notes.txt": "pika\n", "svc/requirements.txt": "pika\n"})
    log = _shim(world, "awk", '''for a in "$@"; do printf '%s\\n' "$a"; done >> "$log"
exec "$real" "$@"
''')
    assert _risk(world)[0]["matched"] == ["new-infra"]
    read = log.read_text().splitlines()
    counts = [sum(line.endswith("/" + name) for line in read) for name in ("notes.txt", "svc/requirements.txt")]
    assert counts == [1, 2], counts             # the content reader reads both; the new-infra feed only the manifest


EVERY_KIND = {
    "Dockerfile": "FROM redis:7", "a/b/api.Dockerfile": "FROM redis:7", "x/worker.dockerfile": "FROM redis:7",
    "docker-compose.yml": "image: redis", "a/docker-compose.x.yaml": "image: redis", "compose.yml": "image: redis",
    "a/compose.yaml": "image: redis", "Chart.yaml": "- name: redis", "values.yaml": "repository: redis",
    "a/values-x.yml": "image: redis", "requirements/prod.txt": "pika", "a/requirements/base.txt": "pika",
    "a/dev-requirements.txt": "pika", "constraints.txt": "pika", "pyproject.toml": '"pika",', "setup.py": "'pika',",
    "setup.cfg": "pika", "Pipfile": 'pika = "*"', "a/package.json": '"kafkajs": "1",',
    "go.mod": "require github.com/streadway/amqp v1", "Cargo.toml": 'lapin = "2"',
    "pom.xml": "<artifactId>amqp-client</artifactId>", "a/build.gradle.kts": "'com.rabbitmq:amqp-client:5'",
    "Gemfile": "gem 'bunny'", "a/Api.csproj": '<PackageReference Include="RabbitMQ.Client" />',
}


def test_every_scannable_kind_reaches_check_and_risk_detect_at_any_depth(world):
    _apply(world.tree, {name: line + "\n" for name, line in EVERY_KIND.items()}, "all")
    rc, out, err = world.check()
    assert rc == 1 and {line.split(":")[0] for line in out.splitlines()} == set(EVERY_KIND), (rc, out, err)
    assert {hit["file"] for hit in _risk(world)[0]["hits"] if hit["category"] == "new-infra"} == set(EVERY_KIND)


def test_a_committed_change_to_other_files_only_is_judged_not_empty(world):
    _apply(world.tree, {"app.py": "import os\n"}, "code only")
    rc, out, err = world.check()
    assert rc == 0 and "new-infra: none" in out, (rc, out, err)


def test_a_users_inter_hunk_context_does_not_shift_line_numbers(world):
    _git(world.root, "config", "diff.interHunkContext", "5")
    _apply(world.tree, {"requirements.txt": "pika\nflask\nredis\n"}, "around flask")
    rc, out, err = world.check()
    assert rc == 1 and "requirements.txt:3 redis:" in out, (rc, out, err)
    assert [h["line"] for h in _risk(world)[0]["hits"] if h["pattern_id"] == "redis"] == [3]


def test_a_rename_between_manifests_is_netted_and_one_into_a_manifest_is_an_addition(world):
    filler = "".join("dep%d\n" % n for n in range(20))
    _upstream(world, {"old/requirements.txt": "pika\n" + filler, "notes.txt": "kafkajs\n" + filler})
    _git(world.root, "config", "diff.renames", "false")
    (world.tree / "new").mkdir()
    _git(world.tree, "mv", "old/requirements.txt", "new/requirements.txt")
    rc, out, err = world.check()
    assert rc == 0 and "new-infra: none" in out, (rc, out, err)
    assert _risk(world)[0]["matched"] == []
    _git(world.tree, "mv", "notes.txt", "new/constraints.txt")
    rc, out, err = world.check()
    assert rc == 1 and out.startswith("new/constraints.txt:1 kafka:") and "rabbitmq" not in out, (rc, out, err)
    assert [h["pattern_id"] for h in _risk(world)[0]["hits"]] == ["kafka"]


# --- `infra_scan.py check` ------------------------------------------------------------------------------------------

def test_the_ac5_control_pika_beside_an_adopt_kafka_row_exits_exactly_1(tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch, records={KAFKA: _adr("kafka")})
    world.pika("add pika")
    rc, out, err = world.check("Uses %s" % KAFKA)
    assert rc == 1, (rc, out, err)
    assert out == "requirements.txt:2 rabbitmq: no accepted ADR applies_to it\n", out


@pytest.mark.parametrize("attribute", ["-diff", "binary"])
def test_a_diff_attribute_does_not_hide_a_hit_from_check(world, attribute):
    _apply(world.tree, {".gitattributes": "requirements.txt %s\n" % attribute})
    world.pika("add pika behind an attribute")
    rc, out, err = world.check()
    assert rc == 1, (rc, out, err)
    assert out.startswith("requirements.txt:2 rabbitmq:"), out


def test_coverage_needs_one_accepted_id_in_the_body_that_applies_to_the_component(world):
    world.pika("add pika")
    assert world.check("See %s." % RABBIT)[0] == 0
    assert world.check("[adr](%s.md)" % RABBIT)[0] == 0
    rc, out, _ = world.check("See %s" % KAFKA)                       # another component's record
    assert rc == 1 and "covered by %s, not named in the body" % RABBIT in out, out
    for near in (RABBIT + "-v2", "x" + RABBIT, "no-" + RABBIT, ""):
        assert world.check(near)[0] == 1, near
    assert world.check()[0] == 1                                      # no --body at all


@pytest.mark.parametrize("record", [_adr("rabbitmq", "proposed"), _adr("everything"), _adr("rabbitmq-ha")])
def test_a_record_that_does_not_bind_or_name_the_component_covers_nothing(tmp_path, monkeypatch, record):
    world = World(tmp_path, monkeypatch, records={RABBIT: record})
    world.pika("add pika")
    rc, out, err = world.check(RABBIT)
    assert rc == 1 and "no accepted ADR applies_to it" in out, (rc, out, err)


def test_a_record_accepted_only_on_the_goal_branch_does_not_cover(tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch, records={})
    _apply(world.tree, {"%s/%s.md" % (DECISIONS, RABBIT): _adr("rabbitmq")})
    world.pika("add both")
    assert world.check(RABBIT)[0] == 1


@pytest.mark.parametrize("how", ["unstaged", "staged", "untracked"])
def test_without_head_the_uncommitted_change_is_judged(world, how):
    if how == "untracked":
        _apply(world.tree, {"svc/requirements.txt": "pika\n"})
    else:
        world.pika()
        if how == "staged":
            _git(world.tree, "add", "-A")
    rc, out, err = world.check()
    assert rc == 1 and "rabbitmq" in out, (rc, out, err)
    rc, _, err = world.check(None, "--head", "HEAD")                 # with --head only commits count
    assert rc == 2 and "empty" in err, (rc, err)


def test_no_hit_is_0_and_an_empty_diff_is_2(world):
    rc, _, err = world.check()
    assert rc == 2 and "empty" in err, (rc, err)
    _apply(world.tree, {"docs/notes.md": "pika\n"})
    rc, out, err = world.check()                                      # a docs-only change was judged
    assert rc == 0 and "new-infra: none" in out, (rc, out, err)


@pytest.mark.parametrize("broken", ["base", "head", "body", "default", "records", "usage"])
def test_what_cannot_be_judged_exits_2(world, broken):
    world.pika("add pika")
    assert world.check()[0] == 1
    extra, body = [], None
    if broken == "base":
        extra = ["--base", "origin/nope"]
    elif broken == "head":
        extra = ["--head", "nope"]
    elif broken == "body":
        extra = ["--body", str(world.stub / "missing")]
    elif broken == "default":
        (world.stub / "default").unlink()
        _git(world.root, "remote", "set-head", "origin", "--delete")
    elif broken == "records":
        (world.stub / "default").write_text("no-such-branch")
    else:
        extra = ["--nope", "x"]
    rc, out, err = world.check(body, *extra)
    assert rc == 2 and err, (rc, out, err)
    assert broken != "default" or "could not read the default branch" in err, err


def test_a_ref_shaped_like_an_option_is_never_passed_to_git_diff(world):
    world.pika("add pika")
    assert world.check()[0] == 1
    target = world.stub / "written"
    rc, _, err = world.check(None, "--base", "--output=%s" % target)
    assert rc == 2 and not list(world.stub.glob("written*")) and not list(world.tree.glob("*HEAD")), (rc, err)


def test_only_an_untracked_file_that_can_hit_is_read(world):
    _apply(world.tree, {"big.bin": "x" * (1024 * 1024 + 1)})
    rc, out, err = world.check()
    assert rc == 0, (rc, out, err)
    _apply(world.tree, {"svc/requirements.txt": "x" * (1024 * 1024 + 1)})
    rc, _, err = world.check()
    assert rc == 2 and "read cap" in err, (rc, err)


def test_a_non_utf8_manifest_and_a_non_ascii_folder_are_still_judged(world):
    (world.tree / "caf\u00e9").mkdir()
    (world.tree / "caf\u00e9" / "requirements.txt").write_bytes(b"# caf\xe9\npika\n")
    _git(world.tree, "add", "-A")
    _git(world.tree, "commit", "-qm", "latin-1")
    rc, out, err = world.check()
    assert rc == 1 and out.startswith("caf\u00e9/requirements.txt:2 rabbitmq"), (rc, out, err)


@pytest.mark.parametrize("key, value", [("diff.noprefix", "true"), ("diff.external", "true"),
                                        ("diff.mnemonicprefix", "true"), ("color.diff", "always"),
                                        ("diff.hide.textconv", "true")])
def test_a_users_diff_settings_do_not_change_the_check(world, key, value):
    world.pika("add pika")
    (world.root / ".git" / "info" / "attributes").write_text("requirements.txt diff=hide\n")
    _git(world.root, "config", key, value)
    rc, out, err = world.check()
    assert rc == 1 and out.startswith("requirements.txt:2 rabbitmq"), (rc, out, err)


def test_without_a_github_answer_the_remotes_head_names_the_default_branch(world):
    world.pika("add pika")
    (world.stub / "default").unlink()
    _git(world.root, "remote", "set-head", "origin", "main")
    assert world.check(RABBIT)[0] == 0
    assert world.check()[0] == 1


def test_a_url_system_root_is_said_to_be_not_judged(tmp_path, monkeypatch):
    url = "https://example.com/org/arch"
    world = World(tmp_path, monkeypatch, config={"architecture": {"system_root": url}})
    world.pika("add pika")
    rc, out, err = world.check()
    assert rc == 0 and "requirements.txt:2 rabbitmq" in out and "NOT JUDGED: records live at %s" % url in out, (out, err)
    (world.sdlc / "config.json").write_text("{}")
    assert world.check()[0] == 1


@pytest.mark.parametrize("value", ["x", {"extend": "acme"}, {"exclude": [1]}])
def test_check_refuses_a_malformed_override(tmp_path, monkeypatch, value):
    world = World(tmp_path, monkeypatch, config={"architecture": {"new_infra": value}})
    _apply(world.tree, {"app.py": "import os\n"}, "no hit")
    rc, out, err = world.check()
    assert rc == 2 and "new_infra" in err and "new-infra: none" not in out, (rc, out, err)
    world.pika("add pika")
    rc, out, err = world.check()
    assert rc == 2 and "new_infra" in err, (rc, out, err)


@pytest.mark.parametrize("config", [{"architecture": {"new_infra": None}}, {"architecture": None}, [1]])
def test_check_says_which_part_of_the_config_must_be_an_object(tmp_path, monkeypatch, config):
    world = World(tmp_path, monkeypatch)
    (world.sdlc / "config.json").write_text(json.dumps(config))
    world.pika("add pika")
    rc, out, err = world.check()
    assert rc == 2 and "must each be an object" in err and "attribute" not in err, (rc, out, err)


def test_check_applies_extend_and_exclude_from_a_goal_worktree(tmp_path, monkeypatch):
    block = {"extend": ["acme-broker"], "exclude": ["pika"]}
    world = World(tmp_path, monkeypatch, config={"architecture": {"new_infra": block}})
    _apply(world.tree, {"requirements.txt": "flask\npika\nacme-broker\n"}, "add both")
    assert not (world.tree / ".sdlc" / "config.json").exists()
    rc, out, err = world.check()
    assert rc == 1 and out == "requirements.txt:3 acme-broker: no accepted ADR applies_to it\n", (rc, out, err)


# --- the gesture as `sigma-review` writes it -------------------------------------------------------------------------

def _clause():
    text = REVIEW.read_text(encoding="utf-8")
    assert "For `new-infra`" in text, "missing clause: %s has no 'For `new-infra`' text" % REVIEW
    start = text.index("For `new-infra`")
    return text[start:text.index("\n- ", start) if "\n- " in text[start:] else text.index("\n## ", start)]


def _command(prefix, **values):
    found = [line.strip() for line in _clause().splitlines() if line.strip().startswith(prefix)]
    assert len(found) == 1, (prefix, found)
    command = found[0]
    for name, value in values.items():
        command = command.replace("<%s>" % name.replace("_", "-"), value)
    return command


def _sh(world, command, cwd):
    env = dict(os.environ, CLAUDE_SKILL_DIR=str(REVIEW.parent))
    return subprocess.run(["sh", "-c", command], cwd=str(cwd), env=env, capture_output=True, text=True, timeout=120)


def _gesture(world, cwd, how="git log --reverse"):
    values = {"remote": "origin", "base": "main", "body_file": shlex.quote(str(world.stub / "doc-body")),
              "owner": "acme", "repo": "widgets", "pr": "9"}
    assert _command("cd ", worktree=".") == "cd ."
    assert _sh(world, _command(how, **values), cwd).returncode == 0
    return _sh(world, _command('python3 "', **values), cwd)


def test_the_documented_gesture_before_a_pr(world):
    world.pika()
    assert _gesture(world, world.tree).returncode == 1                 # uncommitted, nothing names a record
    _git(world.tree, "commit", "-qam", "add pika, per %s" % RABBIT)
    done = _gesture(world, world.tree)
    assert done.returncode == 0, (done.stdout, done.stderr)
    _git(world.tree, "commit", "-q", "--amend", "-m", "add pika, per %s" % KAFKA)
    assert _gesture(world, world.tree).returncode == 1
    assert _gesture(world, world.root).returncode == 2                 # the root checkout on the base diffs nothing


def test_the_documented_gesture_with_a_pr_open(world):
    world.pika("add pika")
    world.body("Per %s.\n" % RABBIT)
    done = _gesture(world, world.tree, "gh api repos/")
    assert done.returncode == 0, (done.stdout, done.stderr)
    world.body("no record\n")
    assert _gesture(world, world.tree, "gh api repos/").returncode == 1


# --- the review gate -------------------------------------------------------------------------------------------------

work = _load("work")


def _record(world, **over):
    rec = dict({"worktree": str(world.tree), "branch": "sdlc/0001-x", "base": "main", "remote": "origin",
                "pr": "9"}, **over)
    work._save(str(world.sdlc), GOAL, rec)


def _verdict(world, verdict="approve", n=[0], **over):
    n[0] += 1
    manifest = dict({"goal": GOAL, "generation_id": "gen%d" % n[0], "brief_sha256": "b" * 64, "pr": "9",
                     "head_sha": _git(world.tree, "rev-parse", "HEAD"), "base_ref": "origin/main"}, **over)
    manifest = {k: v for k, v in manifest.items() if v is not None}
    resolution = world.stub / "resolution.json"
    resolution.write_text(json.dumps({"mechanism": "inline", "host": "claude-code"}))
    result = work._write_review_result(str(world.sdlc), manifest, str(resolution), verdict, "looks fine")
    return result["verdict"], result["reason"]


def test_a_clean_pr_keeps_its_verdict_with_no_gh_call_and_an_uncovered_hit_blocks(world, capsys):
    _record(world)
    _apply(world.tree, {"change.txt": "c\n"}, "clean")
    assert _verdict(world)[0] == "approve" and world.calls() == []
    world.pika("add pika")
    for given in ("approve", "unblock"):
        verdict, reason = _verdict(world, given)
        assert verdict == "block" and reason.endswith("looks fine"), (given, reason)
        first = reason.split("\n\n")[0]
        assert "requirements.txt:2 rabbitmq: covered by %s, not named in the body" % RABBIT in first
        assert "PR description" in first and "applies_to" in first and first.endswith(TAIL), first
    err = capsys.readouterr().err
    assert "new-infra gate turned this review into a block" in err and "test review" not in err, err
    assert ["api", "repos/acme/widgets/pulls/9", "--jq", ".body"] in world.calls()
    world.body("Per %s." % RABBIT)
    assert _verdict(world)[0] == "approve"


def test_bytes_that_are_not_utf8_in_the_pr_description_do_not_block(world):
    world.pika("add pika")
    _record(world)
    assert _verdict(world)[0] == "block"
    (world.stub / "body").write_bytes(b"caf\xe9. Per %s." % RABBIT.encode())
    assert _verdict(world)[0] == "approve"


def test_the_pr_description_is_decoded_as_utf8_in_any_locale():
    """A locale that is not UTF-8 (Windows cp1252; here C with UTF-8 mode off) must not garble or refuse the text."""
    code = ("import importlib.util, sys\n"
            "spec = importlib.util.spec_from_file_location('w', sys.argv[1])\n"
            "work = importlib.util.module_from_spec(spec)\n"
            "spec.loader.exec_module(work)\n"
            "say = \"import sys; sys.stdout.buffer.write(b'caf\\\\xc3\\\\xa9 \\\\xe2\\\\x80\\\\x9d')\"\n"
            "try:\n"
            "    print(ascii(work._run('.', [sys.executable, '-c', say], errors='replace')))\n"
            "except Exception as exc:\n"
            "    print(type(exc).__name__)\n")
    env = dict(os.environ, LC_ALL="C", LANG="C", PYTHONUTF8="0", PYTHONCOERCECLOCALE="0")
    proc = subprocess.run([sys.executable, "-c", code, str(LOOP / "work.py")], capture_output=True, text=True, env=env)
    assert proc.stdout.strip() == ascii("caf\u00e9 \u201d"), (proc.stdout, proc.stderr)


def test_a_review_with_no_pr_or_no_worktree_is_left_alone(world):
    world.pika("add pika")
    _record(world)
    assert _verdict(world)[0] == "block"
    calls = len(world.calls())
    assert _verdict(world, pr=None)[0] == "approve" and len(world.calls()) == calls
    _record(world, worktree="")
    assert _verdict(world)[0] == "approve"


def test_a_url_system_root_keeps_the_verdict_and_says_so(world, capsys):
    world.pika("add pika")
    _record(world)
    assert _verdict(world)[0] == "block"
    url = "https://example.com/org/arch"
    (world.sdlc / "config.json").write_text(json.dumps({"architecture": {"system_root": url}}))
    capsys.readouterr()
    assert _verdict(world)[0] == "approve"
    assert "decision records live at %s: new-infra not judged" % url in capsys.readouterr().err


@pytest.mark.parametrize("broken", ["no-base-ref", "no-head", "bad-head", "body", "default", "repo", "records"])
def test_what_the_gate_cannot_read_is_a_block(world, broken):
    world.pika("add pika")
    world.body("Per %s." % RABBIT)
    _record(world)
    assert _verdict(world)[0] == "approve"
    over = {}
    if broken == "no-base-ref":
        over = {"base_ref": ""}
    elif broken == "no-head":
        over = {"head_sha": ""}
    elif broken == "bad-head":
        over = {"head_sha": "f" * 40}
    elif broken == "body":
        (world.stub / "body").unlink()
    elif broken == "default":
        (world.stub / "default").unlink()
    elif broken == "repo":
        (world.stub / "full_name").write_text("someone/fork")
    else:
        (world.stub / "default").write_text("no-such-branch")
    verdict, reason = _verdict(world, **over)
    assert verdict == "block" and reason.startswith("could not judge new-infra:") and TAIL in reason, reason
    assert broken != "repo" or "fix it with `gh repo set-default" in reason, reason


def test_the_scan_is_of_the_generations_head_not_of_whatever_is_checked_out(world):
    _record(world)
    _apply(world.tree, {"change.txt": "c\n"}, "clean")
    reviewed = _git(world.tree, "rev-parse", "HEAD")
    world.pika("add pika")
    assert _verdict(world, head_sha=reviewed)[0] == "approve"
    assert _verdict(world)[0] == "block"


@pytest.mark.parametrize("local_main", ["behind", "absent"])
def test_the_scan_uses_the_generations_base_ref_never_the_records_local_base(world, local_main):
    _record(world)
    _apply(world.root, {"requirements.txt": "flask\npika\n"}, "upstream added pika")
    _git(world.root, "push", "-q", "origin", "main")
    _git(world.root, "fetch", "-q", "origin")
    _git(world.tree, "merge", "-q", "--ff-only", "origin/main")
    if local_main == "behind":
        _git(world.root, "reset", "-q", "--hard", "HEAD~1")
    else:
        _git(world.root, "checkout", "-q", "--detach")
        _git(world.root, "branch", "-qD", "main")
    _apply(world.tree, {"change.txt": "c\n"}, "adds nothing listed")
    assert _verdict(world)[0] == "approve"
    _apply(world.tree, {"package.json": '{"kafkajs": "2"}\n'}, "adds kafkajs")
    verdict, reason = _verdict(world)
    assert verdict == "block" and "kafka" in reason and "rabbitmq" not in reason, reason


# --- the prose clauses (AC-8, AC-9; model behaviour is unmeasured) ---------------------------------------------------

def _prose(skill):
    return " ".join((ROOT / "skills" / skill / "SKILL.md").read_text(encoding="utf-8").split())


def test_the_review_clause_blocks_and_never_lets_the_reviewer_accept_a_record():
    clause = " ".join(_clause().split())
    for needed in ("goal worktree", "Exit 1 or 2 is a blocking **Bug**", "work.py commit --message",
                   "nothing to commit", "never write `accepted`", "park"):
        assert needed in clause, needed


def test_plan_review_asks_for_a_proposed_draft():
    text = _prose("sigma-plan-review")
    assert 'decisions.py" binding' in text
    assert "is FIX-FIRST: name it and require a `proposed` ADR draft before Implement starts" in text


def test_retro_drafts_proposed_records_and_re_reviews():
    text = _prose("sigma-retro")
    assert "draft each as a `proposed` ADR in the goal worktree (never the root checkout) for human approval" in text
    order = [text.index(step) for step in ("After a draft: `work.py commit`", "`loop.py verify`", "`work.py pr`",
                                           "a fresh post-PR review", "`work.py merge`")]
    assert order == sorted(order), order
    assert "`proposed` only" in text and "file a follow-up" in text


@pytest.mark.parametrize("name", ["GIT_LITERAL_PATHSPECS", "GIT_GLOB_PATHSPECS", "GIT_NOGLOB_PATHSPECS",
                                  "GIT_ICASE_PATHSPECS"])
def test_an_inherited_pathspec_setting_does_not_change_the_check(world, monkeypatch, name):
    world.pika("add pika")
    log = _shim(world, "git", 'env | grep _PATHSPECS= >> "$log"; echo call >> "$log"\nexec "$real" "$@"\n')
    monkeypatch.setenv(name, "1")
    rc, out, err = world.check()
    assert rc == 1 and out.startswith("requirements.txt:2 rabbitmq: covered by"), (rc, out, err)
    assert set(log.read_text().split()) == {"call"}, sorted(set(log.read_text().split()))


def test_the_gate_refuses_a_malformed_override(tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch, config={"architecture": {"new_infra": "x"}})
    _record(world)
    _apply(world.tree, {"change.txt": "c\n"}, "clean")
    verdict, reason = _verdict(world)
    assert verdict == "block" and "new_infra" in reason, (verdict, reason)
