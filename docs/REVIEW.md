# What was checked, and how

This file records the checks made on the paper, the code and the tables, and what remains open. The readings in Section 1 were made by automated reviewers (language-model agents working read-only) that were given the files and no account of the author's conclusions; no person is named because none took part.

## 1. Independent readings

Four readings, each with a different brief.

- **Proofs, step by step.** Every proof was followed line by line and the closed forms were checked by brute force on random parameters: the identity of Theorem 1 and the transfer trigger; Theorem 2 (the deposit cancels on the withdraw route); the general equivalence of Theorem 3, including an infimum that is not attained; both quadratic minima; Corollaries 3, 5 and 6; both derivations of Theorem 4; Theorem 5 parts 1 to 4; Propositions 1 and 2; the weighted-median statement; the constant-product formula. The hypotheses each statement needs are listed in `docs/THEOREMS.md`, Section 8.
- **Referee.** Claims were compared with the evidence for them. The points this reading turned on are stated in the paper where they apply: the result is conditional on the oracle's composition and its undocumented tie rule (a second, strict calculation is reported beside every headline figure); the level of a cap is distinct from the headroom under it; the mark price is a median of three inputs, two of which the venue's own book moves; the largest ratios come from nearly empty spot pairs; three papers of the prior work were read as abstracts.
- **Market microstructure.** Every headline count, share of open interest, builder-exchange total and the Lighter proxy were recomputed independently from the stored tables, and the caps were reproduced by a separate implementation. Price-aggregated books (Hyperliquid spot, Bitfinex) are bracketed bucket by bucket; every venue is pushed to a common target; medians are true medians. The lower bound on a cap is a minimum over the pushes examined, not over all pushes.
- **Protocol risk.** The backstop threshold, assumption A2, the mapping of the capped liquidator to Theorem 4, Proposition 2 and the Lighter mapping were checked against the venues' documentation. The headline applies an uncapped backstop; the venue's liquidator has been capped since 2025 and the cap is not published. No order-book level is stored in a tracked file.

Two findings of these readings were declined. `griefing_factor` divides by zero at $s=0$ and `safe_cap_bucket` accepts $V=0$: both are outside the stated domains. One reading advised publishing ratios without the per-market push sizes and venue sets; the tables are published with them.

## 2. Units

- **Hyperliquid's open-interest field counts both sides.** A trade of size $q$ changes one side of a market by at most $q$. `scripts/check_oi_unit.py` polls the field, fetches the trades around each isolated change, and compares: changes of up to exactly $2q$ occur and none above (`data/processed/oi_unit_check.json`; the counts are quoted in Section 8 of the paper). Every ratio of open interest to a cap uses half the field. The caps $K^*$, the theorems, Proposition 2 and the calibration of Section 7.1 do not use the field.
- **Lighter's open-interest field counts one side.** Its public trade list gives each party's position before the trade, so the change of one side over an interval is known exactly, and the field's changes equal it (`data/processed/oi_unit_check_lighter.json`).
- **A published cap of a builder-deployed market limits the two-sided figure, and the "at cap" list begins below the cap.** Measured on the venue's testnet on 15 December 2026 in one market with a cap of 1,000 dollars (`data/processed/cap_unit_testnet.json`; `scripts/check_cap_unit.py` and `tests/test_cap_unit.py` recompute the result from the log). Of 16 orders that would have opened more, 9 were filled and 7 refused; refusals lie between 0.986 and 1.016 of the cap in the two-sided figure under every candidate price, where a one-sided cap predicts about twice that. The market was not listed at 0.8929 of its cap and listed at 0.9175. The price rule that separates all 16 orders (the larger of the oracle price and the order's price) is a fit, and the factor of two does not depend on it. Assumed, not established: that the main network runs the same exchange software, and that validator-operated markets are listed and capped by the same rule. The cap on a whole exchange and the cap on size were not reached.

## 3. Printed figures

`scripts/build_outputs.py` writes every number in the paper, the README block and the web page from the stored tables; `tests/test_tables.py` pins the headline figures. A printed lower bound is rounded down and a printed upper bound up. Per-market tables round to the nearest figure and say so; the CSV files hold full precision. Every page of the PDF and the web page at desktop and phone width were examined as rendered images.

## 4. Machine-checked statements

The algebraic statements are proved in Lean 4 in the repository `perp-lean` (commit `e0b204f`, 393 theorems audited for the axioms they use), including Proposition 2 in its threshold form. What is and is not formalised is listed in `docs/THEOREMS.md`, Section 9. The formalisation covers algebra and order-book combinatorics, not the modelling assumptions and not any number computed from data.

## 5. The takeover study (Section 7.2)

**Pre-statement.** `docs/EMPIRICAL_PLAN.md` was committed (`b607087`) before any outcome was computed: the definitions, four predictions (T1 to T4), the five criteria of a manipulation-shaped event, and what would count against the paper. What had been examined at that point is listed at the top of that file.

**Departures from the plan.** The first five were fixed after reading who is on the other side of backstop fills and before any outcome was computed (commit `77545cc`). The last two were made after a first run of the tests and change how episodes are built; results under both rules are stored.

1. *Two ways of settlement.* The plan took every backstop fill to be a position inherited by the vault. A backstop liquidation is either taken over by another account or closed directly against opposing traders by ADL; the trade ids of the second kind are exactly the rows of the archive's ADL table. Events are defined per account, market, transaction and manner of settlement, and counted per class.
2. *The vault set.* The plan defined it as every address on the other side of backstop fills, which would include every auto-deleveraged trader. It is the listed child vaults of the community vault that took at least 0.01 % of the vault-side notional. This leaves out one listed child, a market-making strategy with one backstop fill in the year.
3. *The vault's own positions closed by ADL* are a separate class of event, and closing fills inside an episode.
4. *Builder-deployed venues.* The taker is one unlisted account per venue. Its episodes are built in the same way and reported separately. T2 and T3 are reported for all venues together, as pre-stated, and for the validator-operated venue alone.
5. *C3 exists only for takeovers.* An event settled by ADL has no vault episode and cannot be manipulation-shaped; the number of such events that meet C1 and C2 is reported. C4 is computed as the share of the position held just before the liquidation that was not held 72 hours earlier. C5 is met by the five largest openers in the direction of the later move, or by the five largest among those that then gained; the second set makes the criterion easier to meet.
6. *Residual positions.* Under the plan's rule a market in which the vault set holds any position at its first fill in the archive produces no episode until that position is exactly zero. Residues of a few thousand dollars remove whole markets, among them the market of the largest loss of the year. An episode opens at any takeover made while none is open, and is kept if the position held just before it was within 1 % of the episode's peak, the tolerance the plan gives for the close.
7. *Order of fills inside one block.* The archive's trade ids do not always follow the order in which fills changed a position within one time stamp. Read in trade-id order, an episode can appear closed part-way through a block and lose the rest of its result. Fills of one account with one time stamp are chained by position (`rv_model.chain_order`).

Under the plan's stricter rule there are 115 episodes (61 on the validator-operated venue); T2 and T3 fail in the same direction (the figures are in Section 7.2 and in `results.json` under `first_run_rule`). No threshold of T1 to T4 or C1 to C5 was changed.

**What the archive cannot show.** The March 2025 incident precedes it. It has fills, not orders: placements and cancellations are not seen. It has no books of the spot venues that form the oracle, so the cost of a push cannot be measured and the cap of Section 8 cannot be computed for a past date; the static cap of Section 7.2 uses the venue's own book, 20 levels once a minute, from 15 December 2025. Daily fills begin on 18 November 2025, so 10 October 2025, which holds most of the backstop notional, is described and not tested. Open interest comes from monthly position snapshots. Maximum leverage is as of 14 December 2026. The archive is a frozen copy ending 17 November 2026 and was not checked against the venue. Criteria C1 to C5 identify a shape and cannot establish intent or common control of accounts.

## 6. Open

- The spot-side cost of the March 2025 push, and the manipulator's realised result.
- The venue's numerical caps, its liquidator limit and its tie-breaking rule.
- Whether the main network, and validator-operated markets in particular, list and cap markets as the one testnet market did (threshold of the "at cap" list, unit of the cap, price used in the test).
- Whether venues that returned no book list the asset under another symbol.
- Whether publishing aggregates derived from the market-value source is within that source's terms (`DATA.md`).
- Whether the events of Section 7.2 that meet the five criteria were deliberate.
