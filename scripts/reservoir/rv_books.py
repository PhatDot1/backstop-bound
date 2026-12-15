#!/usr/bin/env python3
"""Step 3: the venue's own order book just before each takeover.

For every takeover from 15 Dec 2025 on: the last one-minute snapshot of the
market at least one second and at most ten minutes before it, and from it the
side the vault must trade into to close (bids for an inherited long).

  -> out/books/<date>.parquet : event_id, snap_time, mid, px[], sz[]
     (levels of that side, nearest first)

    python scripts/reservoir/rv_books.py
"""
from __future__ import annotations

import datetime as dt
import time

from rv_common import BOOKS_FIRST, HF, OUT, connect, write_atomic


def remote(day: str) -> str:
    return f"{HF}/orderbooks_perps/orderbooks_perps_{day}.parquet"


def main() -> None:
    c = connect(remote=True)
    ev = (OUT / "events.parquet").as_posix()
    days = [r[0] for r in c.execute(f"""SELECT DISTINCT strftime(t, '%Y-%m-%d') FROM '{ev}'
                                        WHERE t >= TIMESTAMPTZ '{BOOKS_FIRST} 00:10+00' ORDER BY 1""").fetchall()]
    for day in days:
        dst = OUT / "books" / f"{day}.parquet"
        if dst.exists():
            continue
        t0 = time.time()
        early = c.execute(f"""SELECT count(*) FROM '{ev}' WHERE strftime(t, '%Y-%m-%d') = '{day}'
                              AND t < TIMESTAMPTZ '{day} 00:10+00'""").fetchone()[0]
        files = [remote(day)]
        if early:
            prev = (dt.date.fromisoformat(day) - dt.timedelta(days=1)).isoformat()
            if prev >= BOOKS_FIRST:
                files.append(remote(prev))
        coins = [r[0] for r in c.execute(f"SELECT DISTINCT coin FROM '{ev}' WHERE strftime(t, '%Y-%m-%d') = '{day}'").fetchall()]
        inl = ", ".join("'" + x.replace("'", "") + "'" for x in coins)
        src = "[" + ", ".join(f"'{f}'" for f in files) + "]"
        sql = f"""
            WITH e AS (SELECT event_id, coin, t, d FROM '{ev}' WHERE strftime(t, '%Y-%m-%d') = '{day}'),
                 b AS (SELECT coin, time, bids, asks FROM read_parquet({src}) WHERE coin IN ({inl})),
                 j AS (SELECT e.event_id, e.d, b.time AS snap_time, b.bids, b.asks
                       FROM e ASOF JOIN b ON e.coin = b.coin AND b.time <= e.t - INTERVAL 1 SECOND
                       WHERE b.time >= e.t - INTERVAL 10 MINUTE)
            SELECT event_id, snap_time,
                   (bids[1].px::DOUBLE + asks[1].px::DOUBLE) / 2 AS mid,
                   list_transform(CASE WHEN d = 1 THEN bids ELSE asks END, lambda x: x.px::DOUBLE) AS px,
                   list_transform(CASE WHEN d = 1 THEN bids ELSE asks END, lambda x: x.sz::DOUBLE) AS sz
            FROM j WHERE len(bids) > 0 AND len(asks) > 0
        """
        ok = False
        for k in range(4):
            try:
                write_atomic(c, sql, dst)
                ok = True
                break
            except Exception as e:
                print("retry", day, str(e)[:200].replace("\n", " "), flush=True)
                time.sleep(20 * (k + 1))
        print(day, len(coins), "ok" if ok else "FAILED", round(time.time() - t0, 1), flush=True)


if __name__ == "__main__":
    main()
