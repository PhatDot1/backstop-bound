"""Closed-form results: algebraic identities and property-based checks."""

import math

import pytest
from hypothesis import given, settings, strategies as st

from backstop_bound import model as M

pos = st.floats(min_value=1e3, max_value=1e9, allow_nan=False, allow_infinity=False)
ratio = st.floats(min_value=0.005, max_value=0.5)
GRID = [i / 2000 for i in range(1, 12001)]  # delta in (0, 6]


def test_hyperliquid_parameter_helpers():
    # 3x asset: m = 1/6, backstop at 2/3 of that = 1/9.
    assert M.maintenance_fraction(3) == pytest.approx(1 / 6)
    assert M.backstop_fraction(3) == pytest.approx(1 / 9)
    # 40x asset: m = 1.25 %.
    assert M.maintenance_fraction(40) == pytest.approx(0.0125)
    with pytest.raises(ValueError):
        M.maintenance_fraction(0)


def test_vault_loss_basic():
    assert M.vault_loss(100.0, 0.05, 0.10) == 0.0
    assert M.vault_loss(100.0, 0.30, 0.10) == pytest.approx(20.0)
    assert M.vault_loss(100.0, 0.30, 0.10, V=5.0) == 5.0
    assert M.vault_loss_from_breakeven(10.0, 3.0, 2.5) == pytest.approx(5.0)
    assert M.vault_loss_from_breakeven(10.0, 2.0, 2.5) == 0.0


@given(N=pos, D=pos, s=ratio)
def test_safe_cap_linear_is_a_threshold(N, D, s):
    """Theorem 3: N <= 4 s D  <=>  no push is profitable (linear book)."""
    K = M.safe_cap_linear(D, s)
    cost = lambda d: M.manipulation_cost_linear(D, d)
    # At or below the cap: no grid point is profitable.
    N_safe = min(N, K)
    assert not M.is_profitable(N_safe * (1 - 1e-9), cost, s, GRID)
    # Strictly above the cap: the closed-form optimum is profitable.
    N_bad = K * 1.01
    d_star, p_star = M.optimal_attack_linear(N_bad, D, s)
    assert p_star > 0
    assert M.attacker_profit(N_bad, d_star, s, cost(d_star)) == pytest.approx(p_star, rel=1e-9)


@given(N=pos, D=pos, s=ratio)
def test_optimal_attack_is_the_maximum(N, D, s):
    d_star, p_star = M.optimal_attack_linear(N, D, s)
    cost = lambda d: M.manipulation_cost_linear(D, d)
    best = max(M.attacker_profit(N, d, s, cost(d)) for d in GRID)
    # the closed form dominates every grid point (up to rounding)
    assert best <= p_star + 1e-9 * max(1.0, abs(p_star)) or best <= 0.0


@given(D=pos, s=ratio)
def test_griefing_factor_equals_N_over_cap(D, s):
    K = M.safe_cap_linear(D, s)
    N = 3.0 * K
    # ratio of vault loss to attacker cost is maximised at delta = 2 s
    f = lambda d: M.vault_loss(N, d, s) / M.manipulation_cost_linear(D, d)
    assert f(2 * s) == pytest.approx(M.griefing_factor(N, D, s), rel=1e-9)
    assert f(2 * s) == pytest.approx(3.0, rel=1e-9)
    for d in (1.5 * s, 1.9 * s, 2.1 * s, 3 * s, 10 * s):
        assert f(d) <= f(2 * s) * (1 + 1e-12)


@given(coef=pos, gamma=st.floats(min_value=1.2, max_value=4.0), s=st.floats(min_value=0.01, max_value=0.3))
@settings(max_examples=60)
def test_safe_cap_power_matches_numeric(coef, gamma, s):
    cost = lambda d: coef * d ** gamma
    d_star = gamma * s / (gamma - 1)
    grid = [d_star * (0.2 + 1.8 * i / 4000) for i in range(4001)]
    num, _ = M.safe_cap_numeric(cost, s, grid)
    closed = M.safe_cap_power(coef, gamma, s)
    assert closed <= num * (1 + 1e-9)          # closed form is the true infimum
    assert num == pytest.approx(closed, rel=1e-4)


def test_safe_cap_power_reduces_to_linear():
    assert M.safe_cap_power(7.0, 2.0, 0.1) == pytest.approx(M.safe_cap_linear(7.0, 0.1))
    with pytest.raises(ValueError):
        M.safe_cap_power(1.0, 1.0, 0.1)


@given(D=pos, s=ratio, w=st.floats(min_value=0.0, max_value=0.5))
@settings(max_examples=60)
def test_safe_cap_walkaway_matches_numeric(D, s, w):
    cost = lambda d: M.manipulation_cost_linear(D, d)
    d_star = 2 * (s + w) / (1 - w)
    grid = [d_star * (0.2 + 1.8 * i / 4000) for i in range(4001)]
    num, _ = M.safe_cap_numeric(cost, s, grid, w=w)
    closed = M.safe_cap_walkaway(D, s, w)
    assert closed <= num * (1 + 1e-9)
    assert num == pytest.approx(closed, rel=1e-4)
    assert M.safe_cap_walkaway(D, s, 0.0) == pytest.approx(M.safe_cap_linear(D, s))
    assert closed >= M.safe_cap_linear(D, s) * (1 - 1e-12)   # the rule only helps


@given(D=pos, s=ratio, v_mult=st.floats(min_value=0.05, max_value=8.0))
@settings(max_examples=80, deadline=None)
def test_safe_cap_bucket_is_a_threshold(D, s, v_mult):
    """Theorem 4, checked by brute force over the push grid."""
    V = v_mult * s * s * D
    K = M.safe_cap_bucket(D, s, V)
    cost = lambda d: M.manipulation_cost_linear(D, d)
    grid = [s * (1 + 12 * i / 3000) for i in range(1, 3001)]
    if K == M.INF:
        assert V <= s * s * D
        for N in (D, 100 * D, 1e6 * D):
            assert not M.is_profitable(N, cost, s, grid, V=V)
        return
    assert not M.is_profitable(K * (1 - 1e-6), cost, s, grid, V=V)
    # just above the cap an explicit profitable push exists
    N = K * 1.02
    d_unc = N / (2 * D)
    d_cap = s + V / N
    d = min(d_unc, d_cap)
    assert M.attacker_profit(N, d, s, cost(d), V=V) > 0


@given(D=pos, s=ratio)
def test_safe_cap_bucket_limits(D, s):
    E = D
    assert M.safe_cap_bucket(D, s, 4 * s * s * E) == pytest.approx(4 * s * E)
    assert M.safe_cap_bucket(D, s, 1e3 * s * s * E) == pytest.approx(4 * s * E)
    assert M.safe_cap_bucket(D, s, 0.99 * s * s * E) == M.INF
    # monotone: a smaller bucket never lowers the cap
    ks = [M.safe_cap_bucket(D, s, v * s * s * E) for v in (1.2, 1.5, 2, 3, 3.9, 4, 10)]
    assert all(a >= b * (1 - 1e-12) for a, b in zip(ks, ks[1:]))


@given(D=pos, s=ratio, v_mult=st.floats(min_value=0.1, max_value=20.0))
@settings(max_examples=60, deadline=None)
def test_max_profit_bucket_is_an_upper_bound(D, s, v_mult):
    V = v_mult * s * s * D
    bound = M.max_profit_bucket(D, s, V)
    cost = lambda d: M.manipulation_cost_linear(D, d)
    for N in (0.5 * D, 5 * D, 500 * D):
        for i in range(1, 400):
            d = s * (1 + 10 * i / 400)
            assert M.attacker_profit(N, d, s, cost(d), V=V) <= bound + 1e-9 * max(1.0, bound)


@given(N=pos, D=pos, s=ratio, B=pos)
def test_budget_loss(N, D, s, B):
    L = M.max_vault_loss_for_budget(N, D, s, B)
    d = math.sqrt(B / D)
    assert L == pytest.approx(N * max(d - s, 0.0))
    assert M.manipulation_cost_linear(D, d) == pytest.approx(B)


def test_transfer_identity_profit_equals_loss_minus_cost():
    N, s, D = 2.0e6, 0.1, 5.0e6
    for d in (0.1, 0.2, 0.5, 1.0):
        c = M.manipulation_cost_linear(D, d)
        assert M.attacker_profit(N, d, s, c) == pytest.approx(M.vault_loss(N, d, s) - c)


def test_input_validation():
    with pytest.raises(ValueError):
        M.vault_loss(-1, 0.1, 0.1)
    with pytest.raises(ValueError):
        M.safe_cap_linear(0, 0.1)


@given(D=pos, s=ratio, w=st.floats(min_value=0.01, max_value=0.5))
@settings(max_examples=80, deadline=None)
def test_combined_safe_cap_closes_both_routes(D, s, w):
    """Theorem 3: K* = min(4 s D, 4 w D / (1-w)^2) is a threshold for the
    upper envelope of the exit route and the withdraw-and-abandon route."""
    K = M.safe_cap(D, s, w)
    assert K == pytest.approx(min(4 * s * D, 4 * w * D / (1 - w) ** 2))
    cost = lambda d: M.manipulation_cost_linear(D, d)
    top = 3 * max(2 * s, 2 * w / (1 - w))
    grid = [top * i / 3000 for i in range(1, 3001)]
    assert all(M.attacker_profit_best(K * (1 - 1e-9), d, s, cost(d), w) <= 1e-9 * K for d in grid)
    N = 1.02 * K
    d_e, d_w = 2 * s, 2 * w / (1 - w)
    assert max(M.attacker_profit_best(N, d, s, cost(d), w) for d in (d_e, d_w)) > 0


def test_withdraw_route_formula():
    # N = 1m, +50 %, floor 10 %: extract 1m * (0.9 * 0.5 - 0.1) = 350k before cost.
    assert M.attacker_profit_withdraw(1e6, 0.5, 0.0, 0.1) == pytest.approx(350_000.0)
    assert M.attacker_profit_withdraw(1e6, 0.05, 10.0, 0.1) == pytest.approx(-10.0)
    assert M.safe_cap_withdraw(1e6, 0.1) == pytest.approx(4 * 0.1 * 1e6 / 0.81)


# ---- Theorem 5: fees, funding, discretionary settlement ---------------------

@given(E=pos, kappa=st.floats(min_value=0.0, max_value=1e7), alpha=st.floats(min_value=0.05, max_value=1.0),
       sigma=st.floats(min_value=0.005, max_value=0.5))
@settings(max_examples=80)
def test_safe_cap_affine_is_the_infimum(E, kappa, alpha, sigma):
    f = lambda d: (E * d * d + kappa * d) / (alpha * d - sigma)
    closed = M.safe_cap_affine(E, kappa, alpha, sigma)
    d0 = (sigma + math.sqrt(sigma * sigma + alpha * kappa * sigma / E)) / alpha
    assert f(d0) == pytest.approx(closed, rel=1e-9)
    lo = sigma / alpha
    for i in range(1, 400):                       # nothing on a wide grid is lower
        d = lo + (d0 - lo) * i / 100.0
        assert f(d) >= closed * (1 - 1e-9)


def test_safe_cap_affine_reduces_to_linear_and_intervention():
    assert M.safe_cap_affine(7.0, 0.0, 1.0, 0.1) == pytest.approx(M.safe_cap_linear(7.0, 0.1))
    assert M.safe_cap_intervention(7.0, 0.1, 0.5) == pytest.approx(4 * M.safe_cap_linear(7.0, 0.1))
    assert M.safe_cap_intervention(7.0, 0.1, 0.0) == pytest.approx(M.safe_cap_linear(7.0, 0.1))
    assert M.intervention_probability_needed(100.0) == pytest.approx(0.9)
    assert M.intervention_probability_needed(0.5) == 0.0
    # at q = needed, a notional of ratio * cap is exactly at the cap
    r = 37.0
    q = M.intervention_probability_needed(r)
    assert M.safe_cap_intervention(3.0, 0.2, q) == pytest.approx(r * M.safe_cap_linear(3.0, 0.2))


@given(N=pos, D=pos, s=ratio, q=st.floats(min_value=0.0, max_value=0.95), d=st.floats(min_value=0.0, max_value=5.0))
@settings(max_examples=100)
def test_intervention_cap_is_a_threshold(N, D, s, q, d):
    """Expected profit N((1-q) delta - s) - D delta^2 is never positive at or
    below K*(q), and is positive at the best push just above it."""
    K = M.safe_cap_intervention(D, s, q)
    profit = lambda n, x: n * ((1 - q) * x - s) - D * x * x
    assert profit(min(N, K), d) <= 1e-9 * max(N, K)
    n = K * 1.01
    assert profit(n, n * (1 - q) / (2 * D)) > 0


def test_gain_coefficients():
    a, sg = M.gain_coefficients(0.1, q=0.25, fee_open=0.0006, fee_close=0.00045, funding=0.005)
    d = 0.7
    direct = (1 - 0.25) * (d - 0.00045 * (1 + d)) - 0.005 * (1 + d) - 0.1 - 0.0006
    assert a * d - sg == pytest.approx(direct)
    with pytest.raises(ValueError):
        M.gain_coefficients(0.1, q=1.0)


# ---- Proposition 1: tiered margin ---------------------------------------------

def test_tiered_margin_matches_documented_rule():
    tiers = [(0.0, 40.0), (150e6, 20.0)]
    assert M.maintenance_margin_tiered(100e6, tiers) == pytest.approx(100e6 / 80)
    # continuous at the boundary, then 2.5 % on the excess
    assert M.maintenance_margin_tiered(150e6, tiers) == pytest.approx(150e6 / 80)
    assert M.maintenance_margin_tiered(250e6, tiers) == pytest.approx(150e6 / 80 + 100e6 / 40)
    assert M.backstop_fraction_tiered(1e6, tiers) == pytest.approx(M.backstop_fraction(40))


@given(n1=st.floats(min_value=1e3, max_value=1e10), n2=st.floats(min_value=1e3, max_value=1e10))
@settings(max_examples=100)
def test_tiered_backstop_fraction_is_monotone_and_bounded(n1, n2):
    tiers = [(0.0, 25.0), (20e6, 10.0), (100e6, 5.0)]
    lo, hi = sorted((n1, n2))
    b_lo, b_hi = M.backstop_fraction_tiered(lo, tiers), M.backstop_fraction_tiered(hi, tiers)
    assert b_lo <= b_hi * (1 + 1e-12)
    assert M.backstop_fraction(25) * (1 - 1e-12) <= b_lo and b_hi <= M.backstop_fraction(5) * (1 + 1e-12)
