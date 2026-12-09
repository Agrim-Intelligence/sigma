"""Review findings on the 1.0.40 gate fixes (#2333, #2341): fail closed in the node judge, JSON-aware scrubbing, no
unscrubbed evidence left behind, unreadable history refuses, and a scrubbed plan does not read as a changed one."""
import json

import pytest

from test_evidence_store_2294 import git, mod, push_goal, relaunch, world  # noqa: F401 - `world` is a fixture

rg = mod("red_green")
F = "tests/test_x.py"
BASE = ("import pytest\n\nCASES = [1]\n\ndef _gen():\n    pass\n\n_gen()\n\ndef test_old():\n    pass\n\n"
        "@pytest.mark.parametrize('v', CASES)\ndef test_param(v):\n    pass\n\n"
        "class TestC:\n    x = 1\n\n    def test_m(self):\n        pass\n")


def judge(cur, base=BASE):
    return rg.node_judge(lambda f: base, lambda f: cur)


STRUCTURAL = {
    "method under if": BASE + "    if True:\n        def test_n(self):\n            pass\n",
    "method under try": BASE + "    try:\n        def test_n(self):\n            pass\n    finally:\n        pass\n",
    "method under with": BASE + "    with open(__file__):\n        def test_n(self):\n            pass\n",
    "nested class": BASE + "    class TestD:\n        def test_n(self):\n            pass\n",
    "new method": BASE + "\n    def test_n(self):\n        pass\n",
    "class assignment": BASE.replace("x = 1", "x = 1\n    test_alias = test_old"),
    "new base": BASE.replace("class TestC:", "class TestC(Mixin):"),
    "conditional assignment": BASE + "\nif True:\n    test_n = test_old\n",
    "conditional import": BASE + "\nif True:\n    from helpers import test_n\n",
    "globals": BASE + "\nglobals()['test_n'] = test_old\n",
    "setattr": BASE + "\nsetattr(TestC, 'test_n', test_old)\n",
    "parametrize cases": BASE.replace("CASES = [1]", "CASES = [1, 2]"),
    "generator helper body": BASE.replace("def _gen():\n    pass", "def _gen():\n    globals()['test_n'] = print"),
    "module hook": BASE + "\ndef pytest_generate_tests(metafunc):\n    pass\n",
}


@pytest.mark.parametrize("kind", sorted(STRUCTURAL))
def test_a_structural_change_never_leaves_a_file_or_node_old(kind):
    j = judge(STRUCTURAL[kind])
    assert j(F) != "old"
    assert j(F + "::test_old") != "old"
    assert rg.required_red([F, "tests/test_n.py::test_a"], {"tests/test_n.py"}, j)[0][0] == F


def test_changed_decorators_on_the_named_node_owe_red():
    base = "import pytest\n\ndef test_old():\n    pass\n"
    cur = base.replace("def test_old", "@pytest.mark.parametrize('v', [1])\ndef test_old")
    assert judge(cur, base)(F + "::test_old") == "unknown"
    assert judge(BASE.replace("'v', CASES", "'v', [1, 2]"))(F + "::test_param") == "unknown"


def test_adding_tests_and_plain_imports_keeps_existing_nodes_old():
    cur = (BASE.replace("import pytest\n", "import pytest\nimport json\n")
           + "\ndef _helper():\n    pass\n\n@" "pytest.mark.parametrize('v', [1, 2])\ndef test_added(v):\n    assert 0\n")
    cur = cur.replace("def test_old():\n    pass", "def test_old():\n    assert 1")
    j = judge(cur)
    assert (j(F + "::test_old"), j(F + "::test_added"), j(F)) == ("old", "new", "new")


def test_a_file_with_only_test_bodies_edited_is_old():
    assert judge(BASE.replace("def test_old():\n    pass", "def test_old():\n    assert 1"))(F) == "old"


@pytest.mark.parametrize("added", [
    "from helpers import autouse_cases",
    "import helpers as pytest",
    "@wrap\ndef test_n():\n    pass",
    "@pytest.fixture(autouse=True, params=[1, 2])\ndef both():\n    pass",
    "def test_old():\n    pass",
])
def test_other_additions_are_not_tolerated(added):
    assert judge(BASE + "\n" + added + "\n")(F + "::test_old") == "unknown"


def test_an_unparsable_current_file_is_not_old():
    for node in (F, F + "::test_old", F + "::test_brand_new"):
        assert judge("def (")(node) == "unknown"


# --- scrub ----------------------------------------------------------------------------------------------------------

U = "/home/" + "alice"
WIN = "C:\\" + "Users\\alice\\proj\\a.py"


@pytest.mark.parametrize("value", [
    "line\n" + U + "/x", "col\t" + U + "/x", "PATH=/usr/bin:" + U + "/bin", "cc -I" + U + "/inc", WIN,
    "nested " + json.dumps({"d": "a\n" + U}), "at\n" + WIN, json.dumps(WIN)])
def test_json_rows_are_scrubbed_in_their_decoded_values(value):
    ap = mod("artifact_paths")
    line = json.dumps({"detail": value, "k": [value], value: 1}) + "\n"
    out, count = ap.scrub_jsonl(line)
    assert count and "alice" not in out, out
    json.loads(out)
    assert ap.scrub_jsonl(out) == (out, 0)


@pytest.mark.parametrize("text", ["a\\n" + U + "/x", "a\\t" + U, "x:" + U, "-L" + U + "/lib", "-I" + U,
                                  json.dumps(WIN), "a\\n" + WIN])
def test_plain_text_forms_are_scrubbed(text):
    assert "alice" not in mod("artifact_paths").scrub_text(text)[0]


def test_a_known_root_after_a_colon_is_scrubbed():
    assert "/srv/ci" not in mod("artifact_paths").scrub_text("PATH=x:/srv/ci/repo/bin", ("/srv/ci/repo",))[0]


def test_url_paths_are_still_left_alone():
    ap = mod("artifact_paths")
    for text in ("GET https://example.com/home/page", "http://x:8080/home/y", "GET /v1/orders/me"):
        assert ap.scrub_text(text) == (text, 0)


def test_the_evidence_copy_of_a_json_row_holds_no_path(world):
    (world.sdlc / "state/log/7.jsonl").write_text(json.dumps({"d": "a\n" + U + "/x", "f": "a\f" + U, "w": WIN}) + "\n")
    mod("evidence_store").persist(world.sdlc, "7", world.wt)
    assert "alice" not in (world.wt / ".sdlc/evidence/goals/7/phase-log.jsonl").read_text()


# --- an earlier unscrubbed copy that is not rewritten ---------------------------------------------------------------

def earlier(world):
    d = world.wt / ".sdlc/evidence/goals/7"
    d.mkdir(parents=True, exist_ok=True)
    (d / "phase-log.jsonl").write_text('{"d": "%s/x"}\n' % U)
    return d


@pytest.mark.parametrize("local", [b"\xff\xfe\n", b'{"a": "' + b"x" * (2 * 1024 * 1024) + b'"}\n'],
                         ids=["not-utf8", "too-big"])
def test_a_skipped_file_with_an_unscrubbed_earlier_copy_refuses(world, local):
    earlier(world)
    (world.sdlc / "state/log/7.jsonl").write_bytes(local)
    _, refusal = mod("evidence_store").persist(world.sdlc, "7", world.wt)
    assert "phase-log.jsonl" in refusal and "alice" not in refusal


def test_an_earlier_copy_that_cannot_be_checked_refuses(world):
    (earlier(world) / "phase-log.jsonl").write_bytes(b"\xff " + U.encode())
    assert "phase-log.jsonl" in mod("evidence_store").persist(world.sdlc, "7", world.wt)[1]


def test_a_skipped_file_with_a_clean_earlier_copy_does_not_refuse(world):
    (earlier(world) / "phase-log.jsonl").write_text('{"d": "ok"}\n')
    (world.sdlc / "state/log/7.jsonl").write_bytes(b"\xff\xfe\n")
    assert mod("evidence_store").persist(world.sdlc, "7", world.wt)[1] == ""


def test_a_committed_unscrubbed_evidence_file_stops_the_push(world):
    earlier(world)
    git(world.wt, "add", "-f", ".sdlc/evidence")
    git(world.wt, "commit", "-qm", "old evidence")
    work = mod("work")
    got = mod("artifact_paths").committed_leak_refusal(world.sdlc, world.wt, "7", "origin/main", work._run)
    assert "phase-log.jsonl" in got and "nothing pushed" in got


# --- unreadable history is not absence ------------------------------------------------------------------------------

def pushed(world):
    mod("evidence_store").persist(world.sdlc, "7", world.wt)
    push_goal(world)
    return relaunch(world)


@pytest.mark.parametrize("call,verb", [(c, v) for c in ("copy", "lists") for v in ("for-each-ref", "ls-tree", "show")]
                         + [("tracks", "for-each-ref"), ("tracks", "ls-tree")])
def test_a_failed_git_command_raises_instead_of_reading_as_absent(world, monkeypatch, call, verb):
    fresh = pushed(world)
    es = mod("evidence_store")
    real = es._git
    monkeypatch.setattr(es, "_git", lambda cwd, *a: (128, b"") if a[0] == verb else real(cwd, *a))
    with pytest.raises(es.Unreadable):
        {"copy": lambda: es.branch_copy(fresh, "7", "phase-log.jsonl"),
         "lists": lambda: es.branch_lists(fresh, "7", "plan.md"),
         "tracks": lambda: es.branch_tracks_plan(fresh, "7")}[call]()


@pytest.mark.parametrize("content", ["0" * 39 + "1", "garbage"])
def test_a_broken_goal_ref_refuses_review_start(world, content):
    fresh = pushed(world)
    (fresh / "config.json").write_text(json.dumps({"verify": {"enforce": True}}))
    ref = fresh.parent / ".git/refs/remotes/origin/sdlc/7"
    ref.parent.mkdir(parents=True, exist_ok=True)
    ref.write_text(content + "\n")                           # an object that is not there, or no object id at all
    got = mod("phase_gate")._red_before_review(fresh, "7")
    assert got and "could not be read" in got


def test_no_branch_and_no_git_are_still_absent(world, tmp_path):
    es = mod("evidence_store")
    plain = tmp_path / "plain" / ".sdlc"
    plain.mkdir(parents=True)
    for sdlc, goal in ((world.sdlc, "99"), (plain, "7")):
        assert es.branch_copy(sdlc, goal, "plan.md") is None
        assert not es.branch_lists(sdlc, goal, "plan.md") and not es.branch_tracks_plan(sdlc, goal)


# --- a scrubbed plan is not a changed plan --------------------------------------------------------------------------

def _work(plan):
    return type("W", (), {"verification_plan": staticmethod(lambda *a: plan)})


def test_a_restored_scrubbed_plan_does_not_strand_the_before_run(world):
    br = mod("before_run")
    plan = world.sdlc / "plans/7.md"
    plan.parent.mkdir(exist_ok=True)
    plan.write_text("# plan\nsee %s/x.py and %s/y.py\n" % (U, world.main.resolve()))
    row = br._plan_sha(world.sdlc, "7", world.main, _work(plan))
    assert br._same_plan(world.sdlc, world.main, "7", _work(plan), row)      # unchanged, still unscrubbed
    mod("evidence_store").persist(world.sdlc, "7", world.wt)
    restored = (world.wt / ".sdlc/evidence/goals/7/plan.md").read_bytes()
    assert U.encode() not in restored
    plan.write_bytes(restored)
    assert br._same_plan(world.sdlc, world.main, "7", _work(plan), row)
    plan.write_text("# another plan\n")
    assert not br._same_plan(world.sdlc, world.main, "7", _work(plan), row)


def test_a_row_recorded_with_the_raw_plan_hash_still_matches(world):
    plan = world.sdlc / "p.md"
    plan.write_text("see %s/x\n" % U)
    assert mod("before_run")._same_plan(world.sdlc, world.main, "7", _work(plan), rg.digest(plan))


# --- second review: editor URLs, colour codes, compiler flags, an unchanged file -------------------------------------

M = "/" + "Users/alice"


@pytest.mark.parametrize("text", [
    "file://" + U + "/a.js:1:2", "file://" + M + "/a.js", "file://localhost" + U, "vscode://file" + U + "/a",
    "vscode://file" + M, "vscode-insiders://file" + U, "cursor://file" + U, "\x1b[31m" + U, "\x1b[1m" + M,
    "\x1b[38;5;196m" + U, "\\u001b[31m" + U, "\x1b[31mC:\\" + "Users\\" + "alice", "-isystem" + U + "/inc",
    "-F" + M + "/Frameworks"])
def test_url_colour_and_flag_prefixes_do_not_hide_a_path(text):
    ap = mod("artifact_paths")
    assert "alice" not in ap.scrub_text(text)[0]
    assert "alice" not in ap.scrub_jsonl(json.dumps({"tail": [text]}))[0]


def test_web_urls_stay_after_the_file_url_rule():
    ap = mod("artifact_paths")
    H = "/ho" + "me/"
    for text in ("https://host" + H + "page", "https://host" + M, "https://file.example" + H + "x"):
        assert ap.scrub_text(text) == (text, 0)


SAME = ("import pytest\nfrom helpers import Base, CASES, deco\n\nLOCAL = [1, 2]\n\n"
        "@pytest.mark.parametrize('v', LOCAL)\ndef test_local(v):\n    pass\n\n"
        "@pytest.mark.slow\ndef test_marked():\n    pass\n\n"
        "@pytest.mark.parametrize('v', CASES)\ndef test_far(v):\n    pass\n\n"
        "@deco\ndef test_wrapped():\n    pass\n\n"
        "class TestC:\n    def test_m(self):\n        pass\n\n"
        "class TestSub(Base):\n    def test_m(self):\n        pass\n\n"
        "@pytest.mark.parametrize('v', CASES)\nclass TestFar:\n    def test_m(self, v):\n        pass\n")


@pytest.mark.parametrize("node,want", [
    ("::test_local", "old"), ("::test_local[1]", "old"), ("::test_marked", "old"), ("::TestC", "old"),
    ("::TestC::test_m", "old"), ("::test_far", "unknown"), ("::test_wrapped", "unknown"),
    ("::TestSub::test_m", "unknown"), ("::TestSub", "unknown"), ("::TestFar::test_m", "unknown"),
    ("::TestC::test_inherited", "unknown"), ("::CASES", "unknown"), ("::test_added", "new")])
def test_an_unchanged_file_keeps_its_class_and_decorated_nodes_old(node, want):
    assert judge(SAME, SAME)(F + node) == want


def test_a_changed_file_does_not_get_the_unchanged_rule():
    assert judge(SAME + "\nx = 1\n", SAME)(F + "::TestC::test_m") == "unknown"


def test_a_stripped_base_text_still_counts_as_unchanged():
    assert judge(SAME, SAME.rstrip("\n"))(F + "::TestC::test_m") == "old"


def test_a_module_that_generates_tests_is_not_judged_from_its_text():
    text = SAME + "\ndef pytest_generate_tests(metafunc):\n    pass\n"
    assert judge(text, text)(F + "::TestC::test_m") == "unknown"
    text = SAME + "\npytestmark = pytest.mark.parametrize('w', CASES)\n"
    assert judge(text, text)(F + "::TestC::test_m") == "unknown"


@pytest.mark.parametrize("values", [
    "LOCAL = [1]\nLOCAL = [2]\nCASES = LOCAL", "CASES = [1]\nCASES = [2]", "from helpers import make\nCASES = make()",
    "from helpers import make\n\ndef CASES():\n    return make()"])
def test_parametrize_values_that_are_not_one_literal_stay_unknown(values):
    text = "import pytest\n%s\n\n@" "pytest.mark.parametrize('v', CASES)\ndef test_p(v):\n    pass\n" % values
    assert judge(text, text)(F + "::test_p") == "unknown"


def test_an_inline_call_as_parametrize_values_stays_unknown():
    text = "import pytest\n\n@" "pytest.mark.parametrize('v', make())\ndef test_p(v):\n    pass\n"
    assert judge(text, text)(F + "::test_p") == "unknown"


def _param_file(call):
    return "import pytest\n\n@" "pytest.mark.parametrize(%s)\ndef test_p(v):\n    pass\n" % call


def test_a_literal_keyword_argvalues_is_judged_like_the_positional_form():
    for call in ("'v', argvalues=[1, 2]", "argnames='v', argvalues=[1, 2]"):
        text = _param_file(call)
        assert judge(text, text)(F + "::test_p") == "old"
        import ast
        assert hasattr(rg, "_parametrize_values")
        dec = ast.parse(text).body[1].decorator_list[0]
        assert [ast.literal_eval(v) for v in rg._parametrize_values(dec)] == [[1, 2]]


@pytest.mark.parametrize("call", [
    "'v', argvalues=make()", "argnames='v', argvalues=load()", "'v', argvalues=CASES", "'v', ids=None, argvalues=make()"])
def test_a_keyword_argvalues_that_is_not_one_literal_stays_unknown(call):
    text = "import pytest\nfrom helpers import CASES, make, load\n\n@" "pytest.mark.parametrize(%s)\ndef test_p(v):\n    pass\n" % call
    assert judge(text, text)(F + "::test_p") == "unknown"


@pytest.mark.parametrize("call", ["*a", "'v', **opts", "*a, argvalues=[1]"])
def test_a_starred_parametrize_call_stays_unknown(call):
    text = "import pytest\nopts = {}\na = ('v', [1])\n\n@" "pytest.mark.parametrize(%s)\ndef test_p(v):\n    pass\n" % call
    assert judge(text, text)(F + "::test_p") == "unknown"
