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
| **Theorem 5 (fees, funding, discretion)** | If the winning leg's gain is cancelled with probability `q`, the expected gain per unit of notional is `alpha * delta - sigma` and the cap is `inf C(delta) / (alpha * delta - sigma)`; for a linear book with no fees, `4 s D / (1 - q)^2`. A leg `rho` times the static cap is safe only if `q >= 1 - rho^(-1/2)`. |
| **Proposition 1 (margin tiers)** | Tiers do not change the cap when the leg can be split across accounts; for one account the cap lies between the caps at the lowest and the highest tier. |
| **Proposition 2 (unpublished caps)** | A market not reported at its open-interest cap has a venue cap above its open interest; if open interest is above `K*`, so is the venue's cap. |
| **Theorem 4 (bucket isolation)** | With the vault's loss limited to `V`, the profit never exceeds `V - s^2 D`; the safe cap is infinite for `V <= s^2 D`, `V / (sqrt(V / D) - s)` for `s^2 D < V < 4 s^2 D`, and `4 s D` otherwise. |

Proofs, assumptions and limitations are in the paper: [`paper/backstop_bound.md`](paper/backstop_bound.md) (also `.tex` and `.pdf`). Self-contained statements of every result with all hypotheses, written for formal verification, are in [`docs/THEOREMS.md`](docs/THEOREMS.md). A record of the adversarial review of this version is in [`docs/REVIEW.md`](docs/REVIEW.md).

### Numbers in this version

<!-- GENERATED:RESULTS:BEGIN -->
- **Calibration (March 2025 incident).** Inherited position 392M tokens, break-even 0.011282: the loss formula gives 10.30M at the refund price and 15.18M at the approximate peak, against reported peak losses of 10M to 13.5M; at the settlement price it gives +698.5k against a reported +700k. On the profit side, the venue's minute data and the reported position sizes put the longs' paper gain at the last traded price at 10.29M to 11.28M after forfeited margin, fees and funding; the spot-side cost is not measurable from public data, and the settlement at the entry price removed the gain.
- **Snapshot `20261214T221248Z`** (books fetched 2026-12-14 22:12:48 UTC to 2026-12-14 22:28:44 UTC). Open interest exceeded the static safe cap in **176 of 178** evaluated Hyperliquid markets (1 of 179 not evaluated), holding 99.99% of listed open interest (5,670.2M of 5,670.7M); median ratio 81.8. The cap reported is an upper bound on the static cap where public books are truncated (upper and lower bounds coincide in 28 markets). Requiring all oracle venues to be moved: 116 of 124, median ratio 9.43. Requiring a strict majority and treating unobserved oracle weight as unmovable: 172 of 174, median ratio 43.1. With the starting margin at initial margin instead of the backstop threshold: 174 of 175.
- **After fees and one hour of funding at the venue's cap** (Theorem 5): 176 of 178, median ratio 75.5. **At the highest margin tier**: 33 of 33 tiered markets.
- **The venue's own open-interest caps.** Not published for validator-operated markets. Because a market not reported at its cap has a cap above its open interest, the venue's cap is above the static safe cap in at least 174 of 178 markets. Only two listed markets were reported at their cap. Builder-deployed exchanges publish their caps (192 markets, 4.26bn open against 20.03bn of caps, none at cap), but the static cap cannot be computed for them.
- This measures how little the *static* order book protects; it is not an estimate of exploitability (see Limitations). The previous version reported 160 of 161 markets covering 16% of open interest; the count now covers almost all of it.
<!-- GENERATED:RESULTS:END -->

## Machine-checked

The algebraic results have been formalised and proved in Lean 4 in a separate repository named `perp-lean` (files `Backstop.lean`, `BackstopFees.lean`, `NotionalBook.lean`; commit `c3d6225`).

- **Formalised:** Theorem 1 (loss formula, break-even price, transfer condition, budget bound); Remark 1 (conservation for any fills; the vault's loss does not rise when every fill is at or below the final price); Theorem 2; Theorem 3 (general statement and the quadratic cost, with attainment); Corollary 1, Corollary 2 for the quadratic cost, Corollaries 3 and 4, Corollary 5 for integer exponents; Theorem 4's profit bound and piecewise cap; Theorem 5 parts 1 to 4 and Corollary 6; Propositions 1 and 2; the finite weighted-median cost bounds and the constant-product formula.
- **Not formalised:** Theorem 1's equality clause (one direction only) and the loss after auto-deleveraging; uniqueness of the minimiser in Theorem 3; Corollary 2's generalisation by a limit; Corollary 5 for real exponents; Theorem 4's supremum, equality case, continuity and monotonicity; Theorem 5's case of positive alpha with non-positive sigma beyond the quadratic cost, and uniqueness; Section 5.2's integral formula and first-order claims.
- The formalisation checks algebra, not the modelling assumptions or any number computed from data. It found one false sentence (Remark 1, "its loss falls" without a condition on fill prices), now corrected. Details: Section 9.1 of the paper and Section 9 of [`docs/THEOREMS.md`](docs/THEOREMS.md).

## Repository layout

| Path | Content |
|---|---|
| `paper/` | The paper: `backstop_bound.src.md` (hand-written source), `backstop_bound.md` and `.tex` (generated, with computed numbers filled in), and `backstop_bound.pdf` (built from the `.tex` with tectonic 0.15.0). |
| `backstop_bound/` | Python package: `model.py` (closed forms), `book.py` (order-book cost functions, weighted-median oracle), `sim.py` (discrete-event simulator on synthetic books). No dependencies. |
| `tests/` | `pytest` + `hypothesis` tests that validate the closed forms against the simulator, and `test_tables.py`, which pins the headline figures quoted in the paper to the stored tables. |
| `docs/` | `THEOREMS.md` (precise statements for formal verification) and `REVIEW.md` (review log). |
| `scripts/` | `pull_snapshot.py` (read-only data pulls), `snapshot_manifest.py` (hash manifest of a raw snapshot), `compute_table.py` (per-market tables), `pull_jelly_history.py` (minute data of the March 2025 market), `jelly_calibration.py`, `record_tests.py`, `build_outputs.py` (regenerates paper, README block and web page), `md_to_tex.py`. |
| `data/manifests/` | File names, sizes and SHA-256 hashes of the raw snapshots the paper has used. The raw API responses themselves are not in the repository: see [`DATA.md`](DATA.md). `pull_snapshot.py` writes new ones to `data/raw/<snapshot>/`, which is git-ignored. |
| `data/processed/` | `latest.json`, per-snapshot `markets.json` and CSV tables, `jelly_event.json`, `jelly_calibration.json`, `pytest_summary.txt`. |
| `site/index.html` | One self-contained page (no external requests) presenting the result and the latest table. |

## Reproducing every number

Requires Python 3.10 or newer. The package itself has no dependencies; tests need `pytest` and `hypothesis`. With [`uv`](https://docs.astral.sh/uv/):

```
uv venv
uv pip install pytest hypothesis
uv run pytest                                  # validation of the theorems; pins on the stored tables
uv run python scripts/record_tests.py          # same run, result lines saved to data/processed/pytest_summary.txt
uv run python scripts/pull_jelly_history.py    # minute data of the March 2025 market (network)
uv run python scripts/jelly_calibration.py     # Section 7 of the paper
uv run python scripts/pull_snapshot.py --new   # new raw snapshot (re-run without --new until "complete: True")
uv run python scripts/snapshot_manifest.py     # hash manifest of the new snapshot
uv run python scripts/compute_table.py         # per-market tables from the newest snapshot (a few minutes)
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
tests/test_tables.py::test_intervention_probability_quoted_for_the_median_market PASSED [ 92%]
tests/test_tables.py::test_text_quotes_the_stored_headline[paper/backstop_bound.md] PASSED [ 94%]
tests/test_tables.py::test_text_quotes_the_stored_headline[README.md] PASSED [ 96%]
tests/test_tables.py::test_text_quotes_the_stored_headline[site/index.html] PASSED [ 98%]
tests/test_tables.py::test_abstract_matches_tables PASSED                [100%]
============================= 56 passed in 15.23s =============================
```
<!-- GENERATED:TESTS:END -->

## Data and conduct

- Public, unauthenticated endpoints only: Hyperliquid `POST /info` (`meta`, `metaAndAssetCtxs`, `l2Book`, `perpsAtOpenInterestCap`, `perpDexs`, `perpDexLimits`, `spotMeta`, `candleSnapshot`, `fundingHistory`), Lighter `GET /api/v1/orderBookDetails`, and the public spot order-book endpoints of Binance, OKX, Bybit, Kraken, KuCoin, Gate, MEXC and Bitfinex.
- No API keys, no orders, no probing, no account or wallet queries. The simulator runs only on synthetic books and has no network code.
- Lighter's per-order book endpoint is not used because its responses include account identifiers.
- A snapshot is fetched over several minutes and is not a single instant; every file carries its own fetch time.
- Raw responses are not redistributed. [`DATA.md`](DATA.md) lists each source, what its terms say, what is published instead and how to collect a new snapshot.

## Limitations

The paper's Section 11 is the full list. The ones that matter most when reading the per-market table:

- **Static books.** The cost of moving the oracle is computed from order books as they stand, with no replenishment and no arbitrage. For actively traded assets this is far below the real cost, so the static cap is far below what is safe in practice. A ratio above 1 is not a claim that a market can be exploited.
- **Mark price equals oracle.** Real mark prices are medians of several inputs; the model gives that no credit.
- **Whole open interest.** The table compares the cap with total open interest, a ceiling on what one actor could hold.
- **Oracle composition** per asset is not public: venues are matched by ticker, with a 5 % price check. Only upward pushes are tabulated. Public endpoints truncate books; where they do, the cap shown is an upper bound on the static cap.
- **The venue's response.** Fees, funding and a fixed probability that the venue cancels the gain are in the model (Theorem 5). How likely a manipulator thinks that is cannot be measured, and the practical conclusion turns on it.
- **The venue's own caps** for validator-operated markets are not published. What is said about them rests only on which markets are reported at their cap.
- **Outside the model**: buyers joining a move, financing, account freezes and legal consequences.
- **Sources.** Each source was fetched again for this version and searched for the figures quoted from it; four could not be fetched again and are marked in Section 13.

## Sources

Every URL, with the date read and notes on what could not be verified, is in Section 13 of the paper. Primary: the Hyperliquid and Lighter documentation and public APIs, and Hyperliquid's own announcements of March 2025. Secondary: press and research post-mortems, used for incident figures and cross-checked against each other. Prior work: T. Chitra, "Autodeleveraging: impossibilities and optimization" (arXiv:2512.01112); S. Müller, N. Moumeni and A. Messaoudi, "Cost of manipulation in AMM-based oracles" (arXiv:2606.03548); A. Hernando-Veciana, "From means to medians: optimal benchmark design" (arXiv:2506.22142).

## Licence and citation

MIT, see [`LICENSE`](LICENSE). To cite, see [`CITATION.cff`](CITATION.cff). Repository: <https://github.com/PhatDot1/backstop-bound>.
