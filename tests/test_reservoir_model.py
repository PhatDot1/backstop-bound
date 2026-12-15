"""Arithmetic of the empirical section (scripts/reservoir/rv_model.py) on
synthetic data: margin ratio, depth and cap proxy, book walk, episodes,
rank correlation, bootstrap and the classification criteria."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "reservoir"))
import rv_model as M  # noqa: E402


def test_observed_margin_ratio_sign():
    # a long is liquidated at mark 100 and handed over at 99: the vault enters 1 % better than the mark
    assert M.s_obs(+1, 100.0, 99.0) == pytest.approx(0.01)
    # a short handed over at 101
    assert M.s_obs(-1, 100.0, 101.0) == pytest.approx(0.01)
    assert M.s_obs(+1, 100.0, 100.5) < 0
    assert M.backstop_threshold(40) == pytest.approx(1 / 120)


def linear_side(mid, D, d_max, levels, bid=True):
    """Levels of a linear book: cumulative notional 2 D delta."""
    px, sz = [], []
    for k in range(1, levels + 1):
        delta = d_max * k / levels
        p = mid * (1 - delta) if bid else mid * (1 + delta)
        px.append(p)
        sz.append(2 * D * d_max / levels / p)
    return px, sz


def test_depth_and_cap_of_a_linear_book():
    D, mid, d_max = 5e6, 100.0, 0.02
    px, sz = linear_side(mid, D, d_max, 2000)
    v, dm, d_hat = M.depth(px, sz, mid)
    assert v == pytest.approx(2 * D * d_max) and dm == pytest.approx(d_max)
    assert d_hat == pytest.approx(D, rel=1e-9)
    assert M.k_lin(0.01, d_hat) == pytest.approx(4 * 0.01 * D)
    # selling N at once into a linear book costs N / (4 D) on average: at N = K_lin that is s
    s = 0.005
    n = M.k_lin(s, d_hat)
    slip = M.walk_slippage(n / mid, px, sz, mid)
    assert slip == pytest.approx(s, rel=2e-2)
    assert M.ratio_to_cap(n, s, d_hat) == pytest.approx(1.0)
    assert M.ratio_to_cap(n, 0.0, d_hat) == float("inf") and M.ratio_to_cap(n, -0.01, d_hat) == float("inf")


def test_walk_slippage():
    px, sz = [99.0, 98.0], [1.0, 1.0]
    assert M.walk_slippage(1.0, px, sz, 100.0) == pytest.approx(0.01)
    assert M.walk_slippage(2.0, px, sz, 100.0) == pytest.approx(0.015)
    assert M.walk_slippage(2.5, px, sz, 100.0) is None          # the visible levels do not hold it
    assert M.walk_slippage(1.0, [101.0], [5.0], 100.0) == pytest.approx(0.01)   # asks


def fill(ts, addr, side, size, price, start, pnl=0.0, takeover=False, mark=None, event=None, direction="Close Long", crossed=True):
    return {"ts": ts, "address": addr, "side": side, "size": size, "price": price, "start_position": start,
            "realized_pnl": pnl, "fee": 0.0, "direction": direction, "takeover": takeover, "mark": mark,
            "event_id": event, "crossed": crossed}


def test_episode_of_one_takeover_closed_in_two_fills():
    rows = [fill(0, "v", "buy", 10, 99.0, 0, takeover=True, mark=100.0, event=1, direction="Liquidated Cross Long"),
            fill(30, "v", "sell", 6, 99.5, 10, pnl=3.0), fill(7200, "v", "sell", 4, 98.0, 4, pnl=-4.0)]
    eps, tally = M.build_episodes(rows, "x", "C")
    assert len(eps) == 1 and tally["rows_outside_episodes"] == 0
    e = eps[0]
    assert e.closed and e.takeovers == 1 and e.direction == 1 and e.events == [1]
    assert e.n_usd == pytest.approx(1000.0) and e.s == pytest.approx(0.01)
    assert e.result == pytest.approx(-1.0) and e.loss_rate == pytest.approx(0.001)
    assert e.close_vwap == pytest.approx((6 * 99.5 + 4 * 98.0) / 10)
    assert e.close_within == {"1m": 6, "1h": 6, "24h": 10}
    assert e.end - e.start == 7200


def test_episode_identity_loss_is_size_times_move_beyond_entry():
    # Theorem 1 as arithmetic: entry 99 (mark 100, s = 1 %), exit 97: loss = N (delta - s) with delta = 3 %
    q, p_m, p_e, p_x = 10.0, 100.0, 99.0, 97.0
    rows = [fill(0, "v", "buy", q, p_e, 0, takeover=True, mark=p_m, event=1),
            fill(10, "v", "sell", q, p_x, q, pnl=q * (p_x - p_e))]
    e = M.build_episodes(rows, "x", "C")[0][0]
    n, delta, s = q * p_m, (p_m - p_x) / p_m, e.s
    assert -e.result == pytest.approx(n * (delta - s))


def test_episodes_across_two_vault_addresses_and_netting():
    rows = [fill(0, "a", "sell", 5, 101.0, 0, takeover=True, mark=100.0, event=1),      # inherited short
            fill(1, "b", "sell", 5, 102.0, 0, takeover=True, mark=100.5, event=2),
            fill(50, "a", "buy", 5, 100.0, -5, pnl=5.0),
            fill(60, "b", "buy", 5, 100.0, -5, pnl=10.0, direction="Net Child Vaults", crossed=False),
            fill(100, "a", "buy", 3, 50.0, 0, takeover=True, mark=51.0, event=3),      # a second, open episode
            ]
    eps, _ = M.build_episodes(rows, "x", "C")
    assert [e.closed for e in eps] == [True, False]
    e = eps[0]
    assert e.takeovers == 2 and e.direction == -1 and e.peak == 10 and e.result == pytest.approx(15.0)
    assert e.margin_usd == pytest.approx(5 * 1.0 + 5 * 1.5)
    assert set(e.close_by_label) == {"Close Long (taker)", "Net Child Vaults (maker)"}


def test_positions_that_are_not_episodes_are_left_out():
    rows = [fill(0, "v", "sell", 2, 100.0, 7, pnl=1.0),                                 # a position older than the data
            fill(5, "v", "buy", 1, 99.0, 5, takeover=True, mark=100.0, event=1),        # takeover while not flat
            fill(9, "v", "sell", 6, 100.0, 6, pnl=2.0),
            fill(20, "v", "buy", 1, 100.0, 0),                                          # opened without a takeover
            fill(21, "v", "sell", 1, 100.0, 1),
            fill(30, "v", "buy", 4, 99.0, 0, takeover=True, mark=100.0, event=2),
            fill(31, "v", "sell", 4, 99.5, 4, pnl=2.0)]
    eps, tally = M.build_episodes(rows, "x", "C")
    assert len(eps) == 2 and [e.clean for e in eps] == [False, True]
    assert eps[0].residual == 5 and eps[0].events == [1]
    assert eps[1].events == [2] and eps[1].result == pytest.approx(2.0)
    assert tally["rows_outside_episodes"] == 3 and tally["pnl_outside_episodes"] == pytest.approx(1.0)
    # the rule of the first run: nothing until the position is exactly zero
    eps, tally = M.build_episodes_first_run(rows, "x", "C")
    assert len(eps) == 1 and eps[0].events == [2] and eps[0].result == pytest.approx(2.0)
    assert tally["open_at_start"] and tally["non_takeover_openings"] == 1
    assert tally["rows_outside_episodes"] == 5 and tally["pnl_outside_episodes"] == pytest.approx(3.0)


def test_a_small_residual_does_not_hide_an_episode():
    rows = [fill(0, "v", "sell", 1, 100.0, 1.5),                                        # dust left from before the data
            fill(5, "v", "buy", 100, 99.0, 0.5, takeover=True, mark=100.0, event=1),
            fill(9, "v", "sell", 100, 98.0, 100.5, pnl=-100.0)]
    eps, _ = M.build_episodes(rows, "x", "C")
    assert len(eps) == 1 and eps[0].closed and eps[0].clean and eps[0].result == pytest.approx(-100.0)
    assert M.build_episodes_first_run(rows, "x", "C")[0] == []


def test_episode_closes_within_one_per_cent_of_its_peak():
    rows = [fill(0, "v", "buy", 100, 99.0, 0, takeover=True, mark=100.0, event=1),
            fill(1, "v", "sell", 99.5, 99.0, 100)]
    e = M.build_episodes(rows, "x", "C")[0][0]
    assert e.closed


def test_rank_correlation_and_quantiles():
    assert M.spearman([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1.0)
    assert M.spearman([1, 2, 3, 4], [4, 3, 2, 1]) == pytest.approx(-1.0)
    assert M.spearman([1, 2, 3, 4], [1, 1, 1, 1]) is None
    assert M.ranks([10, 20, 20, 30]) == [1.0, 2.5, 2.5, 4.0]
    assert M.quantiles([1, 2, 3, 4, 5], (0.0, 0.5, 1.0)) == [1, 3, 5]
    assert M.quantiles([], (0.5,)) == [None]


def test_share_difference_and_bootstrap():
    groups = [(f"d{i // 10}", i % 2 == 0, (i % 2 == 0 and i % 4 == 0) or (i % 2 == 1 and i % 10 == 1)) for i in range(400)]
    r = M.share_difference(groups, n_boot=500)
    assert r["above"] == 200 and r["at_or_below"] == 200
    assert r["share_lost_above"] == pytest.approx(0.5) and r["share_lost_at_or_below"] == pytest.approx(0.2)
    assert r["difference"] == pytest.approx(0.3)
    assert r["ci95"][0] < 0.3 < r["ci95"][1] and r["ci95"][0] > 0
    assert M.share_difference(groups, n_boot=500) == r             # fixed seed


def test_criteria():
    assert M.c1_large(60_000, 1e6) and not M.c1_large(40_000, 1e6) and not M.c1_large(60_000, 1e8)
    assert not M.c1_large(60_000, None)
    # inherited long, mark 100, s = 1 %: needs a low at or below 97 (3 % floor)
    assert M.c2_kept_going(+1, 100.0, 0.01, 96.9) and not M.c2_kept_going(+1, 100.0, 0.01, 97.5)
    # s = 4 %: needs 8 %
    assert M.c2_kept_going(-1, 100.0, 0.04, 108.5) and not M.c2_kept_going(-1, 100.0, 0.04, 107.0)
    assert not M.c2_kept_going(+1, 100.0, 0.01, None)
    assert M.classify([True] * 5, 1) == "manipulation-shaped"
    assert M.classify([True, True, True, True, False], 9) == "ordinary cascade"
    assert M.classify([False] * 5, 2) == "other"


def test_event_class():
    assert M.event_class(True, "vault", False) == "vault_takeover"
    assert M.event_class(True, "adl", False) == "adl_settled"
    assert M.event_class(True, "adl", True) == "vault_position_deleveraged"
    assert M.event_class(False, "vault", False) == "builder_liquidator_takeover"
    assert M.event_class(False, "adl", False) == "builder_adl_settled"
    assert set(M.CLASSES) == {M.event_class(a, b, c) for a in (True, False) for b in ("vault", "adl") for c in (True, False)}


def test_c4_fresh_share():
    assert M.c4_fresh_share(1, 100.0, 0.0) == 1.0
    assert M.c4_fresh_share(1, 100.0, 30.0) == pytest.approx(0.7)
    assert M.c4_fresh_share(1, 100.0, 250.0) == 0.0
    assert M.c4_fresh_share(1, 100.0, -50.0) == 1.0          # was short, turned long
    assert M.c4_fresh_share(-1, -100.0, -10.0) == pytest.approx(0.9)
    assert M.c4_fresh_share(1, 0.0, 0.0) == 0.0


def test_c5_winners():
    # the five largest openers hold 60 % of q and won
    met, size, pnl = M.c5_winners([(20, 5.0), (20, -1.0), (20, 3.0), (1, 100.0)], 100.0)
    assert met and size == 61 and pnl == 107.0
    # the largest openers lost, but winners alone still opened half
    met, size, pnl = M.c5_winners([(40, -50.0), (30, 1.0), (25, 1.0), (1, -1.0), (1, -1.0), (1, -1.0)], 100.0)
    assert met and size == 55 and pnl == 2.0
    # not enough size
    assert not M.c5_winners([(10, 5.0), (10, 5.0)], 100.0)[0]
    # enough size, nobody won
    assert not M.c5_winners([(60, -5.0), (10, 0.0)], 100.0)[0]
    # accounts that closed (negative opened size) do not count
    assert not M.c5_winners([(-80, 50.0)], 100.0)[0]
    # more than five accounts are needed: not met
    assert not M.c5_winners([(9, 1.0)] * 10, 100.0)[0]


def test_chain_order_restores_the_order_of_fills_in_one_block():
    # a position of 10 closed by three fills that arrive out of order
    rows = [fill(7, "v", "sell", 3, 100.0, 3), fill(7, "v", "sell", 5, 100.0, 10), fill(7, "v", "sell", 2, 100.0, 5)]
    assert [r["start_position"] for r in M.chain_order(rows)] == [10, 5, 3]
    # rows that do not link are returned as given
    loose = [fill(7, "v", "sell", 1, 100.0, 9), fill(7, "v", "sell", 1, 100.0, 4)]
    assert M.chain_order(loose) == loose
    # in an episode: without the ordering the episode would close on the first row and lose the rest
    take = fill(0, "v", "buy", 10, 99.0, 0, takeover=True, mark=100.0, event=1)
    for r, pnl in zip(rows, (-3.0, -5.0, -2.0)):
        r["realized_pnl"] = pnl
    eps, _ = M.build_episodes(M.in_position_order([take] + rows), "x", "C")
    assert len(eps) == 1 and eps[0].closed and eps[0].result == pytest.approx(-10.0)
    assert M.build_episodes([take] + rows, "x", "C")[0][0].result == pytest.approx(-3.0)
