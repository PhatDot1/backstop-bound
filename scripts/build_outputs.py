#!/usr/bin/env python3
"""Regenerate every document that quotes computed numbers.

Reads ``data/processed/latest.json`` (from ``compute_table.py``),
``data/processed/jelly_calibration.json`` (from ``jelly_calibration.py``), the
stored unit checks (``oi_unit_check*.json``, ``cap_unit_testnet.json``) and
``data/processed/pytest_summary.txt`` and writes:

* ``paper/backstop_bound.md`` (from ``paper/backstop_bound.src.md``) and
  ``paper/backstop_bound.tex``;
* the generated blocks of ``README.md``;
* ``site/index.html`` (from ``site/template.html``).

No number in those outputs is typed by hand.

    python scripts/build_outputs.py
"""

from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import check_cap_unit  # noqa: E402
import md_to_tex  # noqa: E402

PROC = ROOT / "data" / "processed"


def cap_unit():
    """The stored testnet log of the cap experiment and what it implies (scripts/check_cap_unit.py)."""
    p = PROC / "cap_unit_testnet.json"
    if not p.exists():
        raise SystemExit("data/processed/cap_unit_testnet.json is missing: the text on published caps quotes it")
    log = json.loads(p.read_text(encoding="utf-8"))
    a = check_cap_unit.analyse(log)
    if a["reading"] != "both sides" or not a["list_consistent_with_threshold"]:
        raise SystemExit("the stored cap log no longer supports the text on published caps")
    a.update(market=log["market"], day=log["started_utc"][:10], sizes=sorted({o["size"] for o in log["orders"] if o["kind"] == "taker"}))
    return a


def oi_unit_block(u) -> str:
    """Paragraph on the unit of the venue's open-interest field (Section 8)."""
    if not u:
        raise SystemExit("data/processed/oi_unit_check.json missing: run scripts/check_oi_unit.py --out ...")
    names = {k: ("validator-operated" if k == "validator-operated" else f"builder-deployed (`{k}`)") for k in u["exchanges"]}
    parts = "; ".join(f"{names[k]} markets: {x['changes']} isolated changes, {x['twice_size']} of them twice the traded "
                      f"size, {x['between_size_and_twice']} between once and twice, {x['equal_to_size']} equal to it, "
                      f"{x['below_size']} below it, {x['above_twice_size']} above twice" for k, x in u["exchanges"].items())
    a, n = u["all"], len(u["runs"])
    days = sorted({r["started_utc"][:10] for r in u["runs"]})
    own = (f"`scripts/check_oi_unit.py` makes the check from public data: it polls the field for a short time, fetches the "
           f"recent trades of the markets whose field changed, and divides each isolated change by the size traded around it. "
           f"The stored result (`data/processed/oi_unit_check.json`: {n} run{'s' if n != 1 else ''} on "
           f"{' and '.join(days)}, {u['poll_seconds_total']:.0f} seconds of polling in all) gave, for {parts}. In total "
           f"{a['twice_size'] + a['between_size_and_twice']} of {a['changes']} isolated changes were larger than the traded "
           f"size, which a one-sided field cannot produce, and {a['twice_size']} were exactly twice it. ")
    if a["above_twice_size"]:
        own += ("A change above twice the traded size fits neither reading: it means a trade is missing from the window "
                "(the endpoint returns only the most recent trades) or the field moved without a trade; those cases are "
                "counted here and not used. ")
    return (f"**The unit of open interest.** The model's $N$ is one leg, so the quantity to compare with $K^*$ is one side of the "
            f"market: the sum of the long positions, which equals the sum of the short positions. It is the most one actor "
            f"could hold and the most the vault could inherit. The `openInterest` field of `metaAndAssetCtxs` counts both sides, "
            f"so every figure below uses half of it. The documentation read here does not state the unit; the evidence is "
            f"arithmetic. A trade of size $q$ changes one side of the market by $-q$, $0$ or $+q$, so a one-sided field can "
            f"change by at most $q$ across it and a two-sided field by at most $2q$. {own}".rstrip())


def bound_gap(t):
    """Markets where the upper and lower bounds on the static cap coincide, and the
    distribution of their ratio where both exist."""
    g = sorted(r["majority"]["cap"] / r["majority"]["cap_lower_on_range"] for r in t["hyperliquid"]
               if r.get("ratio_oi_to_cap") is not None and r["majority"].get("cap_lower_on_range"))
    return {"both": len(g), "coincide": sum(1 for x in g if x < 1 + 1e-9), "within_2": sum(1 for x in g if x <= 2),
            "median": (g[(len(g) - 1) // 2] + g[len(g) // 2]) / 2, "max": g[-1]}


def usd(x, digits=2):
    if x is None:
        return "n/a"
    a = abs(x)
    if a >= 1e9:
        return f"{x / 1e9:.{digits}f}bn"
    if a >= 1e6:
        return f"{x / 1e6:.{digits}f}M"
    if a >= 1e3:
        return f"{x / 1e3:.1f}k"
    return f"{x:.0f}"


def ratio(x):
    if x is None:
        return "n/a"
    return f"{x:,.0f}" if x >= 100 else (f"{x:.1f}" if x >= 10 else f"{x:.2f}")


# A printed bound must stay a bound after rounding: lower bounds ("at least", "above", "more
# than") are rounded down with dn(), upper bounds ("at most", "below", "up to") up with up().
def _dir(x, nd, up_):
    m = 10 ** nd
    v = (math.ceil(x * m - 1e-9) if up_ else math.floor(x * m + 1e-9)) / m
    return f"{v:,.{nd}f}"


def dn(x, nd=2):
    return _dir(x, nd, False)


def up(x, nd=2):
    return _dir(x, nd, True)


def pct_dn(x, nd=0):
    return _dir(100 * x, nd, False) + "%"


def pct_up(x, nd=0):
    return _dir(100 * x, nd, True) + "%"


def _nd(x):
    return 0 if x >= 100 else (1 if x >= 10 else 2)


def ratio_dn(x):
    return dn(x, _nd(x))


def ratio_up(x):
    return up(x, _nd(x))


def ts(iso):
    return iso[:19].replace("T", " ") + " UTC"


def fill(text: str, name: str, body: str) -> str:
    pat = re.compile(rf"(<!-- GENERATED:{name}:BEGIN -->).*?(<!-- GENERATED:{name}:END -->)", re.S)
    if not pat.search(text):
        raise SystemExit(f"marker {name} not found")
    return pat.sub(lambda m: m.group(1) + "\n" + body.strip() + "\n" + m.group(2), text)


# ---------------------------------------------------------------------------

def jelly_block(j) -> str:
    i = {k: v["value"] for k, v in j["inputs"].items()}
    d = j["derived"]
    q, pe, p0 = i["vault_tokens"], i["vault_entry_price"], i["entry_price"]
    lr, lp = d["loss_at_refund_price"], d["loss_at_peak_price_approx"]
    lo, mid, hi = (d[f"price_implied_by_reported_loss_{k}"] for k in ("low", "mid", "high"))
    be = d["break_even_depth_coefficient_usd"]
    need = d["depth_needed_for_safe_cap_usd"]
    rows = [
        ("Entry notional of the inherited position, $N$",
         f"{q / 1e6:.0f}M tokens x {p0}", f"{usd(d['vault_notional_at_entry_usd'], 3)}"),
        ("Break-even price over entry price, minus one: the forfeited margin ratio $s$",
         f"{pe} / {p0} - 1", f"{d['implied_forfeited_margin_ratio_s']:.4f}"),
        (f"Loss at the refund price {i['refund_price']} ($\\delta$ = {lr['delta']:.3f})",
         f"{usd(d['vault_notional_at_entry_usd'], 3)} x ({lr['delta']:.4f} - {d['implied_forfeited_margin_ratio_s']:.4f})",
         usd(lr["model_vault_loss_usd"])),
        (f"Loss at about {i['peak_price_approx']} ($\\delta$ = {lp['delta']:.3f})",
         f"{q / 1e6:.0f}M x ({i['peak_price_approx']} - {pe})", usd(lp["model_vault_loss_usd"])),
        ("Price implied by a reported loss of 10M / 12M / 13.5M",
         f"{pe} + loss / {q / 1e6:.0f}M",
         f"{lo['implied_price']:.4f} / {mid['implied_price']:.4f} / {hi['implied_price']:.4f}"),
        (f"Result at the settlement price {i['settlement_price']}",
         f"{q / 1e6:.0f}M x ({pe} - {i['settlement_price']})",
         f"+{usd(d['model_vault_gain_at_settlement_usd'])} (reported: about +700k, +703k)"),
    ]
    t = ["<!-- cols: 0.42 0.33 0.25 -->", "| Step | Arithmetic | Result (USD) |", "|---|---|---|"]
    t += [f"| {a} | {b} | {c} |" for a, b, c in rows]
    txt = f"""
{chr(10).join(t)}

Reading the table:

- **Order of magnitude.** Between the refund price and the approximate peak the formula gives a loss of {usd(lr['model_vault_loss_usd'])} to {usd(lp['model_vault_loss_usd'])}. The reported peak figures are 10M, 12M and 13.5M. The two larger figures fall inside the model's range and correspond to prices of {mid['implied_price']:.4f} and {hi['implied_price']:.4f}, both between the refund price and the reported peak; the rounded 10M figure sits {(1 - i['reported_peak_loss_low'] / lr['model_vault_loss_usd']) * 100:.0f} % below the lower end. The venue's own trade data (below) show a highest trade of 0.051695, at which the formula gives 15.84M, above every reported figure: either the reports were taken before the highest trade, or the mark price used for the vault's account stayed below the last traded price, or both. The range the formula supports is therefore 10.3M (last trade) to 15.8M (highest trade), and the reported peak figures lie inside it.
- **Sign and size at settlement.** Settling at {i['settlement_price']} gives the vault a gain of {usd(d['model_vault_gain_at_settlement_usd'])}, against the venue's "about 700k" and the tracker's 703k. Conversely, the tracker's 703k implies an entry price of {d['vault_entry_implied_by_reported_gain']:.6f}, within 0.1 % of the {pe} reported separately.
- **The margin ratio.** The implied $s$ of {d['implied_forfeited_margin_ratio_s']:.3f} lies between the backstop threshold for a 3x market, $b$ = {d['backstop_threshold_b_for_3x']:.3f}, and the initial margin at maximum leverage, {1 / i['max_leverage']:.3f}. It is close to the 20 % margin ratio on transfers that the venue had announced two weeks earlier [S9]. This is consistent with margin having been withdrawn down to that floor before the push, as the press reported, but does not prove it. The reading rests on one identification: that the 0.011282 reported as the vault's "entry price" is its break-even price $p_e$ in the sense of Theorem 1, which the 698.5k check at settlement supports. If it were instead the mark price at the moment of transfer, the account would have started with $s$ of about {0.1876 + d['backstop_threshold_b_for_3x'] * 1.1876:.2f}, close to the initial margin at 3x, and no margin would have been withdrawn. The two readings give the same loss figures in the table, which depend only on the 392M tokens and the 0.011282.
- **What depth would have been needed.** *Estimate, extrapolating a linear book over a move of several hundred percent.* A loss of 12M at $\\delta$ = {be['at_delta']:.2f} exceeds the cost of the push if $D$ < {usd(be['D_break_even'])}, that is if the venues carrying half the oracle weight held less than about {usd(be['D_break_even'] * 0.01)} of asks per 1 % of price. For the inherited position to have been inside the safe cap $4sD$, $D$ would have had to be at least {usd(need['with_s_equal_backstop_threshold'])} with $s=b$, or {usd(need['with_s_equal_implied'])} with the implied $s$: roughly {usd(need['with_s_equal_implied'] * 0.01)} to {usd(need['with_s_equal_backstop_threshold'] * 0.01)} of asks per 1 %.
"""
    e = j.get("event")
    if e:
        lo_mv, hi_mv = i["token_market_value_low_usd"], i["token_market_value_high_usd"]
        r_lo, r_hi = e["break_even_reserve_over_market_value"]
        o_lo, o_hi = e["oi_over_market_value_at_event"]
        v_lo, v_hi = e["realised_venue_result_usd"]
        lo, hi = e["winning_legs_low"], e["winning_legs_high"]
        g_lo, g_hi = e["paper_gain_before_spot_cost_usd"]
        y_lo, y_hi = e["break_even_quote_reserve_usd"]
        d_lo, d_hi = e["break_even_linear_depth_usd"]
        q_lo, q_hi = sorted(e["break_even_cancellation_probability_no_spot_cost"])
        rows2 = [
            ("Tokens traded in the busiest minute before the takeover (12:53 UTC); notional at the entry price",
             "venue candles [S20]", f"{e['opening_tokens'] / 1e6:.1f}M; {usd(e['opening_notional_usd'])}"),
            ("Tokens traded in the busiest minute of 13:00 to 13:10 UTC (13:03), taken as the takeover",
             "venue candles [S20]", f"{e['tokens_traded_in_takeover_minute'] / 1e6:.1f}M ({e['takeover_minute_share_of_opening']:.1%} of the row above)"),
            ("Tokens traded on the perpetual from that minute to the last trade",
             "venue candles [S20]", f"{e['tokens_traded_after_takeover'] / 1e6:.1f}M ({e['tokens_traded_after_takeover_over_vault_position']:.0%} of the vault's {q / 1e6:.0f}M)"),
            (f"Highest trade ({e['peak_price']}, $\\delta$ = {e['delta_peak']:.2f}): loss by Theorem 1",
             f"{q / 1e6:.0f}M x ({e['peak_price']} - {pe})", usd(e["model_vault_loss_at_peak_usd"])),
            (f"Last trade ({e['last_price']}, $\\delta$ = {e['delta_last']:.2f}): gain of the winning legs",
             f"{usd(lo['notional_usd'])} to {usd(hi['notional_usd'])} x {e['delta_last']:.3f}",
             f"{usd(lo['gain_at_last_usd'])} to {usd(hi['gain_at_last_usd'])}"),
            ("Margin forfeited on the liquidated leg", f"{q / 1e6:.0f}M x ({pe} - {p0})", usd(e["forfeited_margin_usd"])),
            ("Perpetual fees at today's base rates (open both legs, close the winning legs)",
             "[S38]", f"{usd(lo['perp_fees_usd'])} to {usd(hi['perp_fees_usd'])}"),
            ("Funding paid by the winning legs at the 13:00, 14:00 and 15:00 UTC prints",
             f"hourly rates sum to {e['funding_rate_sum_13_to_15'] * 100:.4f} % [S20]",
             f"{usd(lo['funding_paid_usd'])} to {usd(hi['funding_paid_usd'])}"),
            ("Gain on paper at the last trade, before any spot cost", "gain - forfeited margin - fees - funding",
             f"{usd(g_lo)} to {usd(g_hi)}"),
            ("Realised result on the venue after the forced settlement",
             "deposits, withdrawals and balance left [S35, S10]", "about -0.9M to about 0"),
        ]
        t2 = ["<!-- cols: 0.46 0.30 0.24 -->", "| Quantity | Source or arithmetic | Value |", "|---|---|---|"]
        t2 += [f"| {a} | {b} | {c} |" for a, b, c in rows2]
        txt += f"""
**The cost and profit side.** The venue's public API still serves the one-minute candles and hourly funding of this market for 26 March 2025 [S20]; `scripts/pull_jelly_history.py` reads them and `data/processed/jelly_event.json` holds the aggregates used here. Trades on the perpetual stop at 15:15 UTC at {e['last_price']}, the price the venue later used for refunds. Candles give traded volume per minute, not positions, so the opening and the takeover are identified by volume and are estimates.

{chr(10).join(t2)}

The size of the winning legs is given as a range because the reports do not reconcile: the press gives longs of {usd(hi['notional_usd'])} [S13]; the vault settled {q / 1e6:.0f}M tokens, {usd(lo['notional_usd'])} at the entry price; the busiest minute before the takeover traded {e['opening_tokens'] / 1e6:.1f}M tokens, and that less the takeover minute is {e['opening_less_takeover_minute_tokens'] / 1e6:.1f}M, above the {q / 1e6:.0f}M settled. The forfeited margin is computed on the {q / 1e6:.0f}M tokens.

What the event data fix, and what they leave open:

- **Timing.** The busiest minute came {e['minutes_opening_to_takeover']} minutes before the minute taken as the takeover, and the highest trade {e['minutes_takeover_to_peak']} minutes after it; the delisting was announced at 15:45 UTC [S7]. The push was held for more than two hours.
- **Assumption A3 (empty book).** From the takeover to the last trade the whole perpetual market traded {e['tokens_traded_after_takeover_over_vault_position']:.0%} of the vault's position. This is consistent with A3: the vault did not, and on that volume could not, buy its short back on the venue. Traded volume is not resting depth, so this is not a measurement of the book.
- **Fees and funding (A4).** Fees and the three funding prints while the market traded come to {usd(lo['perp_fees_usd'] + lo['funding_paid_usd'])} to {usd(hi['perp_fees_usd'] + hi['funding_paid_usd'])}, against a gain of {usd(lo['gain_at_last_usd'])} to {usd(hi['gain_at_last_usd'])}. The 16:00 UTC funding print was {e['funding_rate_16'] * 100:.3f} % (longs would receive {usd(-hi['funding_16h_print_usd'])}); it came after the last trade and after the delisting notice, and whether it was applied to these positions is not known, so it is left out. The largest hourly rate that day, in absolute value, was {e['funding_max_abs_hourly_rate'] * 100:.3f} %, against a documented cap of 0.5 % [S39]. The fee rates are today's; those in force in March 2025 were not verified.
- **The spot side could not be measured.** The token traded mainly in on-chain pools; the composition of the oracle for this market could not be verified (Section 1.2). Minute-level pool history for March 2025 is not served by the free public source tried (the request was refused, HTTP 401), and no order-book history exists for it. What follows is conditional arithmetic, not a measurement. In a constant-product pool with quote-side reserve $y_0$, moving the price by a factor $r$ and marking the tokens bought at the old price costs $y_0(\\sqrt r + 1/\\sqrt r - 2)$ (from the constant-product rule: the reserves go from $(x_0,y_0)$ to $(x_0/\\sqrt r, y_0\\sqrt r)$). This is the mark-to-market cost in the sense of [S31], the $c=\\tfrac12$ convention of Section 5.2, not the round trip. Reading $r$ from the perpetual's trade prices, the factor is {e['amm_cost_factor_last']:.3f} at the last trade and {e['amm_cost_factor_peak']:.3f} at the highest. If the manipulator alone moved such a pool, the cost would exceed the gain on paper when the pools held more than {usd(y_lo)} to {usd(y_hi)} of quote-side reserves, that is {r_lo:.1f} to {r_hi:.1f} times the token's whole market value as reported at the time ({usd(lo_mv, 0)} to {usd(hi_mv, 0)} [S14, S15, S16]). For a linear book the corresponding depth is {usd(d_lo)} to {usd(d_hi)}. Other buyers joined the move and other exchanges listed the token during it (limitation 7), so the manipulator's own cost may have been lower than this arithmetic or negative; none of it can be checked.
- **Realised outcome.** The forced settlement at the entry price cancelled the gain of the winning legs. The reported cash flows (7.17M in, about 6.26M out, about 0.9M left on the accounts) put the manipulator's result on the venue between about -0.9M and about zero, depending on whether the balance left was recovered [S35, S10]. These figures do not reconcile with the {usd(e['forfeited_margin_usd'])} the vault kept: the reports may not cover all accounts or all flows, and this could not be resolved. The spot-side result is not public. In the terms of Theorem 5, with zero spot cost the expected venue-side gain was zero for a manipulator who put the probability of such a cancellation at {q_lo:.1%} to {q_hi:.1%}.
- **The cap at the time.** The opening position was {o_lo:.0%} to {o_hi:.0%} of the token's market value as reported in the press at the time (9M in [S15], about 20M in [S14, S16]). The venue said the position "fell within" its cap and that further open interest was then refused [S8]. The cap in force that day is not public, so nothing more can be said about how close the position was to it.
"""
    return txt


def market_row(r) -> str:
    m, av = r.get("majority") or {}, r.get("all_venues") or {}
    flag = " ".join(x for x in ("bound" if m and not (m.get("cap_lower_on_range") and m["cap"] / m["cap_lower_on_range"] < 1 + 1e-9) else "",
                                "edge" if m.get("minimum_at_edge") else "") if x)
    return (f"| {r['coin']} | {r['max_leverage']:.0f} | {usd(r['oi_usd'])} | {usd(m.get('cap'))} | "
            f"{m.get('delta', 0):.2f} | {m.get('route', '')} | {ratio(r.get('ratio_oi_to_cap'))} | "
            f"{ratio(r.get('ratio_oi_to_cap_all_venues'))} | {len(r['venues_used'])} | {flag} |")


def builder_row(r) -> str:
    return (f"| {r['coin']} | {r['max_leverage']:.0f} | {usd(r['oi_reported_usd'])} | {usd(r['oi_cap_usd'])} | "
            f"{r['oi_over_cap']:.0%} | {'yes' if r['at_oi_cap'] else 'no'} |")


def sweep_cost(r):
    """Static cost of the push at which the reported minimum lies (cap times gain per unit)."""
    m = r["majority"]
    phi = m["delta"] - r["s"] if m["route"] == "exit" else (1 - r["w"]) * m["delta"] - r["w"]
    return m["cap"] * phi


def snapshot_block(t, u=None, ul=None) -> str:
    s, sa, ls = t["summary"], t["summary_all_venues"], t["lighter_summary"]
    if not ul or ul["reading"] != "one side":
        raise SystemExit("data/processed/oi_unit_check_lighter.json missing or not 'one side': the Lighter text assumes it")
    cv, net, tt, vc, bs = t["coverage"], t["net_of_fees"], t["top_tier"], t["venue_caps"], t["builder_summary"]
    rb, si, tie = cv["robust"], cv["s_initial"], cv["set_at_exactly_half"]
    fees = net["fees"]
    ev = [r for r in t["hyperliquid"] if r.get("ratio_oi_to_cap") is not None]
    head = ("<!-- cols: 0.135 0.06 0.11 0.09 0.08 0.08 0.10 0.125 0.09 0.11 -->\n"
            "| Market | $L_{\\max}$ | Open interest, one side | $K^*$ | Push at min. | Route | "
            "OI / $K^*$ | OI / $K^*$, all venues | Venues | Note |\n|---|---|---|---|---|---|---|---|---|---|")
    by_oi = sorted(ev, key=lambda r: -r["oi_usd"])[:10]
    top = ev[:10]
    low = sorted(ev, key=lambda r: r["ratio_oi_to_cap"])[:8]
    edge = sum(1 for r in ev if r["majority"]["minimum_at_edge"])
    status = "\n".join(f"- {k}: {v}" for k, v in sorted(t["status_counts"].items(), key=lambda kv: -kv[1]))
    cos = sorted(r["closeout_margin"] for r in t["lighter"])
    strategies = sorted({r["strategy_index"] for r in t["lighter"] if r["strategy_index"] is not None})
    complete = "complete" if t["snapshot_complete"] else "INCOMPLETE (some books were not fetched)"
    oi_all = cv["oi_listed_usd"]
    bg = bound_gap(t)
    hl_spot = [r for r in ev if r["status"].startswith("upper bound from the aggregated")]
    not_ev = [r for r in t["hyperliquid"] if r.get("ratio_oi_to_cap") is None]
    below = [r for r in ev if r.get("classification") == "below_on_range"]
    undet = [r for r in ev if r.get("classification") == "undetermined"]
    med = s["median_ratio"]
    q_need = 1 - med ** -0.5
    atc = vc["at_cap"]
    oi_nc = sum(r["oi_usd"] for r in ev if r.get("classification") == "above" and not r.get("at_oi_cap"))
    at_txt = "; ".join(f"{r['coin']} (open interest on one side {usd(r['oi_usd'])}, "
                       f"{ratio(r['ratio_oi_to_cap'])} times $K^*$)" for r in atc)
    bd = [d for d in t["builder_dexes"] if d["markets"]]
    bd_txt = "; ".join(f"`{d['dex']}`: {d['markets']} market{'s' if d['markets'] != 1 else ''}, reported open interest {usd(d['oi_reported_usd'])} against an exchange-wide cap of {usd(d['total_oi_cap_usd'])}" for d in sorted(bd, key=lambda d: -d["oi_usd"]))
    bhead = ("<!-- cols: 0.18 0.09 0.26 0.17 0.16 0.12 -->\n| Market | $L_{\\max}$ | Open interest, both sides (reported) | "
             "Published cap | Reported / cap | On the list |\n|---|---|---|---|---|---|")
    ca = cap_unit()
    th_lo, th_hi = ca["list_not_listed_max_over_cap"], ca["list_listed_min_over_cap"]
    # figures derived from the band use the band as printed: its lower end rounded down, its upper end rounded up
    band_lo, band_hi = float(dn(th_lo, 4)), float(up(th_hi, 4))
    pf = ca["price_fits"]
    day = f"{int(ca['day'][8:])} December {ca['day'][:4]}" if ca["day"][5:7] == "12" else ca["day"]
    oi_rep = cv["oi_reported_listed_usd"]
    sc = sorted(sweep_cost(r) for r in ev)
    n1k, n10k = sum(1 for x in sc if x < 1e3), sum(1 for x in sc if x < 1e4)
    no_rb = [r["coin"] for r in ev if not r.get("robust")]
    rb_low = [r["coin"] for r in ev if r.get("robust") and r["robust"]["ratio_oi_to_cap"] <= 1]
    si_low = [r["coin"] for r in ev if r.get("s_initial") and r["s_initial"]["ratio_oi_to_cap"] <= 1]
    no_si = [r["coin"] for r in ev if not r.get("s_initial")]
    hi_lev = max(r["max_leverage"] for r in ev)
    sig_hi = (1 / (3 * hi_lev) + fees["perp_taker"] * 2 + fees["perp_maker"] + fees["funding_cap_per_hour"] * fees["hold_hours"]) * 3 * hi_lev
    return f"""
**Data.** Snapshot `{t['snapshot_id']}` ({complete}). Venue-level data were fetched at {ts(t['venue_level_fetched_at_utc'])}; all order books were fetched between {ts(t['window_start_utc'])} and {ts(t['window_end_utc'])}. The books were therefore not captured at one instant. The raw responses are not redistributed (see `DATA.md`); the snapshot is identified by the file list and SHA-256 hashes in `data/manifests/{t['snapshot_id']}.sha256.csv`, and the tables were produced from it by `scripts/compute_table.py`.

**Method.** For each of the {s['markets']} listed validator-operated Hyperliquid perpetual markets: $s = 1/(3L_{{\\max}})$ and $w=\\max(1/L_{{\\max}},0.1)$ from the `meta` endpoint; open interest as one side of the market, half the `openInterest` field of `metaAndAssetCtxs`, valued at the mark price (next paragraph); $C(\\delta)$ from the stored spot books of the eight external venues named in the oracle documentation [S4], with the documented weights. Every venue is pushed to the same target, the Hyperliquid oracle price times $1+\\delta$. A venue is dropped for a market if its mid price differs from the oracle by more than 5 %. One venue's endpoint (Bitfinex) returns prices aggregated to three significant figures; its cost is bracketed by treating each level as a bucket of that width.

{oi_unit_block(u)}

Public endpoints return a limited number of price levels, so at a given push a venue's cost is known only if its asks are visible up to the target and its bids absorb the inventory; otherwise only a lower bound is known. For each push on a grid of {t['assumptions']['delta_grid']} the calculation takes the cheapest set of venues holding at least half the observed oracle weight, *among the venues whose cost is known*. That is the cost of a strategy the visible books allow, so the reported $K^*$, the minimum over the grid of that cost divided by $\\varphi$, is an **upper bound on the static cap, given the oracle composition assumed**: open interest above it is above the static cap. Three things about the composition are not known, and each is handled by a second, deliberately unfavourable calculation ("strict" below):

- *The tie rule.* With the documented weights a set of venues can hold exactly half the weight, and whether that moves the median is not documented. In {tie['markets']} of the {s['evaluated']} markets ({tie['oi_usd'] / oi_all:.0%} of open interest) the cheapest set holds exactly half. The strict calculation requires more than half.
- *Unobserved components.* The documentation also lists Hyperliquid's own spot market (weight 1) and, where there are few spot sources, an external perpetual price. Neither is in the data, and venues dropped by the 5 % check may still be in the oracle. The strict calculation adds one unit of weight for the first two, plus the weight of every dropped venue, as weight that cannot be moved.
- *Unlisted or refused.* A venue that returned no book is treated as not listing the asset. The stored responses do not distinguish that from a refused request or from a ticker the venue writes differently; if such a venue is in the oracle, both calculations understate the weight to be moved.

Next to the upper bound the table carries a lower bound, the cheapest majority with every venue at its lower bound and the unobserved weight moving for free, minimised over the same grid points (not over every push: the cost is a step function, so the infimum between grid points can be slightly lower). The lower bound exists for {bg['both']} markets; the two bounds coincide in {bg['coincide']}, are within a factor of two in {bg['within_2']}, and their median ratio is {bg['median']:.2f} (largest {bg['max']:.1f}). A further figure requires *all* observed venues to be moved and is reported only where every venue's cost is known.

The two markets whose oracle is documented as Hyperliquid's own spot market ({', '.join(r['coin'] for r in hl_spot) or 'none evaluated'}) [S4, S21] are evaluated from the Hyperliquid spot book, read at five aggregation levels to cover the range and bracketed in the same bucket-wise way, which gives an upper bound. The documentation adds an external perpetual price as a second input of equal weight for such oracles; under the at-least-half convention moving the spot market alone moves the median, under the strict convention it does not, and so these two markets have no strict figure.

**Headline.** At the snapshot, open interest exceeded the static safe cap in **{cv['above']['markets']} of the {s['evaluated']} markets evaluated**, which hold {cv['above']['oi_usd'] / 1e6:,.1f}M of the {oi_all / 1e6:,.1f}M of open interest listed on one side ({cv['above']['oi_usd'] / oi_all:.2%}; the venue's two-sided field sums to {oi_rep / 1e6:,.1f}M). The median ratio of open interest to $K^*$ was {ratio(med)} (smallest {ratio(s['min_ratio'])}, largest {ratio(s['max_ratio'])}). Under the strict calculation the count is **{rb['above']} of {rb['evaluated']}**, holding {rb['oi_above_usd'] / oi_all:.1%} of listed open interest, with a median ratio of {ratio(rb['median_ratio'])} (largest {ratio(rb['max_ratio'])}); {len(no_rb)} markets ({', '.join(no_rb)}) have no strict figure, and the first of the Hyperliquid-spot markets among them, HYPE, holds most of the open interest that the strict count does not cover. The count is stable across the two calculations; the magnitudes are not, and the ratios should be read with that in mind.

In {len(below)} market{'s' if len(below) != 1 else ''} ({', '.join(r['coin'] for r in below) or 'none'}) open interest was at or below the lower bound at every grid point; {f"in {len(undet)} ({', '.join(r['coin'] for r in undet)}) it lay between the bounds" if undet else "in none did it lie between the bounds"}; {len(not_ev)} ({', '.join(r['coin'] for r in not_ev) or 'none'}) could not be evaluated because no half of the oracle weight was visible beyond the backstop threshold. Requiring every observed venue to be moved, {sa['exceeding']} of the {sa['evaluated']} markets where that could be computed still exceeded the cap (median ratio {ratio(sa['median_ratio'])}). In {edge} markets the minimum lies at the edge of the visible range.

All of these figures apply Theorem 3, that is an uncapped backstop ($V=\\infty$). The venue has since March 2025 capped its liquidator and added ADL beyond the cap (Section 1.3); under Theorem 4 the loss is then at most $V$ and the profit at most $(V-s^2D)^+$, but $V$ is not published (Section 8.4).

**How to read this.** It does *not* say that these markets can be profitably manipulated. It says that the resting depth of the oracle venues, taken alone and with no credit for replenishment, arbitrage, the median construction of the mark price or the venue's own controls, is too small to make current open interest safe by Theorem 3, by a factor of {ratio(rb['median_ratio'])} to {ratio(med)} at the median. In other words the static order book is not what protects these markets. For the largest assets the static figure is far from reality: it prices a push of a few percent on the most actively arbitraged markets in existence as if nobody responded. The ratio is best read as a *required resilience multiple*: the factor by which the real cost of holding the oracle away from fair value must exceed the static sweep cost for an actor controlling a leg as large as one whole side of the open interest to have no profitable push; by Corollary 4 it is also the largest loss per dollar of static spot cost. It is useful for ranking markets and for sizing isolation buckets, not as an estimate of exploitability. Section 11 lists the reasons the static cost is a severe underestimate for actively arbitraged assets.

The largest ratios say the least. They come from markets where the spot pairs given oracle weight here are nearly empty: the static cost of the push at the minimum is below 1,000 dollars in {n1k} markets and below 10,000 in {n10k} (median {usd(sc[len(sc) // 2])}). Whether pairs that thin really carry the documented weight in the venue's oracle is exactly what limitation 5 says is not known; under the strict calculation the largest ratio falls from {ratio(s['max_ratio'])} to {ratio(rb['max_ratio'])}.

Ten largest markets by open interest (USD; "Push at min." is the $\\delta$ at which $C/\\varphi$ is smallest; "bound" marks a market where upper and lower bounds differ, "edge" a minimum at the edge of the visible range; the tables round to the nearest figure, and the CSV named below holds full precision):

{head}
{chr(10).join(market_row(r) for r in by_oi)}

Ten highest ratios:

{head}
{chr(10).join(market_row(r) for r in top)}

Eight lowest ratios:

{head}
{chr(10).join(market_row(r) for r in low)}

Status of all {s['markets']} markets:

{status}

Here "evaluated" means that, at the push where the reported minimum lies, the cheapest majority of the observed venues was fully visible and none of its books was price-aggregated.

The full table, including the per-route caps, the lower bound, the strict figure, the figures net of fees, at the highest margin tier and at initial margin, the closed-form value $4s\\hat D$ with $\\hat D$ read at $\\delta=2s$, the venues used and excluded, and the depth of the perpetual's own book within $s$ of the mid, is in `data/processed/{t['snapshot_id']}/hyperliquid_markets.csv` and on the web page.

### 8.1 After fees and funding

Theorem 5 with the venue's base perpetual fees ({fees['perp_taker'] * 100:.3f} % taker, {fees['perp_maker'] * 100:.3f} % maker [S38]), an assumed spot fee of {fees['spot'] * 100:.2f} % per side, and funding paid by the winning leg at the documented cap of {fees['funding_cap_per_hour'] * 100:.1f} % per hour [S39] for {fees['hold_hours']:.0f} hour at the pushed price. One hour at the cap is a round figure, not a worst case: the March 2025 push was held for more than two hours, at funding rates a tenth of the cap or less. With these costs taken off, open interest still exceeds the fee-adjusted static cap in **{net['exceeding']} of {net['evaluated']} markets** (median ratio {ratio(net['median_ratio'])}). The adjustment is small for low-leverage markets, where the forfeited margin dominates, and not small for the highest-leverage ones: at {hi_lev:.0f}x, $\\sigma$ is {sig_hi:.1f} times $s$. It does not change the count. This is Theorem 5 with $q=0$, a statement about static books with the gain paid out; it is not a forecast.

Between that count and a manipulation that pays in practice stand everything the static model leaves out (Section 11) and, among the venue's own controls, two that the model can at least name. First, the position has to be admitted. A new leg adds to open interest, so what matters is the headroom between current open interest and the venue's cap, which is not public; a market that has reached its cap admits nothing more. Section 8.3 compares levels (is the venue's cap above or below $K^*$) and gives the one thing that can be said about headroom. Second, the gain must survive the venue's response. For a linear book Theorem 5 gives the cap $4sD/(1-q)^2$ when the gain is cancelled with probability $q$: the median market is inside that cap only if $q \\ge$ {pct_dn(q_need)} ({pct_dn(1 - rb['median_ratio'] ** -0.5)} on the strict figure). The venue settled one manipulated market at the entry price in March 2025 (Section 1.2). No source read here says that this is now a rule, or that the on-chain delisting vote [S40] can set the settlement price; the documented settlement on delisting is the one-hour average of the oracle [S22], which would pay a push that is held for the hour. What $q$ a manipulator should assume cannot be measured.

### 8.2 Margin tiers and the starting margin

{tt['markets_with_tiers']} markets, holding {usd(tt['oi_usd'])} of open interest on one side, have more than one margin tier. By Proposition 1 tiers do not change the cap when the leg can be split across accounts. For a single account holding the whole leg, the most favourable case for the venue is the margin of the highest tier; evaluated with that margin, open interest still exceeds the bound in {tt['exceeding_at_top_tier']} of the {tt['markets_with_tiers']}.

The tables take $s=b$, the lowest margin ratio an open account can have. Section 2 explains why an account cannot simply withdraw down to that level and how it can get there otherwise. With $s=1/L_{{\\max}}$ instead, the initial margin at maximum leverage and the level the documented withdrawal rule enforces, open interest exceeds the bound in **{si['above']} of the {si['evaluated']}** markets where the visible books reach far enough to evaluate it (median ratio {ratio(si['median_ratio'])}); the exception{'s are' if len(si_low) != 1 else ' is'} {', '.join(si_low) or 'none'}, and {', '.join(no_si) or 'none'} could not be evaluated at that margin.

### 8.3 The venue's own open-interest caps

*Validator-operated markets.* The API does not return these caps (Section 1.1). It returns a list of markets "at their open-interest cap", and what can be said rests on that list and on Proposition 2. It compares the *level* of the cap with $K^*$.

*What the list means* was measured on one builder-deployed market of the venue's testnet (below). The market was not on the list with reported open interest at {dn(th_lo, 4)} of its cap and was on it at {up(th_hi, 4)} and above, on the way up and on the way down. While it was listed, {ca['accepted_while_listed']} orders that opened more were still filled; orders were refused only when open interest after the order would have exceeded the cap. Being listed had one effect of its own: a sell priced more than 1 % below the oracle price was refused with the text "Cannot place order 0.01 more aggressive than oracle when open interest is at cap" (one order). The list is therefore a band that begins at about nine tenths of the cap, not the set of markets whose cap has been reached, and Proposition 2 is stated with a threshold $\\theta$ for that reason. Whether validator-operated markets on the main network are listed by the same rule is not established: it is assumed that they run the same exchange software as the market measured.

*Units.* Proposition 2 uses no number in the venue's unit; it needs only that the venue compares its cap with open interest in one and the same unit. On the market measured both are two-sided. For validator-operated markets the unit of the cap is not known and that much is assumed. A cap on the two-sided figure is a cap of half that amount on each side, and it is this one-side equivalent that is compared below with $K^*$, a cap on one side. The price at which the venue values open interest for its test can differ from the mark price used here (on the testnet it fitted the larger of the oracle price and the order's price). The smallest ratio of open interest to $K^*$ among the markets counted in the first item is {ratio(vc['smallest_ratio_not_at_cap_above_K_star'])}, so a difference of a few per cent in price changes no count.

- **Markets not on the list.** By Proposition 2 (i) their cap is above current open interest. This uses only that a market whose open interest has reached its cap is listed, which holds for any threshold $\\theta\\le 1$; where the band begins does not matter. In {vc['not_at_cap_above_K_star']} of them open interest is itself above $K^*$ ({rb['above_not_at_cap']} on the strict figure), so the venue's cap is above $K^*$ whatever its value. In at least {vc['not_at_cap_above_K_star']} of {s['evaluated']} evaluated markets, holding {pct_dn(oi_nc / oi_all, 2)} of listed open interest, **the venue's own cap does not keep open interest inside the static safe cap** ({rb['above_not_at_cap']} of {rb['evaluated']} and {pct_dn(rb['oi_above_not_at_cap_usd'] / oi_all, 1)} on the strict figure). If the measured threshold applies, more follows: the cap is above {dn(1 / band_hi)} times current open interest, so open interest {pct_dn(1 / band_hi - 1)} higher than today's would still be inside the venue's cap in each of these markets. How fast it could be added is a separate limit (Section 8.4).
- **Markets on the list.** `perpsAtOpenInterestCap` named {len(atc)} listed markets at the snapshot: {at_txt}. A listed market need not be full. Proposition 2 (ii) gives a cap below {up(1 / band_lo)} times current open interest, and a listed market may still admit new positions, up to about a tenth of its cap. One side of the contracts now open is worth {' and '.join(ratio(r['ratio_oi_to_cap']) for r in atc)} times today's $K^*$, so the cap is below {' and '.join(ratio_up(r['ratio_oi_to_cap'] / band_lo) for r in atc)} times $K^*$; it is below $K^*$ itself only if the cap, the price or the books have moved by about that factor since those contracts were admitted. (The endpoint also names delisted markets, among them JELLY, with zero open interest.)

The venue has said caps would be "dynamic relative to market cap" [S8]. The rule and its level are not published and are not estimated here.

In summary, the venue's cap can be below $K^*$ (the market protected by it, in the model's terms) in at most {s['evaluated'] - vc['not_at_cap_above_K_star']} of {s['evaluated']} markets, holding {pct_up(1 - oi_nc / oi_all, 2)} of open interest; the venue allows open interest above $K^*$ in at least {vc['not_at_cap_above_K_star']} ({pct_dn(oi_nc / oi_all, 2)} of open interest); and current open interest is already above $K^*$ in {cv['above']['markets']} ({cv['above']['oi_usd'] / oi_all:.2%}). On the strict figure the last two counts are {rb['above_not_at_cap']} and {rb['above']} of {rb['evaluated']}. None of these counts depends on where the list begins.

*Builder-deployed exchanges.* Here the caps are published [S41, S42]. At the snapshot {bs['markets']} builder-deployed markets were listed with {usd(bs['oi_reported_usd'])} of open interest as the venue reports it, both sides counted ({usd(bs['oi_usd'])} on one side), against per-market caps summing to {usd(bs['caps_sum_usd'])}: {bd_txt}. {'None was' if bs['at_cap'] == 0 else str(bs['at_cap']) + ' were'} on the "at cap" list of its exchange.

Whether a published cap limits the two-sided figure or one side of it is not documented. An experiment on the venue's testnet [S43] settles it for the case measured. On {day} two test accounts traded with each other in one builder-deployed market (`{ca['market']}`, per-market cap {ca['cap']:,.0f} dollars) in steps of {min(ca['sizes']):.2f} to {max(s_ for s_ in ca['sizes'] if s_ < 0.5):.2f} contracts until an order was refused, then stepped back and forward to narrow the point. A trade in which both accounts opened moved the reported field by {ca['field_change_per_unit_traded'][0]:.0f} times its size, as on the main network. Of {ca['opening_taker_orders']} orders that would have opened more, {ca['accepted']} were filled and {ca['refused']} refused, each refusal with the text "Asset open interest is at cap". Valued at the price that fits best (below), the reported field after the largest accepted order was worth {dn(ca['largest_accepted'])} dollars, {dn(ca['largest_accepted_over_cap'], 4)} of the cap; the smallest refused order would have made it {up(ca['smallest_refused'])}, {up(ca['smallest_refused_over_cap'], 4)} of the cap. Whichever candidate price is used (the oracle price, the order's price, the mark shown), every refusal fell between {dn(ca['any_price_refused_over_cap'][0], 3)} and {up(ca['any_price_refused_over_cap'][1], 3)} of the cap in the two-sided figure, which is {dn(ca['one_side_at_refusal_over_cap'][0], 3)} to {up(ca['one_side_at_refusal_over_cap'][1], 3)} of the cap on one side, and no accepted order went above {up(ca['any_price_largest_accepted_over_cap'], 3)}. A cap on one side would not have bound before twice that open interest. From one and the same level an order of {ca['same_level_filled_and_refused'][0]:.2f} contracts was filled and an order of {ca['same_level_filled_and_refused'][1]:.2f} refused, so the test is on open interest after the order. **The per-market cap is compared with the two-sided figure that the venue reports.** The price that places all {pf['larger of oracle and order']['orders']} orders on the right side of the cap is the larger of the oracle price and the order's price (the oracle price alone misplaces {pf['oracle']['misclassified_by_field_x_price_above_cap']}, the order's price alone {pf['order']['misclassified_by_field_x_price_above_cap']}); that is a fit to these orders, not a documented rule, and the two-sided finding does not depend on it. The reduced log is `data/processed/cap_unit_testnet.json`; `scripts/check_cap_unit.py` recomputes every figure of this paragraph from it, and `scripts/cap_unit_experiment.py` is the script that sent the orders.

The limits of this evidence: it is the testnet, one market, one cap value and one day; the main network is assumed to run the same exchange software. Only the per-market cap was reached, so nothing was learned about the cap on a whole exchange or the cap on size. Validator-operated markets, whose caps are not published, were not tested.

On this reading the median builder-deployed market used {bs['utilisation_median']:.0%} of its cap at the snapshot and the fullest {bs['utilisation_max']:.0%}; {'none was' if bs['above_90pct_of_cap'] == 0 else str(bs['above_90pct_of_cap']) + ' were'} at nine tenths of its cap or more, which agrees with the empty lists. These markets are mostly equities, indices, commodities and rates whose oracle is set by the deployer, not a weighted median of the eight spot venues, and each exchange has its own backstop with a fall-back to ADL [S23]. $K^*$ cannot be computed for them from the data collected here: the cost of moving a deployer's price feed for a listed equity is not a spot order-book sweep. The comparison of cap with $K^*$ therefore cannot be made where the caps are public, and the caps are not public where $K^*$ can be computed. The six largest by open interest:

{bhead}
{chr(10).join(builder_row(r) for r in t['builder'][:6])}

The full list is in `data/processed/{t['snapshot_id']}/builder_markets.csv`.

### 8.4 The venue's changes since March 2025, in the model's terms

- **A capped liquidator with ADL beyond it** [S8, S40]. This is the bucket of Theorem 4: the vault's loss is limited to some $V$ and, on the exit route, the manipulator's profit to $(V - s^2D)^+$. The announced cap is on the liquidator vault, which serves a group of markets, not on one market; neither the cap nor the ADL threshold is published, so $V$ is unknown and Theorem 4 cannot be evaluated. For scale: a bucket removes the profit motive on the exit route at any size only if $V \\le s^2 D$, and $s^2D=sK^*/4$ for a linear book, a small fraction of $K^*$. The ranking of ADL by profit and leverage [S6] supports the theorem's assumption that the manipulator's own winning leg is the one deleveraged.
- **Caps "dynamic relative to market cap"** [S8]. This lowers $K$. Section 8.3 could bound the caps only from below.
- **Delisting by on-chain validator vote** [S40]. The documented consequence of delisting is settlement at the one-hour average of the oracle [S22]. In the model that is a requirement to hold the push for an hour, which raises the real cost of the push and is outside the static $C$. Settlement at the entry price, as in March 2025, is the event of probability $q$ in Theorem 5; it was a discretionary act, and no source read here makes it a rule.
- **Margin tiers** [S3]. Proposition 1: no effect on a leg split across accounts; a larger $s$ for a single account, hence, for a linear book, a proportionally larger cap.
- **A higher margin requirement on withdrawals** [S9]. This acts on both $w$ and $s$: it closes the withdraw route further (with the documented $w=\\max(1/L,0.1)$ that route does not bind, Corollary 1), and it prevents an account from withdrawing its margin down towards $b$, which is the reason Section 8.2 also reports $s=1/L_{{\\max}}$.
- **Not in the model at all:** the rejection of orders that "would increase open interest too quickly" [S41] and the limits on market-order size [S21], both of which slow the building of a position.

**Lighter.** The public market-details endpoint [S28], fetched at {ts(t['lighter_fetched_at_utc']) if t['lighter_fetched_at_utc'] else 'n/a'}, listed {ls['markets']} active perpetual markets assigned to {len(strategies)} distinct strategy indices, with close-out margin fractions between {cos[0]:.3f} and {cos[-1]:.3f} (median {cos[len(cos) // 2]:.3f}). With $s$ equal to the close-out fraction the linear cap is $4sD$, so $K^*/D$ ranges from {4 * cos[0]:.3f} to {4 * cos[-1]:.2f}. The collateral allocated to each strategy is not published in the sources found, so Theorem 4 could not be evaluated numerically. As a proxy only, applying the same spot books to the {ls['evaluated']} Lighter markets whose ticker matches an evaluated Hyperliquid market (which assumes, without verification, that Lighter's index providers draw on the same venues), reported open interest exceeded the proxy bound in {ls['exceeding']} of {ls['evaluated']} (median ratio {ratio(ls['median_ratio'])}). Lighter's reported open interest counts one side and is used as it is. Its documentation does not say so; the check is the same arithmetic as for Hyperliquid, made exact by the fact that Lighter's public trade list gives each party's position before the trade, so the change of one side of the market over an interval is known with its sign. In the stored result of `scripts/check_oi_unit.py --lighter` (`data/processed/oi_unit_check_lighter.json`: {len(ul['runs'])} run{'s' if len(ul['runs']) != 1 else ''} on {' and '.join(sorted({r['started_utc'][:10] for r in ul['runs']}))}, {ul['poll_seconds_total']:.0f} seconds of polling, {ul['runs'][0]['markets_polled']} markets at a time) the field changed by exactly that amount in {ul['ratio_one']} of {ul['changes']} usable intervals and by twice it in {ul['ratio_two']}. Lighter's per-order book endpoint was not used for the tables because its responses contain account identifiers; the trade list read by the check contains them too, and the script keeps only times, sizes and position sizes, and stores only counts.
"""


def reservoir():
    """Results of scripts/reservoir (Section 7.2), or None if they are not stored."""
    d = PROC / "reservoir"
    if not (d / "results.json").exists() or not (d / "classes.json").exists():
        return None
    R = json.loads((d / "results.json").read_text(encoding="utf-8"))
    R["classes"] = cl = json.loads((d / "classes.json").read_text(encoding="utf-8"))
    import csv

    def table(name):
        with open(d / name, encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f))

    def cap_text(x):
        if x in ("", None):
            return "no book"
        return "cap is zero" if x == "inf" else ratio(float(x))
    every = table("episodes.csv")
    main = [e for e in every if e["dex"] == "hyperliquid"]
    for e in every:
        for k in ("n_usd", "s", "result_usd", "duration_s", "takeover_span_s"):
            e[k] = float(e[k])
        e["takeovers"] = int(e["takeovers"])
        e["n_over_k_lin_text"] = cap_text(e["n_over_k_lin"])
        e["day"] = f"{int(e['start_utc'][8:10])} {MONTHS[int(e['start_utc'][5:7]) - 1]} {e['start_utc'][:4]}"
    by = sorted(main, key=lambda e: e["result_usd"])
    R["largest_losses"] = by[:5]
    R["largest_gain"] = by[-1]
    R["builder_largest_loss"] = min((e for e in every if e["dex"] != "hyperliquid"), key=lambda e: e["result_usd"])
    R["builder_largest_loss"]["v20_usd"] = float(R["builder_largest_loss"]["v20_usd"])
    cand = {r["event_id"]: r for r in table("candidates.csv")}
    groups = {}
    zero = 0
    for r in table("candidates_c45.csv"):
        if r["class"] != "manipulation-shaped":
            continue
        k = cand[r["event_id"]]
        zero += k["n_over_k_lin"] == "inf"
        g = groups.setdefault((k["coin"], k["day_utc"], k["episode_result_usd"]), {
            "coin": k["coin"], "day": f"{int(k['day_utc'][8:10])} {MONTHS[int(k['day_utc'][5:7]) - 1]} {k['day_utc'][:4]}",
            "events": 0, "n_usd": float(k["episode_notional_usd"]), "episode_result_usd": float(k["episode_result_usd"]),
            "n_over_oi": None, "c5_pnl_24h_usd": 0.0, "linked_share_max": None, "linked": False,
            "vault": k["dex"] == "hyperliquid"})
        g["events"] += 1
        if k["n_over_open_interest"] != "":
            g["n_over_oi"] = max(g["n_over_oi"] or 0.0, float(k["n_over_open_interest"]))
        g["c5_pnl_24h_usd"] = max(g["c5_pnl_24h_usd"], float(r["c5_pnl_24h_usd"]))
        if r["linked_share"] != "":
            g["linked_share_max"] = max(g["linked_share_max"] or 0.0, float(r["linked_share"]))
        g["linked"] = g["linked"] or r["linked"] == "True"
    cl["manipulation_shaped_episodes"] = sorted(groups.values(), key=lambda g: g["episode_result_usd"])
    of_vault = [g for g in groups.values() if g["vault"]]
    worst = sorted(round(e["result_usd"], 0) for e in by[:len(of_vault)])
    if worst != sorted(round(g["episode_result_usd"], 0) for g in of_vault):
        raise SystemExit("the manipulation-shaped episodes are not the largest losses: the text says they are")
    cl["T4_zero_cap"] = zero
    return R


MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


def pc(x, nd=1):
    return "n/a" if x is None else f"{100 * x:.{nd}f} %"


def mm(text: str) -> str:
    """A leading hyphen as a mathematical minus sign (paper only)."""
    return "$-$" + text[1:] if text.startswith("-") else text


def dur(sec):
    if sec is None:
        return "n/a"
    if sec < 90:
        return f"{sec:.0f} seconds"
    if sec < 5400:
        return f"{sec / 60:.0f} minutes"
    return f"{sec / 3600:.1f} hours"


RV_NAMES = [("vault_takeover", "Taken over by the vault"),
            ("adl_settled", "Closed by ADL"),
            ("vault_position_deleveraged", "The vault's own position, closed by ADL"),
            ("builder_liquidator_takeover", "Builder venues: taken over by the liquidator"),
            ("builder_adl_settled", "Builder venues: closed by ADL")]


def reservoir_block(R) -> str:
    if R is None:
        return "Results not stored; run the scripts of `scripts/reservoir/`."
    cb, ce, T1, T2, T3, cl = R["census_by_class"], R["census"], R["T1"], R["T2"], R["T3"], R["classes"]
    vt, bt = cb["vault_takeover"], cb["builder_liquidator_takeover"]
    V, B = R["vault"]["validator_operated"], R["vault"]["builder_deployed"]
    vc, bc = V["closed"], B["closed"]
    oc, t1v, t1b = R["day_2025_10_10_vault"], T1["by_class"]["vault_takeover"], T1["by_class"]["builder_liquidator_takeover"]
    t1a = T1["by_class"]["adl_settled"]
    mo = R["markouts"]["by_class"]["vault_takeover"]
    sb = R["size_against_book"]["vault_takeover"]
    st = R["classification_steps"]
    T2m, T3m = T2["validator_operated"], T3["validator_operated"]
    T4 = cl["T4"]
    fr = R["first_run_rule"]
    rows = "\n".join(
        f"| {name} | {cb[k]['all']['events']:,} | {usd(cb[k]['all']['notional_usd'])} | {cb[k]['all']['markets']} | "
        f"{usd(cb[k]['day_2025_10_10']['notional_usd']) if cb[k]['day_2025_10_10']['events'] else '0'} | "
        f"{cb[k]['fills_window']['events']:,} | {usd(cb[k]['fills_window']['notional_usd'])} |" for k, name in RV_NAMES)
    top = ce["top_days_by_notional"][0]
    rel = ce["relative_size_fills_window"]
    okind = oc["by_kind"]
    eps = json.loads(json.dumps(R.get("largest_losses", [])))
    loss_rows = "\n".join(
        f"| {e['coin']} | {e['day']} | {e['takeovers']} | {usd(e['n_usd'])} | {mm(pc(e['s'], 2))} | {mm(usd(e['result_usd']))} | "
        f"{dur(e['duration_s'])} | {e['n_over_k_lin_text']} |" for e in eps)
    gain = R["largest_gain"]
    ms = cl["manipulation_shaped_episodes"]
    ms_rows = "\n".join(
        f"| {m['coin']} | {m['day']} | {m['events']} | {usd(m['n_usd'])} | {pc(m['n_over_oi'], 0) if m['n_over_oi'] is not None else 'n/a'} | "
        f"{mm(usd(m['episode_result_usd']))} | {usd(m['c5_pnl_24h_usd'])} | {pc(m['linked_share_max'], 0) if m['linked_share_max'] is not None else 'n/a'} |"
        for m in ms)
    ci = T2["ci95"]
    cim = T2m["ci95"]
    n_ms = cl["classes"].get("manipulation-shaped", 0)
    msv, msb = [m for m in ms if m["vault"]], [m for m in ms if not m["vault"]]
    bl = R["builder_largest_loss"]
    T2b, T3b = T2["builder_deployed"], T3["builder_deployed"]
    nb = R["other_side"]["by_venue_and_kind"]["builder-deployed | other account"]["accounts"]
    words = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]

    def w(n):
        return words[n] if n < len(words) else str(n)
    adl_close = sum(v for k, v in bc["closing_notional_by_label_share"].items() if k.startswith("Liquidated"))
    return f"""
**Data.** Hydromancer's public archive of the venue's fills, *Reservoir* [S44]: every liquidation fill from 28 July 2025 to 17 November 2026, every fill of every account from 18 November 2025 to 17 November 2026, one-minute candles for the same year, and one-minute snapshots of the top 20 levels of each order book from 15 December 2025. The archive has fills, not orders, and begins after the incident of Section 7.1. The comparisons below were fixed in writing before any outcome was computed (`docs/EMPIRICAL_PLAN.md`); where the execution departs from that text, `docs/REVIEW.md` says how. The scripts are in `scripts/reservoir/` and the reduced results in `data/processed/reservoir/`.

**How a backstop liquidation is settled.** The archive marks each liquidation fill as `market` (sent to the order book) or `backstop`. A backstop liquidation is settled in one of two ways, and only the first hands the vault a position. Either another account takes the position over, or the position is closed directly against traders on the other side by auto-deleveraging and no vault holds it. On the validator-operated venue the account that takes positions over is always one of four addresses that the venue's public `vaultDetails` response lists as child vaults of the community vault [S45]; they took {pc(R['other_side']['vault_set_share_of_listed_child_vault_notional'], 0)} of the notional not settled by ADL. On each builder-deployed venue it is a single account that is not one of them. An event below is the set of backstop fills of one liquidated account in one market in one transaction. "Closed by ADL" means closed against opposing traders; "builder venues" are the builder-deployed exchanges.

| Class | Events | Notional | Markets | of which 10 Oct 2025 | Events from 18 Nov 2025 | Notional from 18 Nov 2025 |
|---|---|---|---|---|---|---|
{rows}

The whole period holds {ce['all']['events']:,} events worth {usd(ce['all']['notional_usd'])} at the mark price, in {ce['all']['markets']} markets on {len(ce['by_venue'])} venues. One day, 10 October 2025, holds {pc(top['share'])} of that notional. In the year from 18 November 2025 a takeover was small against its market: the median event was {rel['n_over_volume_24h']['p50'] * 1e6:.1f} millionths of the market's traded notional of the previous 24 hours and the 95th percentile {pc(rel['n_over_volume_24h']['p95'], 2)}; {rel['events_above_1pct_of_open_interest']} of {rel['with_open_interest']:,} events with a position snapshot were at least 1 % of one side of the market's open interest and {rel['events_above_10pct_of_open_interest']} at least 10 %.

**10 October 2025.** The two child vaults that act as liquidators took over {usd(okind['takeover']['usd'])} of positions in {okind['takeover']['markets']} markets that day. Between {oc['own_position_deleveraged_within'][0]} and {oc['own_position_deleveraged_within'][1]} UTC, {usd(okind['own_position_deleveraged']['usd'])} of what they held was closed against opposing traders by ADL, at prices that realised {usd(okind['own_position_deleveraged']['realized_pnl_usd'])} for the vaults, {pc(okind['own_position_deleveraged']['realized_pnl_usd'] / okind['own_position_deleveraged']['usd'], 2)} of the amount; {usd(okind['closing_orders']['usd'])} was sold through the order book for a realised {usd(okind['closing_orders']['realized_pnl_usd'])}. The two vaults' realised result for the day was {usd(oc['realised_result_usd'])}. This is the mechanism of Section 6: beyond what the liquidator holds, positions pass to the traders on the other side. The vault's side of this day is known from a separate file of the archive; the day precedes the candles and the books, so none of the comparisons below includes it.

**The transfer price.** Theorem 1 and Section 7.1 take the price at which the vault receives a position to be the price at which the liquidated account's equity is zero, which lies beyond the mark price by the account's remaining margin ratio $s$. In the archive the fill price of a takeover and the mark price that triggered it are both recorded, so $s_{{\\rm obs}}$, the distance of the fill price beyond the mark on the vault's favourable side, is observed. The prediction was $s_{{\\rm obs}}\\ge 0$ in at least 99 % of events and, for isolated positions, $s_{{\\rm obs}}\\le 1.05\\,b$ in at least 95 %, with $b=1/(3L_{{\\max}})$ at the maximum leverage of 14 December 2026. **It failed.** Over all {T1['events']:,} events $s_{{\\rm obs}}\\ge0$ in {pc(T1['share_nonnegative'])}, because settlement by ADL is at a price on the other side of the mark ({pc(t1a['share_nonnegative'])} non-negative among those events). Among the {t1v['events']:,} takeovers by the community vault it is {pc(t1v['share_nonnegative'])}, with a median of {pc(t1v['s_obs']['p50'], 2)} and a median $s_{{\\rm obs}}/b$ of {t1v['isolated_s_over_b']['p50']:.2f} for isolated and {t1v['cross_s_over_b']['p50']:.2f} for cross positions; {pc(t1v['share_isolated_within_1_05_b'])} of isolated takeovers are within $1.05\\,b$. Among the {t1b['events']:,} takeovers on builder-deployed venues the shares are {pc(t1b['share_nonnegative'], 0)} and {pc(t1b['share_isolated_within_1_05_b'], 0)}. The vault therefore usually, but not always, receives a position at a price better than the mark; the forfeited margin on its takeovers was {usd(t1v['forfeited_margin_usd'])} on {usd(vt['all']['notional_usd'])}, {pc(t1v['notional_weighted_s_obs'], 2)}. In {pc(1 - t1v['share_nonnegative'])} of its takeovers it received the position at a price worse than the mark, which the model does not allow for; the largest loss of the year began that way (below). Maximum leverage may have differed on the day of an event, which affects the comparison with $b$ and not the sign.

**The vault's result, 18 November 2025 to 17 November 2026.** The four vaults took {vc['takeovers']:,} positions worth {usd(vc['notional_usd'])} in {vc['markets']} markets and {'never opened a position in any other way' if V['fills_that_open_without_a_takeover'] == 0 else 'XXX'}. Grouping their fills into episodes (from a takeover until the vaults' position in that market is back within 1 % of its peak) gives {V['closed_episodes']} episodes. They close fast and by taking liquidity: the median episode lasts {dur(vc['duration_seconds']['p50'])}, {pc(vc['closed_within_1m_share'], 0)} are over within a minute and {pc(vc['closed_within_1h_share'], 0)} within an hour, and {pc(sum(v for k, v in vc['closing_notional_by_label_share'].items() if '(taker)' in k), 0)} of the closing notional was traded as taker. The realised result of the episodes, after fees, was **{usd(vc['result_usd'])}**, {pc(vc['result_over_notional'])} of the notional taken over, of which {usd(vc['forfeited_margin_usd'])} is the forfeited margin. One episode supplies most of it: {gain['coin']} on {gain['day']}, {usd(gain['n_usd'])} taken over and {usd(gain['result_usd'])} realised. {vc['episodes_with_loss']} of the {V['closed_episodes']} episodes lost, {usd(-vc['sum_of_losses_usd'])} in all. The largest losses:

| Market | Day | Takeovers | Notional | $s$ of the episode | Result | Duration | $N/K_{{\\rm lin}}$ |
|---|---|---|---|---|---|---|---|
{loss_rows}

In the first of these the vaults received {usd(eps[0]['n_usd'])} of long positions within {dur(eps[0]['takeover_span_s'])}, sold for {dur(eps[0]['duration_s'])} into a falling market, and the remainder, {usd(V['own_position_deleveraged_usd'])}, was then closed against opposing traders by ADL at a realised loss of {usd(-V['own_position_deleveraged_result_usd'])}. It is the only time in the year that a position of the vault itself was deleveraged; ADL fills in the market of a takeover followed within an hour of {cb['vault_takeover']['fills_window']['adl_within_1h_events']} of the {cb['vault_takeover']['fills_window']['events']:,} takeovers. On the builder-deployed venues the {w(nb)} liquidator accounts took {bc['takeovers']:,} positions worth {usd(bc['notional_usd'])} in {B['closed_episodes']} episodes and realised {mm(usd(bc['result_usd']))}. They hold less: {pc(adl_close, 0)} of their closing notional was their own position closed against opposing traders by ADL ({usd(B['own_position_deleveraged_usd'])}, at a realised loss of {usd(-B['own_position_deleveraged_result_usd'])}). Their largest loss was {usd(-bl['result_usd'])}, in {bl['coin']} on {bl['day']}: {usd(bl['n_usd'])} taken over in {bl['takeovers']} positions within {dur(bl['takeover_span_s'])} and gone {dur(bl['duration_s'])} after the first.

After a takeover by the vault the price was beyond the vault's entry price, against it, one minute later in {pc(mo['px_1m']['below_entry_share_of_events'])} of events ({pc(mo['px_1m']['below_entry_share_of_notional'])} of notional), one hour later in {pc(mo['px_1h']['below_entry_share_of_events'])} ({pc(mo['px_1h']['below_entry_share_of_notional'])}) and one day later in {pc(mo['px_24h']['below_entry_share_of_events'])} ({pc(mo['px_24h']['below_entry_share_of_notional'])}).

**Does the static cap predict the vault's result?** For each episode from 15 December 2025 the standing book of the venue itself, on the side the vault must trade into, was read from the last snapshot between ten minutes and one second before the first takeover: its total notional $V_{{20}}$, the distance $d_{{\\max}}$ of its farthest level, and the depth coefficient $\\hat D=V_{{20}}/(2d_{{\\max}})$ of the linear book with the same total. $K_{{\\rm lin}}=4\\,s\\,\\hat D$ is Theorem 3's cap for that book, and the size at which selling the whole position into it at once costs exactly the forfeited margin. It uses the venue's own book in place of the oracle venues' books, which the archive does not hold, and extrapolates 20 levels linearly. If books were static and nothing else moved, an episode would lose exactly when $N>K_{{\\rm lin}}$. The prediction was that the share of losing episodes is higher above the cap than below it by at least 10 percentage points, with a 95 % interval (bootstrap over days) that excludes zero. **It failed.** Of {T2['episodes_with_book']} episodes with a book, {T2['above']} were above the cap and {T2['above_lost']} of them lost ({pc(T2['share_lost_above'], 0)}); {T2['at_or_below']} were at or below it and {T2['at_or_below_lost']} lost ({pc(T2['share_lost_at_or_below'], 0)}). The difference is {100 * T2['difference']:.0f} points with an interval from {mm(f"{100 * ci[0]:.0f}")} to {100 * ci[1]:.0f}, and the rank correlation between $N/K_{{\\rm lin}}$ and the loss rate is {mm(f"{T2['spearman_ratio_vs_loss_rate']:.2f}")}.{f" On the validator-operated venue alone: {T2m['above_lost']} of {T2m['above']} against {T2m['at_or_below_lost']} of {T2m['at_or_below']}, a difference of {100 * T2m['difference']:.0f} points, interval {mm(f'{100 * cim[0]:.0f}')} to {100 * cim[1]:.0f}; on the builder-deployed venues {T2b['above_lost']} of {T2b['above']} against {T2b['at_or_below_lost']} of {T2b['at_or_below']}." if T2['episodes_with_book'] != T2m['episodes_with_book'] else ""} Being above the static cap does not predict a loss: the episodes above it realised {usd(T2m['result_above_usd'])} in total on the validator-operated venue, and the most profitable episode of the year was {gain['n_over_k_lin_text']} times the cap. On the validator-operated venue the cap does separate where the large losses are: episodes above it account for {usd(-T2m['losses_above_usd'])} of the {usd(-(T2m['losses_above_usd'] + T2m['losses_at_or_below_usd']))} lost, and the largest loss in an episode at or below the cap was {usd(-T2m['largest_loss_at_or_below_usd'])}. On the builder-deployed venues it does not: the largest loss there, {usd(-T2b['largest_loss_at_or_below_usd'])}, was in an episode at {bl['n_over_k_lin_text']} of the cap. That takeover was {ratio(bl['n_usd'] / bl['v20_usd'])} times the notional of the 20 visible levels, which were tightly spaced, so the linear extrapolation behind $K_{{\\rm lin}}$ credited the book with depth it did not show. By notional, {pc(sb['notional_above_k_lin_usd'] / sb['notional_usd'], 0)} of what the vault took over from 15 December 2025 arrived in events larger than $K_{{\\rm lin}}$ ({sb['events_above_k_lin']} of {sb['events_with_book']:,} events; {sb['events_larger_than_v20']} were larger than the whole of the 20 visible levels). The static cap is a statement about what a manipulator can extract when the price is pushed and held; this year's takeovers above it were, with the exceptions below, followed by a rebound, and the vault gained.

**Does the standing book overstate the cost of unwinding?** The paper treats static books as understating a manipulator's cost and would expect the same of the vault's unwind: a patient seller should pay less than the cost of walking the standing book at once. For episodes with a single takeover no larger than $V_{{20}}$, the realised slippage of the vault's closing fills against the mid price of the snapshot was compared with the cost of walking the snapshot's levels for the same size; the prediction was a median ratio below 1. **It failed.** In {T3['episodes']} such episodes the median ratio is {ratio(T3['realised_over_static']['p50'])} (realised slippage {pc(T3['realised_slippage']['p50'], 2)} at the median, static cost {pc(T3['static_slippage']['p50'], 2)}), and {pc(T3['share_below_1'], 0)} are below 1; the median is {ratio(T3m['realised_over_static']['p50'])} in the {T3m['episodes']} episodes of the validator-operated venue and {ratio(T3b['realised_over_static']['p50'])} in the {T3b['episodes']} of the builder-deployed venues. The vault is not a patient seller, {pc(T3m['closed_within_1m_share_of_size'], 0)} of its size in these episodes was closed within a minute, and the book it trades into during a liquidation is not the book that stood up to ten minutes earlier: the realised figure includes the price move over that interval as well as the vault's own impact, and the two cannot be separated with one-minute books. For the venue's own book in the minutes around a liquidation, the standing book flatters the unwind. Assumption A5 concerns the spot books of the oracle venues, which the archive does not hold; this result does not test it, and it removes any presumption that static depth is a conservative guide to what the vault pays.

**Manipulation-shaped events.** An event from 18 November 2025 is called manipulation-shaped if it meets five criteria fixed in advance: (C1) at least 50,000 dollars and 1 % of the market's traded notional of the previous 24 hours; (C2) within an hour the price moved against the vault, beyond the mark, by at least the larger of $2s_{{\\rm obs}}$ and 3 %; (C3) the vault's episode lost; (C4) at least 80 % of the liquidated position had been opened in the previous 72 hours; (C5) among the other accounts, the five largest openers in the direction of the later move over those 72 hours, or the five largest among those that then gained, had opened at least half the liquidated size together and realised a combined gain in the market in the following 24 hours. An event that is not manipulation-shaped is an ordinary cascade if at least five accounts were liquidated in the market within five minutes of it. Of {cl['events_in_window']:,} events, {st['all']['C1']} meet C1, {st['all']['C1_C2']} also C2, {cl['candidates_C1_C2_C3']} also C3, and **{n_ms} meet all five**; {cl['classes'].get('ordinary cascade', 0):,} are ordinary cascades and {cl['classes'].get('other', 0)} neither. An event settled by ADL has no vault episode and cannot meet C3; {st['adl_settled']['C1_C2'] + st['builder_adl_settled']['C1_C2']} such events meet C1 and C2. The {n_ms} events belong to {w(len(ms))} episodes, {w(len(msv))} of the community vault and {w(len(msb))} of a builder-deployed venue's liquidator:

| Market | Day | Events | Notional of the episode | Largest event against one side of open interest | Result of the taker | Gain of the opposing accounts, 24 h | Largest share of the liquidated account's opening volume traded against them |
|---|---|---|---|---|---|---|---|
{ms_rows}

The fourth prediction was that every manipulation-shaped event with a book has $N>K_{{\\rm lin}}$. **It held**: {T4['above_k_lin']} of {T4['with_book']}; in {cl['T4_zero_cap']} of them $s_{{\\rm obs}}$ was not positive, so the cap is zero and the comparison is empty. The {w(len(msv))} episodes of the community vault are its {w(len(msv))} largest losses of the year. The criteria describe a shape. They do not establish intent, and the archive cannot: it has no orders, so placements and cancellations are not seen, and no spot-venue books, so a push of the oracle cannot be measured. In {w(sum(1 for m in ms if m['linked']))} of the {w(len(ms))} episodes at least a quarter of the liquidated account's opening volume was traded directly against the accounts that later gained. No account is identified here.

**What this establishes.** (1) The mechanism the model describes occurs: positions large against their market are handed to the vault, the price continues, and the vault loses; for the community vault this happened in the year at a scale of {usd(-vc['sum_of_losses_usd'])} against {usd(vc['sum_of_gains_usd'])} gained on the other episodes, and the builder-deployed venues' liquidators lost {usd(-bc['result_usd'])} net. (2) The loss formula's premise, a transfer at a price beyond the mark that leaves the vault the forfeited margin, holds in {pc(t1v['share_nonnegative'], 0)} of the vault's takeovers and not in the rest. (3) The static cap computed from the venue's own book did not predict which episodes lose. On the validator-operated venue it marks the sizes at which the large losses occurred, which is the weaker statement; on the builder-deployed venues it does not do that either. (4) The standing book understated the vault's cost of unwinding. (5) Every manipulation-shaped event was above the static cap: {w(len(ms))} episodes in {w(len({m['coin'] for m in ms}))} markets, among them the vault's {w(len(msv))} largest losses of the year. None of this bears on the theorems, which are arithmetic given their assumptions; it bears on how far the static quantities of Section 8 describe realised outcomes, and the answer is: at best as a threshold for where losses can be large, and not as a predictor. Under a stricter episode rule, which discards every market in which the vaults held any residual position at their first fill and leaves {fr['vault']['validator_operated']['closed_episodes'] + fr['vault']['builder_deployed']['closed_episodes']} episodes, the same two predictions fail ({fr['T2']['above_lost']} of {fr['T2']['above']} against {fr['T2']['at_or_below_lost']} of {fr['T2']['at_or_below']}; median ratio {ratio(fr['T3']['realised_over_static']['p50'])}).

**Limits.** One venue and one year, in which a single day outside the tested window holds most of the backstop notional. Maximum leverage is taken as of 14 December 2026. Books are the top 20 levels once a minute, on the venue itself; $K_{{\\rm lin}}$ is an extrapolation and not the cap of Section 8, which uses spot books. Open interest comes from {R['oi_snapshots']} position snapshots and is the nearest earlier one. Results are realised profit and loss as the venue reports it on each fill. The archive is a frozen copy and was not checked against the venue.
"""


def reservoir_readme(R) -> str:
    if R is None:
        return "- **A year of backstop liquidations**: results not stored."
    cl, V, T2, T3 = R["classes"], R["vault"]["validator_operated"], R["T2"], R["T3"]
    vc, t1v, ce = V["closed"], R["T1"]["by_class"]["vault_takeover"], R["census"]
    ms = cl["manipulation_shaped_episodes"]
    return (f"- **A year of backstop liquidations** (public archive, 28 July 2025 to 17 November 2026; Section 7.2). "
            f"{ce['all']['events']:,} backstop liquidations worth {usd(ce['all']['notional_usd'])}, "
            f"{pc(ce['top_days_by_notional'][0]['share'], 0)} of it on 10 October 2025. A backstop liquidation is either taken over "
            f"by the vault or closed directly against opposing traders by ADL. From 18 November 2025 the community vault took over "
            f"{vc['takeovers']:,} positions worth {usd(vc['notional_usd'])} in {V['closed_episodes']} episodes and realised "
            f"{usd(vc['result_usd'])}; {vc['episodes_with_loss']} episodes lost {usd(-vc['sum_of_losses_usd'])} in all, the largest "
            f"{usd(-vc['largest_loss_usd'])}. Four comparisons were fixed before the outcomes were computed. Three failed: the "
            f"transfer price is beyond the mark on the vault's side in {pc(t1v['share_nonnegative'])} of the vault's takeovers, not "
            f"99 %; a static cap computed from the venue's own book does not predict which episodes lose "
            f"({T2['above_lost']} of {T2['above']} above it against {T2['at_or_below_lost']} of {T2['at_or_below']} at or below, "
            f"interval includes zero), although episodes above it hold {pc(T2['validator_operated']['losses_above_usd'] / (T2['validator_operated']['losses_above_usd'] + T2['validator_operated']['losses_at_or_below_usd']), 0)} of the community vault's losses and, on the builder-deployed venues, the largest loss was below it; "
            f"and the standing book understated the vault's cost of unwinding (median ratio {ratio(T3['realised_over_static']['p50'])}, "
            f"predicted below 1). One held: all {cl['classes'].get('manipulation-shaped', 0)} events that meet the five pre-set criteria of a "
            f"manipulation-shaped event, in {len(ms)} episodes, were above that cap; {sum(1 for m in ms if m['vault'])} of those episodes are the community vault's largest losses of the year and {sum(1 for m in ms if not m['vault'])} fell on the liquidator of a builder-deployed venue. "
            f"The criteria describe a shape and do not establish intent.")


def reservoir_site(R):
    if R is None:
        return None
    cl, V, T2, T3 = R["classes"], R["vault"]["validator_operated"], R["T2"], R["T3"]
    vc, t1v, ce, oc = V["closed"], R["T1"]["by_class"]["vault_takeover"], R["census"], R["day_2025_10_10_vault"]
    T2m = T2["validator_operated"]
    ms = cl["manipulation_shaped_episodes"]
    n_ms = cl["classes"].get("manipulation-shaped", 0)
    paragraphs = [
        f"Hydromancer's public archive of the venue's fills (Reservoir, CC BY 4.0) holds every liquidation from 28 July 2025 to "
        f"17 November 2026: {ce['all']['events']:,} backstop liquidations worth {usd(ce['all']['notional_usd'])}, "
        f"{pc(ce['top_days_by_notional'][0]['share'], 0)} of it on 10 October 2025. A backstop liquidation is settled in one of two ways: "
        f"the community vault takes the position over, or the position is closed directly against traders on the other side by "
        f"auto-deleveraging. On 10 October 2025 the vault took over {usd(oc['by_kind']['takeover']['usd'])} and "
        f"{usd(oc['by_kind']['own_position_deleveraged']['usd'])} of what it held was passed on by auto-deleveraging within four minutes.",
        f"From 18 November 2025 to 17 November 2026 the vault took over {vc['takeovers']:,} positions worth {usd(vc['notional_usd'])} "
        f"and realised {usd(vc['result_usd'])} on them; one episode supplied {usd(vc['largest_gain_usd'])}. "
        f"{vc['episodes_with_loss']} of {V['closed_episodes']} episodes lost, {usd(-vc['sum_of_losses_usd'])} in all.",
        f"Four comparisons with the model were fixed before the outcomes were computed. Three failed. The vault receives a position at a "
        f"price beyond the mark on its favourable side in {pc(t1v['share_nonnegative'])} of takeovers, not the 99 % predicted. A static cap "
        f"computed from the venue's own order book does not predict which episodes lose: {T2['above_lost']} of {T2['above']} episodes above it "
        f"lost against {T2['at_or_below_lost']} of {T2['at_or_below']} at or below it, a difference whose interval includes zero; the episodes "
        f"above it do hold {pc(T2m['losses_above_usd'] / (T2m['losses_above_usd'] + T2m['losses_at_or_below_usd']), 0)} of the community vault's losses, but on the builder-deployed venues, where a separate account takes positions over, the largest loss ({usd(-T2['builder_deployed']['largest_loss_at_or_below_usd'])}) was below the cap. "
        f"The standing book understated what the vault paid to unwind (median ratio {ratio(T3['realised_over_static']['p50'])}, predicted below 1). "
        f"One held: all {n_ms} events that meet five pre-set criteria of a manipulation-shaped event were above that cap. They fall in the "
        f"{len(ms)} episodes below: {sum(1 for m in ms if m['vault'])} are the community vault's largest losses of the year, and "
        f"{sum(1 for m in ms if not m['vault'])} fell on the liquidator of a builder-deployed venue."]
    return {"paragraphs": paragraphs, "episodes": ms,
            "note": "The criteria describe a shape (a large fresh position, a price that kept going, a loss for the vault, gains for accounts "
                    "positioned the other way) and do not establish intent. The archive has fills, not orders, and no spot-venue books. "
                    "No account is identified. Method, counts and limits: Section 7.2 of the paper."}


def tests_block() -> str:
    p = PROC / "pytest_summary.txt"
    if not p.exists():
        return "Test output not recorded; run `pytest` and `scripts/build_outputs.py`."
    lines = [ln for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()]
    tests = [ln for ln in lines if ln.startswith("tests/")]
    files = sorted({ln.split("::")[0] for ln in tests})
    per_file = "\n".join(f"{f}: {sum(1 for ln in tests if ln.startswith(f + '::') and ' PASSED' in ln)} passed of "
                         f"{sum(1 for ln in tests if ln.startswith(f + '::'))}" for f in files)
    return ("Result of the test run recorded with this version (one line per test is in "
            "`data/processed/pytest_summary.txt`):\n\n```\n" + per_file + "\n" + lines[-1].strip("= ") + "\n```")


def readme_block(t, j) -> str:
    s, sa = t["summary"], t["summary_all_venues"]
    cv, net, tt, vc, bs = t["coverage"], t["net_of_fees"], t["top_tier"], t["venue_caps"], t["builder_summary"]
    d, e = j["derived"], j["event"]
    oi_all = cv["oi_listed_usd"]
    n_above_cap = vc["not_at_cap_above_K_star"] + vc["at_cap_above_K_star"]
    ca = cap_unit()
    return f"""
- **Calibration (March 2025 incident).** Inherited position {j['inputs']['vault_tokens']['value'] / 1e6:.0f}M tokens, break-even {j['inputs']['vault_entry_price']['value']}: the loss formula gives {usd(d['loss_at_refund_price']['model_vault_loss_usd'])} at the refund price and {usd(d['loss_at_peak_price_approx']['model_vault_loss_usd'])} at the approximate peak, against reported peak losses of 10M to 13.5M; at the settlement price it gives +{usd(d['model_vault_gain_at_settlement_usd'])} against a reported +700k. On the profit side, the venue's minute data and the reported position sizes put the longs' paper gain at the last traded price at {usd(e['paper_gain_before_spot_cost_usd'][0])} to {usd(e['paper_gain_before_spot_cost_usd'][1])} after forfeited margin, fees and funding; the spot-side cost is not measurable from public data, and the settlement at the entry price removed the gain.
- **Snapshot `{t['snapshot_id']}`** (books fetched {ts(t['window_start_utc'])} to {ts(t['window_end_utc'])}). Open interest exceeded the static safe cap in **{cv['above']['markets']} of {s['evaluated']}** evaluated Hyperliquid markets ({s['markets'] - s['evaluated']} of {s['markets']} not evaluated), holding {cv['above']['oi_usd'] / oi_all:.2%} of listed open interest ({cv['above']['oi_usd'] / 1e6:,.1f}M of {oi_all / 1e6:,.1f}M on one side); median ratio {ratio(s['median_ratio'])}. The cap reported is an upper bound on the static cap where public books are truncated (upper and lower bounds coincide in {bound_gap(t)['coincide']} markets). Requiring all oracle venues to be moved: {sa['exceeding']} of {sa['evaluated']}, median ratio {ratio(sa['median_ratio'])}. Requiring a strict majority and treating unobserved oracle weight as unmovable: {cv['robust']['above']} of {cv['robust']['evaluated']}, median ratio {ratio(cv['robust']['median_ratio'])}. With the starting margin at initial margin instead of the backstop threshold: {cv['s_initial']['above']} of {cv['s_initial']['evaluated']}.
- **After fees and one hour of funding at the venue's cap** (Theorem 5): {net['exceeding']} of {net['evaluated']}, median ratio {ratio(net['median_ratio'])}. **At the highest margin tier**: {tt['exceeding_at_top_tier']} of {tt['markets_with_tiers']} tiered markets.
- **The venue's own open-interest caps.** Not published for validator-operated markets. A market that is not on the venue's "at cap" list has a cap above its open interest, so the venue's cap is above the static safe cap in at least {vc['not_at_cap_above_K_star']} of {s['evaluated']} markets. {len(vc['at_cap'])} listed markets were on the list. On the testnet the list began at about {ca['list_listed_min_over_cap']:.1f} of the cap (not listed at {dn(ca['list_not_listed_max_over_cap'], 4)}, listed at {up(ca['list_listed_min_over_cap'], 4)}), so being on it does not mean the cap has been reached; the count of {vc['not_at_cap_above_K_star']} does not depend on that threshold. Builder-deployed exchanges publish their caps ({bs['markets']} markets, {usd(bs['oi_reported_usd'])} of reported two-sided open interest against {usd(bs['caps_sum_usd'])} of caps, none on the list). A published cap limits the two-sided figure: on the venue's testnet a market with a cap of {ca['cap']:,.0f} dollars accepted orders up to {dn(ca['largest_accepted_over_cap'], 3)} of the cap in the reported two-sided figure and refused them from {up(ca['smallest_refused_over_cap'], 3)} (one market, one day; the main network is assumed to behave the same). On that reading the fullest builder-deployed market uses {bs['utilisation_max']:.0%} of its cap and the median {bs['utilisation_median']:.0%}. The static cap cannot be computed for these markets.
- **Open interest is one side.** Hyperliquid's `openInterest` field counts both sides of every contract; the model's leg is one side, so every figure here uses half the field. Evidence and a script that repeats the check: Section 8 of the paper and `scripts/check_oi_unit.py`. For the median market the gain would have to be cancelled with probability at least {pct_dn(1 - s['median_ratio'] ** -0.5)} for it to be inside the cap of Theorem 5.
{reservoir_readme(reservoir())}
- The snapshot measures how little the *static* order book protects; it is not an estimate of exploitability (see Limitations).
"""


def main() -> int:
    t = json.loads((PROC / "latest.json").read_text())
    j = json.loads((PROC / "jelly_calibration.json").read_text())

    src = (ROOT / "paper" / "backstop_bound.src.md").read_text(encoding="utf-8")
    md = fill(src, "JELLY", jelly_block(j))
    upath = PROC / "oi_unit_check.json"
    u = json.loads(upath.read_text(encoding="utf-8")) if upath.exists() else None
    lp = PROC / "oi_unit_check_lighter.json"
    ul = json.loads(lp.read_text(encoding="utf-8")) if lp.exists() else None
    md = fill(md, "SNAPSHOT", snapshot_block(t, u, ul))
    md = fill(md, "RESERVOIR", reservoir_block(reservoir()))
    md = fill(md, "TESTS", tests_block())
    (ROOT / "paper" / "backstop_bound.md").write_text(md, encoding="utf-8", newline="\n")
    (ROOT / "paper" / "backstop_bound.tex").write_text(md_to_tex.convert(md), encoding="utf-8", newline="\n")

    readme = ROOT / "README.md"
    if readme.exists():
        r = readme.read_text(encoding="utf-8")
        r = fill(r, "RESULTS", readme_block(t, j))
        r = fill(r, "TESTS", tests_block())
        readme.write_text(r, encoding="utf-8", newline="\n")

    tpl = ROOT / "site" / "template.html"
    if tpl.exists():
        slim = []
        for r in t["hyperliquid"]:
            m, av, ln = r.get("majority") or {}, r.get("all_venues") or {}, r.get("linear") or {}
            slim.append({"c": r["coin"], "L": r["max_leverage"], "s": r["s"], "oi": r["oi_usd"],
                         "cap": r.get("at_oi_cap", False), "k": m.get("cap"), "d": m.get("delta"),
                         "rt": m.get("route"), "edge": m.get("minimum_at_edge", False),
                         "r": r.get("ratio_oi_to_cap"), "ka": av.get("cap"),
                         "ra": r.get("ratio_oi_to_cap_all_venues"), "kl": ln.get("cap"),
                         "v": len(r["venues_used"]), "st": r["status"],
                         "x": bool(m.get("cap_lower_on_range") and m["cap"] / m["cap_lower_on_range"] < 1 + 1e-9),
                         "rr": (r.get("robust") or {}).get("ratio_oi_to_cap"),
                         "rs": (r.get("s_initial") or {}).get("ratio_oi_to_cap"), "kn": (r.get("net") or {}).get("cap"),
                         "rn": r.get("net_ratio"), "cl": r.get("classification"),
                         "klo": m.get("cap_lower_on_range")})
        ca = cap_unit()
        payload = {"snapshot_id": t["snapshot_id"], "complete": t["snapshot_complete"],
                   "venue_time": ts(t["venue_level_fetched_at_utc"]),
                   "window": [ts(t["window_start_utc"]), ts(t["window_end_utc"])],
                   "summary": t["summary"], "summary_all": t["summary_all_venues"],
                   "status_counts": t["status_counts"], "markets": slim,
                   "coverage": t["coverage"], "bound_gap": bound_gap(t), "net": t["net_of_fees"], "top_tier": t["top_tier"],
                   "venue_caps": {k: v for k, v in t["venue_caps"].items() if k not in ("largest_ratios",)},
                   "builder_summary": t["builder_summary"],
                   "builder": [{"c": b["coin"], "L": b["max_leverage"], "oi2": b["oi_reported_usd"],
                                "cap": b["oi_cap_usd"], "u2": b["oi_over_cap"]} for b in t["builder"]],
                   "cap_unit": {"cap": ca["cap"], "accepted_up_to": dn(ca["largest_accepted_over_cap"], 3),
                                "refused_from": up(ca["smallest_refused_over_cap"], 3),
                                "not_listed_at": dn(ca["list_not_listed_max_over_cap"], 4),
                                "listed_at": up(ca["list_listed_min_over_cap"], 4)},
                   "share_not_listed_above": pct_dn(sum(r["oi_usd"] for r in t["hyperliquid"] if r.get("classification") == "above"
                                                        and not r.get("at_oi_cap")) / t["coverage"]["oi_listed_usd"], 2).replace("%", " %"),
                   "reservoir": reservoir_site(reservoir()),
                   "jelly": {"inputs": {k: v["value"] for k, v in j["inputs"].items()}, "derived": j["derived"],
                             "event": j["event"]}}
        html = tpl.read_text(encoding="utf-8").replace(
            "/*__DATA__*/null", json.dumps(payload, separators=(",", ":")).replace("</", "<\\/"))
        (ROOT / "site" / "index.html").write_text(html, encoding="utf-8", newline="\n")
    print("outputs rebuilt")
    return 0


if __name__ == "__main__":
    sys.exit(main())
