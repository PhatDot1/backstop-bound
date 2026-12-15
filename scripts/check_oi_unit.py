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

    python scripts/check_oi_unit.py [--seconds 120] [--dex NAME ...] [--out FILE]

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


def one_side(field_value: float, counts_both_sides: bool = True) -> float:
    """The long side (equal to the short side) implied by the field."""
    return field_value / 2.0 if counts_both_sides else field_value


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
    args = ap.parse_args()
    dexes = args.dex
    if dexes is None:
        listed = [d["name"] for d in post({"type": "perpDexs"}) if d]
        dexes = [""] + listed[:1]
    started = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    series = poll(dexes, args.seconds, args.interval)
    result = {"started_utc": started, "poll_seconds": args.seconds, "poll_interval_seconds": args.interval,
              "tolerance": TOL, "lead_s": LEAD, "lag_s": LAG, "isolation_s": ISOLATION,
              "exchanges": {(d or "validator-operated"): check_dex(series[d], args.max_markets) for d in dexes}}
    total = [0, 0, 0, 0]
    for x in result["exchanges"].values():
        for i, k in enumerate(("changes", "twice_size", "between_size_and_twice", "above_twice_size")):
            total[i] += x[k]
    result["all"] = dict(zip(("changes", "twice_size", "between_size_and_twice", "above_twice_size"), total))
    text = json.dumps(result, indent=1)
    print(text)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
