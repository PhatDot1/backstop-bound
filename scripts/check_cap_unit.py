#!/usr/bin/env python3
"""Is a builder-deployed exchange's open-interest cap compared with both sides
of the market or with one?

The published per-market cap (``perpDexLimits.coinToOiCap``) is a notional. The
``openInterest`` field counts both sides of every contract. If the cap limits
the two-sided figure, orders that open more are refused when field x price
reaches the cap; if it limits one side, when field x price reaches twice the
cap. The two readings differ by a factor of two, so one market driven to its
cap decides between them.

``data/processed/cap_unit_testnet.json`` is the reduced log of such a run on
the venue's TESTNET (one market, one day): two test accounts traded with each
other in small steps until an order was refused. This script recomputes the
result from that log; it makes no network request.

  python scripts/check_cap_unit.py            # recompute from the stored log
  python scripts/check_cap_unit.py --reduce RAW.json --out data/processed/cap_unit_testnet.json

``--reduce`` turns the raw step log written by ``scripts/cap_unit_experiment.py``
into the stored form: one record per order, without account addresses, order
ids, balances or margin details.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STORED = ROOT / "data" / "processed" / "cap_unit_testnet.json"
TOL = 1e-9


# ------------------------------------------------------------------ reduction

def _iso(ms: int) -> str:
    return dt.datetime.fromtimestamp(ms / 1000, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _status(resp) -> tuple[str, str | None]:
    """('filled' | 'resting' | 'refused' | 'not sent', refusal text)."""
    if not isinstance(resp, dict):
        return "not sent", None
    try:
        st = resp["response"]["data"]["statuses"][0]
    except (KeyError, IndexError, TypeError):
        return "refused", json.dumps(resp)[:200]
    if isinstance(st, dict) and "error" in st:
        return "refused", st["error"]
    if isinstance(st, dict) and "filled" in st:
        return "filled", None
    return "resting", None


def _mkt(m: dict, coin: str) -> dict:
    c = m["ctx"]
    return {"field": float(c["openInterest"]), "mark": float(c["markPx"]), "oracle": float(c["oraclePx"]),
            "listed": coin in (m.get("perpsAtOpenInterestCap") or [])}


def _pos(acct: dict) -> float:
    return sum(float(p["szi"]) for p in acct.get("position", []))


def reduce_log(raw: list, coin: str) -> dict:
    """Reduce the raw step log to what the argument needs."""
    orders, marks, limits = [], [], None
    for i, e in enumerate(raw):
        if e.get("coin", coin) != coin and e.get("cmd") != "snap":
            continue
        if e["cmd"] == "snap" and e["market"]["coin"] == coin and limits is None:
            m = e["market"]
            limits = {"coinToOiCap": float(m["coinToOiCap"]), "totalOiCap": float(m["totalOiCap"]),
                      "oiSzCapPerPerp": float(m["oiSzCapPerPerp"]),
                      "sum_field_x_mark_over_exchange": m["dexSumOiTimesMark"],
                      "szDecimals": m["ctx"]["universe"]["szDecimals"]}
        if e["cmd"] == "cross" and e.get("stage") == "done":
            b, a = e["before"], e["after"]
            pre = e.get("marketJustBeforeTaker")
            res, text = _status(e["buyResponse"])
            orders.append({
                "step": i, "time_utc": _iso(e["time"]), "kind": "taker", "who": e["buyer"], "side": "buy",
                "tif": "Ioc", "reduce_only": False, "size": e["sz"], "price": e["px"],
                "resting_sell_of_other_account": _status(e["sellResponse"])[0],
                "before": _mkt(b["market"], coin),
                "mark_just_before": float(pre["ctx"]["markPx"]) if pre else None,
                "position_a_before": _pos(b["A"]), "position_b_before": _pos(b["B"]),
                "result": res, "text": text,
                "after": _mkt(a["market"], coin),
                "position_a_after": _pos(a["A"]), "position_b_after": _pos(a["B"])})
        elif e["cmd"] == "probe":
            res, text = _status(e["response"])
            orders.append({
                "step": i, "time_utc": _iso(e["time"]), "kind": "resting", "who": e["who"], "side": e["side"],
                "tif": e["tif"], "reduce_only": False, "size": e["sz"], "price": e["px"],
                "before": _mkt(e["before"]["market"], coin),
                "position_a_before": _pos(e["before"]["A"]), "position_b_before": _pos(e["before"]["B"]),
                "result": res, "text": text, "after": _mkt(e["after"]["market"], coin)})
        elif e["cmd"] == "quote_watch":
            for who, side, px, resp in (("A", "sell", e["ask"], e["askResponse"]), ("B", "buy", e["bid"], e["bidResponse"])):
                res, text = _status(resp)
                if res == "not sent":
                    continue
                orders.append({"step": i, "time_utc": _iso(e["series"][0]["t"]) if e["series"] else _iso(e["time"]),
                               "kind": "resting", "who": who, "side": side, "tif": "Alo", "reduce_only": True,
                               "size": e["sz"], "price": px, "result": res, "text": text})
            for s in e["series"]:
                marks.append({"step": i, "time_utc": _iso(s["t"]), "field": float(s["openInterest"]),
                              "mark": float(s["markPx"]), "oracle": float(s["oraclePx"]),
                              "listed": coin in s["atCap"], "resting_bid": e["bid"],
                              "resting_ask": e["ask"] if _status(e["askResponse"])[0] == "resting" else None})
    return {
        "what": "Reduced log of one run on the venue's testnet: two test accounts trade with each other "
                "in one builder-deployed market until an order that would open more is refused.",
        "network": "testnet", "info_endpoint": "https://api.hyperliquid-testnet.xyz/info",
        "market": coin, "limits": limits,
        "started_utc": _iso(raw[0]["time"]), "ended_utc": _iso(raw[-1]["time"]),
        "notes": ["field = the openInterest value of metaAndAssetCtxs, in contracts, both sides counted",
                  "A and B are the two test accounts; positions are signed sizes in contracts",
                  "taker: the other account first rests a sell at the same price and size, then 'who' buys "
                  "it with an immediate-or-cancel order; the result is that of the buy",
                  "mark_just_before: the mark read with the sell resting, a few seconds before the buy "
                  "(recorded from step 38 on)",
                  "listed: the market is in perpsAtOpenInterestCap for its exchange",
                  "account addresses, order ids, balances and margin details are left out"],
        "orders": orders, "mark_series": marks}


# ------------------------------------------------------------------- analysis

def post_field(o: dict) -> float:
    """The field an order would produce if it executed in full: both parties'
    positions change by the size, each side of the market by the change of one."""
    a, b, q = o["position_a_before"], o["position_b_before"], o["size"]
    sign = 1.0 if o["who"] == "A" else -1.0          # 'who' buys, the other sells
    others = o["before"]["field"] - abs(a) - abs(b)
    return others + abs(a + sign * q) + abs(b - sign * q)


def analyse(log: dict) -> dict:
    cap = log["limits"]["coinToOiCap"]
    takers = [o for o in log["orders"] if o["kind"] == "taker"]
    opening = [o for o in takers if post_field(o) > o["before"]["field"] + TOL]
    for o in takers:                                   # bookkeeping of the log itself
        if o["result"] == "filled":
            assert abs(o["after"]["field"] - post_field(o)) < 1e-6, o["step"]
        else:
            assert abs(o["after"]["field"] - o["before"]["field"]) < 1e-6, o["step"]

    def prices(o):
        p = {"oracle": o["before"]["oracle"], "order": o["price"],
             "larger of oracle and order": max(o["before"]["oracle"], o["price"])}
        if o.get("mark_just_before") is not None:
            p["mark"] = o["mark_just_before"]
        return p

    acc = [o for o in opening if o["result"] == "filled"]
    ref = [o for o in opening if o["result"] == "refused"]
    # every candidate price: where, as a fraction of the cap, did refusals and acceptances fall
    any_acc = max(post_field(o) * p / cap for o in acc for p in prices(o).values())
    any_ref = [post_field(o) * p / cap for o in ref for p in prices(o).values()]
    fits = {}
    for name in ("oracle", "order", "larger of oracle and order", "mark"):
        rows = [o for o in opening if name in prices(o)]
        hi = max(post_field(o) * prices(o)[name] for o in rows if o["result"] == "filled")
        lo = min(post_field(o) * prices(o)[name] for o in rows if o["result"] == "refused")
        wrong = sum(1 for o in rows if (post_field(o) * prices(o)[name] > cap) != (o["result"] == "refused"))
        fits[name] = {"orders": len(rows), "largest_accepted": hi, "smallest_refused": lo,
                      "separates": hi < lo, "misclassified_by_field_x_price_above_cap": wrong}
    best = fits["larger of oracle and order"]
    # a trade between two accounts that both open moves the field by twice its size
    two = [(o["after"]["field"] - o["before"]["field"]) / o["size"] for o in takers if o["result"] == "filled"]
    # the 'at cap' list
    obs = [(o["before"]["field"] * o["before"]["oracle"] / cap, o["before"]["listed"]) for o in log["orders"] if "before" in o]
    obs += [(o["after"]["field"] * o["after"]["oracle"] / cap, o["after"]["listed"]) for o in log["orders"] if "after" in o]
    obs += [(m["field"] * m["oracle"] / cap, m["listed"]) for m in log["mark_series"]]
    not_listed, listed = [x for x, l in obs if not l], [x for x, l in obs if l]
    same_start = {}
    for o in opening:
        same_start.setdefault((o["before"]["field"], o["price"]), []).append((o["size"], o["result"]))
    return {
        "cap": cap, "orders_sent": len(log["orders"]) + sum(1 for o in takers if o["resting_sell_of_other_account"] != "not sent"),
        "taker_orders": len(takers), "opening_taker_orders": len(opening),
        "accepted": len(acc), "refused": len(ref),
        "refusal_texts": sorted({o["text"] for o in ref}),
        "largest_accepted_over_cap": best["largest_accepted"] / cap,
        "smallest_refused_over_cap": best["smallest_refused"] / cap,
        "largest_accepted": best["largest_accepted"], "smallest_refused": best["smallest_refused"],
        "any_price_largest_accepted_over_cap": any_acc,
        "any_price_refused_over_cap": [min(any_ref), max(any_ref)],
        "one_side_at_refusal_over_cap": [min(any_ref) / 2, max(any_ref) / 2],
        "price_fits": fits,
        "field_change_per_unit_traded": sorted(set(round(abs(x), 6) for x in two)),
        "after_the_order": any({r for _, r in v} == {"filled", "refused"} for v in same_start.values()),
        # from one and the same level and price: the largest size filled and the smallest refused
        "same_level_filled_and_refused": next(
            ([max(q for q, r in v if r == "filled"), min(q for q, r in v if r == "refused")]
             for v in same_start.values() if {r for _, r in v} == {"filled", "refused"}), None),
        "list_not_listed_max_over_cap": max(not_listed), "list_listed_min_over_cap": min(listed),
        "list_consistent_with_threshold": max(not_listed) < min(listed),
        "accepted_while_listed": sum(1 for o in acc if o["before"]["listed"]),
        "resting_refusals": sorted({o["text"] for o in log["orders"] if o["kind"] == "resting" and o["result"] == "refused"}),
        "reading": "both sides" if best["separates"] and 0.9 < best["smallest_refused"] / cap < 1.1 and any_acc < 1.1 else "not settled",
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--reduce", metavar="RAW", help="raw step log to reduce")
    ap.add_argument("--coin", default="tenx:SMH")
    ap.add_argument("--out", default=str(STORED))
    a = ap.parse_args()
    if a.reduce:
        log = reduce_log(json.loads(Path(a.reduce).read_text(encoding="utf-8")), a.coin)
        Path(a.out).write_text(json.dumps(log, indent=1) + "\n", encoding="utf-8", newline="\n")
        print("wrote", Path(a.out).name, len(log["orders"]), "orders")
    else:
        log = json.loads(Path(a.out).read_text(encoding="utf-8"))
    print(json.dumps(analyse(log), indent=1))


if __name__ == "__main__":
    main()
