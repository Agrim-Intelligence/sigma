"""#2341: goal evidence written to the goal branch holds no machine-local path, in every file it copies, and the
restored copy is still accepted (hashes checked, same gates)."""
import json

from test_evidence_store_2294 import mod, push_goal, relaunch, world  # noqa: F401 - `world` is a fixture

HOME = "/home/" + "alice/work/repo"
ROW = '{"kind":"note","detail":"ran %s/.venv/bin/python in %s/sub"}\n'


def seed(w):
    """Every copied file carries a home path, this checkout's root and the worktree's root."""
    s = w.sdlc / "state"
    leak = lambda: ROW % (HOME, w.main.resolve())                                  # noqa: E731
    (s / "log/7.jsonl").write_text(leak() + ROW % (w.wt.resolve(), HOME))
    (s / "witness/7.jsonl").write_text(json.dumps({"test": "t::a", "kind": "assertion", "detail": HOME + "/x"}) + "\n")
    (s / "before").mkdir()
    (s / "before/7.jsonl").write_text(json.dumps({"goal": "7", "commands": [HOME + "/.venv/bin/python -m pytest"]}) + "\n")
    (w.sdlc / "plans").mkdir()
    (w.sdlc / "plans/7.md").write_text("# plan\n\n## Tests\n- `tests/t.py::test_a`\n\nsee %s/x.py\n" % HOME)


def copied(w):
    d = w.wt / ".sdlc/evidence/goals/7"
    return {p.name: p.read_text() for p in d.iterdir() if p.name != "MANIFEST.json"}


def test_no_copied_file_holds_a_local_path(world):
    seed(world)
    note, refusal = mod("evidence_store").persist(world.sdlc, "7", world.wt)
    got = copied(world)
    assert refusal == "" and set(got) == {"phase-log.jsonl", "witness.jsonl", "before-run.jsonl", "plan.md"}, note
    for name, text in got.items():
        for needle in ("/home/alice", str(world.main.resolve()), str(world.wt.resolve()), "alice"):
            assert needle not in text, (name, needle)


def test_a_scrubbed_copy_restores_and_every_digest_verifies(world):
    es = mod("evidence_store")
    seed(world)
    es.persist(world.sdlc, "7", world.wt)
    push_goal(world)
    fresh = relaunch(world)
    got, reason = es.restore(fresh, "7", revs=["origin/sdlc/7"])
    assert reason == "" and set(got) == {"phase-log.jsonl", "witness.jsonl", "before-run.jsonl", "plan.md"}
    assert all(json.loads(l) for l in (fresh / "state/log/7.jsonl").read_text().splitlines())


def test_persisting_twice_does_not_duplicate_scrubbed_rows(world):
    es = mod("evidence_store")
    seed(world)
    es.persist(world.sdlc, "7", world.wt)
    first = copied(world)
    es.persist(world.sdlc, "7", world.wt)
    assert copied(world) == first


def test_an_earlier_unscrubbed_branch_copy_is_scrubbed_too(world):
    es = mod("evidence_store")
    seed(world)
    d = world.wt / ".sdlc/evidence/goals/7"
    d.mkdir(parents=True)
    (d / "phase-log.jsonl").write_text(ROW % (HOME, HOME))              # committed by an older version
    es.persist(world.sdlc, "7", world.wt)
    assert "alice" not in (d / "phase-log.jsonl").read_text()


def test_a_file_that_is_not_utf8_is_not_copied_and_says_so(world):
    seed(world)
    (world.sdlc / "state/log/7.jsonl").write_bytes(b"\xff\xfe /ho" b"me/alice/x\n")
    note, _ = mod("evidence_store").persist(world.sdlc, "7", world.wt)
    assert "phase-log.jsonl not copied" in note and "UTF-8" in note
    assert "phase-log.jsonl" not in copied(world)


def test_the_before_run_commands_still_match_after_the_scrub():
    br = mod("before_run")
    declared = [HOME + "/.venv/bin/python -m pytest"]
    recorded = json.loads(mod("artifact_paths").scrub_text(json.dumps(declared))[0])
    assert recorded != declared
    assert br._same_commands("/tmp/none/.sdlc", "/tmp/none", recorded, declared)
    assert not br._same_commands("/tmp/none/.sdlc", "/tmp/none", [HOME + "/.venv/bin/python -m pytest -x"], declared)
    assert not br._same_commands("/tmp/none/.sdlc", "/tmp/none", recorded, [HOME + "/.venv/bin/python -m pytest -x"])
