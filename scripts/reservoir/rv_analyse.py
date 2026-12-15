#!/usr/bin/env python3
"""Step 5: census, episodes and the pre-stated tests (docs/EMPIRICAL_PLAN.md).

Reads the intermediate tables of steps 1 to 4 in the work directory and writes
small result files to ``out/results/`` (no account addresses):

  results.json      every figure quoted in the paper
  by_market.csv     takeovers per market
  by_month.csv      takeovers per month and venue
  episodes.csv      one row per closed episode in the fills window
  candidates.csv    events that pass C1 to C3 (market, time, sizes; no accounts)

    python scripts/reservoir/rv_analyse.py --lmax data/processed/latest.json \
        --vaults data/processed/reservoir/vault_addresses.json
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import math
import os
from collections import Counter, defaultdict

import rv_model as M
from rv_common import BOOKS_FIRST, FILLS_FIRST, MAIN, OUT, RAW, connect

RES = OUT / "results"


def q5(xs):
    return dict(zip(("p05", "p25", "p50", "p75", "p95"), M.quantiles(xs)))


def share(a, b):
    return a / b if b else None


def load_lmax(path):
    t = json.load(open(path, encoding="utf-8"))
    out = {r["coin"]: float(r["max_leverage"]) for r in t["hyperliquid"]}
    out.update({r["coin"]: float(r["max_leverage"]) for r in t.get("builder", [])})
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--lmax", required=True)
    ap.add_argument("--vaults", required=True)
    a = ap.parse_args()
    RES.mkdir(parents=True, exist_ok=True)
    lmax = load_lmax(a.lmax)
    listed_vaults = set(x.lower() for x in json.load(open(a.vaults, encoding="utf-8"))["child_addresses"])
    c = connect()
    P = lambda name: (OUT / name).as_posix()                                    # noqa: E731
    R: dict = {"dataset": "Hydromancer/hyperliquid-reservoir (CC BY 4.0)", "plan": "docs/EMPIRICAL_PLAN.md"}
    win0 = f"TIMESTAMPTZ '{FILLS_FIRST} 00:00+00'"
    adl = (RAW / 'adl' / 'adl_all.parquet').as_posix()

    # ------------------------------------------------------------- census
    ev = c.execute(f"""
        SELECT e.event_id, e.settled, e.account_is_vault, e.dex, e.coin, epoch(e.t) AS ts, strftime(e.t, '%Y-%m-%d') AS day, e.fills, e.q, e.d, e.isolated,
               e.p_m, e.p_e, e.n_usd, e.s_obs, e.user_pnl, e.t >= {win0} AS in_window,
               m.vol24_usd, m.adverse_60m, m.px_1m, m.px_1h, m.px_24h, o.oi_usd,
               (SELECT count(*) FROM '{adl}' x
                 WHERE x.coin = e.coin AND x.timestamp >= e.t AND x.timestamp <= e.t + INTERVAL 1 HOUR) AS adl_fills_1h,
               (SELECT coalesce(sum(lm.accounts), 0) FROM '{P('liq_minutes.parquet')}' lm
                 WHERE lm.coin = e.coin AND lm.minute >= date_trunc('minute', e.t) - INTERVAL 5 MINUTE
                   AND lm.minute <= date_trunc('minute', e.t) + INTERVAL 5 MINUTE) AS accounts_10m
        FROM '{P('events.parquet')}' e
        LEFT JOIN '{P('markouts.parquet')}' m USING (event_id)
        LEFT JOIN '{P('oi.parquet')}' o USING (event_id)
        ORDER BY e.event_id
    """).fetchall()
    cols = [d[0] for d in c.description]
    E = [dict(zip(cols, r)) for r in ev]
    for e in E:
        e["cls"] = M.event_class(e["dex"] == MAIN, e["settled"], e["account_is_vault"])
    by_id = {e["event_id"]: e for e in E}
    W = [e for e in E if e["in_window"]]
    tot_n = sum(e["n_usd"] for e in E)

    def block(es):
        n = sum(e["n_usd"] for e in es)
        return {"events": len(es), "fills": sum(e["fills"] for e in es), "notional_usd": n,
                "markets": len({e["coin"] for e in es}), "days": len({e["day"] for e in es}),
                "inherited_long_share_of_notional": share(sum(e["n_usd"] for e in es if e["d"] == 1), n),
                "isolated_share_of_events": share(sum(1 for e in es if e["isolated"]), len(es)),
                "size_usd": q5([e["n_usd"] for e in es]),
                "largest_usd": max((e["n_usd"] for e in es), default=None),
                "realized_pnl_of_liquidated_accounts_usd": sum(e["user_pnl"] or 0.0 for e in es),
                "events_of_1m_usd_or_more": sum(1 for e in es if e["n_usd"] >= 1e6),
                "adl_within_1h_events": sum(1 for e in es if e["adl_fills_1h"] > 0),
                "adl_within_1h_share_of_notional": share(sum(e["n_usd"] for e in es if e["adl_fills_1h"] > 0), n)}
    oct10 = [e for e in E if e["day"] == "2025-10-10"]
    R["census_by_class"] = {k: {"all": block([e for e in E if e["cls"] == k]),
                                "fills_window": block([e for e in W if e["cls"] == k]),
                                "day_2025_10_10": block([e for e in oct10 if e["cls"] == k])} for k in M.CLASSES}
    R["census"] = {"all": block(E), "fills_window": block(W),
                   "before_fills_window": block([e for e in E if not e["in_window"]]),
                   "validator_operated": block([e for e in E if e["dex"] == MAIN]),
                   "builder_deployed": block([e for e in E if e["dex"] != MAIN]),
                   "day_2025_10_10": block(oct10),
                   "first": min(e["day"] for e in E), "last": max(e["day"] for e in E),
                   "by_venue": {d: {"events": n, "notional_usd": v} for d, n, v in c.execute(
                       f"SELECT dex, count(*), sum(n_usd) FROM '{P('events.parquet')}' GROUP BY 1 ORDER BY 3 DESC").fetchall()}}
    days = Counter()
    for e in E:
        days[e["day"]] += e["n_usd"]
    top_days = days.most_common(5)
    R["census"]["top_days_by_notional"] = [{"day": d, "notional_usd": v, "share": v / tot_n} for d, v in top_days]
    R["census"]["relative_size_fills_window"] = {
        "n_over_volume_24h": q5([e["n_usd"] / e["vol24_usd"] for e in W if e["vol24_usd"]]),
        "with_volume": sum(1 for e in W if e["vol24_usd"]),
        "n_over_open_interest": q5([e["n_usd"] / e["oi_usd"] for e in W if e["oi_usd"]]),
        "with_open_interest": sum(1 for e in W if e["oi_usd"]),
        "events_above_1pct_of_open_interest": sum(1 for e in W if e["oi_usd"] and e["n_usd"] >= 0.01 * e["oi_usd"]),
        "events_above_10pct_of_open_interest": sum(1 for e in W if e["oi_usd"] and e["n_usd"] >= 0.10 * e["oi_usd"])}
    mk = defaultdict(lambda: [0, 0.0, 0.0, 0, 0.0])
    for e in E:
        m = mk[(e["dex"], e["coin"])]
        m[0] += 1
        m[1] += e["n_usd"]
        m[2] = max(m[2], e["n_usd"])
        if e["settled"] == "vault":
            m[3] += 1
            m[4] += e["n_usd"]
    with open(RES / "by_market.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["dex", "coin", "max_leverage_2026_12_14", "backstop_events", "notional_usd", "largest_usd",
                    "taken_over_events", "taken_over_usd"])
        for (dex, coin), m in sorted(mk.items(), key=lambda kv: -kv[1][1]):
            w.writerow([dex, coin, lmax.get(coin, ""), m[0], round(m[1], 2), round(m[2], 2), m[3], round(m[4], 2)])
    mo = defaultdict(lambda: [0, 0.0])
    for e in E:
        k = (e["day"][:7], e["cls"])
        mo[k][0] += 1
        mo[k][1] += e["n_usd"]
    with open(RES / "by_month.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["month", "class", "events", "notional_usd"])
        for k in sorted(mo):
            w.writerow([k[0], k[1], mo[k][0], round(mo[k][1], 2)])

    # ------------------------------------------------------------------ T1
    with_b = [e for e in E if e["coin"] in lmax]
    iso = [e for e in with_b if e["isolated"]]
    cross = [e for e in with_b if not e["isolated"]]

    def rel(es):
        return [e["s_obs"] / M.backstop_threshold(lmax[e["coin"]]) for e in es]
    R["T1"] = {
        "events": len(E), "s_obs_nonnegative": sum(1 for e in E if e["s_obs"] >= -1e-9),
        "share_nonnegative": share(sum(1 for e in E if e["s_obs"] >= -1e-9), len(E)),
        "s_obs_zero": sum(1 for e in E if abs(e["s_obs"]) <= 1e-9),
        "s_obs": q5([e["s_obs"] for e in E]),
        "events_with_threshold": len(with_b),
        "isolated_with_threshold": len(iso),
        "isolated_within_1_05_b": sum(1 for x in rel(iso) if x <= 1.05),
        "share_isolated_within_1_05_b": share(sum(1 for x in rel(iso) if x <= 1.05), len(iso)),
        "isolated_s_over_b": q5(rel(iso)),
        "cross_with_threshold": len(cross),
        "cross_within_1_05_b": sum(1 for x in rel(cross) if x <= 1.05),
        "cross_s_over_b": q5(rel(cross)),
        "notional_weighted_s_obs": share(sum(e["s_obs"] * e["n_usd"] for e in E), tot_n),
        "forfeited_margin_usd": sum(e["s_obs"] * e["n_usd"] for e in E),
        "prediction": "share_nonnegative >= 0.99 and share_isolated_within_1_05_b >= 0.95"}
    R["T1"]["passed"] = bool(R["T1"]["share_nonnegative"] >= 0.99 and (R["T1"]["share_isolated_within_1_05_b"] or 0) >= 0.95)
    R["T1"]["by_class"] = {}
    for k in M.CLASSES:
        es = [e for e in E if e["cls"] == k]
        i2 = [e for e in es if e["isolated"] and e["coin"] in lmax]
        c2_ = [e for e in es if not e["isolated"] and e["coin"] in lmax]
        n = sum(e["n_usd"] for e in es)
        R["T1"]["by_class"][k] = {
            "events": len(es), "share_nonnegative": share(sum(1 for e in es if e["s_obs"] >= -1e-9), len(es)),
            "s_obs": q5([e["s_obs"] for e in es]),
            "isolated_with_threshold": len(i2),
            "share_isolated_within_1_05_b": share(sum(1 for x in rel(i2) if x <= 1.05), len(i2)),
            "isolated_s_over_b": q5(rel(i2)), "cross_with_threshold": len(c2_), "cross_s_over_b": q5(rel(c2_)),
            "share_cross_within_1_05_b": share(sum(1 for x in rel(c2_) if x <= 1.05), len(c2_)),
            "notional_weighted_s_obs": share(sum(e["s_obs"] * e["n_usd"] for e in es), n),
            "forfeited_margin_usd": sum(e["s_obs"] * e["n_usd"] for e in es)}

    # ------------------------------------------- mark-outs against the entry
    def under(e, key):
        return e[key] is not None and e["d"] * (e[key] - e["p_e"]) < 0
    R["markouts"] = {}
    for grp, key in [(g, k) for g in ("all",) + M.CLASSES for k in ("px_1m", "px_1h", "px_24h")]:
        es = [e for e in W if e[key] is not None and (grp == "all" or e["cls"] == grp)]
        if grp != "all":
            n = sum(e["n_usd"] for e in es)
            R["markouts"].setdefault("by_class", {}).setdefault(grp, {})[key] = {
                "events": len(es), "below_entry_share_of_events": share(sum(1 for e in es if under(e, key)), len(es)),
                "below_entry_share_of_notional": share(sum(e["n_usd"] for e in es if under(e, key)), n),
                "move_against_vault_from_mark": q5([-e["d"] * (e[key] - e["p_m"]) / e["p_m"] for e in es]),
                "mark_to_market_vs_entry_usd": sum(e["d"] * e["q"] * (e[key] - e["p_e"]) for e in es)}
            continue
        n = sum(e["n_usd"] for e in es)
        R["markouts"][key] = {
            "events": len(es), "below_entry_events": sum(1 for e in es if under(e, key)),
            "below_entry_share_of_events": share(sum(1 for e in es if under(e, key)), len(es)),
            "below_entry_share_of_notional": share(sum(e["n_usd"] for e in es if under(e, key)), n),
            "move_against_vault_from_mark": q5([-e["d"] * (e[key] - e["p_m"]) / e["p_m"] for e in es]),
            "mark_to_market_vs_entry_usd": sum(e["d"] * e["q"] * (e[key] - e["p_e"]) for e in es)}

    # ---------------------------------------------- who is on the other side
    os_ = c.execute(f"SELECT dex, address, kind, fills, usd, reducing_fills FROM '{P('other_side.parquet')}'").fetchall()
    by_kind = defaultdict(lambda: {"accounts": 0, "fills": 0, "usd": 0.0, "reducing_fills": 0, "largest_account_usd": 0.0})
    for dex, _, kind, n, u, rf in os_:
        for k in ((dex, kind), ("validator-operated" if dex == MAIN else "builder-deployed", kind)):
            b = by_kind[k]
            b["accounts"] += 1
            b["fills"] += n
            b["usd"] += u
            b["reducing_fills"] += rf
            b["largest_account_usd"] = max(b["largest_account_usd"], u) if k[0] == dex else 0.0
    vs = c.execute(f"SELECT address, fills, usd FROM '{P('vault_set.parquet')}'").fetchall()
    assert all(x.lower() in listed_vaults for x, _, _ in vs)
    main_listed = by_kind[(MAIN, "listed child vault")]["usd"]
    R["other_side"] = {
        "window": f"{FILLS_FIRST} to the end of the archive (the other side is only in the fills)",
        "by_venue_and_kind": {f"{k[0]} | {k[1]}": v for k, v in sorted(by_kind.items())},
        "vault_set_validator_operated": sorted(x for x, _, _ in vs),
        "vault_set_share_of_listed_child_vault_notional": share(sum(u for _, _, u in vs), main_listed),
        "validator_operated_other_accounts": by_kind[(MAIN, "other account")]["accounts"],
        "how": "the other side (is_liquidation = false) of fills with liquidation_method = 'backstop'; "
               "'adl' where that row's direction is Auto-Deleveraging (its trade id is in the ADL table); "
               "'listed child vault' where the address is a childAddress of the community vault in the public vaultDetails response"}

    # -------------------------------------------------------------- episodes
    c.execute(f"""CREATE TEMP TABLE tid AS
        SELECT b.dex, b.trade_id, any_value(e.event_id) AS event_id
        FROM read_parquet('{P('backstop')}/*/*.parquet') b
        JOIN '{P('events.parquet')}' e ON e.dex = b.dex AND e.coin = b.coin AND e.address = b.address AND e.tx_hash = b.tx_hash
             AND e.settled = 'vault'
        WHERE b.is_liquidation GROUP BY 1, 2""")
    srcs = [g for g, d in ((f"'{P('vfills')}/*.parquet'", OUT / "vfills"), (f"'{P('bfills')}/*/*.parquet'", OUT / "bfills"))
            if d.exists() and any(d.rglob("*.parquet")) and not (d.name == "bfills" and os.environ.get("RV_MAIN_ONLY"))]
    cur = c.execute(f"""
        SELECT f.dex, f.coin, epoch(f.timestamp) AS ts, f.address, f.side, f.size, f.price, f.start_position,
               coalesce(f.realized_pnl, 0) AS realized_pnl, coalesce(f.fee, 0) AS fee, f.direction, f.crossed,
               (f.liquidation_method = 'backstop' AND NOT coalesce(f.is_liquidation, false)
                AND f.direction <> 'Auto-Deleveraging') AS takeover,
               (f.liquidation_method = 'backstop' AND coalesce(f.is_liquidation, false)) AS own_position_deleveraged,
               f.liquidation_mark_px AS mark, t.event_id
        FROM read_parquet([{", ".join(srcs)}]) f
        LEFT JOIN tid t ON t.dex = f.dex AND t.trade_id = f.trade_id
               AND f.liquidation_method = 'backstop' AND NOT coalesce(f.is_liquidation, false)
        ORDER BY f.dex, f.coin, f.timestamp, f.trade_id
    """)
    names = [d[0] for d in cur.description]
    VT = lambda dex: "validator_operated" if dex == MAIN else "builder_deployed"   # noqa: E731
    episodes, tallies, labels_all = [], defaultdict(Counter), defaultdict(Counter)
    episodes_first, tallies_first = [], defaultdict(Counter)
    tot = defaultdict(lambda: defaultdict(float))
    buf, key = [], None

    def flush():
        if not buf:
            return
        eps, tally = M.build_episodes(M.in_position_order(buf), key[0], key[1])
        episodes.extend(eps)
        for k, v in tally.items():
            tallies[VT(key[0])][k] += (1 if v is True else (0 if v is False else v))
        eps, tally = M.build_episodes_first_run(buf, key[0], key[1])
        episodes_first.extend(eps)
        for k, v in tally.items():
            tallies_first[VT(key[0])][k] += (1 if v is True else (0 if v is False else v))
    while True:
        rows = cur.fetchmany(50_000)
        if not rows:
            break
        for r in rows:
            d = dict(zip(names, r))
            t = tot[VT(d["dex"])]
            t["fills"] += 1
            t["result_usd"] += d["realized_pnl"] - d["fee"]
            t["fees_usd"] += d["fee"]
            t["turnover_usd"] += d["size"] * d["price"]
            if d["takeover"]:
                t["takeover_fills"] += 1
                t["takeover_usd"] += d["size"] * d["price"]
            if d["own_position_deleveraged"]:
                t["own_position_deleveraged_fills"] += 1
                t["own_position_deleveraged_usd"] += d["size"] * d["price"]
                t["own_position_deleveraged_result_usd"] += d["realized_pnl"] - d["fee"]
            labels_all[VT(d["dex"])][d["direction"] + (" (taker)" if d["crossed"] else " (maker)")] += d["size"] * d["price"]
            if (d["dex"], d["coin"]) != key:
                flush()
                buf, key = [], (d["dex"], d["coin"])
            buf.append(d)
    flush()

    books = {}
    for eid, snap, mid, px, sz in c.execute(f"SELECT event_id, epoch(snap_time), mid, px, sz FROM read_parquet('{P('books')}/*.parquet')").fetchall():
        if px and mid and mid > 0:
            books[eid] = (snap, mid, px, sz)

    def evaluate(episodes, tallies):
        def vault_block(vt):
            eps = [e for e in episodes if VT(e.dex) == vt]
            closed = [e for e in eps if e.closed and e.n_usd > 0 and e.clean]
            lost = [e for e in closed if e.result < 0]
            dur = [e.end - e.start for e in closed]
            n_closed = sum(e.n_usd for e in closed)
            lab, tl = Counter(), sum(labels_all[vt].values())
            for e in closed:
                for k, v in e.close_by_label.items():
                    lab[k] += v
            by_loss = sorted(closed, key=lambda e: e.result)
            return dict(
                {k: v for k, v in tot[vt].items()},
                turnover_by_label_share={k: v / tl for k, v in labels_all[vt].most_common(12)},
                episodes=len(eps), closed_episodes=len(closed), open_when_data_end=len([e for e in eps if not e.closed]),
                started_from_a_position=len([e for e in eps if e.closed and not e.clean]),
                started_from_a_position_takeover_usd=sum(e.n_usd for e in eps if e.closed and not e.clean),
                started_from_a_position_result_usd=sum(e.result for e in eps if e.closed and not e.clean),
                markets_with_position_at_start=tallies[vt]["open_at_start"],
                openings_without_takeover=tallies[vt]["non_takeover_openings"],
                fills_outside_episodes=tallies[vt]["rows_outside_episodes"],
                result_outside_episodes_usd=tallies[vt]["pnl_outside_episodes"],
                closed={
                    "takeovers": sum(e.takeovers for e in closed), "notional_usd": n_closed,
                    "markets": len({(e.dex, e.coin) for e in closed}),
                    "result_usd": sum(e.result for e in closed),
                    "forfeited_margin_usd": sum(e.margin_usd for e in closed),
                    "result_less_margin_usd": sum(e.result - e.margin_usd for e in closed),
                    "episodes_with_loss": len(lost), "share_with_loss": share(len(lost), len(closed)),
                    "notional_of_episodes_with_loss_usd": sum(e.n_usd for e in lost),
                    "sum_of_losses_usd": sum(e.result for e in lost),
                    "sum_of_gains_usd": sum(e.result for e in closed if e.result > 0),
                    "largest_loss_usd": by_loss[0].result if by_loss else None,
                    "largest_loss_market": by_loss[0].coin if by_loss else None,
                    "largest_loss_notional_usd": by_loss[0].n_usd if by_loss else None,
                    "five_largest_losses_usd": [e.result for e in by_loss[:5] if e.result < 0],
                    "largest_gain_usd": by_loss[-1].result if by_loss else None,
                    "result_over_notional": share(sum(e.result for e in closed), n_closed),
                    "loss_rate": q5([e.loss_rate for e in closed]),
                    "s": q5([e.s for e in closed]),
                    "share_of_episodes_losing_more_than_margin_ratio": share(sum(1 for e in closed if e.loss_rate > 0), len(closed)),
                    "duration_seconds": q5(dur),
                    "closed_within_1m_share": share(sum(1 for x in dur if x <= 60), len(dur)),
                    "closed_within_1h_share": share(sum(1 for x in dur if x <= 3600), len(dur)),
                    "closed_within_24h_share": share(sum(1 for x in dur if x <= 86400), len(dur)),
                    "single_takeover_episodes": sum(1 for e in closed if e.takeovers == 1),
                    "closing_notional_by_label_share": {k: v / sum(lab.values()) for k, v in lab.most_common(10)} if lab else {}})
        vault_res = {vt: vault_block(vt) for vt in ("validator_operated", "builder_deployed")}
        closed = [e for e in episodes if e.closed and e.n_usd > 0 and e.clean]

        # ------------------------------------------------------ books, T2 and T3
        big = 1e18
        desc = {}
        for grp in ("all",) + M.CLASSES:
            es = [e for e in W if e["event_id"] in books and (grp == "all" or e["cls"] == grp)]
            rv, rk = [], []
            for e in es:
                _, mid, px, sz = books[e["event_id"]]
                v20, _, d_hat = M.depth(px, sz, mid)
                rv.append(e["n_usd"] / v20 if v20 > 0 else big)
                rk.append(min(M.ratio_to_cap(e["n_usd"], e["s_obs"], d_hat), big))
            desc[grp] = {"events_with_book": len(es), "events_in_book_period": sum(1 for e in W if e["day"] >= BOOKS_FIRST and (grp == "all" or e["cls"] == grp)),
                         "n_over_v20": q5(rv), "events_larger_than_v20": sum(1 for x in rv if x > 1),
                         "n_over_k_lin": q5(rk), "events_above_k_lin": sum(1 for x in rk if x > 1),
                         "notional_above_k_lin_usd": sum(e["n_usd"] for e, x in zip(es, rk) if x > 1),
                         "notional_usd": sum(e["n_usd"] for e in es)}
        R["size_against_book"] = desc

        t2_rows, t3_rows = [], []
        for e in closed:
            day = dt.datetime.fromtimestamp(e.start, dt.timezone.utc).strftime("%Y-%m-%d")
            b = books.get(e.first_event)
            row = {"dex": e.dex, "coin": e.coin, "start_utc": dt.datetime.fromtimestamp(e.start, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                   "duration_s": round(e.end - e.start, 3),
                   "takeover_span_s": round((e.last_takeover or e.start) - e.start, 3), "takeovers": e.takeovers, "direction": e.direction,
                   "n_usd": round(e.n_usd, 2), "s": e.s, "result_usd": round(e.result, 4), "loss_rate": e.loss_rate,
                   "v20_usd": "", "d_max": "", "k_lin_usd": "", "n_over_k_lin": "", "walk_slippage": "", "realised_slippage": ""}
            if b:
                snap, mid, px, sz = b
                v20, d_max, d_hat = M.depth(px, sz, mid)
                ratio = M.ratio_to_cap(e.n_usd, e.s, d_hat)
                row.update(v20_usd=round(v20, 2), d_max=d_max, k_lin_usd=round(M.k_lin(e.s, d_hat), 2),
                           n_over_k_lin=ratio if math.isfinite(ratio) else "inf")
                t2_rows.append((day, ratio > 1.0, e.result < 0, ratio, e.loss_rate, e.n_usd, VT(e.dex), e.result))
                if e.takeovers == 1 and e.close_vwap is not None and e.n_usd <= v20:
                    q = e.n_usd / by_id[e.first_event]["p_m"] if e.first_event in by_id else None
                    walk = M.walk_slippage(q, px, sz, mid) if q else None
                    if walk is not None and walk > 0:
                        real = e.direction * (mid - e.close_vwap) / mid
                        row.update(walk_slippage=walk, realised_slippage=real)
                        t3_rows.append((real / walk, real, walk, e.end - e.start, e.n_usd,
                                        e.close_within.get("1m", 0.0) / e.close_qty, e.close_within.get("1h", 0.0) / e.close_qty,
                                        e.close_within.get("24h", 0.0) / e.close_qty, VT(e.dex)))
            e.row = row

        def t2(rows):
            sd = M.share_difference([(r[0], r[1], r[2]) for r in rows])
            out = dict(sd, episodes_with_book=len(rows),
                       spearman_ratio_vs_loss_rate=M.spearman([min(r[3], big) for r in rows], [r[4] for r in rows]),
                       n_over_k_lin=q5([min(r[3], big) for r in rows]),
                       notional_above_usd=sum(r[5] for r in rows if r[1]),
                       notional_at_or_below_usd=sum(r[5] for r in rows if not r[1]),
                       result_above_usd=sum(r[7] for r in rows if r[1]),
                       result_at_or_below_usd=sum(r[7] for r in rows if not r[1]),
                       losses_above_usd=sum(r[7] for r in rows if r[1] and r[7] < 0),
                       losses_at_or_below_usd=sum(r[7] for r in rows if not r[1] and r[7] < 0),
                       largest_loss_at_or_below_usd=min((r[7] for r in rows if not r[1]), default=None),
                       median_loss_rate_above=M.quantiles([r[4] for r in rows if r[1]])[2],
                       median_loss_rate_at_or_below=M.quantiles([r[4] for r in rows if not r[1]])[2])
            out["passed"] = bool(sd["difference"] is not None and sd["difference"] >= 0.10 and sd["ci95"] and sd["ci95"][0] > 0)
            return out
        t2_res = dict(t2(t2_rows), prediction="difference >= 0.10 and ci95 lower bound > 0",
                       validator_operated=t2([r for r in t2_rows if r[6] == "validator_operated"]),
                       builder_deployed=t2([r for r in t2_rows if r[6] == "builder_deployed"]))

        def t3(rows):
            ratios = [x[0] for x in rows]
            w = sum(x[4] for x in rows)
            out = {"episodes": len(rows), "realised_over_static": q5(ratios),
                   "share_below_1": share(sum(1 for x in ratios if x < 1), len(ratios)),
                   "share_negative_realised": share(sum(1 for x in rows if x[1] < 0), len(rows)),
                   "realised_slippage": q5([x[1] for x in rows]), "static_slippage": q5([x[2] for x in rows]),
                   "duration_seconds": q5([x[3] for x in rows]),
                   "closed_within_1m_share_of_size": share(sum(x[5] * x[4] for x in rows), w),
                   "closed_within_1h_share_of_size": share(sum(x[6] * x[4] for x in rows), w),
                   "closed_within_24h_share_of_size": share(sum(x[7] * x[4] for x in rows), w)}
            med = out["realised_over_static"]["p50"]
            out["passed"] = bool(med is not None and med < 1)
            return out
        t3_res = dict(t3(t3_rows), prediction="median realised_over_static < 1",
                       validator_operated=t3([r for r in t3_rows if r[8] == "validator_operated"]),
                       builder_deployed=t3([r for r in t3_rows if r[8] == "builder_deployed"]))
        return vault_res, t2_res, t3_res, closed

    R["vault"], R["T2"], R["T3"], closed = evaluate(episodes, tallies)
    R["vault"]["validator_operated"]["fills_that_open_without_a_takeover"] = c.execute(f"""
        SELECT count(*) FROM read_parquet({srcs[0]})
        WHERE abs(start_position + CASE WHEN side = 'buy' THEN size ELSE -size END) > abs(start_position) + 1e-9
          AND coalesce(liquidation_method, '') <> 'backstop'""").fetchone()[0]
    R["oi_snapshots"] = c.execute(f"SELECT count(DISTINCT snap) FROM '{P('oi.parquet')}'").fetchone()[0]
    v1, t2_1, t3_1, _ = evaluate(episodes_first, tallies_first)
    keep = ("episodes", "closed_episodes", "markets_with_position_at_start", "openings_without_takeover", "fills_outside_episodes",
            "result_outside_episodes_usd")
    R["first_run_rule"] = {
        "what": "episodes built with the rule as first coded (rv_model.build_episodes_first_run); see docs/REVIEW.md",
        "vault": {vt: dict({k: v1[vt][k] for k in keep}, closed=v1[vt]["closed"]) for vt in v1},
        "T2": t2_1, "T3": t3_1}
    with open(RES / "episodes.csv", "w", newline="", encoding="utf-8") as f:
        keys = ["dex", "coin", "start_utc", "duration_s", "takeover_span_s", "takeovers", "direction", "n_usd", "s", "result_usd", "loss_rate",
                "v20_usd", "d_max", "k_lin_usd", "n_over_k_lin", "walk_slippage", "realised_slippage"]
        w = csv.writer(f)
        w.writerow(keys)
        for e in sorted(closed, key=lambda x: x.start):
            w.writerow([e.row[k] for k in keys])

    # ----------------------------------- 10 October 2025 (description only)
    cv = OUT / "crash_vault.parquet"
    if cv.exists():
        g = f"'{cv.as_posix()}'"
        kind = """CASE WHEN liquidation_method = 'backstop' AND coalesce(is_liquidation, false) THEN 'own_position_deleveraged'
                       WHEN liquidation_method = 'backstop' AND direction <> 'Auto-Deleveraging' THEN 'takeover'
                       WHEN direction = 'Auto-Deleveraging' THEN 'deleveraged_as_counterparty'
                       ELSE 'closing_orders' END"""
        rows = c.execute(f"""SELECT {kind} AS k, count(*), sum(price * size), sum(realized_pnl), sum(fee), count(DISTINCT coin),
                                    strftime(min(timestamp), '%H:%M:%S'), strftime(max(timestamp), '%H:%M:%S')
                             FROM {g} GROUP BY 1""").fetchall()
        R["day_2025_10_10_vault"] = {
            "source": "crash_fills/fills_2025-10-10.parquet, fills of the listed child vaults that took backstop positions that day",
            "addresses": c.execute(f"SELECT count(DISTINCT address) FROM {g}").fetchone()[0],
            "realised_result_usd": c.execute(f"SELECT sum(realized_pnl) - sum(fee) FROM {g}").fetchone()[0],
            "by_kind": {k: {"fills": n, "usd": u, "realized_pnl_usd": pnl, "fees_usd": fee, "markets": m, "first_utc": a_, "last_utc": b_}
                        for k, n, u, pnl, fee, m, a_, b_ in rows},
            "own_position_deleveraged_within": c.execute(f"""SELECT strftime(quantile_cont(timestamp, 0.01), '%H:%M:%S'),
                strftime(quantile_cont(timestamp, 0.99), '%H:%M:%S') FROM {g}
                WHERE liquidation_method = 'backstop' AND coalesce(is_liquidation, false)""").fetchone()}

    # ------------------------------------------- classification, C1 to C3
    ep_of = {}
    for e in episodes:
        for eid in e.events:
            ep_of[eid] = e
    cand, steps = [], defaultdict(Counter)
    for e in W:
        c1 = M.c1_large(e["n_usd"], e["vol24_usd"])
        c2 = M.c2_kept_going(e["d"], e["p_m"], e["s_obs"], e["adverse_60m"])
        ep = ep_of.get(e["event_id"])
        c3 = bool(ep is not None and ep.closed and ep.clean and ep.result < 0)
        e["c"] = [c1, c2, c3]
        e["episode_known"] = ep is not None and ep.closed and ep.clean
        for st in (steps["all"], steps[e["cls"]]):
            st["events"] += 1
            st["C1"] += c1
            st["C1_C2"] += c1 and c2
            st["C1_C2_C3"] += c1 and c2 and c3
            st["C2"] += c2
            st["C3"] += c3
            st["in_closed_episode"] += e["episode_known"]
            st["cascade_5_accounts_within_5m"] += e["accounts_10m"] >= 5
        if c1 and c2 and c3:
            cand.append(e)
    R["classification_steps"] = {k: dict(v) for k, v in steps.items()}
    with open(RES / "candidates.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["event_id", "class", "dex", "coin", "time_utc", "direction", "n_usd", "s_obs", "n_over_volume_24h",
                    "n_over_open_interest", "episode_result_usd", "episode_notional_usd", "accounts_liquidated_within_5m", "n_over_k_lin"])
        for e in cand:
            ep = ep_of[e["event_id"]]
            b = books.get(e["event_id"])
            ratio = ""
            if b:
                _, mid, px, sz = b
                ratio = M.ratio_to_cap(e["n_usd"], e["s_obs"], M.depth(px, sz, mid)[2])
            w.writerow([e["event_id"], e["cls"], e["dex"], e["coin"], dt.datetime.fromtimestamp(e["ts"], dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                        e["d"], round(e["n_usd"], 2), e["s_obs"], e["n_usd"] / e["vol24_usd"],
                        (e["n_usd"] / e["oi_usd"]) if e["oi_usd"] else "", round(ep.result, 2), round(ep.n_usd, 2), e["accounts_10m"], ratio])
    R["cascade_criterion"] = {
        "events_in_window": len(W),
        "with_5_or_more_accounts_liquidated_within_5m": sum(1 for e in W if e["accounts_10m"] >= 5),
        "all_events_with_5_or_more": sum(1 for e in E if e["accounts_10m"] >= 5),
        "unclassifiable_before_window": len(E) - len(W)}
    json.dump([{"event_id": e["event_id"], "cls": e["cls"], "accounts_10m": e["accounts_10m"], "c": e["c"]} for e in W],
              open(OUT / "event_flags.json", "w"))
    json.dump(R, open(RES / "results.json", "w", encoding="utf-8"), indent=1, default=str)
    print(json.dumps({k: R[k] for k in ("T1", "T2", "T3", "classification_steps")}, indent=1, default=str)[:9000])


if __name__ == "__main__":
    main()
