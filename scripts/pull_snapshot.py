#!/usr/bin/env python3
"""Read-only snapshot of public market data.

Pulls, from PUBLIC unauthenticated endpoints only:

* Hyperliquid ``/info``: ``meta``, ``metaAndAssetCtxs``, ``perpsAtOpenInterestCap``
  and, per market, ``l2Book`` (full precision and 3 significant figures);
* Hyperliquid builder-deployed exchanges: ``perpDexs`` and, per exchange,
  ``metaAndAssetCtxs``, ``perpDexLimits`` (open-interest caps) and
  ``perpsAtOpenInterestCap``;
* Hyperliquid spot books (``spotMeta``, then ``l2Book`` at every aggregation
  level) for the perps whose oracle is documented as Hyperliquid-spot based;
* Lighter ``/api/v1/orderBookDetails`` (market-level parameters and open interest);
* spot order books of the venues named in Hyperliquid's oracle documentation
  (Binance, OKX, Bybit, Kraken, KuCoin, Gate, MEXC, Bitfinex).

No API keys, no orders, no account or wallet queries. Every response is stored
gzip-compressed under ``data/raw/<snapshot-id>/`` together with the request and
the UTC fetch time. The script is resumable: files that already exist are
skipped, and each run stops after ``--budget`` seconds, so it can be re-run
until the manifest reports ``complete``.

    python scripts/pull_snapshot.py            # start or continue the newest snapshot
    python scripts/pull_snapshot.py --new      # start a fresh snapshot
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
UA = "backstop-bound-research/0.1 (read-only public market data)"
HL = "https://api.hyperliquid.xyz/info"
LIGHTER = "https://mainnet.zklighter.elliot.ai/api/v1/orderBookDetails"

# Perps whose oracle is documented as based on Hyperliquid's own spot market.
HL_SPOT_ORACLE = ("HYPE", "PURR")

# Hyperliquid perps quoted per 1000 units of the underlying token.
K_PREFIX = {"kPEPE": "PEPE", "kBONK": "BONK", "kSHIB": "SHIB", "kFLOKI": "FLOKI",
            "kLUNC": "LUNC", "kNEIRO": "NEIRO", "kDOGS": "DOGS"}


def snapshots(raw: Path) -> list:
    """Snapshot folders (named by UTC start time), oldest first."""
    if not raw.exists():
        return []
    return sorted(p for p in raw.iterdir() if p.is_dir() and re.fullmatch(r"\d{8}T\d{6}Z", p.name))


def spot_ticker(coin: str) -> str:
    return K_PREFIX.get(coin, coin)


def _kraken_base(t: str) -> str:
    return {"BTC": "XBT", "DOGE": "XDG"}.get(t, t)


def _bfx(t: str, q: str) -> str:
    return f"t{t}{q}" if len(t) <= 3 else f"t{t}:{q}"


# venue -> list of candidate URLs (first that returns a book wins)
VENUES = {
    "binance": lambda t: [f"https://api.binance.com/api/v3/depth?symbol={t}USDT&limit=5000",
                          f"https://data-api.binance.vision/api/v3/depth?symbol={t}USDT&limit=5000"],
    "okx": lambda t: [f"https://www.okx.com/api/v5/market/books-full?instId={t}-USDT&sz=5000",
                      f"https://www.okx.com/api/v5/market/books?instId={t}-USDT&sz=400"],
    "bybit": lambda t: [f"https://api.bybit.com/v5/market/orderbook?category=spot&symbol={t}USDT&limit=1000"],
    "kraken": lambda t: [f"https://api.kraken.com/0/public/Depth?pair={_kraken_base(t)}USDT&count=500",
                         f"https://api.kraken.com/0/public/Depth?pair={_kraken_base(t)}USD&count=500"],
    "kucoin": lambda t: [f"https://api.kucoin.com/api/v1/market/orderbook/level2_100?symbol={t}-USDT"],
    "gate": lambda t: [f"https://api.gateio.ws/api/v4/spot/order_book?currency_pair={t}_USDT&limit=1000"],
    "mexc": lambda t: [f"https://api.mexc.com/api/v3/depth?symbol={t}USDT&limit=5000"],
    "bitfinex": lambda t: [f"https://api-pub.bitfinex.com/v2/book/{_bfx(t, 'UST')}/P2?len=100",
                           f"https://api-pub.bitfinex.com/v2/book/{_bfx(t, 'USD')}/P2?len=100"],
}
MIN_INTERVAL = {"binance": 0.6, "okx": 0.35, "bybit": 0.2, "kraken": 1.1, "kucoin": 0.25,
                "gate": 0.25, "mexc": 0.3, "bitfinex": 0.8, "hyperliquid": 0.12}


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def http(url: str, body: dict | None = None, timeout: float = 40.0):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"User-Agent": UA, "Accept": "application/json"}
    if data:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def has_book(venue: str, resp) -> bool:
    try:
        if venue in ("binance", "mexc", "gate"):
            return bool(resp["bids"]) and bool(resp["asks"])
        if venue == "okx":
            return resp["code"] == "0" and bool(resp["data"][0]["asks"]) and bool(resp["data"][0]["bids"])
        if venue == "bybit":
            return resp["retCode"] == 0 and bool(resp["result"]["a"]) and bool(resp["result"]["b"])
        if venue == "kraken":
            return not resp["error"] and bool(next(iter(resp["result"].values()))["asks"])
        if venue == "kucoin":
            return resp["code"] == "200000" and bool(resp["data"]["asks"]) and bool(resp["data"]["bids"])
        if venue == "bitfinex":
            return isinstance(resp, list) and len(resp) > 2 and isinstance(resp[0], list)
    except Exception:
        return False
    return False


def save(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with gzip.open(tmp, "wt", encoding="utf-8") as f:
        json.dump(record, f, separators=(",", ":"))
    tmp.replace(path)


def load(path: Path) -> dict:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f)


def fetch_once(path: Path, url: str, body: dict | None = None) -> dict:
    if path.exists():
        return load(path)
    rec = {"url": url, "request": body, "fetched_at_utc": now_iso()}
    rec["response"] = http(url, body)
    save(path, rec)
    return rec


class Deadline:
    def __init__(self, seconds: float):
        self.end = time.monotonic() + seconds

    def passed(self) -> bool:
        return time.monotonic() >= self.end


def venue_worker(venue: str, coins: list[str], snap: Path, dl: Deadline, stats: dict) -> None:
    gap = MIN_INTERVAL[venue]
    for coin in coins:
        if dl.passed():
            return
        path = snap / "spot" / venue / f"{coin}.json.gz"
        if path.exists():
            continue
        t = spot_ticker(coin)
        rec = {"venue": venue, "coin": coin, "ticker": t, "fetched_at_utc": now_iso(),
               "attempts": [], "response": None, "url": None}
        for url in VENUES[venue](t):
            try:
                resp = http(url)
                ok = has_book(venue, resp)
                rec["attempts"].append({"url": url, "ok": ok})
                if ok:
                    rec["url"], rec["response"] = url, resp
                    break
            except urllib.error.HTTPError as e:
                rec["attempts"].append({"url": url, "ok": False, "http_status": e.code})
                if e.code in (418, 429, 403):          # rate limited or blocked: do not cache
                    stats["throttled"][venue] = stats["throttled"].get(venue, 0) + 1
                    time.sleep(5.0)
                    rec = None
                    break
            except Exception as e:  # network error: leave uncached so a re-run retries
                stats["errors"][venue] = stats["errors"].get(venue, 0) + 1
                rec = None
                break
            time.sleep(gap)
        if rec is not None:
            rec["fetched_at_utc"] = now_iso()
            save(path, rec)
        time.sleep(gap)


def hl_worker(coins: list[str], snap: Path, dl: Deadline, stats: dict) -> None:
    for coin in coins:
        for tag, extra in (("l2Book", {}), ("l2Book_sig3", {"nSigFigs": 3})):
            if dl.passed():
                return
            path = snap / "hyperliquid" / tag / f"{coin}.json.gz"
            if path.exists():
                continue
            try:
                fetch_once(path, HL, {"type": "l2Book", "coin": coin, **extra})
            except Exception:
                stats["errors"]["hyperliquid"] = stats["errors"].get("hyperliquid", 0) + 1
            time.sleep(MIN_INTERVAL["hyperliquid"])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--new", action="store_true", help="start a fresh snapshot instead of resuming")
    ap.add_argument("--budget", type=float, default=240.0, help="seconds to run before stopping (resumable)")
    ap.add_argument("--max-markets", type=int, default=0, help="only the N largest markets by open interest (0 = all)")
    args = ap.parse_args()

    RAW.mkdir(parents=True, exist_ok=True)
    existing = snapshots(RAW)
    if args.new or not existing:
        snap = RAW / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        snap.mkdir(parents=True)
    else:
        snap = existing[-1]
    print(f"snapshot: {snap.name}")
    dl = Deadline(args.budget)

    # --- venue-level pulls (small, done first) -------------------------------
    mac = fetch_once(snap / "hyperliquid" / "metaAndAssetCtxs.json.gz", HL, {"type": "metaAndAssetCtxs"})
    fetch_once(snap / "hyperliquid" / "meta.json.gz", HL, {"type": "meta"})
    fetch_once(snap / "hyperliquid" / "perpsAtOpenInterestCap.json.gz", HL, {"type": "perpsAtOpenInterestCap"})
    try:
        fetch_once(snap / "lighter" / "orderBookDetails.json.gz", LIGHTER)
    except Exception as e:
        print(f"lighter orderBookDetails unavailable: {e!r}")

    # --- builder-deployed exchanges: caps, contexts, at-cap lists ---------------
    try:
        dexs = fetch_once(snap / "hyperliquid" / "perpDexs.json.gz", HL, {"type": "perpDexs"})["response"]
        for d in dexs:
            if not d:
                continue
            name = d["name"]
            for typ in ("metaAndAssetCtxs", "perpDexLimits", "perpsAtOpenInterestCap"):
                fetch_once(snap / "hyperliquid" / "dex" / name / f"{typ}.json.gz", HL, {"type": typ, "dex": name})
                time.sleep(MIN_INTERVAL["hyperliquid"])
    except Exception as e:
        print(f"builder-dex data incomplete: {e!r}")
    # --- Hyperliquid spot books for perps with a Hyperliquid-spot oracle ---------
    try:
        sm = fetch_once(snap / "hyperliquid" / "spotMeta.json.gz", HL, {"type": "spotMeta"})["response"]
        tok = {t["name"]: t["index"] for t in sm["tokens"]}
        for coin in HL_SPOT_ORACLE:
            pair = next((u["name"] for u in sm["universe"] if u["tokens"] == [tok.get(coin), 0]), None)
            if pair is None:
                continue
            for sig in (None, 5, 4, 3, 2):
                body = {"type": "l2Book", "coin": pair}
                if sig:
                    body["nSigFigs"] = sig
                fetch_once(snap / "hyperliquid" / "spot_l2Book" / f"{coin}_sig{sig or 'full'}.json.gz", HL, body)
                time.sleep(MIN_INTERVAL["hyperliquid"])
    except Exception as e:
        print(f"Hyperliquid spot books incomplete: {e!r}")

    meta, ctxs = mac["response"]
    rows = []
    for a, c in zip(meta["universe"], ctxs):
        if a.get("isDelisted"):
            continue
        try:
            oi = float(c["openInterest"]) * float(c["markPx"])
        except (TypeError, ValueError):
            continue
        rows.append((oi, a["name"]))
    rows.sort(reverse=True)
    coins = [n for _, n in rows]
    if args.max_markets:
        coins = coins[: args.max_markets]

    stats = {"errors": {}, "throttled": {}}
    threads = [threading.Thread(target=hl_worker, args=(coins, snap, dl, stats), daemon=True)]
    for v in VENUES:
        threads.append(threading.Thread(target=venue_worker, args=(v, coins, snap, dl, stats), daemon=True))
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    # --- manifest --------------------------------------------------------------
    todo = {}
    for v in VENUES:
        todo[v] = sum(1 for c in coins if not (snap / "spot" / v / f"{c}.json.gz").exists())
    todo["hyperliquid_l2Book"] = sum(
        1 for c in coins for tag in ("l2Book", "l2Book_sig3")
        if not (snap / "hyperliquid" / tag / f"{c}.json.gz").exists())
    complete = all(n == 0 for n in todo.values())
    manifest_path = snap / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {"runs": []}
    manifest.update({"snapshot_id": snap.name, "markets": coins, "remaining": todo, "complete": complete,
                     "venue_level_fetched_at_utc": mac["fetched_at_utc"]})
    manifest["runs"].append({"finished_at_utc": now_iso(), "errors": stats["errors"],
                             "throttled": stats["throttled"]})
    manifest_path.write_text(json.dumps(manifest, indent=1))
    print(f"markets: {len(coins)}  remaining: {todo}  complete: {complete}")
    print(f"errors: {stats['errors']}  throttled: {stats['throttled']}")
    return 0 if complete else 2


if __name__ == "__main__":
    sys.exit(main())
