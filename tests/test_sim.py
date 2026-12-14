"""The discrete-event simulator reproduces the closed forms.

The simulator matches orders level by level and tracks every account's cash;
the closed forms are evaluated from an independent cost function
(``Book.round_trip_cost``). Agreement of the two is the numerical validation
of Theorems 1-4.
"""

import random

import pytest
from hypothesis import given, settings, strategies as st

from backstop_bound import model as M
from backstop_bound.book import Book, linear_book
from backstop_bound.sim import PerpParams, run_attack

W3 = {"a": 1.0, "b": 1.0, "c": 1.0}


def hl_params(max_lev=3, **kw):
    return PerpParams(maintenance=M.maintenance_fraction(max_lev),
                      backstop=M.backstop_fraction(max_lev), **kw)


def random_book(rng, mid=1.0, n=120, span=0.95):
    xs_a = sorted(rng.uniform(0.0005, span) for _ in range(n))
    xs_b = sorted(rng.uniform(0.0005, span) for _ in range(n))
    asks = [(mid * (1 + x), rng.uniform(10, 5000)) for x in xs_a]
    bids = [(mid * (1 - x), rng.uniform(10, 5000)) for x in xs_b]
    return Book(bids, asks)


def independent_cost(books, res, target, p0):
    return sum(books[n].round_trip_cost(target, p0).cost for n in res.venues_moved)


@given(seed=st.integers(0, 10_000), N=st.floats(1e3, 5e6), s=st.floats(0.02, 0.4),
       mult=st.floats(1.05, 4.0), lev=st.sampled_from([3, 5, 10, 20, 40]))
@settings(max_examples=120, deadline=None)
def test_profit_identity_on_random_books(seed, N, s, mult, lev):
    """Theorems 1 and 2: vault loss = N (delta - s), profit = loss - cost."""
    rng = random.Random(seed)
    books = {k: random_book(rng) for k in W3}
    target = min(s * mult, 0.9)
    res = run_attack(books, W3, hl_params(lev), notional=N, short_margin_ratio=s,
                     target_move=target, steps=25)
    d = res.peak_oracle_move
    if d <= s or not res.long_abandoned:
        return
    from backstop_bound.book import weighted_median_upper
    p0 = weighted_median_upper([b.mid for b in books.values()], [1, 1, 1])
    cost = independent_cost(books, res, target, p0)
    assert res.spot_cost == pytest.approx(cost, rel=1e-9, abs=1e-6)
    assert res.vault_loss_peak == pytest.approx(M.vault_loss(N, d, s), rel=1e-9, abs=1e-6)
    assert res.attacker_profit == pytest.approx(M.attacker_profit(N, d, s, cost), rel=1e-9, abs=1e-6)
    # zero-sum on the perp venue
    assert res.attacker_perp_net + res.vault_final_pnl + res.third_party_pnl == pytest.approx(0.0, abs=1e-6 * N)
    # vault break-even price reproduces the loss (observable form of Theorem 1)
    assert M.vault_loss_from_breakeven(res.vault_qty, p0 * (1 + d), res.vault_breakeven) == \
        pytest.approx(res.vault_loss_peak, rel=1e-9, abs=1e-6)


@given(D=st.floats(1e4, 1e8), lev=st.sampled_from([3, 5, 10, 20]))
@settings(max_examples=25, deadline=None)
def test_safe_cap_closed_form_on_linear_books(D, lev):
    """Theorem 3: on fine linear books the simulated attack flips from loss to
    profit at N = 4 s D_oracle, where D_oracle is the cheapest majority."""
    s = M.backstop_fraction(lev)
    books = {k: linear_book(1.0, D, 0.9, 3000) for k in W3}
    D_orc = 2 * D                       # two of three equal-weight venues
    K = M.safe_cap_linear(D_orc, s)
    params = hl_params(lev)
    grid = [s * f for f in (1.2, 1.5, 1.8, 2.0, 2.2, 2.6, 3.0, 4.0) if s * f < 0.85]
    below = [run_attack(books, W3, params, notional=0.95 * K, short_margin_ratio=s,
                        target_move=d, steps=20).attacker_profit for d in grid]
    assert max(below) < 0
    above = run_attack(books, W3, params, notional=1.05 * K, short_margin_ratio=s,
                       target_move=2 * s, steps=20)
    assert above.attacker_profit > 0
    # and the optimum of the closed form is close to the simulated profit
    N = 2 * K
    d_star, p_star = M.optimal_attack_linear(N, D_orc, s)
    if d_star < 0.85:
        r = run_attack(books, W3, params, notional=N, short_margin_ratio=s, target_move=d_star, steps=20)
        assert r.attacker_profit == pytest.approx(p_star, rel=0.03)


@given(seed=st.integers(0, 10_000), s=st.floats(0.03, 0.2))
@settings(max_examples=40, deadline=None)
def test_numeric_safe_cap_on_random_books(seed, s):
    """The numerical procedure: K* = min over the grid of C(delta) / (delta - s)
    computed from the books; simulated attacks at K* never profit."""
    rng = random.Random(seed)
    books = {k: random_book(rng) for k in W3}
    from backstop_bound.book import oracle_cost, weighted_median_upper
    p0 = weighted_median_upper([b.mid for b in books.values()], [1, 1, 1])
    grid = [s + (0.9 - s) * i / 60 for i in range(1, 61)]
    cost_fn = lambda d: oracle_cost(books, W3, d, p0)[0]
    K, d_arg = M.safe_cap_numeric(cost_fn, s, grid)
    assert K < M.INF
    for d in grid[::6] + [d_arg]:
        r = run_attack(books, W3, hl_params(3), notional=K * 0.999, short_margin_ratio=s,
                       target_move=d, steps=10)
        # realised move can overshoot the target by a book gap; the profit at
        # the realised move with the realised cost must still respect the
        # identity, and the model profit at the *target* is non-positive.
        assert M.attacker_profit(K * 0.999, d, s, cost_fn(d)) <= 1e-9 * K
        assert r.attacker_profit == pytest.approx(
            M.attacker_profit(K * 0.999, r.peak_oracle_move, s, r.spot_cost), rel=1e-9, abs=1e-6)


@given(D=st.floats(1e4, 1e7), w=st.sampled_from([0.05, 0.1, 0.2]), mult=st.floats(1.5, 3.0))
@settings(max_examples=25, deadline=None)
def test_walkaway_variant(D, w, mult):
    """Transfer-margin floor w: profit = N (d - s) - w N (1 + d) - cost."""
    s = M.backstop_fraction(3)
    books = {k: linear_book(1.0, D, 0.9, 2000) for k in W3}
    N = mult * M.safe_cap_walkaway(2 * D, s, w)
    d = min(2 * (s + w) / (1 - w), 0.85)
    r = run_attack(books, W3, hl_params(3, transfer_margin=w), notional=N,
                   short_margin_ratio=s, target_move=d, steps=20)
    assert r.long_abandoned
    expect = M.attacker_profit(N, r.peak_oracle_move, s, r.spot_cost, w=w)
    assert r.attacker_profit == pytest.approx(expect, rel=1e-9, abs=1e-6)
    assert r.attacker_perp_net + r.vault_final_pnl == pytest.approx(0.0, abs=1e-6 * N)


@given(D=st.floats(1e4, 1e7), v_mult=st.floats(0.3, 6.0), n_mult=st.floats(0.5, 6.0))
@settings(max_examples=40, deadline=None)
def test_bucket_isolation(D, v_mult, n_mult):
    """Theorem 4: with a bucket of capacity V and ADL beyond it the vault's
    loss never exceeds V and the profit equals min(N (d - s), V) - cost."""
    s = M.backstop_fraction(5)
    D_orc = 2 * D
    V = v_mult * s * s * D_orc
    N = n_mult * 4 * s * D_orc
    books = {k: linear_book(1.0, D, 0.9, 2000) for k in W3}
    d = min(max(s + V / N, 1.2 * s), 0.85) * 1.02
    d = min(d, 0.88)
    r = run_attack(books, W3, hl_params(5, bucket_capacity=V), notional=N,
                   short_margin_ratio=s, target_move=d, steps=30)
    assert r.vault_final_pnl >= -V * (1 + 1e-9) - 1e-6
    expect = M.attacker_profit(N, r.peak_oracle_move, s, r.spot_cost, V=V)
    assert r.attacker_profit == pytest.approx(expect, rel=1e-6, abs=1e-6 * max(N, 1.0))
    assert r.attacker_profit <= M.max_profit_bucket(D_orc, s, V) * 1.03 + 1e-6 * N
    K = M.safe_cap_bucket(D_orc, s, V)
    if N <= K * 0.97:
        assert r.attacker_profit <= 1e-6 * N


def test_perp_book_absorption_reduces_vault_loss_not_total_loss():
    """Third-party asks on the perp book take part of the liquidation: total
    first-round loss is conserved and the attacker's profit is unchanged.
    Every fill here is below the final price (asserted), which is the
    condition of Remark 1 under which the vault's loss falls."""
    D, s, N, d = 1e6, M.backstop_fraction(3), 3e6, 0.4
    books = {k: linear_book(1.0, D, 0.9, 2000) for k in W3}
    base = run_attack(books, W3, hl_params(3), notional=N, short_margin_ratio=s, target_move=d, steps=40)
    asks = [(1.0 + 0.002 * i, 50_000.0) for i in range(1, 30)]
    r = run_attack(books, W3, hl_params(3), notional=N, short_margin_ratio=s, target_move=d,
                   perp_asks=asks, steps=40)
    # hypothesis of Remark 1: every resting ask is at or below the final price
    assert max(px for px, _ in asks) <= 1.0 * (1 + r.peak_oracle_move)
    assert r.third_party_pnl_peak < 0
    # first-round losses are conserved: vault + makers = N (delta - s)
    assert r.vault_loss_peak - r.third_party_pnl_peak == pytest.approx(
        M.vault_loss(N, r.peak_oracle_move, s), rel=1e-9)
    assert r.vault_loss_peak < base.vault_loss_peak
    assert r.vault_loss_peak <= M.vault_loss(N, r.peak_oracle_move, s) + 1e-6
    assert r.attacker_profit == pytest.approx(base.attacker_profit, rel=1e-9)
    assert r.attacker_perp_net + r.vault_final_pnl + r.third_party_pnl == pytest.approx(0.0, abs=1e-6)
    # observable form: inherited size and break-even price give the vault's loss
    p_peak = 1.0 * (1 + r.peak_oracle_move)
    assert M.vault_loss_from_breakeven(r.vault_qty, p_peak, r.vault_breakeven) == \
        pytest.approx(r.vault_loss_peak, rel=1e-9)



def test_absorption_above_final_price_can_raise_vault_loss():
    """Remark 1, the condition is needed: Q = 10, p0 = 100, s = 1/10, transfer
    at 120, final price 125. With one fill of 5 at 130 the vault loses 175
    against 150 with no fill; the total is conserved either way."""
    Q, p0, s, p1, p = 10.0, 100.0, 0.1, 120.0, 125.0
    N = Q * p0
    delta = p / p0 - 1

    def outcome(fills):
        qa = sum(q for q, _ in fills)
        equity = s * N - Q * (p1 - p0) - sum(q * (x - p1) for q, x in fills)
        vault = equity - (Q - qa) * (p - p1)
        makers = sum(q * (x - p) for q, x in fills)
        return vault, makers

    v0, m0 = outcome([])
    v1, m1 = outcome([(5.0, 130.0)])
    assert v0 == pytest.approx(-150.0) and m0 == 0.0
    assert v1 == pytest.approx(-175.0) and m1 == pytest.approx(25.0)
    assert v0 == pytest.approx(-M.vault_loss(N, delta, s))
    assert v1 + m1 == pytest.approx(-N * (delta - s))
    # a fill at or below the final price does not raise the loss
    v2, m2 = outcome([(5.0, 122.0)])
    assert v2 >= v0 and v2 + m2 == pytest.approx(-N * (delta - s))

@given(D=st.floats(1e4, 1e7), w=st.sampled_from([0.0, 0.1, 0.2, 1 / 3]), d=st.floats(0.05, 0.8),
       n_mult=st.floats(0.2, 5.0))
@settings(max_examples=40, deadline=None)
def test_withdraw_and_abandon_route(D, w, d, n_mult):
    """Route W: the losing leg is fully margined and never liquidated; the
    winning leg withdraws down to the floor w and is abandoned on the reversal.
    Profit = N ((1-w) delta - w) - cost and the vault's realised loss is the
    same amount before cost."""
    books = {k: linear_book(1.0, D, 0.9, 2000) for k in W3}
    N = n_mult * D
    r = run_attack(books, W3, hl_params(3, transfer_margin=w), notional=N,
                   short_margin_ratio=3.0, target_move=d, steps=20)
    assert r.transfer_time is None and r.vault_loss_peak == 0.0   # loser never backstopped
    dr = r.peak_oracle_move
    # After the unwind the static books leave the oracle a hair away from p0;
    # the surviving losing leg is marked there, so the residual is explicit.
    resid = N * r.final_oracle_move
    gross = N * ((1 - w) * dr - w)
    if gross <= 0:
        # abandoning is not worthwhile: the closed form (-cost) is an upper bound
        assert r.attacker_profit <= -r.spot_cost + abs(resid) + 1e-6
        return
    assert r.long_abandoned
    assert r.attacker_profit == pytest.approx(gross - r.spot_cost - resid, rel=1e-9, abs=1e-6)
    assert r.attacker_profit + resid == pytest.approx(
        M.attacker_profit_withdraw(N, dr, r.spot_cost, w), rel=1e-9, abs=1e-6)
    assert r.vault_final_pnl == pytest.approx(-(gross - resid), rel=1e-9, abs=1e-6)
    assert abs(r.final_oracle_move) < 2e-3
