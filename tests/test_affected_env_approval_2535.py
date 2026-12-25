"""#2535: the separate environment approval of the affected-only command, and the full-run doubts around it.

Every guard clause here was broken on its own and seen red. No git trust or approval is set in the real repository:
each test builds its own temporary repository and passes its own `environ`.

DOCUMENTED INVOCATION: python -m pytest tests/test_affected_env_approval_2535.py
"""
import importlib.util
import json
import os
import pathlib
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "skills" / "sigma-loop" / "scripts"
IDENTITY = "owner/repo"
COMMAND = "pytest tests/ -q"
TEMPLATE = "pytest tests/ -q {files}"
VAR, VERIFY_VAR = "SIGMA_TRUSTED_AFFECTED_SHA256", "SIGMA_TRUSTED_VERIFY_SHA256"
PLAN = "## Test map\n- AC-1: tests/test_a.py::test_x, tests/test_b.py::test_y\n"


def _load(name):
    spec = importlib.util.spec_from_file_location(name + "_t2535", SCRIPTS / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


sp = _load("shell_policy")
at = _load("affected_tests")


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for name in [k for k in os.environ if k.startswith("GIT_")] + [VAR, VERIFY_VAR]:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def repo(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "remote", "add", "origin", "https://github.com/Owner/Repo.git"],
                   check=True)
    (tmp_path / "tests").mkdir()
    for name in ("test_a.py", "test_b.py"):
        (tmp_path / "tests" / name).write_text("def test_x():\n    pass\n")
    return tmp_path


def _value(template=TEMPLATE):
    return sp.affected_approval_value(IDENTITY, template)


def refusal(repo, template=TEMPLATE, value=None, **extra):
    env = dict(extra)
    if value is not None:
        env[VAR] = value
    return sp.affected_refusal(repo, template, environ=env)


# ------------------------------------------------------------------ the approval

def test_the_affected_value_approves_its_own_template(repo):
    assert refusal(repo, value=_value()) is None


def test_unset_refuses(repo):
    assert refusal(repo)


def test_a_verify_domain_value_does_not_approve_the_affected_command(repo):
    assert sp.approval_value(IDENTITY, TEMPLATE) != _value()
    assert refusal(repo, value=sp.approval_value(IDENTITY, TEMPLATE))


def test_the_verify_variable_does_not_approve_the_affected_command(repo):
    assert refusal(repo, **{VERIFY_VAR: _value()})


def test_a_different_template_is_refused(repo):
    assert refusal(repo, "pytest tests/ -x {files}", value=_value())


@pytest.mark.parametrize("template", [
    "pytest tests/ -q", "pytest {files} {files}", "pytest {files} -q", "pytest{files}", "pytest -q\nrm x {files}",
    "pytest -q\r {files}", "pytest\x00 {files}",
])
def test_a_template_that_is_not_one_trailing_slot_is_refused_even_when_approved(repo, template):
    assert refusal(repo, template, value=_value(template))


@pytest.mark.parametrize("template", [None, 7, b"pytest {files}"])
def test_a_non_string_template_is_refused_not_raised(repo, template):
    assert sp.affected_refusal(repo, template, environ={VAR: "0" * 64})
    assert "not one line" in refusal(repo, template=template)


def test_the_refusal_never_prints_the_value_or_the_command(repo):
    text = refusal(repo, "pytest secretflag {files}", value=_value())
    assert _value() not in text and "secretflag" not in text


def test_a_repository_file_naming_either_variable_refuses_both_approvals(repo):
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "t"], check=True)
    for name in (VAR, VERIFY_VAR):
        (repo / ".envrc").write_text("export %s=x\n" % name)
        subprocess.run(["git", "-C", str(repo), "add", "-f", ".envrc"], check=True)
        assert refusal(repo, value=_value()), name
        env = {VERIFY_VAR: sp.approval_value(IDENTITY, COMMAND)}
        assert sp.environment_approval(repo, [COMMAND], environ=env)[0] == "repository-sourced", name


# ------------------------------------------------------------------ appendable names and the approved command

@pytest.mark.parametrize("name", ["tests/test_a.py", "tests/unit/test_a-b.py"])
def test_plain_test_paths_are_appendable(name):
    assert at.appendable(name)


@pytest.mark.parametrize("name", [
    "other/test_a.py", "tests/helper.py", "tests/test_a.py;rm", "tests/test a.py", "tests/../test_a.py",
    "tests/./test_a.py", "-x/test_a.py", "tests/test_a.txt", "tests/--ignore=test_a.py", "tests/test_a.py\n", "tests/test_é.py",
])
def test_anything_else_is_not_appendable(name):
    assert not at.appendable(name)


def problem(files, approval=None, command=COMMAND):
    return at.environment_problem(TEMPLATE, files, approval or (lambda t: None), command)


def test_no_problem_for_plain_files_under_the_approved_paths():
    assert problem(["tests/test_a.py"]) is None


def test_a_refused_approval_is_the_problem():
    assert problem(["tests/test_a.py"], approval=lambda t: "not approved") == "not approved"


def test_one_non_appendable_file_runs_everything():
    assert problem(["tests/test_a.py", "scripts/test_b.py"])
    # no named path or exclusion here, so only the appendable check can refuse
    assert "not a plain test module" in problem(["tests/test_a.py", "scripts/test_b.py"], command="pytest")


@pytest.mark.parametrize("command", [
    "pytest tests/ --ignore=tests/test_a.py",
    "pytest tests/ --ignore tests/test_a.py",
    "pytest tests/ --ignore=tests",
    "pytest --ignore-glob=*test_a*",
    "pytest --ignore-glob */test_a.py",
    "pytest tests/ --deselect=tests/test_a.py::test_x",
    "pytest tests/ --deselect tests/test_a.py",
    "pytest other/",
    "pytest tests/test_b.py",
    "pytest -q tests/unit",
    "pytest 'tests",
    "pytest tests/ --igno=tests/test_a.py",
    "pytest tests/ --desel tests/test_a.py",
    "pytest tests/ --ignore=/abs/path",
    "pytest tests/ --ignore-glob=tests",
    "pytest tests/ @args.txt",
    "pytest tests/ && pytest other",
    "bash scripts/verify.sh",
    "make test",
    "pytest tests/test_a.py::test_x",
    "pytest -- tests/test_b.py",
])
def test_a_file_the_approved_command_excludes_runs_everything(command):
    assert problem(["tests/test_a.py"], command=command)


@pytest.mark.parametrize("command", [
    "pytest", "pytest -q -x", "pytest tests", "pytest ./tests/", "pytest tests/test_a.py",
    "python3 -m pytest tests/ --ignore=tests/test_b.py -rsEf -q -n 2 -p no:cacheprovider",
    "pytest -n auto --deselect tests/test_b.py::test_x", "pytest --tb short",
    "pytest -n2 -pno:x",
])
def test_an_approved_command_that_includes_the_file_is_fine(command):
    assert problem(["tests/test_a.py"], command=command) is None


@pytest.mark.parametrize("command", [None, "", 3])
def test_without_an_approved_command_everything_runs(command):
    assert problem(["tests/test_a.py"], command=command)


# ------------------------------------------------------------------ select

def config(template=TEMPLATE, command=COMMAND):
    return {"verify": {"command": command, "affected": {"command": template}}}


def pick(repo, trust="environment", approval="default", plan=PLAN, cfg=None):
    if approval == "default":
        env = {VAR: _value()}
        approval = lambda t: sp.affected_refusal(repo, t, environ=env)  # noqa: E731
    return at.select(cfg or config(), plan, str(repo), ".sdlc", "feature/auth", ["tests/test_a.py"], trust,
                     approval=approval)


def test_environment_trust_with_both_approvals_selects(repo):
    got = pick(repo)
    assert got["full"] is False, got
    assert got["command"] == "pytest tests/ -q tests/test_a.py tests/test_b.py"


def test_environment_trust_without_an_approval_callable_runs_the_full_command(repo):
    got = pick(repo, approval=None)
    assert got["full"] is True and "git-local" in got["reason"]


@pytest.mark.parametrize("trust", [None, "something-else"])
def test_an_approval_never_helps_a_trust_that_is_not_environment(repo, trust):
    assert pick(repo, trust=trust)["full"] is True


def test_environment_trust_with_a_refused_approval_runs_the_full_command(repo):
    got = pick(repo, approval=lambda t: "not approved here")
    assert got["full"] is True and got["reason"] == "not approved here"


def test_a_refused_approval_is_reported_before_the_plan_is_read(repo):
    got = pick(repo, approval=lambda t: "not approved here", plan=None)
    assert got["reason"] == "not approved here"


def test_a_selected_file_the_approved_command_ignores_runs_the_full_command(repo):
    command = "pytest tests/ --ignore=tests/test_b.py"
    got = pick(repo, cfg=config(command=command))
    assert got["full"] is True and "tests/test_b.py" in got["reason"]


def test_git_local_trust_is_unchanged_by_the_exclusion_checks(repo):
    command = "pytest tests/ --ignore=tests/test_b.py"
    assert pick(repo, trust="git-local", cfg=config(command=command))["full"] is False


def test_an_unlisted_group_file_that_is_not_appendable_runs_the_full_command(repo):
    (repo / "scripts").mkdir()
    (repo / "scripts" / "test_z.py").write_text("")
    plan = PLAN + "- AC-2: scripts/test_z.py::test_x\n"
    got = pick(repo, plan=plan)
    assert got["full"] is True and "scripts/test_z.py" in got["reason"]


# ------------------------------------------------------------------ through loop.verify_goal and the before-run compare

FULL = "python3 -m pytest tests/ -q -p no:cacheprovider"
AFFECTED = "python3 -m pytest -q -p no:cacheprovider {files}"


@pytest.fixture
def loop_env(repo, monkeypatch):
    """A feature-base project with NO git-local grant; the caller exports approvals with monkeypatch."""
    sdlc = repo / ".sdlc"
    (sdlc / "goals").mkdir(parents=True)
    (sdlc / "state").mkdir()
    (sdlc / "state" / "STATE.md").write_text("iteration: 0\nrun_iteration: 0\nlast_run: none\n")
    (sdlc / "config.json").write_text(json.dumps({"verify": {"command": FULL, "affected": {"command": AFFECTED}}}))
    plan = repo / "plan.md"
    plan.write_text("## Test map\n- AC-1: tests/test_a.py::test_x\n")
    git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.run(git + ["add", "-A"], check=True)
    subprocess.run(git + ["commit", "-qm", "i"], check=True)
    subprocess.run(git + ["update-ref", "refs/remotes/origin/feature/auth", "HEAD"], check=True)
    lp = _load("loop")
    monkeypatch.setattr(lp.work, "ensure_fresh", lambda *a, **k: None)
    monkeypatch.setattr(lp.work, "verification_plan", lambda *a, **k: plan)
    monkeypatch.setattr(lp.work, "_record", lambda *a, **k: {"base": "feature/auth", "remote": "origin"})
    monkeypatch.setattr(lp, "_verified_tree", lambda *a, **k: (str(repo), "abc", False))
    monkeypatch.setattr(lp, "_flake_verdict", lambda *a, **k: {"verdict": "ok", "runs": [], "ms": 0})
    monkeypatch.setattr(lp, "_resource_verify_on", lambda config: False)
    return lp, str(sdlc), repo


def _approve(monkeypatch, verify=True, affected=True):
    if verify:
        monkeypatch.setenv(VERIFY_VAR, sp.approval_value(IDENTITY, FULL))
    if affected:
        monkeypatch.setenv(VAR, sp.affected_approval_value(IDENTITY, AFFECTED))


def _evidence(lp, sdlc):
    return json.loads(lp.state.evidence_path(sdlc, "42").read_text())


def test_verify_under_the_environment_runs_affected_only_with_both_approvals(loop_env, monkeypatch, capsys):
    lp, sdlc, repo = loop_env
    _approve(monkeypatch)
    assert lp.verify_goal(sdlc, "42") == 0, capsys.readouterr().err
    ev = _evidence(lp, sdlc)
    assert ev["scope"] == "affected" and ev["affected"]["selected"] == ["tests/test_a.py"]


def test_verify_under_the_environment_without_the_second_approval_runs_everything(loop_env, monkeypatch, capsys):
    lp, sdlc, repo = loop_env
    _approve(monkeypatch, affected=False)
    assert lp.verify_goal(sdlc, "42") == 0
    assert _evidence(lp, sdlc)["scope"] == "full"
    assert "cannot cover the affected command" in capsys.readouterr().err


def test_the_affected_approval_alone_runs_nothing(loop_env, monkeypatch):
    lp, sdlc, repo = loop_env
    _approve(monkeypatch, verify=False)
    assert lp.verify_goal(sdlc, "42") != 0
    assert not lp.state.evidence_path(sdlc, "42").exists() or _evidence(lp, sdlc)["exit"] != 0


def test_a_tracked_file_naming_the_variable_in_the_project_refuses(loop_env, monkeypatch):
    lp, sdlc, repo = loop_env
    _approve(monkeypatch)
    (repo / ".envrc").write_text("export %s=x\n" % VAR)
    subprocess.run(["git", "-C", str(repo), "add", "-f", ".envrc"], check=True)
    assert lp._affected_approval(str(repo), sdlc)(AFFECTED)


def test_compare_reruns_an_affected_selection_under_both_approvals(loop_env, monkeypatch):
    lp, sdlc, repo = loop_env
    _approve(monkeypatch)
    got = lp.before_run_proving(sdlc, "42", str(repo), ["tests/test_a.py"])
    assert got["selection"] == ["tests/test_a.py"] and got["proc"].returncode == 0


@pytest.mark.parametrize("affected, files", [
    (False, ["tests/test_a.py"]),
    (True, ["plan.md"]),
])
def test_compare_refuses_what_verify_would_not_run(loop_env, monkeypatch, affected, files):
    lp, sdlc, repo = loop_env
    _approve(monkeypatch, affected=affected)
    with pytest.raises(ValueError, match="no longer applies"):
        lp.before_run_proving(sdlc, "42", str(repo), files)


# ---- security review: each clause below was a reproduced or read way to run less, or more, than was approved

def test_a_trailing_option_gets_an_end_of_options_marker():
    assert at.derive("pytest -q --cov") == "pytest -q --cov -- {files}"
    assert at.derive("pytest -q") == "pytest -q {files}"


@pytest.mark.parametrize("template", ["pytest --cov {files}", "pytest --ignore {files}", "pytest -k {files}", "pytest '--cov' {files}"])
def test_an_option_that_could_eat_a_file_is_refused(template):
    assert "take a test file" in at.environment_problem(template, ["tests/test_a.py"], lambda t: None, "pytest")


@pytest.mark.parametrize("command", ["pytest --cov --ignore=tests/slow", "pytest --cov -- tests/unit",
                                     "pytest -o addopts=--ignore=tests/slow"])
def test_an_exclusion_behind_an_optional_value_is_seen(command):
    assert at.environment_problem("pytest {files}", ["tests/slow/test_s.py"], lambda t: None, command)


@pytest.mark.parametrize("name", ["tests/build/test_x.py", "tests/.x/test_x.py", "tests/a.egg/test_x.py"])
def test_a_directory_pytest_skips_is_not_appendable(name):
    assert not at.appendable(name)


@pytest.mark.parametrize("name", ["pytest.toml", ".pytest.toml", ".pytest.ini"])
def test_every_pytest_config_file_is_shared(name):
    assert at._SHARED.search(name)


def test_changed_paths_names_both_sides_of_a_rename_and_keeps_odd_names(tmp_path):
    def run(argv, cwd):
        proc = subprocess.run(argv, cwd=cwd, capture_output=True, text=True)
        return proc.returncode, proc.stdout
    def git(*a):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=tmp_path, check=True,
                       capture_output=True)
    git("init", "-q")
    (tmp_path / "conftest.py").write_text("x = 1\n" * 20)
    git("add", "-A")
    git("commit", "-qm", "a")
    git("mv", "conftest.py", "helper.py")
    (tmp_path / "\u00e9.py").write_text("")
    assert at.changed_paths(str(tmp_path), "HEAD", run) == ["conftest.py", "helper.py", "\u00e9.py"]


def test_a_tracked_file_in_the_state_dirs_own_repository_voids_the_affected_approval(loop_env, monkeypatch, tmp_path_factory):
    lp, _sdlc, repo = loop_env
    _approve(monkeypatch)
    other = tmp_path_factory.mktemp("state-repo")
    subprocess.run(["git", "init", "-q", str(other)], check=True)
    (other / ".sdlc").mkdir()
    assert lp._affected_approval(str(repo), other / ".sdlc")(AFFECTED) is None
    (other / ".envrc").write_text("export %s=x\n" % VAR)
    subprocess.run(["git", "-C", str(other), "add", "-f", ".envrc"], check=True)
    assert "repository-sourced" in lp._affected_approval(str(repo), other / ".sdlc")(AFFECTED)


def test_a_location_variable_voids_the_affected_approval(repo):
    assert "location-variable" in refusal(repo, value=_value(), GIT_DIR=str(repo / ".git"))


def test_a_git_local_false_vetoes_the_affected_approval(repo):
    subprocess.run(["git", "-C", str(repo), "config", "--local", "sigma.allowRepositoryShellCommands", "false"],
                   check=True)
    assert "vetoed" in refusal(repo, value=_value())


@pytest.mark.parametrize("command", ["make test", "python -m pytest -q tests/unit | tee log"])
def test_doctor_never_says_yes_when_the_command_shape_forces_a_full_run(loop_env, monkeypatch, command):
    _lp, sdlc, _repo = loop_env
    doctor = _load_doctor()
    _approve(monkeypatch, verify=False)
    monkeypatch.setenv(VERIFY_VAR, sp.approval_value(IDENTITY, command))
    config = {"verify": {"command": command, "affected": {"command": AFFECTED}}}
    assert doctor._affected_row(sdlc, config)["fix"].startswith("no:")
    good = {"verify": {"command": FULL, "affected": {"command": AFFECTED}}}
    monkeypatch.setenv(VERIFY_VAR, sp.approval_value(IDENTITY, FULL))
    assert doctor._affected_row(sdlc, good)["fix"].startswith("yes")


def test_verify_approval_refuses_a_trailing_affected_flag(loop_env, capsys):
    assert _load_doctor().main(["doctor.py", "verify-approval", str(loop_env[1]), "--affected"]) == 2
    assert not capsys.readouterr().out


def _load_doctor():
    path = SCRIPTS.parents[1] / "sigma-doctor" / "scripts" / "doctor.py"
    spec = importlib.util.spec_from_file_location("doctor_t2535", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_a_template_that_is_not_shell_words_is_refused():
    assert "does not parse" in at.environment_problem('pytest "--cov {files}', [], lambda t: None, "pytest")
