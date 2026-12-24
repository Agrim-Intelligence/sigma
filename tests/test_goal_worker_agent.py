"""#2532: the goal-slot agent definition asks for a one-hour prompt cache, and only it does.

`experimental.cacheTtl: 1h` is what makes Claude Code write a subagent's cache with a one-hour TTL.
One-hour writes cost more, so no other shipped definition may carry it.
"""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
AGENTS = ROOT / "agents"
DEFINITION = AGENTS / "goal-worker.md"


def _frontmatter(path=DEFINITION):
    parts = path.read_text(encoding="utf-8").split("\n---\n", 1)
    assert parts[0].startswith("---\n") and len(parts) == 2, "no frontmatter"
    return parts[0][4:] + "\n"


def _top_level(key):
    return re.search(rf"^{key}[ \t]*:[ \t]*(.*)$", _frontmatter(), re.M)


def _one_hour(directory):
    return sorted(p.name for p in directory.glob("*.md")
                  if re.search(r"cacheTtl[ \t]*:[ \t]*['\"]?1h", p.read_text(encoding="utf-8")))


def test_name_and_description():
    assert _top_level("name").group(1) == "goal-worker"
    assert _top_level("description").group(1).strip()


def test_one_hour_cache_is_nested_under_experimental():
    assert re.search(r"^experimental:\n  cacheTtl: 1h$", _frontmatter(), re.M)


def test_no_top_level_cache_ttl():
    assert not _top_level("cacheTtl")


def test_every_tool_is_inherited():
    assert not _top_level("tools")
    assert not _top_level("disallowedTools")


def test_model_is_inherited():
    model = _top_level("model")
    assert model is None or model.group(1) == "inherit"


def test_no_keys_a_plugin_agent_ignores():
    for key in ("hooks", "mcpServers", "permissionMode"):
        assert not _top_level(key), key


def test_only_the_goal_worker_asks_for_one_hour():
    assert _one_hour(AGENTS) == ["goal-worker.md"]


def test_the_one_hour_scan_sees_a_second_definition(tmp_path):
    """No phase definition exists today, so the scan's red control is planted here."""
    (tmp_path / "goal-worker.md").write_text("experimental:\n  cacheTtl: 1h\n", encoding="utf-8")
    (tmp_path / "phase-x.md").write_text("experimental:\n  cacheTtl: 1h\n", encoding="utf-8")
    assert _one_hour(tmp_path) == ["goal-worker.md", "phase-x.md"]
