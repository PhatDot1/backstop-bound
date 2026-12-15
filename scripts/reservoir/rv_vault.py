#!/usr/bin/env python3
"""Step 2: the vault's side of every takeover, and the vault set's fills.

Pass ``cp``: for every venue-day that has backstop fills (from the events
table) read that day's fills remotely and keep the rows of backstop trades
(both sides). The other side of the liquidated account is the vault.
  -> out/backstop/<dex>/<date>.parquet

Pass ``set``: the vault set of each venue = the addresses on the other side.
  -> out/vault_set.parquet

Pass ``fills``: every fill of the vault set, for every day of the venue.
  -> out/vault_fills/<dex>/<date>.parquet

    python scripts/reservoir/rv_vault.py cp|set|fills [dex ...]
"""
from __future__ import annotations

import sys
import time

from rv_common import FILLS_FIRST, FILLS_LAST, HF, OUT, connect, write_atomic

COLS = ("coin, dex, price::DOUBLE AS price, size::DOUBLE AS size, side, timestamp, direction, "
        "realized_pnl::DOUBLE AS realized_pnl, fee::DOUBLE AS fee, address, crossed, "
        "start_position::DOUBLE AS start_position, is_liquidation, "
        "liquidation_mark_px::DOUBLE AS liquidation_mark_px, liquidation_method, trade_id, tx_hash")


def remote(dex: str, day: str) -> str:
    return f"{HF}/fills_perp/{dex}/fills_perp_{dex}_{day}.parquet"


def attempt(fn, what: str):
    """True when done, None when the file does not exist, False when it kept failing."""
    for k in range(4):
        try:
            fn()
            return True
        except Exception as e:                      # network, rate limit, missing file
            msg = str(e)[:160].replace("\n", " ")
            print("retry" if k < 3 else "FAILED", what, msg, flush=True)
            if "404" in msg:
                return None
            time.sleep(20 * (k + 1))
    return False


def main() -> None:
    mode, only = sys.argv[1], set(sys.argv[2:])
    c = connect(remote=mode != "set")
    ev = (OUT / "events.parquet").as_posix()
    if mode == "cp":
        days = c.execute(f"""SELECT dex, strftime(t, '%Y-%m-%d') AS day, count(*) FROM '{ev}'
                             WHERE t >= TIMESTAMPTZ '{FILLS_FIRST} 00:00+00' GROUP BY ALL ORDER BY 2, 1""").fetchall()
        for dex, day, n in days:
            dst = OUT / "backstop" / dex / f"{day}.parquet"
            if dst.exists() or (only and dex not in only):
                continue
            t0 = time.time()
            ok = attempt(lambda: write_atomic(c, f"SELECT {COLS} FROM '{remote(dex, day)}' WHERE liquidation_method = 'backstop'", dst),
                         f"{dex} {day}")
            print(dex, day, n, "ok" if ok else "missing", round(time.time() - t0, 1), flush=True)
    elif mode == "set":
        b = f"read_parquet('{(OUT / 'backstop').as_posix()}/*/*.parquet')"
        write_atomic(c, f"""
            SELECT dex, address, count(*) AS fills, sum(price * size) AS usd, min(timestamp) AS first_t, max(timestamp) AS last_t
            FROM {b} WHERE NOT coalesce(is_liquidation, false) GROUP BY ALL
        """, OUT / "vault_set.parquet")
        print(c.execute(f"SELECT dex, count(*), sum(fills), round(sum(usd)) FROM '{(OUT / 'vault_set.parquet').as_posix()}' GROUP BY ALL ORDER BY 3 DESC").fetchall())
    elif mode == "fills":
        vs = (OUT / "vault_set.parquet").as_posix()
        for dex, first, last in c.execute(f"SELECT dex, min(first_t), max(last_t) FROM '{vs}' GROUP BY 1 ORDER BY 1").fetchall():
            if only and dex not in only:
                continue
            addrs = [r[0] for r in c.execute(f"SELECT DISTINCT address FROM '{vs}' WHERE dex = ?", [dex]).fetchall()]
            inl = ", ".join("'" + a.replace("'", "") + "'" for a in addrs)
            for (day,) in c.execute(f"""SELECT strftime(x, '%Y-%m-%d') FROM generate_series(DATE '{FILLS_FIRST}', DATE '{FILLS_LAST}', INTERVAL 1 DAY) g(x)""").fetchall():
                dst = OUT / "vault_fills" / dex / f"{day}.parquet"
                miss = dst.with_suffix(".missing")
                if dst.exists() or miss.exists():
                    continue
                t0 = time.time()
                ok = attempt(lambda: write_atomic(c, f"SELECT {COLS} FROM '{remote(dex, day)}' WHERE address IN ({inl})", dst), f"{dex} {day}")
                if ok is None:
                    miss.parent.mkdir(parents=True, exist_ok=True)
                    miss.write_text("no file or unreadable\n")
                print(dex, day, {True: "ok", None: "no file", False: "FAILED"}[ok], round(time.time() - t0, 1), flush=True)
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
