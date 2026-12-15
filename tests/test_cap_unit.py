"""The testnet cap experiment, recomputed from the stored log
(data/processed/cap_unit_testnet.json, scripts/check_cap_unit.py): a published
per-market cap is compared with the two-sided figure the venue reports."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import check_cap_unit as C  # noqa: E402

LOG = json.loads((ROOT / "data" / "processed" / "cap_unit_testnet.json").read_text(encoding="utf-8"))
A = C.analyse(LOG)
CAP = LOG["limits"]["coinToOiCap"]


def test_log_is_the_testnet_and_carries_no_identifiers():
    assert LOG["network"] == "testnet" and "testnet" in LOG["info_endpoint"]
    text = json.dumps(LOG)
    assert "0x" not in text and "oid" not in text and "address" not in text.replace("account addresses", "")
    assert A["orders_sent"] == 51


def test_field_counts_both_sides_in_the_log():
    # every filled trade between the two accounts moved the field by twice its size, up or down
    assert A["field_change_per_unit_traded"] == [2.0]
    for o in LOG["orders"]:
        if o["kind"] == "taker":
            others = o["before"]["field"] - abs(o["position_a_before"]) - abs(o["position_b_before"])
            assert others == pytest.approx(0.06)           # the other accounts' part never moved
            assert o["position_a_before"] == pytest.approx(-o["position_b_before"])


def test_bracket_recomputed_from_the_log():
    """Independent of scripts/check_cap_unit.analyse: accepted and refused opening orders,
    valued at the larger of the oracle price and the order's price."""
    acc, ref = [], []
    for o in LOG["orders"]:
        if o["kind"] != "taker" or o["who"] != "A":         # A buys: both accounts open
            continue
        assert o["position_a_before"] >= 0
        post = o["before"]["field"] + 2 * o["size"]
        value = post * max(o["before"]["oracle"], o["price"])
        (acc if o["result"] == "filled" else ref).append(value)
        if o["result"] == "refused":
            assert o["text"].startswith("Asset open interest is at cap.")
            assert o["after"]["field"] == o["before"]["field"]
        else:
            assert o["after"]["field"] == pytest.approx(post)
    assert (len(acc), len(ref)) == (9, 7) == (A["accepted"], A["refused"])
    assert max(acc) == pytest.approx(990.81, abs=0.005) and max(acc) == pytest.approx(A["largest_accepted"])
    assert min(ref) == pytest.approx(1000.67, abs=0.005) and min(ref) == pytest.approx(A["smallest_refused"])
    assert max(acc) < CAP < min(ref)                        # the cap separates them in the two-sided figure
    # one side at the refusals was about half the cap: a one-sided cap would not have bound
    assert max(ref) / 2 < 0.51 * CAP and A["one_side_at_refusal_over_cap"][1] < 0.51
    assert A["reading"] == "both sides"


def test_bracket_does_not_depend_on_the_price_used():
    lo, hi = A["any_price_refused_over_cap"]
    assert 0.98 < lo < hi < 1.02 and A["any_price_largest_accepted_over_cap"] < 1.0
    fits = A["price_fits"]
    assert fits["larger of oracle and order"]["misclassified_by_field_x_price_above_cap"] == 0
    assert fits["oracle"]["misclassified_by_field_x_price_above_cap"] == 2
    assert fits["order"]["misclassified_by_field_x_price_above_cap"] == 1
    assert A["after_the_order"] and A["same_level_filled_and_refused"] == [0.03, 0.04]


def test_the_list_begins_below_the_cap():
    assert A["list_consistent_with_threshold"]
    assert A["list_not_listed_max_over_cap"] == pytest.approx(0.893, abs=5e-4)
    assert A["list_listed_min_over_cap"] == pytest.approx(0.917, abs=5e-4)
    assert A["accepted_while_listed"] == 3                  # listed markets still admitted orders


def test_post_field_on_synthetic_orders():
    o = {"who": "A", "size": 1.0, "position_a_before": 2.0, "position_b_before": -2.0, "before": {"field": 5.0}}
    assert C.post_field(o) == pytest.approx(7.0)            # both open: twice the size
    o["who"] = "B"
    assert C.post_field(o) == pytest.approx(3.0)            # both reduce
    o.update(size=5.0)
    assert C.post_field(o) == pytest.approx(7.0)            # both flip: 1 + 3 + 3


def test_documents_quote_the_stored_result():
    paper = (ROOT / "paper" / "backstop_bound.md").read_text(encoding="utf-8")
    assert f"{A['largest_accepted']:,.2f} dollars, {A['largest_accepted_over_cap']:.4f} of the cap" in paper
    assert f"{A['smallest_refused']:,.2f}, {A['smallest_refused_over_cap']:.4f} of the cap" in paper
    data = (ROOT / "DATA.md").read_text(encoding="utf-8")   # written by hand
    assert f"accepted up to {A['largest_accepted_over_cap']:.3f} of the cap" in data
    assert f"refused from {A['smallest_refused_over_cap']:.3f}" in data
    assert f"not at {A['list_not_listed_max_over_cap']:.3f}, listed at {A['list_listed_min_over_cap']:.3f}" in data
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert f"({A['orders_sent']} orders, refused ones included" in readme
