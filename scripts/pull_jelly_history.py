#!/usr/bin/env python3
"""Public history of the JELLY perpetual on the day of the March 2025 incident.

Reads, from Hyperliquid's public ``/info`` endpoint, the one-minute candles of
the JELLY perpetual for 26 March 2025 10:00 to 18:00 UTC and its hourly funding
history, stores the raw responses under ``data/raw/jelly_event/`` (git-ignored,
see ``DATA.md``) and writes the aggregates the calibration uses to
``data/processed/jelly_event.json``. No account or wallet is queried.

    python scripts/pull_jelly_history.py            # fetch if missing, then summarise
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from pull_snapshot import HL, fetch_once  # noqa: E402

RAW = ROOT / "data" / "raw" / "jelly_event"
OUT = ROOT / "data" / "processed" / "jelly_event.json"


def ms(s: str) -> int:
    return int(datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc).timestamp() * 1000)


def hm(t: int) -> str:
    return datetime.fromtimestamp(t / 1000, timezone.utc).strftime("%H:%M")


def main() -> int:
    c = fetch_once(RAW / "candles_1m.json.gz", HL, {"type": "candleSnapshot", "req": {
        "coin": "JELLY", "interval": "1m", "startTime": ms("2025-03-26 10:00"), "endTime": ms("2025-03-26 18:00")}})
    f = fetch_once(RAW / "funding.json.gz", HL, {"type": "fundingHistory", "coin": "JELLY",
                                                 "startTime": ms("2025-03-25 00:00"), "endTime": ms("2025-03-28 00:00")})
    cs = [{"t": hm(x["t"]), "o": float(x["o"]), "h": float(x["h"]), "l": float(x["l"]), "c": float(x["c"]),
           "v": float(x["v"])} for x in c["response"]]
    if not cs:
        print("no candles returned")
        return 2
    by = {x["t"]: x for x in cs}
    open_min = max((x for x in cs if x["t"] < "13:00"), key=lambda x: x["v"])      # the self-trade
    liq_min = max((x for x in cs if "13:00" <= x["t"] < "13:10"), key=lambda x: x["v"])
    peak = max(cs, key=lambda x: x["h"])
    after = [x for x in cs if x["t"] > liq_min["t"]]
    out = {
        "source": "Hyperliquid public API: candleSnapshot (JELLY, 1m) and fundingHistory (JELLY) [S20]",
        "fetched_at_utc": c["fetched_at_utc"],
        "date_utc": "2025-03-26",
        "candles_from_to_utc": [cs[0]["t"], cs[-1]["t"]],
        "opening_minute": {"t": open_min["t"], "tokens_traded": open_min["v"], "low": open_min["l"],
                           "high": open_min["h"], "notional_at_0.0095": open_min["v"] * 0.0095},
        "price_low_before_takeover": min(x["l"] for x in cs if open_min["t"] < x["t"] < liq_min["t"]),
        "liquidation_minute": {"t": liq_min["t"], "tokens_traded": liq_min["v"], "open": liq_min["o"],
                               "high": liq_min["h"], "close": liq_min["c"]},
        "tokens_traded_from_takeover_to_last_trade": sum(x["v"] for x in after),
        "tokens_traded_takeover_minute_to_peak": sum(x["v"] for x in cs if liq_min["t"] <= x["t"] <= peak["t"]),
        "peak": {"t": peak["t"], "high": peak["h"]},
        "last_trade": {"t": cs[-1]["t"], "price": cs[-1]["c"]},
        "minutes_opening_to_takeover": (int(liq_min["t"][:2]) * 60 + int(liq_min["t"][3:])
                                        - int(open_min["t"][:2]) * 60 - int(open_min["t"][3:])),
        "minutes_takeover_to_peak": (int(peak["t"][:2]) * 60 + int(peak["t"][3:])
                                     - int(liq_min["t"][:2]) * 60 - int(liq_min["t"][3:])),
        "price_path_5min_close": {t: by[t]["c"] for t in sorted(by) if t >= "12:50" and int(t[3:]) % 5 == 0},
        "funding_hourly_2025_03_26": {
            datetime.fromtimestamp(x["time"] / 1000, timezone.utc).strftime("%H:%M"): float(x["fundingRate"])
            for x in f["response"]
            if datetime.fromtimestamp(x["time"] / 1000, timezone.utc).strftime("%Y-%m-%d") == "2025-03-26"},
    }
    fr = out["funding_hourly_2025_03_26"]
    out["funding_sum_13_to_16_utc"] = sum(v for k, v in fr.items() if "13:00" < k <= "16:00")
    out["funding_max_abs_hourly"] = max(abs(v) for v in fr.values()) if fr else None
    OUT.write_text(json.dumps(out, indent=1))
    print(json.dumps({k: v for k, v in out.items() if k != "price_path_5min_close"}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
