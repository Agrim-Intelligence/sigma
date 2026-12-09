"""#2450: `review.independent: false` resolves to `inline`, but that is the operator's opt-out of PROOF, not a fact that
the maker reviewed its own work. The wording must say "not proved independent" for that route and keep "reviewed inline
by the maker" for a host that simply cannot spawn a reviewer. The #2049 merge hold and what counts as proof are
unchanged (tests/test_phase_record_gate.py and the independent-review tests own those)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_phase_record_gate as g  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "skills" / "sigma-loop" / "scripts"))
import reviewer  # noqa: E402


def _cfg(p, review):
    import json
    f = p / ".sdlc/config.json"
    c = json.loads(f.read_text())
    c["review"] = review
    f.write_text(json.dumps(c))


def test_resolver_reason_for_opt_out_says_not_proved_not_inline_by_maker(tmp_path):
    p = g._project(tmp_path)
    _cfg(p, {"independent": False})
    r = reviewer.resolve(str(p / ".sdlc"), env={})
    assert r["mechanism"] == "inline"                # the route is unchanged: the merge hold keys on it
    assert "not proved independent" in r["reason"] and "operator opted out" in r["reason"], r["reason"]


def test_done_warning_for_opt_out_does_not_claim_the_maker_reviewed(tmp_path):
    p = g._project(tmp_path)
    _cfg(p, {"independent": False})
    g.full_run(p)
    r = g.done(p)
    assert r.returncode == 0, r.stderr
    assert "not proved independent" in r.stderr
    assert "INLINE" not in r.stderr and "by the maker" not in r.stderr, r.stderr


def test_done_warning_on_a_host_that_cannot_spawn_still_says_inline_by_the_maker(tmp_path):
    p = g._project(tmp_path)
    g.full_run(p)                                    # no host marker, independent not false: genuinely inline
    r = g.done(p)
    assert "INLINE" in r.stderr and "reviewed inline by the maker" in r.stderr, r.stderr
