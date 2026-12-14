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
    path = ROOT / "data" / "processed" / "jelly_calibration.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=1))
    print(json.dumps({"derived": d, "checks": c}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
