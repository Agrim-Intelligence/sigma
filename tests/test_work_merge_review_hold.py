"""#2049: `work.auto_merge: always` must not merge while the independent review of the PR's current head is
outstanding or has not approved. The hold is read from durable state (review-manifest pointers and the
create-once review results), so every test builds those files on disk and calls `work.merge` fresh."""
import json
import pathlib

import prfake
import test_work as tw

work = tw.work
HEAD = tw.HEAD_SHA
OLD = "1" * 40


def _publish(d, gen, head, created, verdict=None, pr=7, goal="0001-x.md"):
    state = pathlib.Path(d) / "state"
    (state / "review-manifests").mkdir(parents=True, exist_ok=True)
    (state / "review-manifests" / f"{gen}.json").write_text(json.dumps(
        {"generation_id": gen, "goal": goal, "pr": pr, "head_sha": head, "created_at": created}))
    if verdict:
        (state / "review-results").mkdir(parents=True, exist_ok=True)
        (state / "review-results" / f"{gen}.json").write_text(json.dumps({"generation_id": gen, "verdict": verdict}))


def _merge(tmp_path, publish):
    d = tw._sdlc(tmp_path)
    goal = tw._started(d)
    tw._evidence(d, goal)
    publish(d)
    run = tw._runner(tw._view() + tw._perm() + tw.NOTHING_ENFORCED)
    out = work.merge(d, tw.ALWAYS, goal, run=run, sleep=tw.NOSLEEP)
    return out, run


def test_no_review_record_leaves_the_merge_unchanged(tmp_path):
    out, run = _merge(tmp_path, lambda d: None)
    assert tw.MERGE_PUT in run.calls, out


def test_merge_refused_while_a_review_is_pending(tmp_path):
    out, run = _merge(tmp_path, lambda d: _publish(d, "a1", HEAD, "2026-01-01T00:00:00"))
    assert out.startswith("PARK: holding PR #7") and "still running" in out
    assert not prfake.merge_calls(run.calls)


def test_merge_refused_after_request_changes(tmp_path):
    out, run = _merge(tmp_path, lambda d: _publish(d, "a1", HEAD, "2026-01-01T00:00:00", "block"))
    assert out.startswith("PARK: holding PR #7") and "requested changes" in out
    assert not prfake.merge_calls(run.calls)


def test_merge_allowed_after_approve_of_the_same_head(tmp_path):
    out, run = _merge(tmp_path, lambda d: _publish(d, "a1", HEAD, "2026-01-01T00:00:00", "approve"))
    assert tw.MERGE_PUT in run.calls, out


def test_a_new_push_invalidates_an_old_approval(tmp_path):
    out, run = _merge(tmp_path, lambda d: _publish(d, "a1", OLD, "2026-01-01T00:00:00", "approve"))
    assert out.startswith("PARK: holding PR #7") and "older head" in out
    assert not prfake.merge_calls(run.calls)


def test_a_later_pending_generation_on_the_same_head_outranks_an_earlier_approval(tmp_path):
    def pub(d):
        _publish(d, "z9", HEAD, "2026-01-01T00:00:00", "approve")
        _publish(d, "a1", HEAD, "2026-01-02T00:00:00")
    out, run = _merge(tmp_path, pub)
    assert "still running" in out and not prfake.merge_calls(run.calls)


def test_another_goals_or_prs_review_does_not_hold_this_one(tmp_path):
    def pub(d):
        _publish(d, "a1", HEAD, "2026-01-01T00:00:00", goal="0002-y.md")
        _publish(d, "a2", HEAD, "2026-01-01T00:00:00", pr=9)
    out, run = _merge(tmp_path, pub)
    assert tw.MERGE_PUT in run.calls, out


def test_an_unreadable_result_holds(tmp_path):
    def pub(d):
        _publish(d, "a1", HEAD, "2026-01-01T00:00:00", "approve")
        (pathlib.Path(d) / "state" / "review-results" / "a1.json").write_text("{not json")
    out, run = _merge(tmp_path, pub)
    assert "unreadable" in out and not prfake.merge_calls(run.calls)


def test_unblock_of_the_same_head_lets_the_merge_go_on(tmp_path):
    def pub(d):
        _publish(d, "a1", HEAD, "2026-01-01T00:00:00", "block")
        _publish(d, "a2", HEAD, "2026-01-02T00:00:00", "unblock")
    out, run = _merge(tmp_path, pub)
    assert tw.MERGE_PUT in run.calls, out


def test_an_unusable_verdict_holds(tmp_path):
    out, run = _merge(tmp_path, lambda d: _publish(d, "a1", HEAD, "2026-01-01T00:00:00", "maybe"))
    assert "no usable verdict" in out and not prfake.merge_calls(run.calls)


def test_an_unreadable_manifest_alone_holds(tmp_path):
    def pub(d):
        p = pathlib.Path(d) / "state" / "review-manifests"
        p.mkdir(parents=True)
        (p / "x.json").write_text("{bad")
    out, run = _merge(tmp_path, pub)
    assert "unreadable review manifest" in out and not prfake.merge_calls(run.calls)


def test_the_pending_message_names_the_lever(tmp_path):
    out, _ = _merge(tmp_path, lambda d: _publish(d, "a1", HEAD, "2026-01-01T00:00:00"))
    assert "publish a fresh review generation" in out
