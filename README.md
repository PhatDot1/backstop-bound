# backstop-bound

A loss bound and a safe open-interest cap for the liquidation-backstop vaults of perpetual-futures venues, with proofs, a tested reference implementation, a simulator, and per-market tables computed from a read-only snapshot of public market data.

Some venues run a vault that takes over liquidated positions the order book cannot absorb. If the price that drives liquidations can be pushed, the vault can be handed a position and then squeezed, as happened in March 2025. This repository answers three questions about that failure mode:

1. How much can a manipulator force the vault to lose?
2. When is that profitable for the manipulator?
3. What open-interest cap makes it unprofitable?

The framing is defensive: a risk bound for vault depositors and a parameter rule for venue designers.

## The result

Notation: `N` is the entry notional of the leg that gets liquidated (at most the open-interest cap); `delta` is the relative push of the oracle price; `s` is the margin ratio of the liquidated account when the push begins (at least the backstop threshold, `1 / (3 * max leverage)` on Hyperliquid); `w` is the margin ratio an account must leave behind when it withdraws unrealised profit; `C(delta)` is the cost of moving the oracle and unwinding, `D * delta^2` for a linear order book with depth coefficient `D`; `V` is the largest loss the vault will absorb on the market before auto-deleveraging.

| | Statement |
|---|---|
| **Theorem 1 (loss)** | The vault's loss is `min{ N * (delta - s)^+ , V }`, independent of the price path. Its break-even price is the entry price times `(1 + s)`. |
| **Theorem 2 (profit)** | Closing the winning leg against the vault earns `N * (delta - s) - C(delta)`. Withdrawing unrealised profit and abandoning the winning leg earns `N * ((1 - w) * delta - w) - C(delta)`. |
| **Theorem 3 (safe cap)** | No push is profitable iff the attackable notional is at most `K* = min over routes of inf over delta of C(delta) / phi(delta)`. Linear book: `K* = min{ 4 s D , 4 w D / (1 - w)^2 }`. With Hyperliquid's parameters, `K* = 4 D / (3 * max leverage)`. The ratio `N / K*` is also the largest damage per dollar spent. |
| **Theorem 4 (bucket isolation)** | With the vault's loss limited to `V`, the profit never exceeds `V - s^2 D`; the safe cap is infinite for `V <= s^2 D`, `V / (sqrt(V / D) - s)` for `s^2 D < V < 4 s^2 D`, and `4 s D` otherwise. |

Proofs, assumptions and limitations are in the paper: [`paper/backstop_bound.md`](paper/backstop_bound.md) (also `.tex` and `.pdf`).

### Numbers in this version

<!-- GENERATED:RESULTS:BEGIN -->
- **Calibration (March 2025 incident).** Inherited position 392M tokens, break-even 0.011282: the loss formula gives 10.30M at the refund price and 15.18M at the approximate peak, against reported peak losses of 10M to 13.5M; at the settlement price it gives +698.5k against a reported +700k.
- **Snapshot `20261214T163430Z`** (books fetched 2026-12-14 16:34:30 UTC to 2026-12-14 16:59:35 UTC). Open interest exceeded the static safe cap in 160 of 161 evaluable Hyperliquid markets (18 of 179 not evaluable); median ratio 60.8. Requiring all oracle venues to be moved: 125 of 132, median ratio 9.02. The evaluable markets hold 16% of listed open interest (915.50M of 5.74bn); the deepest markets, including BTC and ETH, could not be evaluated from public book snapshots. This measures how little the *static* order book protects; it is not an estimate of exploitability (see Limitations).
<!-- GENERATED:RESULTS:END -->

## Repository layout

| Path | Content |
|---|---|
| `paper/` | The paper: `backstop_bound.src.md` (hand-written source), `backstop_bound.md` and `.tex` (generated, with computed numbers filled in), and `backstop_bound.pdf` (built from the `.tex` with tectonic 0.15.0). |
| `backstop_bound/` | Python package: `model.py` (closed forms), `book.py` (order-book cost functions, weighted-median oracle), `sim.py` (discrete-event simulator on synthetic books). No dependencies. |
| `tests/` | `pytest` + `hypothesis` tests that validate the closed forms against the simulator. |
| `scripts/` | `pull_snapshot.py` (read-only data pulls), `snapshot_manifest.py` (hash manifest of a raw snapshot), `compute_table.py` (per-market table), `jelly_calibration.py`, `record_tests.py`, `build_outputs.py` (regenerates paper, README block and web page), `md_to_tex.py`. |
| `data/manifests/` | File names, sizes and SHA-256 hashes of the raw snapshot the paper used. The raw API responses themselves are not in the repository: see [`DATA.md`](DATA.md). `pull_snapshot.py` writes new ones to `data/raw/<snapshot>/`, which is git-ignored. |
| `data/processed/` | `latest.json`, per-snapshot `markets.json` and CSV tables, `jelly_calibration.json`, `pytest_summary.txt`. |
| `site/index.html` | One self-contained page (no external requests) presenting the result and the latest table. |

## Reproducing every number

Requires Python 3.10 or newer. The package itself has no dependencies; tests need `pytest` and `hypothesis`. With [`uv`](https://docs.astral.sh/uv/):

```
uv venv
uv pip install pytest hypothesis
uv run pytest                                  # validation of Theorems 1-4
uv run python scripts/record_tests.py          # same run, result lines saved to data/processed/pytest_summary.txt
uv run python scripts/jelly_calibration.py     # Section 7 of the paper
uv run python scripts/pull_snapshot.py --new   # new raw snapshot (re-run without --new until "complete: True")
uv run python scripts/compute_table.py         # per-market table from the newest snapshot
uv run python scripts/build_outputs.py         # paper .md/.tex, README block, site/index.html
```

The raw snapshot behind the published tables is not shipped ([`DATA.md`](DATA.md)). Offline, everything from `build_outputs.py` onwards, the tests and the calibration reproduce from the files in `data/processed/`; `compute_table.py` needs a raw snapshot, either a new one from `pull_snapshot.py` (different books, so different numbers) or a copy of the original, which `scripts/snapshot_manifest.py --verify` checks against the manifest. To build the PDF, run any LaTeX engine on `paper/backstop_bound.tex`, for example `tectonic paper/backstop_bound.tex`.

Where each number comes from:

- **Calibration table**: `scripts/jelly_calibration.py`; inputs are the publicly reported figures listed, with sources, in Section 1.2 of the paper.
- **Per-market table and headline counts**: `scripts/compute_table.py` applied to the raw snapshot; its output is `data/processed/<snapshot>/`.
- **Test summary**: `data/processed/pytest_summary.txt`, written by `scripts/record_tests.py`.

<!-- GENERATED:TESTS:BEGIN -->
Output of the test run recorded with this version (`data/processed/pytest_summary.txt`):

```
tests/test_sim.py::test_numeric_safe_cap_on_random_books PASSED          [ 87%]
tests/test_sim.py::test_walkaway_variant PASSED                          [ 90%]
tests/test_sim.py::test_bucket_isolation PASSED                          [ 93%]
tests/test_sim.py::test_perp_book_absorption_reduces_vault_loss_not_total_loss PASSED [ 96%]
tests/test_sim.py::test_withdraw_and_abandon_route PASSED                [100%]
============================= 32 passed in 19.51s =============================
```
<!-- GENERATED:TESTS:END -->

## Data and conduct

- Public, unauthenticated endpoints only: Hyperliquid `POST /info` (`meta`, `metaAndAssetCtxs`, `l2Book`, `perpsAtOpenInterestCap`), Lighter `GET /api/v1/orderBookDetails`, and the public spot order-book endpoints of Binance, OKX, Bybit, Kraken, KuCoin, Gate, MEXC and Bitfinex.
- No API keys, no orders, no probing, no account or wallet queries. The simulator runs only on synthetic books and has no network code.
- Lighter's per-order book endpoint is not used because its responses include account identifiers.
- A snapshot is fetched over several minutes and is not a single instant; every file carries its own fetch time.
- Raw responses are not redistributed. [`DATA.md`](DATA.md) lists each source, what its terms say, what is published instead and how to collect a new snapshot.

## Limitations

The paper's Section 11 is the full list. The ones that matter most when reading the per-market table:

- **Static books.** The cost of moving the oracle is computed from order books as they stand, with no replenishment and no arbitrage. For actively traded assets this is far below the real cost, so the static cap is far below what is safe in practice. A ratio above 1 is not a claim that a market can be exploited.
- **Mark price equals oracle.** Real mark prices are medians of several inputs; the model gives that no credit.
- **Whole open interest.** The table compares the cap with total open interest, a ceiling on what one actor could hold.
- **Oracle composition** per asset is not public: venues are matched by ticker, with a 5 % price check. Only upward pushes are tabulated. Public endpoints truncate books; caps are computed only over pushes the data cover.
- **Outside the model**: buyers joining a move, fees and funding, and discretionary responses by the venue (account freezes, forced settlement).
- **Sources** were read through an automated retrieval tool; re-read a source before relying on a figure.

## Sources

Every URL, with the date read and notes on what could not be verified, is in Section 13 of the paper. Primary: the Hyperliquid and Lighter documentation and public APIs, and Hyperliquid's own announcements of March 2025. Secondary: press and research post-mortems, used for incident figures and cross-checked against each other. Prior work: T. Chitra, "Autodeleveraging: impossibilities and optimization" (arXiv:2512.01112); S. Müller, N. Moumeni and A. Messaoudi, "Cost of manipulation in AMM-based oracles" (arXiv:2606.03548); A. Hernando-Veciana, "From means to medians: optimal benchmark design" (arXiv:2506.22142).

## Licence and citation

MIT, see [`LICENSE`](LICENSE). To cite, see [`CITATION.cff`](CITATION.cff).
