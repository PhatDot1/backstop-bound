"""Order-book cost functions and the weighted-median oracle."""

from itertools import combinations

import pytest
from hypothesis import given, settings, strategies as st

from backstop_bound.book import (Book, CostCurve, cheapest_majority, linear_book, oracle_cost,
                                 weighted_median_upper)


def test_round_trip_hand_example():
    # mid = 100. Buy 1 @ 101 and 2 @ 103 (target +4 %), sell 3 back: 2 @ 99, 1 @ 98.
    b = Book(bids=[(99, 2), (98, 5)], asks=[(101, 1), (103, 2), (110, 9)])
    r = b.round_trip_cost(0.04)
    assert b.mid == 100
    assert r.tokens == 3
    assert r.spent == pytest.approx(101 + 206)
    assert r.proceeds == pytest.approx(198 + 98)
    assert r.cost == pytest.approx(11.0)
    assert r.asks_covered and not r.bids_exhausted
    assert b.round_trip_cost(0.0).cost == 0.0
    assert b.ask_notional_within(0.04) == pytest.approx(307)
    assert b.bid_notional_within(0.015) == pytest.approx(198)


def test_truncation_flags():
    b = Book(bids=[(99, 1)], asks=[(101, 1), (103, 2)])
    r = b.round_trip_cost(0.5)
    assert not r.asks_covered          # snapshot ends before +50 %
    assert r.bids_exhausted            # one bid cannot absorb three tokens
    # leftover two tokens marked at the lowest visible bid
    assert r.proceeds == pytest.approx(99 * 3)


def test_crossed_or_empty_book_rejected():
    with pytest.raises(ValueError):
        Book(bids=[(101, 1)], asks=[(100, 1)])
    with pytest.raises(ValueError):
        Book(bids=[], asks=[(100, 1)])


@given(D=st.floats(min_value=1e3, max_value=1e9), delta=st.floats(min_value=0.02, max_value=0.8))
@settings(max_examples=60, deadline=None)
def test_linear_book_converges_to_quadratic_cost(D, delta):
    b = linear_book(1.0, D, 0.9, 4000)
    c = b.round_trip_cost(delta).cost
    assert c == pytest.approx(D * delta * delta, rel=0.02)
    assert b.depth_coefficient(delta) == pytest.approx(D, rel=0.02)


levels = st.lists(st.tuples(st.floats(min_value=0.001, max_value=0.9),
                            st.floats(min_value=0.1, max_value=1e4)), min_size=1, max_size=25)


@given(a=levels, b=levels, d1=st.floats(min_value=0, max_value=1.0), d2=st.floats(min_value=0, max_value=1.0))
def test_cost_is_nonnegative_and_monotone(a, b, d1, d2):
    book = Book(bids=[(1 - x, q) for x, q in b], asks=[(1 + x, q) for x, q in a])
    lo, hi = sorted((d1, d2))
    c_lo, c_hi = book.round_trip_cost(lo).cost, book.round_trip_cost(hi).cost
    assert c_lo >= -1e-9
    assert c_hi >= c_lo - 1e-9


def test_weighted_median_upper():
    # weights 3,2,2,1: total 8, half 4.
    assert weighted_median_upper([10, 11, 12, 13], [3, 2, 2, 1]) == 11
    # exactly half the weight at the high price is enough (attacker-favourable)
    assert weighted_median_upper([10, 20], [1, 1]) == 20
    assert weighted_median_upper([5], [1]) == 5
    with pytest.raises(ValueError):
        weighted_median_upper([], [])


venue_sets = st.lists(st.tuples(st.floats(min_value=0, max_value=1e6), st.integers(min_value=1, max_value=3)),
                      min_size=1, max_size=7)


@given(vs=venue_sets)
def test_cheapest_majority_is_optimal_and_sufficient(vs):
    costs = {f"v{i}": c for i, (c, _) in enumerate(vs)}
    weights = {f"v{i}": float(w) for i, (_, w) in enumerate(vs)}
    best, chosen = cheapest_majority(costs, weights)
    total = sum(weights.values())
    assert sum(weights[n] for n in chosen) >= total / 2
    assert best == pytest.approx(sum(costs[n] for n in chosen))
    # brute force
    names = list(costs)
    for r in range(1, len(names) + 1):
        for sub in combinations(names, r):
            if sum(weights[n] for n in sub) >= total / 2:
                assert best <= sum(costs[n] for n in sub) + 1e-9
    # moving exactly the chosen set moves the upper weighted median
    prices = [2.0 if n in chosen else 1.0 for n in names]
    assert weighted_median_upper(prices, [weights[n] for n in names]) == 2.0


def test_oracle_cost_picks_thin_majority():
    deep = linear_book(1.0, 1e7, 0.9, 500)
    thin = linear_book(1.0, 1e5, 0.9, 500)
    books = {"A": deep, "B": thin, "C": thin}
    w = {"A": 3.0, "B": 2.0, "C": 2.0}
    cost, chosen, _ = oracle_cost(books, w, 0.3)
    assert set(chosen) == {"B", "C"}            # weight 4 of 7 without the deep venue
    assert cost == pytest.approx(2 * 1e5 * 0.09, rel=0.02)


@given(a=levels, b=levels, d=st.floats(min_value=0, max_value=1.2))
def test_cost_curve_equals_direct_walk(a, b, d):
    """The prefix-sum evaluator used by the data scripts is the same function."""
    book = Book(bids=[(1 - x, q) for x, q in b], asks=[(1 + x, q) for x, q in a])
    slow, fast = book.round_trip_cost(d), CostCurve(book)(d)
    assert fast.tokens == pytest.approx(slow.tokens, rel=1e-12, abs=1e-12)
    assert fast.cost == pytest.approx(slow.cost, rel=1e-9, abs=1e-7)
    assert fast.asks_covered == slow.asks_covered
    assert fast.bids_exhausted == slow.bids_exhausted


def test_cheapest_majority_on_a_subset_keeps_the_full_threshold():
    """Searching only venues with known cost, against the whole oracle's
    weight, gives an upper bound on the true cheapest majority."""
    w = {"a": 3.0, "b": 2.0, "c": 2.0, "d": 1.0}
    costs = {"a": 9.0, "b": 1.0, "c": 5.0, "d": 0.5}
    full, _ = cheapest_majority(costs, w)
    sub = {k: costs[k] for k in ("a", "c", "d")}             # "b" unknown
    ub, chosen = cheapest_majority(sub, w, total=8.0)
    assert sum(w[v] for v in chosen) >= 4.0 and ub >= full
    assert cheapest_majority({"d": 0.5}, w, total=8.0) == (float("inf"), ())
