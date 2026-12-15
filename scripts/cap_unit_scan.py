#!/usr/bin/env python3
"""Read-only scan of builder-deployed perp dexes on Hyperliquid testnet.

For every dex: the published limits (perpDexLimits) and, per market, the reported open
interest, mark and oracle prices, and the distance to each cap. No key is used.

Usage:  python scripts/cap_unit_scan.py [max notional of per-coin cap to list, default 200000] [output file]

Used once to choose the market of the testnet cap experiment (scripts/cap_unit_experiment.py).
The full scan is written to the output file (default: scan.json in the current directory).
"""
import json
import sys
import time
import urllib.request

INFO = "https://api.hyperliquid-testnet.xyz/info"


def info(body):
    for attempt in range(6):
        try:
            req = urllib.request.Request(INFO, data=json.dumps(body).encode(), headers={"Content-Type": "application/json", "User-Agent": "client/1.0"})
            return json.loads(urllib.request.urlopen(req, timeout=30).read())
        except Exception as e:  # rate limit or network
            err = e
            time.sleep(1.5 + attempt)
    return {"error": str(err)}


def main():
    limit = float(sys.argv[1]) if len(sys.argv) > 1 else 200000.0
    dexs = info({"type": "perpDexs"})
    out = []
    for d in dexs:
        if not d:
            continue
        name = d["name"]
        lim = info({"type": "perpDexLimits", "dex": name})
        mc = info({"type": "metaAndAssetCtxs", "dex": name})
        atcap = info({"type": "perpsAtOpenInterestCap", "dex": name})
        if not isinstance(mc, list) or not isinstance(lim, dict) or "error" in lim:
            out.append({"dex": name, "error": [lim, str(mc)[:100]]})
            continue
        caps = dict(lim.get("coinToOiCap", []))
        for u, c in zip(mc[0]["universe"], mc[1]):
            cap = caps.get(u["name"])
            row = {
                "dex": name, "coin": u["name"], "szDecimals": u["szDecimals"], "maxLeverage": u.get("maxLeverage"),
                "onlyIsolated": u.get("onlyIsolated"), "marginMode": u.get("marginMode"), "isDelisted": u.get("isDelisted"),
                "openInterest": c.get("openInterest"), "markPx": c.get("markPx"), "oraclePx": c.get("oraclePx"), "midPx": c.get("midPx"),
                "dayNtlVlm": c.get("dayNtlVlm"), "coinToOiCap": cap, "totalOiCap": lim.get("totalOiCap"),
                "oiSzCapPerPerp": lim.get("oiSzCapPerPerp"), "maxTransferNtl": lim.get("maxTransferNtl"), "atCap": atcap,
            }
            out.append(row)
    with open(sys.argv[2] if len(sys.argv) > 2 else "scan.json", "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1)
    rows = [r for r in out if "coin" in r and r["coinToOiCap"] is not None and float(r["coinToOiCap"]) <= limit and not r["isDelisted"]]
    rows.sort(key=lambda r: float(r["coinToOiCap"]))
    for r in rows:
        ntl = float(r["openInterest"]) * float(r["markPx"] or 0)
        print(f"{r['coin']:<18} cap {r['coinToOiCap']:>10} oi*mark {ntl:>12.2f} oi {r['openInterest']:>10} mark {r['markPx']} orc {r['oraclePx']} mid {r['midPx']} lev {r['maxLeverage']} iso {r['onlyIsolated']} mm {r['marginMode']} szDec {r['szDecimals']} totalCap {r['totalOiCap']} szCap {r['oiSzCapPerPerp']} vlm {r['dayNtlVlm']}")
    print(len(out), "rows;", len(rows), "listed")


if __name__ == "__main__":
    main()
