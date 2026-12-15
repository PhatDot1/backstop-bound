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
        SELECT e.event_id, e.dex, e.coin, epoch(e.t) AS ts, strftime(e.t, '%Y-%m-%d') AS day, e.fills, e.q, e.d, e.isolated,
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
                "events_of_1m_usd_or_more": sum(1 for e in es if e["n_usd"] >= 1e6),
                "adl_within_1h_events": sum(1 for e in es if e["adl_fills_1h"] > 0),
                "adl_within_1h_share_of_notional": share(sum(e["n_usd"] for e in es if e["adl_fills_1h"] > 0), n)}
    oct10 = [e for e in E if e["day"] == "2025-10-10"]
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
    mk = defaultdict(lambda: [0, 0.0, 0.0])
    for e in E:
        m = mk[(e["dex"], e["coin"])]
        m[0] += 1
        m[1] += e["n_usd"]
        m[2] = max(m[2], e["n_usd"])
    with open(RES / "by_market.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["dex", "coin", "max_leverage_2026_12_14", "takeovers", "notional_usd", "largest_usd"])
        for (dex, coin), m in sorted(mk.items(), key=lambda kv: -kv[1][1]):
            w.writerow([dex, coin, lmax.get(coin, ""), m[0], round(m[1], 2), round(m[2], 2)])
    mo = defaultdict(lambda: [0, 0.0])
    for e in E:
        k = (e["day"][:7], "validator-operated" if e["dex"] == MAIN else "builder-deployed")
        mo[k][0] += 1
        mo[k][1] += e["n_usd"]
    with open(RES / "by_month.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["month", "venue_type", "takeovers", "notional_usd"])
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

    # ------------------------------------------- mark-outs against the entry
    def under(e, key):
        return e[key] is not None and e["d"] * (e[key] - e["p_e"]) < 0
    R["markouts"] = {}
    for key in ("px_1m", "px_1h", "px_24h"):
        es = [e for e in W if e[key] is not None]
        n = sum(e["n_usd"] for e in es)
        R["markouts"][key] = {
            "events": len(es), "below_entry_events": sum(1 for e in es if under(e, key)),
            "below_entry_share_of_events": share(sum(1 for e in es if under(e, key)), len(es)),
            "below_entry_share_of_notional": share(sum(e["n_usd"] for e in es if under(e, key)), n),
            "move_against_vault_from_mark": q5([-e["d"] * (e[key] - e["p_m"]) / e["p_m"] for e in es]),
            "mark_to_market_vs_entry_usd": sum(e["d"] * e["q"] * (e[key] - e["p_e"]) for e in es)}

    # ------------------------------------------------------------ vault set
    vs = c.execute(f"SELECT dex, address, fills, usd FROM '{P('vault_set.parquet')}'").fetchall()
    main_usd = sum(u for d, _, _, u in vs if d == MAIN)
    R["vault_set"] = {
        "addresses_by_venue": dict(Counter(d for d, _, _, _ in vs)),
        "validator_operated_addresses": sorted(x for d, x, _, _ in vs if d == MAIN and x.lower() in listed_vaults),
        "validator_operated_unlisted_addresses": sum(1 for d, x, _, _ in vs if d == MAIN and x.lower() not in listed_vaults),
        "share_of_validator_operated_backstop_notional_taken_by_listed_child_vaults":
            share(sum(u for d, x, _, u in vs if d == MAIN and x.lower() in listed_vaults), main_usd),
        "how": "the other side (crossed = true, is_liquidation = false) of fills with liquidation_method = 'backstop'"}

    # -------------------------------------------------------------- episodes
    c.execute(f"""CREATE TEMP TABLE tid AS
        SELECT b.dex, b.trade_id, any_value(e.event_id) AS event_id
        FROM read_parquet('{P('backstop')}/*/*.parquet') b
        JOIN '{P('events.parquet')}' e ON e.dex = b.dex AND e.coin = b.coin AND e.address = b.address AND e.tx_hash = b.tx_hash
        WHERE b.is_liquidation GROUP BY 1, 2""")
    cur = c.execute(f"""
        SELECT f.dex, f.coin, epoch(f.timestamp) AS ts, f.address, f.side, f.size, f.price, f.start_position,
               coalesce(f.realized_pnl, 0) AS realized_pnl, coalesce(f.fee, 0) AS fee, f.direction, f.crossed,
               (f.liquidation_method = 'backstop' AND NOT coalesce(f.is_liquidation, false)) AS takeover,
               f.liquidation_mark_px AS mark, t.event_id
        FROM read_parquet('{P('vault_fills')}/*/*.parquet') f
        LEFT JOIN tid t ON t.dex = f.dex AND t.trade_id = f.trade_id
               AND f.liquidation_method = 'backstop' AND NOT coalesce(f.is_liquidation, false)
        ORDER BY f.dex, f.coin, f.timestamp, f.trade_id
    """)
    names = [d[0] for d in cur.description]
    episodes, tallies, labels_all = [], Counter(), Counter()
    vault_rows, vault_pnl, takeover_rows = 0, 0.0, 0
    buf, key = [], None

    def flush():
        if not buf:
            return
        eps, tally = M.build_episodes(buf, key[0], key[1])
        episodes.extend(eps)
        for k, v in tally.items():
            tallies[k] += (1 if v is True else (0 if v is False else v))
    while True:
        rows = cur.fetchmany(50_000)
        if not rows:
            break
        for r in rows:
            d = dict(zip(names, r))
            vault_rows += 1
            vault_pnl += d["realized_pnl"] - d["fee"]
            takeover_rows += 1 if d["takeover"] else 0
            labels_all[d["direction"] + (" (taker)" if d["crossed"] else " (maker)")] += d["size"] * d["price"]
            if (d["dex"], d["coin"]) != key:
                flush()
                buf, key = [], (d["dex"], d["coin"])
            buf.append(d)
    flush()
    closed = [e for e in episodes if e.closed and e.n_usd > 0]
    open_end = [e for e in episodes if not e.closed]
    tot_lab = sum(labels_all.values())
    close_lab = Counter()
    for e in closed:
        for k, v in e.close_by_label.items():
            close_lab[k] += v
    dur = [e.end - e.start for e in closed]
    n_closed = sum(e.n_usd for e in closed)
    lost = [e for e in closed if e.result < 0]
    R["vault"] = {
        "fills": vault_rows, "takeover_fills": takeover_rows,
        "result_all_fills_usd": vault_pnl,
        "turnover_by_label_share": {k: v / tot_lab for k, v in labels_all.most_common(12)},
        "episodes": len(episodes), "closed_episodes": len(closed), "open_when_data_end": len(open_end),
        "markets_with_position_at_start": tallies["open_at_start"],
        "openings_without_takeover": tallies["non_takeover_openings"],
        "fills_outside_episodes": tallies["rows_outside_episodes"],
        "result_outside_episodes_usd": tallies["pnl_outside_episodes"],
        "closed": {
            "takeovers": sum(e.takeovers for e in closed), "notional_usd": n_closed,
            "result_usd": sum(e.result for e in closed),
            "forfeited_margin_usd": sum(e.margin_usd for e in closed),
            "result_less_margin_usd": sum(e.result - e.margin_usd for e in closed),
            "episodes_with_loss": len(lost), "share_with_loss": share(len(lost), len(closed)),
            "sum_of_losses_usd": sum(e.result for e in lost),
            "largest_loss_usd": min((e.result for e in closed), default=None),
            "largest_gain_usd": max((e.result for e in closed), default=None),
            "result_over_notional": share(sum(e.result for e in closed), n_closed),
            "loss_rate": q5([e.loss_rate for e in closed]),
            "duration_seconds": q5(dur),
            "closed_within_1m_share": share(sum(1 for x in dur if x <= 60), len(dur)),
            "closed_within_1h_share": share(sum(1 for x in dur if x <= 3600), len(dur)),
            "closed_within_24h_share": share(sum(1 for x in dur if x <= 86400), len(dur)),
            "single_takeover_episodes": sum(1 for e in closed if e.takeovers == 1),
            "closing_notional_by_label_share": {k: v / sum(close_lab.values()) for k, v in close_lab.most_common(10)} if close_lab else {}}}

    # ------------------------------------------------------ books, T2 and T3
    books = {}
    for eid, snap, mid, px, sz in c.execute(f"SELECT event_id, epoch(snap_time), mid, px, sz FROM read_parquet('{P('books')}/*.parquet')").fetchall():
        if px and mid and mid > 0:
            books[eid] = (snap, mid, px, sz)
    t2_rows, t3_rows = [], []
    for e in closed:
        day = dt.datetime.fromtimestamp(e.start, dt.timezone.utc).strftime("%Y-%m-%d")
        b = books.get(e.first_event)
        row = {"dex": e.dex, "coin": e.coin, "start_utc": dt.datetime.fromtimestamp(e.start, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
               "duration_s": round(e.end - e.start, 3), "takeovers": e.takeovers, "direction": e.direction,
               "n_usd": round(e.n_usd, 2), "s": e.s, "result_usd": round(e.result, 4), "loss_rate": e.loss_rate,
               "v20_usd": "", "d_max": "", "k_lin_usd": "", "n_over_k_lin": "", "walk_slippage": "", "realised_slippage": ""}
        if b:
            snap, mid, px, sz = b
            v20, d_max, d_hat = M.depth(px, sz, mid)
            ratio = M.ratio_to_cap(e.n_usd, e.s, d_hat)
            row.update(v20_usd=round(v20, 2), d_max=d_max, k_lin_usd=round(M.k_lin(e.s, d_hat), 2),
                       n_over_k_lin=ratio if math.isfinite(ratio) else "inf")
            t2_rows.append((day, ratio > 1.0, e.result < 0, ratio, e.loss_rate, e.n_usd))
            if e.takeovers == 1 and e.close_vwap is not None:
                q = e.n_usd / by_id[e.first_event]["p_m"] if e.first_event in by_id else None
                walk = M.walk_slippage(q, px, sz, mid) if q else None
                if walk is not None and walk > 0:
                    real = e.direction * (mid - e.close_vwap) / mid
                    row.update(walk_slippage=walk, realised_slippage=real)
                    t3_rows.append((real / walk, real, walk, e.end - e.start, e.n_usd,
                                    e.close_within.get("1m", 0.0) / e.close_qty, e.close_within.get("1h", 0.0) / e.close_qty,
                                    e.close_within.get("24h", 0.0) / e.close_qty))
        row["_e"] = e
        e.row = row
    sd = M.share_difference([(d, ab, l) for d, ab, l, _, _, _ in t2_rows])
    fin = [(r, lr) for _, _, _, r, lr, _ in t2_rows]
    big = 1e18
    R["T2"] = dict(sd, episodes_with_book=len(t2_rows),
                   spearman_ratio_vs_loss_rate=M.spearman([min(r, big) for r, _ in fin], [lr for _, lr in fin]),
                   n_over_k_lin=q5([min(r, big) for r, _ in fin]),
                   notional_above_usd=sum(n for _, ab, _, _, _, n in t2_rows if ab),
                   notional_at_or_below_usd=sum(n for _, ab, _, _, _, n in t2_rows if not ab),
                   prediction="difference >= 0.10 and ci95 lower bound > 0")
    R["T2"]["passed"] = bool(sd["difference"] is not None and sd["difference"] >= 0.10 and sd["ci95"] and sd["ci95"][0] > 0)
    ratios = [x[0] for x in t3_rows]
    R["T3"] = {"episodes": len(t3_rows), "realised_over_static": q5(ratios),
               "share_below_1": share(sum(1 for x in ratios if x < 1), len(ratios)),
               "share_negative_realised": share(sum(1 for x in t3_rows if x[1] < 0), len(t3_rows)),
               "realised_slippage": q5([x[1] for x in t3_rows]), "static_slippage": q5([x[2] for x in t3_rows]),
               "closed_within_1m_share_of_size": share(sum(x[5] * x[4] for x in t3_rows), sum(x[4] for x in t3_rows)),
               "closed_within_1h_share_of_size": share(sum(x[6] * x[4] for x in t3_rows), sum(x[4] for x in t3_rows)),
               "closed_within_24h_share_of_size": share(sum(x[7] * x[4] for x in t3_rows), sum(x[4] for x in t3_rows)),
               "prediction": "median realised_over_static < 1"}
    med = R["T3"]["realised_over_static"]["p50"]
    R["T3"]["passed"] = bool(med is not None and med < 1)
    with open(RES / "episodes.csv", "w", newline="", encoding="utf-8") as f:
        keys = ["dex", "coin", "start_utc", "duration_s", "takeovers", "direction", "n_usd", "s", "result_usd", "loss_rate",
                "v20_usd", "d_max", "k_lin_usd", "n_over_k_lin", "walk_slippage", "realised_slippage"]
        w = csv.writer(f)
        w.writerow(keys)
        for e in sorted(closed, key=lambda x: x.start):
            w.writerow([e.row[k] for k in keys])

    # ------------------------------------------- classification, C1 to C3
    ep_of = {}
    for e in episodes:
        for eid in e.events:
            ep_of[eid] = e
    cand, steps = [], Counter()
    for e in W:
        steps["events"] += 1
        c1 = M.c1_large(e["n_usd"], e["vol24_usd"])
        c2 = M.c2_kept_going(e["d"], e["p_m"], e["s_obs"], e["adverse_60m"])
        ep = ep_of.get(e["event_id"])
        c3 = bool(ep is not None and ep.closed and ep.result < 0)
        e["c"] = [c1, c2, c3]
        e["episode_known"] = ep is not None and ep.closed
        steps["C1"] += c1
        steps["C1_C2"] += c1 and c2
        steps["C1_C2_C3"] += c1 and c2 and c3
        steps["C2"] += c2
        steps["C3"] += c3
        steps["no_closed_episode"] += not e["episode_known"]
        if c1 and c2 and c3:
            cand.append(e)
    R["classification_steps"] = dict(steps)
    with open(RES / "candidates.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["event_id", "dex", "coin", "time_utc", "direction", "n_usd", "s_obs", "n_over_volume_24h",
                    "n_over_open_interest", "episode_result_usd", "accounts_liquidated_within_5m", "n_over_k_lin"])
        for e in cand:
            ep = ep_of[e["event_id"]]
            b = books.get(e["event_id"])
            ratio = ""
            if b:
                _, mid, px, sz = b
                ratio = M.ratio_to_cap(e["n_usd"], e["s_obs"], M.depth(px, sz, mid)[2])
            w.writerow([e["event_id"], e["dex"], e["coin"], dt.datetime.fromtimestamp(e["ts"], dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                        e["d"], round(e["n_usd"], 2), e["s_obs"], e["n_usd"] / e["vol24_usd"],
                        (e["n_usd"] / e["oi_usd"]) if e["oi_usd"] else "", round(ep.result, 2), e["accounts_10m"], ratio])
    # cascade share among everything that is not a candidate (final classes need C4 and C5: rv_candidates.py)
    R["cascade_criterion"] = {
        "events_in_window": len(W),
        "with_5_or_more_accounts_liquidated_within_5m": sum(1 for e in W if e["accounts_10m"] >= 5),
        "all_events_with_5_or_more": sum(1 for e in E if e["accounts_10m"] >= 5),
        "unclassifiable_before_window": len(E) - len(W)}
    json.dump([{"event_id": e["event_id"], "accounts_10m": e["accounts_10m"], "c": e["c"]} for e in W],
              open(OUT / "event_flags.json", "w"))
    json.dump(R, open(RES / "results.json", "w", encoding="utf-8"), indent=1, default=str)
    print(json.dumps({k: R[k] for k in ("T1", "T2", "T3", "classification_steps")}, indent=1, default=str)[:6000])
    _ = BOOKS_FIRST


if __name__ == "__main__":
    main()
