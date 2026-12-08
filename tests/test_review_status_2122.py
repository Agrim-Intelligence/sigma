"""#2122: `work.review_status` puts the post-PR review's verdict on the reviewed head as a `sigma/review`
commit status, over REST, so a ruleset can require it. Every test drives the real `post_review`, `pr` and
`merge` against the recorded `gh api` argv; nothing here talks to GitHub.

CONTROLS (AGENTS.md "run the control"): each clause of the implementation was broken alone and the named
test seen red -- see the list at the foot of this file."""
import json
import pathlib

import pytest

import prfake
import test_work as tw
import test_work_merge_review_hold as hold

work = tw.work
OWNER = {"owner": "acme"}
ON_STATUS = {"work": {"enabled": True, "review_status": True}}
ON_OFF = {"work": {"enabled": True}}
CAP1 = {"work": {"enabled": True, "review_status": True, "max_review_cycles": 1}}
MERGING = {"work": {"enabled": True, "auto_merge": "always", "require_review": "changes", "review_status": True}}
OK_REPLY = lambda state: json.dumps({"id": 1, "state": state, "context": "sigma/review"})  # noqa: E731


def _statuses(calls):
    return [c for c in calls if "/statuses/" in c and "--method POST" in c]


def _arg(line, key):
    return [a for a in line.split(" -f ") if a.startswith(key + "=")][0].split("=", 1)[1].split(" -f ")[0]


def _status_runner(fail=False, extra=()):
    def reply(line):
        if fail:
            raise RuntimeError("gh: HTTP 403 (statuses)")
        return OK_REPLY(_arg(line, "state"))
    return tw._runner(list(extra) + [("/statuses/", reply)])


def _post(tmp_path, cfg, verdict="approve", fail=False, reason=""):
    d = tw._sdlc(tmp_path); goal = tw._started(d)
    run = _status_runner(fail)
    out = tw._post_review(d, cfg, goal, run, verdict, reason)
    return d, goal, run, out


# --- AC-1: off by default ------------------------------------------------------------------------------

@pytest.mark.parametrize("verdict", ["approve", "block"])
def test_no_status_is_posted_unless_review_status_is_true(tmp_path, verdict):
    d, goal, run, out = _post(tmp_path, ON_OFF, verdict)
    assert out.startswith("posted sigma:"), out
    assert _statuses(run.calls) == []


@pytest.mark.parametrize("value", ["true", "yes", 1, "on"])
def test_only_a_real_boolean_true_turns_it_on(tmp_path, value):
    d, goal, run, out = _post(tmp_path, {"work": {"enabled": True, "review_status": value}})
    assert _statuses(run.calls) == []


# --- AC-2: each transition, on the exact head ---------------------------------------------------------

def test_approve_posts_success_on_the_reviewed_head(tmp_path):
    d, goal, run, out = _post(tmp_path, ON_STATUS)
    head = tw._git_pr_worktree(work._record(d, goal)["worktree"])
    assert out == "posted sigma:approve on PR #7", out
    (line,) = _statuses(run.calls)
    assert f"/statuses/{head} --method POST" in line
    assert _arg(line, "state") == "success" and _arg(line, "context") == "sigma/review"


def test_block_posts_failure_on_the_reviewed_head(tmp_path):
    d, goal, run, out = _post(tmp_path, ON_STATUS, "block", reason="the retry loop never ends")
    head = tw._git_pr_worktree(work._record(d, goal)["worktree"])
    (line,) = _statuses(run.calls)
    assert f"/statuses/{head} " in line and _arg(line, "state") == "failure"


def test_the_over_cap_park_posts_failure(tmp_path):
    d, goal, run, out = _post(tmp_path, CAP1, "block", reason="still wrong")
    assert out.startswith("PARK: post-PR review did not converge"), out
    (line,) = _statuses(run.calls)
    assert _arg(line, "state") == "failure"


def test_the_status_is_posted_only_after_the_comment_is_confirmed(tmp_path):
    d = tw._sdlc(tmp_path); goal = tw._started(d)
    run = _status_runner(extra=[(tw.POST_COMMENT, RuntimeError("boom"))])
    out = tw._post_review(d, ON_STATUS, goal, run, "approve")
    assert out.startswith("PARK"), out
    assert _statuses(run.calls) == []


def test_a_status_is_never_success_for_a_block_that_replaced_an_approve(tmp_path):
    """#1964: an `approve` asked for over a stored `block` posts the block, so the status is failure."""
    d = tw._sdlc(tmp_path); goal = tw._started(d)
    evidence, head = tw._review_chain(d, goal, "block", "bad")
    pr = int(work._record(d, goal)["pr"])
    run = _status_runner(extra=[(prfake.pull_get(pr), prfake.rest_pull(number=pr, headRefOid=head)),
                                (tw.POST_COMMENT, tw._comment_reply(5))])
    work.post_review(d, ON_STATUS, goal, run=run, verdict="approve", evidence=str(evidence))
    (line,) = _statuses(run.calls)
    assert _arg(line, "state") == "failure"


# --- push after review: the new head has no success ----------------------------------------------------

def test_a_push_after_approval_leaves_the_new_head_pending_not_success(tmp_path):
    d, goal, run, out = _post(tmp_path, ON_STATUS)
    old = tw._git_pr_worktree(work._record(d, goal)["worktree"])
    wt = work._record(d, goal)["worktree"]
    import subprocess
    (pathlib.Path(wt) / "more.txt").write_text("a push after the review\n")
    subprocess.run(["git", "-C", wt, "add", "-A"], check=True)
    subprocess.run(["git", "-C", wt, "commit", "-qm", "push"], check=True)
    new = subprocess.run(["git", "-C", wt, "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
    assert new != old
    run2 = _status_runner(extra=[("pulls?head=", "7"), ("rev-parse HEAD", new)])
    assert work.pr(d, ON_STATUS, goal, run=run2) == "PR #7"
    lines = _statuses(run2.calls)
    assert [(_arg(c, "state"), c.split("/statuses/")[1].split(" ")[0]) for c in lines] == [("pending", new)]
    assert all(f"/statuses/{old} " not in c for c in lines)


# --- work.py pr sets pending --------------------------------------------------------------------------

def test_pr_posts_pending_on_the_head_it_opens(tmp_path):
    d = tw._sdlc(tmp_path); goal = tw._started(d, pr="")
    run = _status_runner(extra=[("rev-list", "2"), ("pulls?head=", "9")])
    assert work.pr(d, ON_STATUS, goal, run=run) == "PR #9"
    (line,) = _statuses(run.calls)
    assert f"/statuses/{tw.HEAD_SHA} " in line and _arg(line, "state") == "pending"
    assert _arg(line, "context") == "sigma/review"


def test_pr_posts_nothing_when_off(tmp_path):
    d = tw._sdlc(tmp_path); goal = tw._started(d, pr="")
    run = _status_runner(extra=[("rev-list", "2"), ("pulls?head=", "9")])
    assert work.pr(d, ON_OFF, goal, run=run) == "PR #9"
    assert _statuses(run.calls) == []


def test_a_repeat_pr_on_an_unchanged_approved_head_does_not_downgrade_it(tmp_path):
    d, goal, run, out = _post(tmp_path, ON_STATUS)
    head = tw._git_pr_worktree(work._record(d, goal)["worktree"])
    run2 = _status_runner(extra=[("pulls?head=", "7"), ("rev-parse HEAD", head)])
    work.pr(d, ON_STATUS, goal, run=run2)
    assert _statuses(run2.calls) == []


def test_a_failed_pending_post_does_not_fail_pr(tmp_path):
    d = tw._sdlc(tmp_path); goal = tw._started(d, pr="")
    run = tw._runner([("rev-list", "2"), ("pulls?head=", "9"), ("/statuses/", RuntimeError("403"))])
    assert work.pr(d, ON_STATUS, goal, run=run) == "PR #9"


# --- AC-4: a failed post is never success, a resume retries it ----------------------------------------

def test_a_failed_success_post_is_reported_and_not_success(tmp_path):
    d, goal, run, out = _post(tmp_path, ON_STATUS, fail=True)
    assert out.startswith("PARK:") and "sigma/review" in out and "re-run" in out, out
    assert not out.startswith("posted sigma:approve")


def test_a_resume_retries_the_status_without_a_second_comment(tmp_path):
    d = tw._sdlc(tmp_path); goal = tw._started(d)
    evidence, head = tw._review_chain(d, goal, "approve")
    pr = int(work._record(d, goal)["pr"])

    def runner(fail):
        return tw._runner([(prfake.pull_get(pr), prfake.rest_pull(number=pr, headRefOid=head)),
                           (tw.POST_COMMENT, tw._comment_reply(5)),
                           ("/statuses/", (lambda line: (_ for _ in ()).throw(RuntimeError("403")))
                            if fail else (lambda line: OK_REPLY(_arg(line, "state"))))])
    first = runner(True)
    out1 = work.post_review(d, ON_STATUS, goal, run=first, verdict="approve", evidence=str(evidence))
    assert out1.startswith("PARK:") and "sigma/review" in out1
    second = runner(False)
    out2 = work.post_review(d, ON_STATUS, goal, run=second, verdict="approve", evidence=str(evidence))
    assert out2 == "posted sigma:approve on PR #7", out2
    assert [_arg(c, "state") for c in _statuses(second.calls)] == ["success"]
    assert not [c for c in second.calls if tw.POST_COMMENT in c]            # the comment is never re-sent


def test_a_reply_that_does_not_echo_the_state_is_a_failure(tmp_path):
    d = tw._sdlc(tmp_path); goal = tw._started(d)
    run = tw._runner([("/statuses/", json.dumps({"state": "pending"}))])
    out = tw._post_review(d, ON_STATUS, goal, run, "approve")
    assert out.startswith("PARK:") and "sigma/review" in out


# --- REST only ---------------------------------------------------------------------------------------

def test_it_works_where_graphql_is_refused(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CODE_REMOTE", "true"); monkeypatch.delenv("SIGMA_GH_GRAPHQL", raising=False)
    d = tw._sdlc(tmp_path); goal = tw._started(d)
    seen = []

    def run(cwd, argv):
        line = " ".join(map(str, argv))
        seen.append(line)
        if argv[:2] in (["gh", "pr"], ["gh", "issue"]) or "graphql" in line:
            raise RuntimeError("GraphQL refused")
        if "/statuses/" in line:
            return OK_REPLY(_arg(line, "state"))
        return ""
    assert tw._post_review(d, ON_STATUS, goal, run, "approve") == "posted sigma:approve on PR #7"
    assert len(_statuses(seen)) == 1 and all(not c.startswith("gh pr ") for c in seen)


# --- AC-3: the gate acting on a trusted human approve / unblock ----------------------------------------

def _merge(tmp_path, comments, cfg=MERGING, extra=(), publish=None, fail=False):
    d = tw._sdlc(tmp_path); goal = tw._started(d)
    tw._evidence(d, goal)
    if publish:
        publish(d)
    run = _status_runner(fail, extra=list(extra) + tw._review(comments=comments) + tw._view() + tw._perm()
                         + tw.NOTHING_ENFORCED)
    return work.merge(d, cfg, goal, run=run, sleep=tw.NOSLEEP), run


@pytest.mark.parametrize("comment", [None])
def test_nothing_is_posted_without_a_human_approve_or_unblock(tmp_path, comment):
    comments = [comment] if comment else []
    out, run = _merge(tmp_path, comments)
    assert _statuses(run.calls) == [], out


@pytest.mark.parametrize("comments", [["sigma:approve"], ["sigma:block", "sigma:unblock"]])
def test_a_trusted_human_approve_or_unblock_posts_success_before_the_merge(tmp_path, comments):
    out, run = _merge(tmp_path, comments)
    lines = _statuses(run.calls)
    assert [_arg(c, "state") for c in lines] == ["success"], out
    assert f"/statuses/{tw.HEAD_SHA} " in lines[0]
    first_gate_read = next(i for i, c in enumerate(run.calls) if tw.CHECK_RUNS_READ in c)
    assert run.calls.index(lines[0]) < first_gate_read < run.calls.index(tw.MERGE_PUT)
    assert tw.MERGE_PUT in run.calls, out


def test_an_untrusted_commenters_approve_posts_nothing(tmp_path):
    d = tw._sdlc(tmp_path); goal = tw._started(d); tw._evidence(d, goal)
    run = _status_runner(extra=tw._review(comments=["sigma:approve"], associations=["NONE"]) + tw._view()
                         + tw._perm() + tw.NOTHING_ENFORCED)
    work.merge(d, MERGING, goal, run=run, sleep=tw.NOSLEEP)
    assert _statuses(run.calls) == []


def test_the_override_does_not_outrank_an_independent_review_block(tmp_path):
    """#2049: the independent hold keeps winning -- no success is set on a head whose review blocked."""
    out, run = _merge(tmp_path, ["sigma:approve"],
                      publish=lambda d: hold._publish(d, "a1", tw.HEAD_SHA, "2026-01-01T00:00:00", "block"))
    assert _statuses(run.calls) == [], out
    assert "holding PR #7" in out and tw.MERGE_PUT not in run.calls


def test_the_override_does_not_outrank_a_pending_independent_review(tmp_path):
    out, run = _merge(tmp_path, ["sigma:approve"],
                      publish=lambda d: hold._publish(d, "a1", tw.HEAD_SHA, "2026-01-01T00:00:00"))
    assert _statuses(run.calls) == [] and tw.MERGE_PUT not in run.calls


def test_the_override_does_not_outrank_the_review_gate(tmp_path):
    """An unresolved request for changes still stops the gate, so no success is set for it either."""
    out, run = _merge(tmp_path, ["sigma:approve"], extra=tw._review(comments=["sigma:approve"], changes_by=["bob"]))
    assert _statuses(run.calls) == [] and tw.MERGE_PUT not in run.calls


def test_a_failed_override_post_parks_and_does_not_merge(tmp_path):
    out, run = _merge(tmp_path, ["sigma:approve"], fail=True)
    assert out.startswith("PARK:") and "sigma/review" in out, out
    assert tw.MERGE_PUT not in run.calls


def test_the_override_posts_nothing_when_off(tmp_path):
    out, run = _merge(tmp_path, ["sigma:approve"], cfg={"work": {"enabled": True, "auto_merge": "always",
                                                                  "require_review": "changes"}})
    assert _statuses(run.calls) == [] and tw.MERGE_PUT in run.calls, out


# CONTROLS. Each break applied alone to work.py / gh_api.py and the named test seen red:
#   enabled test `is True` -> truthy (test_only_a_real_boolean_true_turns_it_on); status call dropped from each of
#   post_review's three return paths (the approve/block/over-cap/resume tests); success for a block (test_block_
#   posts_failure); status before the comment is confirmed (test_the_status_is_posted_only_after_...); sha taken
#   from the PR read instead of the evidence (the exact-head tests); pending posted despite a recorded status
#   (test_a_repeat_pr_...); failed post swallowed (test_a_failed_success_post_...); echo check dropped
#   (test_a_reply_that_does_not_echo_...); override before gate() moved after it (test_a_trusted_human_...);
#   override without the independent hold / without the review gate / for an untrusted comment (the three
#   `does_not_outrank` tests and the untrusted one); override failure ignored (test_a_failed_override_post_...).


# --- AC-5: /sigma-doctor ------------------------------------------------------------------------------

import importlib.util

DOCTOR = tw.ROOT / "skills" / "sigma-doctor" / "scripts" / "doctor.py"


def _doctor_rows(tmp_path, review_status, rules, base_cfg="main", calls=None, which="gh"):
    base = tmp_path / "proj" / ".sdlc"
    base.mkdir(parents=True, exist_ok=True)
    work_cfg = {"enabled": True}
    if review_status is not None:
        work_cfg["review_status"] = review_status
    (base / "config.json").write_text(json.dumps({"work": work_cfg, "verify": {"command": "python3 -m pytest"}}))

    def run(args):
        if calls is not None:
            calls.append(list(args))
        if args[0] == "git":
            return "github.com/o/r.git"
        if args[:2] == ["gh", "api"] and "/rules/branches/" in args[2]:
            if isinstance(rules, Exception):
                raise rules
            return json.dumps(rules)
        if args[:2] == ["gh", "api"] and ".default_branch" in " ".join(args):
            return base_cfg
        return ""
    spec = importlib.util.spec_from_file_location("doctor_2122", DOCTOR)
    d = importlib.util.module_from_spec(spec); spec.loader.exec_module(d)
    return d.check(str(base), run=run, which=lambda n: "/bin/" + n if which else None)


def _requires(context):
    return [{"type": "required_status_checks", "parameters": {"required_status_checks": [{"context": context}]}}]


def _status_rows(rows):
    return [r for r in rows if "sigma/review" in r["name"] or "review status" in r["name"]]


def test_doctor_warns_when_a_ruleset_requires_the_status_and_the_setting_is_off(tmp_path):
    for off in (None, False):
        hit = _status_rows(_doctor_rows(tmp_path / str(off), off, _requires("sigma/review")))
        assert len(hit) == 1 and hit[0]["ok"] is False and "review_status" in hit[0]["fix"], hit


def test_doctor_is_silent_when_the_setting_is_on_or_nothing_requires_it(tmp_path):
    assert not _status_rows(_doctor_rows(tmp_path / "on", True, _requires("sigma/review")))
    assert not _status_rows(_doctor_rows(tmp_path / "other", None, _requires("ci")))
    assert not _status_rows(_doctor_rows(tmp_path / "none", None, []))


def test_doctor_says_so_when_the_rules_cannot_be_read(tmp_path):
    hit = _status_rows(_doctor_rows(tmp_path, None, RuntimeError("HTTP 403")))
    assert len(hit) == 1 and hit[0]["ok"] is True and "could not check" in hit[0]["name"], hit


def test_doctor_reads_nothing_for_this_row_when_the_setting_is_on(tmp_path):
    calls = []
    _doctor_rows(tmp_path, True, _requires("sigma/review"), calls=calls)
    assert not [c for c in calls if ".default_branch" in " ".join(c)], calls


# --- the three clauses the first controls left green ----------------------------------------------------

def test_unblock_posts_success(tmp_path):
    d = tw._sdlc(tmp_path); goal = tw._started(d)
    tw._post_review(d, ON_STATUS, goal, _status_runner(), "block", "fix it")
    run = _status_runner()
    assert tw._post_review(d, ON_STATUS, goal, run, "unblock").startswith("posted sigma:unblock")
    assert [_arg(c, "state") for c in _statuses(run.calls)] == ["success"]


def test_a_confirmed_status_is_not_posted_again_on_a_repeat(tmp_path):
    d = tw._sdlc(tmp_path); goal = tw._started(d)
    evidence, head = tw._review_chain(d, goal, "approve")
    pr = int(work._record(d, goal)["pr"])
    calls = []
    for _ in range(2):
        run = _status_runner(extra=[(prfake.pull_get(pr), prfake.rest_pull(number=pr, headRefOid=head)),
                                    (tw.POST_COMMENT, tw._comment_reply(5))])
        assert work.post_review(d, ON_STATUS, goal, run=run, verdict="approve", evidence=str(evidence)) \
            == "posted sigma:approve on PR #7"
        calls.append(len(_statuses(run.calls)))
    assert calls == [1, 0]


def test_the_status_is_set_when_a_reconciled_comment_confirms_the_post(tmp_path):
    """The ambiguous-post path: the comment POST's outcome was unknown, a later run finds its marker on the PR."""
    import hashlib
    d = tw._sdlc(tmp_path); goal = tw._started(d)
    evidence, head = tw._review_chain(d, goal, "approve")
    pr = int(work._record(d, goal)["pr"])
    pull = (prfake.pull_get(pr), prfake.rest_pull(number=pr, headRefOid=head))
    first = _status_runner(extra=[pull, (tw.POST_COMMENT, RuntimeError("timeout"))])
    assert work.post_review(d, ON_STATUS, goal, run=first, verdict="approve",
                            evidence=str(evidence)).startswith("PARK: remote comment outcome ambiguous")
    marker = hashlib.sha256(pathlib.Path(evidence).read_bytes()).hexdigest()[:32]
    rows = [{"id": 77, "body": "sigma:approve\n\n<!-- sigma-review-evidence:%s -->" % marker}]
    second = _status_runner(extra=[pull, ("issues/7/comments?per_page=", json.dumps(rows))])
    out = work.post_review(d, ON_STATUS, goal, run=second, verdict="approve", evidence=str(evidence))
    assert out == "posted sigma:approve on PR #7", out
    assert [_arg(c, "state") for c in _statuses(second.calls)] == ["success"]


def test_the_override_reads_no_comments_of_its_own_when_off(tmp_path):
    out, run = _merge(tmp_path, ["sigma:approve"], cfg={"work": {"enabled": True, "auto_merge": "always",
                                                                  "require_review": "changes"}})
    assert sum(tw.COMMENTS_GET in c for c in run.calls) == 1, run.calls
