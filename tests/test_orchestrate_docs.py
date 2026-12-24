"""Pure move from tests/test_orchestrate_docs.py at 4042e97 (#2224 amendment 2): the guard nodes (pass at base); test bodies byte-identical.

The sigma-orchestrate skill, its references and docs/orchestrate.md stay consistent (#2145).
"""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
SKILL_DIR = ROOT / "skills" / "sigma-orchestrate"
SKILL = SKILL_DIR / "SKILL.md"
DOC = ROOT / "docs" / "orchestrate.md"
FILES = [SKILL, DOC] + sorted((SKILL_DIR / "references").glob("*.md"))
ARGS = ("--max-seats", "--name", "--where", "--model", "--max-opus", "--no-merge", "--dry-run", "--yes")
DECISION_OPEN = "Standing decision by the person who started this batch"


def _text(path):
    return path.read_text(encoding="utf-8")


def test_frontmatter_names_the_skill_and_its_scripts_grant():
    head = _text(SKILL).split("---")[1]
    assert re.search(r"^name: sigma-orchestrate$", head, re.M)
    assert re.search(r"^description: .+/sigma-orchestrate\.$", head, re.M)
    assert "Bash(python3 *)" in head


def test_every_argument_is_in_the_skill_and_the_docs():
    for arg in ARGS:
        assert arg in _text(SKILL), arg
        assert arg in _text(DOC), arg


def test_host_agnostic():
    """No hook is load-bearing: the contract's own banned words stay out of the skill and its docs."""
    for path in FILES:
        text = _text(path)
        for word in ("PreToolUse", "PostToolUse", ".mdc", "hook", "Hook"):
            assert word not in text, f"{path.name} names {word}"


def test_every_kit_script_it_names_exists():
    scripts = ROOT / "skills" / "sigma-loop" / "scripts"
    named = set()
    for path in FILES:
        named |= set(re.findall(r"sigma-loop/scripts/(\w+\.py)", _text(path)))
    assert {"promote.py", "deps.py", "goal_cost.py", "unpark.py", "handoff.py", "loop.py", "dag.py"} <= named
    for name in named:
        assert (scripts / name).is_file(), name


def test_run_md_says_the_last_marker_line_of_the_approve():
    run = _text(SKILL_DIR / "references" / "run.md")
    assert "last marker line of the latest trusted approve" in run
    assert "first line of the latest trusted approve" not in run


# ---- the goal environment (#2530) -----------------------------------------------------------------------------
LAUNCH = SKILL_DIR / "references" / "launch.md"
KEY = "orchestrate.goal_environment_id"


def _flat(path):
    return " ".join(_text(path).split())


def _paragraph(start):
    return " ".join(next(p for p in _text(LAUNCH).split("\n\n") if p.startswith(start)).split())


def test_launch_md_passes_the_goal_environment_on_every_cloud_launch():
    text = _flat(LAUNCH)
    assert f"Every cloud goal launch passes `{KEY}` explicitly." in text
    assert "A start call with no environment inherits the caller's" in text
    assert "lowered compaction limit, stop and ask" in text


def test_launch_md_never_retries_without_an_environment():
    assert "never retry without an environment" in _flat(LAUNCH)


def test_the_remote_session_and_manual_launchers_name_the_goal_environment():
    assert KEY in _paragraph("**2. A remote-session tool**")
    assert KEY in _paragraph("**4. The person.**")


def test_the_skill_shows_the_goal_environment_line_at_every_control_level():
    assert "at every control level: show the `goal environment:` line" in _flat(SKILL)


def test_the_docs_explain_the_supervisor_environment():
    text = _flat(DOC)
    for need in (KEY, "autoCompactWindow", "367,000", "165,600", "before any `exit 0`",
                 "one supervisor per batch", "No saving is claimed"):
        assert need in text, need


def test_the_configuration_page_lists_the_key():
    assert f"| `{KEY}` |" in _text(ROOT / "docs" / "configuration.md")
