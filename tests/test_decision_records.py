"""#2482: the decision record set (ADR and PDR), which records apply to a goal, the brief and the PDR lint. Real git: a
bare `origin` and a clone (helpers as `tests/test_decisions.py`). The CLI cases run the script as a subprocess with a
`gh` stub on PATH that only answers the default-branch read."""
import importlib.util
import json
import os
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills" / "sigma-loop" / "scripts" / "decisions.py"
ADR = "docs/architecture/decisions"
PDR = "docs/product/decisions"
KAFKA, STUDIO, DRAFT = "2026-01-02-use-kafka", "2026-01-03-templates-in-studio", "2026-01-04-draft"
GOAL = "0001-x.md"


def _decisions():
    spec = importlib.util.spec_from_file_location("decisions_2482", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _text(status="accepted", applies_to="kafka", statement="We decided.", must_not="none", body="# D\n"):
    head = "---\nstatus: %s\nstatement: %s\napplies_to: %s\n" % (status, statement, applies_to)
    if must_not is not None:
        head += "must_not: %s\n" % must_not
    return head + "---\n\n" + body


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


def _world(tmp_path, files=None, goal="# x\n\nPublish to kafka.\n"):
    origin, repo = tmp_path / "origin.git", tmp_path / "repo"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    subprocess.run(["git", "clone", "-q", str(origin), str(repo)], check=True, capture_output=True)
    for key, value in (("user.email", "t@example.invalid"), ("user.name", "t"), ("commit.gpgsign", "false")):
        _git(repo, "config", key, value)
    _commit(repo, dict({"f.txt": "x\n", ".gitignore": ".sdlc/\n"}, **(files or {})))
    _git(repo, "push", "-q", "origin", "HEAD:main")
    _git(repo, "fetch", "-q", "origin")
    _git(repo, "remote", "set-head", "origin", "--auto")
    goals = repo / ".sdlc" / "goals"
    goals.mkdir(parents=True)
    (goals / GOAL).write_text(goal)
    return repo


def _config(repo, data):
    (repo / ".sdlc" / "config.json").write_text(json.dumps(data))


def _accepted(d, repo, ask="main", **kw):
    return d.accepted(str(repo / ".sdlc"), str(repo), "origin", lambda: ask, **kw)


def _ids(found):
    return [r["id"] for r in found]


def _cli(tmp_path, repo, *args, default="main", env_extra=None):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    gh = bin_dir / "gh"
    gh.write_text('#!/bin/sh\ncase "$*" in "api repos/{owner}/{repo} --jq .default_branch") printf "%%s" "%s";; '
                  '*) exit 1;; esac\n' % default)
    gh.chmod(0o755)
    env = dict(os.environ, PATH="%s%s%s" % (bin_dir, os.pathsep, os.environ["PATH"]), PYTHONDONTWRITEBYTECODE="1",
               **(env_extra or {}))
    proc = subprocess.run([sys.executable, str(SCRIPT), *args], cwd=str(repo), env=env, capture_output=True,
                          text=True, timeout=60)
    return proc.returncode, proc.stdout, proc.stderr


def test_only_accepted_default_branch_records_of_both_kinds_are_listed(tmp_path):
    d = _decisions()
    repo = _world(tmp_path, {"%s/%s.md" % (ADR, KAFKA): _text(), "%s/%s.md" % (PDR, STUDIO): _text(),
                             "%s/%s.md" % (PDR, DRAFT): _text("proposed")})
    found, _ = _accepted(d, repo)
    assert [(r["kind"], r["id"]) for r in found] == [("ADR", KAFKA), ("PDR", STUDIO)]
    assert found[1]["text"].startswith("---\nstatus: accepted")
    # a record accepted only in the working tree or on a branch does not bind
    _git(repo, "checkout", "-qb", "sdlc/1")
    _commit(repo, {"%s/2026-02-01-branch.md" % PDR: _text()})
    (repo / PDR / (DRAFT + ".md")).write_text(_text())
    assert _ids(_accepted(d, repo)[0]) == [KAFKA, STUDIO]


def test_each_applies_to_form_and_its_unreadable_fallback(tmp_path):
    d = _decisions()

    def rec(items):
        return {"id": "r", "applies_to": items}

    def yes(items, unit=None, text="", paths=()):
        return bool(d.applicable([rec(items)], unit, text, paths))

    assert yes([]) and yes(["everything"]) and yes(["weird:x"]) and yes(["feature:"])
    assert yes(["feature:billing"], unit="Billing") and not yes(["feature:billing"], unit="search")
    assert not yes(["feature:billing"], unit=None) and yes(["feature:billing"], unit=d.UNREADABLE)
    assert yes(["path:src/billing/*"], paths=["src/billing/total.py"])
    assert yes(["path:src/billing/*"], text="We change `src/billing/total.py:12`.")
    assert not yes(["path:src/billing/*"], text="We change src/search/a.py.", paths=["docs/a.md"])
    assert yes(["kafka"], text="Publish to Kafka.") and not yes(["kafka"], text="kafkaesque kafka-lite")
    assert yes(["contract:OrderPaid"], text="emits orderpaid now") and not yes(["contract:OrderPaid"], text="order")
    assert yes(["kafka"], text=d.UNREADABLE) and yes(["contract:x"], text=d.UNREADABLE)
    assert yes(["path:src/x"], text=d.UNREADABLE)
    assert not yes(["kafka"], text="## Governing decisions\n- r: not relevant -- kafka\n\n## Next\n")
    assert yes(["kafka"], text="```\n## Governing decisions\n```\nkafka")
    assert yes(["nope", "kafka"], text="kafka") and not yes(["nope", "zzz"], text="kafka")


def test_a_local_goals_feature_line_selects_feature_records(tmp_path):
    repo = _world(tmp_path, {"%s/%s.md" % (PDR, STUDIO): _text(applies_to="feature:billing")},
                  goal="# x\n\nFeature: billing\n")
    rc, out, err = _cli(tmp_path, repo, "brief", GOAL)
    assert rc == 0 and STUDIO in out and "## Required answers" in out, (rc, out, err)
    (repo / ".sdlc" / "goals" / GOAL).write_text("# x\n\nFeature: search\n")
    rc, out, err = _cli(tmp_path, repo, "brief", GOAL)
    assert rc == 0 and "No record applies" in out and STUDIO in out.split("## Other")[1], out


def test_brief_prints_applicable_in_full_and_titles_of_the_rest(tmp_path):
    repo = _world(tmp_path, {"%s/%s.md" % (ADR, KAFKA): _text(statement="Use kafka.", body="# Kafka\nBODY-K\n"),
                             "%s/%s.md" % (PDR, STUDIO): _text(applies_to="redis", statement="Templates in studio.",
                                                               body="BODY-S\n")})
    rc, out, err = _cli(tmp_path, repo, "brief", GOAL)
    assert rc == 0, err
    head, rest = out.split("## Other accepted decision records")
    assert "BODY-K" in head and "BODY-S" not in out
    assert "%s (PDR): Templates in studio." % STUDIO in rest
    assert "## Governing decisions" in out and "complies" in out and "conflicts" in out and "north-star" in out


def test_unreadable_records_are_never_reported_as_none(tmp_path):
    repo = _world(tmp_path, {"%s/%s.md" % (PDR, STUDIO): _text() + "x" * (1024 * 1024)})
    rc, out, err = _cli(tmp_path, repo, "brief", GOAL)
    assert rc == 2 and "could not read decisions" in out + err and "no decision records exist" not in out, (out, err)
    d = _decisions()
    with pytest.raises(d.CannotTell, match="read cap"):
        _accepted(d, repo)
    _config(repo, {"product": {"decisions_dir": "../out"}})
    with pytest.raises(d.CannotTell, match="decisions_dir"):
        d.pdr_folder(str(repo / ".sdlc"))
    (repo / ".sdlc" / "config.json").write_text("{not json")
    with pytest.raises(d.CannotTell, match="config"):
        d.pdr_folder(str(repo / ".sdlc"))


def test_a_shared_stem_is_refused(tmp_path):
    d = _decisions()
    repo = _world(tmp_path, {"%s/%s.md" % (ADR, KAFKA): _text(), "%s/%s.md" % (PDR, KAFKA): _text()})
    with pytest.raises(d.CannotTell, match="both"):
        _accepted(d, repo)


def test_a_pdr_folder_equal_to_the_adr_folder_is_refused(tmp_path):
    d = _decisions()
    repo = _world(tmp_path, {"%s/%s.md" % (ADR, KAFKA): _text()})
    _config(repo, {"product": {"decisions_dir": "./%s/" % ADR}})
    with pytest.raises(d.CannotTell, match="is the ADR folder"):
        _accepted(d, repo)


def test_a_configured_pdr_folder_is_read_and_a_url_root_still_reads_pdrs(tmp_path):
    d = _decisions()
    repo = _world(tmp_path, {"prod/%s.md" % STUDIO: _text(), "%s/%s.md" % (ADR, KAFKA): _text()})
    _config(repo, {"product": {"decisions_dir": "prod"}, "architecture": {"system_root": "https://example.com/a"}})
    found, note = _accepted(d, repo)
    assert _ids(found) == [STUDIO] and "https://example.com/a" in note
    _config(repo, {"product": {"decisions_dir": "nowhere"}, "architecture": {"system_root": "also-nowhere"}})
    found, note = _accepted(d, repo)
    assert found == [] and "nowhere" in note and "refs/remotes/origin/main" in note


def test_no_records_says_so(tmp_path, monkeypatch):
    repo = _world(tmp_path)
    rc, out, err = _cli(tmp_path, repo, "brief", GOAL)
    assert rc == 0 and "no decision records exist" in out, (rc, out, err)
    d = _decisions()
    monkeypatch.setenv("GIT_TRACE", "1")
    assert _accepted(d, repo)[0] == []
    monkeypatch.delenv("GIT_TRACE")
    config = tmp_path / "gitconfig"
    config.write_text("[trace2]\n\tnormalTarget = 1\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    assert _accepted(d, repo)[0] == []
    probe = subprocess.run(["git", "-C", str(repo), "for-each-ref"], capture_output=True)
    assert probe.stderr, "the trace2 config did not reach git"


def test_pdr_lint_requires_must_not(tmp_path):
    repo = _world(tmp_path, {"%s/%s.md" % (PDR, STUDIO): _text(must_not=None),
                             "%s/README.md" % PDR: "readme\n"})
    rc, out, err = _cli(tmp_path, repo, "lint")
    assert rc == 1 and "must_not is required" in out and "README" not in out, (rc, out, err)
    assert _ids(_accepted(_decisions(), repo)[0]) == [STUDIO], "it still binds (fail closed); lint reports it"
    (repo / PDR / (STUDIO + ".md")).write_text(_text())
    rc, out, err = _cli(tmp_path, repo, "lint")
    assert rc == 0, (rc, out, err)
    (repo / PDR / "notes.md").write_text(_text())
    rc, out, err = _cli(tmp_path, repo, "lint")
    assert rc == 1 and "notes.md" in out, (rc, out, err)


def test_binding_stays_adr_only(tmp_path):
    d = _decisions()
    repo = _world(tmp_path, {"%s/%s.md" % (PDR, STUDIO): _text()})
    assert d.binding(str(repo), str(repo / ".sdlc"), "origin", "main").records == []
    rc, out, err = _cli(tmp_path, repo, "binding")
    assert rc == 0 and STUDIO not in out, (rc, out, err)


def _ref(d, repo, ask="main", strict=False, remote="origin"):
    return d.default_ref(str(repo), str(repo / ".sdlc"), remote, lambda: ask, strict=strict)


def _records_on_feature_only(tmp_path, records=True):
    """Default `main` holds no record; a fetched `feature/u` does (when `records`)."""
    repo = _world(tmp_path)
    _git(repo, "checkout", "-qb", "feature/u")
    _commit(repo, {"%s/%s.md" % (PDR, STUDIO): _text()} if records else {"%s/README.md" % PDR: "readme\n"})
    _git(repo, "push", "-q", "origin", "feature/u")
    _git(repo, "fetch", "-q", "origin")
    _git(repo, "checkout", "-q", "main")
    return repo


def _unset_head(repo):
    _git(repo, "remote", "set-head", "origin", "-d")


def test_unsettled_default_probes_every_fetched_ref(tmp_path):
    d = _decisions()
    repo = _records_on_feature_only(tmp_path)
    assert _ref(d, repo)[0] == "refs/remotes/origin/main"                  # both agree
    assert _ref(d, repo, ask="")[0] == "refs/remotes/origin/main"          # only <remote>/HEAD known
    _unset_head(repo)
    assert _ref(d, repo)[0] == "refs/remotes/origin/main"                  # only gh known
    for ask in ("", "trunk"):                                              # unnamed; named but not fetched
        with pytest.raises(d.CannotTell, match="set-head"):
            _ref(d, repo, ask=ask)
    _git(repo, "remote", "set-head", "origin", "main")
    with pytest.raises(d.CannotTell, match="disagree"):                    # gh and HEAD disagree
        _ref(d, repo, ask="feature/u")
    with pytest.raises(d.CannotTell, match="trunk"):                       # strict: named but absent, no probe
        _ref(d, repo, ask="trunk", strict=True)
    assert _ref(d, repo, ask="main", strict=True)[0] == "refs/remotes/origin/main"
    with pytest.raises(d.CannotTell):                                      # strict: HEAD alone does not count
        _ref(d, repo, ask="", strict=True)


def test_a_strict_named_absent_default_refuses_without_any_record(tmp_path):
    d = _decisions()
    repo = _world(tmp_path)
    with pytest.raises(d.CannotTell, match="trunk"):
        _ref(d, repo, ask="trunk", strict=True)


def test_an_unsettled_default_with_no_record_passes_with_a_note(tmp_path):
    d = _decisions()
    repo = _records_on_feature_only(tmp_path, records=False)   # the folder holds only a README
    _unset_head(repo)
    ref, note = _ref(d, repo, ask="")
    assert ref is None and "not read" in note, (ref, note)
    ref, note = _ref(d, repo, ask="trunk")
    assert ref is None and "trunk" in note, (ref, note)


def test_a_broken_ref_or_a_missing_object_is_cannot_tell(tmp_path):
    d = _decisions()
    repo = _world(tmp_path)
    broken = repo / ".git" / "refs" / "remotes" / "origin" / "broken"
    broken.write_text("garbage\n")
    with pytest.raises(d.CannotTell):
        _ref(d, repo)
    broken.write_text("1" * 40 + "\n")
    with pytest.raises(d.CannotTell):
        _ref(d, repo)


def test_a_missing_configured_remote_is_cannot_tell(tmp_path):
    d = _decisions()
    repo = _records_on_feature_only(tmp_path)
    with pytest.raises(d.CannotTell, match="work.remote") as hit:
        _ref(d, repo, remote="orgin")
    assert "origin" in str(hit.value) and "refs/remotes/orgin/main" in str(hit.value)


def test_a_missing_configured_remote_with_no_records_anywhere_passes(tmp_path):
    d = _decisions()
    repo = _world(tmp_path)
    ref, note = _ref(d, repo, remote="orgin")
    assert ref is None and "orgin" in note, (ref, note)


def test_no_git_or_no_remote_has_no_default_and_asks_nothing(tmp_path):
    d = _decisions()

    def boom():
        raise AssertionError("asked")
    bare = tmp_path / "plain"
    bare.mkdir()
    assert d.default_ref(str(bare), str(bare / ".sdlc"), "origin", boom)[0] is None
    repo = _world(tmp_path, {"%s/%s.md" % (PDR, STUDIO): _text()})
    _git(repo, "remote", "remove", "origin")
    _git(repo, "update-ref", "refs/remotes/gone/main", "HEAD")            # a leftover ref is not a remote
    ref, note = d.default_ref(str(repo), str(repo / ".sdlc"), "origin", boom)
    assert ref is None and "no git remote" in note, (ref, note)
    (bare / ".git").write_text("gitdir: /nowhere\n")                      # present but broken
    with pytest.raises(d.CannotTell):
        d.default_ref(str(bare), str(bare / ".sdlc"), "origin", boom)


@pytest.mark.parametrize("applies_to", [
    "path:src/*  # comment", "[path:src/*]  # comment", "path:docs/*, path:src/*  # comment",
    "\n  - path:src/*  # comment", "  # comment\n  - path:src/*", '"path:src/*" # comment', "path:src/",
    "path:/src/*", "path:./src/*", "path:././/src/*", "path:src", "path:src/pay", "path:src/[id]/*", "path:src/[op]ay/*",
    "feature:billing # x", "kafka  # the broker", "contract:OrderPaid # x",
])
def test_each_spelling_of_applies_to_still_matches_and_only_what_it_names(applies_to):
    d = _decisions()
    one = d.record("r.md", _text(applies_to=applies_to))
    paths = ["src/pay/charge.py", "src/[id]/page.tsx"]
    assert d.applicable([one], "billing", "kafka OrderPaid", paths), one["applies_to"]
    assert not d.applicable([one], "search", "nothing", ["lib/a.py"]), one["applies_to"]
    assert d.unmatchable_items(one["applies_to"]) == []


@pytest.mark.parametrize("item", [
    "path:/", "path:./", "path:src/../lib/*", "path:src//pay/*", "path:src\\pay\\*", "path:src/{a}/*",
    "src/*", "b}/*", "[kafka", "contract:Order*", "feature:two words", "feature:a/b", "paths:src/*",
    "{kafka", "kafka}", "kafka]", "ka\\fka", "path:src/{a", "path:src/a}", "path:src/./a",
    "contract:a\\b", 'path:src/"pay"/*', "path:src/it's/*", 'contract:Order"Paid', "contract:Order'Paid",
])
def test_an_unmatchable_item_applies_everywhere_and_is_named(item):
    d = _decisions()
    rec = {"id": "r", "applies_to": [item]}
    assert d.applicable([rec], None, "nothing", ["lib/a.py"]) == [rec], item
    assert d.unmatchable_items([item]) == [item]


@pytest.mark.parametrize("status", ["accepted # owner", '"accepted" # owner', "Accepted\t# owner"])
def test_a_commented_status_still_binds(tmp_path, status):
    d = _decisions()
    repo = _world(tmp_path, {"%s/%s.md" % (PDR, STUDIO): _text(status)})
    assert _ids(_accepted(d, repo)[0]) == [STUDIO]


def test_lint_reports_an_unmatchable_item_and_not_a_commented_one(tmp_path):
    repo = _world(tmp_path, {"%s/%s.md" % (PDR, STUDIO): _text(applies_to="src/*")})
    rc, out, err = _cli(tmp_path, repo, "lint")
    assert rc == 1 and "'src/*'" in out and "everywhere" in out, (rc, out, err)
    (repo / PDR / (STUDIO + ".md")).write_text(_text("accepted # me", applies_to="path:./src/  # all of it"))
    rc, out, err = _cli(tmp_path, repo, "lint")
    assert rc == 0, (rc, out, err)


@pytest.mark.parametrize("applies_to", [
    'path:src/* # the "pay" code', '"path:src/*" # the "pay" code', "'path:src/*' # the 'pay' code",
    '[path:src/*] # the "pay" code', '["path:src/*"] # the "pay" code', '"[path:src/*]" # the "pay" code',
    '"path:docs/*", "path:src/*" # the "pay" code', '"path:src/* # all of it"',
    '\n  - path:src/* # the "pay" code', '\n  - "path:src/*" # the "pay" code',
])
def test_a_quoted_comment_on_applies_to_neither_hides_nor_widens_the_item(applies_to):
    d = _decisions()
    one = d.record("r.md", _text(applies_to=applies_to))
    assert d.applicable([one], None, "nothing", ["src/pay/charge.py"]), one["applies_to"]
    assert not d.applicable([one], None, "nothing", ["lib/a.py"]), one["applies_to"]
    assert d.unmatchable_items(one["applies_to"]) == [], one["applies_to"]


@pytest.mark.parametrize("status", ['"accepted" # by "me"', 'accepted # by "me"', "'accepted' # by 'me'",
                                    '"accepted # me"'])
def test_a_quoted_comment_on_status_still_binds(status):
    assert _decisions().record("r.md", _text(status))["status"] == "accepted"


@pytest.mark.parametrize("glob,path", [
    ("**/migrations/*", "migrations/1.sql"), ("**/migrations/*", "db/migrations/1.sql"),
    ("**/*.sql", "schema.sql"), ("src/**/*.py", "src/a.py"), ("src/**/*.py", "src/x/y/a.py"),
    ("**/**/*.sql", "schema.sql"), ("a/**/b/**/*.py", "a/x/b/c.py"), ("a/**/b/**/*.py", "a/b/y/c.py"),
    ("**/[id]/*", "[id]/page.tsx"), ("**/migrations", "migrations/1.sql"),
])
def test_a_double_star_segment_also_matches_no_directory(glob, path):
    d = _decisions()
    assert d.applicable([{"id": "r", "applies_to": ["path:" + glob]}], None, "nothing", [path]), (glob, path)


@pytest.mark.parametrize("glob,path", [
    ("**/migrations/*", "oldmigrations/1.sql"), ("src/**/*.py", "lib/a.py"), ("src/x**/a.py", "src/xa.py"),
])
def test_a_double_star_segment_matches_nothing_more(glob, path):
    d = _decisions()
    assert not d.applicable([{"id": "r", "applies_to": ["path:" + glob]}], None, "nothing", [path]), (glob, path)


@pytest.mark.parametrize("name", ["/users/{id}", "{a", "a}"])
def test_braces_in_a_contract_name_are_literal(name):
    d = _decisions()
    rec = {"id": "r", "applies_to": ["contract:" + name]}
    assert d.unmatchable_items(rec["applies_to"]) == []
    assert d.applicable([rec], None, "we change `%s` here" % name, []) == [rec]
    assert d.applicable([rec], None, "nothing", []) == []


def test_a_hash_with_no_space_before_it_is_kept():
    one = _decisions().record("r.md", _text(applies_to="path:src/c#/*, kafka#2 # a comment"))
    assert one["applies_to"] == ["path:src/c#/*", "kafka#2"]


def test_a_repeated_key_takes_its_last_value_as_the_flat_reader_does():
    text = "---\nstatus: proposed\napplies_to: redis\nstatus: accepted\napplies_to: kafka\n---\n"
    one = _decisions().record("r.md", text)
    assert (one["status"], one["applies_to"]) == ("accepted", ["kafka"])


def test_an_empty_value_and_everything_are_not_reported():
    assert _decisions().unmatchable_items(["everything", "feature:", "path:", "contract:", "kafka"]) == []


def test_an_unreadable_goal_text_applies_word_matched_records(tmp_path):
    d = _decisions()
    repo = _world(tmp_path, {"%s/%s.md" % (ADR, KAFKA): _text()}, goal="# x\n\nnothing\n")
    (repo / ".sdlc" / "research").mkdir()
    (repo / ".sdlc" / "research" / "9999-none.md").write_text("# readable dossier without the word\n")

    def applying(goal):
        return _ids(d.read_applicable(str(repo / ".sdlc"), goal, repo_root=str(repo), ask=lambda: "main")[1])
    assert applying(GOAL) == []
    assert applying("9999-none.md") == [KAFKA]


def test_an_answers_section_ending_one_document_does_not_hide_the_next(tmp_path):
    d = _decisions()
    repo = _world(tmp_path, {"%s/%s.md" % (ADR, KAFKA): _text()}, goal="# x\n\nnothing\n")
    (repo / ".sdlc" / "research").mkdir()
    (repo / ".sdlc" / "research" / GOAL).write_text("# r\n\n## Governing decisions\n- r: not relevant -- no\n")
    (repo / ".sdlc" / "plans").mkdir()
    (repo / ".sdlc" / "plans" / GOAL).write_text("# Plan\n\nPublish to kafka.\n")
    found = d.read_applicable(str(repo / ".sdlc"), GOAL, repo_root=str(repo), ask=lambda: "main")[1]
    assert _ids(found) == [KAFKA]
