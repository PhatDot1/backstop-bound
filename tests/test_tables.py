"""Pin the headline figures quoted in the paper, README and web page to the
stored derived tables. If a table is regenerated from a new snapshot these
tests fail until the text is rebuilt and the pins are updated on purpose."""
import csv
import statistics
import json
import re
from pathlib import Path

import pytest

from backstop_bound import model

ROOT = Path(__file__).resolve().parents[1]
PROC = ROOT / "data" / "processed"
T = json.loads((PROC / "latest.json").read_text())
J = json.loads((PROC / "jelly_calibration.json").read_text())
ROWS = T["hyperliquid"]
EV = [r for r in ROWS if r.get("ratio_oi_to_cap") is not None]


def test_snapshot_identity():
    assert T["snapshot_id"] == "20261214T221248Z"
    assert T["snapshot_complete"] is True
    assert (ROOT / "data" / "manifests" / f"{T['snapshot_id']}.sha256.csv").exists()


def test_headline_counts():
    assert len(ROWS) == 179 and len(EV) == 178
    assert sum(r["ratio_oi_to_cap"] > 1 for r in EV) == 176
    assert T["summary"]["exceeding"] == 176 and T["summary"]["evaluated"] == 178
    assert T["summary"]["median_ratio"] == pytest.approx(statistics.median(r["ratio_oi_to_cap"] for r in EV))
    assert T["summary"]["median_ratio"] == pytest.approx(40.9, abs=0.05)
    assert T["summary_all_venues"]["exceeding"] == 111
    assert T["summary_all_venues"]["evaluated"] == 124
    assert T["summary_all_venues"]["median_ratio"] == pytest.approx(4.71, abs=0.005)


def test_coverage_of_open_interest():
    cv = T["coverage"]
    total = sum(r["oi_usd"] for r in ROWS)
    assert cv["oi_listed_usd"] == pytest.approx(total)
    assert cv["above"]["markets"] == 176
    assert cv["above"]["oi_usd"] / total == pytest.approx(0.9999, abs=5e-5)
    assert [r["coin"] for r in EV if r["classification"] == "below_on_range"] == ["NXPC", "ACE"]
    assert [r["coin"] for r in EV if r["classification"] == "undetermined"] == []
    assert [r["coin"] for r in ROWS if r.get("ratio_oi_to_cap") is None] == ["BIGTIME"]


def test_strict_majority_with_unobserved_weight():
    rb = T["coverage"]["robust"]
    have = [r for r in EV if r.get("robust")]
    assert (rb["above"], rb["evaluated"]) == (171, 174) == (sum(r["robust"]["ratio_oi_to_cap"] > 1 for r in have), len(have))
    assert rb["median_ratio"] == pytest.approx(21.5, abs=0.05)
    assert rb["above_not_at_cap"] == 169
    assert sorted(r["coin"] for r in EV if not r.get("robust")) == ["HYPE", "MOVE", "PURR", "REZ"]
    for r in have:      # requiring more weight can only raise the cap
        assert r["robust"]["cap"] >= r["majority"]["cap"] * (1 - 1e-9)
    assert T["coverage"]["set_at_exactly_half"]["markets"] == 77


def test_initial_margin_variant():
    si = T["coverage"]["s_initial"]
    assert (si["above"], si["evaluated"]) == (174, 175)
    assert si["median_ratio"] == pytest.approx(26.0, abs=0.05)
    for r in EV:
        if r.get("s_initial"):
            assert r["s_initial"]["cap"] >= r["majority"]["cap"] * (1 - 1e-9)


def test_open_interest_is_one_side_of_the_reported_field():
    """The venue's field counts both sides (scripts/check_oi_unit.py); the model's leg is one side."""
    assert T["assumptions"]["oi_field_sides"] == 2.0
    for r in ROWS:
        assert r["oi_usd"] == pytest.approx(r["oi_reported_usd"] / 2.0)
    cv = T["coverage"]
    assert cv["oi_reported_listed_usd"] == pytest.approx(2.0 * cv["oi_listed_usd"])
    assert cv["oi_reported_listed_usd"] == pytest.approx(5670.7e6, rel=1e-5)      # the field, as in version 0.2.0
    assert cv["oi_listed_usd"] == pytest.approx(2835.4e6, rel=2e-5)
    for r in EV:
        assert r["ratio_oi_to_cap"] == pytest.approx(r["oi_usd"] / r["K_star"])
    with open(PROC / T["snapshot_id"] / "hyperliquid_markets.csv", newline="") as f:
        for row in csv.DictReader(f):
            assert float(row["oi_usd"]) == pytest.approx(float(row["oi_reported_both_sides_usd"]) / 2.0, abs=0.011)


def unit_sentence(u):
    ex = list(u["exchanges"].values())
    return (f"the stored runs ({len(u['runs'])} runs, {u['poll_seconds_total']:.0f} seconds of polling) found "
            f"{u['all']['changes']} isolated changes, of which {u['all']['twice_size']} were exactly twice the traded "
            f"size ({ex[0]['twice_size']} on validator-operated markets, {ex[1]['twice_size']} on a builder-deployed "
            f"exchange), {u['all']['between_size_and_twice']} between once and twice, and none above twice")


def test_stored_unit_check_of_the_hyperliquid_field():
    u = json.loads((PROC / "oi_unit_check.json").read_text(encoding="utf-8"))
    a = u["all"]
    assert a["above_twice_size"] == 0 and a["reading"] == "both sides"
    assert a["twice_size"] + a["between_size_and_twice"] > 50              # impossible for a one-sided field
    assert all(x["reading"] == "both sides" for x in u["exchanges"].values())
    assert a["changes"] == sum(x["changes"] for r in u["runs"] for x in r["exchanges"].values())
    assert unit_sentence(u) in (ROOT / "DATA.md").read_text(encoding="utf-8")      # DATA.md quotes it by hand
    paper = (ROOT / "paper" / "backstop_bound.md").read_text(encoding="utf-8")
    assert f"{a['twice_size'] + a['between_size_and_twice']} of {a['changes']} isolated changes were larger" in paper
    assert "84 isolated" not in paper and "1,980" not in paper             # counts this repository cannot reproduce


def test_stored_unit_check_of_the_lighter_field():
    u = json.loads((PROC / "oi_unit_check_lighter.json").read_text(encoding="utf-8"))
    assert u["reading"] == "one side" and u["ratio_two"] == 0 and u["other"] == 0
    assert u["ratio_one"] == u["changes"] >= 5
    assert "lighter_summary_half" not in T and all("ratio_half_oi_to_cap_proxy" not in r for r in T["lighter"])
    assert (T["lighter_summary"]["exceeding"], T["lighter_summary"]["evaluated"]) == (93, 98)
    paper = (ROOT / "paper" / "backstop_bound.md").read_text(encoding="utf-8")
    assert f"in {u['ratio_one']} of {u['changes']} usable intervals" in paper


def test_no_table_of_the_older_snapshot_is_tracked():
    assert not (PROC / "20261214T163430Z").exists()
    assert (ROOT / "data" / "manifests" / "20261214T163430Z.sha256.csv").exists()


def test_classification_is_consistent_with_the_bounds():
    for r in EV:
        m = r["majority"]
        if m["cap_lower_on_range"] is None:      # Hyperliquid-spot oracles: upper bound only
            assert r["classification"] == "above" and r["oi_usd"] > m["cap"]
            continue
        assert m["cap_lower_on_range"] <= m["cap"] * (1 + 1e-9)
        if r["classification"] == "above":
            assert r["oi_usd"] > m["cap"]
        elif r["classification"] == "below_on_range":
            assert r["oi_usd"] <= m["cap_lower_on_range"]
        else:
            assert m["cap_lower_on_range"] < r["oi_usd"] <= m["cap"]


def test_net_of_fees_and_top_tier():
    n = T["net_of_fees"]
    assert (n["exceeding"], n["evaluated"]) == (176, 178)
    assert n["median_ratio"] == pytest.approx(37.8, abs=0.05)
    assert n["fees"] == {"perp_taker": 0.00045, "perp_maker": 0.00015, "spot": 0.0010,
                         "funding_cap_per_hour": 0.005, "hold_hours": 1.0}
    for r in EV:   # costs can only raise the cap
        assert r["net"]["cap"] >= r["majority"]["cap"] * (1 - 1e-9)
    tt = T["top_tier"]
    assert (tt["exceeding_at_top_tier"], tt["markets_with_tiers"]) == (33, 33)


def test_venue_caps():
    vc = T["venue_caps"]
    at = [r["coin"] for r in ROWS if r["at_oi_cap"]]
    assert sorted(at) == ["HMSTR", "SAGA"]
    # Proposition 2 (i): not on the 'at cap' list and OI above K*  =>  venue cap above K*,
    # whatever the threshold at which the list begins
    assert sum(1 for r in EV if not r["at_oi_cap"] and r["ratio_oi_to_cap"] > 1) == 174
    assert vc["not_at_cap_above_K_star"] == 174 and vc["at_cap_above_K_star"] == 2
    # no market-value figure of any kind is stored
    assert set(vc) == {"at_cap", "markets", "not_at_cap_above_K_star", "at_cap_above_K_star",
                       "smallest_ratio_not_at_cap_above_K_star"}
    # the price the venue uses in its test may differ from the mark by a few per cent: no count is near 1
    assert vc["smallest_ratio_not_at_cap_above_K_star"] == pytest.approx(2.49, abs=0.005)
    assert all(not any("market_value" in k for k in r) for r in ROWS + vc["at_cap"])


def test_builder_exchanges():
    bs = T["builder_summary"]
    assert bs["markets"] == 192 and bs["at_cap"] == 0
    assert bs["oi_reported_usd"] == pytest.approx(4.26e9, rel=2e-3)
    assert bs["oi_usd"] == pytest.approx(bs["oi_reported_usd"] / 2)
    assert bs["caps_sum_usd"] == pytest.approx(20.027e9, rel=1e-6)
    # a published cap limits the reported two-sided figure (tests/test_cap_unit.py): one reading
    assert bs["utilisation_max"] == pytest.approx(0.717, abs=1e-3)
    assert bs["utilisation_median"] == pytest.approx(0.046, abs=1e-3)
    assert bs["above_cap"] == 0 == bs["above_90pct_of_cap"]
    assert "cap_counts_one_side" not in bs and "cap_counts_both_sides" not in bs
    for r in T["builder"]:
        assert r["oi_usd"] == pytest.approx(r["oi_reported_usd"] / 2)
        assert "oi_one_side_over_cap" not in r
        if r["oi_cap_usd"]:
            assert r["oi_over_cap"] == pytest.approx(r["oi_reported_usd"] / r["oi_cap_usd"])
    with open(PROC / T["snapshot_id"] / "builder_markets.csv", newline="") as f:
        assert sum(1 for _ in csv.DictReader(f)) == 192


def test_csv_matches_json():
    with open(PROC / T["snapshot_id"] / "hyperliquid_markets.csv", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == len(ROWS)
    assert sum(1 for r in rows if r["classification"] == "above") == 176


def test_jelly_event_figures():
    e = J["event"]
    assert e["opening_tokens"] == 430763868
    assert e["tokens_traded_in_takeover_minute"] == 33615065
    assert e["peak_price"] == 0.051695 and e["last_price"] == 0.037555
    assert e["model_vault_loss_at_peak_usd"] == pytest.approx(392e6 * (0.051695 - 0.011282))
    lo, hi = e["paper_gain_before_spot_cost_usd"]
    assert lo == pytest.approx(10.29e6, rel=1e-3) and hi == pytest.approx(11.28e6, rel=1e-3)
    assert e["funding_rate_sum_13_to_15"] > 0 > e["funding_rate_16"]
    y_lo, y_hi = e["break_even_quote_reserve_usd"]
    assert y_lo == pytest.approx(13.51e6, rel=1e-3) and y_hi == pytest.approx(22.96e6, rel=1e-3)
    # break-even cancellation probability is Theorem 5 with zero spot cost: check it against the model
    for side in (e["winning_legs_low"], e["winning_legs_high"]):
        N, q = side["notional_usd"], side["break_even_cancellation_probability_no_spot_cost"]
        d = e["delta_last"]
        f_c = J["inputs"]["perp_fee_close"]["value"]
        f_o = J["inputs"]["perp_fee_open"]["value"]
        psi = e["funding_rate_sum_13_to_15"]
        alpha, sigma = model.gain_coefficients(e["forfeited_margin_usd"] / N, q, f_o, f_c, psi)
        assert alpha * d - sigma == pytest.approx(0.0, abs=1e-9)
        assert 0.93 < q < 0.95


def test_intervention_probability_quoted_for_the_median_market():
    q = model.intervention_probability_needed(T["summary"]["median_ratio"])
    assert q == pytest.approx(0.84, abs=0.005)
    assert model.intervention_probability_needed(T["coverage"]["robust"]["median_ratio"]) == pytest.approx(0.78, abs=0.005)


@pytest.mark.parametrize("path", ["paper/backstop_bound.md", "README.md", "site/index.html"])
def test_text_quotes_the_stored_headline(path):
    text = (ROOT / path).read_text(encoding="utf-8")
    assert re.search(r"176 of (the )?178", text) or '"exceeding":176,"not_evaluated"' in text.replace(" ", "")
    assert "160 of 161 evaluable" not in text


def test_abstract_matches_tables():
    src = (ROOT / "paper" / "backstop_bound.src.md").read_text(encoding="utf-8")
    abstract = src.split("## Abstract")[1].split("## 1.")[0]
    assert "176 of the 178" in abstract and "at least 174 of the 178" in abstract and "171 of 174" in abstract
    assert "from about 41 to about 22" in abstract
    assert round(T["summary"]["median_ratio"]) == 41 and round(T["coverage"]["robust"]["median_ratio"]) == 22
    assert T["coverage"]["above"]["oi_usd"] / T["coverage"]["oi_listed_usd"] > 0.999
