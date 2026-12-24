"""#2484 AC-2: a record marked `learn: false` changes no reader of the decision store (R-1..R-12).

Each test hand-places marked records in the STORE folder (what a later merge of the outbox would do),
shows the same records UNMARKED do change the reader (positive control), and that `note` changes nothing."""
import datetime
import importlib.util
import itertools
import json
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
S = ROOT / "skills" / "sigma-loop" / "scripts"
T0 = datetime.datetime(2026, 10, 10, 12, 0, 0, tzinfo=datetime.timezone.utc)
KIND, AREA, OPT = "merge_conflict", "docs", "rebase it"
LBL = "run-label"
_SEQ = itertools.count()


def _mod(name, folder=S):
    spec = importlib.util.spec_from_file_location(name, folder / f"{name}.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m


DS, DR, AU, RB, RD, LD = (_mod(n) for n in ("decision_store", "decision_record", "autonomy", "rulebook",
                                              "rule_draft", "label_drain"))


def _cfg():
    return {"rulebook": {"records": {"enabled": True}, "rules": {"enabled": True, "auto_approve": True},
                         "autonomy": {"enabled": True, "owners": ["boss"],
                                      "levels": {"l1_min_answers": 2, "l2_min_answers": 4, "l2_agreement": 0.75,
                                                 "l3_min_answers": 8, "l3_agreement": 0.9,
                                                 "l4_min_answers": 16, "l4_agreement": 0.99}}}}


class World:
    def __init__(self, tmp_path, name):
        self.sd = tmp_path / name / ".sdlc"
        (self.sd / "decisions").mkdir(parents=True)
        self.cfg = _cfg()

    def place(self, n=1, mark=False, **fields):
        """`n` records written by hand into the store folder; `mark` is the value of `learn` (absent if None)."""
        ids = []
        for _ in range(n):
            seq = next(_SEQ)
            rid = "20261001T%06d-%08x" % (seq, seq)
            rec = {"id": rid, "time": "2026-10-01T00:00:00+00:00", "how": "human", "gesture": "unpark",
                   "qkind": KIND, "area": AREA, "choice": OPT, "issue": 7}
            rec.update(fields)
            if mark is not None:
                rec["learn"] = mark
            (self.sd / "decisions" / (rid + ".json")).write_text(json.dumps(rec))
            ids.append(rid)
        return ids

    def watch(self, n=6):
        for _ in range(n):
            AU.record_watch(str(self.sd), KIND, AREA, OPT, OPT, self.cfg, now=T0, machine="m1")

    def note(self, **kw):
        rec = DR.build("agent", 7, kw.pop("qkind", KIND), kw.pop("choice", OPT), "", "autonomous", area=AREA)
        rec.update(kw)
        out = DR.note(str(self.sd), rec)
        assert out["id"], out
        return out["id"]


def check(tmp_path, read, *, n=1, setup=None, empty_is=None, **fields):
    """`read(world)` is the same with marked records and after `note` as with none, and differs unmarked."""
    results = {}
    for name, mark in (("none", "skip"), ("marked", False), ("plain", None)):
        w = World(tmp_path, name)
        if setup:
            setup(w)
        if mark != "skip":
            w.place(n, mark=mark, **fields)
        results[name] = read(w)
        if name == "marked":
            w.note()
            assert read(w) == results["marked"], "note() changed the reader"
    assert results["marked"] == results["none"], results
    assert results["plain"] != results["none"], "positive control: the reader never saw the records"
    if empty_is is not None:
        assert results["none"] == empty_is


def test_a_non_boolean_marker_is_rejected_and_a_true_one_counts(tmp_path):
    w = World(tmp_path, "w")
    for bad in (False, "false", "true", 0, 1, "", []):
        (rid,) = w.place(mark=bad)
        assert DS.get(str(w.sd), rid, w.cfg) is None, bad
    assert DS.list_by(str(w.sd), w.cfg) == []
    w.place(mark=True)
    w.place(mark=None)
    assert len(DS.list_by(str(w.sd), w.cfg)) == 2


def test_the_index_path_filters_too(tmp_path):
    w = World(tmp_path, "w")
    w.place(2, mark=False)
    w.place(mark=None)
    assert DS.reindex(str(w.sd), w.cfg) == {"indexed": 3}
    assert len(DS.list_by(str(w.sd), w.cfg)) == 1


def test_r1_level_and_readout(tmp_path):
    check(tmp_path, lambda w: (AU.level(str(w.sd), KIND, AREA, w.cfg), AU.readout(str(w.sd), w.cfg)), n=4)


def test_r2_evidence_majority_share(tmp_path):
    def base(w):
        w.place(mark=None, choice=OPT)
        w.place(mark=None, choice="start fresh")

    def read(w):
        rows = AU.readout(str(w.sd), w.cfg)["kinds"]
        assert len(rows) == 1
        row = rows[0]
        return row.get("majority_share")
    check(tmp_path, read, n=6, setup=base)


@pytest.mark.parametrize("archived", [False, True])
def test_r3_veto(tmp_path, archived):
    def veto(mark):
        w = World(tmp_path, "%s" % (mark,))
        (rid,) = w.place(mark=mark)
        if archived:
            path = w.sd / "decisions" / (rid + ".json")
            (w.sd / "decisions" / "archive-2026.json").write_text(json.dumps({"records": [json.loads(path.read_text())]}))
            path.unlink()
        return AU.veto(str(w.sd), rid, w.cfg, now=T0, machine="m1")
    assert veto(False) is None
    assert veto(None) is not None
    w = World(tmp_path, "noted")
    assert AU.veto(str(w.sd), w.note(), w.cfg) is None


def test_r4_would_pick(tmp_path):
    check(tmp_path, lambda w: DR._would_pick(str(w.sd), {"qkind": KIND, "area": AREA}, w.cfg), n=3)


def test_r5_answered_park(tmp_path):
    check(tmp_path, lambda w: DR.answered_park(str(w.sd), w.cfg, 7, "c1"), park="c1")


def test_r6_rule_draft_human(tmp_path):
    check(tmp_path, lambda w: list(RD._human(str(w.sd), KIND, AREA, w.cfg).values()), n=3)


def test_r7_list_patterns_and_skipped(tmp_path):
    def read(w):
        return ([(r["qkind"], r["option"]) for r in RD.list_patterns(str(w.sd), w.cfg)],
                RD.skipped(str(w.sd), w.cfg))
    check(tmp_path / "listed", read, n=8, setup=lambda w: w.watch())
    check(tmp_path / "skipped", lambda w: RD.skipped(str(w.sd), w.cfg), n=3, empty_is=[])


def test_r8_auto_approve(tmp_path):
    check(tmp_path, lambda w: len(RD.auto_approve(str(w.sd), w.cfg, T0)), n=3, empty_is=0)


def test_r9_suggest(tmp_path):
    check(tmp_path / "rank", lambda w: RD.suggest(str(w.sd), w.cfg, now=T0), n=3, empty_is=[])

    def base(w):
        w.place(mark=None, time="2026-10-01T00:00:00+00:00")
    check(tmp_path / "hours", lambda w: RD.suggest(str(w.sd), w.cfg, now=T0)[0]["hours"], setup=base,
          time="2026-10-02T00:00:00+00:00", gesture="ack", qkind="needs_decision")


def test_r10_rulebook_acceptance(tmp_path):
    def rule(w):
        RB.propose(str(w.sd), {"qkind": KIND, "area": AREA, "option": OPT, "reason": "x"}, w.cfg,
                   now=datetime.datetime(2026, 9, 1, tzinfo=datetime.timezone.utc))
        rid = RB.load(str(w.sd), w.cfg)[-1]["id"]
        RB.approve(str(w.sd), rid, "boss", w.cfg, now=datetime.datetime(2026, 9, 1, tzinfo=datetime.timezone.utc))
        w.rid = rid
    results = {}
    for name, mark in (("marked", False), ("plain", None)):
        w = World(tmp_path, name)
        rule(w)
        w.place(3, mark=mark, rule_id=w.rid, accepted=True)
        results[name] = [(r["answers"], r["accepted"]) for r in RB.acceptance(str(w.sd), w.cfg)]
        w.note(rule_id=w.rid, how="human", accepted=True)
        assert [(r["answers"], r["accepted"]) for r in RB.acceptance(str(w.sd), w.cfg)] == results[name]
    assert results == {"marked": [(0, 0)], "plain": [(3, 3)]}


Q = {"kind": "label_set", "area": "label-kind:run", "options": ["arm them", "leave them"]}
LABEL = {"qkind": "label_set", "area": "label-kind:run", "choice": "arm them", "answer": "arm them",
         "scope": "label:" + LBL, "qid": "label_set:" + LBL}


def test_r11_label_history_and_recorded(tmp_path):
    check(tmp_path / "history", lambda w: LD._history(str(w.sd), w.cfg, LBL, Q), empty_is="", **LABEL)
    check(tmp_path / "recorded", lambda w: LD._recorded(str(w.sd), w.cfg, LBL), empty_is={}, **LABEL)


def test_r11_label_recommendation_comes_from_rules_not_from_marked_records(tmp_path):
    w = World(tmp_path, "w")
    w.place(20, mark=False, **LABEL)
    w.note(qkind="label_set")
    assert LD._recommend(str(w.sd), w.cfg, Q) is None
    assert RD.auto_approve(str(w.sd), w.cfg, T0) == [] and LD._recommend(str(w.sd), w.cfg, Q) is None


def test_r12_kind_summary_and_doctor(tmp_path):
    check(tmp_path / "summary", lambda w: LD.kind_summary(str(w.sd), w.cfg), n=3, empty_is=[], **LABEL)
    doc = _mod("doctor", ROOT / "skills" / "sigma-doctor" / "scripts")

    def read(w):
        return doc._rulebook_state(w.cfg, str(w.sd))
    check(tmp_path / "doctor", read, n=4)
