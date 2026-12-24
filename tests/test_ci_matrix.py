"""Hermetic contract for the supported CI cells in issue #338."""
from pathlib import Path
import re

import pytest


ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"
README = ROOT / "README.md"
SAFETY = "python3 evals/safety/check.py"
QUALITY = "      - name: quality gate (Tier-1 behavioral drift vs baseline)\n        run: python3 evals/run.py\n"

EXPECTED_CELLS = (
    ("ubuntu-latest", "3.10"),
    ("ubuntu-latest", "3.11"),
    ("ubuntu-latest", "3.12"),
    ("ubuntu-latest", "3.13"),
    ("macos-latest", "3.12"),
)


def validate_supported_matrix(text):
    """Refuse a workflow that does not declare exactly #338's supported cells."""
    assert "fail-fast: false" in text
    assert "runs-on: ${{ matrix.os }}" in text
    assert "python-version: ${{ matrix.python }}" in text
    full = text.split("\n  full:", 1)[1].split("\n  regression-control:", 1)[0]
    # #2255: the full tier is sharded, each test has a timeout, a failure summary prints even on cancel
    assert "timeout-minutes: 120" in full
    assert "tools/ci_shard.py ${{ matrix.shard }}" in full
    assert "--timeout=300 --timeout-method=thread" in full and "-rfEsxX" in full and "--maxfail" not in full
    assert "pytest-timeout" in full and "if: ${{ always() }}" in full
    assert "python-version:" not in text.split("matrix:", 1)[1].split("steps:", 1)[0]
    for os_name, python in EXPECTED_CELLS:
        expected = "- os: " + os_name + "\n            python: \"" + python + "\""
        assert expected in text, "missing supported CI cell: " + os_name + " / " + python
    assert text.count("- os: ") == len(EXPECTED_CELLS)
    for gate in (
        "python -m pytest $(python3 tools/ci_shard.py",
        "python3 evals/run.py",
        "python3 evals/safety/check.py",
        "python3 tools/rename_check.py",
        "python3 hooks/decision_gate.py validate .",
        "python3 hooks/decision_gate.py check .",
        "tests/test_skill_frontmatter_yaml.py -q",
    ):
        assert gate in text, "missing CI gate: " + gate


def test_ci_declares_exact_supported_matrix_and_gates():
    validate_supported_matrix(WORKFLOW.read_text(encoding="utf-8"))


def test_readme_describes_the_supported_ci_cells():
    assert ("CI runs the full suite on Linux with Python 3.10, 3.11, 3.12, and 3.13, "
            "and on macOS with Python 3.12.") in README.read_text(encoding="utf-8")


def test_control_missing_macos_cell_fails():
    """Red control: the validator must reject the documented macOS omission."""
    text = WORKFLOW.read_text(encoding="utf-8")
    without_macos = text.replace('          - os: macos-latest\n            python: "3.12"\n', "")
    with pytest.raises(AssertionError, match="macos-latest / 3.12"):
        validate_supported_matrix(without_macos)


def job_text(text):
    """The `test` job's text: between '\\n  test:' and '\\n  full:' (not sliced on 'matrix:')."""
    return text.split("\n  test:", 1)[1].split("\n  full:", 1)[0]


def check_safety_step_after_quality_gate(text):
    job = job_text(text)
    assert SAFETY in job, "safety check step missing from the test job"
    full = text.split("\n  full:", 1)[1].split("\n  regression-control:", 1)[0]
    assert SAFETY in full, "safety check step missing from the full job"
    for body in (job, full):
        steps = body.split("\n      - ")
        names = [st for st in steps if st.startswith("name: ")]
        q = next(i for i, st in enumerate(names) if "quality gate" in st)
        assert SAFETY in names[q + 1], "safety step must follow the quality gate"
        assert "name: safety check (secret shapes, sinks, hostile fixtures)" in names[q + 1]


def test_safety_step_is_in_the_pr_test_job_right_after_the_quality_gate():
    check_safety_step_after_quality_gate(WORKFLOW.read_text(encoding="utf-8"))


def test_control_safety_step_removed_from_test_job_fails():
    text = WORKFLOW.read_text(encoding="utf-8")
    start = text.index("      - name: safety check")
    end = text.index("      - name: decision gate", start)
    with pytest.raises(AssertionError, match="missing from the test job"):
        check_safety_step_after_quality_gate(text[:start] + text[end:])


def test_safety_step_spends_nothing_and_has_no_secret_or_write_surface():
    job = job_text(WORKFLOW.read_text(encoding="utf-8"))
    step = job.split("      - name: safety check", 1)[1].split("\n      - ", 1)[0]
    assert "if:" not in step and "env:" not in step and "secrets." not in step
    assert step.strip().endswith(SAFETY)
    assert "run: " + SAFETY in step


def test_docs_that_list_the_quality_gate_list_the_safety_check():
    readme = (ROOT / "docs" / "features.md").read_text(encoding="utf-8")
    assert "| **Safety check**" in readme and "evals/safety/check.py" in readme
    assert "python3 evals/safety/check.py" in (ROOT / "evals" / "README.md").read_text(encoding="utf-8")
    assert "evals/safety/check.py" in (ROOT / "docs" / "enforcement.md").read_text(encoding="utf-8")
    support = (ROOT / "docs" / "platform-support.md").read_text(encoding="utf-8")
    ci = support.split("**CI** (GitHub Actions)", 1)[1][:2500]
    assert "evals/safety/check.py" in ci and "`test` job" in ci


def test_safety_check_docstring_states_its_sink_scope():
    doc = (ROOT / "evals" / "safety" / "check.py").read_text(encoding="utf-8").split('"""', 2)[1]
    flat = " ".join(doc.split())
    assert "the four the story names plus the review reason" in flat
    assert "the mirror and the research hook are not probed" in flat


def test_inventory_says_ci_runs_the_safety_check():
    import json
    rows = [r for r in json.loads((ROOT / "docs" / "launch" / "write-surface.json").read_text(encoding="utf-8"))["entries"]
            if r["path"] == "evals/safety/sinks.py"]
    assert len(rows) == 3
    for r in rows:
        assert "CI test job" in r["gate"] and "operator-run" in r["gate"]
        assert "scratch" in r["gate"]


# #2511: the shared .sdlc path guard runs on every pull request and every push to main.
TRIGGERS = "\non:\n  push:\n    branches: [main]\n  pull_request:\n  workflow_dispatch:\n"
SHARED_IF = "    if: ${{ github.event_name == 'pull_request' || github.event_name == 'push' }}"
SHARED_RUN = "      - run: python -m pytest tests/test_shared_sdlc_paths.py -q -rs"


def shared_paths_block(text):
    """The `shared-paths` job's text, up to the next job key; empty when there is no such job."""
    parts = text.split("\n  shared-paths:\n", 1)
    return re.split(r"(?m)^  [\w-]+:", parts[1])[0] if len(parts) == 2 else ""


def validate_shared_paths_job(text):
    """Refuse a workflow that can skip, narrow or mute the shared path guard on a PR or a push."""
    assert TRIGGERS in text, "workflow triggers changed or filtered"
    block = shared_paths_block(text)
    lines = [line for line in block.splitlines() if line.strip() and not line.strip().startswith("#")]
    assert lines, "shared-paths job missing"
    assert SHARED_IF in lines, "shared-paths if: is not exactly pull_request or push"
    assert lines[-1] == SHARED_RUN, "shared-paths must end with the plain guard run line"
    assert len([line for line in lines if re.match(r"\s*(- )?if:", line)]) == 1, "shared-paths has a second if:"
    assert not any(re.match(r"\s*(- )?env:", line) for line in lines), "shared-paths must not set env:"
    assert not any("continue-on-error" in line for line in lines), "shared-paths must not continue-on-error"
    assert not any(re.match(r"\s*needs:", line) for line in lines), "shared-paths must not need another job"
    assert any(re.match(r"    timeout-minutes: \d+$", line) for line in lines), "shared-paths has no timeout"


def test_ci_runs_the_shared_path_guard_on_pull_requests_and_pushes():
    validate_shared_paths_job(WORKFLOW.read_text(encoding="utf-8"))


JOB_KEY = "\n  shared-paths:\n"
STEPS = "    steps:\n"

# (where to apply: "file" or "job", old, new, the clause's message)
SHARED_BREAKS = {
    "no-pull-request-trigger": ("file", "  pull_request:\n  workflow_dispatch:", "  workflow_dispatch:", "triggers"),
    "no-push-trigger": ("file", "  push:\n    branches: [main]\n", "", "triggers"),
    "other-push-branch": ("file", "    branches: [main]\n", "    branches: [release]\n", "triggers"),
    "filtered-pull-request": ("file", "  pull_request:\n", "  pull_request:\n    paths: [docs/**]\n", "triggers"),
    "filtered-push": ("file", "    branches: [main]\n", "    branches: [main]\n    paths: [docs/**]\n", "triggers"),
    "no-job": ("file", JOB_KEY, "\n  other-job:\n", "job missing"),
    "if-without-pull-request": ("job", "github.event_name == 'pull_request' || ", "", "not exactly"),
    "if-without-push": ("job", " || github.event_name == 'push'", "", "not exactly"),
    "narrowed-if": ("job", "'push' }}", "'push' && github.actor == 'nobody' }}", "not exactly"),
    "deselected-run": ("job", " -q -rs", " -q -rs -k nothing", "end with the plain guard"),
    "muted-run": ("job", " -q -rs", " -q -rs || true", "end with the plain guard"),
    "line-after-run": ("job", " -q -rs\n", " -q -rs\n        shell: true {0}\n", "end with the plain guard"),
    "step-if": ("job", STEPS, STEPS + "      - if: false\n        run: echo\n", "second if"),
    "env": ("job", STEPS, "    env:\n      PYTEST_ADDOPTS: -k nothing\n" + STEPS, "must not set env"),
    "continue-on-error": ("job", STEPS, "    continue-on-error: true\n" + STEPS, "continue-on-error"),
    "needs": ("job", STEPS, "    needs: nightly\n" + STEPS, "must not need"),
    "no-timeout": ("job", "    timeout-minutes: 15\n", "", "no timeout"),
}


@pytest.mark.parametrize("name", sorted(SHARED_BREAKS))
def test_control_shared_path_job_break_is_rejected(name):
    """Red control: one break per clause, applied inside the job (its `if:` line also appears elsewhere)."""
    where, old, new, message = SHARED_BREAKS[name]
    text = WORKFLOW.read_text(encoding="utf-8")
    validate_shared_paths_job(text)  # unbroken passes, so the refusal below comes from the planted break
    if where == "job":
        block = shared_paths_block(text)
        assert old in block, "shared-paths job missing or changed: cannot plant " + name
        broken = text.replace(block, block.replace(old, new, 1), 1)
    else:
        broken = text.replace(old, new, 1)
    assert broken != text
    with pytest.raises(AssertionError, match=message):
        validate_shared_paths_job(broken)
