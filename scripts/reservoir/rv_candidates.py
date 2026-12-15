#!/usr/bin/env python3
"""Step 6: criteria C4 and C5 for the events that pass C1 to C3, and the final
classes (docs/EMPIRICAL_PLAN.md).

For each candidate the market's fills from 72 hours before to 24 hours after
the takeover are read remotely, one day and market at a time, into
``out/candfills/`` (resumable). Accounts are used only inside the work
directory; the result files hold counts, rounded sizes, days and flags.

  -> out/results/classes.json, out/results/candidates_c45.csv

    python scripts/reservoir/rv_candidates.py fetch
    python scripts/reservoir/rv_candidates.py classify
"""
from __future__ import annotations

import csv
import json
import sys
import time
from collections import Counter

import rv_model as M
from rv_common import FILLS_FIRST, FILLS_LAST, OUT, connect, write_atomic
from rv_vault import attempt, remote

RES = OUT / "results"
COLS = ("address, side, size::DOUBLE AS size, price::DOUBLE AS price, timestamp, direction, "
        "start_position::DOUBLE AS start_position, coalesce(realized_pnl::DOUBLE, 0) AS realized_pnl, "
        "coalesce(fee::DOUBLE, 0) AS fee, trade_id")


def safe(coin: str) -> str:
    return "".join(ch if ch.isalnum() else "_" for ch in coin)


def candidates(c):
    ids = [int(r["event_id"]) for r in csv.DictReader(open(RES / "candidates.csv", encoding="utf-8"))]
    if not ids:
        return []
    return c.execute(f"""SELECT event_id, dex, coin, address, t, q, d, p_m, s_obs, n_usd,
                                strftime(t - INTERVAL 72 HOUR, '%Y-%m-%d'), strftime(t + INTERVAL 24 HOUR, '%Y-%m-%d')
                         FROM '{(OUT / 'events.parquet').as_posix()}' WHERE event_id IN ({", ".join(map(str, ids))})
                         ORDER BY event_id""").fetchall()


def days(c, a: str, b: str):
    return [r[0] for r in c.execute(f"""SELECT strftime(x, '%Y-%m-%d') FROM generate_series(
        greatest(DATE '{a}', DATE '{FILLS_FIRST}'), least(DATE '{b}', DATE '{FILLS_LAST}'), INTERVAL 1 DAY) g(x)""").fetchall()]


def main() -> None:
    mode = sys.argv[1]
    c = connect(remote=mode == "fetch")
    cands = candidates(c)
    if mode == "fetch":
        for _, dex, coin, _, _, _, _, _, _, _, a, b in cands:
            for day in days(c, a, b):
                dst = OUT / "candfills" / dex / safe(coin) / f"{day}.parquet"
                miss = dst.with_suffix(".missing")
                if dst.exists() or miss.exists():
                    continue
                t0 = time.time()
                lit = coin.replace("'", "")
                ok = attempt(lambda: write_atomic(c, f"SELECT {COLS} FROM '{remote(dex, day)}' WHERE coin = '{lit}'", dst), f"{dex} {coin} {day}")
                if ok is None:
                    miss.parent.mkdir(parents=True, exist_ok=True)
                    miss.write_text("no file\n")
                print(dex, coin, day, ok, round(time.time() - t0, 1), flush=True)
        return
    vs = (OUT / "vault_set.parquet").as_posix()
    os_ = (OUT / "other_side.parquet").as_posix()
    flags = {f["event_id"]: f for f in json.load(open(OUT / "event_flags.json"))}
    rows = []
    for eid, dex, coin, addr, t, q, d, p_m, s, n_usd, a, b in cands:
        files = [(OUT / "candfills" / dex / safe(coin) / f"{day}.parquet") for day in days(c, a, b)]
        files = [f.as_posix() for f in files if f.exists()]
        if not files:
            rows.append({"event_id": eid, "c4": None, "c5": None})
            continue
        src = "read_parquet([" + ", ".join(f"'{f}'" for f in files) + "])"
        ts = f"TIMESTAMPTZ '{t.isoformat()}'"
        c.execute(f"""CREATE OR REPLACE TEMP TABLE f AS SELECT *, CASE WHEN side = 'buy' THEN size ELSE -size END AS signed
                      FROM {src} WHERE timestamp >= {ts} - INTERVAL 72 HOUR AND timestamp <= {ts} + INTERVAL 24 HOUR""")
        # the liquidated account: position 72 hours earlier and just before the liquidation
        own = c.execute(f"""SELECT arg_min(start_position, (timestamp, trade_id)), count(*) FROM f
                            WHERE address = ? AND timestamp < {ts}""", [addr]).fetchone()
        liq = c.execute(f"""SELECT arg_min(start_position, (timestamp, trade_id)) FROM f
                            WHERE address = ? AND timestamp >= {ts}""", [addr]).fetchone()[0]
        pos_before = liq if liq is not None else d * q
        pos_72 = own[0] if own[1] else pos_before
        fresh = M.c4_fresh_share(d, pos_before, pos_72)
        # every other account: size opened in the direction of the later move, and what it realised afterwards
        acc = c.execute(f"""
            WITH pre AS (SELECT address, arg_min(start_position, (timestamp, trade_id)) AS p0,
                                arg_max(start_position + signed, (timestamp, trade_id)) AS p1
                         FROM f WHERE timestamp < {ts} GROUP BY 1),
                 post AS (SELECT address, sum(realized_pnl - fee) AS pnl FROM f WHERE timestamp >= {ts} GROUP BY 1)
            SELECT pre.address, {-d} * (p1 - p0) AS opened, coalesce(post.pnl, 0) AS pnl
            FROM pre LEFT JOIN post USING (address)
            WHERE pre.address <> ? AND pre.address NOT IN (SELECT address FROM '{vs}')
              AND pre.address NOT IN (SELECT address FROM '{os_}' WHERE kind <> 'adl')
        """, [addr]).fetchall()
        met, size, pnl = M.c5_winners([(o, p) for _, o, p in acc], q)
        linked = None
        if met:
            top = sorted((x for x in acc if x[1] > 0), key=lambda x: -x[1])[:5]
            alt = sorted((x for x in acc if x[1] > 0 and x[2] > 0), key=lambda x: -x[1])[:5]
            grp = top if (sum(x[1] for x in top) >= 0.5 * q and sum(x[2] for x in top) > 0) else alt
            inl = ", ".join("'" + x[0].replace("'", "") + "'" for x in grp)
            side = "buy" if d == 1 else "sell"
            tot, with_them = c.execute(f"""
                SELECT coalesce(sum(size), 0), coalesce(sum(size) FILTER (WHERE trade_id IN
                         (SELECT trade_id FROM f WHERE address IN ({inl}))), 0)
                FROM f WHERE address = ? AND timestamp < {ts} AND side = '{side}'""", [addr]).fetchone()
            linked = (with_them / tot) if tot else None
        c4, c5 = fresh >= 0.8, met
        cls = M.classify(flags[eid]["c"] + [c4, c5], flags[eid]["accounts_10m"])
        rows.append({"event_id": eid, "dex": dex, "coin": coin, "day_utc": t.strftime("%Y-%m-%d"),
                     "n_usd_rounded": round(n_usd, -3), "fresh_share": round(fresh, 2), "c4": c4, "c5": c5,
                     "c5_opened_over_q": round(size / q, 2), "c5_pnl_24h_usd": round(pnl, -2),
                     "linked_share": None if linked is None else round(linked, 2), "linked": bool(linked is not None and linked >= 0.25),
                     "accounts_liquidated_within_5m": flags[eid]["accounts_10m"], "class": cls})
    keys = ["event_id", "dex", "coin", "day_utc", "n_usd_rounded", "fresh_share", "c4", "c5", "c5_opened_over_q",
            "c5_pnl_24h_usd", "linked_share", "linked", "accounts_liquidated_within_5m", "class"]
    with open(RES / "candidates_c45.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(keys)
        for r in rows:
            w.writerow(["" if r.get(k) is None else r[k] for k in keys])
    cand_cls = {r["event_id"]: r.get("class") for r in rows}
    final, by_cls = Counter(), {}
    for f in flags.values():
        k = cand_cls.get(f["event_id"]) or M.classify(f["c"] + [False, False], f["accounts_10m"])
        final[k] += 1
        by_cls.setdefault(f["cls"], Counter())[k] += 1
    out = {"events_in_window": len(flags), "classes": dict(final), "classes_by_settlement": {k: dict(v) for k, v in by_cls.items()},
           "candidates_C1_C2_C3": len(rows), "without_fills": sum(1 for r in rows if r.get("c4") is None),
           "C4": sum(1 for r in rows if r.get("c4")), "C5": sum(1 for r in rows if r.get("c5")),
           "C4_and_C5": sum(1 for r in rows if r.get("c4") and r.get("c5")),
           "linked_among_manipulation_shaped": sum(1 for r in rows if r.get("class") == "manipulation-shaped" and r.get("linked"))}
    ratio = {int(r["event_id"]): r["n_over_k_lin"] for r in csv.DictReader(open(RES / "candidates.csv", encoding="utf-8"))}
    ms = [r["event_id"] for r in rows if r.get("class") == "manipulation-shaped"]
    with_book = [float(ratio[i]) for i in ms if ratio.get(i) not in (None, "")]
    out["T4"] = {"manipulation_shaped": len(ms), "with_book": len(with_book),
                 "above_k_lin": sum(1 for x in with_book if x > 1), "at_or_below_k_lin": sum(1 for x in with_book if x <= 1),
                 "prediction": "at_or_below_k_lin == 0", "passed": all(x > 1 for x in with_book),
                 "vacuous": len(with_book) == 0}
    json.dump(out, open(RES / "classes.json", "w", encoding="utf-8"), indent=1)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
