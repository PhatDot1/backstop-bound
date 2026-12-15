#!/usr/bin/env python3
"""Step 2: the vault's side of every takeover, and the vault set's fills.

Pass ``cp``: for every venue-day that has backstop fills (from the events
table) read that day's fills remotely and keep the rows of backstop trades
(both sides). The other side of the liquidated account is the vault.
  -> out/backstop/<dex>/<date>.parquet

Pass ``set``: who is on the other side, per venue: a listed child vault of the
venue's community vault, an account closed by auto-deleveraging, or another
account. The vault set of the validator-operated venue is the listed child
vaults that took at least 0.01 % of the vault-side notional (this leaves out
the vault's market-making strategy, which took one fill in the year).
  -> out/other_side.parquet, out/vault_set.parquet

Pass ``fills``: every fill of the vault set on the validator-operated venue,
for every day.
  -> out/vfills/<date>.parquet

Pass ``bfills``: the same for the accounts that take backstop fills on the
builder-deployed venues without being auto-deleveraged (each venue's
liquidator; they are not named anywhere).
  -> out/bfills/<dex>/<date>.parquet

    python scripts/reservoir/rv_vault.py cp
    python scripts/reservoir/rv_vault.py set data/processed/reservoir/vault_addresses.json
    python scripts/reservoir/rv_vault.py fills
    python scripts/reservoir/rv_vault.py bfills
    python scripts/reservoir/rv_vault.py crash data/processed/reservoir/vault_addresses.json

Pass ``crash``: 10 October 2025 is before the daily fills begin; the archive
has that day as one file. The fills of the listed child vaults that took
backstop positions that day.
  -> out/crash_vault.parquet
"""
from __future__ import annotations

import sys
import time

from rv_common import FILLS_FIRST, FILLS_LAST, HF, MAIN, OUT, connect, write_atomic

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
    mode = sys.argv[1]
    only = set(sys.argv[2:]) if mode == "cp" else set()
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
        import json
        kids = [x.lower() for x in json.load(open(sys.argv[2], encoding="utf-8"))["child_addresses"]]
        inl = ", ".join("'" + k.replace("'", "") + "'" for k in kids)
        b = f"read_parquet('{(OUT / 'backstop').as_posix()}/*/*.parquet')"
        write_atomic(c, f"""
            SELECT dex, address,
                   CASE WHEN direction = 'Auto-Deleveraging' THEN 'adl'
                        WHEN lower(address) IN ({inl}) THEN 'listed child vault' ELSE 'other account' END AS kind,
                   count(*) AS fills, sum(price * size) AS usd, min(timestamp) AS first_t, max(timestamp) AS last_t,
                   count(*) FILTER (WHERE (side = 'buy' AND start_position < 0) OR (side = 'sell' AND start_position > 0)) AS reducing_fills
            FROM {b} WHERE NOT coalesce(is_liquidation, false) GROUP BY ALL
        """, OUT / "other_side.parquet")
        o = (OUT / "other_side.parquet").as_posix()
        write_atomic(c, f"""
            SELECT address, fills, usd FROM '{o}' WHERE dex = '{MAIN}' AND kind = 'listed child vault'
            AND usd >= 1e-4 * (SELECT sum(usd) FROM '{o}' WHERE dex = '{MAIN}' AND kind = 'listed child vault')
        """, OUT / "vault_set.parquet")
        print(c.execute(f"SELECT dex, kind, count(DISTINCT address), sum(fills), round(sum(usd)), sum(reducing_fills) FROM '{o}' GROUP BY ALL ORDER BY 1, 2").fetchall())
        print(c.execute(f"SELECT * FROM '{(OUT / 'vault_set.parquet').as_posix()}'").fetchall())
    elif mode == "fills":
        vs = (OUT / "vault_set.parquet").as_posix()
        addrs = [r[0] for r in c.execute(f"SELECT address FROM '{vs}'").fetchall()]
        inl = ", ".join("'" + a.replace("'", "") + "'" for a in addrs)
        cols = COLS.replace(", tx_hash", "")
        for (day,) in c.execute(f"""SELECT strftime(x, '%Y-%m-%d') FROM generate_series(DATE '{FILLS_FIRST}', DATE '{FILLS_LAST}', INTERVAL 1 DAY) g(x)""").fetchall():
            dst = OUT / "vfills" / f"{day}.parquet"
            miss = dst.with_suffix(".missing")
            if dst.exists() or miss.exists():
                continue
            t0 = time.time()
            ok = attempt(lambda: write_atomic(c, f"SELECT {cols} FROM '{remote(MAIN, day)}' WHERE address IN ({inl})", dst), day)
            if ok is None:
                miss.parent.mkdir(parents=True, exist_ok=True)
                miss.write_text("no file\n")
            print(day, {True: "ok", None: "no file", False: "FAILED"}[ok], round(time.time() - t0, 1), flush=True)
    elif mode == "crash":
        import json
        kids = [x.lower() for x in json.load(open(sys.argv[2], encoding="utf-8"))["child_addresses"]]
        inl = ", ".join("'" + k.replace("'", "") + "'" for k in kids)
        f = f"{HF}/crash_fills/fills_2025-10-10.parquet"
        takers = [r[0] for r in c.execute(f"""SELECT DISTINCT lower(address) FROM '{f}' WHERE lower(address) IN ({inl})
            AND liquidation_method = 'backstop' AND NOT coalesce(is_liquidation, false) AND direction <> 'Auto-Deleveraging'""").fetchall()]
        tin = ", ".join("'" + k + "'" for k in takers)
        write_atomic(c, f"SELECT {COLS.replace(', tx_hash', '')} FROM '{f}' WHERE lower(address) IN ({tin})", OUT / "crash_vault.parquet")
        print(len(takers), c.execute(f"SELECT count(*), sum(realized_pnl) - sum(fee) FROM '{(OUT / 'crash_vault.parquet').as_posix()}'").fetchall())
    elif mode == "bfills":
        o = (OUT / "other_side.parquet").as_posix()
        for dex, first in c.execute(f"SELECT dex, strftime(min(first_t), '%Y-%m-%d') FROM '{o}' WHERE kind = 'other account' AND dex <> '{MAIN}' GROUP BY 1 ORDER BY 1").fetchall():
            addrs = [r[0] for r in c.execute(f"SELECT DISTINCT address FROM '{o}' WHERE kind = 'other account' AND dex = '{dex}'").fetchall()]
            inl = ", ".join("'" + a.replace("'", "") + "'" for a in addrs)
            cols = COLS.replace(", tx_hash", "")
            # from three days before the venue's first takeover, so that the starting position is seen
            for (day,) in c.execute(f"""SELECT strftime(x, '%Y-%m-%d') FROM generate_series(
                    greatest(DATE '{FILLS_FIRST}', DATE '{first}' - 3), DATE '{FILLS_LAST}', INTERVAL 1 DAY) g(x)""").fetchall():
                dst = OUT / "bfills" / dex / f"{day}.parquet"
                miss = dst.with_suffix(".missing")
                if dst.exists() or miss.exists():
                    continue
                t0 = time.time()
                ok = attempt(lambda: write_atomic(c, f"SELECT {cols} FROM '{remote(dex, day)}' WHERE address IN ({inl})", dst), f"{dex} {day}")
                if ok is None:
                    miss.parent.mkdir(parents=True, exist_ok=True)
                    miss.write_text("no file\n")
                print(dex, day, {True: "ok", None: "no file", False: "FAILED"}[ok], round(time.time() - t0, 1), flush=True)
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
