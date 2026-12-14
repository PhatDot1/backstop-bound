"""Closed-form results for the backstop-vault manipulation bound.

Notation (all quantities are in the venue's quote currency unless stated):

``N``      notional of the manipulator's liquidated leg at the entry price p0.
``delta``  relative move of the oracle price away from p0 (0.5 = +50 %).
``s``      margin ratio (equity / notional) of the leg that will be liquidated,
           measured when the price push starts. Everything in that account is
           forfeited when the backstop takes the position over.
``w``      margin ratio the venue forces the *winning* leg to leave behind when
           unrealised profit is withdrawn (0 = profit fully extractable).
``D``      depth coefficient of the oracle's spot venues: pushing the oracle by
           ``delta`` and unwinding costs ``c * D * delta**2`` (linear book).
``V``      loss capacity of the backstop bucket before auto-deleveraging.

The model is symmetric in direction; "short leg liquidated by an upward push"
and "long leg liquidated by a downward push" are the same algebra.
"""

from __future__ import annotations

import math
from typing import Callable, Iterable, Optional, Tuple

INF = float("inf")


# --------------------------------------------------------------------------
# Venue parameter helpers
# --------------------------------------------------------------------------

def maintenance_fraction(max_leverage: float) -> float:
    """Maintenance margin fraction when it is half the initial margin at max
    leverage (the Hyperliquid rule): m = 1 / (2 * Lmax)."""
    if max_leverage <= 0:
        raise ValueError("max_leverage must be positive")
    return 1.0 / (2.0 * max_leverage)


def backstop_fraction(max_leverage: float, ratio: float = 2.0 / 3.0) -> float:
    """Margin ratio below which the backstop takes the position over.
    Hyperliquid: two thirds of maintenance margin, b = (2/3) * m."""
    return ratio * maintenance_fraction(max_leverage)


# --------------------------------------------------------------------------
# Theorem 1: vault loss
# --------------------------------------------------------------------------

def vault_loss(N: float, delta: float, s: float, V: float = INF) -> float:
    """Mark-to-market loss of the backstop at oracle move ``delta``.

    L = min( N * (delta - s)^+ , V ).
    """
    _check_nonneg(N=N, delta=delta, s=s)
    return min(N * max(delta - s, 0.0), V)


def vault_loss_from_breakeven(q_vault: float, p_now: float, p_breakeven: float) -> float:
    """Same loss expressed with observable quantities: the inherited size (in
    tokens), the current mark and the vault's break-even price (the transfer
    mark adjusted for the margin transferred with the position)."""
    return q_vault * max(p_now - p_breakeven, 0.0)


def max_vault_loss_for_budget(N: float, D: float, s: float, budget: float,
                              c: float = 1.0, V: float = INF) -> float:
    """Largest vault loss an attacker willing to burn ``budget`` on moving the
    oracle can cause (linear book): N * (sqrt(budget / (c D)) - s)^+."""
    _check_nonneg(N=N, s=s, budget=budget)
    _check_pos(D=D, c=c)
    return vault_loss(N, math.sqrt(budget / (c * D)), s, V)


# --------------------------------------------------------------------------
# Theorem 2: attacker profit
# --------------------------------------------------------------------------

def manipulation_cost_linear(D: float, delta: float, c: float = 1.0) -> float:
    """Round-trip cost of moving a linear book: c * D * delta^2 (c = 1 when the
    inventory is sold back into a symmetric bid side, c = 1/2 when it is only
    marked at the pre-attack price)."""
    return c * D * delta * delta


def attacker_profit(N: float, delta: float, s: float, cost: float,
                    w: float = 0.0, V: float = INF) -> float:
    """Profit of the delta-neutral two-account construction.

    profit = min(N (delta - s)^+, V) - w N (1 + delta) - cost   for delta >= s.

    For delta < s the losing leg has not been pushed through its own margin, so
    nothing is extracted from the vault and the function returns ``-cost``
    (an upper bound on the profit in that region).
    """
    if delta < s:
        return -cost
    gross = vault_loss(N, delta, s, V)
    locked = w * N * (1.0 + delta)
    return gross - locked - cost


def attacker_profit_withdraw(N: float, delta: float, cost: float, w: float,
                             V: float = INF) -> float:
    """Withdraw-and-abandon route: the winning leg withdraws its unrealised
    profit down to the transfer-margin floor ``w`` and is then abandoned; the
    other side of the open interest is unaffected (a third party, or the
    attacker's own fully margined account).

    profit = min( N ((1 - w) delta - w)^+ , V ) - cost.

    A finite bucket ``V`` caps this route only when the other side is the
    attacker's own account, which is then auto-deleveraged on the reversion.
    Against third parties the money has left before the loss appears and the
    bucket does not cap the profit (Remark 3 of the paper): leave ``V`` at its
    default in that case.
    """
    return min(N * max((1.0 - w) * delta - w, 0.0), V) - cost


def attacker_profit_best(N: float, delta: float, s: float, cost: float, w: float) -> float:
    """Upper envelope of the two extraction routes (no bucket)."""
    return max(attacker_profit(N, delta, s, cost), attacker_profit_withdraw(N, delta, cost, w))


def optimal_attack_linear(N: float, D: float, s: float, c: float = 1.0) -> Tuple[float, float]:
    """Profit-maximising push and profit for a linear book with w = 0, V = inf.

    delta* = N / (2 c D),  profit* = N^2 / (4 c D) - N s   (when positive).
    Returns (delta*, max(profit*, 0)); if the attack is unprofitable the best
    response is not to attack and (0, 0) is returned.
    """
    _check_nonneg(N=N, s=s)
    _check_pos(D=D, c=c)
    d = N / (2.0 * c * D)
    p = N * N / (4.0 * c * D) - N * s
    if p <= 0.0:
        return 0.0, 0.0
    return d, p


def griefing_factor(N: float, D: float, s: float, c: float = 1.0) -> float:
    """Largest ratio (vault loss) / (attacker manipulation cost) over all pushes.
    Attained at delta = 2 s and equal to N / (4 c s D) = N / K*."""
    return N / safe_cap_linear(D, s, c)


# --------------------------------------------------------------------------
# Theorem 3: safe open-interest cap
# --------------------------------------------------------------------------

def safe_cap_linear(D: float, s: float, c: float = 1.0) -> float:
    """K* = 4 c s D: with attackable notional at or below K* no push is profitable."""
    _check_pos(D=D, c=c)
    _check_nonneg(s=s)
    return 4.0 * c * s * D


def safe_cap_power(coef: float, gamma: float, s: float) -> float:
    """Safe cap for a power-law cost C(delta) = coef * delta^gamma, gamma > 1.

    K* = coef * gamma^gamma * s^(gamma-1) / (gamma-1)^(gamma-1),
    attained at delta* = gamma s / (gamma - 1).
    """
    if gamma <= 1.0:
        raise ValueError("gamma must exceed 1 (otherwise the infimum is 0)")
    _check_pos(coef=coef)
    _check_nonneg(s=s)
    if s == 0.0:
        return 0.0
    return coef * gamma ** gamma * s ** (gamma - 1.0) / (gamma - 1.0) ** (gamma - 1.0)


def safe_cap_walkaway(D: float, s: float, w: float, c: float = 1.0) -> float:
    """Cap for the (dominated) combination in which the losing leg is
    backstopped *and* the winning leg leaves margin ``w`` behind:

    4 c D (s + w) / (1 - w)^2.   With s = 0 this is the withdraw-route cap.
    """
    _check_pos(D=D, c=c)
    _check_nonneg(s=s, w=w)
    if w >= 1.0:
        return INF
    return 4.0 * c * D * (s + w) / (1.0 - w) ** 2


def safe_cap_withdraw(D: float, w: float, c: float = 1.0) -> float:
    """Withdraw-and-abandon route: K_W = 4 c w D / (1 - w)^2."""
    return safe_cap_walkaway(D, 0.0, w, c)


def safe_cap(D: float, s: float, w: float, c: float = 1.0) -> float:
    """Theorem 3: K* = min( 4 c s D , 4 c w D / (1 - w)^2 ).

    The first term closes the exit route (losing leg backstopped, winning leg
    closed against the vault at the manipulated price); the second closes the
    withdraw-and-abandon route.
    """
    return min(safe_cap_linear(D, s, c), safe_cap_withdraw(D, w, c))


def safe_cap_bucket(D: float, s: float, V: float, c: float = 1.0) -> float:
    """Safe cap when the vault's loss on the market is limited to ``V`` (an
    isolated bucket, with auto-deleveraging of the winning side beyond it).

    With E = c D:
      V <= s^2 E            -> inf   (no notional is profitable to attack)
      s^2 E < V < 4 s^2 E   -> V / (sqrt(V / E) - s)
      V >= 4 s^2 E          -> 4 s E (the bucket does not bind at the threshold)
    """
    _check_pos(D=D, c=c)
    _check_nonneg(s=s, V=V)
    E = c * D
    if V <= s * s * E:
        return INF
    if V >= 4.0 * s * s * E:
        return 4.0 * s * E
    return V / (math.sqrt(V / E) - s)


def max_profit_bucket(D: float, s: float, V: float, c: float = 1.0) -> float:
    """Supremum over all notionals and pushes of the attacker's profit when the
    vault's loss is capped at V: (V - c D s^2)^+ ."""
    return max(V - c * D * s * s, 0.0)


# --------------------------------------------------------------------------
# Theorem 5: fees, funding and discretionary settlement
# --------------------------------------------------------------------------

def gain_coefficients(s: float, q: float = 0.0, fee_open: float = 0.0, fee_close: float = 0.0,
                      funding: float = 0.0) -> Tuple[float, float]:
    """(alpha, sigma) such that the manipulator's expected venue-side gain per
    unit of notional on the exit route is ``alpha * delta - sigma``:

        (1 - q) * (delta - fee_close * (1 + delta)) - funding * (1 + delta) - s - fee_open.

    ``q`` is the probability that the venue cancels the winning leg's gain by
    settling at the entry price; ``fee_open`` the fees on opening both legs;
    ``fee_close`` the fee rate on closing the winning leg; ``funding`` the net
    funding paid by the winning leg per unit of its notional at the pushed
    price (negative if received), paid whether or not the gain is cancelled.
    """
    _check_nonneg(s=s, fee_open=fee_open, fee_close=fee_close)
    if not 0.0 <= q < 1.0:
        raise ValueError("q must be in [0, 1)")
    alpha = (1.0 - q) * (1.0 - fee_close) - funding
    if not alpha > 0.0:
        raise ValueError("fees and funding leave no gain at any push")
    return alpha, s + fee_open + (1.0 - q) * fee_close + funding


def safe_cap_affine(E: float, kappa: float, alpha: float, sigma: float) -> float:
    """inf over delta of (E delta^2 + kappa delta) / (alpha delta - sigma):
    the safe cap for a linear book with a proportional spot fee (cost
    ``E delta^2 + kappa delta``) and gain ``alpha delta - sigma`` per unit of
    notional. Equals ``4 E sigma / alpha^2`` when ``kappa = 0``.
    """
    _check_pos(E=E, alpha=alpha)
    _check_nonneg(kappa=kappa, sigma=sigma)
    d = (sigma + math.sqrt(sigma * sigma + alpha * kappa * sigma / E)) / alpha
    return (2.0 * E * d + kappa) / alpha


def safe_cap_intervention(D: float, s: float, q: float, c: float = 1.0) -> float:
    """Linear book, exit route, gain cancelled with probability q:
    K*(q) = 4 c s D / (1 - q)^2."""
    alpha, sigma = gain_coefficients(s, q)
    return safe_cap_affine(c * D, 0.0, alpha, sigma)


def intervention_probability_needed(ratio: float) -> float:
    """Smallest q for which a notional ``ratio`` times the static linear cap
    is inside K*(q): q = 1 - ratio^(-1/2) (0 if the ratio is at most 1)."""
    _check_nonneg(ratio=ratio)
    return 0.0 if ratio <= 1.0 else 1.0 - ratio ** -0.5


# --------------------------------------------------------------------------
# Proposition 1: tiered margin
# --------------------------------------------------------------------------

def maintenance_margin_tiered(notional: float, tiers: Iterable[Tuple[float, float]]) -> float:
    """Maintenance margin of one position under a tier schedule.

    ``tiers`` is a list of (lower bound of notional, maximum leverage), the
    first with lower bound 0. Rate of tier n is 1 / (2 * leverage_n); the
    deduction makes the margin continuous in the notional (the documented
    Hyperliquid rule).
    """
    _check_nonneg(notional=notional)
    ts = sorted((float(lo), float(lev)) for lo, lev in tiers)
    if not ts or ts[0][0] != 0.0:
        raise ValueError("the first tier must start at 0")
    rate_prev, ded, out = None, 0.0, 0.0
    for lo, lev in ts:
        rate = 1.0 / (2.0 * lev)
        if rate_prev is not None:
            ded += lo * (rate - rate_prev)
        if notional >= lo:
            out = notional * rate - ded
        rate_prev = rate
    return out


def backstop_fraction_tiered(notional: float, tiers: Iterable[Tuple[float, float]],
                             ratio: float = 2.0 / 3.0) -> float:
    """b(N): the backstop threshold of one account holding notional N, as a
    fraction of N. Non-decreasing in N, between the first and last tiers'
    ``ratio / (2 * leverage)``."""
    _check_pos(notional=notional)
    return ratio * maintenance_margin_tiered(notional, tiers) / notional


def safe_cap_numeric(cost_fn: Callable[[float], float], s: float,
                     deltas: Iterable[float], w: float = 0.0
                     ) -> Tuple[float, Optional[float]]:
    """K* = inf over the supplied grid of cost(delta) / ((1-w) delta - s - w).

    Returns (cap, argmin delta). Grid points where the denominator is not
    positive are skipped; if none qualifies the cap is infinite.
    """
    best, arg = INF, None
    for d in deltas:
        den = (1.0 - w) * d - s - w
        if den <= 0.0:
            continue
        k = cost_fn(d) / den
        if k < best:
            best, arg = k, d
    return best, arg


def is_profitable(N: float, cost_fn: Callable[[float], float], s: float,
                  deltas: Iterable[float], w: float = 0.0, V: float = INF) -> bool:
    """True if some push on the grid gives strictly positive profit."""
    return any(attacker_profit(N, d, s, cost_fn(d), w, V) > 0.0 for d in deltas)


# --------------------------------------------------------------------------

def _check_nonneg(**kw: float) -> None:
    for k, v in kw.items():
        if v < 0 or v != v:
            raise ValueError(f"{k} must be non-negative, got {v!r}")


def _check_pos(**kw: float) -> None:
    for k, v in kw.items():
        if not v > 0:
            raise ValueError(f"{k} must be positive, got {v!r}")
