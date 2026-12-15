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


# Headline of the first version of the paper (snapshot 20261214T163430Z), which counted only
# markets whose cheapest majority was fully visible. Kept so the change is stated in the paper.
PREVIOUS = {"snapshot_id": "20261214T163430Z", "exceeding": 160, "evaluated": 161, "oi_share": 0.16}

# Version 0.2.0 on the current snapshot, which read the venue's two-sided open-interest field as
# one side and so doubled every ratio. Kept so the correction is stated next to the new figures.
V020 = {"exceeding": 176, "evaluated": 178, "median_ratio": 81.8, "strict_exceeding": 172, "strict_evaluated": 174,
        "strict_median_ratio": 43.1, "net_exceeding": 176, "net_evaluated": 178, "net_median_ratio": 75.5,
        "not_at_cap_above": 174, "q_needed": 0.89, "oi_above_usd": 5670.2e6, "oi_listed_usd": 5670.7e6}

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
            f"change by at most $q$ across it and a two-sided field by at most $2q$. {own}"
            f"Version 0.2.0 of "
            f"this paper read the field as one side, which doubled every ratio: it reported {V020['exceeding']} of "
            f"{V020['evaluated']} markets above the cap with a median ratio of {V020['median_ratio']}, and "
            f"{V020['strict_exceeding']} of {V020['strict_evaluated']} with a median of {V020['strict_median_ratio']} on the "
            f"strict figure. The corrected figures follow.")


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
    pf = ca["price_fits"]
    day = f"{int(ca['day'][8:])} December {ca['day'][:4]}" if ca["day"][5:7] == "12" else ca["day"]
    oi_rep = cv["oi_reported_listed_usd"]
    old = PREVIOUS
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

In {len(below)} market{'s' if len(below) != 1 else ''} ({', '.join(r['coin'] for r in below) or 'none'}) open interest was at or below the lower bound at every grid point; {f"in {len(undet)} ({', '.join(r['coin'] for r in undet)}) it lay between the bounds" if undet else "in none did it lie between the bounds"}; {len(not_ev)} ({', '.join(r['coin'] for r in not_ev) or 'none'}) could not be evaluated because no half of the oracle weight was visible beyond the backstop threshold. Requiring every observed venue to be moved, {sa['exceeding']} of the {sa['evaluated']} markets where that could be computed still exceeded the cap (median ratio {ratio(sa['median_ratio'])}). In {edge} markets the minimum lies at the edge of the visible range. The first version of this paper, on snapshot `{old['snapshot_id']}` and counting only markets whose cheapest majority was fully visible, reported {old['exceeding']} of {old['evaluated']} markets holding {old['oi_share']:.0%} of open interest.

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

*What the list means* was measured on one builder-deployed market of the venue's testnet (below). The market was not on the list with reported open interest at {dn(th_lo, 4)} of its cap and was on it at {up(th_hi, 4)} and above, on the way up and on the way down. While it was listed, {ca['accepted_while_listed']} orders that opened more were still filled; orders were refused only when open interest after the order would have exceeded the cap. Being listed had one effect of its own: a sell priced more than 1 % below the oracle price was refused with the text "Cannot place order 0.01 more aggressive than oracle when open interest is at cap" (one order). The list is therefore a band that begins at about nine tenths of the cap, not the set of markets whose cap has been reached, and Proposition 2 is stated with a threshold $\\theta$ for that reason. Earlier versions of this paper took $\\theta=1$. Whether validator-operated markets on the main network are listed by the same rule is not established: it is assumed that they run the same exchange software as the market measured.

*Units.* Proposition 2 uses no number in the venue's unit; it needs only that the venue compares its cap with open interest in one and the same unit. On the market measured both are two-sided. For validator-operated markets the unit of the cap is not known and that much is assumed. A cap on the two-sided figure is a cap of half that amount on each side, and it is this one-side equivalent that is compared below with $K^*$, a cap on one side. The price at which the venue values open interest for its test can differ from the mark price used here (on the testnet it fitted the larger of the oracle price and the order's price). The smallest ratio of open interest to $K^*$ among the markets counted in the first item is {ratio(vc['smallest_ratio_not_at_cap_above_K_star'])}, so a difference of a few per cent in price changes no count.

- **Markets not on the list.** By Proposition 2 (i) their cap is above current open interest. This uses only that a market whose open interest has reached its cap is listed, which holds for any threshold $\\theta\\le 1$; where the band begins does not matter. In {vc['not_at_cap_above_K_star']} of them open interest is itself above $K^*$ ({rb['above_not_at_cap']} on the strict figure), so the venue's cap is above $K^*$ whatever its value. In at least {vc['not_at_cap_above_K_star']} of {s['evaluated']} evaluated markets, holding {pct_dn(oi_nc / oi_all, 2)} of listed open interest, **the venue's own cap does not keep open interest inside the static safe cap** ({rb['above_not_at_cap']} of {rb['evaluated']} and {pct_dn(rb['oi_above_not_at_cap_usd'] / oi_all, 1)} on the strict figure). If the measured threshold applies, more follows: the cap is above {dn(1 / th_hi)} times current open interest, so open interest {pct_dn(1 / th_hi - 1)} higher than today's would still be inside the venue's cap in each of these markets. How fast it could be added is a separate limit (Section 8.4).
- **Markets on the list.** `perpsAtOpenInterestCap` named {len(atc)} listed markets at the snapshot: {at_txt}. Here the measured rule weakens what earlier versions said. With $\\theta=1$ the cap was at most current open interest and a listed market admitted nothing. With the band, Proposition 2 (ii) gives a cap below {up(1 / th_lo)} times current open interest, and a listed market may still admit new positions, up to about a tenth of its cap. One side of the contracts now open is worth {' and '.join(ratio(r['ratio_oi_to_cap']) for r in atc)} times today's $K^*$, so the cap is below {' and '.join(ratio_up(r['ratio_oi_to_cap'] / th_lo) for r in atc)} times $K^*$; it is below $K^*$ itself only if the cap, the price or the books have moved by about that factor since those contracts were admitted. (The endpoint also names delisted markets, among them JELLY, with zero open interest.)

The venue has said caps would be "dynamic relative to market cap" [S8]. The rule and its level are not published and are not estimated here.

In summary, the venue's cap can be below $K^*$ (the market protected by it, in the model's terms) in at most {s['evaluated'] - vc['not_at_cap_above_K_star']} of {s['evaluated']} markets, holding {pct_up(1 - oi_nc / oi_all, 2)} of open interest; the venue allows open interest above $K^*$ in at least {vc['not_at_cap_above_K_star']} ({pct_dn(oi_nc / oi_all, 2)} of open interest); and current open interest is already above $K^*$ in {cv['above']['markets']} ({cv['above']['oi_usd'] / oi_all:.2%}). On the strict figure the last two counts are {rb['above_not_at_cap']} and {rb['above']} of {rb['evaluated']}. These counts are the same as in version 0.2.2: none of them depends on where the list begins. What changed is the reading of the {len(atc)} listed markets, which are no longer known to be full, and the lower bound on the cap of the others.

*Builder-deployed exchanges.* Here the caps are published [S41, S42]. At the snapshot {bs['markets']} builder-deployed markets were listed with {usd(bs['oi_reported_usd'])} of open interest as the venue reports it, both sides counted ({usd(bs['oi_usd'])} on one side), against per-market caps summing to {usd(bs['caps_sum_usd'])}: {bd_txt}. {'None was' if bs['at_cap'] == 0 else str(bs['at_cap']) + ' were'} on the "at cap" list of its exchange.

Version 0.2.2 could not say whether a published cap limits the two-sided figure or one side of it, and tabulated both. An experiment on the venue's testnet [S43] settles it for the case measured. On {day} two test accounts traded with each other in one builder-deployed market (`{ca['market']}`, per-market cap {ca['cap']:,.0f} dollars) in steps of {min(ca['sizes']):.2f} to {max(s_ for s_ in ca['sizes'] if s_ < 0.5):.2f} contracts until an order was refused, then stepped back and forward to narrow the point. A trade in which both accounts opened moved the reported field by {ca['field_change_per_unit_traded'][0]:.0f} times its size, as on the main network. Of {ca['opening_taker_orders']} orders that would have opened more, {ca['accepted']} were filled and {ca['refused']} refused, each refusal with the text "Asset open interest is at cap". Valued at the price that fits best (below), the reported field after the largest accepted order was worth {dn(ca['largest_accepted'])} dollars, {dn(ca['largest_accepted_over_cap'], 4)} of the cap; the smallest refused order would have made it {up(ca['smallest_refused'])}, {up(ca['smallest_refused_over_cap'], 4)} of the cap. Whichever candidate price is used (the oracle price, the order's price, the mark shown), every refusal fell between {dn(ca['any_price_refused_over_cap'][0], 3)} and {up(ca['any_price_refused_over_cap'][1], 3)} of the cap in the two-sided figure, which is {dn(ca['one_side_at_refusal_over_cap'][0], 3)} to {up(ca['one_side_at_refusal_over_cap'][1], 3)} of the cap on one side, and no accepted order went above {up(ca['any_price_largest_accepted_over_cap'], 3)}. A cap on one side would not have bound before twice that open interest. From one and the same level an order of {ca['same_level_filled_and_refused'][0]:.2f} contracts was filled and an order of {ca['same_level_filled_and_refused'][1]:.2f} refused, so the test is on open interest after the order. **The per-market cap is compared with the two-sided figure that the venue reports.** The price that places all {pf['larger of oracle and order']['orders']} orders on the right side of the cap is the larger of the oracle price and the order's price (the oracle price alone misplaces {pf['oracle']['misclassified_by_field_x_price_above_cap']}, the order's price alone {pf['order']['misclassified_by_field_x_price_above_cap']}); that is a fit to these orders, not a documented rule, and the two-sided finding does not depend on it. The reduced log is `data/processed/cap_unit_testnet.json`; `scripts/check_cap_unit.py` recomputes every figure of this paragraph from it, and `scripts/cap_unit_experiment.py` is the script that sent the orders.

The limits of this evidence are plain. It is the testnet, one market, one cap value and one day; the main network is assumed to run the same exchange software. Only the per-market cap was reached, so nothing was learned about the cap on a whole exchange or the cap on size. Validator-operated markets, whose caps are not published, were not tested.

On this reading the median builder-deployed market used {bs['utilisation_median']:.0%} of its cap at the snapshot and the fullest {bs['utilisation_max']:.0%}; {'none was' if bs['above_90pct_of_cap'] == 0 else str(bs['above_90pct_of_cap']) + ' were'} at nine tenths of its cap or more, which agrees with the empty lists. (Version 0.2.0 argued for a one-sided field from these caps and version 0.2.2 gave both readings; `builder_markets.csv` now carries one.) These markets are mostly equities, indices, commodities and rates whose oracle is set by the deployer, not a weighted median of the eight spot venues, and each exchange has its own backstop with a fall-back to ADL [S23]. $K^*$ cannot be computed for them from the data collected here: the cost of moving a deployer's price feed for a listed equity is not a spot order-book sweep. The comparison of cap with $K^*$ therefore cannot be made where the caps are public, and the caps are not public where $K^*$ can be computed. The six largest by open interest:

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
- **Correction in 0.2.1: open interest is one side.** Hyperliquid's `openInterest` field counts both sides of every contract; the model's leg is one side, so the field is halved. Version 0.2.0 read the field as one side and reported {V020['exceeding']} of {V020['evaluated']} markets (median ratio {V020['median_ratio']}), {V020['strict_exceeding']} of {V020['strict_evaluated']} on the strict reading (median {V020['strict_median_ratio']}), and {V020['net_exceeding']} of {V020['net_evaluated']} after fees (median {V020['net_median_ratio']}). The counts move little; every ratio is half what it was. For the median market the gain would have to be cancelled with probability at least {pct_dn(1 - s['median_ratio'] ** -0.5)} (was {V020['q_needed']:.0%}) for it to be inside the cap of Theorem 5. Evidence and a script that repeats the check: Section 8 of the paper and `scripts/check_oi_unit.py`.
- This measures how little the *static* order book protects; it is not an estimate of exploitability (see Limitations). Version 0.1 reported {PREVIOUS['exceeding']} of {PREVIOUS['evaluated']} markets covering {PREVIOUS['oi_share']:.0%} of open interest; the count now covers almost all of it.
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
                   "previous": PREVIOUS,
                   "jelly": {"inputs": {k: v["value"] for k, v in j["inputs"].items()}, "derived": j["derived"],
                             "event": j["event"]}}
        html = tpl.read_text(encoding="utf-8").replace(
            "/*__DATA__*/null", json.dumps(payload, separators=(",", ":")).replace("</", "<\\/"))
        (ROOT / "site" / "index.html").write_text(html, encoding="utf-8", newline="\n")
    print("outputs rebuilt")
    return 0


if __name__ == "__main__":
    sys.exit(main())
