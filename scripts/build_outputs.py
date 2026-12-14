#!/usr/bin/env python3
"""Regenerate every document that quotes computed numbers.

Reads ``data/processed/latest.json`` (from ``compute_table.py``),
``data/processed/jelly_calibration.json`` (from ``jelly_calibration.py``) and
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
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import md_to_tex  # noqa: E402

PROC = ROOT / "data" / "processed"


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

- **Order of magnitude.** Between the refund price and the approximate peak the formula gives a loss of {usd(lr['model_vault_loss_usd'])} to {usd(lp['model_vault_loss_usd'])}. The reported peak figures are 10M, 12M and 13.5M. The two larger figures fall inside the model's range and correspond to prices of {mid['implied_price']:.4f} and {hi['implied_price']:.4f}, both between the refund price and the reported peak; the rounded 10M figure sits {(1 - i['reported_peak_loss_low'] / lr['model_vault_loss_usd']) * 100:.0f} % below the lower end.
- **Sign and size at settlement.** Settling at {i['settlement_price']} gives the vault a gain of {usd(d['model_vault_gain_at_settlement_usd'])}, against the venue's "about 700k" and the tracker's 703k. Conversely, the tracker's 703k implies an entry price of {d['vault_entry_implied_by_reported_gain']:.6f}, within 0.1 % of the {pe} reported separately.
- **The margin ratio.** The implied $s$ of {d['implied_forfeited_margin_ratio_s']:.3f} lies between the backstop threshold for a 3x market, $b$ = {d['backstop_threshold_b_for_3x']:.3f}, and the initial margin at maximum leverage, {1 / i['max_leverage']:.3f}. It is close to the 20 % margin ratio on transfers that the venue had announced two weeks earlier [S9]. This is consistent with margin having been withdrawn down to that floor before the push, as the press reported, but does not prove it.
- **What depth would have been needed.** *Estimate, extrapolating a linear book over a move of several hundred percent.* A loss of 12M at $\\delta$ = {be['at_delta']:.2f} exceeds the cost of the push if $D$ < {usd(be['D_break_even'])}, that is if the venues carrying half the oracle weight held less than about {usd(be['D_break_even'] * 0.01)} of asks per 1 % of price. For the inherited position to have been inside the safe cap $4sD$, $D$ would have had to be at least {usd(need['with_s_equal_backstop_threshold'])} with $s=b$, or {usd(need['with_s_equal_implied'])} with the implied $s$: roughly {usd(need['with_s_equal_implied'] * 0.01)} to {usd(need['with_s_equal_backstop_threshold'] * 0.01)} of asks per 1 %.
"""
    return txt


def market_row(r) -> str:
    m, av = r.get("majority") or {}, r.get("all_venues") or {}
    flag = "edge" if m.get("minimum_at_edge") else ""
    return (f"| {r['coin']} | {r['max_leverage']:.0f} | {usd(r['oi_usd'])} | {usd(m.get('cap'))} | "
            f"{m.get('delta', 0):.2f} | {m.get('route', '')} | {ratio(r.get('ratio_oi_to_cap'))} | "
            f"{ratio(r.get('ratio_oi_to_cap_all_venues'))} | {len(r['venues_used'])} | {flag} |")


def snapshot_block(t) -> str:
    s, sa, ls = t["summary"], t["summary_all_venues"], t["lighter_summary"]
    ev = [r for r in t["hyperliquid"] if r.get("ratio_oi_to_cap") is not None]
    head = ("<!-- cols: 0.11 0.06 0.10 0.10 0.09 0.11 0.12 0.12 0.09 0.08 -->\n"
            "| Market | $L_{\\max}$ | Open interest | $K^*$ | Push at min. | Route | "
            "OI / $K^*$ | OI / $K^*$, all venues | Venues | Note |\n|---|---|---|---|---|---|---|---|---|---|")
    by_oi = sorted(ev, key=lambda r: -r["oi_usd"])[:10]
    top = ev[:10]
    low = sorted(ev, key=lambda r: r["ratio_oi_to_cap"])[:8]
    edge = sum(1 for r in ev if r["majority"]["minimum_at_edge"])
    status = "\n".join(f"- {k}: {v}" for k, v in sorted(t["status_counts"].items(), key=lambda kv: -kv[1]))
    lev = [r for r in t["lighter"] if r.get("ratio_oi_to_cap_proxy") is not None]
    cos = sorted(r["closeout_margin"] for r in t["lighter"])
    strategies = sorted({r["strategy_index"] for r in t["lighter"] if r["strategy_index"] is not None})
    complete = "complete" if t["snapshot_complete"] else "INCOMPLETE (some books were not fetched)"
    not_ev = sorted((r for r in t["hyperliquid"] if r.get("ratio_oi_to_cap") is None), key=lambda r: -r["oi_usd"])
    oi_all = sum(r["oi_usd"] for r in t["hyperliquid"])
    oi_ev = sum(r["oi_usd"] for r in ev)
    below = sum(1 for r in ev if r["ratio_oi_to_cap"] <= 1)
    big_missing = ", ".join(f"{r['coin']} ({usd(r['oi_usd'])})" for r in not_ev[:6])
    return f"""
**Data.** Snapshot `{t['snapshot_id']}` ({complete}). Venue-level data were fetched at {ts(t['venue_level_fetched_at_utc'])}; all order books were fetched between {ts(t['window_start_utc'])} and {ts(t['window_end_utc'])}. The books were therefore not captured at one instant. The raw responses are not redistributed (see `DATA.md`); the snapshot is identified by the file list and SHA-256 hashes in `data/manifests/{t['snapshot_id']}.sha256.csv`, and the table was produced from it by `scripts/compute_table.py`.

**Method.** For each of the {s['markets']} listed Hyperliquid perpetual markets: $s = 1/(3L_{{\\max}})$ and $w=\\max(1/L_{{\\max}},0.1)$ from the `meta` endpoint; open interest (one side, at mark) from `metaAndAssetCtxs`; $C(\\delta)$ from the stored spot books of the eight external venues named in the oracle documentation [S4], with the documented weights, using the cheapest set of venues holding at least half the weight; $K^*$ by the numerical procedure of Section 5.3 on a grid of {t['assumptions']['delta_grid']}, using only pushes whose cost the visible books determine exactly. A second figure requires *all* venues to be moved. A venue is dropped for a market if its mid price differs from the Hyperliquid oracle by more than 5 %.

**Headline.** At the snapshot, open interest exceeded the static safe cap $K^*$ in **{s['exceeding']} of the {s['evaluated']} markets that could be evaluated** ({s['not_evaluated']} of {s['markets']} could not). The median ratio of open interest to $K^*$ was {ratio(s['median_ratio'])} (smallest {ratio(s['min_ratio'])}, largest {ratio(s['max_ratio'])}). Requiring every venue to be moved, {sa['exceeding']} of {sa['evaluated']} evaluable markets still exceeded the cap (median ratio {ratio(sa['median_ratio'])}). In {edge} of the {s['evaluated']} evaluated markets the minimum lies at the edge of the visible book range, so the true static cap may be lower still.

**Coverage.** The evaluated markets hold {usd(oi_ev)} of the {usd(oi_all)} of open interest listed ({oi_ev / oi_all:.0%}). Most of the markets that could not be evaluated are the deepest ones, for which public endpoints return too few price levels to cover a push as large as the backstop threshold; two (HYPE and PURR) are set aside because their oracle is documented as based on Hyperliquid's own spot market [S4, S21]. The largest markets not evaluated are {big_missing}. Nothing is claimed about them.

**How to read this.** It does *not* say that these markets can be profitably manipulated. It says that the resting depth of the oracle venues, taken alone and with no credit for replenishment, arbitrage, the median construction of the mark price or the venue's own controls, is too small to make current open interest safe by Theorem 3 in all but {below} of the evaluated markets, by a factor of {ratio(s['median_ratio'])} at the median. In other words the static order book is not what protects these markets. The ratio is best read as a *required resilience multiple*: the factor by which the real cost of holding the oracle away from fair value must exceed the static sweep cost for an actor controlling a leg as large as the whole open interest to have no profitable push; by Corollary 4 it is also the largest damage per dollar of static cost. It is useful for ranking markets and for sizing isolation buckets, not as an estimate of exploitability. Section 11 lists the reasons the static cost is a severe underestimate for actively arbitraged assets.

Ten largest evaluated markets by open interest (USD; "Push at min." is the $\\delta$ at which $C/\\varphi$ is smallest):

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

The full table, including the per-route caps, the closed-form value $4s\\hat D$ with $\\hat D$ read at $\\delta=2s$, the venues used and excluded, and the depth of the perpetual's own book within $s$ of the mid, is in `data/processed/{t['snapshot_id']}/hyperliquid_markets.csv` and on the web page.

**Lighter.** The public market-details endpoint [S28], fetched at {ts(t['lighter_fetched_at_utc']) if t['lighter_fetched_at_utc'] else 'n/a'}, listed {ls['markets']} active perpetual markets assigned to {len(strategies)} distinct strategy indices, with close-out margin fractions between {cos[0]:.3f} and {cos[-1]:.3f} (median {cos[len(cos) // 2]:.3f}). With $s$ equal to the close-out fraction the linear cap is $4sD$, so $K^*/D$ ranges from {4 * cos[0]:.3f} to {4 * cos[-1]:.2f}. The collateral allocated to each strategy is not published in the sources found, so Theorem 4 could not be evaluated numerically. As a proxy only, applying the same spot books to the {ls['evaluated']} Lighter markets whose ticker matches an evaluated Hyperliquid market (which assumes, without verification, that Lighter's index providers draw on the same venues), reported open interest exceeded the proxy cap in {ls['exceeding']} of {ls['evaluated']} (median ratio {ratio(ls['median_ratio'])}). Lighter's per-order book endpoint was deliberately not used because its responses contain account identifiers.
"""


def tests_block() -> str:
    p = PROC / "pytest_summary.txt"
    if not p.exists():
        return "Test output not recorded; run `pytest` and `scripts/build_outputs.py`."
    lines = [ln for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()]
    return "Output of the test run recorded with this version (`data/processed/pytest_summary.txt`):\n\n```\n" + \
        "\n".join(lines[-6:]) + "\n```"


def readme_block(t, j) -> str:
    s, sa = t["summary"], t["summary_all_venues"]
    d = j["derived"]
    oi_all = sum(r["oi_usd"] for r in t["hyperliquid"])
    oi_ev = sum(r["oi_usd"] for r in t["hyperliquid"] if r.get("ratio_oi_to_cap") is not None)
    return f"""
- **Calibration (March 2025 incident).** Inherited position {j['inputs']['vault_tokens']['value'] / 1e6:.0f}M tokens, break-even {j['inputs']['vault_entry_price']['value']}: the loss formula gives {usd(d['loss_at_refund_price']['model_vault_loss_usd'])} at the refund price and {usd(d['loss_at_peak_price_approx']['model_vault_loss_usd'])} at the approximate peak, against reported peak losses of 10M to 13.5M; at the settlement price it gives +{usd(d['model_vault_gain_at_settlement_usd'])} against a reported +700k.
- **Snapshot `{t['snapshot_id']}`** (books fetched {ts(t['window_start_utc'])} to {ts(t['window_end_utc'])}). Open interest exceeded the static safe cap in {s['exceeding']} of {s['evaluated']} evaluable Hyperliquid markets ({s['not_evaluated']} of {s['markets']} not evaluable); median ratio {ratio(s['median_ratio'])}. Requiring all oracle venues to be moved: {sa['exceeding']} of {sa['evaluated']}, median ratio {ratio(sa['median_ratio'])}. The evaluable markets hold {oi_ev / oi_all:.0%} of listed open interest ({usd(oi_ev)} of {usd(oi_all)}); the deepest markets, including BTC and ETH, could not be evaluated from public book snapshots. This measures how little the *static* order book protects; it is not an estimate of exploitability (see Limitations).
"""


def main() -> int:
    t = json.loads((PROC / "latest.json").read_text())
    j = json.loads((PROC / "jelly_calibration.json").read_text())

    src = (ROOT / "paper" / "backstop_bound.src.md").read_text(encoding="utf-8")
    md = fill(src, "JELLY", jelly_block(j))
    md = fill(md, "SNAPSHOT", snapshot_block(t))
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
                         "v": len(r["venues_used"]), "st": r["status"]})
        payload = {"snapshot_id": t["snapshot_id"], "complete": t["snapshot_complete"],
                   "venue_time": ts(t["venue_level_fetched_at_utc"]),
                   "window": [ts(t["window_start_utc"]), ts(t["window_end_utc"])],
                   "summary": t["summary"], "summary_all": t["summary_all_venues"],
                   "status_counts": t["status_counts"], "markets": slim,
                   "oi_all": sum(r["oi_usd"] for r in t["hyperliquid"]),
                   "oi_evaluated": sum(r["oi_usd"] for r in t["hyperliquid"]
                                       if r.get("ratio_oi_to_cap") is not None),
                   "jelly": {"inputs": {k: v["value"] for k, v in j["inputs"].items()}, "derived": j["derived"]}}
        html = tpl.read_text(encoding="utf-8").replace(
            "/*__DATA__*/null", json.dumps(payload, separators=(",", ":")).replace("</", "<\\/"))
        (ROOT / "site" / "index.html").write_text(html, encoding="utf-8", newline="\n")
    print("outputs rebuilt")
    return 0


if __name__ == "__main__":
    sys.exit(main())
