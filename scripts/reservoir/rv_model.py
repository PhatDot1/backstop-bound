"""Arithmetic of the empirical section (docs/EMPIRICAL_PLAN.md). Pure Python,
no dependencies, so that it can be tested on synthetic data."""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Tuple


def s_obs(d: int, p_m: float, p_e: float) -> float:
    """Observed margin ratio of a takeover: how far the vault's entry price lies
    beyond the mark on the vault's favourable side. d = +1 inherited long."""
    return d * (p_m - p_e) / p_m


def backstop_threshold(max_leverage: float) -> float:
    return 1.0 / (3.0 * max_leverage)


def depth(px: Sequence[float], sz: Sequence[float], mid: float) -> Tuple[float, float, float]:
    """(V20, d_max, D_hat) of one side of a book: total notional of the visible
    levels, relative distance of the farthest from the mid, and the depth
    coefficient of the linear book with the same total (cost D * delta^2, so
    cumulative notional 2 * D * delta)."""
    v = sum(p * q for p, q in zip(px, sz))
    d_max = max(abs(p / mid - 1.0) for p in px)
    return v, d_max, (v / (2.0 * d_max) if d_max > 0 else float("inf"))


def k_lin(s: float, d_hat: float) -> float:
    """Static cap proxy 4 s D (Theorem 3, linear book, exit route)."""
    return 4.0 * s * d_hat


def ratio_to_cap(n: float, s: float, d_hat: float) -> float:
    """N / K_lin; a cap of zero or less (no forfeited margin) counts as exceeded."""
    k = k_lin(s, d_hat)
    return float("inf") if k <= 0 else n / k


def walk_slippage(q: float, px: Sequence[float], sz: Sequence[float], mid: float) -> Optional[float]:
    """Average relative slippage against the mid of trading q at once into the
    visible levels (nearest first); None if they do not hold q."""
    left, paid = q, 0.0
    for p, s in zip(px, sz):
        take = min(left, s)
        paid += take * p
        left -= take
        if left <= 1e-12 * max(q, 1.0):
            return abs(paid / q - mid) / mid
    return None


CLASSES = ("vault_takeover", "adl_settled", "vault_position_deleveraged",
           "builder_liquidator_takeover", "builder_adl_settled")


def event_class(validator_operated: bool, settled: str, account_is_vault: bool) -> str:
    """How a backstop liquidation was settled (docs/REVIEW.md, deviations of 0.3.0).

    vault_takeover: a child vault of the community vault took the position.
    adl_settled: closed directly against opposing traders by auto-deleveraging.
    vault_position_deleveraged: the liquidated account is itself a child vault.
    builder_*: the same two on builder-deployed venues, where the taker is the
    venue's liquidator account, not the community vault."""
    if account_is_vault:
        return "vault_position_deleveraged"
    if validator_operated:
        return "vault_takeover" if settled == "vault" else "adl_settled"
    return "builder_liquidator_takeover" if settled == "vault" else "builder_adl_settled"


# ------------------------------------------------------------------ episodes

@dataclass
class Episode:
    dex: str
    coin: str
    start: float                       # epoch seconds of the first takeover
    end: Optional[float] = None        # when the aggregate position was back near zero
    takeovers: int = 0
    n_usd: float = 0.0                 # sum of size * mark over the takeovers
    margin_usd: float = 0.0            # sum of d * size * (mark - entry)
    result: float = 0.0                # realised PnL less fees over the vault set's fills
    peak: float = 0.0                  # largest absolute aggregate position
    direction: int = 0                 # sign of the first inherited position
    first_event: Optional[int] = None
    events: List[int] = field(default_factory=list)
    close_usd: float = 0.0             # notional of fills that reduced the position
    close_qty: float = 0.0
    close_by_label: Dict[str, float] = field(default_factory=dict)
    close_within: Dict[str, float] = field(default_factory=dict)   # quantity closed within 60 s, 3600 s, 86400 s
    closed: bool = False
    residual: float = 0.0              # absolute position held just before the opening takeover
    last_takeover: Optional[float] = None
    clean: bool = True                 # the residual is within the tolerance of the peak

    @property
    def s(self) -> float:
        return self.margin_usd / self.n_usd if self.n_usd else float("nan")

    @property
    def loss_rate(self) -> float:
        return -self.result / self.n_usd if self.n_usd else float("nan")

    @property
    def close_vwap(self) -> Optional[float]:
        return self.close_usd / self.close_qty if self.close_qty else None


def chain_order(rows: List[dict]) -> List[dict]:
    """Fills of one account in one market that carry the same time stamp, put in
    the order in which they changed the position: each fill's start_position is
    the previous fill's start_position plus its signed size. The archive's
    trade ids do not always follow that order inside one block. Rows that do
    not link are left in the order given, after the linked ones."""
    if len(rows) < 2:
        return list(rows)

    def key(x: float) -> int:
        return int(round(x * 1e6))

    def end(r: dict) -> float:
        return r["start_position"] + (r["size"] if r["side"] == "buy" else -r["size"])
    by_start: Dict[int, List[dict]] = {}
    for r in rows:
        by_start.setdefault(key(r["start_position"]), []).append(r)
    ends: Dict[int, int] = {}
    for r in rows:
        ends[key(end(r))] = ends.get(key(end(r)), 0) + 1
    firsts = [r for r in rows if ends.get(key(r["start_position"]), 0) == 0]
    if len(firsts) != 1:
        return list(rows)
    out, cur = [], firsts[0]
    by_start[key(cur["start_position"])].remove(cur)
    while cur is not None:
        out.append(cur)
        nxt = by_start.get(key(end(cur)))
        cur = nxt.pop(0) if nxt else None
    seen = {id(r) for r in out}
    return out + [r for r in rows if id(r) not in seen]


def in_position_order(rows: List[dict]) -> List[dict]:
    """Rows sorted by time; inside one time stamp, each account's fills are put
    in chain order (accounts in order of first appearance)."""
    out: List[dict] = []
    i = 0
    while i < len(rows):
        j = i
        while j + 1 < len(rows) and rows[j + 1]["ts"] == rows[i]["ts"]:
            j += 1
        if j > i:
            groups: Dict[str, List[dict]] = {}
            for r in rows[i:j + 1]:
                groups.setdefault(r["address"], []).append(r)
            for g in groups.values():
                out.extend(chain_order(g))
        else:
            out.append(rows[i])
        i = j + 1
    return out


def build_episodes(rows: Iterable[dict], dex: str, coin: str, flat_tol: float = 0.01) -> Tuple[List[Episode], dict]:
    """Episodes of one market from the vault set's fills.

    rows: dicts with ts (epoch seconds), address, side ('buy'/'sell'), size,
    price, start_position, realized_pnl, fee, direction, takeover (bool: the
    vault's side of a backstop fill), mark (liquidation_mark_px), event_id.
    Rows must be sorted by ts. The aggregate position is the sum over the
    vault set's addresses of start_position plus the signed size of each
    address's latest fill.

    An episode opens at the first takeover made while no episode is open and
    closes when the absolute aggregate position is back within flat_tol of the
    episode's peak. ``residual`` is the absolute position held just before the
    opening takeover; an episode is ``clean`` if that residual is itself within
    flat_tol of the peak. Fills made while no episode is open are counted in
    the tally and skipped."""
    pos: Dict[str, float] = {}
    eps: List[Episode] = []
    tally = {"rows": 0, "rows_outside_episodes": 0, "open_at_start": False, "non_takeover_openings": 0,
             "pnl_outside_episodes": 0.0}
    cur: Optional[Episode] = None
    eps_abs = 1e-9
    for r in rows:
        tally["rows"] += 1
        a = r["address"]
        signed = r["size"] if r["side"] == "buy" else -r["size"]
        before = sum(pos.values()) if a in pos else sum(pos.values()) + r["start_position"]
        pos[a] = r["start_position"] + signed
        after = sum(pos.values())
        pnl = r["realized_pnl"] - r["fee"]
        if cur is None and r["takeover"]:
            cur = Episode(dex=dex, coin=coin, start=r["ts"], direction=1 if signed > 0 else -1,
                          first_event=r.get("event_id"), residual=abs(before))
        if cur is None:
            tally["rows_outside_episodes"] += 1
            tally["pnl_outside_episodes"] += pnl
            continue
        cur.result += pnl
        cur.peak = max(cur.peak, abs(after), abs(before))
        if r["takeover"]:
            d = 1 if signed > 0 else -1
            cur.takeovers += 1
            cur.last_takeover = r["ts"]
            cur.n_usd += r["size"] * r["mark"]
            cur.margin_usd += d * r["size"] * (r["mark"] - r["price"])
            if r.get("event_id") is not None and r["event_id"] not in cur.events:
                cur.events.append(r["event_id"])
        elif abs(after) < abs(before) - eps_abs:
            q = min(r["size"], abs(before) - abs(after))
            cur.close_qty += q
            cur.close_usd += q * r["price"]
            lab = r["direction"] + (" (taker)" if r.get("crossed") else " (maker)")
            cur.close_by_label[lab] = cur.close_by_label.get(lab, 0.0) + q * r["price"]
            for name, lim in (("1m", 60.0), ("1h", 3600.0), ("24h", 86400.0)):
                if r["ts"] - cur.start <= lim:
                    cur.close_within[name] = cur.close_within.get(name, 0.0) + q
        if abs(after) <= max(eps_abs, flat_tol * cur.peak):
            cur.end, cur.closed = r["ts"], True
            cur.clean = cur.residual <= max(eps_abs, flat_tol * cur.peak)
            eps.append(cur)
            cur = None
    if cur is not None:
        eps.append(cur)                 # still open when the data end
    return eps, tally


def build_episodes_first_run(rows: Iterable[dict], dex: str, coin: str, flat_tol: float = 0.01) -> Tuple[List[Episode], dict]:
    """The rule as first coded, kept because the first run of the tests used it
    (docs/REVIEW.md): a market in which the vault set held anything at its first
    fill, however small, yields no episode until the position is exactly zero.

    Episodes of one market from the vault set's fills.

    rows: dicts with ts (epoch seconds), address, side ('buy'/'sell'), size,
    price, start_position, realized_pnl, fee, direction, takeover (bool: the
    vault's side of a backstop fill), mark (liquidation_mark_px), event_id.
    Rows must be sorted by ts. The aggregate position is the sum over the
    vault set's addresses of start_position plus the signed size of each
    address's latest fill.

    An episode opens at the first takeover made while the aggregate position
    is zero (within tolerance) and closes when the absolute aggregate position
    is back within flat_tol of the episode's peak. Positions that exist before
    the first row, or that open without a takeover, are not episodes: their
    fills are counted in the returned tally and skipped."""
    pos: Dict[str, float] = {}
    eps: List[Episode] = []
    tally = {"rows": 0, "rows_outside_episodes": 0, "open_at_start": False, "non_takeover_openings": 0,
             "pnl_outside_episodes": 0.0}
    cur: Optional[Episode] = None
    blocked = False                     # inside a position that is not an episode
    first_seen: set = set()
    eps_abs = 1e-9
    for r in rows:
        tally["rows"] += 1
        a = r["address"]
        signed = r["size"] if r["side"] == "buy" else -r["size"]
        if a not in first_seen:
            first_seen.add(a)
            if abs(r["start_position"]) > eps_abs and cur is None and not blocked:
                blocked = True
                tally["open_at_start"] = True
        before = sum(pos.values()) if a in pos else sum(pos.values()) + r["start_position"]
        pos[a] = r["start_position"] + signed
        after = sum(pos.values())
        pnl = r["realized_pnl"] - r["fee"]
        if cur is None and not blocked:
            if r["takeover"] and abs(before) <= eps_abs + flat_tol * abs(signed):
                cur = Episode(dex=dex, coin=coin, start=r["ts"], direction=1 if signed > 0 else -1,
                              first_event=r.get("event_id"))
            elif abs(after) > eps_abs:
                blocked = True
                tally["non_takeover_openings"] += 1
        if cur is not None:
            cur.result += pnl
            cur.peak = max(cur.peak, abs(after), abs(before))
            if r["takeover"]:
                d = 1 if signed > 0 else -1
                cur.takeovers += 1
                cur.n_usd += r["size"] * r["mark"]
                cur.margin_usd += d * r["size"] * (r["mark"] - r["price"])
                if r.get("event_id") is not None and r["event_id"] not in cur.events:
                    cur.events.append(r["event_id"])
            elif abs(after) < abs(before) - eps_abs:
                q = min(r["size"], abs(before) - abs(after))
                cur.close_qty += q
                cur.close_usd += q * r["price"]
                lab = r["direction"] + (" (taker)" if r.get("crossed") else " (maker)")
                cur.close_by_label[lab] = cur.close_by_label.get(lab, 0.0) + q * r["price"]
                for name, lim in (("1m", 60.0), ("1h", 3600.0), ("24h", 86400.0)):
                    if r["ts"] - cur.start <= lim:
                        cur.close_within[name] = cur.close_within.get(name, 0.0) + q
            if abs(after) <= max(eps_abs, flat_tol * cur.peak):
                cur.end, cur.closed = r["ts"], True
                eps.append(cur)
                cur = None
        else:
            tally["rows_outside_episodes"] += 1
            tally["pnl_outside_episodes"] += pnl
            if blocked and abs(after) <= eps_abs:
                blocked = False
    if cur is not None:
        eps.append(cur)                 # still open when the data end
    return eps, tally


# ---------------------------------------------------------------- statistics

def quantiles(xs: Sequence[float], qs: Sequence[float] = (0.05, 0.25, 0.5, 0.75, 0.95)) -> List[Optional[float]]:
    v = sorted(x for x in xs if x is not None and not math.isnan(x))
    if not v:
        return [None for _ in qs]
    out = []
    for q in qs:
        k = q * (len(v) - 1)
        lo, hi = int(math.floor(k)), int(math.ceil(k))
        out.append(v[lo] + (v[hi] - v[lo]) * (k - lo))
    return out


def ranks(xs: Sequence[float]) -> List[float]:
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    r = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        for k in range(i, j + 1):
            r[order[k]] = (i + j) / 2.0 + 1.0
        i = j + 1
    return r


def spearman(xs: Sequence[float], ys: Sequence[float]) -> Optional[float]:
    if len(xs) < 3:
        return None
    rx, ry = ranks(xs), ranks(ys)
    mx, my = sum(rx) / len(rx), sum(ry) / len(ry)
    sxx = sum((a - mx) ** 2 for a in rx)
    syy = sum((b - my) ** 2 for b in ry)
    if sxx == 0 or syy == 0:
        return None
    return sum((a - mx) * (b - my) for a, b in zip(rx, ry)) / math.sqrt(sxx * syy)


def share_difference(groups: Sequence[Tuple[str, bool, bool]], n_boot: int = 2000, seed: int = 20261215) -> dict:
    """Difference in the share of losses between episodes above and at or below
    the cap, with a bootstrap interval that resamples clusters (UTC days).

    groups: (cluster, above_cap, lost) per episode."""
    def diff(items):
        a = [l for _, ab, l in items if ab]
        b = [l for _, ab, l in items if not ab]
        if not a or not b:
            return None
        return sum(a) / len(a) - sum(b) / len(b)
    by: Dict[str, list] = {}
    for g in groups:
        by.setdefault(g[0], []).append(g)
    keys = sorted(by)
    rng = random.Random(seed)
    boots = []
    for _ in range(n_boot):
        sample = []
        for _ in keys:
            sample.extend(by[keys[rng.randrange(len(keys))]])
        x = diff(sample)
        if x is not None:
            boots.append(x)
    boots.sort()
    a = [l for _, ab, l in groups if ab]
    b = [l for _, ab, l in groups if not ab]
    return {"above": len(a), "above_lost": sum(a), "at_or_below": len(b), "at_or_below_lost": sum(b),
            "share_lost_above": sum(a) / len(a) if a else None,
            "share_lost_at_or_below": sum(b) / len(b) if b else None,
            "difference": diff(list(groups)),
            "ci95": [boots[int(0.025 * len(boots))], boots[int(0.975 * len(boots)) - 1]] if len(boots) >= 100 else None,
            "clusters": len(keys), "resamples_used": len(boots)}


# ------------------------------------------------------------ classification

def c1_large(n_usd: float, vol24_usd: Optional[float]) -> bool:
    return n_usd >= 50_000.0 and vol24_usd is not None and vol24_usd > 0 and n_usd >= 0.01 * vol24_usd


def c2_kept_going(d: int, p_m: float, s: float, adverse_60m: Optional[float]) -> bool:
    """The price reached the mark displaced against the vault by max(2 s, 3 %)."""
    if adverse_60m is None:
        return False
    x = max(2.0 * s, 0.03)
    return adverse_60m <= p_m * (1.0 - x) if d == 1 else adverse_60m >= p_m * (1.0 + x)


def classify(c: Sequence[bool], accounts_within_5m: int) -> str:
    """c = (C1, C2, C3, C4, C5)."""
    if all(c):
        return "manipulation-shaped"
    return "ordinary cascade" if accounts_within_5m >= 5 else "other"


def c4_fresh_share(d: int, pos_before_liquidation: float, pos_72h_earlier: float) -> float:
    """Share of the position held just before the liquidation that was not
    already held 72 hours earlier (C4 asks for at least 0.8)."""
    held = d * pos_before_liquidation
    if held <= 0:
        return 0.0
    old = min(held, max(0.0, d * pos_72h_earlier))
    return (held - old) / held


def c5_winners(accounts: Sequence[Tuple[float, float]], q: float, top: int = 5, share: float = 0.5) -> Tuple[bool, float, float]:
    """C5. accounts: (size opened in the direction of the later move in the 72
    hours before, realised PnL in the market in the 24 hours after) for every
    other account. True if the five largest openers, or the five largest
    openers among those with a positive PnL afterwards, opened at least half of
    q together and their combined PnL afterwards is positive. Returns
    (met, combined opened size, combined PnL) of the set that met it, or of the
    five largest openers."""
    pos = sorted((a for a in accounts if a[0] > 0), key=lambda a: -a[0])
    first = pos[:top]
    for group in (first, [a for a in pos if a[1] > 0][:top]):
        size, pnl = sum(a[0] for a in group), sum(a[1] for a in group)
        if group and size >= share * q and pnl > 0:
            return True, size, pnl
    return False, sum(a[0] for a in first), sum(a[1] for a in first)
