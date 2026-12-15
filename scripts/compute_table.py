#!/usr/bin/env python3
"""Turn a raw snapshot into the per-market table.

For each Hyperliquid perp market this computes the model inputs
(margin parameters, open interest, oracle-venue books) and the static safe cap

    K* = min( K_exit , K_withdraw ),
    K_exit     = min over delta of  C(delta) / (delta - s),
    K_withdraw = min over delta of  C(delta) / ((1 - w) delta - w),

where C is the static round-trip cost of moving the weighted-median oracle,
computed from the stored order books, s = 1 / (3 Lmax) is the backstop
threshold and w = max(1 / Lmax, 0.1) the transfer-margin floor. It then reports
the ratio of current open interest to K*.

Open interest here is one side of the market: the sum of the long positions,
which equals the sum of the short positions. That is the quantity N of the
model (one leg) and the most one actor could hold or the vault inherit.
Hyperliquid's ``openInterest`` field counts both sides
(``scripts/check_oi_unit.py``), so the field is halved; the field itself is
kept next to it as ``oi_reported_usd``.

Public REST books are truncated, so every reported cap is an *upper bound* on
the static cap: for each push it uses the cheapest set of venues holding half
the oracle weight among the venues whose cost is known exactly (see
``evaluate``). Open interest above that bound is above the static cap. A lower
bound over the pushes examined is reported next to it. The script also

* repeats the calculation net of trading fees and funding (``FEES``);
* repeats it with the margin of the highest margin tier, the most favourable
  case for the venue when one account holds the whole position;
* evaluates the perps whose oracle is Hyperliquid's own spot market from the
  aggregated Hyperliquid spot book;
* records what is public about the venue's own open-interest caps: the list
  of markets at their cap and the published caps of builder-deployed exchanges.

Markets that cannot be evaluated are listed with the reason rather than dropped.

    python scripts/compute_table.py [--snapshot ID]
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
import statistics
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backstop_bound import model as M                                 # noqa: E402
from backstop_bound.book import Book, CostCurve, cheapest_majority    # noqa: E402
sys.path.insert(0, str(ROOT / "scripts"))
from pull_snapshot import snapshots                                   # noqa: E402

RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "processed"
WEIGHTS = {"binance": 3.0, "okx": 2.0, "bybit": 2.0, "kraken": 1.0, "kucoin": 1.0,
           "gate": 1.0, "mexc": 1.0, "bitfinex": 1.0}
K_SCALE = {"kPEPE", "kBONK", "kSHIB", "kFLOKI", "kLUNC", "kNEIRO", "kDOGS"}
HL_PRIMARY = {"HYPE", "PURR"}      # oracle documented as Hyperliquid-spot based
PRICE_TOL = 0.05                   # venue mid must be within 5 % of the Hyperliquid oracle
GRID_POINTS = 120
DELTA_CAP = 5.0
# Hyperliquid's ``openInterest`` counts the long and the short side of every contract: across
# isolated trades it changes by up to twice the traded size (scripts/check_oi_unit.py). The
# model's N is one leg, so one side = field / OI_FIELD_SIDES.
OI_FIELD_SIDES = 2.0
# Costs outside the order book, used for the "net of fees" figures (Theorem 5).
# Perp fees: Hyperliquid base tier [S38]. Spot fee: an assumed 0.10 % per side,
# the base taker tier on the large venues. Funding: the documented cap [S39]
# paid by the winning leg for HOLD_HOURS at the pushed price (the worst case).
FEES = {"perp_taker": 0.00045, "perp_maker": 0.00015, "spot": 0.0010,
        "funding_cap_per_hour": 0.005, "hold_hours": 1.0}


def sig_step(px: float, sig: int) -> float:
    """Width of a price bucket when prices are aggregated to ``sig`` significant figures."""
    return 10.0 ** (math.floor(math.log10(px)) - (sig - 1)) if px > 0 else 0.0


@dataclass(frozen=True)
class AggResult:
    cost: float            # upper bound on the round-trip cost
    cost_lower: float      # lower bound on it
    tokens: float
    spent: float
    proceeds: float
    asks_covered: bool
    bids_exhausted: bool


class AggCurve:
    """Cost bounds from a price-aggregated book: levels are (price, size, step),
    where a level stands for all orders within ``step`` of its price on either
    side (the venue's rounding direction is not relied on).

    Upper bound for a target: buy every bucket that can hold an ask below the
    target, paying the top of the bucket, and sell into bids valued at the
    bottom of theirs. This buys at least what reaching the target needs, at no
    better prices. Lower bound: buy only buckets that lie wholly below the
    target at the bottom of the bucket and sell at the top of the bid buckets.
    """

    def __init__(self, asks, bids):
        self.asks, self.bids = list(asks), list(bids)
        self.mid = 0.5 * (self.asks[0][0] + self.bids[0][0])

    def _sell(self, tokens: float, sign: float):
        left, proceeds = tokens, 0.0
        for px, sz, st in self.bids:
            q = min(left, sz)
            proceeds += q * (px + sign * st)
            left -= q
            if left <= 1e-12 * max(tokens, 1.0):
                return proceeds, 0.0
        return proceeds, left

    def __call__(self, delta: float, ref=None) -> AggResult:
        target = (self.mid if ref is None else ref) * (1.0 + delta)
        tu = su = tl = sl = 0.0
        for px, sz, st in self.asks:
            if px - st < target or (st == 0.0 and px <= target):
                tu += sz
                su += sz * (px + st)
            if px + st <= target:
                tl += sz
                sl += sz * (px - st)
        last = self.asks[-1]
        covered = last[0] - last[2] >= target
        pu, left = self._sell(tu, -1.0)
        pl, left_l = self._sell(tl, +1.0)
        pl += left_l * (self.bids[-1][0] + self.bids[-1][2])
        return AggResult(su - pu, max(0.0, sl - pl), tu, su, pu, covered, left > 0.0)


AGGREGATED_SIG = {"bitfinex": 3}   # the P2 book endpoint aggregates prices to 3 significant figures


def load(path: Path):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f)


def parse_book(venue: str, resp) -> Book:
    if venue in ("binance", "mexc", "gate"):
        bids, asks = resp["bids"], resp["asks"]
    elif venue == "okx":
        bids, asks = resp["data"][0]["bids"], resp["data"][0]["asks"]
    elif venue == "bybit":
        bids, asks = resp["result"]["b"], resp["result"]["a"]
    elif venue == "kraken":
        d = next(iter(resp["result"].values()))
        bids, asks = d["bids"], d["asks"]
    elif venue == "kucoin":
        bids, asks = resp["data"]["bids"], resp["data"]["asks"]
    elif venue == "bitfinex":
        bids = [(r[0], r[2]) for r in resp if r[2] > 0]
        asks = [(r[0], -r[2]) for r in resp if r[2] < 0]
    else:
        raise ValueError(venue)
    return Book([(float(r[0]), float(r[1])) for r in bids], [(float(r[0]), float(r[1])) for r in asks])


def load_books(snap: Path, coin: str, oracle_px: float):
    """Return ({venue: Book}, {venue: reason excluded}, [fetch times])."""
    scale = 1000.0 if coin in K_SCALE else 1.0
    books, excluded, times = {}, {}, []
    for v in WEIGHTS:
        p = snap / "spot" / v / f"{coin}.json.gz"
        if not p.exists():
            excluded[v] = "not fetched"
            continue
        rec = load(p)
        if rec.get("response") is None:
            excluded[v] = "no book returned (not listed or request refused)"
            continue
        try:
            b = parse_book(v, rec["response"])
        except Exception as e:
            excluded[v] = f"unparseable book: {type(e).__name__}"
            continue
        dev = b.mid * scale / oracle_px - 1.0
        if abs(dev) > PRICE_TOL:
            excluded[v] = f"mid deviates {dev:+.1%} from oracle (different asset or stale)"
            continue
        if v in AGGREGATED_SIG:
            n = AGGREGATED_SIG[v]
            b = AggCurve([(p, q, sig_step(p, n)) for p, q in b.asks], [(p, q, sig_step(p, n)) for p, q in b.bids])
        books[v] = b
        times.append(rec["fetched_at_utc"])
    return books, excluded, times


def evaluate(books: dict, s: float, w: float, fees: dict | None = None, linear: bool = True,
             ref: float | None = None, extra_weight: float = 0.0):
    """Numerical caps on the stored books.

    A venue is *clean* at a push if its asks are visible up to the target and
    its bids take the inventory back; its static cost is then exact. A venue
    that is not clean contributes a lower bound (it must at least buy what is
    visible). For each push this computes

    * ``c_ub``: the cheapest set holding half the oracle weight among clean
      venues only. The true cheapest majority costs no more, so
      ``c_ub / phi`` is an upper bound on the static cap;
    * ``c_lb``: the cheapest majority over all venues with their lower bounds,
      a lower bound on the static cost.

    ``cap`` is the minimum of ``c_ub / phi`` over the grid; ``exact`` says
    whether at that push the two coincide. ``cap_lower_on_range`` is the
    minimum of ``c_lb / phi`` over pushes up to the largest one examined.

    With ``fees`` the spot fee is added to every venue's cost and the perp fees
    and funding are taken off the gain (Theorem 5).

    ``ref`` is the price every venue must be moved from (the oracle price in
    the venue's units), so that all venues reach the same target.

    ``extra_weight`` is oracle weight that was not observed (venues dropped by
    the price check, Hyperliquid spot, an external perpetual input). The
    ``robust`` case treats it as weight that cannot be moved and requires a
    strict majority of the enlarged total; the lower bound treats it as weight
    that moves for free. The ``majority`` case ignores it and uses the
    at-least-half convention over the observed venues.
    """
    weights = {v: WEIGHTS.get(v, 1.0) for v in books}
    total = sum(weights.values())
    curves = {v: (b if isinstance(b, AggCurve) else CostCurve(b)) for v, b in books.items()}
    out = {"weight_total": total, "weight_unobserved": extra_weight}
    lb_weights = dict(weights)
    if extra_weight > 0:
        lb_weights["_unobserved"] = extra_weight
    fs = fees["spot"] if fees else 0.0
    if fees:
        a = fees["perp_taker"] + fees["funding_cap_per_hour"] * fees["hold_hours"]   # scales with 1 + delta
        k = fees["perp_taker"] + fees["perp_maker"]                                    # opening both legs
    else:
        a = k = 0.0

    def cost(r):
        return r.cost + fs * (r.spent + r.proceeds)

    def scan(gain, lo):
        best = {"majority": None, "all_venues": None, "robust": None}
        top = {"majority": None, "all_venues": None, "robust": None}
        lower = {"majority": [], "all_venues": [], "robust": []}
        lo *= 1.02
        for i in range(GRID_POINTS):
            d = lo * (DELTA_CAP / lo) ** (i / (GRID_POINTS - 1))
            den = gain(d)
            if den <= 0:
                continue
            res = {v: c(d, ref) for v, c in curves.items()}
            costs = {v: cost(r) for v, r in res.items()}
            clean = {v: costs[v] for v, r in res.items() if r.asks_covered and not r.bids_exhausted}
            lows = {v: (r.cost_lower if isinstance(r, AggResult) else costs[v]) for v, r in res.items()}
            if extra_weight > 0:
                lows["_unobserved"] = 0.0
            c_lb, set_lb = cheapest_majority(lows, lb_weights)
            # "exact": the cheapest majority of the observed venues is fully visible at this push
            _, set_obs = cheapest_majority({v: lows[v] for v in res}, weights)
            c_ub, set_ub = cheapest_majority(clean, weights, total) if clean else (math.inf, ())
            c_rb, set_rb = (cheapest_majority(clean, weights, total + extra_weight, strict=True)
                            if clean else (math.inf, ()))
            all_clean = len(clean) == len(res)
            cases = {"majority": (c_ub, set_ub, c_lb, set(set_obs) <= set(clean)
                                  and not any(isinstance(res[v], AggResult) for v in set_obs)),
                     "robust": (c_rb, set_rb, c_lb, False),
                     "all_venues": (sum(costs.values()) if all_clean else math.inf, tuple(sorted(res)),
                                    sum(lows[v] for v in res), all_clean)}
            for key, (c, vs, cl, exact) in cases.items():
                lower[key].append((d, cl / den))
                if not math.isfinite(c):
                    continue
                top[key] = d
                if best[key] is None or c / den < best[key]["cap"]:
                    best[key] = {"cap": c / den, "delta": d, "venues": list(vs), "cost": c, "exact": exact}
        for key in best:
            if best[key] is not None:
                best[key]["max_delta_examined"] = top[key]
                best[key]["minimum_at_edge"] = best[key]["delta"] >= top[key] * (1 - 1e-12)
                best[key]["cap_lower_on_range"] = min(x for d, x in lower[key] if d <= top[key] * (1 + 1e-12))
        return best

    def exit_gain(d):
        return d - s - k - a * (1 + d)

    def withdraw_gain(d):
        return (1 - w) * d - w - k - a * (1 + d)

    lo_e = (s + k + a) / (1 - a)
    lo_w = (w + k + a) / (1 - w - a)
    out["exit"] = scan(exit_gain, lo_e)
    out["withdraw"] = scan(withdraw_gain, lo_w)
    out["linear"] = None
    if linear:
        # closed-form comparison: D-hat read at delta = 2 s on the cheapest clean majority
        res = {v: c(2 * s, ref) for v, c in curves.items()}
        clean = {v: r.cost for v, r in res.items() if r.asks_covered and not r.bids_exhausted}
        c_maj, chosen = cheapest_majority(clean, weights, total) if clean else (math.inf, ())
        if math.isfinite(c_maj):
            d_hat = c_maj / (2 * s) ** 2
            out["linear"] = {"D_hat": d_hat, "cap": M.safe_cap_linear(d_hat, s)}
    return out


def combine(ev: dict, key: str):
    """Minimum over the two routes for one oracle assumption; None if the exit
    route could not be evaluated."""
    e, wd = ev["exit"][key], ev["withdraw"][key]
    if e is None:
        return None
    cands = [("exit", e)] + ([("withdraw", wd)] if wd else [])
    route, b = min(cands, key=lambda t: t[1]["cap"])
    # the lower bound holds on the pushes both routes cover
    lows = [e["cap_lower_on_range"]] + ([wd["cap_lower_on_range"]] if wd else [])
    return {"cap": b["cap"], "route": route, "delta": b["delta"], "venues": b["venues"],
            "max_delta_examined": b["max_delta_examined"], "minimum_at_edge": b["minimum_at_edge"],
            "exact": b["exact"], "cap_lower_on_range": min(lows),
            "cap_exit": e["cap"], "cap_withdraw": wd["cap"] if wd else None}


def hl_spot_book(snap: Path, coin: str):
    """Book of the Hyperliquid spot market behind a Hyperliquid-spot oracle,
    assembled from the aggregated ``l2Book`` responses (20 levels per side at
    each of five price resolutions).

    Aggregated asks are reported at the upper edge of their price bucket and
    bids at the lower edge. Where resolutions overlap, asks are counted twice
    and bids not at all. Each of these choices raises the computed cost, so the
    book gives an upper bound on the static cost. Returns (Book, fetch times)
    or (None, []).
    """
    asks, bids, times = [], [], []
    for sig in ("full", 5, 4, 3, 2):
        p = snap / "hyperliquid" / "spot_l2Book" / f"{coin}_sig{sig}.json.gz"
        if not p.exists():
            continue
        rec = load(p)
        n = None if sig == "full" else sig
        b, a = ([(float(x["px"]), float(x["sz"]), sig_step(float(x["px"]), n) if n else 0.0) for x in side]
                for side in rec["response"]["levels"])
        times.append(rec["fetched_at_utc"])
        if not asks:
            asks, bids = a, b
            continue
        # a coarser ask bucket is added whenever it can reach above the finer layers (it may
        # overlap them: double counting raises the cost); a coarser bid bucket only when it
        # lies wholly below them (omitting bids raises the cost)
        asks += [x for x in a if x[0] > asks[-1][0]]
        bids += [x for x in b if x[0] + x[2] < bids[-1][0] - bids[-1][2]]
    if not asks or not bids:
        return None, []
    return AggCurve(asks, bids), times


def perp_absorption(snap: Path, coin: str, s: float):
    p = snap / "hyperliquid" / "l2Book_sig3" / f"{coin}.json.gz"
    if not p.exists():
        return None, None
    lv = load(p)["response"]["levels"]
    try:
        b = Book([(float(x["px"]), float(x["sz"])) for x in lv[0]],
                 [(float(x["px"]), float(x["sz"])) for x in lv[1]])
    except Exception:
        return None, None
    return b.ask_notional_within(s), b.ask_coverage >= s


def spot_ticker(coin: str) -> str:
    return coin[1:] if coin in K_SCALE else coin


def builder_rows(snap: Path):
    """Open interest and published caps of builder-deployed exchanges.

    A published per-market cap limits the two-sided figure the venue reports
    (measured on a builder-deployed market of the venue's testnet, see
    scripts/check_cap_unit.py), so the use of a cap, ``oi_over_cap``, is the
    reported two-sided notional divided by the cap. ``at_oi_cap`` says whether
    the market is on the venue's 'at cap' list, which on the testnet began at
    about 0.9 of the cap."""
    rows, dexs = [], []
    base = snap / "hyperliquid" / "dex"
    for d in sorted(base.iterdir()) if base.exists() else []:
        try:
            lim = load(d / "perpDexLimits.json.gz")["response"]
            meta, ctxs = load(d / "metaAndAssetCtxs.json.gz")["response"]
            at = set(load(d / "perpsAtOpenInterestCap.json.gz")["response"])
        except Exception:
            continue
        caps = {k: float(v) for k, v in (lim or {}).get("coinToOiCap", [])}
        n0, oi_dex = len(rows), 0.0
        for a, c in zip(meta["universe"], ctxs):
            if a.get("isDelisted"):
                continue
            reported = float(c["openInterest"]) * float(c["markPx"] or 0.0)
            oi = reported / OI_FIELD_SIDES
            oi_dex += oi
            cap = caps.get(a["name"])
            rows.append({"dex": d.name, "coin": a["name"], "max_leverage": float(a["maxLeverage"]),
                         "oi_usd": oi, "oi_reported_usd": reported, "oi_cap_usd": cap,
                         "at_oi_cap": a["name"] in at,
                         "oi_over_cap": reported / cap if cap else None})
        dexs.append({"dex": d.name, "markets": len(rows) - n0, "oi_usd": oi_dex,
                     "oi_reported_usd": oi_dex * OI_FIELD_SIDES,
                     "total_oi_cap_usd": float(lim["totalOiCap"]) if lim else None,
                     "oi_size_cap_per_market": float(lim["oiSzCapPerPerp"]) if lim else None})
    return rows, dexs


def coverage(rows):
    """Open interest by class. 'above': open interest exceeds an upper bound on
    the static cap. 'below_on_range': it is at or below a lower bound valid for
    every push examined. 'undetermined': between the two."""
    out = {"oi_listed_usd": sum(r["oi_usd"] for r in rows),
           "oi_reported_listed_usd": sum(r["oi_reported_usd"] for r in rows), "markets": len(rows)}
    for k in ("above", "below_on_range", "undetermined"):
        rs = [r for r in rows if r.get("classification") == k]
        out[k] = {"markets": len(rs), "oi_usd": sum(r["oi_usd"] for r in rs)}
    rs = [r for r in rows if r.get("classification") is None]
    out["not_evaluated"] = {"markets": len(rs), "oi_usd": sum(r["oi_usd"] for r in rs)}
    for key in ("robust", "s_initial"):
        rs = [r for r in rows if r.get(key)]
        ab = [r for r in rs if r[key]["ratio_oi_to_cap"] > 1]
        out[key] = {"evaluated": len(rs), "above": len(ab), "oi_above_usd": sum(r["oi_usd"] for r in ab),
                    "above_not_at_cap": sum(1 for r in ab if not r["at_oi_cap"]),
                    "oi_above_not_at_cap_usd": sum(r["oi_usd"] for r in ab if not r["at_oi_cap"]),
                    "median_ratio": statistics.median(r[key]["ratio_oi_to_cap"] for r in rs) if rs else None,
                    "max_ratio": max((r[key]["ratio_oi_to_cap"] for r in rs), default=None)}
    tie = [r for r in rows if r.get("majority") and r["majority"].get("weight_of_set") is not None
           and abs(r["majority"]["weight_of_set"] - r["weight_used"] / 2.0) < 1e-9]
    out["set_at_exactly_half"] = {"markets": len(tie), "oi_usd": sum(r["oi_usd"] for r in tie)}
    return out


def top_tier_summary(rows):
    rs = [r for r in rows if r.get("top_tier") and r["top_tier"]["cap"]]
    return {"markets_with_tiers": len(rs),
            "exceeding_at_top_tier": sum(1 for r in rs if r["top_tier"]["ratio_oi_to_cap"] > 1),
            "oi_usd": sum(r["oi_usd"] for r in rs),
            "oi_exceeding_usd": sum(r["oi_usd"] for r in rs if r["top_tier"]["ratio_oi_to_cap"] > 1)}


def venue_caps(rows):
    """What is public about the venue's own caps on its validator-operated
    markets: which markets are on its 'at cap' list. Proposition 2 of the
    paper: a market not on the list has a cap above its open interest; a
    listed market has a cap of at most open interest divided by the listing
    threshold (about 0.9 where it was measured, on the testnet). The keys keep
    the name 'at_cap' for 'on the list'."""
    at = [r for r in rows if r["at_oi_cap"]]
    return {"at_cap": [{"coin": r["coin"], "oi_usd": r["oi_usd"], "K_star": r.get("K_star"),
                        "ratio_oi_to_cap": r.get("ratio_oi_to_cap")} for r in at],
            "markets": len(rows),
            "not_at_cap_above_K_star": sum(1 for r in rows if not r["at_oi_cap"] and r.get("classification") == "above"),
            "at_cap_above_K_star": sum(1 for r in at if r.get("classification") == "above"),
            "smallest_ratio_not_at_cap_above_K_star": min(
                (r["ratio_oi_to_cap"] for r in rows if not r["at_oi_cap"] and r.get("classification") == "above"),
                default=None)}


def builder_summary(b_rows):
    capped = [r for r in b_rows if r["oi_cap_usd"]]
    out = {"markets": len(b_rows), "oi_usd": sum(r["oi_usd"] for r in b_rows),
           "oi_reported_usd": sum(r["oi_reported_usd"] for r in b_rows),
           "markets_with_cap": len(capped), "caps_sum_usd": sum(r["oi_cap_usd"] for r in capped),
           "at_cap": sum(1 for r in b_rows if r["at_oi_cap"]),
           "cap_unit": "both sides: the cap is compared with the reported two-sided notional "
                       "(one builder-deployed market on the venue's testnet, scripts/check_cap_unit.py)"}
    u = sorted(r["oi_over_cap"] for r in capped)
    out.update({"utilisation_median": statistics.median(u) if u else None,
                "utilisation_max": u[-1] if u else None,
                "above_90pct_of_cap": sum(1 for x in u if x >= 0.9),
                "above_cap": sum(1 for x in u if x > 1.0)})
    return out


def summarise(rs, key_ratio):
    ev = [r for r in rs if r.get(key_ratio) is not None]
    ratios = sorted(r[key_ratio] for r in ev)
    return {"markets": len(rs), "evaluated": len(ev),
            "exceeding": sum(1 for x in ratios if x > 1),
            "not_evaluated": len(rs) - len(ev),
            "median_ratio": statistics.median(ratios) if ratios else None,
            "min_ratio": ratios[0] if ratios else None,
            "max_ratio": ratios[-1] if ratios else None}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot", default=None)
    args = ap.parse_args()
    snaps = snapshots(RAW)
    if not snaps and not args.snapshot:
        print("no raw snapshot under data/raw/: raw exchange data are not redistributed (see DATA.md); "
              "collect one with scripts/pull_snapshot.py --new")
        return 2
    snap = RAW / args.snapshot if args.snapshot else snaps[-1]
    manifest = json.loads((snap / "manifest.json").read_text())
    mac = load(snap / "hyperliquid" / "metaAndAssetCtxs.json.gz")
    at_cap = set(load(snap / "hyperliquid" / "perpsAtOpenInterestCap.json.gz")["response"])
    meta, ctxs = mac["response"]
    tables = {int(k): v for k, v in meta["marginTables"]}
    all_times = [mac["fetched_at_utc"]]
    rows = []
    for a, c in zip(meta["universe"], ctxs):
        if a.get("isDelisted") or a["name"] not in manifest["markets"]:
            continue
        coin, lmax = a["name"], float(a["maxLeverage"])
        tiers = (tables.get(a.get("marginTableId"), {}).get("marginTiers")
                 or [{"lowerBound": "0.0", "maxLeverage": lmax}])
        oracle, mark = float(c["oraclePx"]), float(c["markPx"])
        oi_reported = float(c["openInterest"]) * mark       # both sides, as the venue reports it
        oi_usd = oi_reported / OI_FIELD_SIDES               # one side: the model's N
        s = M.backstop_fraction(lmax)
        w = max(1.0 / lmax, 0.1)
        row = {"coin": coin, "max_leverage": lmax, "margin_tiers": tiers, "s": s, "w": w,
               "oracle_px": oracle, "mark_px": mark, "oi_usd": oi_usd, "oi_reported_usd": oi_reported,
               "at_oi_cap": coin in at_cap,
               "day_volume_usd": float(c["dayNtlVlm"])}
        books, excluded, times = load_books(snap, coin, oracle)
        upper_only = False
        if coin in HL_PRIMARY:
            # documented oracle: Hyperliquid spot only (plus one external perp input,
            # which the at-least-half convention lets the manipulator ignore)
            b, times = hl_spot_book(snap, coin)
            books, excluded = {}, {v: "not part of this oracle (documented as Hyperliquid spot)" for v in WEIGHTS}
            if b is None:
                excluded["hyperliquid_spot"] = "not fetched"
            elif abs(b.mid / oracle - 1.0) > PRICE_TOL:   # AggCurve has .mid
                excluded["hyperliquid_spot"] = "mid deviates from oracle"
            else:
                books, upper_only = {"hyperliquid_spot": b}, True
        all_times += times
        row["venues_used"] = sorted(books)
        row["venues_excluded"] = excluded
        row["perp_asks_within_s_usd"], row["perp_book_covers_s"] = perp_absorption(snap, coin, s)
        ref = oracle / (1000.0 if coin in K_SCALE else 1.0)
        # oracle weight not observed: venues dropped by the price check, plus one unit for
        # Hyperliquid spot or an external perpetual input (for the Hyperliquid-spot oracles the
        # external perpetual input has the same weight as the spot market)
        extra = 1.0 + sum(WEIGHTS[v] for v, why in excluded.items() if v in WEIGHTS and why.startswith("mid deviates"))
        row["weight_unobserved"] = extra
        if not books:
            row["status"] = "not evaluated: no oracle-venue spot book found"
        else:
            ev = evaluate(books, s, w, ref=ref, extra_weight=extra)
            row["weight_used"] = ev["weight_total"]
            row["linear"] = ev["linear"]
            row["majority"], row["all_venues"] = combine(ev, "majority"), combine(ev, "all_venues")
            m = row["majority"]
            if m is None:
                row["status"] = "not evaluated: no half of the oracle weight is visible beyond the backstop threshold"
            else:
                if upper_only:
                    m["exact"] = False
                    m["cap_lower_on_range"] = None
                    row["all_venues"] = None
                m["weight_of_set"] = sum(WEIGHTS.get(v, 1.0) for v in m["venues"])
                rb = combine(ev, "robust")
                if rb:
                    row["robust"] = {"cap": rb["cap"], "delta": rb["delta"], "venues": rb["venues"],
                                     "ratio_oi_to_cap": oi_usd / rb["cap"]}
                si = combine(evaluate(books, 1.0 / lmax, w, linear=False, ref=ref, extra_weight=extra), "majority")
                if si:
                    row["s_initial"] = {"s": 1.0 / lmax, "cap": si["cap"], "ratio_oi_to_cap": oi_usd / si["cap"]}
                row["K_star"] = m["cap"]
                row["ratio_oi_to_cap"] = oi_usd / m["cap"] if m["cap"] > 0 else math.inf
                if row["all_venues"]:
                    row["ratio_oi_to_cap_all_venues"] = oi_usd / row["all_venues"]["cap"]
                lo = m["cap_lower_on_range"]
                row["classification"] = ("above" if oi_usd > m["cap"] else
                                         "below_on_range" if (lo is not None and oi_usd <= lo) else "undetermined")
                row["status"] = ("upper bound from the aggregated Hyperliquid spot book" if upper_only else
                                 "upper bound: cheapest majority not fully visible" if not m["exact"] else
                                 "evaluated; minimum at edge of visible range" if m["minimum_at_edge"] else
                                 "evaluated")
                # net of fees and funding (Theorem 5)
                net = combine(evaluate(books, s, w, fees=FEES, linear=False, ref=ref, extra_weight=extra), "majority")
                if net:
                    row["net"] = {"cap": net["cap"], "route": net["route"], "delta": net["delta"],
                                  "ratio_oi_to_cap": oi_usd / net["cap"]}
                # the highest margin tier: one account holding the whole position
                l_top = min(float(x["maxLeverage"]) for x in tiers)
                if l_top < lmax:
                    tt = combine(evaluate(books, M.backstop_fraction(l_top), max(1.0 / l_top, 0.1), linear=False,
                                          ref=ref, extra_weight=extra), "majority")
                    row["top_tier"] = {"max_leverage": l_top, "s": M.backstop_fraction(l_top),
                                       "cap": tt["cap"] if tt else None,
                                       "ratio_oi_to_cap": oi_usd / tt["cap"] if tt else None}
        rows.append(row)

    # ---- Lighter (market-level parameters only) ---------------------------------
    lighter_rows, lighter_time = [], None
    lp = snap / "lighter" / "orderBookDetails.json.gz"
    by_coin = {r["coin"]: r for r in rows}
    if lp.exists():
        rec = load(lp)
        lighter_time = rec["fetched_at_utc"]
        all_times.append(lighter_time)
        for d in rec["response"].get("order_book_details", []):
            if d.get("market_type") != "perp" or d.get("status") != "active":
                continue
            sym = d["symbol"]
            hl_name = "k" + sym[4:] if sym.startswith("1000") else sym
            im = d["min_initial_margin_fraction"] / 1e4
            mm = d["maintenance_margin_fraction"] / 1e4
            co = d["closeout_margin_fraction"] / 1e4
            # Lighter's open_interest counts one side (scripts/check_oi_unit.py --lighter): used as reported
            lr = {"symbol": sym, "initial_margin": im, "maintenance_margin": mm, "closeout_margin": co,
                  "oi_usd": float(d["open_interest_usd"]) if d.get("open_interest_usd") else None,
                  "strategy_index": d.get("strategy_index"), "cap_over_depth": 4.0 * co,
                  "K_star_proxy": None, "ratio_oi_to_cap_proxy": None,
                  "proxy_status": "no matching spot books in snapshot"}
            hl = by_coin.get(hl_name)
            if hl and hl.get("venues_used") and hl_name not in HL_PRIMARY and 0 < co and 0 < im < 1:
                books, _, _ = load_books(snap, hl_name, hl["oracle_px"])
                if books:
                    cm = combine(evaluate(books, co, im, ref=hl["oracle_px"] / (1000.0 if hl_name in K_SCALE else 1.0)),
                                 "majority")
                    if cm is None:
                        lr["proxy_status"] = "visible books cover no push beyond the close-out threshold"
                    else:
                        lr["K_star_proxy"] = cm["cap"]
                        lr["ratio_oi_to_cap_proxy"] = (lr["oi_usd"] / cm["cap"]
                                                       if (lr["oi_usd"] and cm["cap"] > 0) else None)
                        lr["proxy_status"] = ("evaluated; minimum at edge of visible range"
                                              if cm["minimum_at_edge"] else "evaluated")
            lighter_rows.append(lr)

    for r in rows:
        if r.get("net"):
            r["net_ratio"] = r["net"]["ratio_oi_to_cap"]
    b_rows, dexs = builder_rows(snap)
    caps_block = venue_caps(rows)
    result = {
        "snapshot_id": snap.name,
        "snapshot_complete": manifest.get("complete", False),
        "window_start_utc": min(all_times), "window_end_utc": max(all_times),
        "venue_level_fetched_at_utc": mac["fetched_at_utc"],
        "lighter_fetched_at_utc": lighter_time,
        "assumptions": {
            "oracle_weights": WEIGHTS, "price_tolerance": PRICE_TOL,
            "s": "1 / (3 * maxLeverage)  (two thirds of maintenance margin)",
            "w": "max(1 / maxLeverage, 0.1)  (transfer margin requirement)",
            "attackable_notional": "one side of current open interest at mark: the venue's field, which "
                                   "counts both sides, divided by two",
            "oi_field_sides": OI_FIELD_SIDES,
            "direction": "upward push only",
            "delta_grid": f"{GRID_POINTS} geometric points up to {DELTA_CAP}",
        },
        "summary": summarise(rows, "ratio_oi_to_cap"),
        "summary_all_venues": summarise([r for r in rows if r.get("ratio_oi_to_cap") is not None],
                                        "ratio_oi_to_cap_all_venues"),
        "status_counts": {},
        "coverage": coverage(rows),
        "net_of_fees": {"fees": FEES, **summarise([r for r in rows if r.get("net")], "net_ratio")},
        "top_tier": top_tier_summary(rows),
        "venue_caps": caps_block,
        "builder_dexes": dexs,
        "builder_summary": builder_summary(b_rows),
        "builder": sorted(b_rows, key=lambda r: -r["oi_usd"]),
        "lighter_summary": summarise(lighter_rows, "ratio_oi_to_cap_proxy"),
        "hyperliquid": sorted(rows, key=lambda r: -(r.get("ratio_oi_to_cap") or -1)),
        "lighter": sorted(lighter_rows, key=lambda r: -(r.get("ratio_oi_to_cap_proxy") or -1)),
    }
    for r in rows:
        result["status_counts"][r["status"]] = result["status_counts"].get(r["status"], 0) + 1
    out_dir = OUT / snap.name
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "markets.json").write_text(json.dumps(result, indent=1))
    (OUT / "latest.json").write_text(json.dumps(result, indent=1))
    with open(out_dir / "hyperliquid_markets.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["coin", "max_leverage", "s", "w", "oi_usd", "at_oi_cap", "K_star", "binding_route",
                     "delta_at_minimum", "max_delta_examined", "K_exit", "K_withdraw", "K_linear_4sD",
                     "ratio_oi_to_cap", "K_star_all_venues", "ratio_oi_to_cap_all_venues",
                     "perp_asks_within_s_usd", "status", "venues_used", "classification", "K_star_lower_on_range",
                     "K_star_net_of_fees", "ratio_net_of_fees", "K_star_top_tier",
                     "K_star_strict_majority_with_unobserved_weight", "K_star_at_initial_margin",
                     "oi_reported_both_sides_usd"])
        for r in result["hyperliquid"]:
            m, av, ln = r.get("majority") or {}, r.get("all_venues") or {}, r.get("linear") or {}
            wr.writerow([r["coin"], r["max_leverage"], f"{r['s']:.6f}", f"{r['w']:.6f}", f"{r['oi_usd']:.2f}",
                         r["at_oi_cap"], m.get("cap", ""), m.get("route", ""), m.get("delta", ""),
                         m.get("max_delta_examined", ""), m.get("cap_exit", ""), m.get("cap_withdraw", ""),
                         ln.get("cap", ""), r.get("ratio_oi_to_cap", ""), av.get("cap", ""),
                         r.get("ratio_oi_to_cap_all_venues", ""), r.get("perp_asks_within_s_usd", ""),
                         r["status"], " ".join(r["venues_used"]), r.get("classification", ""),
                         m.get("cap_lower_on_range", "") if m.get("cap_lower_on_range") is not None else "",
                         (r.get("net") or {}).get("cap", ""), (r.get("net") or {}).get("ratio_oi_to_cap", ""),
                         (r.get("top_tier") or {}).get("cap", "") or "",
                         (r.get("robust") or {}).get("cap", ""), (r.get("s_initial") or {}).get("cap", ""),
                         f"{r['oi_reported_usd']:.2f}"])
    with open(out_dir / "lighter_markets.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        keys = ["symbol", "initial_margin", "maintenance_margin", "closeout_margin", "oi_usd", "strategy_index",
                "cap_over_depth", "K_star_proxy", "ratio_oi_to_cap_proxy", "proxy_status"]
        wr.writerow(keys)
        for r in result["lighter"]:
            wr.writerow([r[k] if r[k] is not None else "" for k in keys])
    with open(out_dir / "builder_markets.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        keys = ["dex", "coin", "max_leverage", "oi_usd", "oi_reported_usd", "oi_cap_usd",
                "oi_over_cap", "at_oi_cap"]
        wr.writerow(keys)
        for r in result["builder"]:
            wr.writerow([r[k] if r[k] is not None else "" for k in keys])
    print(json.dumps({k: result[k] for k in ("snapshot_id", "snapshot_complete", "window_start_utc",
                                              "window_end_utc", "summary", "summary_all_venues",
                                              "status_counts", "coverage", "net_of_fees", "top_tier",
                                              "venue_caps", "builder_summary", "builder_dexes",
                                              "lighter_summary")}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
