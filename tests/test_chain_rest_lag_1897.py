"""#1897: a cycle never ends STUCK on members the REST list still shows open but their own issue reads closed.

The label's member list is a REST list that can lag a just-closed issue; the issue read does not. Before a cycle
ends stuck because open members remain, each remaining open-looking member is read itself (one GET each, bounded
by `chain.MAX_CONFIRM_OPEN`); a member read closed counts as closed in that same cycle, and with every member
closed the cycle is `done`, exit 0. A stateful fake `gh` whose LIST lags its ITEM read; no network.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import gqlfake  # noqa: E402
import resource_mode  # noqa: E402,F401
import test_chain_arm as tca  # noqa: E402
import test_chain_asked_up_front as tcau  # noqa: E402
import test_chain_run as tcr  # noqa: E402

NOW = tca.NOW


class LagFake(tcau.Fk):
    """The REST issues LIST still reports every number in `lag` as open; the item read tells the truth."""

    lag = ()

    def __call__(self, args):
        if gqlfake.rest_list_params([str(a) for a in args]) is None or not self.lag:
            return super().__call__(args)
        was = {n: self.by[n]["state"] for n in self.lag}
        for n in self.lag:                          # the list reads the stale index: still open
            self.by[n]["state"] = "open"
        try:
            return super().__call__(args)
        finally:
            for n, st in was.items():
                self.by[n]["state"] = st


def _armed(tmp_path, issues):
    ch = tca._chain()
    base = tca._repo(tmp_path, "alice")
    import json
    cp = pathlib.Path(base) / "config.json"
    cfg = json.loads(cp.read_text())
    cfg["discovery"]["dag"] = {"mode": "off"}
    cp.write_text(json.dumps(cfg))
    fk = LagFake(issues)
    ch.plan(base, 1, run=fk, now=NOW)
    tcau.answer_all(ch, base, fk)
    ch.arm(base, 1, run=fk, now=NOW)
    fk.calls.clear()
    return ch, base, fk


def _chain(n_members):
    # goal 1 waits on 2 (and 3 when asked): all ordinary open goals of one chain
    waits = tuple(range(2, 1 + n_members))
    return [tcau.goal(1, *waits)] + [tcau.goal(k) for k in range(2, 1 + n_members)]


def _drive_to_last(ch, base, fk, nums):
    pick = tcr.FakePick(fk, base, batch=len(nums))
    first = ch.run(base, 1, pick=pick, now=NOW + 1, run=fk)
    assert first["state"] == "running", first
    return pick


def test_a_lagging_list_does_not_end_a_finished_chain_stuck(tmp_path):
    ch, base, fk = _armed(tmp_path, _chain(2))
    pick = _drive_to_last(ch, base, fk, [2])
    tcr._close(fk, 2)
    second = ch.run(base, 1, pick=pick, now=NOW + 2, run=fk)
    assert second["picked"] == [1], second
    tcr._close(fk, 1)
    fk.lag = (1,)                                   # the list still shows #1 open; its own read says closed
    res = ch.run(base, 1, pick=pick, now=NOW + 3, run=fk)
    assert res["state"] == "done" and res["exit"] == 0, res
    assert 1 in res["closed"], res


def test_a_member_really_open_still_ends_stuck_and_only_closed_ones_count(tmp_path):
    ch, base, fk = _armed(tmp_path, _chain(3))
    pick = tcr.FakePick(fk, base, batch=2)
    ch.run(base, 1, pick=pick, now=NOW + 1, run=fk)
    tcr._close(fk, 2)                               # #3 stays open and leased: nothing to claim, truly stuck
    fk.lag = (2,)
    res = ch.run(base, 1, pick=pick, now=NOW + 2, run=fk)
    assert res["state"] == "stuck" and res["exit"] == 3, res
    assert 2 in res["closed"] and 3 not in res["closed"], res


def _closed_this_cycle(ch, tmp_path, cap, monkeypatch):
    """Goal 1 waits on 2, 3 and 4; 2 and 3 are closed but listed open, 4 is really open and leased."""
    ch, base, fk = _armed(tmp_path, _chain(4))
    pick = tcr.FakePick(fk, base, batch=3)
    ch.run(base, 1, pick=pick, now=NOW + 1, run=fk)
    monkeypatch.setattr(ch, "MAX_CONFIRM_OPEN", cap)
    tcr._close(fk, 2, 3)
    fk.lag = (2, 3)
    return ch.run(base, 1, pick=pick, now=NOW + 2, run=fk)["closed"]


def test_the_confirmation_reads_are_bounded(tmp_path, monkeypatch):
    """A cycle re-reads at most `MAX_CONFIRM_OPEN` open-looking members, lowest number first: open members are
    1, 2, 3, 4 and a cap of 2 reads 1 and 2 (confirms 2 only), a cap of 8 reads all four (confirms 2 and 3)."""
    ch = tca._chain()
    assert _closed_this_cycle(ch, tmp_path / "w", 8, monkeypatch) == [2, 3]
    assert _closed_this_cycle(ch, tmp_path / "n", 2, monkeypatch) == [2]
