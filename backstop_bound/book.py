"""Order-book cost functions and the weighted-median oracle.

A ``Book`` is a static snapshot: asks ascending, bids descending, each level a
``(price, quantity)`` pair in quote/base units. The functions here compute the
*static-book* cost of moving a venue's price, i.e. they assume no replenishment
and no arbitrage flow while the price is displaced. That is a lower bound on
the true cost and therefore conservative for the safe-cap result.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from itertools import accumulate
from itertools import combinations
from typing import Dict, List, Optional, Sequence, Tuple

Level = Tuple[float, float]


@dataclass(frozen=True)
class CostResult:
    cost: float            # round-trip cost in quote currency
    tokens: float          # base quantity bought on the way up
    spent: float           # quote paid for those tokens
    proceeds: float        # quote received (or marked) on the way back
    asks_covered: bool     # False if the snapshot ends before the target price
    bids_exhausted: bool   # True if the bid side could not absorb the inventory


class Book:
    """Immutable limit-order-book snapshot."""

    def __init__(self, bids: Sequence[Level], asks: Sequence[Level]):
        self.bids: List[Level] = sorted(((float(p), float(q)) for p, q in bids if q > 0),
                                        key=lambda x: -x[0])
        self.asks: List[Level] = sorted(((float(p), float(q)) for p, q in asks if q > 0),
                                        key=lambda x: x[0])
        if not self.bids or not self.asks:
            raise ValueError("book needs at least one bid and one ask")
        if self.bids[0][0] >= self.asks[0][0]:
            raise ValueError("crossed book")

    @property
    def mid(self) -> float:
        return 0.5 * (self.bids[0][0] + self.asks[0][0])

    @property
    def ask_coverage(self) -> float:
        """Relative distance from mid to the last visible ask."""
        return self.asks[-1][0] / self.mid - 1.0

    @property
    def bid_coverage(self) -> float:
        return 1.0 - self.bids[-1][0] / self.mid

    def ask_notional_within(self, x: float, ref: Optional[float] = None) -> float:
        """Quote value of asks priced at or below ref * (1 + x)."""
        ref = self.mid if ref is None else ref
        lim = ref * (1.0 + x)
        return sum(p * q for p, q in self.asks if p <= lim)

    def bid_notional_within(self, x: float, ref: Optional[float] = None) -> float:
        ref = self.mid if ref is None else ref
        lim = ref * (1.0 - x)
        return sum(p * q for p, q in self.bids if p >= lim)

    def round_trip_cost(self, delta: float, ref: Optional[float] = None) -> CostResult:
        """Buy every ask at or below ``ref * (1 + delta)``, then sell the
        acquired quantity back into the bid side, best bid first.

        Inventory the visible bids cannot absorb is valued at the lowest
        visible bid, which understates the cost (conservative).
        """
        if delta < 0:
            raise ValueError("delta must be non-negative")
        ref = self.mid if ref is None else ref
        target = ref * (1.0 + delta)
        tokens = spent = 0.0
        for p, q in self.asks:
            if p > target:
                break
            tokens += q
            spent += p * q
        covered = self.asks[-1][0] >= target
        left, proceeds = tokens, 0.0
        for p, q in self.bids:
            if left <= 0:
                break
            f = min(left, q)
            proceeds += p * f
            left -= f
        exhausted = left > 1e-12 * max(tokens, 1.0)
        if exhausted:
            proceeds += self.bids[-1][0] * left
        return CostResult(spent - proceeds, tokens, spent, proceeds, covered, exhausted)

    def depth_coefficient(self, delta: float, ref: Optional[float] = None) -> float:
        """D-hat = cost(delta) / delta^2: the linear-book coefficient implied by
        the round-trip cost at ``delta``."""
        if delta <= 0:
            raise ValueError("delta must be positive")
        return self.round_trip_cost(delta, ref).cost / (delta * delta)


class CostCurve:
    """Prefix-sum evaluator giving the same answer as ``Book.round_trip_cost``
    in O(log n) per call. Used for scanning many pushes over deep books."""

    def __init__(self, book: Book):
        self.book = book
        self._ap = [p for p, _ in book.asks]
        self._aq = [0.0] + list(accumulate(q for _, q in book.asks))
        self._av = [0.0] + list(accumulate(p * q for p, q in book.asks))
        self._bq = [0.0] + list(accumulate(q for _, q in book.bids))
        self._bv = [0.0] + list(accumulate(p * q for p, q in book.bids))

    def __call__(self, delta: float, ref: Optional[float] = None) -> CostResult:
        if delta < 0:
            raise ValueError("delta must be non-negative")
        b = self.book
        ref = b.mid if ref is None else ref
        target = ref * (1.0 + delta)
        i = bisect_right(self._ap, target)
        tokens, spent = self._aq[i], self._av[i]
        covered = self._ap[-1] >= target
        total_bid = self._bq[-1]
        if tokens <= total_bid:
            j = bisect_left(self._bq, tokens)          # first prefix holding >= tokens
            if j == 0:
                proceeds = 0.0
            else:
                proceeds = self._bv[j - 1] + (tokens - self._bq[j - 1]) * b.bids[j - 1][0]
            exhausted = False
        else:
            left = tokens - total_bid
            exhausted = left > 1e-12 * max(tokens, 1.0)
            proceeds = self._bv[-1] + b.bids[-1][0] * left
        return CostResult(spent - proceeds, tokens, spent, proceeds, covered, exhausted)


def linear_book(mid: float, D: float, max_delta: float, levels: int) -> Book:
    """Synthetic symmetric book whose round-trip cost approaches D * delta^2.

    Quote depth is uniform in relative price: each of ``levels`` price steps of
    width ``h = max_delta / levels`` carries ``D * h`` of quote value, placed at
    the centre of the step.
    """
    if not (0 < max_delta < 1):
        raise ValueError("max_delta must be in (0, 1) so that bids stay positive")
    h = max_delta / levels
    asks, bids = [], []
    for i in range(levels):
        x = (i + 0.5) * h
        asks.append((mid * (1 + x), D * h / mid))
        bids.append((mid * (1 - x), D * h / mid))
    return Book(bids, asks)


# --------------------------------------------------------------------------
# Weighted-median oracle
# --------------------------------------------------------------------------

def weighted_median_upper(prices: Sequence[float], weights: Sequence[float]) -> float:
    """Upper weighted median: the largest x such that the weight of sources
    priced at or above x is at least half the total weight.

    Tie-breaking of a real oracle at exactly half weight is implementation
    specific; the upper convention is the one most favourable to an attacker
    pushing prices up, hence the conservative choice here.
    """
    if len(prices) != len(weights) or not prices:
        raise ValueError("prices and weights must be non-empty and equal length")
    total = sum(weights)
    acc = 0.0
    for p, w in sorted(zip(prices, weights), key=lambda t: -t[0]):
        acc += w
        if acc >= total / 2.0 - 1e-12:
            return p
    return min(prices)  # pragma: no cover


def cheapest_majority(costs: Dict[str, float], weights: Dict[str, float],
                      total: Optional[float] = None, strict: bool = False) -> Tuple[float, Tuple[str, ...]]:
    """Cheapest set of venues whose combined weight is at least half the total.

    Moving exactly that set to the target price moves the (upper) weighted
    median to the target. Exhaustive search; the venue count is small.

    ``total`` is the weight of the whole oracle. By default it is the weight of
    the venues in ``costs``; pass it explicitly to search a subset of the
    venues (for example only those whose cost is known exactly) while keeping
    the majority threshold of the full oracle. Returns ``(inf, ())`` if the
    subset cannot reach half the total. With ``strict`` the set must hold more
    than half the total (the tie-breaking rule least favourable to the
    manipulator).
    """
    names = sorted(costs)
    if not names:
        raise ValueError("no venues")
    if total is None:
        total = sum(weights[n] for n in names)
    need = total / 2.0 + 1e-12 if strict else total / 2.0 - 1e-12
    if sum(weights[n] for n in names) < need:
        return float("inf"), ()
    best, best_set = float("inf"), tuple(names)
    for r in range(1, len(names) + 1):
        for sub in combinations(names, r):
            if sum(weights[n] for n in sub) >= need:
                c = sum(costs[n] for n in sub)
                if c < best:
                    best, best_set = c, sub
    return best, best_set


def oracle_cost(books: Dict[str, Book], weights: Dict[str, float], delta: float,
                ref: Optional[float] = None) -> Tuple[float, Tuple[str, ...], Dict[str, CostResult]]:
    """Static cost of moving a weighted-median oracle by ``delta``.

    Returns (cost, venues moved, per-venue results). ``ref`` is the common
    reference price (the oracle price before the push); by default each venue's
    own mid is used.
    """
    res = {n: b.round_trip_cost(delta, ref) for n, b in books.items()}
    cost, chosen = cheapest_majority({n: r.cost for n, r in res.items()}, weights)
    return cost, chosen, res
