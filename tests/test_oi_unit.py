"""Arithmetic of the open-interest unit check (scripts/check_oi_unit.py) on
synthetic data: a field that counts both sides changes by up to twice the
traded size, a field that counts one side by at most the traded size."""
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import check_oi_unit as U  # noqa: E402


def synthetic(sides: int, seed: int = 0, n_trades: int = 40, spacing: float = 20.0):
    """Polls every 2 s of a field that counts ``sides`` sides, and isolated trades.

    Each trade changes one-sided open interest by -q, 0 or +q."""
    rng = random.Random(seed)
    # an early trade, so that the list reaches back beyond every window
    trades, t, oi_one_side, steps = [(0.0, 1.0)], 100.0, 1000.0, []
    for _ in range(n_trades):
        t += spacing
        q = round(rng.uniform(0.1, 5.0), 3)
        k = rng.choice((-1, 0, 1))
        trades.append((t, q))
        steps.append((t, k * q))
    samples, now = [], 90.0
    while now < t + 30.0:
        level = oi_one_side + sum(d for ts, d in steps if ts <= now)
        samples.append((now, sides * level))
        now += 2.0
    return samples, trades, steps


@pytest.mark.parametrize("sides", [1, 2])
def test_isolated_changes_are_the_traded_size_times_the_sides_counted(sides):
    samples, trades, steps = synthetic(sides)
    ratios = U.change_ratios(samples, trades)
    assert len(ratios) == sum(1 for _, d in steps if d != 0)
    assert all(r == pytest.approx(float(sides), abs=1e-9) for r in ratios)
    table = U.tabulate(ratios)
    assert table["changes"] == len(ratios) and table["above_twice_size"] == 0
    assert table["twice_size" if sides == 2 else "equal_to_size"] == len(ratios)
    assert U.reading(table) == ("both sides" if sides == 2 else "one side")


def test_a_one_sided_field_never_exceeds_the_traded_size():
    for seed in range(20):
        samples, trades, _ = synthetic(1, seed=seed, spacing=3.0)     # trades overlap within windows
        assert all(r <= 1.0 + 1e-9 for r in U.change_ratios(samples, trades, isolation=0.0))
        samples, trades, _ = synthetic(2, seed=seed, spacing=3.0)
        assert all(r <= 2.0 + 1e-9 for r in U.change_ratios(samples, trades, isolation=0.0))


def test_mixed_window_lies_between():
    # two trades in one window: 3 opens on both sides (field +6), 1 changes hands (field +0)
    samples = [(0.0, 100.0), (2.0, 100.0), (4.0, 106.0), (6.0, 106.0)]
    trades = [(-50.0, 1.0), (2.5, 3.0), (3.0, 1.0)]
    assert U.change_ratios(samples, trades) == [pytest.approx(1.5)]
    t = U.tabulate([1.5])
    assert t["between_size_and_twice"] == 1 and U.reading(t) == "both sides"


def test_changes_close_together_are_dropped():
    samples = [(0.0, 10.0), (2.0, 12.0), (4.0, 16.0), (40.0, 16.0), (42.0, 18.0)]
    trades = [(-50.0, 1.0), (1.0, 1.0), (3.0, 2.0), (41.0, 1.0)]
    assert U.change_ratios(samples, trades) == [pytest.approx(2.0)]     # only the change at t = 42


def test_window_not_covered_by_the_trade_list_is_dropped():
    samples = [(0.0, 10.0), (2.0, 14.0), (60.0, 14.0), (62.0, 16.0)]
    # the list starts after the first window opens: an earlier trade could be missing
    trades = [(1.0, 1.0), (61.0, 1.0)]
    assert U.change_ratios(samples, trades) == [pytest.approx(2.0)]
    assert U.change_ratios(samples, []) == []


def test_slow_answers_widen_the_window():
    # the answer to the first request took 5 s; the field in it may predate a trade at t = 1
    samples = [(0.0, 5.0, 100.0), (7.0, 8.0, 104.0)]
    trades = [(-50.0, 1.0), (-3.0, 1.0), (6.0, 1.0)]
    assert U.change_ratios(samples, trades) == [pytest.approx(2.0)]
    # with arrival times only, the first trade would fall outside the window and the ratio be overstated
    assert U.change_ratios([(5.0, 100.0), (8.0, 104.0)], trades) == [pytest.approx(4.0)]


def test_tabulate_and_reading():
    t = U.tabulate([0.5, 1.0, 1.0, 2.0, 2.01, 1.4, 2.5])
    assert (t["changes"], t["below_size"], t["equal_to_size"], t["between_size_and_twice"], t["twice_size"],
            t["above_twice_size"]) == (7, 1, 2, 1, 2, 1)
    assert t["largest_ratio"] == 2.5
    assert U.reading(t) == "undetermined"                 # above twice the size: trades were missed
    assert U.reading(U.tabulate([])) == "undetermined"
    assert U.reading(U.tabulate([0.4, 1.0])) == "one side"
    assert U.reading(U.tabulate([0.4, 1.0, 2.0])) == "both sides"


def test_one_side_is_half_a_two_sided_field():
    assert U.one_side(10.0) == 5.0
    assert U.one_side(10.0, counts_both_sides=False) == 10.0


def test_one_side_change_from_positions_before_a_trade():
    assert U.one_side_change(0.0, 0.0, 3.0) == 3.0            # both open
    assert U.one_side_change(-3.0, 3.0, 3.0) == -3.0          # both close
    assert U.one_side_change(0.0, 5.0, 3.0) == 0.0            # a long changes hands
    assert U.one_side_change(-1.0, 0.0, 3.0) == pytest.approx(2.0)   # buyer flips from short 1 to long 2
    rng = random.Random(1)
    for _ in range(200):                                      # never more than the traded size
        q = rng.uniform(0.01, 5.0)
        assert abs(U.one_side_change(rng.uniform(-9, 9), rng.uniform(-9, 9), q)) <= q + 1e-12


@pytest.mark.parametrize("sides", [1, 2])
def test_exact_ratio_is_the_number_of_sides_counted(sides):
    # field read at t = 0 and t = 20; trades at 8 and 9 change one side by +3 and -1
    samples = [(0.0, 1.0, sides * 100.0), (20.0, 21.0, sides * 102.0)]
    trades = [(-60.0, 0.5), (8.0, 3.0), (9.0, -1.0)]
    assert U.exact_ratios(samples, trades) == [pytest.approx(float(sides))]


def test_exact_ratio_drops_ambiguous_and_uncovered_pairs():
    samples = [(0.0, 1.0, 100.0), (20.0, 21.0, 104.0)]
    assert U.exact_ratios(samples, [(-60.0, 0.5), (18.0, 2.0)]) == []      # trade too close to the second read
    assert U.exact_ratios(samples, [(-60.0, 0.5), (1.5, 2.0)]) == []       # too close to the first read
    assert U.exact_ratios(samples, [(5.0, 2.0)]) == []                      # list does not reach back
    assert U.exact_ratios(samples, [(-60.0, 0.5), (8.0, 0.0)]) == []       # trades with no net change
    assert U.exact_ratios([(0.0, 1.0, 100.0), (20.0, 21.0, 100.0)], [(-60.0, 0.5), (8.0, 2.0)]) == []   # field unchanged


def test_combine_adds_runs():
    run = lambda a, b: {"poll_seconds": 120.0, "exchanges": {"x": dict(U.tabulate(a)), "y": dict(U.tabulate(b))}}  # noqa: E731
    c = U.combine([run([2.0, 1.5], [0.5]), run([2.0], [2.0, 1.0])])
    assert c["poll_seconds_total"] == 240.0 and len(c["runs"]) == 2
    assert c["exchanges"]["x"]["twice_size"] == 2 and c["exchanges"]["x"]["changes"] == 3
    assert c["exchanges"]["y"]["reading"] == "both sides" and c["exchanges"]["x"]["largest_ratio"] == 2.0
    assert c["all"]["changes"] == 6 and c["all"]["twice_size"] == 3 and c["all"]["between_size_and_twice"] == 1
    assert c["all"]["reading"] == "both sides"


def test_combine_lighter_adds_runs():
    r = lambda one, two: {"poll_seconds": 300.0, "changes": one + two, "ratio_one": one, "ratio_two": two, "other": 0}  # noqa: E731
    assert U.combine_lighter([r(5, 0), r(6, 0)])["reading"] == "one side"
    c = U.combine_lighter([r(5, 0), r(0, 1)])
    assert (c["changes"], c["ratio_one"], c["ratio_two"], c["reading"]) == (6, 5, 1, "undetermined")
    assert U.combine_lighter([r(0, 3)])["reading"] == "both sides" and c["poll_seconds_total"] == 600.0
