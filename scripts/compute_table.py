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

Public REST books are truncated. Only pushes whose cost is exact are used (see
``evaluate``); the largest push examined is reported per market. Markets that
cannot be evaluated are listed with the reason rather than dropped.

    python scripts/compute_table.py [--snapshot ID]
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backstop_bound import model as M                                 # noqa: E402
from backstop_bound.book import Book, CostCurve, cheapest_majority    # noqa: E402

RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "processed"
WEIGHTS = {"binance": 3.0, "okx": 2.0, "bybit": 2.0, "kraken": 1.0, "kucoin": 1.0,
           "gate": 1.0, "mexc": 1.0, "bitfinex": 1.0}
K_SCALE = {"kPEPE", "kBONK", "kSHIB", "kFLOKI", "kLUNC", "kNEIRO", "kDOGS"}
HL_PRIMARY = {"HYPE", "PURR"}      # oracle documented as Hyperliquid-spot based
PRICE_TOL = 0.05                   # venue mid must be within 5 % of the Hyperliquid oracle
GRID_POINTS = 120
DELTA_CAP = 5.0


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
        books[v] = b
        times.append(rec["fetched_at_utc"])
    return books, excluded, times


def evaluate(books: dict, s: float, w: float):
    """Numerical caps on the stored books.

    Only pushes whose cost is exact are used: every venue in the cheapest
    majority must have asks visible up to the target and bids deep enough to
    take the inventory back ("clean"). Truncated venues contribute lower-bound
    costs to the search, so a clean cheapest majority is the true cheapest
    majority of the static books.
    """
    weights = {v: WEIGHTS[v] for v in books}
    curves = {v: CostCurve(b) for v, b in books.items()}
    out = {"weight_total": sum(weights.values())}

    def clean(res, vs):
        return all(res[v].asks_covered and not res[v].bids_exhausted for v in vs)

    def scan(den_fn, lo):
        best = {"majority": None, "all_venues": None}
        top = {"majority": None, "all_venues": None}
        lo *= 1.02
        for i in range(GRID_POINTS):
            d = lo * (DELTA_CAP / lo) ** (i / (GRID_POINTS - 1))
            den = den_fn(d)
            if den <= 0:
                continue
            res = {v: c(d) for v, c in curves.items()}
            c_maj, chosen = cheapest_majority({v: r.cost for v, r in res.items()}, weights)
            cases = {"majority": (c_maj, chosen),
                     "all_venues": (sum(r.cost for r in res.values()), tuple(sorted(res)))}
            for key, (c, vs) in cases.items():
                if not clean(res, vs):
                    continue
                top[key] = d
                k = c / den
                if best[key] is None or k < best[key]["cap"]:
                    best[key] = {"cap": k, "delta": d, "venues": list(vs), "cost": c}
        for key in best:
            if best[key] is not None:
                best[key]["max_delta_examined"] = top[key]
                best[key]["minimum_at_edge"] = best[key]["delta"] >= top[key] * (1 - 1e-12)
        return best

    out["exit"] = scan(lambda d: d - s, s)
    out["withdraw"] = scan(lambda d: (1 - w) * d - w, w / (1 - w))
    # closed-form comparison: D-hat read at delta = 2 s on the cheapest majority
    res = {v: c(2 * s) for v, c in curves.items()}
    c_maj, chosen = cheapest_majority({v: r.cost for v, r in res.items()}, weights)
    if clean(res, chosen):
        d_hat = c_maj / (2 * s) ** 2
        out["linear"] = {"D_hat": d_hat, "cap": M.safe_cap_linear(d_hat, s)}
    else:
        out["linear"] = None
    return out


def combine(ev: dict, key: str):
    """Minimum over the two routes for one oracle assumption; None if the exit
    route could not be evaluated."""
    e, wd = ev["exit"][key], ev["withdraw"][key]
    if e is None:
        return None
    cands = [("exit", e)] + ([("withdraw", wd)] if wd else [])
    route, b = min(cands, key=lambda t: t[1]["cap"])
    return {"cap": b["cap"], "route": route, "delta": b["delta"], "venues": b["venues"],
            "max_delta_examined": b["max_delta_examined"], "minimum_at_edge": b["minimum_at_edge"],
            "cap_exit": e["cap"], "cap_withdraw": wd["cap"] if wd else None}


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


def summarise(rs, key_ratio):
    ev = [r for r in rs if r.get(key_ratio) is not None]
    ratios = sorted(r[key_ratio] for r in ev)
    return {"markets": len(rs), "evaluated": len(ev),
            "exceeding": sum(1 for x in ratios if x > 1),
            "not_evaluated": len(rs) - len(ev),
            "median_ratio": ratios[len(ratios) // 2] if ratios else None,
            "min_ratio": ratios[0] if ratios else None,
            "max_ratio": ratios[-1] if ratios else None}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot", default=None)
    args = ap.parse_args()
    snaps = sorted(p for p in RAW.iterdir() if p.is_dir()) if RAW.exists() else []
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
        oi_usd = float(c["openInterest"]) * mark
        s = M.backstop_fraction(lmax)
        w = max(1.0 / lmax, 0.1)
        row = {"coin": coin, "max_leverage": lmax, "margin_tiers": tiers, "s": s, "w": w,
               "oracle_px": oracle, "mark_px": mark, "oi_usd": oi_usd, "at_oi_cap": coin in at_cap,
               "day_volume_usd": float(c["dayNtlVlm"])}
        books, excluded, times = load_books(snap, coin, oracle)
        all_times += times
        row["venues_used"] = sorted(books)
        row["venues_excluded"] = excluded
        row["perp_asks_within_s_usd"], row["perp_book_covers_s"] = perp_absorption(snap, coin, s)
        if coin in HL_PRIMARY:
            row["status"] = "not evaluated: oracle documented as based on Hyperliquid spot"
        elif not books:
            row["status"] = "not evaluated: no oracle-venue spot book found"
        else:
            ev = evaluate(books, s, w)
            row["weight_used"] = ev["weight_total"]
            row["linear"] = ev["linear"]
            row["majority"], row["all_venues"] = combine(ev, "majority"), combine(ev, "all_venues")
            if row["majority"] is None:
                row["status"] = "not evaluated: visible books cover no push beyond the backstop threshold"
            else:
                row["K_star"] = row["majority"]["cap"]
                row["ratio_oi_to_cap"] = oi_usd / row["K_star"] if row["K_star"] > 0 else math.inf
                if row["all_venues"]:
                    row["ratio_oi_to_cap_all_venues"] = oi_usd / row["all_venues"]["cap"]
                row["status"] = ("evaluated; minimum at edge of visible range"
                                 if row["majority"]["minimum_at_edge"] else "evaluated")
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
            lr = {"symbol": sym, "initial_margin": im, "maintenance_margin": mm, "closeout_margin": co,
                  "oi_usd": float(d["open_interest_usd"]) if d.get("open_interest_usd") else None,
                  "strategy_index": d.get("strategy_index"), "cap_over_depth": 4.0 * co,
                  "K_star_proxy": None, "ratio_oi_to_cap_proxy": None,
                  "proxy_status": "no matching spot books in snapshot"}
            hl = by_coin.get(hl_name)
            if hl and hl.get("venues_used") and hl_name not in HL_PRIMARY and 0 < co and 0 < im < 1:
                books, _, _ = load_books(snap, hl_name, hl["oracle_px"])
                if books:
                    cm = combine(evaluate(books, co, im), "majority")
                    if cm is None:
                        lr["proxy_status"] = "visible books cover no push beyond the close-out threshold"
                    else:
                        lr["K_star_proxy"] = cm["cap"]
                        lr["ratio_oi_to_cap_proxy"] = (lr["oi_usd"] / cm["cap"]
                                                       if (lr["oi_usd"] and cm["cap"] > 0) else None)
                        lr["proxy_status"] = ("evaluated; minimum at edge of visible range"
                                              if cm["minimum_at_edge"] else "evaluated")
            lighter_rows.append(lr)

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
            "attackable_notional": "current open interest (one-sided, at mark)",
            "direction": "upward push only",
            "delta_grid": f"{GRID_POINTS} geometric points up to {DELTA_CAP}",
        },
        "summary": summarise(rows, "ratio_oi_to_cap"),
        "summary_all_venues": summarise([r for r in rows if r.get("ratio_oi_to_cap") is not None],
                                        "ratio_oi_to_cap_all_venues"),
        "status_counts": {},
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
                     "perp_asks_within_s_usd", "status", "venues_used"])
        for r in result["hyperliquid"]:
            m, av, ln = r.get("majority") or {}, r.get("all_venues") or {}, r.get("linear") or {}
            wr.writerow([r["coin"], r["max_leverage"], f"{r['s']:.6f}", f"{r['w']:.6f}", f"{r['oi_usd']:.2f}",
                         r["at_oi_cap"], m.get("cap", ""), m.get("route", ""), m.get("delta", ""),
                         m.get("max_delta_examined", ""), m.get("cap_exit", ""), m.get("cap_withdraw", ""),
                         ln.get("cap", ""), r.get("ratio_oi_to_cap", ""), av.get("cap", ""),
                         r.get("ratio_oi_to_cap_all_venues", ""), r.get("perp_asks_within_s_usd", ""),
                         r["status"], " ".join(r["venues_used"])])
    with open(out_dir / "lighter_markets.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        keys = ["symbol", "initial_margin", "maintenance_margin", "closeout_margin", "oi_usd", "strategy_index",
                "cap_over_depth", "K_star_proxy", "ratio_oi_to_cap_proxy", "proxy_status"]
        wr.writerow(keys)
        for r in result["lighter"]:
            wr.writerow([r[k] if r[k] is not None else "" for k in keys])
    print(json.dumps({k: result[k] for k in ("snapshot_id", "snapshot_complete", "window_start_utc",
                                              "window_end_utc", "summary", "summary_all_venues",
                                              "status_counts", "lighter_summary")}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
