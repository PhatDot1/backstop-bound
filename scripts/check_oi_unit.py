#!/usr/bin/env python3
"""Does Hyperliquid's ``openInterest`` field count one side of the market or both?

A trade of size q between two parties changes the sum of all long positions
(which always equals the sum of all short positions) by -q, 0 or +q: both
parties closing, one opening and one closing, or both opening. A field that
counts one side therefore changes by at most q across a set of trades of total
size q, and a field that counts both sides by at most 2q. A change of more than
q across trades whose sizes are all known cannot come from a one-sided field;
changes of exactly 2q, and none above 2q, are what a two-sided field gives.

This script polls ``metaAndAssetCtxs`` for a short time, and for each market
whose field changed a few times fetches ``recentTrades``. For every change of
the field that has no other change of the same market close to it, and whose
window is fully covered by the returned trades, it divides the absolute change
by the size traded in the window and tabulates the ratios. Read-only, public
endpoints, no key, no account; nothing is stored except the counts.

    python scripts/check_oi_unit.py [--seconds 120] [--dex NAME ...] [--out FILE [--add]]

With ``--lighter`` the same question is put to Lighter's ``open_interest`` field
(``orderBookDetails``). Lighter's ``recentTrades`` gives the position of each
party before the trade, so the change of one side is known exactly: the ratio
of the field's change to it is 1 for a one-sided field and 2 for a two-sided
one. Those responses also carry account and order identifiers; the script reads
the time, the size and the two position sizes and discards the rest.

``--dex ""`` is the venue's own exchange; the default is that plus the first
builder-deployed exchange the venue lists. Poll times are local and trade times
are the venue's, so the local clock must be right to within a few seconds.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

URL = "https://api.hyperliquid.xyz/info"
LEAD = 4.0        # s before the earlier poll in which a trade may still belong to the change
LAG = 1.0         # s after the later poll
ISOLATION = 6.0   # s: no other change of the same market's field this close
TOL = 0.02        # a ratio within TOL of 0, 1 or 2 is counted as that value


def change_ratios(samples, trades, lead=LEAD, lag=LAG, isolation=ISOLATION):
    """Ratios |change of the field| / size traded, one per isolated change.

    ``samples`` is a list in time order of (time, field value), or of (time
    the request was sent, time the answer arrived, field value) when the two
    differ; ``trades`` a list of (time, size), each trade once. A change
    between two consecutive samples is used when (a) no other change of the
    field lies within ``isolation`` seconds of it, (b) the trade list reaches
    back beyond the start of the window, so no trade in the window can be
    missing, and (c) at least one trade lies in the window [earlier sample
    sent - lead, later sample arrived + lag]. The window is wide on purpose:
    a trade counted that did not move the field lowers the ratio, a trade
    missed would raise it, and only high ratios decide the question.
    """
    trades = sorted(trades)
    samples = [(x[0], x[0], x[1]) if len(x) == 2 else tuple(x) for x in samples]
    changes = [(samples[i - 1][0], samples[i][1], samples[i][2] - samples[i - 1][2])
               for i in range(1, len(samples)) if samples[i][2] != samples[i - 1][2]]
    out = []
    for k, (t_prev, t_now, d) in enumerate(changes):
        if any(abs(o[1] - t_now) < isolation for j, o in enumerate(changes) if j != k):
            continue
        lo, hi = t_prev - lead, t_now + lag
        if not trades or trades[0][0] > lo:
            continue
        q = sum(sz for t, sz in trades if lo <= t <= hi)
        if q <= 0:
            continue
        out.append(abs(d) / q)
    return out


def tabulate(ratios, tol=TOL):
    """Counts of the ratios by where they fall."""
    def near(v):
        return sum(1 for r in ratios if abs(r - v) <= tol)
    return {"changes": len(ratios),
            "equal_to_size": near(1.0),
            "twice_size": near(2.0),
            "below_size": sum(1 for r in ratios if r < 1.0 - tol),
            "between_size_and_twice": sum(1 for r in ratios if 1.0 + tol < r < 2.0 - tol),
            "above_twice_size": sum(1 for r in ratios if r > 2.0 + tol),
            "largest_ratio": max(ratios) if ratios else None}


def reading(table):
    """'both sides' when some change exceeds the traded size and none exceeds
    twice it; 'one side' when changes equal to the size occur and none exceeds
    it; otherwise 'undetermined' (no data, or changes above twice the size,
    which neither reading allows and which mean trades were missed)."""
    above_one = table["twice_size"] + table["between_size_and_twice"]
    if table["above_twice_size"]:
        return "undetermined"
    if above_one:
        return "both sides"
    if table["equal_to_size"]:
        return "one side"
    return "undetermined"


COUNT_KEYS = ("changes", "equal_to_size", "twice_size", "below_size", "between_size_and_twice", "above_twice_size")


def combine(runs):
    """Totals over several runs: per exchange and overall, with the reading of the totals."""
    ex = {}
    for run in runs:
        for name, x in run["exchanges"].items():
            t = ex.setdefault(name, {k: 0 for k in COUNT_KEYS} | {"largest_ratio": None})
            for k in COUNT_KEYS:
                t[k] += x[k]
            if x["largest_ratio"] is not None:
                t["largest_ratio"] = max(t["largest_ratio"] or 0.0, x["largest_ratio"])
    for t in ex.values():
        t["reading"] = reading(t)
    total = {k: sum(t[k] for t in ex.values()) for k in COUNT_KEYS}
    total["reading"] = reading(total)
    return {"runs": runs, "poll_seconds_total": sum(r["poll_seconds"] for r in runs), "exchanges": ex, "all": total}


def one_side(field_value: float, counts_both_sides: bool = True) -> float:
    """The long side (equal to the short side) implied by the field."""
    return field_value / 2.0 if counts_both_sides else field_value


# ---- Lighter: the trade list gives each party's position before the trade, so the change of
# one side of the market is known exactly and with its sign.

def one_side_change(buyer_before: float, seller_before: float, size: float) -> float:
    """Change of one side of the market (sum of longs = sum of shorts = half the sum of
    absolute positions) when a buyer and a seller with the given signed positions trade."""
    return 0.5 * (abs(buyer_before + size) - abs(buyer_before) + abs(seller_before - size) - abs(seller_before))


def exact_ratios(samples, trades, lead=LEAD, lag=LAG):
    """Ratios (change of the field) / (change of one side implied by the trades): 1 for a
    field that counts one side, 2 for one that counts both.

    ``samples``: (request sent, answer arrived, field value) in time order. ``trades``:
    (time, change of one side). A pair of consecutive samples is used when the field
    changed, the trade list reaches back beyond the earlier sample, no trade falls where
    it is unclear whether a sample already includes it ([sent - lead, arrived + lag] of
    either sample), and the trades in between change one side by a non-zero amount.
    """
    trades = sorted(trades)
    out = []
    for a, b in zip(samples, samples[1:]):
        if a[2] == b[2] or not trades or trades[0][0] > a[0] - lead:
            continue
        if any(x[0] - lead <= t <= x[1] + lag for x in (a, b) for t, _ in trades):
            continue
        change = sum(d for t, d in trades if a[1] + lag < t < b[0] - lead)
        if abs(change) > 1e-9 * max(1.0, abs(a[2])):
            out.append((b[2] - a[2]) / change)
    return out


LIGHTER = "https://mainnet.zklighter.elliot.ai/api/v1/"


def get(url, timeout=20):
    req = urllib.request.Request(url, headers={"accept": "application/json", "user-agent": "python"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def lighter_trades(market_id):
    """(time, change of one side) per trade. Only the time, the size and the two position
    sizes before the trade are read; account and order identifiers are discarded here."""
    out = []
    for t in get(f"{LIGHTER}recentTrades?market_id={market_id}&limit=100")["trades"]:
        q = float(t["size"])
        taker, maker = float(t["taker_position_size_before"]), float(t["maker_position_size_before"])
        buyer, seller = (taker, maker) if t["is_maker_ask"] else (maker, taker)
        out.append((t["timestamp"] / 1000.0, one_side_change(buyer, seller, q)))
    return out


def check_lighter(seconds, n_markets=6, min_trades=1500):
    """Poll the open interest of a few moderately active Lighter perpetual markets."""
    details = [d for d in get(LIGHTER + "orderBookDetails")["order_book_details"]
               if d.get("market_type") == "perp" and d.get("status") == "active"
               and float(d.get("open_interest") or 0) > 0 and (d.get("daily_trades_count") or 0) >= min_trades]
    ids = [d["market_id"] for d in sorted(details, key=lambda d: d["daily_trades_count"])[:n_markets]]
    series, t0 = {i: [] for i in ids}, time.time()
    while time.time() - t0 < seconds:
        for i in ids:
            sent = time.time()
            try:
                d = get(f"{LIGHTER}orderBookDetails?market_id={i}")["order_book_details"][0]
            except Exception:
                continue
            series[i].append((sent, time.time(), float(d["open_interest"])))
    ratios, used = [], 0
    for i in ids:
        try:
            r = exact_ratios(series[i], lighter_trades(i))
        except Exception:
            continue
        ratios += r
        used += bool(r)
    near = lambda v: sum(1 for r in ratios if abs(r - v) <= TOL)   # noqa: E731
    table = {"markets_polled": len(ids), "markets_with_usable_changes": used, "changes": len(ratios),
             "ratio_one": near(1.0), "ratio_two": near(2.0)}
    table["other"] = table["changes"] - table["ratio_one"] - table["ratio_two"]
    table["reading"] = ("one side" if table["ratio_one"] and not table["ratio_two"] else
                        "both sides" if table["ratio_two"] and not table["ratio_one"] else "undetermined")
    return table, ratios


def combine_lighter(runs):
    """Totals over several Lighter runs."""
    out = {"venue": "Lighter", "runs": runs, "poll_seconds_total": sum(r["poll_seconds"] for r in runs)}
    for k in ("changes", "ratio_one", "ratio_two", "other"):
        out[k] = sum(r[k] for r in runs)
    out["reading"] = ("one side" if out["ratio_one"] and not out["ratio_two"] else
                      "both sides" if out["ratio_two"] and not out["ratio_one"] else "undetermined")
    return out


def post(body, timeout=10):
    req = urllib.request.Request(URL, data=json.dumps(body).encode(),
                                 headers={"content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def poll(dexes, seconds, interval):
    series = {d: {} for d in dexes}
    t0 = time.time()
    while time.time() - t0 < seconds:
        for d in dexes:
            sent = time.time()
            try:
                meta, ctxs = post({"type": "metaAndAssetCtxs", "dex": d})
            except Exception:
                continue
            now = time.time()
            for a, c in zip(meta["universe"], ctxs):
                if not a.get("isDelisted"):
                    series[d].setdefault(a["name"], []).append((sent, now, float(c["openInterest"])))
        time.sleep(interval)
    return series


def check_dex(series, max_markets, max_changes=25, pause=0.5):
    n_changes = {c: sum(1 for i in range(1, len(s)) if s[i][-1] != s[i - 1][-1]) for c, s in series.items()}
    coins = sorted((c for c, n in n_changes.items() if 1 <= n <= max_changes), key=lambda c: n_changes[c])
    ratios, used = [], 0
    for coin in coins[:max_markets]:
        try:
            raw = post({"type": "recentTrades", "coin": coin})
        except Exception:
            continue
        finally:
            time.sleep(pause)
        seen = {t["tid"]: (t["time"] / 1000.0, float(t["sz"])) for t in raw}   # one entry per trade
        r = change_ratios(series[coin], list(seen.values()))
        ratios += r
        used += bool(r)
    table = tabulate(ratios)
    return {"markets_polled": len(series), "markets_with_usable_changes": used, **table, "reading": reading(table)}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--seconds", type=float, default=120.0, help="length of the poll")
    ap.add_argument("--interval", type=float, default=2.0, help="pause between polling rounds, seconds")
    ap.add_argument("--dex", action="append", default=None, help='exchange name; "" is the venue\'s own')
    ap.add_argument("--max-markets", type=int, default=30, help="markets per exchange whose trades are fetched")
    ap.add_argument("--out", default=None, help="also write the result to this JSON file")
    ap.add_argument("--lighter", action="store_true", help="check Lighter's open_interest field instead; prints counts")
    ap.add_argument("--add", action="store_true", help="add this run to the runs already in --out instead of replacing them")
    args = ap.parse_args()
    if args.lighter:
        started = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        table, ratios = check_lighter(args.seconds)
        result = {"started_utc": started, "venue": "Lighter", "poll_seconds": args.seconds, "tolerance": TOL,
                  "lead_s": LEAD, "lag_s": LAG, **table}
        print(json.dumps(result, indent=1))
        print("ratios:", [round(r, 4) for r in ratios], file=sys.stderr)
        if args.out:
            runs = []
            if args.add and Path(args.out).exists():
                runs = json.loads(Path(args.out).read_text(encoding="utf-8"))["runs"]
            Path(args.out).write_text(json.dumps(combine_lighter(runs + [result]), indent=1) + "\n",
                                      encoding="utf-8", newline="\n")
        return 0
    dexes = args.dex
    if dexes is None:
        listed = [d["name"] for d in post({"type": "perpDexs"}) if d]
        dexes = [""] + listed[:1]
    started = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    series = poll(dexes, args.seconds, args.interval)
    result = {"started_utc": started, "poll_seconds": args.seconds, "poll_interval_seconds": args.interval,
              "tolerance": TOL, "lead_s": LEAD, "lag_s": LAG, "isolation_s": ISOLATION,
              "exchanges": {(d or "validator-operated"): check_dex(series[d], args.max_markets) for d in dexes}}
    runs = []
    if args.add and args.out and Path(args.out).exists():
        runs = json.loads(Path(args.out).read_text(encoding="utf-8"))["runs"]
    result = combine(runs + [result])
    text = json.dumps(result, indent=1)
    print(text)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
