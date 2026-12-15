#!/usr/bin/env python3
"""Step 1: the takeover events, from the liquidation table.

A takeover event is all backstop fills of one liquidated account in one market
in one transaction (docs/EMPIRICAL_PLAN.md). Writes ``out/events.parquet``:

  event_id, dex, coin, address (liquidated account; never leaves the work
  directory), tx_hash, t (first fill), fills, q (size), d (+1 inherited long,
  -1 inherited short), isolated, p_m (mark that triggered), p_e (size-weighted
  fill price = the vault's entry price), n_usd = q * p_m,
  s_obs = d * (p_m - p_e) / p_m, user_pnl (realised by the liquidated account)

and ``out/liq_minutes.parquet`` (distinct liquidated accounts per market and
minute, both methods) for the cascade criterion.

    python scripts/reservoir/rv_events.py
"""
from __future__ import annotations

from rv_common import OUT, connect, liq_sql, write_atomic


def main() -> None:
    c = connect()
    L = liq_sql()
    write_atomic(c, f"""
        SELECT row_number() OVER (ORDER BY min(timestamp), dex, coin, address, tx_hash) AS event_id,
               dex, coin, address, tx_hash, min(timestamp) AS t, count(*) AS fills,
               sum(size)::DOUBLE AS q,
               CASE WHEN any_value(direction) LIKE '%Long' THEN 1 ELSE -1 END AS d,
               bool_or(direction LIKE '%Isolated%') AS isolated,
               (sum(size * liquidation_mark_px) / sum(size))::DOUBLE AS p_m,
               (sum(size * price) / sum(size))::DOUBLE AS p_e,
               sum(size * liquidation_mark_px)::DOUBLE AS n_usd,
               sum(realized_pnl)::DOUBLE AS user_pnl,
               count(DISTINCT direction) AS n_dir
        FROM {L}
        WHERE liquidation_method = 'backstop'
        GROUP BY dex, coin, address, tx_hash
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
    print(c.execute(f"SELECT count(*), sum(fills), count(DISTINCT coin), count(DISTINCT dex), min(t), max(t), max(n_dir) FROM '{e}'").fetchall())


if __name__ == "__main__":
    main()
