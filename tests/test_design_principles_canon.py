"""The design-principles canon and its wiring into the phase skills.

`skills/sigma-plan/references/design-principles.md` is the one home for P1..P11 (block 1); each phase
skill links to it and carries only its own checklist of principle IDs. A later block (GoF patterns,
language internals, concurrency, ...) appends P12.. to the same file. These pins stop one from
silently dropping the canon, a phase's link to it, or the sources file.

Controls run red before this was trusted: delete the `## P7.` heading, strip the canon link from one
phase skill, point a link at a missing file, paste a canon example into a SKILL.md, or cite P99 from
a phase, and the matching test below fails.
"""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
CANON = ROOT / "skills" / "sigma-plan" / "references" / "design-principles.md"
SOURCES = ROOT / "skills" / "sigma-plan" / "references" / "design-principles-sources.md"

#: The seven phases, by the skill that carries each one's checklist. The Goal phase is wired into the
#: skills that WRITE the goal and design (`sigma-goal` only sequences the phases).
PHASE_SKILLS = ("sigma-brainstorm", "sigma-goal-design", "sigma-research", "sigma-plan",
                "sigma-plan-review", "sigma-implement", "sigma-review", "sigma-retro")

#: Block 1 holds P1..P11. A later block raises this; it must never lower it.
BLOCK_1_LAST = 11

LINK = re.compile(r"\]\(([^)\s]*design-principles\.md)\)")


def _text(path):
    return path.read_text(encoding="utf-8")


def _skill(name):
    return ROOT / "skills" / name / "SKILL.md"


def _headings(text):
    return [int(m.group(1)) for m in re.finditer(r"^## P(\d+)\. ", text, re.M)]


def _sections(text):
    parts = re.split(r"^## (P\d+)\. ", text, flags=re.M)
    return {parts[i]: parts[i + 1] for i in range(1, len(parts) - 1, 2)}


def test_canon_has_a_heading_for_every_principle_p1_to_p11():
    ids = _headings(_text(CANON))
    assert ids[:BLOCK_1_LAST] == list(range(1, BLOCK_1_LAST + 1)), ids
    assert ids == sorted(set(ids)), "IDs must be unique and in order so a block appends, never renumbers"


def test_every_principle_has_a_rule_and_a_review_signal_or_do_not_flag():
    for pid, body in _sections(_text(CANON)).items():
        assert "**Rule" in body, f"{pid} has no rule"
        assert "Review signal" in body or "Do not flag" in body, f"{pid} has no review signal"


def test_the_canon_table_has_a_row_for_every_principle():
    text = _text(CANON)
    for n in range(1, BLOCK_1_LAST + 1):
        assert re.search(rf"^\| P{n} \|", text, re.M), f"no table row for P{n}"


def test_the_examples_and_their_distinctions_survive():
    """One distinctive marker per example, so neutralising a domain cannot quietly drop the point."""
    text = _text(CANON)
    for marker in (
        "ChartCoder", "EhrClient", "ChartCodingService",             # P1 violation and fix
        "one feature, two classes",                                   # P1 nuance: not one class per feature
        "discount code", "index, migration or ORM upgrade",
        "SpecialtyRules", "self-registration",                        # P2
        "Square extends Rectangle", "CachedLLMClient",                # P3
        "ChartReader", "Fixing ISP often fixes LSP",                  # P4
        "inversion is not injection",                                 # P5 trap
        "get_physician_note", "payment.capture()",                    # P6
        "calculate_icd_risk_score", "pure functions", "EmailSender",  # P7
        "factory.create().process()", "booking.pay(amount)",          # P8
        "check-then-act",
        "fragile base class", "7 classes for 3",                      # P9
        "INTERVAL '10 minutes'", "is_valid_refund_amount",            # P10 DRY A and B
        "If one copy changes, must the other change too?",            # the decision test, verbatim
        "wrong abstraction", "Rule of Three", "Redis key", "YAGNI vs OCP",
        "ChartFetcherConfigBuilder", "pull complexity downwards",     # P11
    ):
        assert marker.lower() in text.lower(), f"canon lost: {marker}"


def test_canon_states_the_precision_and_legacy_rules():
    text = _text(CANON)
    assert "sdlc:followup" in text and "nit" in text
    assert "zones.py" in text and "sprout-or-wrap" in text


def test_every_phase_skill_links_to_a_canon_that_exists():
    for name in PHASE_SKILLS:
        skill = _skill(name)
        links = LINK.findall(_text(skill))
        assert links, f"{name} does not link to design-principles.md"
        for link in links:
            assert (skill.parent / link).resolve() == CANON.resolve(), (name, link)


def test_each_phase_carries_a_checklist_of_principle_ids_next_to_its_link():
    n_max = len(_headings(_text(CANON)))
    for name in PHASE_SKILLS:
        text = _text(_skill(name))
        m = LINK.search(text)
        window = text[max(0, m.start() - 700): m.end() + 900]
        cited = {int(x) for x in re.findall(r"\bP(\d+)\b", window)}
        assert cited, f"{name} links the canon but cites no principle ID near the link"
        assert cited <= set(range(1, n_max + 1)), f"{name} cites an ID the canon does not define: {cited}"


def test_no_principle_text_is_restated_in_a_phase_skill():
    """One home per principle: the intent and worked examples live in the canon only."""
    for name in PHASE_SKILLS:
        low = _text(_skill(name)).lower()
        for example in ("chartcoder", "square extends rectangle", "fragile base class",
                        "is_valid_refund_amount", "chartfetcherconfigbuilder",
                        "if one copy changes, must the other change too"):
            assert example not in low, f"{name} restates canon text: {example}"


def test_sources_file_exists_lists_the_works_and_is_linked_from_the_canon():
    src = _text(SOURCES)
    for work in ("Agile Software Development", "Clean Architecture", "A Behavioral Notion of Subtyping",
                 "Law of Demeter", "TellDontAsk", "Design Patterns", "The Pragmatic Programmer",
                 "The Wrong Abstraction", "Rule of Three", "YAGNI", "A Philosophy of Software Design",
                 "Structured Design"):
        assert work in src, f"sources lost: {work}"
    assert "design-principles-sources.md" in _text(CANON)


def test_review_axes_carry_the_dry_caveat_ask_then_act_and_the_guards():
    axes = _text(ROOT / "skills" / "sigma-review" / "references" / "axes.md")
    assert "same knowledge" in axes and "premature abstraction" in axes      # axis 6, DRY caveat
    for pid in ("P1", "P3", "P4", "P5", "P7", "P9", "P11"):                  # axis 6, principle findings
        assert pid in axes, pid
    assert "check-then-act" in axes and "P8" in axes                         # axis 2
    review = _text(_skill("sigma-review")).lower()
    for guard in ("factory, builder or fluent chain", "logic class and its repository",
                  "different rules", "single-implementation interface"):
        assert guard in review, f"never-report list lost: {guard}"
