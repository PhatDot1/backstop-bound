#!/usr/bin/env python3
"""Calibration of the loss bound against the March 2025 JELLY incident.

Every input below is a publicly reported number; the source key refers to the
reference list in ``paper/backstop_bound.md`` (section "Sources"). Nothing is
fetched: the script only does the arithmetic and writes
``data/processed/jelly_calibration.json``.

    python scripts/jelly_calibration.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backstop_bound import model as M  # noqa: E402

INPUTS = {
    "entry_price": {"value": 0.0095, "source": "S8", "note": "self-trade price stated by the venue"},
    "position_usd_official": {"value": 4.0e6, "source": "S8", "note": "'4M USDC JELLY position'"},
    "vault_tokens": {"value": 392e6, "source": "S14", "note": "tokens settled for the vault, on-chain tracker quoted by press"},
    "vault_entry_price": {"value": 0.011282, "source": "S13", "note": "second-hand: press citing the venue's report"},
    "settlement_price": {"value": 0.0095, "source": "S8,S13,S14", "note": ""},
    "refund_price": {"value": 0.037555, "source": "S8", "note": "longs refunded as if settled at this price"},
    "peak_price_approx": {"value": 0.05, "source": "S13", "note": "'about $0.05' (approximate)"},
    "reported_peak_loss_low": {"value": 10e6, "source": "S17", "note": "'avoid a $10 million loss'"},
    "reported_peak_loss_mid": {"value": 12e6, "source": "S11", "note": "on-chain tracker quoted by press"},
    "reported_peak_loss_high": {"value": 13.5e6, "source": "S12", "note": ""},
    "reported_vault_settlement_gain": {"value": 703e3, "source": "S14", "note": "venue statement: 24h PnL about 700k (S7)"},
    "max_leverage": {"value": 3, "source": "S20", "note": "meta endpoint, market flagged delisted"},
    "long_notional_usd": {"value": 4.06e6, "source": "S13", "note": "the two long legs together, citing the venue's report"},
    "attacker_deposits_usd": {"value": 7.17e6, "source": "S35,S10", "note": ""},
    "attacker_withdrawals_usd": {"value": 6.26e6, "source": "S35,S10", "note": ""},
    "attacker_balance_left_usd": {"value": 0.9e6, "source": "S35,S10", "note": "left on the two long accounts"},
    "token_market_value_low_usd": {"value": 9e6, "source": "S15", "note": "'very low capitalization ($9 million)'"},
    "token_market_value_high_usd": {"value": 20e6, "source": "S14,S16", "note": "'around $20 million'"},
    "perp_fee_open": {"value": 0.00045 + 0.00015, "source": "S38", "note": "taker plus maker, today's base tier"},
    "perp_fee_close": {"value": 0.00045, "source": "S38", "note": "taker, today's base tier"},
}


def main() -> int:
    v = {k: d["value"] for k, d in INPUTS.items()}
    q, pe, p0 = v["vault_tokens"], v["vault_entry_price"], v["entry_price"]
    N = q * p0
    s_eff = pe / p0 - 1.0
    out = {"inputs": INPUTS, "derived": {}, "checks": {}}
    d = out["derived"]
    d["official_position_tokens"] = v["position_usd_official"] / p0
    d["vault_notional_at_entry_usd"] = N
    d["implied_forfeited_margin_ratio_s"] = s_eff
    d["backstop_threshold_b_for_3x"] = M.backstop_fraction(v["max_leverage"])
    d["maintenance_fraction_for_3x"] = M.maintenance_fraction(v["max_leverage"])

    def loss_at(p):
        delta = p / p0 - 1.0
        a = M.vault_loss_from_breakeven(q, p, pe)
        b = M.vault_loss(N, delta, s_eff)
        assert abs(a - b) < 1e-6 * max(a, 1.0)       # the two forms of Theorem 1 agree
        return {"price": p, "delta": delta, "model_vault_loss_usd": a}

    d["loss_at_refund_price"] = loss_at(v["refund_price"])
    d["loss_at_peak_price_approx"] = loss_at(v["peak_price_approx"])
    for key in ("low", "mid", "high"):
        L = v[f"reported_peak_loss_{key}"]
        p = pe + L / q
        d[f"price_implied_by_reported_loss_{key}"] = {"reported_loss_usd": L, "implied_price": p,
                                                      "implied_delta": p / p0 - 1.0}
    gain = q * (pe - v["settlement_price"])
    d["model_vault_gain_at_settlement_usd"] = gain
    d["vault_entry_implied_by_reported_gain"] = v["settlement_price"] + v["reported_vault_settlement_gain"] / q

    lo, hi = d["loss_at_refund_price"]["model_vault_loss_usd"], d["loss_at_peak_price_approx"]["model_vault_loss_usd"]
    c = out["checks"]
    c["model_loss_range_usd"] = [lo, hi]
    c["reported_loss_range_usd"] = [v["reported_peak_loss_low"], v["reported_peak_loss_high"]]
    c["reported_loss_inside_model_range"] = {
        key: lo <= v[f"reported_peak_loss_{key}"] <= hi for key in ("low", "mid", "high")}
    c["shortfall_of_lowest_report_vs_model_low"] = 1.0 - v["reported_peak_loss_low"] / lo
    c["settlement_gain_model_vs_reported"] = [gain, v["reported_vault_settlement_gain"]]

    # Profitability side: what oracle depth would have made the push unprofitable?
    mid = d["price_implied_by_reported_loss_mid"]
    d["break_even_depth_coefficient_usd"] = {
        "at_delta": mid["implied_delta"],
        "D_break_even": v["reported_peak_loss_mid"] / mid["implied_delta"] ** 2,
        "note": "linear-book extrapolation over a move of several hundred percent: an estimate only",
    }
    d["depth_needed_for_safe_cap_usd"] = {
        "with_s_equal_backstop_threshold": N / (4 * d["backstop_threshold_b_for_3x"]),
        "with_s_equal_implied": N / (4 * s_eff),
        "note": "D such that K* = 4 s D equals the vault's entry notional",
    }
    # ---- cost and profit side, from the venue's own public history (jelly_event.json) ----
    ev_path = ROOT / "data" / "processed" / "jelly_event.json"
    if ev_path.exists():
        ev = json.loads(ev_path.read_text())
        e = out["event"] = {}
        opened = ev["opening_minute"]["tokens_traded"]
        e["opening_tokens"] = opened
        e["opening_notional_usd"] = opened * p0
        e["tokens_traded_in_takeover_minute"] = ev["liquidation_minute"]["tokens_traded"]
        e["opening_less_takeover_minute_tokens"] = opened - ev["liquidation_minute"]["tokens_traded"]
        e["takeover_minute_share_of_opening"] = ev["liquidation_minute"]["tokens_traded"] / opened
        e["tokens_traded_after_takeover"] = ev["tokens_traded_from_takeover_to_last_trade"]
        e["tokens_traded_after_takeover_over_vault_position"] = ev["tokens_traded_from_takeover_to_last_trade"] / q
        peak, last = ev["peak"]["high"], ev["last_trade"]["price"]
        e["peak_price"], e["last_price"] = peak, last
        e["delta_peak"], e["delta_last"] = peak / p0 - 1.0, last / p0 - 1.0
        e["model_vault_loss_at_peak_usd"] = M.vault_loss_from_breakeven(q, peak, pe)
        e["model_vault_loss_at_last_usd"] = M.vault_loss_from_breakeven(q, last, pe)
        e["minutes_opening_to_takeover"] = ev["minutes_opening_to_takeover"]
        e["minutes_takeover_to_peak"] = ev["minutes_takeover_to_peak"]
        dl, dp = e["delta_last"], e["delta_peak"]
        forfeited = q * (pe - p0)                                 # what the vault kept at settlement
        hourly = ev["funding_hourly_2025_03_26"]
        f_open = sum(hourly[h] for h in ("13:00", "14:00", "15:00"))   # prints while the market traded; > 0: longs pay
        f_late = hourly["16:00"]                                       # print after the last trade and the delisting notice
        e["funding_rate_sum_13_to_15"] = f_open
        e["funding_rate_16"] = f_late
        e["funding_max_abs_hourly_rate"] = ev["funding_max_abs_hourly"]
        e["forfeited_margin_usd"] = forfeited

        # The winning legs are sized two ways: the long notional reported by the press (high)
        # and the tokens the vault finally held (low). The reports do not reconcile exactly.
        def side(NL):
            gain = NL * dl
            f_o = v["perp_fee_open"] * NL                                           # opening both legs
            f_c = v["perp_fee_close"] * NL * (1 + dl)                               # closing the winning legs
            fund = f_open * NL * (1 + dl)
            net = gain - forfeited - f_o - f_c - fund
            # Theorem 5 with zero spot cost: (1 - q) (gain - closing fee) = forfeited + opening fees + funding
            q_be = 1.0 - (forfeited + f_o + fund) / (gain - f_c)
            return {"notional_usd": NL, "gain_at_last_usd": gain, "gain_at_peak_usd": NL * dp, "perp_fees_usd": f_o + f_c,
                    "funding_paid_usd": fund, "funding_16h_print_usd": f_late * NL * (1 + dl),
                    "paper_gain_before_spot_cost_usd": net, "break_even_cancellation_probability_no_spot_cost": q_be}
        lo, hi = side(q * p0), side(v["long_notional_usd"])
        e["winning_legs_low"], e["winning_legs_high"] = lo, hi
        e["paper_gain_before_spot_cost_usd"] = [lo["paper_gain_before_spot_cost_usd"], hi["paper_gain_before_spot_cost_usd"]]
        # Constant-product pool: marking the tokens bought at the old price, moving the price by a
        # factor r costs y0 * (sqrt(r) + 1/sqrt(r) - 2), y0 the quote-side reserve. The factor is
        # taken at the last trade and at the highest trade; r is read from perpetual trade prices.
        def amm(r):
            return r ** 0.5 + r ** -0.5 - 2.0
        e["amm_cost_factor_last"], e["amm_cost_factor_peak"] = amm(1.0 + dl), amm(1.0 + dp)
        # reserve above which the cost exceeds the paper gain: smallest (low gain, peak factor) to largest
        e["break_even_quote_reserve_usd"] = [lo["paper_gain_before_spot_cost_usd"] / amm(1.0 + dp),
                                             hi["paper_gain_before_spot_cost_usd"] / amm(1.0 + dl)]
        e["break_even_reserve_over_market_value"] = [e["break_even_quote_reserve_usd"][0] / v["token_market_value_high_usd"],
                                                     e["break_even_quote_reserve_usd"][1] / v["token_market_value_low_usd"]]
        e["break_even_linear_depth_usd"] = [lo["paper_gain_before_spot_cost_usd"] / (dp * dp),
                                            hi["paper_gain_before_spot_cost_usd"] / (dl * dl)]
        e["realised_venue_result_usd"] = [-(v["attacker_deposits_usd"] - v["attacker_withdrawals_usd"]),
                                          -(v["attacker_deposits_usd"] - v["attacker_withdrawals_usd"]
                                            - v["attacker_balance_left_usd"])]
        e["break_even_cancellation_probability_no_spot_cost"] = [lo["break_even_cancellation_probability_no_spot_cost"],
                                                                 hi["break_even_cancellation_probability_no_spot_cost"]]
        e["oi_over_market_value_at_event"] = [e["opening_notional_usd"] / v["token_market_value_high_usd"],
                                              e["opening_notional_usd"] / v["token_market_value_low_usd"]]
    path = ROOT / "data" / "processed" / "jelly_calibration.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=1))
    print(json.dumps({"derived": d, "checks": c, "event": out.get("event")}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
