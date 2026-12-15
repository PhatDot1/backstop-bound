# backstop-bound

A loss bound and a safe open-interest cap for the liquidation-backstop vaults of perpetual-futures venues, with proofs, a tested reference implementation, a simulator, per-market tables computed from a read-only snapshot of public market data, and a comparison with a year of backstop liquidations in a public archive of the venue's fills.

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
| **Proposition 2 (unpublished caps)** | If the venue lists a market as "at cap" exactly when open interest is at least `theta` times its cap, `theta <= 1`: a market not on the list has a cap above `1/theta` times its open interest, hence above its open interest, and if open interest is above `K*`, so is the venue's cap; a listed market has a cap of at most `1/theta` times its open interest. (`theta` was about 0.9 on the one testnet market where it was measured.) |
| **Theorem 4 (bucket isolation)** | With the vault's loss limited to `V`, the profit never exceeds `V - s^2 D`; the safe cap is infinite for `V <= s^2 D`, `V / (sqrt(V / D) - s)` for `s^2 D < V < 4 s^2 D`, and `4 s D` otherwise. |

Proofs, assumptions and limitations are in the paper: [`paper/backstop_bound.md`](paper/backstop_bound.md) (also `.tex` and `.pdf`). Self-contained statements of every result with all hypotheses, written for formal verification, are in [`docs/THEOREMS.md`](docs/THEOREMS.md). What was checked, and how, is recorded in [`docs/REVIEW.md`](docs/REVIEW.md).

### Numbers

<!-- GENERATED:RESULTS:BEGIN -->
- **Calibration (March 2025 incident).** Inherited position 392M tokens, break-even 0.011282: the loss formula gives 10.30M at the refund price and 15.18M at the approximate peak, against reported peak losses of 10M to 13.5M; at the settlement price it gives +698.5k against a reported +700k. On the profit side, the venue's minute data and the reported position sizes put the longs' paper gain at the last traded price at 10.29M to 11.28M after forfeited margin, fees and funding; the spot-side cost is not measurable from public data, and the settlement at the entry price removed the gain.
- **Snapshot `20261214T221248Z`** (books fetched 2026-12-14 22:12:48 UTC to 2026-12-14 22:28:44 UTC). Open interest exceeded the static safe cap in **176 of 178** evaluated Hyperliquid markets (1 of 179 not evaluated), holding 99.99% of listed open interest (2,835.1M of 2,835.4M on one side); median ratio 40.9. The cap reported is an upper bound on the static cap where public books are truncated (upper and lower bounds coincide in 28 markets). Requiring all oracle venues to be moved: 111 of 124, median ratio 4.71. Requiring a strict majority and treating unobserved oracle weight as unmovable: 171 of 174, median ratio 21.5. With the starting margin at initial margin instead of the backstop threshold: 174 of 175.
- **After fees and one hour of funding at the venue's cap** (Theorem 5): 176 of 178, median ratio 37.8. **At the highest margin tier**: 33 of 33 tiered markets.
- **The venue's own open-interest caps.** Not published for validator-operated markets. A market that is not on the venue's "at cap" list has a cap above its open interest, so the venue's cap is above the static safe cap in at least 174 of 178 markets. 2 listed markets were on the list. On the testnet the list began at about 0.9 of the cap (not listed at 0.8929, listed at 0.9175), so being on it does not mean the cap has been reached; the count of 174 does not depend on that threshold. Builder-deployed exchanges publish their caps (192 markets, 4.26bn of reported two-sided open interest against 20.03bn of caps, none on the list). A published cap limits the two-sided figure: on the venue's testnet a market with a cap of 1,000 dollars accepted orders up to 0.990 of the cap in the reported two-sided figure and refused them from 1.001 (one market, one day; the main network is assumed to behave the same). On that reading the fullest builder-deployed market uses 72% of its cap and the median 5%. The static cap cannot be computed for these markets.
- **Open interest is one side.** Hyperliquid's `openInterest` field counts both sides of every contract; the model's leg is one side, so every figure here uses half the field. Evidence and a script that repeats the check: Section 8 of the paper and `scripts/check_oi_unit.py`. For the median market the gain would have to be cancelled with probability at least 84% for it to be inside the cap of Theorem 5.
- **A year of backstop liquidations** (public archive, 28 July 2025 to 17 November 2026; Section 7.2). 30,349 backstop liquidations worth 5.29bn, 83 % of it on 10 October 2025. A backstop liquidation is either taken over by the vault or closed directly against opposing traders by ADL. From 18 November 2025 the community vault took over 1,897 positions worth 439.88M in 94 episodes and realised 20.79M; 23 episodes lost 2.29M in all, the largest 1.59M. Four comparisons were fixed before the outcomes were computed. Three failed: the transfer price is beyond the mark on the vault's side in 96.8 % of the vault's takeovers, not 99 %; a static cap computed from the venue's own book does not predict which episodes lose (13 of 37 above it against 23 of 105 at or below, interval includes zero), although episodes above it hold 99 % of the community vault's losses and, on the builder-deployed venues, the largest loss was below it; and the standing book understated the vault's cost of unwinding (median ratio 18.1, predicted below 1). One held: all 13 events that meet the five pre-set criteria of a manipulation-shaped event, in 4 episodes, were above that cap; 3 of those episodes are the community vault's largest losses of the year and 1 fell on the liquidator of a builder-deployed venue. The criteria describe a shape and do not establish intent.
- The snapshot measures how little the *static* order book protects; it is not an estimate of exploitability (see Limitations).
<!-- GENERATED:RESULTS:END -->

## Machine-checked

The algebraic results have been formalised and proved in Lean 4 in a separate repository named `perp-lean` (files `Backstop.lean`, `BackstopFees.lean`, `NotionalBook.lean`; commit `e0b204f`, 393 theorems audited for the axioms they use).

- **Formalised:** Theorem 1 (loss formula, break-even price, transfer condition, budget bound); Remark 1 (conservation for any fills; the vault's loss does not rise when every fill is at or below the final price); Theorem 2; Theorem 3 (general statement and the quadratic cost, with attainment); Corollary 1, Corollary 2 for the quadratic cost, Corollaries 3 and 4, Corollary 5 for integer exponents; Theorem 4's profit bound and piecewise cap; Theorem 5 parts 1 to 4 and Corollary 6; Proposition 1 and Proposition 2 (the threshold form, its one-direction remark, the headroom and band bounds, and the one-side reading of a two-sided cap); the finite weighted-median cost bounds and the constant-product formula.
- **Not formalised:** Theorem 1's equality clause (one direction only) and the loss after auto-deleveraging; uniqueness of the minimiser in Theorem 3; Corollary 2's generalisation by a limit; Corollary 5 for real exponents; Theorem 4's supremum, equality case, continuity and monotonicity; Theorem 5's case of positive alpha with non-positive sigma beyond the quadratic cost, and uniqueness; Section 5.2's integral formula and first-order claims.
- The formalisation checks algebra, not the modelling assumptions or any number computed from data. Details: Section 9.1 of the paper and Section 9 of [`docs/THEOREMS.md`](docs/THEOREMS.md).

## Repository layout

| Path | Content |
|---|---|
| `paper/` | The paper: `backstop_bound.src.md` (hand-written source), `backstop_bound.md` and `.tex` (generated, with computed numbers filled in), and `backstop_bound.pdf` (built from the `.tex` with tectonic 0.15.0). |
| `backstop_bound/` | Python package: `model.py` (closed forms), `book.py` (order-book cost functions, weighted-median oracle), `sim.py` (discrete-event simulator on synthetic books). No dependencies. |
| `tests/` | `pytest` + `hypothesis` tests that validate the closed forms against the simulator, and `test_tables.py`, which pins the headline figures quoted in the paper to the stored tables; `test_oi_unit.py` checks the arithmetic of the open-interest unit check on synthetic data; `test_cap_unit.py` recomputes the result of the testnet cap experiment from its stored log; `test_reservoir_model.py` checks the arithmetic of the takeover study on synthetic data and `test_reservoir_results.py` pins the figures quoted from it to the stored results. |
| `docs/` | `THEOREMS.md` (precise statements for formal verification), `REVIEW.md` (what was checked and how) and `EMPIRICAL_PLAN.md` (the comparisons of Section 7.2, written before their outcomes were computed). |
| `scripts/` | `pull_snapshot.py` (read-only data pulls), `snapshot_manifest.py` (hash manifest of a raw snapshot), `compute_table.py` (per-market tables), `pull_jelly_history.py` (minute data of the March 2025 market), `jelly_calibration.py`, `check_oi_unit.py` (short live poll: does the venue's open-interest field count one side or both), `check_cap_unit.py` (recomputes, from the stored testnet log, whether a published cap limits both sides or one), `cap_unit_experiment.py` and `cap_unit_scan.py` (the testnet experiment behind that log; not needed to reproduce anything), `record_tests.py`, `build_outputs.py` (regenerates paper, README block and web page), `md_to_tex.py`; `reservoir/` (the takeover study of Section 7.2, from the public archive: `rv_fetch_small.py`, `rv_events.py`, `rv_vault.py`, `rv_books.py`, `rv_markouts.py`, `rv_analyse.py`, `rv_candidates.py`, with the arithmetic in `rv_model.py`). |
| `data/manifests/` | File names, sizes and SHA-256 hashes of the raw snapshots the paper has used. The raw API responses themselves are not in the repository: see [`DATA.md`](DATA.md). `pull_snapshot.py` writes new ones to `data/raw/<snapshot>/`, which is git-ignored. |
| `data/processed/` | `latest.json`, per-snapshot `markets.json` and CSV tables, `jelly_event.json`, `jelly_calibration.json`, `oi_unit_check.json` and `oi_unit_check_lighter.json` (counts from the stored runs of `check_oi_unit.py`), `cap_unit_testnet.json` (reduced log of the testnet cap experiment), `reservoir/` (results of the takeover study: counts, per-market and per-episode tables, no accounts), `pytest_summary.txt`. |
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
uv run python scripts/check_oi_unit.py --out data/processed/oi_unit_check.json   # unit of the open-interest field (network, several minutes; --add accumulates runs)
uv run python scripts/check_oi_unit.py --lighter --seconds 420 --out data/processed/oi_unit_check_lighter.json   # the same for Lighter
uv run python scripts/pull_snapshot.py --new   # new raw snapshot (re-run without --new until "complete: True")
uv run python scripts/snapshot_manifest.py     # hash manifest of the new snapshot
uv run python scripts/compute_table.py         # per-market tables from the newest snapshot (a few minutes)
uv run python scripts/build_outputs.py         # paper .md/.tex, README block, site/index.html
```

The takeover study of Section 7.2 reads a public archive (about 2.4 GB downloaded, the rest queried in place over the network; several hours) and needs the `duckdb` package, version 2.0 or later. Its steps, each resumable:

```
python scripts/reservoir/rv_fetch_small.py                 # liquidation, ADL, candle and position files
python scripts/reservoir/rv_events.py data/processed/reservoir/vault_addresses.json
python scripts/reservoir/rv_vault.py cp                    # both sides of every backstop trade
python scripts/reservoir/rv_vault.py set data/processed/reservoir/vault_addresses.json
python scripts/reservoir/rv_vault.py fills                 # the vault's fills, one day at a time
python scripts/reservoir/rv_vault.py bfills                # the builder-deployed venues' liquidators
python scripts/reservoir/rv_vault.py crash data/processed/reservoir/vault_addresses.json
python scripts/reservoir/rv_books.py                       # order book before each event
python scripts/reservoir/rv_markouts.py                    # prices and volume around each event
python scripts/reservoir/rv_analyse.py --lmax data/processed/latest.json --vaults data/processed/reservoir/vault_addresses.json
python scripts/reservoir/rv_candidates.py fetch            # market fills around the screened events
python scripts/reservoir/rv_candidates.py classify
```

They write to `data/raw/reservoir/` (git-ignored); the files of `out/results/` there are the ones stored in `data/processed/reservoir/`.

The raw snapshot behind the published tables is not shipped ([`DATA.md`](DATA.md)). Offline, everything from `build_outputs.py` onwards, the tests and the calibration reproduce from the files in `data/processed/`; `compute_table.py` needs a raw snapshot, either a new one from `pull_snapshot.py` (different books, so different numbers) or a copy of the original, which `scripts/snapshot_manifest.py --verify` checks against the manifest. To build the PDF, run any LaTeX engine on `paper/backstop_bound.tex`, for example `tectonic paper/backstop_bound.tex`.

Where each number comes from:

- **Calibration table**: `scripts/jelly_calibration.py`; inputs are the publicly reported figures listed, with sources, in Section 1.2 of the paper.
- **Per-market table and headline counts**: `scripts/compute_table.py` applied to the raw snapshot; its output is `data/processed/<snapshot>/`.
- **Unit of the published caps**: `scripts/check_cap_unit.py` recomputes the result from `data/processed/cap_unit_testnet.json`; `tests/test_cap_unit.py` pins it.
- **Unit of open interest**: `scripts/check_oi_unit.py`; its stored results are `data/processed/oi_unit_check.json` (Hyperliquid) and `data/processed/oi_unit_check_lighter.json` (Lighter).
- **Section 7.2 (a year of backstop liquidations)**: `scripts/reservoir/`, from the public archive; stored results in `data/processed/reservoir/`.
- **Test summary**: `data/processed/pytest_summary.txt`, written by `scripts/record_tests.py`.

<!-- GENERATED:TESTS:BEGIN -->
Result of the test run recorded with this version (one line per test is in `data/processed/pytest_summary.txt`):

```
tests/test_book.py: 10 passed of 10
tests/test_cap_unit.py: 8 passed of 8
tests/test_model.py: 22 passed of 22
tests/test_oi_unit.py: 15 passed of 15
tests/test_reservoir_model.py: 16 passed of 16
tests/test_reservoir_results.py: 12 passed of 12
tests/test_sim.py: 8 passed of 8
tests/test_tables.py: 20 passed of 20
111 passed in 9.66s
```
<!-- GENERATED:TESTS:END -->

## Data and conduct

- Market data collected by this repository come from public, unauthenticated endpoints: Hyperliquid `POST /info` (`meta`, `metaAndAssetCtxs`, `l2Book`, `perpsAtOpenInterestCap`, `perpDexs`, `perpDexLimits`, `spotMeta`, `candleSnapshot`, `fundingHistory`, `recentTrades`), Lighter `GET /api/v1/orderBookDetails` and, for the unit check only, `GET /api/v1/recentTrades`, and the public spot order-book endpoints of Binance, OKX, Bybit, Kraken, KuCoin, Gate, MEXC and Bitfinex.
- On the main network: no API keys, no orders, no probing. The only account queried at the venue is its own community vault (`vaultDetails`, for the list of its child vaults). The simulator runs only on synthetic books and has no network code.
- Section 7.2 uses Hydromancer's public archive *Reservoir* (CC BY 4.0), which identifies every account by address. Accounts are used only inside the git-ignored work directory. The repository stores counts, sizes, prices and market names, and no address other than the venue's publicly listed vault addresses; no trader is named or described individually beyond the size and timing of a liquidation.
- One experiment was run on the venue's public **testnet**, with test funds: `scripts/cap_unit_experiment.py` made two test accounts trade with each other in one builder-deployed market until an order was refused, to learn whether a published open-interest cap limits both sides of the market or one (51 orders, refused ones included, on 15 December 2026). It refuses any endpoint other than the testnet, reads its keys from the environment and stores none. `scripts/cap_unit_scan.py` is the read-only scan that chose the market. The stored log (`data/processed/cap_unit_testnet.json`) leaves out account addresses and order ids.
- Lighter's per-order book endpoint is not used because its responses include account identifiers. One script, `check_oi_unit.py --lighter`, reads Lighter's public `recentTrades`, whose responses also include them; it keeps only each trade's time, size and the two position sizes before the trade, in memory, and stores only counts.
- A snapshot is fetched over several minutes and is not a single instant; every file carries its own fetch time.
- Raw responses are not redistributed. [`DATA.md`](DATA.md) lists each source, what its terms say, what is published instead and how to collect a new snapshot.

## Limitations

The paper's Section 11 is the full list. The ones that matter most when reading the per-market table:

- **Static books.** The cost of moving the oracle is computed from order books as they stand, with no replenishment and no arbitrage. For actively traded assets this is far below the real cost, so the static cap is far below what is safe in practice. A ratio above 1 is not a claim that a market can be exploited.
- **Mark price equals oracle.** Real mark prices are medians of several inputs; the model gives that no credit.
- **A whole side of the open interest.** The table compares the cap with one side of each market's open interest (the long positions, equal to the short positions), a ceiling on what one actor could hold. Hyperliquid's `openInterest` field counts both sides, so the table uses half of it; `scripts/check_oi_unit.py` repeats the check of that unit from public data.
- **Oracle composition** per asset is not public: venues are matched by ticker, with a 5 % price check. Only upward pushes are tabulated. Public endpoints truncate books; where they do, the cap shown is an upper bound on the static cap.
- **The venue's response.** Fees, funding and a fixed probability that the venue cancels the gain are in the model (Theorem 5). How likely a manipulator thinks that is cannot be measured, and the practical conclusion turns on it.
- **The venue's own caps** for validator-operated markets are not published. What is said about them rests only on which markets are on the venue's "at cap" list. What that list means, and that a published cap limits the two-sided figure, were measured on one builder-deployed market of the venue's testnet on one day; that the main network and validator-operated markets behave the same way is assumed.
- **Outside the model**: buyers joining a move, financing, account freezes and legal consequences.
- **Realised outcomes.** In the year of takeovers of Section 7.2, a static cap computed from the venue's own order book did not predict which takeovers cost the vault, and the standing book understated what the vault paid to unwind. That comparison uses the venue's book (20 levels, once a minute), one venue and one year; the archive has no orders and no spot-venue books, so it can show the shape of an event and not its cause.
- **Sources.** Each source was fetched and searched for the figures quoted from it; three could be read only as extracts and one not at all, and they are marked in Section 13.

## Sources

Every URL, with the date read and notes on what could not be verified, is in Section 13 of the paper. Primary: the Hyperliquid and Lighter documentation and public APIs, and Hyperliquid's own announcements of March 2025. Secondary: press and research post-mortems, used for incident figures and cross-checked against each other. Data for Section 7.2: Hydromancer, *Reservoir: Hyperliquid historical market data*, <https://docs.hydromancer.xyz/reservoir> (CC BY 4.0; <https://hydromancer.xyz>). Prior work: T. Chitra, "Autodeleveraging: impossibilities and optimization" (arXiv:2512.01112); S. Müller, N. Moumeni and A. Messaoudi, "Cost of manipulation in AMM-based oracles" (arXiv:2606.03548); A. Hernando-Veciana, "From means to medians: optimal benchmark design" (arXiv:2506.22142).

## Licence and citation

MIT, see [`LICENSE`](LICENSE). To cite, see [`CITATION.cff`](CITATION.cff). Repository: <https://github.com/PhatDot1/backstop-bound>.
