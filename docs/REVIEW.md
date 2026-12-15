# Review log, versions 0.2 to 0.2.4

Before this version was committed it was read four times by reviewers who were given the files and no account of the author's conclusions, with instructions to be hostile. The reviewers were automated (language-model agents working read-only); no person is named because none took part. Each reading had a different brief. This file records what each found and what was changed. Findings are grouped; "changed" means the paper, the code or the tables were altered, "stated" means the limit is now written into the paper, "declined" means nothing was changed and why.

## Reading A: analyst, every proof step

Checked and found correct: the identity of Theorem 1 and the transfer trigger; Theorem 2 parts 2 and 3 (the deposit cancels); the general equivalence of Theorem 3 including an unattained infimum; both quadratic minima; Corollaries 3, 5 and 6; both derivations of Theorem 4 (also by brute force on random parameters); Theorem 5 parts 1, 3 and 4 (also numerically); Propositions 1 and 2; the weighted-median statement; the constant-product formula.

| Finding | Outcome |
|---|---|
| The downward push was called "identical". It is not for the withdraw route: the extracted fraction is $(1+w)\delta-w$ and the linear cap $4wD/(1+w)^2$, which is lower. | Changed (Section 2, Corollary 1 restricted to upward pushes, `docs/THEOREMS.md` scope). |
| That the winning leg can be closed at the mark against the vault was used but not assumed. | Changed: A7 now states it; limitation 7 says it failed in March 2025. |
| Theorem 3's proof claimed $N\varphi_r-C$ as an upper bound where $\varphi_r<0$ and no transfer has happened; Theorem 2 did not state the withdraw route for $\varphi_W\le0$. | Changed (both). |
| Theorem 3's "if and only if" is over the two routes with no budget limit. | Changed: stated, with the one-line argument that dividing a leg between routes does not help. |
| The optimisation problem of Section 3, and a docstring in `model.py`, capped the withdraw route at $V$, contradicting Remark 3. | Changed (Section 3; docstring). |
| "Unprofitable at any size when $V\le s^2D$" holds on the exit route only. | Changed in the abstract, Section 6 and Section 8.4. |
| Theorem 4 part 1 is an upper bound below $\delta=s$; ADL at exactly $V$ assumes a continuous mark. | Changed. |
| Theorem 1 with a finite bucket is not path-independent once ADL has occurred. | Changed: stated for the highest push reached. $b>0$ is now a hypothesis. |
| The break-even price $p_0(1+s)$ needs the whole position to be transferred; Section 7 identifies a press "entry price" with it. | Changed: Theorem 1 part 2; Section 7 gives both readings of the reported price. |
| Theorem 5 part 2: the converse needs $\psi\ge0$ or $s=b$; the case $\sigma\le0$ was missing; hypotheses differed between paper, restatement and code. | Changed and aligned. |
| Corollary 2 is false with a proportional spot fee. | Changed: restricted to costs with $C(\delta)/\delta\to0$. |
| Corollary 1 at $L_{\max}=1$; a promised sensitivity to the 10 % or 20 % rule did not exist. | Changed (both). |
| How an account reaches $s=b$ was never explained, and every headline used it. | Changed: Section 2 explains; Section 8.2 and the tables add the count at $s=1/L_{\max}$ (174 of 175). |
| Corollary 4 counts spot cost only, and does not cover the November 2025 route. | Changed. |
| Proposition 1: the threshold is on current notional; "largest cap" should be a supremum; "proportionally larger" needs a linear book. | Changed. |
| Numbering of Theorem 4 and Proposition 1 differs between the paper and the restatement. | Stated at the top of `docs/THEOREMS.md`. |
| `griefing_factor` divides by zero at $s=0$; `safe_cap_bucket` accepts $V=0$. | Declined: both are outside the stated domains ($s>0$, $V>0$) and the functions validate their inputs elsewhere. |

## Reading B: journal referee

| Finding | Outcome |
|---|---|
| The "upper bound" is conditional on the oracle composition: the weight total left out dropped venues, Hyperliquid spot and the external perpetual input, and half of the weight is reachable exactly, so the undocumented tie rule matters in many markets. | Changed: a second, strict calculation (more than half; unobserved weight unmovable) is reported everywhere beside the main one: 172 of 174, median ratio 43.1 against 81.8. The lower bound now lets unobserved weight move for free. 77 markets are reported as depending on the tie. |
| "Only a venue cap below that fraction would stop it" confuses the level of a cap with the headroom under it. | Changed: Section 8.1 rewritten; limitation 3. |
| A1 was called a worst case; the venue's own book moves two of three mark inputs. | Changed: A1, limitation 2. |
| The abstract's 10.3 to 15.2 million ignored the paper's own highest trade (15.8 million). | Changed. |
| Three different notionals for the same position in Section 7. | Changed: the winning legs are carried as a range and the mismatch is stated. |
| "On any plausible depth the push paid for itself several times over" had no data behind it; the pool cost was taken at the last trade, not the peak. | Changed: sentence removed; arithmetic given at both prices and labelled conditional. |
| "Worst-case funding" was one hour at the cap. | Changed: wording; the ratio of costs to margin at the highest leverage is given. |
| The 174-market claim depends on the reading of the endpoint. | Changed: "on the natural reading" in the abstract and Section 8.3. |
| An inference about the level of the venue's caps was repeated without caveats. | Removed: the paper no longer estimates the level of the caps; Section 8.3 rests on Proposition 2 only. |
| The largest ratios come from nearly empty spot pairs. | Stated, with counts (22 markets below 1,000 dollars of static cost). The tables themselves were left as they are. |
| "Already the more expensive route" for the withdrawal change was an inference. | Changed: removed. |
| Fees and funding were added in absolute value. | Changed. |
| Novelty claims rested on abstracts. | Changed: Section 10 says so and claims the assembly only. |
| "Validated by a simulator" overstated; Theorem 5 and Proposition 1 are not simulated. | Changed: abstract and Section 9. |
| Missing limitations. | Changed: limitations 3, 5, 7 and 13 to 17. |

## Reading C: market-microstructure quant

Recomputed independently from the stored tables and found to match: all headline counts, shares of open interest, the counts of Section 8.3, the builder-exchange totals, the Lighter proxy. The reviewer's re-implementation reproduced every stored cap exactly.

| Finding | Outcome |
|---|---|
| The Hyperliquid spot book is price-aggregated, and evaluating it at arbitrary targets skipped the bucket containing the target: the HYPE figure was not an upper bound. | Changed: aggregated books are now bracketed bucket by bucket. HYPE went from a ratio of 174 to 54; PURR from 44 to 32. |
| Bitfinex's endpoint aggregates prices to three significant figures but was treated as exact. | Changed: same bracketing; stated in Section 8 and `DATA.md`. |
| Each venue was pushed from its own mid, not to a common target. | Changed: all venues are pushed to the oracle price times $1+\delta$. |
| "Median" was the upper middle element. | Changed: true medians (81.8, not 83.1; 75.5, not 79.4). |
| The lower bound is a minimum over grid points, not over all pushes. | Stated. |
| Quote-pair choice, symbol mapping, and "not listed" against "refused" are not distinguished. | Stated (limitation 5, Section 8). Not fixed: it needs venue symbol tables and a new snapshot. |
| Section 7: a "lower bound" above the figure used; "upper bound" from one candle; A3 "close to exact"; funding sign driven by a print after trading stopped; break-even probability not computed with Theorem 5's formula. | Changed (all five). |
| `docs/REVIEW.md` was cited before it existed; `DATA.md` understated what two files hold. | Changed. |
| One-sidedness of open interest is asserted. | Stated, with the one piece of evidence there is. (Wrong: see "Correction in version 0.2.1" below. The assertion was false and the evidence offered for it was circular.) |

## Reading D: protocol risk engineer

Checked and found consistent: the backstop threshold, A2, the mapping of the capped liquidator to Theorem 4, the logic of Proposition 2, the Lighter mapping. No order-book levels were found in tracked files.

| Finding | Outcome |
|---|---|
| The withdrawal rule floors $s$, not only $w$; the tables ignored it. | Changed (see Reading A). |
| The headline applies an uncapped backstop, which is the design before March 2025; the abstract listed the isolated liquidator as outside the model although Theorem 4 models it. | Changed: stated at the headline; abstract reworded to "the unpublished limit". |
| The delisting vote was equated with settlement at the entry price. | Changed: the documented settlement (one-hour average) and the discretionary one are separated in Sections 8.1 and 8.4. |
| "Admitted under the cap at some earlier time" ignored price moves. | Changed. |
| "Two things stand between that count and a profitable manipulation" contradicted the paper's own caveats. | Changed. |
| Defences neither modelled nor listed: the limit on the growth of open interest, market-order size limits. | Stated in Section 8.4 and limitation 3. |
| Passages that read as operational guidance: the per-market push size and venue set, the table of highest ratios, the remark on splitting across accounts, Corollary 3. | Partly changed: the remark on accounts and Section 8.1 were reworded as worst-case assumptions. The per-market tables were left exactly as they are, because whether they ship is a decision that has not been taken; the reviewer's recommendation is to publish ratios without push sizes and venue sets, or only for markets where the bound is not dominated by nearly empty pairs. |

## Correction in version 0.2.1: open interest was read as one side and counts both

Version 0.2.0 took Hyperliquid's `openInterest` field as one side of the market and compared it directly with $K^*$, which is a cap on one leg. The field counts both sides. Every ratio of open interest to a cap in version 0.2.0 was therefore twice too large, and so was every open-interest total in dollars. Reading C had flagged that the one-sidedness was only asserted; the response was to state the assumption and to support it by an argument from the published caps of builder-deployed exchanges (doubling the fractions would have put the fullest market above its cap without its being reported there). That argument assumed the field was one side in order to conclude it. It should have been tested, and was not.

How it was found. Not by the four readings. The unit was checked afterwards against trades: a trade of size $q$ changes one side of the market by at most $q$, so a one-sided field cannot change by more than $q$ across it. Three checks, two of them made with other tools on data that is not in this repository, all show changes of exactly $2q$ and none above $2q$: a live poll of 200 seconds (84 such cases on validator-operated markets, 39 on a builder-deployed exchange); a recording of 21 markets with 1,980 isolated blocks of trades (39 % at exactly twice the traded size, none above, traded sizes reproducing the venue's daily-volume field at 0.98 to 1.00); and `scripts/check_oi_unit.py` in this repository, whose stored run is `data/processed/oi_unit_check.json` and whose counts are quoted in Section 8 of the paper.

| What changed | Version 0.2.0 | Version 0.2.1 |
|---|---|---|
| Open interest compared with $K^*$ | the field | half the field (one side) |
| Markets above the static cap | 176 of 178 | 176 of 178 |
| Listed open interest (one side) held by them | 5,670.2M of 5,670.7M (two-sided figures) | 2,835.1M of 2,835.4M (99.99 % in both) |
| Median ratio of open interest to $K^*$ | 81.8 | 40.9 |
| Strict reading of the oracle | 172 of 174, median 43.1 | 171 of 174, median 21.5 (kNEIRO falls below) |
| After fees and one hour of funding | 176 of 178, median 75.5 | 176 of 178, median 37.8 |
| Every observed venue moved | 116 of 124, median 9.43 | 111 of 124, median 4.71 |
| Starting margin at initial margin | 174 of 175, median 52.0 | 174 of 175, median 26.0 |
| Markets where the venue's cap could be below $K^*$ | at most 4 of 178 | at most 4 of 178 |
| Probability of cancellation that puts the median market inside the cap (Theorem 5) | 89 % (85 % strict) | 84 % (78 % strict) |
| ACE | between the bounds | at or below the lower bound |

What did not change, and why. The caps $K^*$ are computed from spot order books and margin parameters and do not use open interest; they are identical. The theorems are statements about one leg and were always so. The statements about the venue's unpublished caps (Proposition 2) use only the yes-or-no "at cap" list and hold in whatever unit the venue keeps its caps, provided it compares like with like. The calibration against March 2025 (Section 7) does not use the field at all: its inputs are the tokens the vault inherited, reported position sizes, prices, and traded volume from candles.

What remains open. The unit of the *published caps* of builder-deployed exchanges: the documentation's wording reads as two-sided, which would make the caps directly comparable with the reported field, but no builder-deployed market was at its cap in the snapshot or in a later look, so the data cannot confirm it. Both readings are now tabulated side by side. The unit of Lighter's reported open interest was not checked; the proxy count is given on both readings.

## Version 0.2.2: closing what 0.2.1 left open

- **Evidence produced by the repository.** The paper no longer quotes the two earlier checks named above, which cannot be repeated from this repository. Its counts now come only from the stored runs of `scripts/check_oi_unit.py` (`data/processed/oi_unit_check.json`, several runs added together). The paragraph above stays as the record of how the error was found. Runs not in the stored result: one Hyperliquid run made before the trade window was widened to allow for slow answers showed two changes above twice the traded size on the builder-deployed exchange and was discarded with that version of the code; for Lighter, a first run on very quiet markets found no usable interval, and a run that found eight intervals, all at the one-sided value, was overwritten before runs were accumulated.
- **Lighter's unit: settled, one side.** Lighter's documentation does not state it. Its public trade list gives each party's position before the trade, so the change of one side over an interval is known exactly; the field's changes equal it (`data/processed/oi_unit_check_lighter.json`). The Lighter proxy is therefore given once, on the reported figure, and the halved variant of 0.2.1 is removed. The check reads an endpoint whose responses carry account identifiers; the script keeps times, sizes and position sizes in memory and stores counts only, and the README says so.
- **Unit of the builder-deployed caps: not settled.** Tried: the "at cap" list of all ten builder-deployed exchanges at the snapshot and at three later times on 15 December 2026 (always empty); the venue's documentation of the deployer actions, the info endpoint and the proposal, and one deployer's page on its caps (the definition "sum of absolute position size times mark price" and nothing more explicit); the public API for any history of caps or of the "at cap" list (none is served). A single observation of a market at its cap would settle it: the reported figure would be about equal to the cap if the cap counts both sides and about twice the cap if it counts one. Both readings stay in the table.
- **Builder-deployed exchanges with zero open interest.** Six of the ten have only delisted markets (`DATA.md`).
- **Older snapshot.** The tables of snapshot `20261214T163430Z` are removed from the tree: they held the two-sided figure under a column that now means one side. They are in the history; the manifest stays.
- **Layout.** Every page of the PDF and the web page at desktop and phone width were looked at as rendered images.

## Version 0.2.3: the unit of the published caps, and what the "at cap" list means

Version 0.2.2 left one question open: whether the published per-market cap of a builder-deployed exchange limits both sides of the market or one. It is settled, for the case measured, by an experiment on the venue's testnet on 15 December 2026 (19:47 to 20:13 UTC). Two test accounts traded with each other in one market (`tenx:SMH`, cap 1,000 dollars) until an order that would open more was refused. The reduced log is `data/processed/cap_unit_testnet.json`; `scripts/check_cap_unit.py` and `tests/test_cap_unit.py` recompute what follows from it.

- **Result.** Of 16 orders that would have opened more, 9 were filled and 7 refused with the text "Asset open interest is at cap". Valued at the larger of the oracle price and the order's price, the reported two-sided field after the largest accepted order was 990.81 dollars (0.9908 of the cap) and the smallest refused order would have made it 1,000.67 (1.0007). Under every candidate price the refusals lie between 0.986 and 1.015 of the cap in the two-sided figure, 0.493 to 0.508 on one side. A one-sided cap predicted refusal at about twice that open interest. The cap is compared with the two-sided figure, after the order.
- **Checked against the raw log before use.** The bracket was recomputed from the raw step log, not taken from its summary. Three things were noted. (1) The figure 1,000.67 depends on the price: at the oracle price the same order is worth 990.81, exactly the value of the largest accepted order, so the oracle price alone does not separate the orders (it misplaces 2 of 16) and the clean bracket exists only under the fitted price. The factor of two between the hypotheses does not depend on this. (2) The price rule, the larger of oracle and order price, is a fit to 16 orders, 5 of them with the mark recorded just before the order; other rules that agree on these orders cannot be excluded. (3) The run's own notes date it 16 December; its time stamps are 15 December in UTC, and that date is used.
- **What the experiment changed in the text.** The two readings of builder-deployed caps are replaced by one: the fullest market used 72 % of its cap at the snapshot and the median 5 % (the alternative column, 36 % and 2 %, is removed from the paper, the web page and `builder_markets.csv`).
- **The "at cap" list begins below the cap.** The market was not listed at 0.893 of its cap and was listed at 0.917 and above, in both directions; 3 opening orders were filled while it was listed. Proposition 2 had assumed that a market is listed exactly when open interest has reached its cap. It is restated with a threshold: listed exactly when open interest is at least theta times the cap, theta at most 1.
  - *Still follows, unchanged:* a market not on the list has a cap above its open interest. This needs only that a market which has reached its cap is listed. The counts are the same: the venue's cap is above the static cap in at least 174 of 178 markets (169 of 174 strict), and it can be below the static cap in at most 4 of 178.
  - *Stronger, conditionally:* if validator-operated markets use the measured threshold, an unlisted market's cap is more than 1.09 times its open interest.
  - *Weaker:* a listed market is not known to be full. For the two listed markets (SAGA, HMSTR) the cap is bounded by 1.12 times open interest, not by open interest, so by 12.6 and 191 times the static cap where the text had 11.2 and 171; and the sentence that a market at its cap admits nothing no longer applies to a market merely on the list.
- **Unit consistency for validator-operated markets.** Their caps are not published and their unit is unknown. The proposition needs only that the venue compares cap and open interest in the same unit; if that unit is two-sided, as on the market measured, the cap that is compared with the static cap (a cap on one side) is half the venue's number. This is now said where the comparison is made. The venue's test may value open interest at a price other than the mark; the smallest ratio among the 174 markets is 2.49, so no count is sensitive to a few per cent.
- **Assumed, not established.** That the main network runs the same exchange software as the testnet; that validator-operated markets are listed and capped by the same rule as a builder-deployed one; the price rule. Nothing was learned about the cap on a whole exchange or the cap on size, which were not reached. One market, one cap value, one day.
- **Formalisation.** The Lean statement of Proposition 2 is the case theta = 1. The general case is that statement applied to theta times the cap, then divided by theta; it has not been formalised and the paper says so.
- **Conduct.** Earlier versions said that no orders were sent anywhere. That remains true of the main network. The README now states the testnet experiment: 51 orders with test funds, the script that sent them, and that the stored log omits account addresses and order ids. A second market was not tested: the other candidate with a small cap refused both test accounts (the refusals are in the raw log, not in the reduced one).

## Version 0.2.4: rounding of printed bounds, and Proposition 2 machine-checked

- **A bound was rounded the wrong way.** Version 0.2.3 said the cap of the second listed market is below 191 times the static cap; the bound is 170.79 / 0.8929506 = 191.27, so 191 is not an upper bound. `scripts/build_outputs.py` now rounds every printed lower bound down and every printed upper bound up. The same fault was found and corrected in: the share of open interest in the 174 markets (99.93 % was 99.9296 %, now "at least 99.92 %"; its complement "at most 0.07 %" now 0.08 %); the strict share (80.0 % was 79.998 %, now 79.9 %); the two ends of the band in which the list begins (0.893 and 0.917 were 0.8929506 and 0.917415, now 0.8929 and 0.9175); the largest accepted and smallest refused values of the testnet run (990.81 and 1,000.67 dollars were 990.8082 and 1,000.674, now 990.80 and 1,000.68; "accepted up to 0.991" in the README, the web page and `DATA.md` now 0.990; the upper end of the refusals, 1.015, now 1.016). No count changed. The figures quoted in the entry for 0.2.3 above are left as they were written. Tables of per-market values round to the nearest figure and say so; the CSV holds full precision.
- **Proposition 2 in its threshold form is machine-checked** (`perp-lean`, commit `e0b204f`, 393 theorems audited): the general statement, the one-direction remark behind the unchanged counts, the headroom of an unlisted market, the bounds for a threshold known only within a band, and the one-side reading of a two-sided cap. The paper, `docs/THEOREMS.md` and the README no longer say it is unformalised.

## Version 0.3.0: a year of backstop liquidations in a public archive

### Deviations from `docs/EMPIRICAL_PLAN.md`, written before any outcome was computed

The plan was committed before the vault's side of the fills had been read. Reading it (who is on the other side, and under what label; no profit, price path or class count) showed that the plan's picture of the mechanism was too simple. The changes below were fixed at that point, before any of the tests was run.

1. **A backstop liquidation is settled in one of two ways, and only one is a takeover.** The plan took every fill with `liquidation_method = 'backstop'` to be a position inherited by the vault. In the fills, the other side of such a fill is either an account that takes the position (on the validator-operated venue always a child vault of the community vault) or a trader whose row is labelled `Auto-Deleveraging`: the liquidated position is closed directly against opposing traders and no vault holds it. The trade ids of the second kind are exactly the rows of the archive's ADL table, so the split is made with that table for the whole period. Events are now defined per account, market, transaction and manner of settlement, and every count is given per class: vault takeover, settled by auto-deleveraging, and (below) the vault's own position deleveraged.
2. **The vault set is not "every address on the other side".** That definition would have put more than 1,500 auto-deleveraged traders into the vault set. On the validator-operated venue the vault set is the child vaults listed by the public `vaultDetails` response that took at least 0.01 % of the vault-side notional. This leaves out one listed child, the vault's market-making strategy, which took a single backstop fill in the year and has more than a million ordinary fills; following it would have mixed market-making results into the takeover results.
3. **The vault's own positions are sometimes closed by the same mechanism.** Rows in which the liquidated account is itself a listed child vault are counted as a separate class (the vault's position deleveraged against opposing traders). Inside an episode they are closing fills of the vault like any other.
4. **Builder-deployed venues.** There the account that takes backstop positions is not the community vault but one unlisted account per venue. Their episodes are built the same way and reported separately; they are never named. Tests T2 and T3 are reported for all venues together, as pre-stated, and for the validator-operated venue alone.
5. **C3 exists only for takeovers.** An event settled by auto-deleveraging has no vault episode, so it cannot meet C3 and cannot be manipulation-shaped under the pre-stated definition. The number of such events that meet C1 and C2 is reported beside the classes, so that this is visible.
6. **C4 and C5 made computable.** C4: the share of the position held just before the liquidation that was not held 72 hours earlier is at least 80 %. C5: among the other accounts, the five largest openers in the direction of the later move in the 72 hours before, or the five largest among those with a positive result afterwards, opened at least half of `Q` together and have a positive combined result in the 24 hours after. The second set is added so that the criterion errs towards finding winners.
7. **The archive's layout.** Candles are one-minute, not one-second; the files are flat per day, not partitioned by venue and date. Neither changes a definition.

## What the review did not settle

- The spot-side cost of the March 2025 push, and the manipulator's realised result.
- The venue's numerical caps, its liquidator limit and its tie-breaking rule.
- Whether the main network, and validator-operated markets in particular, list and cap markets as the one testnet market did (threshold of the "at cap" list, unit of the cap, price used in the test).
- Whether venues that returned no book list the asset under another symbol.
- Whether publishing aggregates derived from the market-value source is within that source's terms (`DATA.md`).
