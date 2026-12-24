"""#665: `decisions.py`, the one record parser and the one default-branch reader. Real git: a bare `origin` and a
clone; the CLI cases run the script as a subprocess with a `gh` stub on PATH that only answers the default-branch read."""
import importlib.util
import json
import os
import pathlib
import re
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills" / "sigma-loop" / "scripts" / "decisions.py"
FOLDER = "docs/architecture/decisions"
KAFKA, REDIS = "2026-01-02-use-kafka", "2026-01-03-use-redis"


def _decisions():
    assert SCRIPT.is_file(), "missing module: %s" % SCRIPT
    spec = importlib.util.spec_from_file_location("decisions_665", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _text(status="accepted", applies_to="kafka"):
    return "---\nstatus: %s\nstatement: We decided.\napplies_to: %s\n---\n\n# D\n" % (status, applies_to)


def _git(repo, *args):
    proc = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    return proc.stdout


def _commit(repo, files, message="c"):
    for rel, text in files.items():
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", message)


def _world(tmp_path, files):
    origin, repo = tmp_path / "origin.git", tmp_path / "repo"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    subprocess.run(["git", "clone", "-q", str(origin), str(repo)], check=True, capture_output=True)
    for key, value in (("user.email", "t@example.invalid"), ("user.name", "t"), ("commit.gpgsign", "false")):
        _git(repo, "config", key, value)
    _commit(repo, dict({"f.txt": "x\n"}, **files))
    _git(repo, "push", "-q", "origin", "HEAD:main")
    _git(repo, "fetch", "-q", "origin")
    (repo / ".sdlc").mkdir()
    return repo


def _bound(decisions, repo):
    return decisions.binding(str(repo), str(repo / ".sdlc"), "origin", "main")


def _config(repo, system_root):
    (repo / ".sdlc" / "config.json").write_text(json.dumps({"architecture": {"system_root": system_root}}))


def test_only_the_default_branch_copy_binds(tmp_path):
    decisions = _decisions()
    repo = _world(tmp_path, {})
    _git(repo, "checkout", "-qb", "sdlc/1")
    _commit(repo, {"%s/%s.md" % (FOLDER, KAFKA): _text()})
    assert _bound(decisions, repo).records == []                       # accepted only on the goal branch
    _git(repo, "push", "-q", "origin", "HEAD:main")
    _git(repo, "fetch", "-q", "origin")
    assert [r["id"] for r in _bound(decisions, repo).records] == [KAFKA]
    (repo / FOLDER / (KAFKA + ".md")).write_text(_text("superseded", "redis"))
    (repo / FOLDER / (REDIS + ".md")).write_text(_text())
    assert [(r["id"], r["applies_to"]) for r in _bound(decisions, repo).records] == [(KAFKA, ["kafka"])]


def test_status_is_unquoted_and_case_folded_and_anything_else_never_binds(tmp_path):
    decisions = _decisions()
    files = {"2026-01-0%d-r.md" % n: _text(status) for n, status in enumerate(
        ('"Accepted"', "' ACCEPTED '", "final", "proposed", "superseded", "deprecated", '""'), 1)}
    files["2026-02-01-bom.md"] = "\ufeff" + _text()
    files["2026-02-02-none.md"] = "---\nstatement: s\n---\n"
    files["notes.md"] = _text()
    files["README.md"] = _text()
    repo = _world(tmp_path, {"%s/%s" % (FOLDER, k): v for k, v in files.items()})
    assert [r["id"] for r in _bound(decisions, repo).records] == ["2026-01-01-r", "2026-01-02-r"]
    assert [decisions.record("r.md", _text(s))["status"] for s in ("final", "PROPOSED")] == [None, "proposed"]


@pytest.mark.parametrize("applies_to, items", [
    ("everything", ["everything"]), ("kafka, redis", ["kafka", "redis"]), ('["kafka", \'redis\']', ["kafka", "redis"]),
    pytest.param("\n  - kafka\n\n  # why\n  - \"redis\"\nrevisit_when: later\n- not-an-item", ["kafka", "redis"],
                 id="block-list")])
def test_applies_to_forms_read_from_the_default_branch(tmp_path, applies_to, items):
    decisions = _decisions()
    repo = _world(tmp_path, {"%s/%s.md" % (FOLDER, KAFKA): _text(applies_to=applies_to)})
    assert [r["applies_to"] for r in _bound(decisions, repo).records] == [items]


def test_an_absent_folder_is_empty_and_an_unreadable_ref_is_cannot_tell(tmp_path):
    decisions = _decisions()
    repo = _world(tmp_path, {})
    assert _bound(decisions, repo).records == []
    with pytest.raises(decisions.CannotTell):
        decisions.binding(str(repo), str(repo / ".sdlc"), "origin", "no-such-branch")
    with pytest.raises(decisions.CannotTell):
        decisions.binding(str(tmp_path / "no-repo"), str(repo / ".sdlc"), "origin", "main")


def test_an_oversize_record_and_an_invalid_root_are_cannot_tell(tmp_path):
    decisions = _decisions()
    repo = _world(tmp_path, {"%s/%s.md" % (FOLDER, KAFKA): _text() + "x" * (1024 * 1024)})
    with pytest.raises(decisions.CannotTell, match="read cap"):
        _bound(decisions, repo)
    _config(repo, "../elsewhere")
    with pytest.raises(decisions.CannotTell, match="system_root"):
        _bound(decisions, repo)


def test_a_configured_folder_is_read(tmp_path):
    decisions = _decisions()
    repo = _world(tmp_path, {"arch/decisions/%s.md" % KAFKA: _text()})
    assert _bound(decisions, repo).records == []
    _config(repo, "./arch/")
    assert [r["id"] for r in _bound(decisions, repo).records] == [KAFKA]


def test_a_url_system_root_is_empty_with_a_note_and_no_git_call(tmp_path, monkeypatch):
    decisions = _decisions()
    repo = _world(tmp_path, {"%s/%s.md" % (FOLDER, KAFKA): _text()})
    assert _bound(decisions, repo).records
    _config(repo, "https://example.com/org/arch")

    def refuse(*a, **k):
        raise AssertionError("git was called")
    monkeypatch.setattr(decisions.subprocess, "run", refuse)
    bound = _bound(decisions, repo)
    assert bound.records == [] and "https://example.com/org/arch" in bound.note, bound


def _cli(tmp_path, repo, *args, default="main"):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    gh = bin_dir / "gh"
    gh.write_text('#!/bin/sh\ncase "$*" in "api repos/{owner}/{repo} --jq .default_branch") printf "%%s" "%s";; '
                  '*) exit 1;; esac\n' % default)
    gh.chmod(0o755)
    env = dict(os.environ, PATH="%s%s%s" % (bin_dir, os.pathsep, os.environ["PATH"]), PYTHONDONTWRITEBYTECODE="1")
    proc = subprocess.run([sys.executable, str(SCRIPT), *args], cwd=str(repo), env=env, capture_output=True,
                          text=True, timeout=60)
    return proc.returncode, proc.stdout, proc.stderr


def test_the_binding_verb_lists_ids_and_says_how_the_ref_was_read(tmp_path):
    repo = _world(tmp_path, {"%s/%s.md" % (FOLDER, KAFKA): _text(applies_to="kafka, redis")})
    rc, out, err = _cli(tmp_path, repo, "binding")
    assert rc == 0, err
    assert "refs/remotes/origin/main" in out and "last fetch" in out and ": 1" in out, out
    assert "%s  applies_to: kafka, redis" % KAFKA in out, out


def test_the_binding_verb_takes_the_remote_from_a_base_that_names_one(tmp_path):
    repo = _world(tmp_path, {"%s/%s.md" % (FOLDER, KAFKA): _text()})
    _git(repo, "remote", "rename", "origin", "up")
    rc, out, err = _cli(tmp_path, repo, "binding", "--base", "up/main")
    assert rc == 0 and KAFKA in out and "refs/remotes/up/main" in out, (rc, out, err)
    rc, out, err = _cli(tmp_path, repo, "binding", "--base", "feature/x")     # no remote called `feature`: origin
    assert rc == 2 and "refs/remotes/origin/main" in err and out == "", (rc, out, err)


@pytest.mark.parametrize("default", ["", "no-such-branch"])
def test_the_binding_verb_exits_2_and_never_says_none_when_it_cannot_tell(tmp_path, default):
    repo = _world(tmp_path, {"%s/%s.md" % (FOLDER, KAFKA): _text()})
    assert _cli(tmp_path, repo, "binding")[0] == 0
    if not default:
        _git(repo, "remote", "set-head", "origin", "-d")       # #2482: else `origin/HEAD` names the default
    rc, out, err = _cli(tmp_path, repo, "binding", default=default)
    assert rc == 2 and out == "" and "cannot tell" in err, (rc, out, err)


def test_the_binding_verb_usage_error_exits_2(tmp_path):
    repo = _world(tmp_path, {})
    for args in ((), ("nope",), ("binding", "--base")):
        rc, out, err = _cli(tmp_path, repo, *args)
        assert rc == 2 and "usage" in err and out == "", (args, rc, out, err)


# --- check-design (AC-1): a component that is not `adopt`, not recorded and not a Blocker -----------------------------

_DOC = """# A

## Technology inventory

| Container | Technology | Ring |
| --- | --- | --- |
| Event bus | Kafka | Adopt |
| Cache | **Redis** | trial |
| Metrics | Prometheus | adopt |
| Search | Elasticsearch | adopt |
| Old search | Elasticsearch | hold |
"""
_DESIGN = """# Design

## Components
We add RabbitMQ, and this prose names NATS.

## Blockers
- **B-1.** An ADR for `memcached` must be accepted first.

## Detailed design
Pulsar is mentioned here only.
"""


def _design_world(tmp_path, files=None, design=_DESIGN):
    records = {"%s/2026-01-02-use-nats.md" % FOLDER: _text(applies_to="nats"),
               "%s/2026-01-03-no-rabbitmq.md" % FOLDER: _text(applies_to="kafka") + "We reject RabbitMQ.\n",
               "%s/2026-01-04-celery.md" % FOLDER: _text("proposed", "celery"),
               "docs/architecture/architecture.md": _DOC}
    records.update(files or {})
    repo = _world(tmp_path, records)
    (repo / "design.md").write_text(design)
    return repo


def _check(tmp_path, repo, *components, artifact="design.md"):
    args = ["check-design", artifact]
    for name in components:
        args += ["--component", name]
    return _cli(tmp_path, repo, *args)


def test_check_design_exempts_adopt_recorded_and_blocked_components(tmp_path):
    repo = _design_world(tmp_path)
    rc, out, err = _check(tmp_path, repo, "Kafka", "Event bus", "Prometheus", "NATS", "memcached")
    assert rc == 0 and "every component" in out, (rc, out, err)


@pytest.mark.parametrize("component", [
    "Redis",            # ring trial
    "Elasticsearch",    # adopt in one row, hold in another: not adopt
    "RabbitMQ",         # only mentioned in a record's prose, and in the design outside Blockers
    "Pulsar",           # named after the Blockers section
    "celery",           # only a proposed record
    "memcache",         # not the whole word of the Blocker
])
def test_check_design_reports_a_component_needing_a_blocker(tmp_path, component):
    repo = _design_world(tmp_path)
    rc, out, err = _check(tmp_path, repo, "Kafka", component)
    assert rc == 1 and out.startswith(component + ":") and "Kafka" not in out, (rc, out, err)


def test_check_design_without_a_ring_column_or_a_document_has_no_adopt(tmp_path):
    repo = _design_world(tmp_path, files={"docs/architecture/architecture.md": _DOC.replace("Ring", "Note")})
    assert _check(tmp_path, repo, "Kafka")[0] == 0                       # the kafka record still applies
    assert _check(tmp_path, repo, "Elasticsearch")[0] == 1
    assert _check(tmp_path, repo, "Event bus")[0] == 1
    (repo / "docs" / "architecture" / "architecture.md").unlink()
    assert _check(tmp_path, repo, "Event bus")[0] == 1


@pytest.mark.parametrize("broken", ["artifact", "inventory", "records"])
def test_check_design_exits_2_when_it_cannot_read(tmp_path, broken):
    repo = _design_world(tmp_path)
    assert _check(tmp_path, repo, "Redis")[0] == 1
    artifact, default = "design.md", "main"
    if broken == "artifact":
        artifact = "missing.md"
    elif broken == "inventory":
        (repo / "docs" / "architecture" / "architecture.md").write_text("x" * (1024 * 1024 + 1))
    else:
        default = "no-such-branch"
    rc, out, err = _cli(tmp_path, repo, "check-design", artifact, "--component", "Redis", default=default)
    assert rc == 2 and out == "" and "cannot tell" in err, (rc, out, err)


def test_check_design_with_a_url_root_still_asks_for_a_blocker(tmp_path):
    repo = _design_world(tmp_path)
    _config(repo, "https://example.com/org/arch")
    rc, out, err = _check(tmp_path, repo, "Kafka", "memcached")
    assert rc == 1 and "Kafka:" in out and "memcached:" not in out and "not read" in out, (rc, out, err)


def test_check_design_usage_needs_a_component(tmp_path):
    repo = _design_world(tmp_path)
    rc, out, err = _cli(tmp_path, repo, "check-design", "design.md")
    assert rc == 2 and "usage" in err and out == ""


@pytest.mark.parametrize("skill", ["sigma-goal-design", "sigma-goal-review"])
def test_the_check_design_command_of_the_skill_runs(tmp_path, skill):
    """The gesture is copied out of the skill and only the placeholders are substituted."""
    text = (ROOT / "skills" / skill / "SKILL.md").read_text(encoding="utf-8")
    found = re.findall(r'`(python3 "\$\{CLAUDE_SKILL_DIR\}/\.\./sigma-loop/scripts/decisions\.py" check-design [^`]+)`',
                       text)
    assert len(found) == 1, found
    repo = _design_world(tmp_path)
    (repo / ".sdlc" / "design").mkdir()
    (repo / ".sdlc" / "design" / "7.md").write_text(_DESIGN)
    _cli(tmp_path, repo, "binding")                                        # writes the gh stub
    env = dict(os.environ, PATH="%s%s%s" % (tmp_path / "bin", os.pathsep, os.environ["PATH"]),
               CLAUDE_SKILL_DIR=str(ROOT / "skills" / skill), PYTHONDONTWRITEBYTECODE="1")
    command = found[0].replace("<n>", "7").replace("<name>", "Redis")
    proc = subprocess.run(command, shell=True, cwd=str(repo), env=env, capture_output=True, text=True)
    assert proc.returncode == 1 and proc.stdout.startswith("Redis:"), (proc.returncode, proc.stdout, proc.stderr)


@pytest.mark.parametrize("name", ["GIT_GLOB_PATHSPECS", "GIT_ICASE_PATHSPECS"])
def test_an_inherited_pathspec_setting_does_not_stop_the_records_read(tmp_path, monkeypatch, name):
    decisions = _decisions()
    repo = _world(tmp_path, {"%s/%s.md" % (FOLDER, KAFKA): _text()})
    monkeypatch.setenv(name, "1")
    try:
        found = [r["id"] for r in _bound(decisions, repo).records]
    except decisions.CannotTell as exc:
        found = str(exc)
    assert found == [KAFKA], found


def test_the_location_variables_match_bounded_run():
    spec = importlib.util.spec_from_file_location("bounded_run_665", SCRIPT.parent / "bounded_run.py")
    br = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(br)
    assert _decisions()._LOCATION_VARS == br.LOCATION_VARS


# --- the config lives in the owning checkout: a goal worktree and a subdirectory must read it -------------------------


def _moved_root_world(tmp_path):
    """`system_root` is `arch`, set only in the owning checkout's untracked `.sdlc/config.json`."""
    repo = _world(tmp_path, {"arch/decisions/%s.md" % KAFKA: _text(), "arch/architecture.md": _DOC,
                             "src/keep.txt": "x\n"})
    _config(repo, "arch")
    (repo / "design.md").write_text(_DESIGN)
    return repo


def _from(tmp_path, repo, where):
    if where == "subdirectory":
        return repo / "src"
    worktree = repo / ".sdlc" / "work" / "7"
    _git(repo, "worktree", "add", "-q", "-b", "sdlc/7", str(worktree))
    assert not (worktree / ".sdlc" / "config.json").exists()
    return worktree if where == "worktree" else worktree / "src"


@pytest.mark.parametrize("where", ["worktree", "subdirectory", "worktree-subdirectory"])
def test_binding_and_check_design_read_the_configured_root_from_anywhere(tmp_path, where):
    repo = _moved_root_world(tmp_path)
    cwd = _from(tmp_path, repo, where)
    rc, out, err = _cli(tmp_path, cwd, "binding")
    assert rc == 0 and "%s  applies_to: kafka" % KAFKA in out, (rc, out, err)
    design = str(repo / "design.md")
    rc, out, err = _cli(tmp_path, cwd, "check-design", design, "--component", "Prometheus", "--component", "Kafka")
    assert rc == 0 and "every component" in out, (rc, out, err)


def test_an_explicit_sdlc_and_repo_root_win(tmp_path):
    repo = _moved_root_world(tmp_path)
    cwd = _from(tmp_path, repo, "worktree")
    other = tmp_path / "other-sdlc"
    other.mkdir()
    (other / "config.json").write_text(json.dumps({"architecture": {"system_root": "elsewhere"}}))
    rc, out, err = _cli(tmp_path, cwd, "binding", "--sdlc", str(other))
    assert rc == 0 and ": 0" in out and KAFKA not in out, (rc, out, err)
    rc, out, err = _cli(tmp_path, tmp_path, "binding", "--repo-root", str(repo))
    assert rc == 0 and KAFKA in out, (rc, out, err)


# --- one test per clause that had none -------------------------------------------------------------------------------


@pytest.mark.parametrize("order", [("hold", "adopt"), ("adopt", "hold")])
def test_a_component_is_adopt_only_when_every_row_naming_it_is(tmp_path, order):
    decisions = _decisions()
    rows = "".join("| Queue %d | ActiveMQ | %s |\n" % (n, ring) for n, ring in enumerate(order))
    repo = _world(tmp_path, {"docs/architecture/architecture.md": _DOC + rows})
    ring_of = decisions.rings(str(repo), str(repo / ".sdlc"))
    assert ring_of["activemq"] is False and ring_of["kafka"] is True, ring_of


def test_a_stray_git_dir_does_not_choose_the_repository_read(tmp_path, monkeypatch):
    decisions = _decisions()
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    repo = _world(tmp_path / "a", {"%s/%s.md" % (FOLDER, KAFKA): _text()})
    decoy = _world(tmp_path / "b", {"%s/%s.md" % (FOLDER, REDIS): _text()})
    monkeypatch.setenv("GIT_DIR", str(decoy / ".git"))
    assert [r["id"] for r in _bound(decisions, repo).records] == [KAFKA]


def test_a_symlink_in_the_records_folder_never_binds(tmp_path):
    """The link's target text is a whole accepted record, so only the file mode keeps it out."""
    decisions = _decisions()
    repo = _world(tmp_path, {"%s/%s.md" % (FOLDER, KAFKA): _text()})
    (tmp_path / "target").write_bytes(_text().encode("utf-8"))
    oid = _git(repo, "hash-object", "-w", str(tmp_path / "target")).strip()
    _git(repo, "update-index", "--add", "--cacheinfo", "120000,%s,%s/%s.md" % (oid, FOLDER, REDIS))
    _git(repo, "commit", "-qm", "link")
    _git(repo, "push", "-q", "origin", "HEAD:main")
    _git(repo, "fetch", "-q", "origin")
    assert REDIS in _git(repo, "ls-tree", "-r", "--name-only", "origin/main")
    assert [r["id"] for r in _bound(decisions, repo).records] == [KAFKA]


# --- #2505: the owning `.sdlc` in every layout, and a refusal wherever it or the records cannot be told -------------


def _plain_repo(path):
    for key, value in (("user.email", "t@example.invalid"), ("user.name", "t"), ("commit.gpgsign", "false")):
        _git(path, "config", key, value)


def _origin(tmp_path, files):
    """A bare `origin` whose main holds `files`."""
    origin, seed = tmp_path / "origin.git", tmp_path / "seed"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(seed)], check=True)
    _plain_repo(seed)
    _commit(seed, dict({".gitignore": ".sdlc/\n", "requirements.txt": "flask\n", "src/keep.txt": "x\n"}, **files))
    _git(seed, "push", "-q", str(origin), "HEAD:main")
    return origin


def _clone(origin, path, *flags):
    subprocess.run(["git", "clone", "-q", *flags, str(origin), str(path)], check=True, capture_output=True)
    _plain_repo(path)
    return path


def _worktree(repo, path):
    _git(repo, "worktree", "add", "-q", "-b", "sdlc/7", str(path), "origin/main")
    return path


def _sdlc_config(project, **architecture):
    (project / ".sdlc").mkdir(parents=True, exist_ok=True)
    (project / ".sdlc" / "config.json").write_text(json.dumps({"architecture": architecture}))


def _scan(tmp_path, cwd, *args):
    """`infra_scan.py`, with the `gh` stub `_cli` wrote."""
    env = dict(os.environ, PATH="%s%s%s" % (tmp_path / "bin", os.pathsep, os.environ["PATH"]),
               PYTHONDONTWRITEBYTECODE="1")
    proc = subprocess.run([sys.executable, str(SCRIPT.parent / "infra_scan.py"), *args], cwd=str(cwd), env=env,
                          capture_output=True, text=True, timeout=60)
    return proc.returncode, proc.stdout, proc.stderr


def _layout(tmp_path, kind):
    """A main checkout whose git dir is not `<checkout>/.git`."""
    origin = _origin(tmp_path, {"arch/decisions/%s.md" % KAFKA: _text()})
    if kind == "separate-git-dir":
        (tmp_path / "store").mkdir()
        return _clone(origin, tmp_path / "project", "--separate-git-dir=%s" % (tmp_path / "store" / "p.git"))
    if kind == "symlinked-git":
        repo = _clone(origin, tmp_path / "project")
        (repo / ".git").rename(tmp_path / "moved.git")
        (repo / ".git").symlink_to(tmp_path / "moved.git", target_is_directory=True)
        return repo
    top = tmp_path / "super"
    subprocess.run(["git", "init", "-q", "-b", "main", str(top)], check=True)
    _plain_repo(top)
    _git(top, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(origin), "sub")
    _plain_repo(top / "sub")
    return top / "sub"


@pytest.mark.parametrize("kind", ["separate-git-dir", "submodule", "symlinked-git"])
def test_every_layout_reads_the_owning_config_from_a_goal_worktree(tmp_path, kind):
    repo = _layout(tmp_path, kind)
    _sdlc_config(repo, system_root="arch", new_infra={"extend": ["acme-broker"]})
    tree = _worktree(repo, repo / ".sdlc" / "work" / "7")
    _sdlc_config(tree)                                                   # the worktree's own never wins
    (tree / "requirements.txt").write_text("flask\nacme-broker\n")
    rc, out, err = _cli(tmp_path, tree, "binding")
    assert rc == 0 and "%s  applies_to: kafka" % KAFKA in out, (rc, out, err)
    rc, out, err = _scan(tmp_path, tree, "check", "--base", "origin/main")
    assert rc == 1 and "requirements.txt:2 acme-broker:" in out, (rc, out, err)


def test_a_separate_git_dir_main_checkout_without_config_reads_the_default(tmp_path):
    origin = _origin(tmp_path, {"%s/%s.md" % (FOLDER, KAFKA): _text()})
    repo = _clone(origin, tmp_path / "project", "--separate-git-dir=%s" % (tmp_path / "p.git"))
    rc, out, err = _cli(tmp_path, repo, "binding")
    assert rc == 0 and KAFKA in out, (rc, out, err)


def test_a_worktree_outside_a_separate_git_dir_project_is_refused(tmp_path):
    origin = _origin(tmp_path, {"%s/%s.md" % (FOLDER, KAFKA): _text()})
    (tmp_path / "store").mkdir()
    repo = _clone(origin, tmp_path / "project", "--separate-git-dir=%s" % (tmp_path / "store" / "p.git"))
    _sdlc_config(repo, system_root="arch")
    tree = _worktree(repo, tmp_path / "outside")
    _sdlc_config(tmp_path / "store" / "src")                             # a decoy beside the git dir
    rc, out, err = _cli(tmp_path, tree / "src", "binding")
    assert rc == 2 and out == "" and "pass --sdlc" in err, (rc, out, err)


def _nested(tmp_path, records="proj/arch", ignore=".sdlc/\n"):
    """A project below the top level, holding its records at `records`."""
    origin = _origin(tmp_path, {"%s/decisions/%s.md" % (records, KAFKA): _text(),
                                "proj/requirements.txt": "flask\n", ".gitignore": ignore})
    return _clone(origin, tmp_path / "repo")


def test_an_outside_worktree_of_a_nested_project_reads_its_config(tmp_path):
    repo = _nested(tmp_path)
    _sdlc_config(repo / "proj", system_root="proj/arch")
    tree = _worktree(repo, tmp_path / "outside")
    rc, out, err = _cli(tmp_path, tree / "proj", "binding")
    assert rc == 0 and KAFKA in out, (rc, out, err)


def test_a_nested_projects_worktree_does_not_read_the_top_levels_config(tmp_path):
    repo = _nested(tmp_path)
    _sdlc_config(repo, system_root="elsewhere")
    _sdlc_config(repo / "proj", system_root="proj/arch")
    tree = _worktree(repo, repo / "proj" / ".sdlc" / "work" / "7")
    rc, out, err = _cli(tmp_path, tree, "binding")
    assert rc == 0 and KAFKA in out, (rc, out, err)


def test_a_symlinked_start_directory_is_resolved(tmp_path):
    repo = _nested(tmp_path)
    _sdlc_config(repo / "proj", system_root="proj/arch")
    tree = _worktree(repo, tmp_path / "outside")
    (tmp_path / "link").symlink_to(tree / "proj", target_is_directory=True)
    rc, out, err = _cli(tmp_path, tmp_path, "binding", "--repo-root", str(tmp_path / "link"))
    assert rc == 0 and KAFKA in out, (rc, out, err)


def test_a_worktree_inside_an_unrelated_project_is_refused(tmp_path):
    origin = _origin(tmp_path, {"%s/%s.md" % (FOLDER, KAFKA): _text()})
    repo = _clone(origin, tmp_path / "project", "--separate-git-dir=%s" % (tmp_path / "p.git"))
    other = tmp_path / "other"
    subprocess.run(["git", "init", "-q", str(other)], check=True)
    _sdlc_config(other, system_root="arch")
    tree = _worktree(repo, other / "wt")
    rc, out, err = _cli(tmp_path, tree, "binding")
    assert rc == 2 and out == "" and "pass --sdlc" in err, (rc, out, err)


def _bare_worktree(tmp_path):
    """A worktree of a bare repository, under a folder no git repository holds."""
    origin = _origin(tmp_path, {"arch/decisions/%s.md" % KAFKA: _text()})
    bare = tmp_path / "bare.git"
    subprocess.run(["git", "clone", "-q", "--bare", str(origin), str(bare)], check=True, capture_output=True)
    _git(bare, "config", "remote.origin.fetch", "+refs/heads/*:refs/remotes/origin/*")
    _git(bare, "fetch", "-q", "origin")
    tree = _worktree(bare, tmp_path / "plain" / "tree")
    _sdlc_config(tree, system_root="arch")
    return tree


def test_a_bare_repository_worktree_reads_its_own_config(tmp_path):
    tree = _bare_worktree(tmp_path)
    rc, out, err = _cli(tmp_path, tree, "binding")
    assert rc == 0 and KAFKA in out, (rc, out, err)


def test_a_config_above_a_worktree_that_git_cannot_read_is_skipped(tmp_path):
    tree = _bare_worktree(tmp_path)
    _sdlc_config(tree.parent, system_root="elsewhere")                   # in no repository
    rc, out, err = _cli(tmp_path, tree, "binding")
    assert rc == 0 and KAFKA in out, (rc, out, err)


def test_owning_sdlc_without_git_is_the_start_directory(tmp_path):
    start = tmp_path.resolve()
    assert _decisions().owning_sdlc(str(start)) == os.path.join(str(start), ".sdlc")


def test_a_nested_project_with_project_relative_records_is_refused(tmp_path):
    repo = _nested(tmp_path)
    proj = repo / "proj"
    _sdlc_config(proj, system_root="arch", new_infra={"extend": ["acme-broker"]})
    (proj / "requirements.txt").write_text("flask\nacme-broker\n")
    rc, out, err = _cli(tmp_path, proj, "binding")
    assert rc == 2 and out == "" and "proj/arch/decisions" in err, (rc, out, err)
    rc, out, err = _cli(tmp_path, repo, "binding", "--sdlc", "proj/.sdlc/")
    assert rc == 2 and out == "" and "proj/arch/decisions" in err, (rc, out, err)
    rc, out, err = _scan(tmp_path, proj, "check", "--base", "origin/main")
    assert rc == 2 and "proj/arch/decisions" in err, (rc, out, err)
    _sdlc_config(proj, system_root="proj/arch", new_infra={"extend": ["acme-broker"]})
    rc, out, err = _scan(tmp_path, proj, "check", "--base", "origin/main")
    assert rc == 1 and "proj/requirements.txt:2 acme-broker:" in out, (rc, out, err)


def test_brief_refuses_a_nested_projects_unread_records(tmp_path):
    repo = _nested(tmp_path)
    _sdlc_config(repo / "proj", system_root="arch")
    rc, out, err = _cli(tmp_path, repo / "proj", "brief", "7")
    assert rc == 2 and "proj/arch/decisions" in err, (rc, out, err)


def test_an_unsettled_default_refuses_a_nested_projects_records(tmp_path):
    repo = _nested(tmp_path)
    _sdlc_config(repo / "proj", system_root="arch")
    _git(repo, "remote", "set-head", "origin", "-d")
    rc, out, err = _cli(tmp_path, repo / "proj", "brief", "7", default="")
    assert rc == 2 and "holds decision records" in err, (rc, out, err)


def test_a_remote_that_is_not_configured_refuses_a_nested_projects_records(tmp_path):
    repo = _nested(tmp_path)
    (repo / "proj" / ".sdlc").mkdir()
    (repo / "proj" / ".sdlc" / "config.json").write_text(json.dumps(
        {"architecture": {"system_root": "arch"}, "work": {"remote": "nope"}}))
    rc, out, err = _cli(tmp_path, repo / "proj", "brief", "7")
    assert rc == 2 and "is not a configured remote" in err and "holds decision records" in err, (rc, out, err)


def test_owning_sdlc_cannot_tell_when_git_fails_beside_a_git_entry(tmp_path):
    decisions = _decisions()
    (tmp_path / ".git").write_text("gitdir: %s\n" % (tmp_path / "gone"))
    (tmp_path / "sub").mkdir()
    with pytest.raises(decisions.CannotTell):
        decisions.owning_sdlc(str(tmp_path / "sub"))


def _moved_worktree(tmp_path):
    """A linked worktree whose per-worktree `core.worktree` points elsewhere, so it is not under its top level."""
    repo = _world(tmp_path, {})
    tree = _worktree(repo, tmp_path / "linked")
    (tmp_path / "elsewhere").mkdir()
    _git(repo, "config", "extensions.worktreeConfig", "true")
    _git(tree, "config", "--worktree", "core.worktree", str(tmp_path / "elsewhere"))
    return repo, tree


def test_a_start_outside_its_top_level_does_not_loop(tmp_path):
    repo, tree = _moved_worktree(tmp_path)
    code = ("import importlib.util, sys\n"
            "spec = importlib.util.spec_from_file_location('d', sys.argv[1])\n"
            "mod = importlib.util.module_from_spec(spec)\n"
            "spec.loader.exec_module(mod)\n"
            "print(mod.owning_sdlc(sys.argv[2]))\n")
    try:
        proc = subprocess.run([sys.executable, "-c", code, str(SCRIPT), str(tree)], capture_output=True, text=True,
                              timeout=20)
    except subprocess.TimeoutExpired:
        pytest.fail("owning_sdlc did not return")
    assert proc.stdout.strip() == str((repo / ".sdlc").resolve()), (proc.stdout, proc.stderr)


def test_a_start_outside_its_top_level_reads_no_config_around_the_start(tmp_path):
    repo, tree = _moved_worktree(tmp_path)
    _sdlc_config(repo)
    _sdlc_config(tree, system_root="arch")
    (repo / ".sdlc" / "config.json").unlink()
    assert _decisions().owning_sdlc(str(tree)) == str((repo / ".sdlc").resolve())


def _bare_clone_layout(tmp_path, project=""):
    """A bare clone at p2/.git; the only config is in the p2/main worktree."""
    origin = _origin(tmp_path, {"arch/decisions/%s.md" % KAFKA: _text(), "proj/keep.txt": "x\n"})
    bare = tmp_path / "p2" / ".git"
    subprocess.run(["git", "clone", "-q", "--bare", str(origin), str(bare)], check=True, capture_output=True)
    _git(bare, "config", "remote.origin.fetch", "+refs/heads/*:refs/remotes/origin/*")
    _git(bare, "fetch", "-q", "origin")
    tree = _worktree(bare, tmp_path / "p2" / "main")
    _sdlc_config(tree / project, system_root="arch")
    return tree


@pytest.mark.parametrize("project", ["", "proj"])
def test_a_bare_clone_at_dot_git_reads_the_worktrees_config(tmp_path, project):
    tree = _bare_clone_layout(tmp_path, project)
    rc, out, err = _cli(tmp_path, tree / project, "binding")
    assert rc == 0 and KAFKA in out, (rc, out, err)


def test_a_bare_clone_at_dot_git_without_config_reads_the_default(tmp_path):
    tree = _bare_clone_layout(tmp_path)
    (tree / ".sdlc" / "config.json").unlink()
    assert _decisions().owning_sdlc(str(tree)) == str((tmp_path / "p2" / ".sdlc").resolve())
    rc, out, err = _cli(tmp_path, tree, "binding")
    assert rc == 0 and KAFKA not in out, (rc, out, err)


# --- #2505: a config only in a nested project is never answered "none" from the top level -----------------------------


def test_from_the_top_level_a_nested_only_config_is_refused_not_zero(tmp_path):
    repo = _nested(tmp_path, ignore=".sdlc/state/\n")
    _sdlc_config(repo / "proj", system_root="proj/arch")
    for verb in (["binding"], ["brief", "7"]):
        rc, out, err = _cli(tmp_path, repo, *verb)
        assert rc == 2 and str(repo / "proj") in err and "--sdlc" in err, (verb, rc, out, err)
    (repo / "proj" / "requirements.txt").write_text("flask\npika\n")
    rc, out, err = _scan(tmp_path, repo, "check", "--base", "origin/main")
    assert rc == 2 and str(repo / "proj") in err, (rc, out, err)
    rc, out, err = _cli(tmp_path, repo, "binding", "--sdlc", "proj/.sdlc")
    assert rc == 0 and KAFKA in out, (rc, out, err)


def test_from_a_goal_worktree_a_nested_only_config_of_the_main_checkout_is_refused(tmp_path):
    repo = _nested(tmp_path, ignore=".sdlc/state/\n")
    _sdlc_config(repo / "proj", system_root="proj/arch")
    tree = _worktree(repo, repo / ".sdlc" / "work" / "7")
    rc, out, err = _cli(tmp_path, tree, "binding")
    assert rc == 2 and str(repo / "proj") in err, (rc, out, err)


def test_a_tracked_nested_only_config_is_refused_too(tmp_path):
    origin = _origin(tmp_path, {"proj/.sdlc/config.json": "{}", ".gitignore": ""})
    repo = _clone(origin, tmp_path / "repo")
    rc, out, err = _cli(tmp_path, repo, "binding")
    assert rc == 2 and str(repo / "proj") in err, (rc, out, err)


@pytest.mark.parametrize("unsettled", ["no-default", "unconfigured-remote"])
def test_an_unread_default_with_a_nested_only_config_is_refused(tmp_path, unsettled):
    repo = _nested(tmp_path, ignore=".sdlc/state/\n")
    _sdlc_config(repo / "proj", system_root="proj/arch")
    if unsettled == "no-default":
        _git(repo, "remote", "set-head", "origin", "-d")
    else:
        _git(repo, "remote", "rename", "origin", "upstream")
    rc, out, err = _cli(tmp_path, repo, "brief", "7", default="")
    assert rc == 2 and str(repo / "proj") in err, (rc, out, err)


@pytest.mark.parametrize("left", ["top-config", "ignored", "leftover-work", "leftover-worktree", "deleted"])
def test_zero_records_is_still_answered_when_no_nested_project_is_left_unread(tmp_path, left):
    origin = _origin(tmp_path, {"f.txt": "x\n", ".gitignore": ""})
    repo = _clone(origin, tmp_path / "repo")
    where = {"leftover-work": "tools/.sdlc/work/9", "leftover-worktree": "tools/worktrees/9"}.get(left, "proj")
    _sdlc_config(repo / where)
    if left == "top-config":
        _sdlc_config(repo)
    elif left == "ignored":
        (repo / ".git" / "info" / "exclude").write_text("proj/\n")
    elif left == "deleted":
        _git(repo, "add", "-f", "proj/.sdlc/config.json")
        (repo / "proj" / ".sdlc" / "config.json").unlink()
    rc, out, err = _cli(tmp_path, repo, "binding", "--sdlc", str(tmp_path / "no-config" / ".sdlc"))
    assert rc == 0, (rc, out, err)


def test_a_nested_project_run_from_inside_may_hold_no_record(tmp_path):
    repo = _clone(_origin(tmp_path, {"proj/keep.txt": "x\n", ".gitignore": ""}), tmp_path / "repo")
    _sdlc_config(repo / "proj", system_root="proj/arch")
    rc, out, err = _cli(tmp_path, repo / "proj", "binding")
    assert rc == 0, (rc, out, err)


def test_the_prefix_is_empty_without_git(tmp_path):
    assert _decisions()._prefix(str(tmp_path / "p" / ".sdlc")) == ""


def test_the_prefix_cannot_tell_when_git_fails(tmp_path):
    decisions = _decisions()
    (tmp_path / ".git").write_text("gitdir: %s\n" % (tmp_path / "gone"))
    (tmp_path / "p").mkdir()
    with pytest.raises(decisions.CannotTell):
        decisions._prefix(str(tmp_path / "p" / ".sdlc"))


def _executable_world(tmp_path):
    repo = _world(tmp_path, {"%s/%s.md" % (FOLDER, KAFKA): _text()})
    _git(repo, "update-index", "--chmod=+x", "%s/%s.md" % (FOLDER, KAFKA))
    _git(repo, "commit", "-qm", "executable")
    _git(repo, "push", "-q", "origin", "HEAD:main")
    _git(repo, "fetch", "-q", "origin")
    assert _git(repo, "ls-tree", "-r", "origin/main", "--", FOLDER).startswith("100755 ")
    return repo


def test_an_executable_record_binds(tmp_path):
    repo = _executable_world(tmp_path)
    assert [r["id"] for r in _bound(_decisions(), repo).records] == [KAFKA]


def test_an_executable_record_is_seen_by_the_probe(tmp_path):
    repo = _executable_world(tmp_path)
    _git(repo, "remote", "set-head", "origin", "-d")
    rc, out, err = _cli(tmp_path, repo, "brief", "7", default="")
    assert rc == 2 and "holds decision records" in err, (rc, out, err)
