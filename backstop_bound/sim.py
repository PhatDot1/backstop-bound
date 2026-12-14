"""Discrete-event simulator of the backstop manipulation on synthetic books.

The simulator exists to *validate* the closed forms in ``model.py`` with an
independent mechanism: literal order matching on spot books, a weighted-median
oracle published on a fixed clock, a perp venue with margin checks, book
liquidation, backstop takeover and optional bucket auto-deleveraging. It only
ever touches in-memory synthetic books; it has no network code.

Simplifications (also listed in the paper):

* mark price = oracle price;
* spot books are static: no replenishment, no arbitrage flow;
* the winning account withdraws everything above the transfer-margin floor at
  the peak and then abandons the position;
* fees and funding are zero.
"""

from __future__ import annotations

import heapq
import itertools
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from .book import Book, cheapest_majority, weighted_median_upper

VAULT = "vault"
THIRD = "third_party"


# --------------------------------------------------------------------------
# Spot side
# --------------------------------------------------------------------------

class SpotVenue:
    """Mutable spot book with a single aggressive participant."""

    def __init__(self, book: Book):
        self.asks: List[List[float]] = [[p, q] for p, q in book.asks]
        self.bids: List[List[float]] = [[p, q] for p, q in book.bids]
        self.support_bid: Optional[float] = None  # attacker's own resting bid
        self.inventory = 0.0
        self.cash = 0.0
        self._ref_mid = book.mid

    def mid(self) -> float:
        best_bid = self.bids[0][0] if self.bids else 0.0
        if self.support_bid is not None:
            best_bid = max(best_bid, self.support_bid)
        if not self.asks:
            # Ask side fully consumed: the venue prints the supported bid.
            return best_bid
        return 0.5 * (best_bid + self.asks[0][0])

    def lift_asks_to(self, price: float) -> None:
        """Buy every ask at or below ``price`` and rest a bid there."""
        while self.asks and self.asks[0][0] <= price:
            p, q = self.asks.pop(0)
            self.inventory += q
            self.cash -= p * q
        self.support_bid = price

    def unwind(self) -> None:
        """Cancel the support bid and sell the inventory into the bids."""
        self.support_bid = None
        last = self.bids[-1][0] if self.bids else 0.0
        while self.inventory > 1e-15 and self.bids:
            p, q = self.bids[0]
            f = min(q, self.inventory)
            self.cash += p * f
            self.inventory -= f
            if f >= q:
                self.bids.pop(0)
            else:
                self.bids[0][1] = q - f
        if self.inventory > 1e-15:
            # Same convention as Book.round_trip_cost: mark the remainder at
            # the lowest bid that was visible.
            self.cash += last * self.inventory
            self.inventory = 0.0


# --------------------------------------------------------------------------
# Perp side
# --------------------------------------------------------------------------

@dataclass
class Account:
    name: str
    collateral: float = 0.0
    qty: float = 0.0          # signed: >0 long, <0 short
    entry: float = 0.0
    deposited: float = 0.0
    withdrawn: float = 0.0
    last_partial: Optional[float] = None

    def equity(self, mark: float) -> float:
        return self.collateral + self.qty * (mark - self.entry)

    def notional(self, mark: float) -> float:
        return abs(self.qty) * mark

    def realise(self, mark: float) -> None:
        """Fold unrealised PnL into collateral and reset the entry price."""
        self.collateral = self.equity(mark)
        self.entry = mark


@dataclass
class PerpParams:
    maintenance: float                 # m
    backstop: float                    # b (< m)
    transfer_margin: float = 0.0       # w
    partial_threshold: float = 100_000.0
    partial_fraction: float = 0.2
    cooldown: float = 30.0
    bucket_capacity: float = float("inf")   # V


@dataclass
class SimResult:
    attacker_profit: float
    attacker_perp_net: float
    spot_cost: float
    peak_oracle_move: float
    final_oracle_move: float
    vault_loss_peak: float
    vault_final_pnl: float
    long_abandoned: bool
    third_party_pnl: float
    third_party_pnl_peak: float
    vault_breakeven: Optional[float]
    vault_qty: float
    venues_moved: Tuple[str, ...]
    adl_triggered: bool
    transfer_time: Optional[float]
    log: List[Tuple[float, str]] = field(default_factory=list)


class Simulation:
    def __init__(self, books: Dict[str, Book], weights: Dict[str, float], params: PerpParams,
                 *, notional: float, short_margin_ratio: float, target_move: float,
                 perp_asks: Sequence[Tuple[float, float]] = (),
                 oracle_interval: float = 3.0, step_interval: float = 1.0, steps: int = 40):
        self.venues = {n: SpotVenue(b) for n, b in books.items()}
        self.weights = dict(weights)
        self.params = params
        self.target_move = target_move
        self.oracle_interval = oracle_interval
        self.step_interval = step_interval
        self.steps = steps
        self.p0 = weighted_median_upper([v.mid() for v in self.venues.values()],
                                        [self.weights[n] for n in self.venues])
        self.mark = self.p0
        self.q = notional / self.p0
        self.notional = notional
        # Cheapest majority at the final target, decided on the static books.
        costs = {n: b.round_trip_cost(target_move, self.p0).cost for n, b in books.items()}
        self.planned_cost, self.chosen = cheapest_majority(costs, weights)
        self.accounts: Dict[str, Account] = {
            "short": Account("short"), "long": Account("long"),
            VAULT: Account(VAULT), THIRD: Account(THIRD),
        }
        # Self-trade at p0: the two attacker accounts take opposite sides.
        s_acc, l_acc = self.accounts["short"], self.accounts["long"]
        s_acc.qty, s_acc.entry = -self.q, self.p0
        l_acc.qty, l_acc.entry = self.q, self.p0
        self._deposit(s_acc, short_margin_ratio * notional)
        self._deposit(l_acc, notional)  # fully collateralised winning leg
        self.perp_asks: List[List[float]] = sorted([[p, q] for p, q in perp_asks])
        self.vault_bucket_collateral = 0.0
        self.vault_breakeven: Optional[float] = None
        self.vault_inherited_qty = 0.0
        self.transfer_time: Optional[float] = None
        self.adl = False
        self.peak_move = 0.0
        self.vault_loss_peak = 0.0
        self.third_peak = 0.0
        self.phase = "push"
        self.log: List[Tuple[float, str]] = []
        self._q: List[Tuple[float, int, str]] = []
        self._seq = itertools.count()

    # -- helpers ----------------------------------------------------------

    def _deposit(self, acc: Account, amount: float) -> None:
        acc.collateral += amount
        acc.deposited += amount

    def _push(self, t: float, kind: str) -> None:
        heapq.heappush(self._q, (t, next(self._seq), kind))

    def _oracle(self) -> float:
        return weighted_median_upper([v.mid() for v in self.venues.values()],
                                     [self.weights[n] for n in self.venues])

    def _vault_loss(self) -> float:
        v = self.accounts[VAULT]
        return max(-(v.collateral + v.qty * (self.mark - v.entry)), 0.0)

    @staticmethod
    def _trade(a: Account, b: Account, qty_to_a: float, price: float) -> None:
        """Move ``qty_to_a`` (signed) of position from b to a at ``price``.
        Both accounts realise their PnL at the trade price first."""
        for acc, dq in ((a, qty_to_a), (b, -qty_to_a)):
            acc.realise(price)
            acc.qty += dq
            if abs(acc.qty) < 1e-12:
                acc.qty = 0.0

    # -- liquidation engine -------------------------------------------------

    def _liquidate(self, t: float, acc: Account) -> None:
        P = self.params
        if acc.qty == 0:
            return
        eq, ntl = acc.equity(self.mark), acc.notional(self.mark)
        if eq >= P.maintenance * ntl:
            return
        # 1) book liquidation (only short positions have resting liquidity in
        #    this simulator: third-party asks).
        if acc.qty < 0 and self.perp_asks:
            size = -acc.qty
            in_cooldown = acc.last_partial is not None and t - acc.last_partial < P.cooldown
            if ntl > P.partial_threshold and not in_cooldown:
                size *= P.partial_fraction
                acc.last_partial = t
            # never fill beyond the account's bankruptcy price
            bankrupt_px = acc.entry + acc.collateral / (-acc.qty)
            while size > 1e-15 and self.perp_asks and self.perp_asks[0][0] <= bankrupt_px:
                px, q = self.perp_asks[0]
                f = min(q, size)
                self._trade(acc, self.accounts[THIRD], f, px)
                size -= f
                if f >= q:
                    self.perp_asks.pop(0)
                else:
                    self.perp_asks[0][1] = q - f
                self.log.append((t, f"book liquidation {f:.6g} @ {px:.6g}"))
            if acc.qty == 0:
                return
            acc.realise(self.mark)
            eq, ntl = acc.equity(self.mark), acc.notional(self.mark)
        # 2) backstop takeover
        if eq < P.backstop * ntl:
            v = self.accounts[VAULT]
            qty = acc.qty
            if v.qty != 0:
                v.realise(self.mark)
            v.entry = self.mark
            v.qty += qty
            v.collateral += eq
            acc.qty, acc.collateral, acc.entry = 0.0, 0.0, self.mark
            if acc.name == "short":
                self.transfer_time = t
                self.vault_inherited_qty = -qty
                self.vault_breakeven = self.mark + eq / (-qty)
            self.log.append((t, f"backstop takes {qty:.6g} of {acc.name} @ {self.mark:.6g} with {eq:.6g}"))

    def _maybe_adl(self, t: float) -> None:
        """Bucket exhausted: close the vault's position against the winning
        side at the price where the bucket's loss equals its capacity."""
        P, v = self.params, self.accounts[VAULT]
        if self.adl or v.qty >= 0 or P.bucket_capacity == float("inf"):
            return
        if self._vault_loss() < P.bucket_capacity:
            return
        zero_px = v.entry + (v.collateral + P.bucket_capacity) / (-v.qty)
        long = self.accounts["long"]
        size = min(-v.qty, long.qty)
        self._trade(v, long, size, zero_px)
        self.adl = True
        self.log.append((t, f"ADL {size:.6g} @ {zero_px:.6g}"))

    # -- events ---------------------------------------------------------------

    def run(self) -> SimResult:
        for i in range(1, self.steps + 1):
            self._push(i * self.step_interval, f"step:{i}")
        end_push = self.steps * self.step_interval
        k = 1
        while k * self.oracle_interval <= end_push + 4 * self.oracle_interval:
            self._push(k * self.oracle_interval, "oracle")
            k += 1
        t_peak = (k - 1) * self.oracle_interval
        self._push(t_peak + 0.1, "withdraw")
        self._push(t_peak + 0.2, "unwind")
        for j in range(1, 4):
            self._push(t_peak + 0.2 + j * self.oracle_interval, "oracle")
        while self._q:
            t, _, kind = heapq.heappop(self._q)
            if kind.startswith("step:"):
                i = int(kind.split(":")[1])
                tgt = self.p0 * (1.0 + self.target_move * i / self.steps)
                if i == self.steps:
                    tgt = self.p0 * (1.0 + self.target_move)
                for n in self.chosen:
                    self.venues[n].lift_asks_to(tgt)
            elif kind == "oracle":
                self.mark = self._oracle()
                for name in ("short", "long"):
                    self._liquidate(t, self.accounts[name])
                self._maybe_adl(t)
                if self.phase == "push":
                    self.peak_move = max(self.peak_move, self.mark / self.p0 - 1.0)
                    self.vault_loss_peak = max(self.vault_loss_peak, self._vault_loss())
                    self.third_peak = self.accounts[THIRD].equity(self.mark)
            elif kind == "withdraw":
                self._withdraw_long()
            elif kind == "unwind":
                self.phase = "unwind"
                for n in self.chosen:
                    self.venues[n].unwind()
        return self._result()

    def _withdraw_long(self) -> None:
        acc = self.accounts["long"]
        eq = acc.equity(self.mark)
        keep = self.params.transfer_margin * acc.notional(self.mark)
        amt = max(eq - keep, 0.0)
        acc.realise(self.mark)
        acc.collateral -= amt
        acc.withdrawn += amt

    def _result(self) -> SimResult:
        A = self.accounts
        # Equity left in the attacker's own accounts is counted as theirs.
        perp_net = sum(A[n].withdrawn - A[n].deposited + A[n].equity(self.mark)
                       for n in ("short", "long"))
        spot_pnl = sum(v.cash for v in self.venues.values())
        v = A[VAULT]
        return SimResult(
            attacker_profit=perp_net + spot_pnl,
            attacker_perp_net=perp_net,
            spot_cost=-spot_pnl,
            peak_oracle_move=self.peak_move,
            final_oracle_move=self.mark / self.p0 - 1.0,
            vault_loss_peak=self.vault_loss_peak,
            vault_final_pnl=v.equity(self.mark),
            long_abandoned=A["long"].qty == 0.0,
            third_party_pnl=A[THIRD].equity(self.mark),
            third_party_pnl_peak=self.third_peak,
            vault_breakeven=self.vault_breakeven,
            vault_qty=self.vault_inherited_qty,
            venues_moved=tuple(self.chosen),
            adl_triggered=self.adl,
            transfer_time=self.transfer_time,
            log=self.log,
        )


def run_attack(books: Dict[str, Book], weights: Dict[str, float], params: PerpParams,
               **kw) -> SimResult:
    """Convenience wrapper: build a ``Simulation`` and run it to completion."""
    return Simulation(books, weights, params, **kw).run()
