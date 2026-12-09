"""#2449: readiness does not warn that `## Done when` is missing once an acceptance record exists.

The record is what `acceptance.py record --draft` writes for an issue whose body has no criteria section. These tests
hand-write that file's shape and check it parses with `acceptance.read`; the doctor test in
test_goal_readiness_init_doctor.py builds it with the real writer (`acceptance.record` with a draft). The control
cases (no record, an unreadable record, a different missing section) keep the warning, so a guard that always drops
the section is red too. This file never prints."""
import importlib.util
import pathlib

import pytest

SCRIPTS = pathlib.Path(__file__).resolve().parent.parent / "skills" / "sigma-loop" / "scripts"


def load(name):
    spec = importlib.util.spec_from_file_location(name + "_t2449", SCRIPTS / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ib, acc, work, loop = load("issue_body"), load("acceptance"), load("work"), load("loop")
BAD = "Do it, no criteria at all.\n"
DRAFT = "## Done when\n- [ ] One.\n- [ ] Two.\n- [ ] Three.\n"


class Src:
    def fetch_title_body(self, goal):
        return {"title": "T", "body": BAD}


def _record(sdlc):
    (sdlc / "acceptance").mkdir(parents=True)
    text = ("---\nkind: \"acceptance\"\ngoal: \"42\"\nverify_command: null\ndrafted: true\n"
            "criteria_sha256: \"%s\"\n---\n%s" % (acc.criteria_hash(acc.criteria(DRAFT)), DRAFT))
    (sdlc / "acceptance" / "42.md").write_text(text, encoding="utf-8")


@pytest.fixture
def sdlc(tmp_path):
    return tmp_path / ".sdlc"


def test_the_fixture_is_a_record_the_acceptance_reader_accepts(sdlc):
    _record(sdlc)
    assert acc.read(sdlc, "42")


def test_drop_recorded_drops_done_when_for_a_readable_record(sdlc):
    _record(sdlc)
    assert ib.drop_recorded(["Done when", "Verification command"], sdlc, "42") == ["Verification command"]


def test_drop_recorded_keeps_everything_without_a_record(sdlc):
    assert ib.drop_recorded(["Done when"], sdlc, "42") == ["Done when"]


def test_drop_recorded_keeps_done_when_for_an_unreadable_record(sdlc):
    (sdlc / "acceptance").mkdir(parents=True)
    (sdlc / "acceptance" / "42.md").write_text("not a record", encoding="utf-8")
    assert ib.drop_recorded(["Done when"], sdlc, "42") == ["Done when"]


def test_start_does_not_warn_after_the_record_exists(sdlc, monkeypatch, capsys):
    monkeypatch.setattr(work, "_acceptance_source", lambda s, c: Src())
    _record(sdlc)
    assert work._readiness_refusal(sdlc, {"goal_readiness": {"mode": "require"}}, "42") is None
    assert capsys.readouterr().err == ""


def test_start_still_warns_with_no_record(sdlc, monkeypatch, capsys):
    monkeypatch.setattr(work, "_acceptance_source", lambda s, c: Src())
    assert work._readiness_refusal(sdlc, {}, "42") is None
    assert "`## Done when`" in capsys.readouterr().err


def test_start_under_require_still_refuses_with_no_record(sdlc, monkeypatch):
    monkeypatch.setattr(work, "_acceptance_source", lambda s, c: Src())
    assert "`## Done when`" in work._readiness_refusal(sdlc, {"goal_readiness": {"mode": "require"}}, "42")


def test_pick_check_proceeds_after_the_record_exists(sdlc):
    _record(sdlc)
    assert loop.readiness_check(sdlc, "42", {}, Src()) == "PROCEED"


def test_pick_check_still_warns_with_no_record(sdlc):
    assert loop.readiness_check(sdlc, "42", {}, Src()).startswith("WARN")
