"""#2482: each refusal through the documented command. Real CLIs, real git (bare `origin`, a clone), a local goals
backlog and a fixture PDR; only `gh` is a stub."""
import hashlib
import importlib.util
import json
import os
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "sigma-loop" / "scripts"
PDR = "docs/product/decisions"
REC = "2026-01-03-templates-in-studio"
RECPATH = "%s/%s.md" % (PDR, REC)
QUOTE = "Delivery environments only send templates."
GOAL = "0001-x.md"


def _text(status="accepted", applies_to="everything", body=QUOTE + "\n"):
    return ("---\nstatus: %s\nstatement: Templates are authored in the studio.\nmust_not: author in delivery\n"
            "applies_to: %s\n---\n\n# D\n\n%s") % (status, applies_to, body)


def _answer(verdict="complies", reason="it only sends", rid=REC):
    return "## Governing decisions\n- %s: %s -- %s\n" % (rid, verdict, reason)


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
    _git(repo, "commit", "-qm", message, "--allow-empty")


class World:
    def __init__(self, tmp_path, records=None, config=None, default="main"):
        self.tmp = tmp_path
        origin, self.repo = tmp_path / "origin.git", tmp_path / "repo"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
        subprocess.run(["git", "clone", "-q", str(origin), str(self.repo)], check=True, capture_output=True)
        for key, value in (("user.email", "t@example.invalid"), ("user.name", "t"), ("commit.gpgsign", "false")):
            _git(self.repo, "config", key, value)
        files = {RECPATH: _text()} if records is None else records
        _commit(self.repo, dict({"f.txt": "x\n", ".gitignore": ".sdlc/\n"}, **files))
        _git(self.repo, "push", "-q", "origin", "HEAD:main")
        _git(self.repo, "fetch", "-q", "origin")
        self.sdlc = self.repo / ".sdlc"
        (self.sdlc / "goals").mkdir(parents=True)
        (self.sdlc / "goals" / GOAL).write_text("---\nstatus: todo\ntitle: x\n---\n# x\n\nSend templates.\n")
        (self.sdlc / "config.json").write_text(json.dumps(config or {}))
        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        gh = bin_dir / "gh"
        gh.write_text('#!/bin/sh\ncase "$*" in "api repos/{owner}/{repo} --jq .default_branch") printf "%%s" "%s";; '
                      '*) exit 1;; esac\n' % default)
        gh.chmod(0o755)
        self.env = dict(os.environ, PATH="%s%s%s" % (bin_dir, os.pathsep, os.environ["PATH"]),
                        PYTHONDONTWRITEBYTECODE="1")
        for key in ("CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID"):
            self.env.pop(key, None)

    def run(self, script, *args):
        proc = subprocess.run([sys.executable, str(SCRIPTS / script), *args], cwd=str(self.repo), env=self.env,
                              capture_output=True, text=True, timeout=120)
        return proc.returncode, proc.stdout, proc.stderr

    def phase(self, verb, phase, *extra):
        return self.run("phase_report.py", verb, ".sdlc", GOAL, phase, *extra)

    def write(self, sub, text, name=GOAL):
        path = self.sdlc / sub / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(text)
        return path

    def status(self):
        return (self.sdlc / "goals" / GOAL).read_text()


def _research(world, text):
    world.write("research", "# Research\n\n" + text)


def test_conflict_parks_at_research_with_the_sentence_quoted(tmp_path):
    world = World(tmp_path)
    rc, out, err = world.phase("start", "research", "--model", "x")
    assert rc == 0 and "Required answers" in out and REC in out, (rc, out, err)
    _research(world, _answer("conflicts", '"%s" the goal authors in delivery' % QUOTE))
    rc, out, err = world.phase("end", "research")
    assert rc == 2 and QUOTE in err, (rc, out, err)
    assert "status: parked" in world.status()
    parked = "".join(p.read_text(errors="replace") for p in world.sdlc.rglob("*") if p.is_file())
    assert '%s: \\"%s\\"' % (REC, QUOTE) in parked or '%s: "%s"' % (REC, QUOTE) in parked
    rc, out, err = world.phase("start", "plan", "--model", "x")
    assert rc == 2 and "conflicts" in err and REC in err, (rc, out, err)


def test_research_end_with_every_record_answered_is_clean(tmp_path):
    world = World(tmp_path)
    world.phase("start", "research", "--model", "x")
    _research(world, _answer())
    rc, out, err = world.phase("end", "research")
    assert rc == 0 and "status: todo" in world.status(), (rc, out, err)
    assert world.phase("start", "plan", "--model", "x")[0] == 0


def test_a_failed_park_and_a_wrong_quote_still_refuse(tmp_path):
    world = World(tmp_path)
    world.phase("start", "research", "--model", "x")
    _research(world, _answer("conflicts", '"No such sentence." it conflicts'))
    (world.sdlc / "goals" / GOAL).unlink()                      # the park cannot succeed
    rc, out, err = world.phase("end", "research")
    assert rc == 2 and "the park failed" in err and "the goal is parked" not in err and "quote" in err, (rc, out, err)


def test_start_plan_and_implement_refuse_missing_or_conflicting_answers(tmp_path):
    world = World(tmp_path)
    _research(world, "nothing\n")
    rc, out, err = world.phase("start", "plan", "--model", "x")
    assert rc == 2 and REC in err and "no answer" in err, (rc, out, err)
    _research(world, _answer())
    assert world.phase("start", "plan", "--model", "x")[0] == 0
    _research(world, "nothing\n")
    rc, out, err = world.phase("start", "implement", "--model", "x")
    assert rc == 2 and REC in err, (rc, out, err)
    _research(world, _answer("conflicts", '"%s" it authors' % QUOTE))
    rc, out, err = world.phase("start", "implement", "--model", "x")
    assert rc == 2 and "conflicts" in err, (rc, out, err)
    _research(world, "nothing\n")
    world.write("plans", _answer())                              # the plan answers it
    assert world.phase("start", "implement", "--model", "x")[0] == 0
    # the gates.phase_record switch does not switch this check off
    (world.sdlc / "config.json").write_text(json.dumps({"gates": {"phase_record": {"enabled": False}}}))
    (world.sdlc / "plans" / GOAL).unlink()
    assert world.phase("start", "implement", "--model", "x")[0] == 2


def test_an_unreadable_record_set_refuses_a_start_with_text(tmp_path):
    world = World(tmp_path)
    _research(world, _answer())
    (world.sdlc / "config.json").write_text(json.dumps({"product": {"decisions_dir": "../x"}}))
    rc, out, err = world.phase("start", "plan", "--model", "x")
    assert rc == 2 and "could not read decisions" in err, (rc, out, err)
    rc, out, err = world.phase("start", "research", "--model", "x")
    assert rc == 0 and "could not read decisions" in out, (rc, out, err)


@pytest.mark.parametrize("dossier, why", [
    ("```\n" + _answer() + "```\n", "no answer"),
    (_answer(rid=REC + "-v2"), "no answer"),
    ("## Governing decisions\n- %s: complies\n" % REC, "no reason"),
    (_answer("maybe", "x"), "unknown verdict"),
    (_answer("conflicts", '"No such sentence." reason'), "quote"),
    ('## Governing decisions\n- %s: conflicts -- "Delivery environments\n  only send templates." x\n' % REC, "quote"),
    (_answer("conflicts", '"%s"' % QUOTE), "no reason"),
    (_answer() + "\n## Other\ntext\n\n" + _answer("conflicts", '"%s" again' % QUOTE), "conflicts"),
    (_answer("conflicts", '"%s" reason' % QUOTE) + _answer(), "conflicts"),
    (_answer("conflict", "no quote"), "conflicts"),
])
def test_hostile_answer_sections_do_not_count(tmp_path, dossier, why):
    world = World(tmp_path)
    _research(world, dossier)
    rc, out, err = world.phase("start", "plan", "--model", "x")
    assert rc == 2 and why in err, (rc, out, err)


def test_proposed_or_branch_edited_record_does_not_bind(tmp_path):
    world = World(tmp_path, records={RECPATH: _text("proposed")})
    _research(world, "nothing\n")
    assert world.phase("start", "plan", "--model", "x")[0] == 0
    _git(world.repo, "checkout", "-qb", "sdlc/0001-x")
    _commit(world.repo, {RECPATH: _text()})                      # accepted on the goal branch only
    assert world.phase("start", "plan", "--model", "x")[0] == 0
    (world.repo / RECPATH).write_text(_text(body="other\n"))     # and edited in the working tree
    assert world.phase("start", "plan", "--model", "x")[0] == 0
    rc, out, err = world.phase("start", "research", "--model", "x")
    assert rc == 0 and "Required answers" not in out, (out, err)


def test_research_end_with_no_records_says_so_and_passes(tmp_path):
    world = World(tmp_path, records={})
    world.phase("start", "research", "--model", "x")
    _research(world, "nothing\n")
    rc, out, err = world.phase("end", "research")
    assert rc == 0 and "no decision records exist" in err and "status: todo" in world.status(), (rc, out, err)


def test_a_crash_in_the_start_check_is_a_refusal_text_not_an_exception(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("phase_gate_2482", SCRIPTS / "phase_gate.py")
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    real = gate._load

    def load(name):
        if name == "decisions":
            raise RuntimeError("boom")
        return real(name)
    monkeypatch.setattr(gate, "_load", load)
    out = gate.start_refusal(str(tmp_path), GOAL, "plan")
    assert out and "could not read decisions" in out and "boom" in out, out


def test_the_check_verb_judges_the_answers(tmp_path):
    world = World(tmp_path)
    rc, out, err = world.run("decisions.py", "check", GOAL, "--stage", "research")
    assert rc == 1 and REC in out, (rc, out, err)
    _research(world, _answer())
    assert world.run("decisions.py", "check", GOAL, "--stage", "research")[0] == 0
    rc, out, err = world.run("decisions.py", "check", GOAL, "--stage", "plan")
    assert rc == 1 and "plan" in out, (rc, out, err)
    assert world.run("decisions.py", "check", GOAL)[0] == 0                  # dossier or plan
    (world.sdlc / "config.json").write_text(json.dumps({"product": {"decisions_dir": "../x"}}))
    rc, out, err = world.run("decisions.py", "check", GOAL)
    assert rc == 2 and "could not read decisions" in out, (rc, out, err)


REC2 = "2026-01-04-no-per-customer"
PLAN = "# Plan\n\n## Tests\n- none: a fixture plan\n\n"


def _two(**kw):
    return {RECPATH: _text(), "%s/%s.md" % (PDR, REC2): _text(), **kw}


def _answers(*ids):
    return "## Governing decisions\n" + "".join("- %s: complies -- it only sends\n" % i for i in ids)


def _plan(world, *ids, extra=""):
    path = world.write("plans", PLAN + _answers(*ids) + extra)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _record(world, sha, *extra, verdict="SOUND"):
    args = ["work.py", "record-plan-review", ".sdlc", GOAL]
    if verdict:
        args += ["--verdict", verdict]
    return world.run(*args, "--plan-sha256", sha, "--agent-id", "reviewer-1", *extra)


def _review_file(world, *ids):
    path = world.tmp / "review.md"
    path.write_text(_answers(*ids))
    return "--review-output", str(path)


def _logged(world):
    """With the action log on: a refused verdict must leave no row (the refusal comes before `record_verdict`)."""
    rows = "".join(p.read_text(errors="replace") for p in world.sdlc.rglob("*.jsonl"))
    return '"verdict"' in rows


def _nothing_recorded(world):
    assert not _logged(world) and not (world.sdlc / "state" / "gates" / "0001-x.json").exists()


def _log_on(world):
    (world.sdlc / "config.json").write_text(json.dumps({"action_log": {"enabled": True}}))


def test_plan_omitting_an_id_is_refused_by_check_plan_and_record(tmp_path):
    world = World(tmp_path, records=_two())
    _log_on(world)
    sha = _plan(world, REC)
    rc, out, err = world.run("reuse.py", "check-plan", ".sdlc", GOAL)
    assert rc == 2 and REC2 in err and "no answer" in err, (rc, out, err)
    rc, out, err = _record(world, sha, *_review_file(world, REC, REC2))
    assert rc == 2 and REC2 in err and "plan" in err, (rc, out, err)
    _nothing_recorded(world)
    sha = _plan(world, REC, REC2)
    assert world.run("reuse.py", "check-plan", ".sdlc", GOAL)[0] == 0
    rc, out, err = _record(world, sha, *_review_file(world, REC, REC2))
    assert rc == 0 and _logged(world), (rc, out, err)


def test_approval_needs_the_reviewers_own_answers(tmp_path):
    world = World(tmp_path, records=_two())
    _log_on(world)
    sha = _plan(world, REC, REC2)
    rc, out, err = _record(world, sha)
    assert rc == 2 and "the reviewer" in err and "--review-output" in err, (rc, out, err)
    rc, out, err = _record(world, sha, *_review_file(world, REC))
    assert rc == 2 and REC2 in err and "the reviewer" in err, (rc, out, err)
    conflicting = world.tmp / "conflict.md"
    conflicting.write_text(_answers(REC, REC2) + '- %s: conflicts -- "%s" it authors\n' % (REC, QUOTE))
    rc, out, err = _record(world, sha, "--review-output", str(conflicting))
    assert rc == 2 and "conflicts" in err, (rc, out, err)
    _research(world, _answer("conflicts", '"%s" the goal authors' % QUOTE))
    rc, out, err = _record(world, sha, *_review_file(world, REC, REC2))
    assert rc == 2 and "conflicts" in err, (rc, out, err)
    _nothing_recorded(world)
    rc, out, err = _record(world, sha, verdict="FIX-FIRST")
    assert rc == 0, (rc, out, err)


def test_unreadable_records_refuse_plan_approval(tmp_path):
    world = World(tmp_path, records=_two())
    _log_on(world)
    sha = _plan(world, REC, REC2)
    _git(world.repo, "remote", "set-head", "origin", "main")
    broken = world.repo / ".git" / "refs" / "remotes" / "origin" / "broken"
    broken.write_text("1" * 40 + "\n")
    rc, out, err = _record(world, sha, *_review_file(world, REC, REC2))
    assert rc == 2 and "could not read decisions" in err, (rc, out, err)
    _nothing_recorded(world)
    broken.unlink()
    _commit(world.repo, {RECPATH: _text() + "x" * (1024 * 1024)})
    _git(world.repo, "push", "-q", "origin", "HEAD:main")
    _git(world.repo, "fetch", "-q", "origin")
    rc, out, err = _record(world, sha, *_review_file(world, REC, REC2))
    assert rc == 2 and "could not read decisions" in err and "read cap" in err, (rc, out, err)
    _nothing_recorded(world)


def test_a_repository_with_no_records_passes_every_gate_and_says_so(tmp_path):
    world = World(tmp_path, records={})
    sha = _plan(world)
    rc, out, err = world.phase("start", "plan", "--model", "x")
    assert rc == 0 and "decision" not in out + err, (rc, out, err)
    assert world.phase("start", "implement", "--model", "x")[0] in (0, 2)
    assert world.run("reuse.py", "check-plan", ".sdlc", GOAL)[0] == 0
    rc, out, err = _record(world, sha)
    assert rc == 0 and "no decision records exist" in err, (rc, out, err)
    rc, out, err = world.run("decisions.py", "brief", GOAL)
    assert rc == 0 and "no decision records exist" in out, (rc, out, err)


def test_the_review_output_flag_is_refused_on_a_command_route(tmp_path):
    world = World(tmp_path, records=_two())
    reply = world.tmp / "reply.txt"
    reply.write_text(_answers(REC, REC2) + "\nVERDICT: approve\n")
    (world.sdlc / "config.json").write_text(json.dumps({"review": {"host": "command", "command": "cat %s" % reply}}))
    sha = _plan(world, REC, REC2)
    _git(world.repo, "config", "sigma.allowRepositoryShellCommands", "true")
    brief = world.run("review_context.py", "brief", ".sdlc", GOAL, "--for", "plan-review")[1]
    (world.repo / "brief.md").write_text(brief)
    scratch = world.tmp / "scratch"
    scratch.mkdir()
    rc, out, err = world.run("reviewer.py", "run", ".sdlc", "brief.md", "--scratch", str(scratch), "--goal", GOAL,
                             "--phase", "plan_review")
    assert rc == 0, (rc, out, err)
    rc, out, err = _record(world, sha, *_review_file(world, REC, REC2), verdict=None)
    assert rc == 2 and "--review-output is refused" in err, (rc, out, err)
    rc, out, err = _record(world, sha, verdict=None)
    assert rc == 0, (rc, out, err)
    reply.write_text("VERDICT: approve\n")                        # the reviewer answered nothing
    assert world.run("reviewer.py", "run", ".sdlc", "brief.md", "--scratch", str(scratch), "--goal", GOAL,
                     "--phase", "plan_review")[0] == 0
    rc, out, err = _record(world, sha, verdict=None)
    assert rc == 2 and "the reviewer" in err, (rc, out, err)


ADR_REC = "docs/architecture/decisions/2026-01-02-use-kafka.md"
BRANCH = "sdlc/0001-x"


def _work_mod():
    spec = importlib.util.spec_from_file_location("work_2482", SCRIPTS / "work.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class PrWorld(World):
    """A goal worktree on `sdlc/0001-x` with its work record; `work.py pr` runs as the documented command."""

    def __init__(self, tmp_path, records=None, config=None, change="change.txt", base="main", gate=False):
        cfg = {"work": {"enabled": True}, "verify": {"enforce": False}}
        if gate:
            cfg["gates"] = {"plan_review": {"enabled": True}}
        cfg.update(config or {})
        super().__init__(tmp_path, records={} if records is None else records, config=cfg)
        self.base = base
        self.gh(default="main")
        _git(self.repo, "fetch", "-q", "origin")
        self.wt = self.sdlc / "work" / "0001-x"
        _git(self.repo, "worktree", "add", "-q", "-b", BRANCH, str(self.wt), "origin/" + base)
        _work_mod()._save(str(self.sdlc), GOAL, {"worktree": str(self.wt), "branch": BRANCH, "base": base,
                                                 "remote": "origin", "pr": "9"})
        _commit(self.wt, {change: "c\n"}, "goal")

    def gh(self, default):
        slug = "%s/origin" % self.tmp.name
        gh = self.tmp / "bin" / "gh"
        gh.write_text('#!/bin/sh\ncase "$*" in\n'
                      '"api repos/{owner}/{repo} --jq .default_branch") printf "%%s" "%s";;\n'
                      '"api repos/{owner}/{repo} --jq .full_name") printf "%%s" "%s";;\n'
                      '*"pulls?head="*) printf 9;;\n*) exit 1;;\nesac\n' % (default, slug))
        gh.chmod(0o755)

    def accept_upstream(self, files):
        """Accept on origin's main from another clone, so this checkout's ref stays stale."""
        other = self.tmp / "other"
        if not other.is_dir():
            subprocess.run(["git", "clone", "-q", str(self.tmp / "origin.git"), str(other)], check=True,
                           capture_output=True)
            for key, value in (("user.email", "t@example.invalid"), ("user.name", "t"), ("commit.gpgsign", "false")):
                _git(other, "config", key, value)
        _git(other, "pull", "-q", "origin", "main")
        _commit(other, files, "accept")
        _git(other, "push", "-q", "origin", "HEAD:main")

    def pr(self):
        return self.run("work.py", "pr", ".sdlc", GOAL)

    def pushed(self):
        return BRANCH in _git(self.repo, "ls-remote", "origin")


def _assert_refused(world, rc, out, err, *words):
    text = out + err
    assert "REFUSED" in text and all(word in text for word in words), (rc, out, err)
    assert not world.pushed(), "the branch was pushed"


def _assert_passed(world, rc, out, err):
    assert "REFUSED" not in out + err and world.pushed(), (rc, out, err)


def test_pr_refuses_a_newly_applicable_unanswered_record(tmp_path):
    world = PrWorld(tmp_path)
    _research(world, "nothing\n")
    world.accept_upstream({RECPATH: _text()})                      # after research
    _assert_refused(world, *world.pr(), REC, "no answer")
    _research(world, _answer("conflicts", '"%s" it authors' % QUOTE))
    _assert_refused(world, *world.pr(), "conflicts")
    _research(world, _answer())
    _assert_passed(world, *world.pr())


def test_pr_accepts_an_answer_in_the_plan_alone(tmp_path):
    world = PrWorld(tmp_path)
    world.accept_upstream({RECPATH: _text()})
    world.write("plans", _answer())
    _assert_passed(world, *world.pr())


def test_pr_judges_the_files_in_the_diff(tmp_path):
    world = PrWorld(tmp_path, records={RECPATH: _text(applies_to="path:src/*")}, change="src/a.py")
    _research(world, "nothing named\n")
    _assert_refused(world, *world.pr(), REC)
    _research(world, _answer("not relevant", "a fixture"))
    _assert_passed(world, *world.pr())


def test_pr_reads_the_fetched_default_branch_or_refuses(tmp_path):
    world = PrWorld(tmp_path, records={RECPATH: _text()})
    _research(world, _answer())
    world.gh(default="")                                          # gh cannot name it: `pr` takes no local HEAD
    _git(world.repo, "remote", "set-head", "origin", "main")
    _assert_refused(world, *world.pr(), "could not read decisions", "set-head")
    world.gh(default="trunk")
    _assert_refused(world, *world.pr(), "trunk")
    world.gh(default="main")
    origin = world.tmp / "origin.git"
    origin.rename(world.tmp / "gone.git")                         # the fetch fails
    rc, out, err = world.pr()
    assert "REFUSED" in out + err and "fetch" in out + err, (rc, out, err)
    (world.tmp / "gone.git").rename(origin)
    _assert_passed(world, *world.pr())


def test_pr_in_a_single_branch_clone_reads_the_default_it_fetches(tmp_path):
    world = PrWorld(tmp_path, records={RECPATH: _text()})
    origin = world.tmp / "origin.git"
    _git(world.repo, "push", "-q", "origin", "HEAD:refs/heads/dev")
    narrow = world.tmp / "narrow"
    subprocess.run(["git", "clone", "-q", "--single-branch", "--branch", "dev", str(origin), str(narrow)],
                   check=True, capture_output=True)
    for key, value in (("user.email", "t@example.invalid"), ("user.name", "t"), ("commit.gpgsign", "false")):
        _git(narrow, "config", key, value)
    sdlc = narrow / ".sdlc"
    (sdlc / "goals").mkdir(parents=True)
    (sdlc / "goals" / GOAL).write_text("# x\n")
    (sdlc / "config.json").write_text(json.dumps({"work": {"enabled": True}, "verify": {"enforce": False}}))
    wt = sdlc / "work" / "0001-x"
    _git(narrow, "worktree", "add", "-q", "-b", BRANCH, str(wt), "origin/dev")
    _work_mod()._save(str(sdlc), GOAL, {"worktree": str(wt), "branch": BRANCH, "base": "dev", "remote": "origin",
                                        "pr": "9"})
    _commit(wt, {"c.txt": "c\n"}, "goal")
    assert "origin/main" not in _git(narrow, "branch", "-r")
    world.repo, world.sdlc = narrow, sdlc
    rc, out, err = world.pr()
    assert "REFUSED" in out + err and REC in out + err and BRANCH not in _git(narrow, "ls-remote", "origin"), (out, err)


@pytest.mark.parametrize("config", [None, {"architecture": {"system_root": "https://example.com/arch"}}])
def test_pr_refuses_a_branch_that_accepts_or_edits_a_pdr(tmp_path, config):
    world = PrWorld(tmp_path, records={RECPATH: _text()}, config=config)
    _research(world, _answer())
    _commit(world.wt, {"%s/%s.md" % (PDR, REC2): _text()}, "accept a pdr")
    _assert_refused(world, *world.pr(), "accepts a record", REC2)
    _git(world.wt, "reset", "-q", "--hard", "HEAD^")
    _commit(world.wt, {RECPATH: _text(body="changed\n")}, "edit a pdr")
    _assert_refused(world, *world.pr(), "changes a record", REC)


def test_pr_requires_the_recorded_reviewer_answers_when_plan_review_is_on(tmp_path):
    world = PrWorld(tmp_path, records={RECPATH: _text()}, gate=True)
    _research(world, _answer())
    sha = _plan(world, REC)
    rc, out, err = _record(world, sha, *_review_file(world, REC))
    assert rc == 0, (rc, out, err)
    world.accept_upstream({"%s/%s.md" % (PDR, REC2): _text()})     # accepted after the review
    _research(world, _answers(REC, REC2))
    _assert_refused(world, *world.pr(), "fresh plan-review", REC2)
    changed = _plan(world, REC, extra="\nchanged\n")            # other bytes: the plan itself must answer
    rc, out, err = _record(world, changed, *_review_file(world, REC, REC2))
    assert rc == 2 and REC2 in err and "the plan" in err, (rc, out, err)
    assert _plan(world, REC) == sha
    # the plan need not change: a fresh review of the same bytes, with the dossier's answer, covers the new record
    assert world.run("reuse.py", "check-plan", ".sdlc", GOAL)[0] == 0
    rc, out, err = _record(world, sha, *_review_file(world, REC, REC2))
    assert rc == 0, (rc, out, err)
    _assert_passed(world, *world.pr())


def test_a_record_reached_only_by_the_diff_needs_no_reviewer_answer(tmp_path):
    other = "%s/%s.md" % (PDR, REC2)
    world = PrWorld(tmp_path, records={RECPATH: _text(applies_to="path:src/*"), other: _text()}, change="src/a.py",
                    gate=True)
    _research(world, _answers(REC, REC2))
    sha = _plan(world, REC2)
    rc, out, err = _record(world, sha, *_review_file(world, REC2))
    assert rc == 0, (rc, out, err)
    _assert_passed(world, *world.pr())


def test_pr_with_the_gate_off_takes_the_makers_answer(tmp_path):
    world = PrWorld(tmp_path, records={RECPATH: _text()})
    _research(world, _answer())
    record = world.sdlc / "state" / "gates" / "0001-x.json"
    record.parent.mkdir(parents=True)
    record.write_text(json.dumps({"decisions_answered": []}))
    _assert_passed(world, *world.pr())


def test_pr_without_git_or_a_remote_fetches_nothing(tmp_path):
    work = _work_mod()
    plain = tmp_path / "plain"
    plain.mkdir()
    rec = {"worktree": str(plain), "remote": "origin", "base": "main"}

    def run(cwd, argv):
        raise AssertionError("called %s" % argv)
    assert work._decision_answer_refusal(str(plain / ".sdlc"), {}, rec, GOAL, run) is None
    subprocess.run(["git", "init", "-q", str(plain)], check=True)
    assert work._decision_answer_refusal(str(plain / ".sdlc"), {}, rec, GOAL, run) is None


def _brief(world, phase):
    rc, out, err = world.run("review_context.py", "brief", ".sdlc", GOAL, "--for", phase)
    assert rc == 0, (rc, out, err)
    return out


def test_reviewer_brief_carries_decisions_only_when_records_apply(tmp_path):
    world = World(tmp_path)
    for phase in ("plan-review", "code-review", "pr-review"):
        out = _brief(world, phase)
        assert QUOTE in out and "State `## Governing decisions` first, answering every id, then findings" in out, out
        assert "State findings first" not in out, out
    assert QUOTE not in _brief(world, "retro")
    (world.sdlc / "config.json").write_text(json.dumps({"product": {"decisions_dir": "../x"}}))
    out = _brief(world, "plan-review")
    assert "could not read decisions" in out, out


@pytest.mark.parametrize("records", [{}, {RECPATH: _text(applies_to="kafka")}], ids=["none", "none-apply"])
def test_reviewer_brief_is_unchanged_when_no_record_applies(tmp_path, records):
    world = World(tmp_path, records=records)
    out = _brief(world, "plan-review")
    assert "State findings first, then end with exactly one" in out and "Governing decisions" not in out, out
    assert "ecision" not in out, out


def test_pr_judges_the_old_path_of_a_renamed_file(tmp_path):
    world = PrWorld(tmp_path, records={RECPATH: _text(applies_to="path:src/pay/*"),
                                       "src/pay/charge.py": "def charge():\n    return 1\n"})
    _research(world, "nothing named\n")
    (world.wt / "lib").mkdir()
    _git(world.wt, "mv", "src/pay/charge.py", "lib/charge.py")
    _git(world.wt, "commit", "-qm", "move")
    _assert_refused(world, *world.pr(), REC, "no answer")


def test_the_reviewers_text_does_not_decide_what_applies(tmp_path):
    world = World(tmp_path, records={RECPATH: _text(applies_to="kafka")})
    _log_on(world)
    sha = _plan(world)
    review = world.tmp / "review.md"
    review.write_text("The plan does not touch kafka.\n")
    rc, out, err = _record(world, sha, "--review-output", str(review))
    assert rc == 0, (rc, out, err)
