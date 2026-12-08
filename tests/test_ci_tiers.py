"""The three CI tiers (owner decision 2026-10-16): PR smoke, nightly, weekly full. Parses ci.yml, no network."""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"
SMOKE = ROOT / ".github" / "smoke-tests.txt"
NIGHTLY_CRON = "17 5 * * *"
WEEKLY_CRON = "47 5 * * 0"


def job_if(text, job):
    body = "\n" + text.split("\n  %s:\n" % job, 1)[1]
    return body.split("\n    if: ", 1)[1].split("\n", 1)[0]


def validate_tiers(text, smoke_text):
    for cron in (NIGHTLY_CRON, WEEKLY_CRON):
        assert '- cron: "%s"' % cron in text, "missing schedule " + cron
    pr = job_if(text, "test")
    assert "pull_request" in pr and "'push'" in pr, "`test` (the required check) must run on PRs and pushes"
    assert "inputs.tier == 'smoke'" in pr, "`test` must be runnable by hand as the smoke tier"
    for job, cron, tier in (("nightly", NIGHTLY_CRON, "nightly"), ("full", WEEKLY_CRON, "full")):
        cond = job_if(text, job)
        assert "github.event.schedule == '%s'" % cron in cond, "%s does not run on its own cron" % job
        assert "inputs.tier == '%s'" % tier in cond, "%s cannot be run by hand" % job
        assert "pull_request" not in cond and "'push'" not in cond, "%s must not run on PRs or pushes" % job
    test_job = text.split("\n  test:\n", 1)[1].split("\n  full:\n", 1)[0]
    assert ".github/smoke-tests.txt" in test_job and "tests/ $SLOW" not in test_job, "`test` must run the smoke list only"
    assert "SLOW" in text.split("\n  nightly:\n", 1)[1], "nightly must run the suite minus the heaviest files"
    paths = [l.strip() for l in smoke_text.splitlines() if l.strip() and not l.lstrip().startswith("#")]
    assert paths, "the smoke list is empty"
    for p in paths:
        assert (ROOT / p).is_file(), "smoke list names a file that does not exist: " + p


def test_the_three_tiers_are_wired_as_decided():
    validate_tiers(WORKFLOW.read_text(encoding="utf-8"), SMOKE.read_text(encoding="utf-8"))


def _broken(old, new):
    text = WORKFLOW.read_text(encoding="utf-8")
    assert old in text
    return text.replace(old, new, 1)


def test_control_nightly_job_on_pull_request_is_rejected():
    text = WORKFLOW.read_text(encoding="utf-8")
    head, tail = text.split("\n  nightly:\n", 1)            # the condition text is shared with onboarding-control
    cond = job_if(text, "nightly")
    broken = head + "\n  nightly:\n" + tail.replace(cond, "${{ github.event_name == 'pull_request' || " + cond[len("${{ "):], 1)
    assert broken != text
    with pytest.raises(AssertionError, match="must not run on PRs"):
        validate_tiers(broken, SMOKE.read_text(encoding="utf-8"))


def test_control_weekly_job_without_its_cron_is_rejected():
    text = _broken('- cron: "%s"' % WEEKLY_CRON, '- cron: "1 1 * * 1"')
    with pytest.raises(AssertionError, match="missing schedule"):
        validate_tiers(text, SMOKE.read_text(encoding="utf-8"))


def test_control_pr_job_running_the_whole_suite_is_rejected():
    text = _broken("python -m pytest $(grep -v '^#' .github/smoke-tests.txt)", "python -m pytest tests/ $SLOW")
    with pytest.raises(AssertionError, match="smoke list only"):
        validate_tiers(text, SMOKE.read_text(encoding="utf-8"))


def test_control_smoke_list_naming_a_missing_file_is_rejected():
    with pytest.raises(AssertionError, match="does not exist"):
        validate_tiers(WORKFLOW.read_text(encoding="utf-8"), "tests/test_no_such_file.py\n")


def concurrency_group(text):
    return text.split("\nconcurrency:\n", 1)[1].split("  group: ", 1)[1].split("\n", 1)[0]


def resolve_group(template, event_name, schedule=""):
    values = {"github.workflow": "CI", "github.ref": "refs/heads/main",
              "github.event_name": event_name, "github.event.schedule": schedule}
    return re.sub(r"\$\{\{\s*([\w.]+)\s*\}\}", lambda m: values[m.group(1)], template)


def validate_concurrency(text):
    template = concurrency_group(text)
    nightly = resolve_group(template, "schedule", NIGHTLY_CRON)
    weekly = resolve_group(template, "schedule", WEEKLY_CRON)
    assert nightly != weekly, "the nightly and weekly crons share a concurrency group, so the weekly run cancels the nightly"
    assert "cancel-in-progress: true" in text.split("\nconcurrency:\n", 1)[1].split("\njobs:", 1)[0], \
        "runs of the same schedule must still cancel each other"


def test_nightly_and_weekly_crons_use_different_concurrency_groups():
    validate_concurrency(WORKFLOW.read_text(encoding="utf-8"))


def test_control_group_without_the_schedule_is_rejected():
    text = _broken("-${{ github.event.schedule }}", "")
    with pytest.raises(AssertionError, match="share a concurrency group"):
        validate_concurrency(text)


def test_control_same_schedule_no_longer_cancelling_is_rejected():
    text = _broken("cancel-in-progress: true", "cancel-in-progress: false")
    with pytest.raises(AssertionError, match="same schedule must still cancel"):
        validate_concurrency(text)


def validate_dep_map_refresh(text):
    """#2400: the nightly job records the test dependency map and a follow-up job merges and uploads it."""
    nightly = "\n  nightly:\n" + text.split("\n  nightly:\n", 1)[1].split("\n  test-deps-merge:\n", 1)[0]
    pytest_step = nightly.split("- name: pytest (suite minus", 1)[1].split("\n      - name:", 1)[0]
    assert "SIGMA_RECORD_TEST_DEPS:" in pytest_step, "the nightly pytest step must set SIGMA_RECORD_TEST_DEPS"
    assert "test-deps-part-shard${{ matrix.shard }}" in nightly, "each nightly shard must upload its parts, named by shard"
    upload = nightly.split("name: test-deps-part-shard", 1)[0].rsplit("- name:", 1)[1]
    assert "if: ${{ always() }}" in upload, "the parts upload must run even when pytest failed"
    assert "\n  test-deps-merge:\n" in text, "missing the merge job"
    merge = text.split("\n  test-deps-merge:\n", 1)[1]
    assert "needs: nightly" in merge, "the merge job must wait for the nightly shards"
    cond = job_if(text, "test-deps-merge")
    assert "github.event.schedule == '%s'" % NIGHTLY_CRON in cond and "inputs.tier == 'nightly'" in cond, "merge runs on the nightly tiers only"
    assert "pull_request" not in cond and "'push'" not in cond, "the merge job must not run on PRs or pushes"
    assert "!cancelled()" in cond, "the merge job must run when a shard failed"
    assert "actions/download-artifact@" in merge and "test-deps-part-shard*" in merge, "the merge job must download every shard's parts"
    assert "python3 tools/test_deps.py merge tools/test_deps.json" in merge, "the merge job must run tools/test_deps.py merge"
    final = merge.split("name: test-deps\n", 1)
    assert len(final) == 2 and "path: tools/test_deps.json" in final[1], "the merged map must be uploaded as the artifact `test-deps`"
    assert "git commit" not in merge and "git push" not in merge and "contents: write" not in text, "CI must not commit in this slice"


def test_nightly_records_and_uploads_the_dependency_map():
    validate_dep_map_refresh(WORKFLOW.read_text(encoding="utf-8"))


@pytest.mark.parametrize("old,new,match", [
    ("          SIGMA_RECORD_TEST_DEPS: ${{ runner.temp }}/deps/test_deps.json\n", "", "must set SIGMA_RECORD_TEST_DEPS"),
    ("test-deps-part-shard${{ matrix.shard }}", "test-deps-part", "named by shard"),
    ("        if: ${{ always() }}\n        uses: actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02 # v4.6.2\n        with:\n          name: test-deps-part",
     "        uses: actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02 # v4.6.2\n        with:\n          name: test-deps-part", "even when pytest failed"),
    ("    needs: nightly\n", "", "wait for the nightly shards"),
    ("inputs.tier == 'nightly')) }}\n    runs-on: ubuntu-latest\n    timeout-minutes: 15", "inputs.tier == 'nightly')) || github.event_name == 'pull_request' }}\n    runs-on: ubuntu-latest\n    timeout-minutes: 15", "must not run on PRs"),
    ("if: ${{ !cancelled() && ((github.event_name == 'schedule' && github.event.schedule == '17 5 * * *')", "if: ${{ ((github.event_name == 'schedule' && github.event.schedule == '17 5 * * *')", "when a shard failed"),
    ("pattern: test-deps-part-shard*", "pattern: junit-*", "download every shard"),
    ("python3 tools/test_deps.py merge tools/test_deps.json", "true", "must run tools/test_deps.py merge"),
    ("          name: test-deps\n", "          name: deps\n", "artifact `test-deps`"),
    ("          path: tools/test_deps.json\n", "          path: tools/test_deps.json\n      - run: git push\n", "must not commit"),
])
def test_control_dependency_map_wiring_break_is_rejected(old, new, match):
    """Each clause broken on its own (AGENTS.md: run the control)."""
    with pytest.raises(AssertionError, match=match):
        validate_dep_map_refresh(_broken(old, new))
