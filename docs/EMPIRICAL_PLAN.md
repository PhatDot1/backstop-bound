# Plan for the empirical section: backstop takeovers in a public one-year archive

Written and committed before any outcome (the vault's profit or loss, price paths after a takeover, counts by class) was computed. What had been looked at when this was written: the dataset card, the column list and row counts of the liquidation table, two example rows, the row layout of one trade in one day of fills (to learn where the vault's side of a backstop fill is recorded), and the venue's public `vaultDetails` response. Nothing below may be changed after results are seen; any departure forced by the data is listed in `docs/REVIEW.md` as a deviation with its reason.

## Data

Hydromancer, *Reservoir: Hyperliquid historical market data*, the frozen copy published as the Hugging Face dataset `Hydromancer/hyperliquid-reservoir` (licence CC BY 4.0). Parts used, with the coverage stated on the dataset card:

| Part | Coverage | Used for |
|---|---|---|
| `liquidations` | 28 Jul 2025 to 17 Nov 2026, all venues | census of takeovers (rows with `liquidation_method = 'backstop'`) |
| `adl` | 26 Aug 2025 to 13 Nov 2026 | whether auto-deleveraging followed |
| `candles_1m` | 18 Nov 2025 to 17 Nov 2026 | price path and traded volume around a takeover |
| `orderbooks_perps` | 15 Dec 2025 to 17 Nov 2026, top 20 levels, once a minute | depth of the venue's own book before a takeover |
| `fills_perp` | 18 Nov 2025 to 17 Nov 2026 | the vault's side of each takeover and its later fills; fills of candidate accounts |
| `positions` | 13 snapshots from 15 Dec 2025 | open interest of a market at the nearest earlier snapshot |
| `crash_fills` | 10 Oct 2025, validator-operated markets | the largest day, described separately |

Raw files are queried in place or downloaded to a scratch machine and deleted; only small aggregates are stored in this repository. The March 2025 incident of Section 7 is before the archive begins and cannot be re-examined with it. The archive has fills, not orders: placements and cancellations are not visible. Order books exist only from 15 Dec 2025.

## What had already been learned about the mechanism (from the sample rows)

In a backstop fill the liquidated account's row has `crossed = false` and the other side's row has `crossed = true` with the same `liquidation_method`. In the examples the fill price was not the mark price that triggered the liquidation (`liquidation_mark_px`): it was beyond it, on the losing side for the liquidated account, by a little under 1 % in two examples. This is the quantity the paper calls the forfeited margin ratio `s`, if the transfer price is the price at which the account's equity is zero. Whether that reading holds across the year is test T1 below; it was not examined beyond the examples.

## Definitions

- **Vault set.** The addresses that appear as the other side of backstop fills on a venue. For the validator-operated venue they are expected to be child vaults of the venue's community vault, as listed by the public `vaultDetails` endpoint; this is checked and the share of backstop notional taken by listed child vaults is reported. For builder-deployed venues the vault set is whatever addresses take the other side; they are not named in tracked files.
- **Takeover event.** All backstop fills of one liquidated account in one market in one transaction. Its size `Q` is the sum of fill sizes; its direction is that of the inherited position (long if a long was liquidated); `P_m` is `liquidation_mark_px`; `P_e` is the size-weighted fill price, the vault's entry price; `N = Q * P_m`.
- **Observed margin ratio.** `s_obs = d * (P_m - P_e) / P_m`, with `d = +1` for an inherited long and `-1` for an inherited short. It is positive when the vault's entry price is better for the vault than the mark.
- **Backstop threshold.** `b = 1 / (3 * L_max)` with `L_max` the market's maximum leverage in the repository's snapshot of 14 Dec 2026 (a market's maximum leverage may have been different on the day; this is a stated limitation, and markets absent from that snapshot have no `b`).
- **Episode.** For one venue's vault set and one market, the period from the first takeover that moves the vault set's aggregate position away from zero until the aggregate position is back within 1 % of the episode's largest absolute position, or zero. The position is followed from the vault set's own fills (`start_position`, size, side). Episodes that begin before the fills start, or are still open when they end, are counted and left out of profit figures.
- **Episode result.** The sum of `realized_pnl` reported by the venue on the vault set's fills in the episode, less fees. `N_ep` is the sum of `N` over its takeovers. The loss rate is `-result / N_ep`.
- **Static depth before a takeover.** From the last order-book snapshot of the market at least one second and at most ten minutes before the takeover: the levels on the side the vault must trade into to close (bids for an inherited long). `V20` is their total notional, `d_max` the relative distance of the farthest level from the mid, and `D_hat = V20 / (2 * d_max)` the depth coefficient of a linear book with the same total (cost `D * delta^2`, as in Section 5.2 of the paper).
- **Static cap proxy.** `K_lin = 4 * s_obs * D_hat` (Theorem 3 for a linear book, exit route, with the venue's own book in place of the oracle venues' books, which are not in the archive). For a linear book this is also the size at which selling the whole inherited position into the standing book at once costs exactly the forfeited margin: the average slippage of selling `N` is `N / (4 D)`. `K_lin` extrapolates the top 20 levels linearly and is an estimate, not a bound. Where `N <= V20` the static cost of an immediate unwind is also computed exactly by walking the levels.

## Tests of the model (stated before the outcome)

**T1. The transfer price is the zero-equity price (premise of Theorem 1 and of the calibration in Section 7).** Prediction: `s_obs >= 0` in at least 99 % of takeover events, and for takeovers of isolated positions `s_obs <= b * 1.05` in at least 95 % of events that have a `b`. Cross-margin takeovers are reported without a prediction, because the margin of a cross account is not per position. If the prediction fails, the identification of the vault's reported entry price with the break-even price is not supported in general, and Section 7 must say so.

**T2. The static cap separates takeovers that cost the vault from those that do not.** If books were static and nothing else moved, the vault would lose on an inherited position exactly when `N > K_lin`. Prediction: among closed episodes with a book snapshot (15 Dec 2025 onwards), the share of episodes with a negative result is higher where `N_ep / K_lin > 1` than where it is at most 1, by at least 10 percentage points, with a 95 % bootstrap interval (resampling UTC days) that excludes zero; `K_lin` is taken at the first takeover of the episode with the notional-weighted `s_obs` of the episode. Also reported: the rank correlation between `N_ep / K_lin` and the loss rate. If the prediction fails, the static cap computed from the venue's own book does not predict the vault's realised result in ordinary takeovers; the paper must say that plainly. Either outcome leaves the theorems, which are about what a manipulator can extract, untouched; this is a test of whether the static-book quantity carries information about realised outcomes.

**T3. Static books overstate the cost of unwinding (assumption A5 on the venue's own book).** For takeovers with `N <= V20` whose episode contains no other takeover: the realised slippage of the vault's closing fills against the mid at the snapshot, divided by the static cost of walking the book for the same size. Prediction, as the paper's limitations imply for a patient seller: the median ratio is below 1. Reported with the share of the position closed within 1 minute, 1 hour and 24 hours. A median at or above 1 would mean the standing book flatters the unwind, against what the paper assumes.

**T4. No manipulation-shaped event below the cap.** Prediction: every event classed as manipulation-shaped (criteria below) that has a book snapshot has `N > K_lin`. A manipulation-shaped event with `N <= K_lin` would contradict the paper's claim that no push pays below the cap, subject to the proxy being the venue's own book.

The following are **descriptions, not tests**: the census (counts, sizes, markets, venues, share with ADL within one hour in the same market); `N` relative to the market's traded notional in the previous 24 hours and to its open interest at the nearest earlier snapshot; how the vault set closes positions (fill `direction` labels, share through internal netting, durations, prices); the distribution of `s_obs`; the vault set's total result over the year; the price move after a takeover at 1 minute, 1 hour and 24 hours measured against the vault's entry price (how often the forfeited margin covered the move); 10 Oct 2025.

The accounting identity of Theorem 1 itself (loss equals size times the move beyond the entry price) cannot be tested: with the vault's entry and exit prices it is arithmetic. What the data can test is its premise (T1).

## Manipulation-shaped events: criteria fixed in advance

An event is **manipulation-shaped** if it meets all of C1 to C5. Counts are reported after each step.

- **C1, large for its market.** `N >= 50,000` dollars and `N` is at least 1 % of the market's traded notional in the 24 hours before the takeover (1-minute candles, close times volume).
- **C2, the price kept going.** Within 60 minutes after the takeover the price moved against the vault to at least `P_m` displaced by `max(2 * s_obs, 3 %)` (1-minute candle extremes).
- **C3, the vault lost.** The episode containing the event has a negative result.
- **C4, a fresh position.** At least 80 % of the liquidated size was opened by that account in that market in the 72 hours before the takeover (its fills; `start_position` and `direction`).
- **C5, a winner on the other side.** A set of at most five other accounts, none in the vault set, that in the 72 hours before the takeover opened positions in the direction of the later move with combined size at least 50 % of `Q`, and whose fills in that market in the 24 hours after the takeover have a positive combined `realized_pnl`.

C4 and C5 need the fills of individual accounts and are evaluated only for events that pass C1 to C3. A further flag, **linked**, is reported and is not part of the definition: at least 25 % of the liquidated account's opening volume in those 72 hours was traded directly against the accounts of C5 (shared `trade_id`).

An event is an **ordinary cascade** if it is not manipulation-shaped and at least five distinct accounts were liquidated in the same market (by either method) within five minutes either side of it. Everything else is **other**. Events before 18 Nov 2025 cannot be classified (no candles or fills) and are counted as such.

No account is named. Tracked files hold counts, market names, sizes and prices; no address other than the venue's publicly listed vault addresses.

## What would count against the paper

- T1 failing: the entry-price identification in Section 7.
- T2 failing: any reading of the static cap as a predictor of realised vault losses.
- T3 at or above 1: the direction of the static-book assumption.
- T4 violated: the cap as a necessary condition, within the proxy.
- Many manipulation-shaped events that the criteria of Section 8.3 or the caps did not stop, or none at all in a year: both are reported; the second would mean the incident modelled is rare in the period, not that the model is confirmed.
