#!/usr/bin/env python3
"""Step 4: prices and traded volume around each takeover, from 1-minute candles,
and open interest at the nearest earlier position snapshot.

  -> out/markouts.parquet : event_id, vol24_usd (traded notional in the 24 h
     before, close times volume), px_1m, px_1h, px_24h (last close at or
     before t + horizon, not older than 30 minutes), adverse_60m (the extreme
     against the vault in the 60 minutes after the takeover minute: lowest low
     for an inherited long, highest high for an inherited short)
  -> out/oi.parquet : event_id, snapshot date, one-sided open interest (USD)

    python scripts/reservoir/rv_markouts.py
"""
from __future__ import annotations

import datetime as dt

from rv_common import FILLS_FIRST, FILLS_LAST, OUT, RAW, connect, write_atomic


def candle_files(days) -> str:
    fs = [RAW / "candles_1m" / f"candles_1m_{d}.parquet" for d in days]
    return "[" + ", ".join(f"'{f.as_posix()}'" for f in fs if f.exists()) + "]"


def main() -> None:
    c = connect()
    ev = (OUT / "events.parquet").as_posix()
    days = [r[0] for r in c.execute(f"""SELECT DISTINCT strftime(t, '%Y-%m-%d') FROM '{ev}'
                                        WHERE t >= TIMESTAMPTZ '{FILLS_FIRST} 00:00+00' ORDER BY 1""").fetchall()]
    for day in days:
        dst = OUT / "markouts" / f"{day}.parquet"
        if dst.exists():
            continue
        d0 = dt.date.fromisoformat(day)
        src = candle_files([(d0 + dt.timedelta(days=k)).isoformat() for k in (-1, 0, 1)])
        if src == "[]":
            continue
        coins = [r[0] for r in c.execute(f"SELECT DISTINCT coin FROM '{ev}' WHERE strftime(t, '%Y-%m-%d') = '{day}'").fetchall()]
        inl = ", ".join("'" + x.replace("'", "") + "'" for x in coins)
        c.execute(f"""CREATE OR REPLACE TEMP TABLE k AS
                      SELECT coin, minute, high::DOUBLE AS high, low::DOUBLE AS low, close::DOUBLE AS close,
                             (close * volume)::DOUBLE AS usd
                      FROM read_parquet({src}) WHERE asset_class = 'perp' AND coin IN ({inl})""")
        c.execute(f"CREATE OR REPLACE TEMP TABLE e AS SELECT event_id, coin, t, d FROM '{ev}' WHERE strftime(t, '%Y-%m-%d') = '{day}'")

        def asof(h: str, name: str) -> str:
            return f"""(SELECT e.event_id, k.close AS {name} FROM e ASOF JOIN k
                        ON e.coin = k.coin AND k.minute <= e.t + INTERVAL {h} - INTERVAL 1 MINUTE
                        WHERE k.minute >= e.t + INTERVAL {h} - INTERVAL 31 MINUTE)"""
        write_atomic(c, f"""
            WITH v AS (SELECT e.event_id, sum(k.usd) AS vol24_usd FROM e JOIN k ON e.coin = k.coin
                       AND k.minute >= e.t - INTERVAL 24 HOUR AND k.minute < date_trunc('minute', e.t) GROUP BY 1),
                 a AS (SELECT e.event_id, CASE WHEN any_value(e.d) = 1 THEN min(k.low) ELSE max(k.high) END AS adverse_60m
                       FROM e JOIN k ON e.coin = k.coin AND k.minute > date_trunc('minute', e.t)
                       AND k.minute <= e.t + INTERVAL 60 MINUTE GROUP BY 1)
            SELECT e.event_id, v.vol24_usd, a.adverse_60m, m1.px_1m, m2.px_1h, m3.px_24h
            FROM e LEFT JOIN v USING (event_id) LEFT JOIN a USING (event_id)
            LEFT JOIN {asof("'2 minutes'", "px_1m")} m1 USING (event_id)
            LEFT JOIN {asof("'61 minutes'", "px_1h")} m2 USING (event_id)
            LEFT JOIN {asof("'1441 minutes'", "px_24h")} m3 USING (event_id)
        """, dst)
    write_atomic(c, f"SELECT * FROM read_parquet('{(OUT / 'markouts').as_posix()}/*.parquet')", OUT / "markouts.parquet")

    # one-sided open interest per market at each snapshot, then the nearest earlier snapshot per event
    snaps = sorted((RAW / "snapshots").glob("positions_*.parquet"))
    parts = " UNION ALL ".join(
        f"SELECT DATE '{p.stem.split('_')[1]}' AS snap, market AS coin, sum(abs(notional)) FILTER (WHERE size > 0)::DOUBLE AS oi_usd "
        f"FROM '{p.as_posix()}' GROUP BY ALL" for p in snaps)
    write_atomic(c, f"""
        WITH o AS ({parts})
        SELECT e.event_id, o.snap, o.oi_usd FROM '{ev}' e ASOF JOIN o
        ON e.coin = o.coin AND o.snap <= CAST(e.t AS DATE)
    """, OUT / "oi.parquet")
    print(c.execute(f"SELECT count(*), count(vol24_usd), count(px_1h), count(px_24h), count(adverse_60m) FROM '{(OUT / 'markouts.parquet').as_posix()}'").fetchall())
    print(c.execute(f"SELECT count(*) FROM '{(OUT / 'oi.parquet').as_posix()}'").fetchall())
    _ = FILLS_LAST


if __name__ == "__main__":
    main()
