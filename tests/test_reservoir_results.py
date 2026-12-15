"""Pin the figures of Section 7.2 (a year of backstop liquidations) to the
stored results of scripts/reservoir, and check their internal arithmetic."""
import csv
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
D = ROOT / "data" / "processed" / "reservoir"
R = json.loads((D / "results.json").read_text(encoding="utf-8"))
C = json.loads((D / "classes.json").read_text(encoding="utf-8"))
PAPER = (ROOT / "paper" / "backstop_bound.md").read_text(encoding="utf-8")
SEC = PAPER[PAPER.index("### 7.2"):PAPER.index("## 8. Snapshot")]
ABSTRACT = PAPER[PAPER.index("## Abstract"):PAPER.index("## 1. Background")]


def table(name):
    with open(D / name, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


ALL = table("episodes.csv")
EP = [e for e in ALL if e["dex"] == "hyperliquid"]


def test_census_adds_up():
    cb, ce = R["census_by_class"], R["census"]
    assert sum(v["all"]["events"] for v in cb.values()) == ce["all"]["events"] == 30349
    assert sum(v["all"]["notional_usd"] for v in cb.values()) == pytest.approx(ce["all"]["notional_usd"])
    assert ce["all"]["notional_usd"] == pytest.approx(5.2935e9, rel=1e-3)
    assert ce["all"]["markets"] == 286 and len(ce["by_venue"]) == 9
    assert cb["vault_takeover"]["all"]["events"] == 22066
    assert cb["vault_takeover"]["fills_window"]["events"] == 1897
    assert cb["adl_settled"]["all"]["events"] == 3580
    assert cb["vault_position_deleveraged"]["all"]["events"] == 902
    assert cb["builder_liquidator_takeover"]["all"]["events"] == 1770
    assert cb["builder_adl_settled"]["all"]["events"] == 2031
    top = ce["top_days_by_notional"][0]
    assert top["day"] == "2025-10-10" and top["share"] == pytest.approx(0.828, abs=0.001)


def test_who_is_on_the_other_side():
    o = R["other_side"]
    assert len(o["vault_set_validator_operated"]) == 4
    listed = set(json.loads((D / "vault_addresses.json").read_text(encoding="utf-8"))["child_addresses"])
    assert set(o["vault_set_validator_operated"]) <= listed
    assert o["validator_operated_other_accounts"] == 0
    assert o["vault_set_share_of_listed_child_vault_notional"] == pytest.approx(1.0, abs=1e-4)
    for k, v in o["by_venue_and_kind"].items():
        if k.endswith("| adl"):
            assert v["reducing_fills"] == v["fills"]        # an auto-deleveraged trader is always being closed


def test_the_day_of_10_october_2025():
    d = R["day_2025_10_10_vault"]
    k = d["by_kind"]
    assert d["addresses"] == 2
    assert k["takeover"]["usd"] == pytest.approx(2.256e9, rel=1e-3)
    assert k["own_position_deleveraged"]["usd"] == pytest.approx(1.999e9, rel=1e-3)
    assert d["realised_result_usd"] == pytest.approx(48.73e6, rel=1e-3)
    assert d["realised_result_usd"] == pytest.approx(sum(x["realized_pnl_usd"] - x["fees_usd"] for x in k.values()))
    assert k["takeover"]["fills"] == R["census_by_class"]["vault_takeover"]["day_2025_10_10"]["fills"]


def test_transfer_price_prediction_failed():
    t = R["T1"]
    assert t["passed"] is False
    assert t["share_nonnegative"] == pytest.approx(0.770, abs=0.001)
    v = t["by_class"]["vault_takeover"]
    assert v["share_nonnegative"] == pytest.approx(0.968, abs=0.001)
    assert v["share_isolated_within_1_05_b"] == pytest.approx(0.899, abs=0.001)
    assert "96.8 %" in ABSTRACT


def test_vault_result_and_episodes():
    v = R["vault"]["validator_operated"]
    c = v["closed"]
    assert v["closed_episodes"] == len(EP) == 94 and v["open_when_data_end"] == 0 and v["started_from_a_position"] == 0
    assert v["fills_that_open_without_a_takeover"] == 0
    assert c["takeovers"] == 1897 == sum(int(e["takeovers"]) for e in EP)
    assert c["notional_usd"] == pytest.approx(439.88e6, rel=1e-4)
    assert c["result_usd"] == pytest.approx(sum(float(e["result_usd"]) for e in EP), abs=1.0)
    assert c["result_usd"] == pytest.approx(20.79e6, rel=1e-3)
    assert c["episodes_with_loss"] == 23 == sum(float(e["result_usd"]) < 0 for e in EP)
    assert c["sum_of_losses_usd"] == pytest.approx(-2.292e6, rel=1e-3)
    assert c["sum_of_gains_usd"] + c["sum_of_losses_usd"] == pytest.approx(c["result_usd"])
    assert c["largest_loss_usd"] == pytest.approx(-1.588e6, rel=1e-3) and c["largest_loss_market"] == "FARTCOIN"
    # every fill of the vault set is either inside an episode or counted outside
    assert v["result_usd"] == pytest.approx(c["result_usd"] + v["result_outside_episodes_usd"], abs=1.0)
    assert "1,897 positions worth 440 million dollars and realised 20.8 million" in ABSTRACT


def test_static_cap_prediction_failed():
    for t in (R["T2"], R["T2"]["validator_operated"]):
        assert t["passed"] is False
        assert t["ci95"][0] <= 0 <= t["ci95"][1]
        assert t["difference"] == pytest.approx(t["above_lost"] / t["above"] - t["at_or_below_lost"] / t["at_or_below"])
    m = R["T2"]["validator_operated"]
    assert (m["above"], m["above_lost"], m["at_or_below"], m["at_or_below_lost"]) == (23, 10, 55, 13)
    with_book = [e for e in EP if e["n_over_k_lin"] != ""]
    above = [e for e in with_book if e["n_over_k_lin"] == "inf" or float(e["n_over_k_lin"]) > 1]
    assert len(with_book) == 78 and len(above) == 23
    assert sum(float(e["result_usd"]) < 0 for e in above) == 10
    assert m["losses_above_usd"] == pytest.approx(sum(min(float(e["result_usd"]), 0) for e in above), abs=1.0)
    assert m["losses_above_usd"] / (m["losses_above_usd"] + m["losses_at_or_below_usd"]) > 0.98


def test_standing_book_prediction_failed():
    t = R["T3"]["validator_operated"]
    assert t["passed"] is False and t["episodes"] == 24
    assert t["realised_over_static"]["p50"] == pytest.approx(40.9, abs=0.05)
    assert R["T3"]["passed"] is False


def test_static_cap_does_not_mark_the_large_losses_on_builder_venues():
    b = R["T2"]["builder_deployed"]
    assert (b["above"], b["above_lost"], b["at_or_below"], b["at_or_below_lost"]) == (14, 3, 50, 10)
    assert b["largest_loss_at_or_below_usd"] == pytest.approx(-1.018e6, rel=1e-3)
    assert abs(b["losses_at_or_below_usd"]) > abs(b["losses_above_usd"])
    worst = min(ALL, key=lambda e: float(e["result_usd"]) if e["dex"] != "hyperliquid" else 0.0)
    assert float(worst["result_usd"]) == pytest.approx(-1.018e6, rel=1e-3) and float(worst["n_over_k_lin"]) < 1
    assert R["vault"]["builder_deployed"]["closed"]["result_usd"] == pytest.approx(-1.276e6, rel=1e-3)
    assert "came from a takeover below that cap" in ABSTRACT


def test_stricter_episode_rule_fails_the_same_way():
    f = R["first_run_rule"]
    assert f["vault"]["validator_operated"]["closed_episodes"] == 61
    assert f["T2"]["passed"] is False and f["T3"]["passed"] is False


def test_classes():
    assert sum(C["classes"].values()) == C["events_in_window"] == 6529
    assert C["without_fills"] == 0
    assert C["classes"]["manipulation-shaped"] == C["C4_and_C5"] == 13
    assert C["T4"]["passed"] is True and C["T4"]["with_book"] == 13 and C["T4"]["at_or_below_k_lin"] == 0
    cand = {r["event_id"]: r for r in table("candidates.csv")}
    ms = [r for r in table("candidates_c45.csv") if r["class"] == "manipulation-shaped"]
    every = {(cand[r["event_id"]]["dex"], cand[r["event_id"]]["coin"], cand[r["event_id"]]["episode_result_usd"]) for r in ms}
    episodes = {x[1:] for x in every if x[0] == "hyperliquid"}
    assert len(ms) == 13 and len(every) == 4 and len(episodes) == 3
    # the community vault's three are its three largest losses of the year
    worst = sorted(float(e["result_usd"]) for e in EP)[:3]
    assert sorted(round(float(x[1])) for x in episodes) == [round(x) for x in worst]
    assert sum(worst) == pytest.approx(-2.228e6, rel=1e-3)
    assert "2.2 million in all" in ABSTRACT
    for r in ms:
        k = cand[r["event_id"]]["n_over_k_lin"]
        assert k == "inf" or float(k) > 1


def test_no_account_is_stored():
    listed = set(json.loads((D / "vault_addresses.json").read_text(encoding="utf-8"))["child_addresses"])
    listed.add(json.loads((D / "vault_addresses.json").read_text(encoding="utf-8"))["vault_address"])
    for f in D.iterdir():
        for a in re.findall(r"0x[0-9a-fA-F]{40}", f.read_text(encoding="utf-8")):
            assert a.lower() in listed, (f.name, a)


def test_section_quotes_the_stored_figures():
    assert "30,349 events" in SEC and "**13 meet all five**" in SEC
    assert SEC.count("**It failed.**") == 3 and SEC.count("**It held**") == 1
    assert "[S44]" in SEC and "docs/EMPIRICAL_PLAN.md" in SEC
