#!/usr/bin/env python3
"""Step 1: the takeover events, from the liquidation table.

An event is all backstop fills of one liquidated account in one market in one
transaction that were settled the same way (docs/EMPIRICAL_PLAN.md and the
deviations recorded in docs/REVIEW.md). ``settled`` says how:

  'vault'  the position was taken over by another account: on the
           validator-operated venue a child vault of the community vault;
  'adl'    the position was closed directly against opposing traders by
           auto-deleveraging (the fill's trade id is in the ADL table).

``account_is_vault`` marks events in which the liquidated account is itself
one of the venue's listed child vaults (the vault's own position being
deleveraged). Writes ``out/events.parquet``:

  event_id, dex, coin, address (liquidated account; never leaves the work
  directory), tx_hash, t (first fill), fills, q (size), d (+1 inherited long,
  -1 inherited short), isolated, p_m (mark that triggered), p_e (size-weighted
  fill price = the vault's entry price), n_usd = q * p_m,
  s_obs = d * (p_m - p_e) / p_m, user_pnl (realised by the liquidated account)

and ``out/liq_minutes.parquet`` (distinct liquidated accounts per market and
minute, both methods) for the cascade criterion.

    python scripts/reservoir/rv_events.py data/processed/reservoir/vault_addresses.json
"""
from __future__ import annotations

import json
import sys

from rv_common import OUT, RAW, connect, liq_sql, write_atomic


def main() -> None:
    c = connect()
    L = liq_sql()
    kids = [x.lower() for x in json.load(open(sys.argv[1], encoding="utf-8"))["child_addresses"]]
    inl = ", ".join("'" + k.replace("'", "") + "'" for k in kids)
    adl = (RAW / "adl" / "adl_all.parquet").as_posix()
    write_atomic(c, f"""
        SELECT row_number() OVER (ORDER BY min(timestamp), dex, coin, address, tx_hash, settled) AS event_id,
               settled, lower(address) IN ({inl}) AS account_is_vault,
               dex, coin, address, tx_hash, min(timestamp) AS t, count(*) AS fills,
               sum(size)::DOUBLE AS q,
               CASE WHEN any_value(direction) LIKE '%Long' THEN 1 ELSE -1 END AS d,
               bool_or(direction LIKE '%Isolated%') AS isolated,
               (sum(size * liquidation_mark_px) / sum(size))::DOUBLE AS p_m,
               (sum(size * price) / sum(size))::DOUBLE AS p_e,
               sum(size * liquidation_mark_px)::DOUBLE AS n_usd,
               sum(realized_pnl)::DOUBLE AS user_pnl,
               count(DISTINCT direction) AS n_dir
        FROM (SELECT l.*, CASE WHEN a.trade_id IS NULL THEN 'vault' ELSE 'adl' END AS settled
              FROM {L} l LEFT JOIN (SELECT DISTINCT trade_id FROM '{adl}') a USING (trade_id)
              WHERE l.liquidation_method = 'backstop')
        GROUP BY dex, coin, address, tx_hash, settled
    """, OUT / "events0.parquet")
    write_atomic(c, f"""
        SELECT *, d * (p_m - p_e) / p_m AS s_obs FROM '{(OUT / 'events0.parquet').as_posix()}'
    """, OUT / "events.parquet")
    (OUT / "events0.parquet").unlink()
    write_atomic(c, f"""
        SELECT dex, coin, date_trunc('minute', timestamp) AS minute,
               count(DISTINCT address) AS accounts, sum(price * size)::DOUBLE AS usd,
               count(DISTINCT address) FILTER (WHERE liquidation_method = 'backstop') AS accounts_backstop
        FROM {L} GROUP BY ALL
    """, OUT / "liq_minutes.parquet")
    e = (OUT / "events.parquet").as_posix()
    print(c.execute(f"SELECT dex = 'hyperliquid', settled, account_is_vault, count(*), sum(fills), round(sum(n_usd)), max(n_dir) FROM '{e}' GROUP BY ALL ORDER BY 1, 2, 3").fetchall())


if __name__ == "__main__":
    main()
