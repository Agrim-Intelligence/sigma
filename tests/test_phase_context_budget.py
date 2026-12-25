"""#262 — deterministic instruction-budget measurement and its ratchets.

The negative controls deliberately alter a copied budget record or the real, isolated worktree
fixture.  A clean-report assertion alone would pass if `running.md` were never counted.
"""
import importlib.util
import json
import pathlib
import re
import shutil
import subprocess
import sys

import pytest


ROOT = pathlib.Path(__file__).resolve().parent.parent
MODULE = ROOT / "evals" / "phase_context_budget.py"
BUDGET = ROOT / "evals" / "phase_context_budget.json"


def _load():
    spec = importlib.util.spec_from_file_location("phase_context_budget", MODULE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _budget_copy(tmp_path):
    target = tmp_path / "budget.json"
    target.write_text(BUDGET.read_text(encoding="utf-8"), encoding="utf-8")
    return target


def test_every_required_phase_has_a_visible_measurement_and_review_briefs_use_hello_sdlc():
    budget = _load()
    measured = budget.measure_all(ROOT)
    assert set(measured) == {
        "orchestrator", "land-session", "goal-slot", "research", "plan", "plan-review", "implement",
        "review-pre-pr", "review-post-pr", "retro",
    }
    assert all(row["words"] > 0 and row["est_tokens"] > 0 for row in measured.values())
    assert "skills/sigma-loop/references/running.md" in measured["orchestrator"]["files"]
    assert "skills/sigma-loop/references/selection.md" in measured["orchestrator"]["files"]
    assert "skills/sigma-loop/references/running.md" in measured["goal-slot"]["files"]
    assert "skills/sigma-review/references/axes.md" in measured["review-pre-pr"]["files"]
    assert "skills/sigma-review/references/axes.md" in measured["review-post-pr"]["files"]
    assert any(path.startswith("rendered:review_context.py --for plan-review")
               for path in measured["plan-review"]["files"])
    assert any(path.startswith("rendered:review_context.py --for code-review")
               for path in measured["review-pre-pr"]["files"])
    assert any(path.startswith("rendered:review_context.py --for pr-review")
               for path in measured["review-post-pr"]["files"])


def test_review_fixture_measurement_is_stable_and_contains_the_goal_and_real_brief_content():
    budget = _load()
    first = budget.measure_all(ROOT)
    second = budget.measure_all(ROOT)
    assert first == second
    payload = budget._review_brief(ROOT, "plan-review")
    assert "Add an exclamation" in payload
    assert "Independent review brief - plan-review" in payload
    assert str(ROOT) not in payload


def test_omitting_a_documented_phase_input_turns_the_committed_ratchet_red(monkeypatch):
    """A shorter map cannot silently pass by making the current ceiling look generous."""
    budget = _load()
    original = budget.PHASES["review-pre-pr"]
    monkeypatch.setitem(budget.PHASES, "review-pre-pr", {
        **original,
        "files": tuple(path for path in original["files"] if not path.endswith("axes.md")),
    })
    findings = budget.findings(ROOT, BUDGET)
    assert any("review-pre-pr: ceiling words" in item and "more than 5%" in item
               for item in findings), findings


def test_committed_budget_is_fresh_and_the_documented_command_prints_measurement_metadata():
    budget = _load()
    findings = budget.findings(ROOT, BUDGET)
    assert findings == [], findings
    result = subprocess.run([sys.executable, str(MODULE)], cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "measurement date:" in result.stdout
    assert "measurement commit:" in result.stdout
    assert "orchestrator" in result.stdout


def test_a_ceiling_more_than_five_percent_above_measurement_fails(tmp_path):
    budget = _load()
    copied = _budget_copy(tmp_path)
    data = json.loads(copied.read_text(encoding="utf-8"))
    data["phases"]["research"]["ceiling"]["words"] = 10**9
    copied.write_text(json.dumps(data), encoding="utf-8")
    findings = budget.findings(ROOT, copied)
    assert any("research: ceiling words" in item and "more than 5%" in item for item in findings)


def test_a_measurement_above_the_committed_ceiling_fails(tmp_path):
    budget = _load()
    copied = _budget_copy(tmp_path)
    data = json.loads(copied.read_text(encoding="utf-8"))
    data["phases"]["research"]["ceiling"]["words"] = 0
    copied.write_text(json.dumps(data), encoding="utf-8")
    findings = budget.findings(ROOT, copied)
    assert any("research: measured words" in item and "exceeds ceiling" in item for item in findings)


def test_documented_gate_turns_red_for_a_planted_500_word_running_reference(tmp_path):
    """The exact documented gesture catches a real added instruction, run on a COPY of the tree.

    It used to plant the words in the tracked `running.md` itself and restore it afterwards, so a second test
    process, or a kill mid-test, saw (or kept) the planted text: verify's flake check, which runs the planned
    files two at a time, failed `test_committed_budget_is_fresh` and the regression-mutator gate test (#2225)."""
    copy = tmp_path / "tree"
    for d in ("skills", "evals", "examples"):
        shutil.copytree(ROOT / d, copy / d, ignore=shutil.ignore_patterns("__pycache__"))
    running = copy / "skills" / "sigma-loop" / "references" / "running.md"
    running.write_text(running.read_text(encoding="utf-8") + "\n\n" + ("planted-budget-word " * 500), encoding="utf-8")
    result = subprocess.run([sys.executable, str(copy / "evals" / "phase_context_budget.py")], cwd=copy,
                            capture_output=True, text=True)
    assert result.returncode == 1
    assert "orchestrator: measured words" in result.stdout
    assert "goal-slot: measured words" in result.stdout
    assert "land-session: measured words" in result.stdout


LOOP = "skills/sigma-loop/"
LOOP_REFS = tuple(LOOP + "references/%s.md" % n for n in ("picking", "running", "progress", "filing", "landing"))


def test_the_session_roles_count_exactly_these_files():
    """AC-2 and AC-3. Exact tuples: a file added to or dropped from a role is a reviewed edit here."""
    result = subprocess.run([sys.executable, str(MODULE), "--json"], cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    phases = json.loads(result.stdout)["phases"]
    assert "land-session" in phases, sorted(phases)
    assert phases["land-session"]["files"] == [
        "skills/sigma-goal/SKILL.md", "skills/sigma-goal/references/land.md", LOOP + "SKILL.md", *LOOP_REFS]
    assert phases["goal-slot"]["files"] == [LOOP + "SKILL.md", *LOOP_REFS, LOOP + "references/stopping.md"]


#: A markdown link target or a backticked path ending in `.md`.
_MENTION = re.compile(r"\]\(\s*([^)\s#]+\.md)(?:#[^)\s]*)?\s*\)|`([^`\s]+\.md)`")


def _unaccounted_references(root, definition):
    """[(file, mention, why)] for every `references/` mention in a role's counted files that is neither
    counted nor on its conditional list, or that resolves nowhere."""
    listed = set(definition["files"]) | set(definition.get("conditional", {}))
    out = []
    for rel in definition["files"]:
        source = root / rel
        skill = root.joinpath(*pathlib.PurePosixPath(rel).parts[:2])
        for match in _MENTION.finditer(source.read_text(encoding="utf-8")):
            mention = match.group(1) or match.group(2)
            if "<" in mention or mention.startswith(("http://", "https://")):
                continue
            spelled = mention.replace("${CLAUDE_SKILL_DIR}", str(skill))
            target = next((p.resolve() for p in (source.parent / spelled, skill / spelled, root / spelled)
                           if p.is_file()), None)
            if target is None:
                if "references/" in mention:
                    out.append((rel, mention, "resolves nowhere"))
                continue
            if target.parent.name != "references" and "references" not in target.relative_to(root.resolve()).parts:
                continue
            if target.relative_to(root.resolve()).as_posix() not in listed:
                out.append((rel, mention, "neither counted nor conditional"))
    return out


def test_every_reference_a_session_role_mentions_is_counted_or_conditional_with_a_reason():
    budget = _load()
    for role in ("land-session", "goal-slot"):
        definition = budget.PHASES.get(role)
        assert definition is not None, "no %s role is measured" % role
        assert _unaccounted_references(ROOT, definition) == [], role
        for path, reason in definition["conditional"].items():
            assert (ROOT / path).is_file(), (role, path)
            assert reason.strip(), (role, path)
            assert path not in definition["files"], (role, path)


def test_the_reference_check_sees_a_planted_skill_relative_mention_and_a_broken_one(tmp_path):
    budget = _load()
    copy = tmp_path / "tree"
    shutil.copytree(ROOT / "skills", copy / "skills", ignore=shutil.ignore_patterns("__pycache__"))
    (copy / "skills/sigma-loop/references/planted.md").write_text("planted\n", encoding="utf-8")
    running = copy / "skills/sigma-loop/references/running.md"
    running.write_text(running.read_text(encoding="utf-8")
                       + "\nRead `references/planted.md`, then `references/absent.md`.\n", encoding="utf-8")
    found = _unaccounted_references(copy, budget.PHASES["goal-slot"])
    assert [(mention, why) for _, mention, why in found] == [
        ("references/planted.md", "neither counted nor conditional"),
        ("references/absent.md", "resolves nowhere")]


def test_dropping_landing_from_the_goal_slot_fails_both_the_ratchet_and_the_reference_check(monkeypatch):
    budget = _load()
    original = budget.PHASES["goal-slot"]
    shorter = {**original, "files": tuple(p for p in original["files"] if not p.endswith("landing.md"))}
    monkeypatch.setitem(budget.PHASES, "goal-slot", shorter)
    findings = budget.findings(ROOT, BUDGET)
    assert any("goal-slot: ceiling words" in item and "more than 5%" in item for item in findings), findings
    assert any(mention.endswith("landing.md") for _, mention, _ in _unaccounted_references(ROOT, shorter))


def _ratio_tree(tmp_path, models):
    tree = tmp_path / "tree"
    for name in ("skills", "evals", "examples"):
        shutil.copytree(ROOT / name, tree / name, ignore=shutil.ignore_patterns("__pycache__", "token_ratios.json"))
    if models is not None:
        (tree / "evals/token_ratios.json").write_text(json.dumps({"models": models}), encoding="utf-8")
    return tree


def _run(tree, *args):
    result = subprocess.run([sys.executable, str(tree / "evals/phase_context_budget.py"), *args],
                            cwd=tree, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


def test_table_and_json_carry_a_second_estimate_from_the_lowest_claude_ratio(tmp_path):
    tree = _ratio_tree(tmp_path, {
        "claude-high": {"chars_per_token": 3.0, "samples": 40, "provisional": False},
        "claude-low": {"chars_per_token": 2.0, "samples": 3, "provisional": True},
        "claude-none": {"chars_per_token": None, "samples": 0, "provisional": True},
        "other-lower": {"chars_per_token": 1.0, "samples": 40, "provisional": False},
    })
    data = json.loads(_run(tree, "--json"))
    assert data.get("measured_ratio") == {"model": "claude-low", "chars_per_token": 2.0,
                                      "samples": 3, "provisional": True}
    for row in data["phases"].values():
        assert abs(row["est_tokens_measured"] - 2 * row["est_tokens"]) <= 2
    table = _run(tree, "--table")
    assert "measured-tokens" in table
    assert "claude-low" in table and "2.0 chars/token" in table and "3 samples" in table and "provisional" in table
    assert str(data["phases"]["retro"]["est_tokens_measured"]) in table


@pytest.mark.parametrize("models", [None, {}, {"claude-none": {"chars_per_token": None}},
                                    {"other": {"chars_per_token": 2.0}}])
def test_the_second_estimate_says_unmeasured_and_never_falls_back_to_four(tmp_path, models):
    tree = _ratio_tree(tmp_path, models)
    data = json.loads(_run(tree, "--json"))
    assert "measured_ratio" in data and data["measured_ratio"] is None, sorted(data)
    assert {row["est_tokens_measured"] for row in data["phases"].values()} == {"unmeasured"}
    assert _run(tree, "--table").count("unmeasured") >= len(data["phases"])
