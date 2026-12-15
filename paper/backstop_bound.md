# A loss bound and a safe open-interest cap for liquidation-backstop vaults

*Working paper, version 0.3.0 (December 2026). Author: Patrick S J Loughran.*

## Abstract

Several perpetual-futures venues run a vault that takes over liquidated positions the order book cannot absorb. In March 2025 such a vault inherited a short position in a thinly traded token whose price was then pushed up several-fold; the unrealised loss reached roughly 10 to 13.5 million US dollars before the venue's validators force-settled the market. This paper gives a small model of that failure mode and answers three questions. (1) How much can a manipulator force the vault to lose? If the liquidated leg has entry notional $N$ and margin ratio $s$ when the push begins, and the oracle is moved by a fraction $\delta$, the vault's loss is exactly $N(\delta-s)^+$, whatever the path. (2) When is this profitable? The manipulator's profit is the vault's loss minus the cost $C(\delta)$ of moving the oracle; a second route, withdrawing unrealised profit and abandoning the winning leg, yields $N[(1-w)\delta-w]-C(\delta)$ where $w$ is the margin the venue forces the account to leave behind. (3) What open-interest cap removes the incentive? $K^* = \min_r \inf_\delta C(\delta)/\varphi_r(\delta)$; for a linear order book with depth coefficient $D$ this is $K^*=\min\{4sD,\;4wD/(1-w)^2\}$. A vault whose loss per market group is limited to $V$ (bucket isolation with auto-deleveraging) changes the cap to a piecewise expression and, on the route where the winning leg is closed against the vault, makes the attack unprofitable at any size when $V\le s^2D$. Fees, funding and a venue that cancels the gain with probability $q$ are added in closed form (for a linear book the cap becomes $4sD/(1-q)^2$), and margin tiers are bounded. The algebra is checked against a discrete-event simulator and property-based tests. Applied to public figures for the March 2025 incident the loss formula gives 10.3 million dollars at the last traded price and 15.8 million at the highest, against reported peak figures of 10 to 13.5 million; the venue's minute data and the reported position sizes put the gain on paper of the winning legs at about 10 to 11 million dollars after forfeited margin, fees and funding, before any spot-market cost, which could not be measured. A public archive of the venue's fills gives a second comparison, for the year to 17 November 2026, with four predictions fixed before the outcomes were computed. The vault took over 1,897 positions worth 440 million dollars and realised 20.8 million on them. One prediction held: every event meeting pre-set criteria of a manipulation-shaped event was above a static cap computed from the venue's own order book; those events fall in four episodes, three of which are the vault's three largest losses of the year, 2.2 million in all, and one a loss of the separate liquidator of a builder-deployed venue. Three failed: the vault receives a position at a price better than the mark in 96.8 % of takeovers and not always, being above that static cap does not predict a loss, and the standing book understated what the vault paid to unwind. On the builder-deployed venues the largest loss of the year, 1.0 million, came from a takeover below that cap. Applied to a snapshot of public order books taken on 14 December 2026, open interest, counted on one side of the market, exceeded the static cap in 176 of the 178 Hyperliquid markets that could be evaluated, which hold more than 99.9 % of listed open interest; the count is the same after fees and one hour of funding at the venue's cap, and it is 171 of 174 under a deliberately unfavourable reading of the oracle's composition and tie rule, under which the median ratio of open interest to the cap falls from about 41 to about 22. (The venue's open-interest field counts both sides of every contract; one side is half the field.) The venue does not publish its open-interest caps for these markets. A market that is not on its list of markets "at cap" has a cap above its open interest, so those caps lie above the static cap in at least 174 of the 178 markets, wherever below the cap that list begins (at about nine tenths of the cap on the one market, on the venue's testnet, where it was measured). So neither the *static* depth of the oracle venues nor the level of the venue's open-interest cap is what keeps current open interest safe in the model's terms. What protects these markets in practice lies outside what could be computed here: replenishment and arbitrage of the spot books, the composite mark price, the unpublished limit on the liquidator vault, the headroom under each cap, and the venue's discretion to settle a manipulated market. The ratios are not estimates of exploitability.

The framing is defensive: the results are a risk bound for vault depositors and a parameter rule for venue designers.

## 1. Background and verified facts

This section records what could be established from primary and reputable secondary sources. Source keys such as [S1] refer to Section 13, which lists every URL and the date it was read. Where sources disagree, or a fact could not be verified, this is stated.

### 1.1 Hyperliquid: liquidation, backstop and prices

- **Maintenance margin.** A position is liquidated when account equity falls below the maintenance margin, which is half the initial margin at the asset's maximum leverage: from 1.25 % for a 40x asset to 16.7 % for a 3x asset [S1, S2].
- **Book liquidation.** The engine first sends market orders to the order book. For positions above 100,000 USDC only 20 % is sent at first, followed by a 30-second cooldown [S1].
- **Backstop liquidation.** If equity falls below two thirds of the maintenance margin without the book having closed the position, the position and its margin are transferred to the liquidator vault, which is a component strategy of the community vault HLP. The maintenance margin is not returned to the user [S1].
- **Mark price.** Liquidations use the mark price, the median of three inputs: the oracle price plus a 150-second moving average of the gap between the venue's mid price and the oracle; the median of the venue's best bid, best ask and last trade; and a weighted median of perpetual mid prices on five centralised exchanges [S5].
- **Oracle price.** Validators publish a spot oracle price every 3 seconds: the weighted median of spot mid prices on Binance (weight 3), OKX (2), Bybit (2), Kraken, KuCoin, Gate, MEXC, Bitfinex and Hyperliquid spot (1 each), with exceptions for assets whose primary liquidity is on Hyperliquid spot, and with an external perpetual price added when fewer than three spot components exist [S4].
- **Withdrawing unrealised profit.** Margin may be withdrawn only while the remaining margin is at least `max(initial_margin_required, 0.1 * total_position_value)` [S2]. *Disagreement:* the venue's March 2025 announcement described the new rule as a "20 % margin ratio" on margin transfers [S9]; the documentation read for this paper states the 10 % form. The paper uses the documented form. The choice does not affect any tabulated figure through $w$, because the withdraw route does not bind at either value (Corollary 1); the rule matters more through what it does to $s$ (Sections 2 and 8.2).
- **Margin tiers.** Larger positions have lower maximum leverage, hence higher maintenance margin: `maintenance_margin = notional_position_value * maintenance_margin_rate - maintenance_deduction`, where the rate and the deduction depend on the tier [S3]. The public `meta` endpoint returns each market's maximum leverage and margin table [S20]. Tiers were activated between 22 May and 10 June 2025, after the incident of Section 1.2 [S40].
- **Fees and funding.** The base perpetual fee is 0.045 % for takers and 0.015 % for makers, lower at higher volume tiers [S38]. Funding is paid hourly and "capped at 0.5%/hour" [S39].
- **Auto-deleveraging (ADL).** When an account's value turns negative, profitable traders on the other side are closed against it at the previous mark price, ranked by profit and leverage [S6].
- **Order and position limits.** Market orders are limited to between 0.5 and 30 million dollars depending on maximum leverage; the contract specification lists the position limit as "N/A" [S21].
- **Open-interest caps on validator-operated markets.** No documentation page gives the cap formula; a full-text search of the documentation export on 14 December 2026 found none. The venue's statement after the incident says that the cap "is a dynamic function of global liquidity and OI on other venues including major CEXs" and that caps "will be refined to be dynamic relative to market cap" [S8]. The public API has a list of markets "at their open-interest cap" (`perpsAtOpenInterestCap`) [S41] but does not return the numerical caps: `meta` and `metaAndAssetCtxs` carry no cap field, and `perpDexLimits`, which returns the caps of builder-deployed exchanges, returns `null` for the venue's own exchange (its documentation says the empty exchange name "is not allowed"). At the cap, orders that would increase open interest are rejected; on the one market where it was measured, on the testnet, the list began at about nine tenths of the cap and orders were refused only at the cap itself (Section 8.3). A further rejection reason exists for an order that "would increase open interest too quickly" [S41]. *Could not be obtained:* the numerical cap of any validator-operated market, and the formula. Section 8.3 reports what can be inferred.
- **Open interest as reported.** The `openInterest` field of the public `metaAndAssetCtxs` response counts both sides of every contract: the long positions plus the short positions, twice the amount on either side. The documentation read here does not say so; Section 8 gives the evidence, and the script `scripts/check_oi_unit.py` repeats the check. Throughout this paper "open interest" means one side, half the field, unless the text says "as reported".
- **Delisting.** The documentation says a delisted perpetual settles at the 1-hour time-weighted oracle price [S22]. The March 2025 market was instead settled at the price at which the manipulator had opened the position [S7, S8]. Since 28 March 2025 a delisting is triggered on-chain when a quorum of stake has voted for it [S40].
- **Builder-deployed markets.** Each builder-deployed exchange has its own on-chain backstop liquidator and falls back to ADL when that liquidator cannot absorb a position [S23]. This is a form of the isolation studied in Section 6. Their open-interest caps are public: a notional cap on the whole exchange, a notional cap per market that the deployer can set, and a size cap per market, all returned by `perpDexLimits` [S41, S42]. The documentation does not say whether the notional cap per market limits both sides of the market or one; an experiment on the venue's testnet (Section 8.3) found that it limits the two-sided figure the venue reports.

### 1.2 The March 2025 JELLY incident

The venue's own account [S7, S8]: a trader "self-traded a 4M USDC JELLY position at 0.0095"; the price then rose by more than four times; the backstop liquidator took over the position; because the liquidator shared collateral with the other component strategies of the vault, ADL was not triggered; validators voted to delist the market; the vault's 24-hour profit was about 700,000 USDC at the time of the statement; holders of long positions at settlement, other than flagged addresses, were refunded "as if" settled at 0.037555.

Reported numbers, with their spread:

<!-- cols: 0.30 0.40 0.30 -->
| Quantity | Reported value(s) | Sources |
|---|---|---|
| Size of the short leg | 4M USDC (venue); 4.08M; 4.1M; 4.5M; 6M; 8M | S8; S13; S10; S15; S16; S14 |
| Offsetting long legs | 2.15M and 1.9M; "about 2.5M each" | S10; S15 |
| Price of the self-trade | 0.0095 | S8, S13 |
| Tokens inherited by the vault | "almost 400 million"; 392 million | S13; S14 |
| Vault's entry price | 0.011282 (press, citing the venue's report) | S13 |
| Peak unrealised loss of the vault | about 10M; about 12M; about 13.5M | S17; S11; S12 |
| Price at the peak | "more than 4x" (venue); about 0.05; refund price 0.037555 | S8; S13; S8 |
| Settlement price | 0.0095 | S8, S13, S14 |
| Vault result after settlement | about +700,000; +703,000 | S7; S14 |
| Vault size at the time | 230M; about 290M; about 340M two weeks earlier | S16; S13; S33 |
| Manipulator's deposits and withdrawals | 7.17M in, about 6.26M out, about 0.9M remaining | S35, S10 |
| Maximum leverage of the market | 3x (public API, market flagged delisted) | S20 |

Points of disagreement or doubt:

- The size of the short ranges from 4 to 8 million dollars across outlets. The venue's figure (4M) and the on-chain token counts (392 to 421 million tokens at 0.0095) agree with each other; the larger figures are not used.
- Two outlets give the oracle price before settlement as 0.50 [S12, S16]. This is ten times the roughly 0.05 implied by the reported fourfold rise, the refund price and the reported market capitalisation; it is treated here as an error in those reports.
- One retrospective describes the vault as having inherited a long position [S34]; every other source, including the venue, describes a short.
- Whether the manipulator removed margin to force the liquidation is stated by press reports [S14, S15, S13] but not in the venue's post-mortem [S8].
- The oracle for this market is described by one outlet as fed from decentralised exchanges [S12]. The oracle's composition for this market at the time could not be verified.
- The on-chain analysis most often cited by the press [S35] gives a short of 4.1M, longs of 2.15M and 1.9M, 7.17M deposited, about 6.26M withdrawn and about 0.9M remaining; [S10] quotes the same figures.

### 1.3 Rule changes after the incident

Announced by the venue [S8]: the liquidator vault is given "a tight cap" that is a small percentage of the vault's total value and is rebalanced less often; ADL is triggered if the liquidator's loss exceeds a threshold, instead of collateral being moved automatically from the other strategies; open-interest caps are to be made "dynamic relative to market cap"; validators vote on-chain to delist assets that fall below thresholds. Two weeks earlier, after a separate loss of about 4 million dollars on a large ETH position, the venue had raised the margin required after withdrawals and reduced maximum leverage for the largest assets [S9, S33]. Later announcements [S40]: on 28 March 2025 the chain was upgraded "to feature fully onchain validator voting for asset delisting", the action triggering automatically "when a quorum of stake has voted"; on 30 April 2025 the venue stated that the community vault "has a fourth component vault to split liquidations among two child vaults" and that "the illiquid asset liquidator has a stricter tolerance before ADL is triggered"; margin tiers followed in May and June 2025. *Could not be obtained:* a numerical value for the liquidator cap, the ADL threshold or the open-interest formula; none is published in the sources read. Section 8.4 restates each change in the model's terms.

### 1.4 Lighter: liquidation waterfall and bucket isolation

Lighter's documentation [S25] defines three margin fractions per market, close-out < maintenance < initial. Below maintenance, the engine places immediate-or-cancel orders at the account's "zero price" (the price that leaves its health unchanged). Below the close-out requirement, the public pool LLP takes over the positions, provided LLP itself stays above its own initial-margin requirement; positions it cannot take are auto-deleveraged. LLP's collateral is divided into "strategies", each covering a group of markets: a strategy's loss is limited to its allocated collateral, and if that collateral is exhausted the strategy's markets are auto-deleveraged while other strategies are unaffected [S26]. Each market's strategy is published as `strategy_index` in the public market-details endpoint, together with the margin fractions and open interest [S28]. The index price comes from a combination of oracle providers and the mark price is the median of an impact price, the index plus a capped premium, and a median of centralised-exchange mark prices [S27]. *Unverified:* the collateral allocated to each strategy, and the venues behind the index price.

### 1.5 A later incident with a different mechanism

In November 2025 a trader reportedly spent about 3 million dollars across 19 accounts building leveraged long positions in another token on the same venue, supported them with a large resting bid, then removed the bid; the positions were liquidated and the vault absorbed about 4.9 million dollars of bad debt, the trader losing the 3 million [S29]. The price was moved on the venue's own book, not through the oracle, and the trader lost money. The episode matters here for one reason: a cap that only removes the *profit* motive does not stop an actor willing to pay to damage the vault. Corollary 4 gives the loss per dollar of spot cost for the oracle route. It does not cover the November 2025 route, which moved the venue's own book; that route is outside this paper.

## 2. Model and assumptions

One perpetual market on one venue. Prices are quoted against a stable unit of account. The oracle price is $p$; initially $p=p_0$. A push is a relative move $\delta\ge 0$: $p = p_0(1+\delta)$. The analysis is written for an upward push against a short position. For a downward push against a long, $p=p_0(1-\delta)$ with $\delta\in[0,1)$, Theorem 1 and the exit route carry over with the transfer trigger $\delta>(s-b)/(1-b)$. The withdraw route does not carry over unchanged: the winning leg's notional falls to $N(1-\delta)$, the amount extracted is $N[(1+w)\delta-w]$, and the linear cap becomes $4cwD/(1+w)^2$, lower than its upward counterpart. Only upward pushes are tabulated, and Corollary 1 is stated for them.

**The manipulator** controls two accounts on the venue. The *losing* account holds a short of $Q$ contracts, the *winning* account a long of $Q$ contracts, both opened at $p_0$ against each other, so that the entry notional is $N = Qp_0$. Nothing requires the other side of the winning leg to be the manipulator's own account; this matters in Section 6.

**Venue parameters.**

- $m$: maintenance margin fraction; $0<b<m$: the margin ratio below which the backstop takes a position over ($b=\tfrac23 m$ and $m=1/(2L_{\max})$ on Hyperliquid, so $b = 1/(3L_{\max})$; $b$ is the close-out fraction on Lighter).
- $s$: the margin ratio (equity divided by $N$) of the losing account when the push begins. The venue's rules imply $s\ge b$. The tables take $s=b$, the least favourable value for the venue. An account cannot get there by withdrawing margin, which the documented rule stops at the initial margin or 10 % of position value [S2]; it can get there through losses on other positions under cross margin, through a price move before the push that the manipulator does not pay for, or by leaving the withdrawal rule as the binding constraint and accepting $s=1/L_{\max}$, three times larger. Section 7 finds $s\approx0.19$ against $b=0.11$ in the one event available. Section 8.2 reports the counts at $s=1/L_{\max}$ as well.
- $w\in[0,1)$: the margin ratio, relative to *current* notional, that an account must keep when it withdraws unrealised profit ($w=\max(1/L,0.1)$ under the documented Hyperliquid rule, where $L\le L_{\max}$ is the leverage the user has set; on Lighter the initial-margin fraction, an inference from the documented rule that an account must remain above its initial-margin requirement after any operation [S25]).
- $K$: the open-interest cap. The manipulator's leg cannot exceed it: $N\le K$. $N$ is one leg, so $K$ and every open-interest figure compared with it are measured on one side of the market (the long positions, which equal the short positions), not on the sum of the two.
- $V\in(0,\infty]$: the largest loss the backstop will absorb on this market (or market group) before the venue auto-deleverages. $V=\infty$ means the whole vault stands behind the position.

**Cost of moving the oracle.** $C(\delta)$ is the least net amount the manipulator must lose in the spot markets that feed the oracle in order to hold it at $p_0(1+\delta)$ for as long as the venue needs to act on it, including the loss on disposing of whatever was bought. $C$ is non-decreasing with $C(0)=0$. Section 5.2 specialises it.

**Assumptions.**

- **A1 (mark equals oracle).** Margin checks and liquidations use the oracle price. Real mark prices are medians that also contain the venue's own book and external perpetual prices [S5, S27]. A1 simplifies in both directions. It gives no credit for the other components holding the mark back. It also ignores that two of the three components depend on the venue's own book, which can be moved directly at a cost that is not $C(\delta)$ (the route of Section 1.5). $K^*$ is therefore a cap against the spot-oracle route only, not against every way of moving the mark.
- **A2 (backstop rule).** When the losing account's equity falls below $b$ times its notional and the book has not closed it, the vault receives the whole position and all of the account's remaining equity, positive or negative.
- **A3 (empty perp book).** No resting third-party orders absorb the liquidation. Relaxed in Remark 1.
- **A4 (no fees, funding or interest).** Fees and interest only add to the manipulator's cost. Funding can run either way: while the perpetual trades below the pushed oracle the winning long *receives* funding, as it did in March 2025 (Section 7), so A4 is a simplification and not a worst case. Theorem 5 removes it.
- **A5 (static spot books).** $C$ is computed from order books as they stand: no replenishment, no arbitrage between venues. This understates $C$, so it understates the safe cap. It is the main limitation of the numerical results and is discussed in Section 11.
- **A6 (reversion).** After the push ends the oracle returns to $p_0$.
- **A7 (the gain can be taken).** The winning leg can be closed at the pushed mark price, against the vault buying back the short it inherited or through auto-deleveraging, and the venue honours the gain. In March 2025 it did not: the market was settled at the entry price. Theorem 5 replaces the second half of A7 by a probability $q$ that the gain is cancelled; the first half, that there is someone to close against at the mark, is kept throughout and is a limitation (Section 11).

**Two ways to take money out.**

- *Exit route (E).* The losing leg is backstopped. The winning leg is then closed at the manipulated price against the vault, which must buy back the short it inherited.
- *Withdraw route (W).* The winning account withdraws all equity above $w$ times its notional at the peak and is abandoned. When the price reverts the account is bankrupt and the vault inherits it. The losing leg is irrelevant: it can be the manipulator's own fully margined account, which recovers on the reversion, or a third party. This is the pattern of the 2022 Mango Markets incident [S36].

## 3. The attack as an optimisation problem

For a route $r\in\{E,W\}$ write $\varphi_r(\delta)$ for the fraction of $N$ extracted from the venue at push $\delta$ (derived in Section 4):

$$
\varphi_E(\delta) = \delta - s, \qquad \varphi_W(\delta) = (1-w)\,\delta - w .
$$

The manipulator solves

$$
\Pi^* \;=\; \max_{r,\;N,\;\delta}\; \big[\,G_r(N,\delta) - C(\delta)\,\big]
\quad\text{subject to}\quad 0\le N\le K,\;\; \delta\ge 0,\;\; C(\delta)\le B ,
$$

with $G_E=\min\{N\varphi_E(\delta)^+,V\}$ and $G_W=N\varphi_W(\delta)^+$, where $B$ is the capital the manipulator can commit to the spot markets. The bucket limit $V$ caps the exit route; it caps the withdraw route only when the other side of the abandoned leg is the manipulator's own account (Remark 3). (The margin posted on the venue is returned or already counted in $\varphi_r$, so it is a financing requirement, not a cost.) The venue's problem is the converse: choose $K$, and possibly $V$, $s$ and $w$ through its margin rules, so that $\Pi^*\le 0$. The theorems below take $B=\infty$; a finite budget only shrinks the set of pushes.

The objective is linear in $N$ up to the bucket limit, so the manipulator always takes $N=K$ when $V=\infty$. The whole question is then one-dimensional: does the line $N\varphi_r(\delta)$ rise above the cost curve $C(\delta)$ anywhere?

## 4. The loss bound

**Theorem 1 (loss of the backstop).** Assume A1 to A4 and let the losing account have entry notional $N$ and margin ratio $s\ge b>0$ when the push begins. For every price path that reaches $p_0(1+\delta)$ (with a finite bucket $V$, for every path on which $\delta$ is the highest push reached so far: once auto-deleveraging has closed the position the loss stays at $V$):

1. the vault's mark-to-market loss on the inherited position is $L(\delta) = \min\{N(\delta-s)^+,\,V\}$;
2. if the whole position is transferred ($Q_v=Q$, which A3 ensures), the vault's break-even price is $p_e = p_0(1+s)$, independent of the price at which the transfer happened, and $L = Q\,(p-p_e)^+$ when $V=\infty$;
3. for a manipulator limited to spot capital $B$, the loss is at most $N\,(C^{-1}(B)-s)^+$, where $C^{-1}(B)=\sup\{\delta: C(\delta)\le B\}$.

*Proof.* Let the transfer happen when the mark is $p_1=p_0(1+g)$. The losing account's equity is then its starting equity less its loss, $e_1 = sN - Q(p_1-p_0) = N(s-g)$, which may be negative if the price jumped through the threshold. By A2 the vault receives a short of $Q$ contracts marked at $p_1$ together with $e_1$. At any later price $p=p_0(1+\delta)$ the vault's profit and loss is $e_1 - Q(p-p_1) = N(s-g) - N(\delta-g) = -N(\delta-s)$. The term in $g$ cancels, which proves path-independence and (1) for $V=\infty$; the bucket limit caps the loss at $V$ by definition. Setting the profit and loss to zero gives $p_e=p_0(1+s)$, which is (2). The transfer does happen before the loss region is reached: the trigger is $N(s-g) < b\,N(1+g)$, that is $g > (s-b)/(1+b)$, and $(s-b)/(1+b) < s$. For (3), a manipulator with budget $B$ can reach at most $\delta=C^{-1}(B)$ and $L$ is non-decreasing in $\delta$. $\blacksquare$

**Remark 1 (order-book absorption).** If resting third-party asks on the perpetual book take $Q_a$ contracts of the liquidation before the backstop acts, the vault inherits $Q_v = Q-Q_a$. The makers who sold are now short, and the total is conserved whatever the fill prices: the vault's profit and loss plus the makers' mark-to-market profit and loss equals $-N(\delta-s)$. The vault's own loss does not rise if every fill is at or below the final price $p_0(1+\delta)$, since each maker then loses (or breaks even) on what it sold. It can rise otherwise: a fill above the final price is a gain to the maker, paid out of the liquidated account's remaining equity, which the vault would have received. For example, with $Q=10$, $p_0=100$, $s=1/10$, a transfer at 120 and a final price of 125, the vault loses 150 with no absorption and 175 if 5 contracts are first filled at 130 (the makers gain 25). A liquidation that fills only up to the account's bankruptcy price $p_0(1+s)$, as in the simulator, satisfies the condition whenever $\delta\ge s$. Book depth on the perpetual therefore changes who bears the loss, not the manipulator's gain. This is why the cap in Section 5 does not depend on the perpetual's own depth. (The simulator checks the conservation and, for fills below the final price, the reduction; see Section 9.)

**Remark 2 (unbounded without a budget).** With $V=\infty$ the loss has no upper bound in $\delta$. What bounds it is the manipulator's cost, which is the subject of the next section, or a bucket limit, which is the subject of Section 6.

## 5. Profitability and the safe cap

### 5.1 Profit

**Theorem 2 (profit of the manipulator).** Assume A1 to A7 and $V=\infty$.

1. *Exit route.* For every $\delta\ge 0$ at which the losing leg has been transferred to the vault, in particular for every $\delta\ge s$, the manipulator's profit is $\Pi_E = N(\delta-s) - C(\delta)$; for $\delta\ge s$ this is the vault's loss less the cost of moving the oracle. If the push stops before the transfer, the profit is $-C(\delta)$.
2. *Withdraw route.* If $(1-w)\delta \le w$ nothing beyond the deposit can be withdrawn and the route yields $-C(\delta)$. If $(1-w)\delta > w$ the manipulator's profit is $\Pi_W = N[(1-w)\delta - w] - C(\delta)$, and the vault's realised loss after the reversion is $N[(1-w)\delta-w]$.
3. Doing both (backstopping the losing leg and abandoning the winning leg) yields $\Pi_W - sN$ and is dominated by the withdraw route alone.

*Proof.* (1) The losing account forfeits its whole equity $sN$ (A2). The winning account gains $Q(p-p_0)=N\delta$ and realises it by selling to the vault at $p$. Net on the venue: $N\delta - sN$; net of the spot cost: $\Pi_E$. If the push stops before the transfer, the two legs offset and only the spot cost remains. By Theorem 1 the venue-side gain equals the vault's loss, as it must, the perpetual being zero-sum. (2) At the peak the winning account's equity is its deposit plus $N\delta$ and its notional is $N(1+\delta)$; it may withdraw everything except $wN(1+\delta)$, so it takes out its deposit plus $N\delta - wN(1+\delta)$. On the reversion (A6) the account's remaining equity is $wN(1+\delta)-N\delta<0$; it is liquidated and, by A2 and A3, the vault inherits it and bears the shortfall $N\delta - wN(1+\delta)$. A fully margined losing leg returns to zero profit and loss at $p_0$. (3) follows by adding the forfeited $sN$. $\blacksquare$

Both routes have the form $\Pi_r = N\varphi_r(\delta) - C(\delta)$. The exit route needs the vault (or someone) to trade at the manipulated price; the withdraw route needs only the venue's willingness to pay out unrealised profit, and its loss is realised later, on the way down.

### 5.2 The cost of moving a weighted-median oracle

For a single spot venue let $A(x)$ be the quote value of asks priced within a fraction $x$ above the mid, and similarly $B(x)$ for bids. Buying every ask up to $p_0(1+\delta)$ and later selling the same quantity into the bids loses

$$
C_i(\delta) \;=\; \int_0^{\delta} x\,dA(x) \;+\; \int_0^{y(\delta)} x\,dB(x), \qquad B(y(\delta)) = A(\delta),
$$

to first order in the quantities (the code computes the exact discrete sum). For a *linear book*, $A(x)=B(x)=Dx$, this is $C_i(\delta)=D\delta^2$. We write $C(\delta)=c\,D\,\delta^2$ with $c=1$ for the round trip and $c=\tfrac12$ if the inventory is only marked at $p_0$ and not sold (the definition of manipulation cost used in [S31]).

A weighted median moves to the target as soon as venues holding at least half the weight are at the target. If venues are independent (no arbitrage), the cheapest way is to move the cheapest such set:

$$
C_{\text{maj}}(\delta) \;=\; \min_{S:\; \sum_{i\in S}\omega_i \,\ge\, \frac12\sum_i \omega_i}\;\; \sum_{i\in S} C_i(\delta).
$$

If arbitrage ties all venues together the manipulator must move all of them: $C_{\text{all}}(\delta)=\sum_i C_i(\delta)$. The truth lies between the two; for linear books $D_{\text{maj}}=\min_S\sum_{i\in S}D_i \le D \le \sum_i D_i = D_{\text{all}}$. Whether a real oracle moves at exactly half the weight depends on its tie-breaking rule, which is not documented; the convention used here (at least half) is the one more favourable to the manipulator.

### 5.3 The safe cap

**Theorem 3 (safe open-interest cap).** Under the assumptions of Theorem 2, with $s>0$, $0<w<1$, $C(\delta)\ge 0$ and no budget limit, no push is strictly profitable on either route for any attackable notional $N\le K$ if and only if

$$
K \;\le\; K^* \;=\; \min_{r\in\{E,W\}}\;\; \inf_{\delta:\;\varphi_r(\delta)>0}\; \frac{C(\delta)}{\varphi_r(\delta)} .
$$

For a linear book, $C(\delta)=cD\delta^2$:

$$
K^* \;=\; \min\Big\{\,4\,c\,s\,D\;,\;\; \frac{4\,c\,w\,D}{(1-w)^2}\Big\},
$$

the first term attained at $\delta_E=2s$ and the second at $\delta_W = 2w/(1-w)$.

*Proof.* By Theorem 2 the profit on route $r$ equals $N\varphi_r(\delta)-C(\delta)$ wherever $\varphi_r(\delta)>0$, and is at most $-C(\delta)\le0$ wherever $\varphi_r(\delta)\le 0$. Dividing a leg between the two routes at one push gives a profit that is linear in the division, so it does no better than the better route alone. Where $\varphi_r(\delta)>0$, $\Pi_r\le0$ if and only if $N\le C(\delta)/\varphi_r(\delta)$. So no push is profitable for a given $N$ if and only if $N\le K^*$, and this holds for every $N\le K$ if and only if $K\le K^*$. (If the infimum is not attained, $N=K^*$ still has no strictly profitable push, since $N\varphi_r(\delta)\le C(\delta)$ for every $\delta$.) For the quadratic cost, $\delta^2/(\delta-s)$ has derivative $\delta(\delta-2s)/(\delta-s)^2$, which vanishes on $\delta>s$ only at $\delta=2s$, a minimum, with value $4s$. Likewise $\delta^2/((1-w)\delta-w)$ is minimised at $\delta=2w/(1-w)$ with value $4w/(1-w)^2$. $\blacksquare$

**Corollary 1 (venue parameters, upward push).** With $s=b=1/(3L_{\max})$ and $w=\max(1/L_{\max},0.1)$, the exit route binds for every $L_{\max}>1$ (at $L_{\max}=1$, $w=1$ and the withdraw route does not exist) and

$$
K^* \;=\; \frac{4\,c\,D}{3\,L_{\max}} .
$$

If the venue's rules prevent the losing account from reaching the backstop threshold other than through the push itself, so that $s=1/L_{\max}$, the cap is three times larger, $4cD/L_{\max}$, still below the withdraw-route cap $4cwD/(1-w)^2$ because $w\ge 1/L_{\max}$.

**Corollary 2 (the margin buffer is what makes a cap possible).** If $s=0$ and $C(\delta)/\delta\to0$ as $\delta\to0$, as for a linear book, then $K^*=0$: gain is linear in $\delta$ and cost of higher order, so some small push is always profitable. Without proportional costs (Theorem 5) a positive cap exists only because the manipulator must forfeit margin.

**Corollary 3 (best response above the cap).** For a linear book, $V=\infty$, exit route and $N>4csD$, the profit-maximising push is $\delta^*=N/(2cD)$ with profit $N^2/(4cD)-Ns$ and vault loss $N\,(N/(2cD)-s)$.

**Corollary 4 (loss per dollar of spot cost).** On the exit route the ratio of the vault's loss to the manipulator's spot cost, $N(\delta-s)/(cD\delta^2)$, is largest at $\delta=2s$, where it equals $N/(4csD)$, which is $N/K^*$ when the exit route binds. The ratio of open interest to the safe cap is therefore also the largest loss that can be imposed per dollar of spot cost, whether or not the actor profits. The forfeited margin $sN$ is an additional outlay that this ratio does not count.

**Corollary 5 (convex power-law cost).** If $C(\delta)=\kappa\,\delta^{\gamma}$ with $\gamma>1$, the exit-route cap is $\kappa\,\gamma^{\gamma}s^{\gamma-1}/(\gamma-1)^{\gamma-1}$, attained at $\delta=\gamma s/(\gamma-1)$.

**Numerical procedure.** When the books are not linear, evaluate $C(\delta)$ on a grid directly from the order books (Section 5.2), divide by $\varphi_r(\delta)$, and take the minimum. This is what `scripts/compute_table.py` does. If the book data are truncated, the minimum is only over the pushes the data cover, and the largest push examined must be reported with the result.

### 5.4 Fees, funding and a venue that may cancel the gain

Three things left out so far change the manipulator's side of the ledger. Let $f_o\ge0$ be the fees paid to open both legs, per unit of $N$; $f_c\in[0,1)$ the fee rate on closing the winning leg, charged on its notional $N(1+\delta)$; $\psi$ the net funding paid by the winning leg while the push is held, per unit of the same notional (negative if received); and $q\in[0,1)$ the probability that the venue settles the market at the entry price before the winning leg is closed. In that event the winning leg gains nothing and pays no closing fee, the margin forfeited by the losing leg is not returned, and the opening fees, the funding and the spot cost have already been paid. This is what happened in March 2025 (Section 7). The probability $q$ is taken as a number that does not depend on $N$ or $\delta$, and the manipulator as risk-neutral; both are simplifications.

**Theorem 5 (cap with fees, funding and discretionary settlement).** Assume A1 to A3, A5, the exit route, $V=\infty$ and the quantities just defined. Write

$$
\alpha = (1-q)(1-f_c)-\psi, \qquad \sigma = s+f_o+(1-q)f_c+\psi .
$$

1. The manipulator's expected profit is $N(\alpha\delta-\sigma)-C(\delta)$ for every $\delta$ at which the losing leg has been transferred.
2. If $\alpha\le0$ no push has positive expected profit at any size. If $\alpha>0$ and $\sigma>0$, no push has positive expected profit for any $N\le K$ if $K\le K^*_5=\inf_{\delta>\sigma/\alpha}C(\delta)/(\alpha\delta-\sigma)$; the converse holds when $\psi\ge0$ or $s=b$, so that the losing leg has been transferred at every push with positive gain. If $\alpha>0$ and $\sigma\le0$ (funding received exceeds the forfeited margin and the fees) every push after the transfer has a positive gain per unit of notional, and for a cost with $C(\delta)/\delta\to0$ the cap is zero.
3. For a linear book with a proportional spot fee, $C(\delta)=E\delta^2+\kappa\delta$ with $E>0$ and $\kappa\ge0$,
$$
K^*_5=\frac{2E\delta^\circ+\kappa}{\alpha},\qquad \delta^\circ=\frac{\sigma+\sqrt{\sigma^2+\alpha\kappa\sigma/E}}{\alpha}.
$$
4. With $\kappa=0$ this is $4E\sigma/\alpha^2$. With no fees and no funding it is $K^*(q)=4sE/(1-q)^2$.

*Proof.* (1) With probability $1-q$ the winning leg closes at the pushed price and receives $N\delta$ less the closing fee $f_cN(1+\delta)$; with probability $q$ it receives nothing. In both cases the manipulator has paid $sN$ of forfeited margin, $f_oN$ of opening fees, $\psi N(1+\delta)$ of funding and $C(\delta)$ in the spot markets. The expectation is $N[(1-q)(\delta-f_c(1+\delta))-s-f_o-\psi(1+\delta)]-C(\delta)$, and collecting the terms in $\delta$ gives $\alpha\delta-\sigma$. (2) As in Theorem 3 with $\varphi$ replaced by $\alpha\delta-\sigma$. Since $\alpha+\sigma=1-q+s+f_o>0$, $\alpha\le0$ forces $\sigma>0$ and the gain is never positive. For the converse, with $\psi\ge0$ one has $\sigma\ge s$ and $\alpha\le1$, so $\delta>\sigma/\alpha$ implies $\delta>s$, where the transfer has happened (Theorem 1); with $s=b$ it has happened at every $\delta>0$. (3) Let $g(\delta)=(E\delta^2+\kappa\delta)/(\alpha\delta-\sigma)$ on $\delta>\sigma/\alpha$. The numerator of $g'$ is $(2E\delta+\kappa)(\alpha\delta-\sigma)-\alpha(E\delta^2+\kappa\delta)=\alpha E\delta^2-2E\sigma\delta-\kappa\sigma$, a quadratic with one positive root, $\delta^\circ$, which exceeds $\sigma/\alpha$; $g'$ is negative before it and positive after, so it is the minimum. At a stationary point $g=C'(\delta)/\alpha$, which is the value stated. (4) Substitution: $\kappa=0$ gives $\delta^\circ=2\sigma/\alpha$. $\blacksquare$

**Corollary 6 (how much discretion is needed).** For a linear book without fees, a leg of $N=\rho\cdot4sE$ with $\rho>1$ has no push with positive expected profit if and only if $q\ge1-\rho^{-1/2}$. A market whose open interest is 100 times its static cap is inside the cap only when the gain is cancelled with probability at least 90 %.

For the spot fee: buying asks of quote value $A(\delta)$ and selling the same quantity costs about $2f_sA(\delta)$ at a fee rate $f_s$ per side, so $\kappa=2f_sD$ for a linear book. Section 8.1 applies the theorem with documented fee rates and the funding cap.

### 5.5 Margin tiers

Hyperliquid's maintenance margin for one position depends on its notional through a schedule of tiers [S3]: lower bounds $0=n_0<n_1<\dots<n_k$ with maximum leverage $L_0>L_1>\dots>L_k$, rate $\rho_j=1/(2L_j)$, and $\text{mm}(N)=\rho_jN-d_j$ for $n_j\le N<n_{j+1}$, where $d_0=0$ and $d_j=d_{j-1}+n_j(\rho_j-\rho_{j-1})$. Let $b(N)=\tfrac23\,\text{mm}(N)/N$ be the backstop threshold of a single account holding notional $N$, and write $K^*(s)=\inf_{\delta>s}C(\delta)/(\delta-s)$.

**Proposition 1 (tiers).** (i) $\text{mm}$ is continuous and $b$ is non-decreasing, with $b(N)=b_0=1/(3L_0)$ for $N\le n_1$ and $b(N)\le b_{\text{top}}=1/(3L_k)$ for every $N$. (ii) If the leg may be divided among accounts each holding less than $n_1$, Theorems 1 to 3 hold with $s=b_0$: the tiers do not change the safe cap. (iii) If the whole leg must sit in one account, the supremum $K_1$ of the caps $K$ such that no $N\le K$ has a profitable push on the exit route satisfies $K^*(b_0)\le K_1\le K^*(b_{\text{top}})$.

*Proof.* (i) The deductions are defined so that the two linear pieces agree at each $n_j$. On tier $j$, $\text{mm}(N)/N=\rho_j-d_j/N$ with $d_j\ge0$, which is non-decreasing in $N$ and below $\rho_j\le\rho_k$; continuity joins the pieces. (ii) Each account is in the first tier, so each can start the push with margin ratio $b_0$, and the legs add. (iii) $K^*(s)$ is non-decreasing in $s$, because $C(\delta)/(\delta-s)$ is. A single account with notional $N$ cannot start below $b(N)$, and one that starts at $b(N)$ is transferable at every push because $b$ is non-decreasing in the notional, so by Theorems 1 and 3 it has a profitable push if and only if $N>K^*(b(N))$. If $N\le K^*(b_0)$ then $N\le K^*(b(N))$, so there is none; if $N>K^*(b_{\text{top}})$ then $N>K^*(b(N))$, so there is one. $\blacksquare$

Nothing in the documentation read here ties the tiers to the actor and not to the account, and the November 2025 episode of Section 1.5 involved 19 accounts. A bound that is meant to hold in the worst case therefore has to use part (ii), and the tables use $s=b_0$. Section 8.2 reports the single-account upper bound $K^*(b_{\text{top}})$ as well.

### 5.6 What the list of markets "at their cap" implies

**Proposition 2 (bounds on an unpublished cap).** Let $K_v>0$ be the venue's cap on a market and $O\ge 0$ its open interest, both in the same units and read at the same instant, and suppose the venue lists the market as being at its cap exactly when $O\ge\theta K_v$, for a threshold $0<\theta\le 1$. Then (i) for a market that is not listed, $K_v>O/\theta\ge O$, so $O>K^*$ implies $K_v>K^*$; (ii) for a listed market, $K_v\le O/\theta$.

*Proof.* Not listed means $O<\theta K_v$, and $\theta\le 1$ gives $O/\theta\ge O$. Listed means $O\ge\theta K_v$. $\blacksquare$

The rule by which the venue lists a market is not documented. On the one market where it was measured, a builder-deployed market of the venue's testnet (Section 8.3), the list began between 0.8929 and 0.9175 of the cap, and orders were refused only at the cap. Four remarks:

- *The conclusion $K_v>O$ of part (i) does not depend on $\theta$.* It uses one direction only, that every market whose open interest has reached its cap is listed, which holds for any $\theta\le 1$. This is the part that allows the comparison of Section 8.3 without knowing any cap, and the counts there rest on it alone. With $\theta<1$ an unlisted market also has headroom $K_v-O>(1/\theta-1)\,O$.
- *Part (ii) carries the factor $1/\theta$.* A listed market need not be at its cap: its open interest lies at $\theta K_v$ or above, and the cap can be up to $O/\theta$. It is an upper bound only: open interest can fall only as positions close, so a cap that has been lowered since the positions were opened can sit well below $O$.
- *Units.* Nothing is assumed about the unit of $K_v$ and $O$ except that it is the same for both. If the venue compares a cap on the two-sided figure with two-sided open interest, as it did on the market measured, halving both gives the same inequalities for one side, and $K_v$ then stands for half the venue's number when it is compared with $K^*$, which is a cap on one side.
- *What is not established.* The threshold was measured on a builder-deployed market of the testnet. That validator-operated markets on the main network are listed by the same rule, with the same threshold, is an assumption; only the weaker hypothesis of the first item is needed for the counts.

## 6. Bucket isolation

Suppose the backstop's loss on this market, or on the group of markets that share a collateral bucket, is limited to $V$; beyond that the venue auto-deleverages the vault's position against the winning side at the price where the bucket is exhausted. This is the design documented by Lighter [S26], the design announced by Hyperliquid for its liquidator vault after March 2025 [S8], and the design of builder-deployed exchanges [S23].

**Theorem 4 (isolated bucket).** Assume A1 to A5 and A7, the exit route, $s>0$, $0<V<\infty$, a linear book with cost $E\delta^2$, $E=cD>0$, and that the winning side that is auto-deleveraged is the manipulator's own account. Then:

1. the vault's loss is at most $V$ and the manipulator's profit is at most $\min\{N(\delta-s)^+,V\}-E\delta^2$, with equality for $\delta\ge s$;
2. over all $N$ and $\delta$ the profit is at most $(V-Es^2)^+$;
3. the safe cap is
$$
K^*(V) \;=\;
\begin{cases}
\infty, & V\le s^2E,\\[2pt]
\dfrac{V}{\sqrt{V/E}-s}, & s^2E< V< 4s^2E,\\[8pt]
4sE, & V\ge 4s^2E .
\end{cases}
$$

*Proof.* (1) Auto-deleveraging closes the vault's short against the winning long at the price at which the vault's loss equals $V$ (the mark is taken as continuously monitored; with a price published every few seconds the loss can overshoot $V$ by one update's move), so the long's gain net of the forfeited margin is capped at $V$. (2) For a given $\delta$ the gain is at most $V$, and it is zero unless $\delta>s$, in which case the cost exceeds $Es^2$. (3) Let $\delta_V = s+V/N$ be the push that exhausts the bucket and $\delta^*=N/(2E)$ the unconstrained optimum. If $\delta^*\le\delta_V$ the bucket does not bind and the attack is profitable exactly when $N>4sE$ (Theorem 3). If $\delta^*>\delta_V$ the best push is $\delta_V$, with profit $V-E(s+V/N)^2$, which is positive exactly when $\sqrt{V/E}>s+V/N$, that is when $V>s^2E$ and $N>V/(\sqrt{V/E}-s)$. The bucket binds, $\delta^*>\delta_V$, exactly when $N^2-2EsN-2EV>0$; at $N=4sE$ this reads $V<4s^2E$, and the left side increases in $N$ thereafter. Hence for $V\ge4s^2E$ the first notional above $4sE$ is already profitable and unconstrained, while for $s^2E<V<4s^2E$ every $N$ between $4sE$ and $V/(\sqrt{V/E}-s)$ is in the binding regime and unprofitable. The two thresholds are ordered consistently: writing $v=V/(s^2E)$, $V/(\sqrt{V/E}-s) = sE\,v/(\sqrt v-1)\ge 4sE$ for every $v>1$, with equality at $v=4$, so no notional at or below $4sE$ is profitable in either regime. For $V\le s^2E$ no push is profitable by (2). (The step "already profitable" for $V\ge4s^2E$ is written out, together with a second derivation that has no case split, in `docs/THEOREMS.md`.) $\blacksquare$

Two consequences for design. First, a bucket smaller than $s^2E$ removes the profit motive on the exit route at *any* open interest (the withdraw route is the subject of Remark 3): the manipulator cannot recover even the cost of pushing the price through the forfeited margin. Second, a bucket only helps the cap when it is small relative to the market's depth, $V<4s^2E$; a large bucket leaves $K^*=4sE$ unchanged and merely limits the loss.

**Remark 3 (what the bucket does not do).** The bound on *profit* relies on the auto-deleveraged counterparty being the manipulator. On the withdraw route the manipulator has already taken the money out when the loss appears; if the other side of the open interest is held by third parties, the bucket caps the vault's loss at $V$ and the remainder is taken from those third parties through auto-deleveraging. Bucket isolation protects depositors in every case; it protects other traders only in combination with a withdrawal floor $w$ large enough to close the withdraw route, $K\le 4cwD/(1-w)^2$.

## 7. Comparison with events

### 7.1 The March 2025 incident

Historical order books for the token are not available, so the spot-side cost $C$ cannot be calibrated. The loss side can, and so can every venue-side term of the profit. The inputs are the reported figures of Section 1.2; the arithmetic is reproduced by `scripts/jelly_calibration.py`.

<!-- GENERATED:JELLY:BEGIN -->
<!-- cols: 0.42 0.33 0.25 -->
| Step | Arithmetic | Result (USD) |
|---|---|---|
| Entry notional of the inherited position, $N$ | 392M tokens x 0.0095 | 3.724M |
| Break-even price over entry price, minus one: the forfeited margin ratio $s$ | 0.011282 / 0.0095 - 1 | 0.1876 |
| Loss at the refund price 0.037555 ($\delta$ = 2.953) | 3.724M x (2.9532 - 0.1876) | 10.30M |
| Loss at about 0.05 ($\delta$ = 4.263) | 392M x (0.05 - 0.011282) | 15.18M |
| Price implied by a reported loss of 10M / 12M / 13.5M | 0.011282 + loss / 392M | 0.0368 / 0.0419 / 0.0457 |
| Result at the settlement price 0.0095 | 392M x (0.011282 - 0.0095) | +698.5k (reported: about +700k, +703k) |

Reading the table:

- **Order of magnitude.** Between the refund price and the approximate peak the formula gives a loss of 10.30M to 15.18M. The reported peak figures are 10M, 12M and 13.5M. The two larger figures fall inside the model's range and correspond to prices of 0.0419 and 0.0457, both between the refund price and the reported peak; the rounded 10M figure sits 3 % below the lower end. The venue's own trade data (below) show a highest trade of 0.051695, at which the formula gives 15.84M, above every reported figure: either the reports were taken before the highest trade, or the mark price used for the vault's account stayed below the last traded price, or both. The range the formula supports is therefore 10.3M (last trade) to 15.8M (highest trade), and the reported peak figures lie inside it.
- **Sign and size at settlement.** Settling at 0.0095 gives the vault a gain of 698.5k, against the venue's "about 700k" and the tracker's 703k. Conversely, the tracker's 703k implies an entry price of 0.011293, within 0.1 % of the 0.011282 reported separately.
- **The margin ratio.** The implied $s$ of 0.188 lies between the backstop threshold for a 3x market, $b$ = 0.111, and the initial margin at maximum leverage, 0.333. It is close to the 20 % margin ratio on transfers that the venue had announced two weeks earlier [S9]. This is consistent with margin having been withdrawn down to that floor before the push, as the press reported, but does not prove it. The reading rests on one identification: that the 0.011282 reported as the vault's "entry price" is its break-even price $p_e$ in the sense of Theorem 1, which the 698.5k check at settlement supports. If it were instead the mark price at the moment of transfer, the account would have started with $s$ of about 0.32, close to the initial margin at 3x, and no margin would have been withdrawn. The two readings give the same loss figures in the table, which depend only on the 392M tokens and the 0.011282.
- **What depth would have been needed.** *Estimate, extrapolating a linear book over a move of several hundred percent.* A loss of 12M at $\delta$ = 3.41 exceeds the cost of the push if $D$ < 1.03M, that is if the venues carrying half the oracle weight held less than about 10.3k of asks per 1 % of price. For the inherited position to have been inside the safe cap $4sD$, $D$ would have had to be at least 8.38M with $s=b$, or 4.96M with the implied $s$: roughly 49.6k to 83.8k of asks per 1 %.

**The cost and profit side.** The venue's public API still serves the one-minute candles and hourly funding of this market for 26 March 2025 [S20]; `scripts/pull_jelly_history.py` reads them and `data/processed/jelly_event.json` holds the aggregates used here. Trades on the perpetual stop at 15:15 UTC at 0.037555, the price the venue later used for refunds. Candles give traded volume per minute, not positions, so the opening and the takeover are identified by volume and are estimates.

<!-- cols: 0.46 0.30 0.24 -->
| Quantity | Source or arithmetic | Value |
|---|---|---|
| Tokens traded in the busiest minute before the takeover (12:53 UTC); notional at the entry price | venue candles [S20] | 430.8M; 4.09M |
| Tokens traded in the busiest minute of 13:00 to 13:10 UTC (13:03), taken as the takeover | venue candles [S20] | 33.6M (7.8% of the row above) |
| Tokens traded on the perpetual from that minute to the last trade | venue candles [S20] | 78.6M (20% of the vault's 392M) |
| Highest trade (0.051695, $\delta$ = 4.44): loss by Theorem 1 | 392M x (0.051695 - 0.011282) | 15.84M |
| Last trade (0.037555, $\delta$ = 2.95): gain of the winning legs | 3.72M to 4.06M x 2.953 | 11.00M to 11.99M |
| Margin forfeited on the liquidated leg | 392M x (0.011282 - 0.0095) | 698.5k |
| Perpetual fees at today's base rates (open both legs, close the winning legs) | [S38] | 8.9k to 9.7k |
| Funding paid by the winning legs at the 13:00, 14:00 and 15:00 UTC prints | hourly rates sum to 0.0112 % [S20] | 1.6k to 1.8k |
| Gain on paper at the last trade, before any spot cost | gain - forfeited margin - fees - funding | 10.29M to 11.28M |
| Realised result on the venue after the forced settlement | deposits, withdrawals and balance left [S35, S10] | about -0.9M to about 0 |

The size of the winning legs is given as a range because the reports do not reconcile: the press gives longs of 4.06M [S13]; the vault settled 392M tokens, 3.72M at the entry price; the busiest minute before the takeover traded 430.8M tokens, and that less the takeover minute is 397.1M, above the 392M settled. The forfeited margin is computed on the 392M tokens.

What the event data fix, and what they leave open:

- **Timing.** The busiest minute came 10 minutes before the minute taken as the takeover, and the highest trade 56 minutes after it; the delisting was announced at 15:45 UTC [S7]. The push was held for more than two hours.
- **Assumption A3 (empty book).** From the takeover to the last trade the whole perpetual market traded 20% of the vault's position. This is consistent with A3: the vault did not, and on that volume could not, buy its short back on the venue. Traded volume is not resting depth, so this is not a measurement of the book.
- **Fees and funding (A4).** Fees and the three funding prints while the market traded come to 10.5k to 11.4k, against a gain of 11.00M to 11.99M. The 16:00 UTC funding print was -0.050 % (longs would receive 8.0k); it came after the last trade and after the delisting notice, and whether it was applied to these positions is not known, so it is left out. The largest hourly rate that day, in absolute value, was 0.050 %, against a documented cap of 0.5 % [S39]. The fee rates are today's; those in force in March 2025 were not verified.
- **The spot side could not be measured.** The token traded mainly in on-chain pools; the composition of the oracle for this market could not be verified (Section 1.2). Minute-level pool history for March 2025 is not served by the free public source tried (the request was refused, HTTP 401), and no order-book history exists for it. What follows is conditional arithmetic, not a measurement. In a constant-product pool with quote-side reserve $y_0$, moving the price by a factor $r$ and marking the tokens bought at the old price costs $y_0(\sqrt r + 1/\sqrt r - 2)$ (from the constant-product rule: the reserves go from $(x_0,y_0)$ to $(x_0/\sqrt r, y_0\sqrt r)$). This is the mark-to-market cost in the sense of [S31], the $c=\tfrac12$ convention of Section 5.2, not the round trip. Reading $r$ from the perpetual's trade prices, the factor is 0.491 at the last trade and 0.761 at the highest. If the manipulator alone moved such a pool, the cost would exceed the gain on paper when the pools held more than 13.51M to 22.96M of quote-side reserves, that is 0.7 to 2.6 times the token's whole market value as reported at the time (9M to 20M [S14, S15, S16]). For a linear book the corresponding depth is 521.5k to 1.29M. Other buyers joined the move and other exchanges listed the token during it (limitation 7), so the manipulator's own cost may have been lower than this arithmetic or negative; none of it can be checked.
- **Realised outcome.** The forced settlement at the entry price cancelled the gain of the winning legs. The reported cash flows (7.17M in, about 6.26M out, about 0.9M left on the accounts) put the manipulator's result on the venue between about -0.9M and about zero, depending on whether the balance left was recovered [S35, S10]. These figures do not reconcile with the 698.5k the vault kept: the reports may not cover all accounts or all flows, and this could not be resolved. The spot-side result is not public. In the terms of Theorem 5, with zero spot cost the expected venue-side gain was zero for a manipulator who put the probability of such a cancellation at 93.6% to 94.1%.
- **The cap at the time.** The opening position was 20% to 45% of the token's market value as reported in the press at the time (9M in [S15], about 20M in [S14, S16]). The venue said the position "fell within" its cap and that further open interest was then refused [S8]. The cap in force that day is not public, so nothing more can be said about how close the position was to it.
<!-- GENERATED:JELLY:END -->

What this does and does not show. Theorem 1 is an accounting identity, so given the inherited size, the break-even price and the price path, agreement is expected; the calibration confirms that the published figures are mutually consistent under the model and that the model reproduces the size of the loss (within the range of the reports) and its sign at settlement. It is not an out-of-sample prediction. On the profit side the event fixes the venue-side terms of Theorems 2 and 5 (the gain on paper, the forfeited margin, fees and funding) and shows that assumption A3 held; it does not fix the spot-side cost, and the forced settlement at the entry price, the event of probability $q$ in Theorem 5, removed the gain.

### 7.2 Backstop liquidations from July 2025 to November 2026

<!-- GENERATED:RESERVOIR:BEGIN -->
**Data.** Hydromancer's public archive of the venue's fills, *Reservoir* [S44]: every liquidation fill from 28 July 2025 to 17 November 2026, every fill of every account from 18 November 2025 to 17 November 2026, one-minute candles for the same year, and one-minute snapshots of the top 20 levels of each order book from 15 December 2025. The archive has fills, not orders, and begins after the incident of Section 7.1. The comparisons below were fixed in writing before any outcome was computed (`docs/EMPIRICAL_PLAN.md`); where the execution departs from that text, `docs/REVIEW.md` says how. The scripts are in `scripts/reservoir/` and the reduced results in `data/processed/reservoir/`.

**How a backstop liquidation is settled.** The archive marks each liquidation fill as `market` (sent to the order book) or `backstop`. A backstop liquidation is settled in one of two ways, and only the first hands the vault a position. Either another account takes the position over, or the position is closed directly against traders on the other side by auto-deleveraging and no vault holds it. On the validator-operated venue the account that takes positions over is always one of four addresses that the venue's public `vaultDetails` response lists as child vaults of the community vault [S45]; they took 100 % of the notional not settled by ADL. On each builder-deployed venue it is a single account that is not one of them. An event below is the set of backstop fills of one liquidated account in one market in one transaction. "Closed by ADL" means closed against opposing traders; "builder venues" are the builder-deployed exchanges.

| Class | Events | Notional | Markets | of which 10 Oct 2025 | Events from 18 Nov 2025 | Notional from 18 Nov 2025 |
|---|---|---|---|---|---|---|
| Taken over by the vault | 22,066 | 2.89bn | 175 | 2.30bn | 1,897 | 439.88M |
| Closed by ADL | 3,580 | 249.62M | 100 | 102.57M | 830 | 20.21M |
| The vault's own position, closed by ADL | 902 | 2.01bn | 159 | 1.98bn | 1 | 8.93M |
| Builder venues: taken over by the liquidator | 1,770 | 49.92M | 32 | 0 | 1,770 | 49.92M |
| Builder venues: closed by ADL | 2,031 | 90.01M | 95 | 0 | 2,031 | 90.01M |

The whole period holds 30,349 events worth 5.29bn at the mark price, in 286 markets on 9 venues. One day, 10 October 2025, holds 82.8 % of that notional. In the year from 18 November 2025 a takeover was small against its market: the median event was 5.8 millionths of the market's traded notional of the previous 24 hours and the 95th percentile 0.48 %; 319 of 4,943 events with a position snapshot were at least 1 % of one side of the market's open interest and 76 at least 10 %.

**10 October 2025.** The two child vaults that act as liquidators took over 2.26bn of positions in 169 markets that day. Between 21:16:04 and 21:20:04 UTC, 2.00bn of what they held was closed against opposing traders by ADL, at prices that realised 2.07M for the vaults, 0.10 % of the amount; 200.66M was sold through the order book for a realised 41.90M. The two vaults' realised result for the day was 48.73M. This is the mechanism of Section 6: beyond what the liquidator holds, positions pass to the traders on the other side. The vault's side of this day is known from a separate file of the archive; the day precedes the candles and the books, so none of the comparisons below includes it.

**The transfer price.** Theorem 1 and Section 7.1 take the price at which the vault receives a position to be the price at which the liquidated account's equity is zero, which lies beyond the mark price by the account's remaining margin ratio $s$. In the archive the fill price of a takeover and the mark price that triggered it are both recorded, so $s_{\rm obs}$, the distance of the fill price beyond the mark on the vault's favourable side, is observed. The prediction was $s_{\rm obs}\ge 0$ in at least 99 % of events and, for isolated positions, $s_{\rm obs}\le 1.05\,b$ in at least 95 %, with $b=1/(3L_{\max})$ at the maximum leverage of 14 December 2026. **It failed.** Over all 30,349 events $s_{\rm obs}\ge0$ in 77.0 %, because settlement by ADL is at a price on the other side of the mark (1.1 % non-negative among those events). Among the 22,066 takeovers by the community vault it is 96.8 %, with a median of 2.23 % and a median $s_{\rm obs}/b$ of 0.75 for isolated and 0.74 for cross positions; 89.9 % of isolated takeovers are within $1.05\,b$. Among the 1,770 takeovers on builder-deployed venues the shares are 100 % and 100 %. The vault therefore usually, but not always, receives a position at a price better than the mark; the forfeited margin on its takeovers was 50.96M on 2.89bn, 1.76 %. In 3.2 % of its takeovers it received the position at a price worse than the mark, which the model does not allow for; the largest loss of the year began that way (below). Maximum leverage may have differed on the day of an event, which affects the comparison with $b$ and not the sign.

**The vault's result, 18 November 2025 to 17 November 2026.** The four vaults took 1,897 positions worth 439.88M in 39 markets and never opened a position in any other way. Grouping their fills into episodes (from a takeover until the vaults' position in that market is back within 1 % of its peak) gives 94 episodes. They close fast and by taking liquidity: the median episode lasts 26 seconds, 61 % are over within a minute and 91 % within an hour, and 98 % of the closing notional was traded as taker. The realised result of the episodes, after fees, was **20.79M**, 4.7 % of the notional taken over, of which 5.52M is the forfeited margin. One episode supplies most of it: ETH on 31 January 2026, 223.50M taken over and 18.22M realised. 23 of the 94 episodes lost, 2.29M in all. The largest losses:

| Market | Day | Takeovers | Notional | $s$ of the episode | Result | Duration | $N/K_{\rm lin}$ |
|---|---|---|---|---|---|---|---|
| FARTCOIN | 8 April 2026 | 7 | 16.72M | $-$0.81 % | $-$1.59M | 52 minutes | cap is zero |
| XPL | 1 November 2026 | 30 | 12.31M | 1.06 % | $-$550.7k | 75 minutes | 25.4 |
| FARTCOIN | 15 June 2026 | 2 | 7.13M | 0.74 % | $-$89.3k | 45 minutes | 19.2 |
| ETH | 19 August 2026 | 223 | 5.10M | 0.62 % | $-$30.5k | 40 minutes | 0.03 |
| FARTCOIN | 22 August 2026 | 5 | 706.3k | 2.25 % | $-$18.1k | 9 minutes | 2.19 |

In the first of these the vaults received 16.72M of long positions within 4 seconds, sold for 52 minutes into a falling market, and the remainder, 8.93M, was then closed against opposing traders by ADL at a realised loss of 1.17M. It is the only time in the year that a position of the vault itself was deleveraged; ADL fills in the market of a takeover followed within an hour of 14 of the 1,897 takeovers. On the builder-deployed venues the seven liquidator accounts took 1,770 positions worth 49.92M in 74 episodes and realised $-$1.28M. They hold less: 58 % of their closing notional was their own position closed against opposing traders by ADL (27.49M, at a realised loss of 988.6k). Their largest loss was 1.02M, in xyz:SKHX on 27 July 2026: 26.94M taken over in 406 positions within 27 seconds and gone 48 seconds after the first.

After a takeover by the vault the price was beyond the vault's entry price, against it, one minute later in 6.3 % of events (3.0 % of notional), one hour later in 15.6 % (9.4 %) and one day later in 35.7 % (16.5 %).

**Does the static cap predict the vault's result?** For each episode from 15 December 2025 the standing book of the venue itself, on the side the vault must trade into, was read from the last snapshot between ten minutes and one second before the first takeover: its total notional $V_{20}$, the distance $d_{\max}$ of its farthest level, and the depth coefficient $\hat D=V_{20}/(2d_{\max})$ of the linear book with the same total. $K_{\rm lin}=4\,s\,\hat D$ is Theorem 3's cap for that book, and the size at which selling the whole position into it at once costs exactly the forfeited margin. It uses the venue's own book in place of the oracle venues' books, which the archive does not hold, and extrapolates 20 levels linearly. If books were static and nothing else moved, an episode would lose exactly when $N>K_{\rm lin}$. The prediction was that the share of losing episodes is higher above the cap than below it by at least 10 percentage points, with a 95 % interval (bootstrap over days) that excludes zero. **It failed.** Of 142 episodes with a book, 37 were above the cap and 13 of them lost (35 %); 105 were at or below it and 23 lost (22 %). The difference is 13 points with an interval from $-$3 to 34, and the rank correlation between $N/K_{\rm lin}$ and the loss rate is $-$0.04. On the validator-operated venue alone: 10 of 23 against 13 of 55, a difference of 20 points, interval $-$1 to 53; on the builder-deployed venues 3 of 14 against 10 of 50. Being above the static cap does not predict a loss: the episodes above it realised 19.42M in total on the validator-operated venue, and the most profitable episode of the year was 3.89 times the cap. On the validator-operated venue the cap does separate where the large losses are: episodes above it account for 2.26M of the 2.29M lost, and the largest loss in an episode at or below the cap was 30.5k. On the builder-deployed venues it does not: the largest loss there, 1.02M, was in an episode at 0.91 of the cap. That takeover was 26.7 times the notional of the 20 visible levels, which were tightly spaced, so the linear extrapolation behind $K_{\rm lin}$ credited the book with depth it did not show. By notional, 91 % of what the vault took over from 15 December 2025 arrived in events larger than $K_{\rm lin}$ (216 of 1,498 events; 64 were larger than the whole of the 20 visible levels). The static cap is a statement about what a manipulator can extract when the price is pushed and held; this year's takeovers above it were, with the exceptions below, followed by a rebound, and the vault gained.

**Does the standing book overstate the cost of unwinding?** The paper treats static books as understating a manipulator's cost and would expect the same of the vault's unwind: a patient seller should pay less than the cost of walking the standing book at once. For episodes with a single takeover no larger than $V_{20}$, the realised slippage of the vault's closing fills against the mid price of the snapshot was compared with the cost of walking the snapshot's levels for the same size; the prediction was a median ratio below 1. **It failed.** In 54 such episodes the median ratio is 18.1 (realised slippage 2.34 % at the median, static cost 0.11 %), and 28 % are below 1; the median is 40.9 in the 24 episodes of the validator-operated venue and 3.62 in the 30 of the builder-deployed venues. The vault is not a patient seller, 84 % of its size in these episodes was closed within a minute, and the book it trades into during a liquidation is not the book that stood up to ten minutes earlier: the realised figure includes the price move over that interval as well as the vault's own impact, and the two cannot be separated with one-minute books. For the venue's own book in the minutes around a liquidation, the standing book flatters the unwind. Assumption A5 concerns the spot books of the oracle venues, which the archive does not hold; this result does not test it, and it removes any presumption that static depth is a conservative guide to what the vault pays.

**Manipulation-shaped events.** An event from 18 November 2025 is called manipulation-shaped if it meets five criteria fixed in advance: (C1) at least 50,000 dollars and 1 % of the market's traded notional of the previous 24 hours; (C2) within an hour the price moved against the vault, beyond the mark, by at least the larger of $2s_{\rm obs}$ and 3 %; (C3) the vault's episode lost; (C4) at least 80 % of the liquidated position had been opened in the previous 72 hours; (C5) among the other accounts, the five largest openers in the direction of the later move over those 72 hours, or the five largest among those that then gained, had opened at least half the liquidated size together and realised a combined gain in the market in the following 24 hours. An event that is not manipulation-shaped is an ordinary cascade if at least five accounts were liquidated in the market within five minutes of it. Of 6,529 events, 96 meet C1, 58 also C2, 18 also C3, and **13 meet all five**; 6,406 are ordinary cascades and 110 neither. An event settled by ADL has no vault episode and cannot meet C3; 37 such events meet C1 and C2. The 13 events belong to four episodes, three of the community vault and one of a builder-deployed venue's liquidator:

| Market | Day | Events | Notional of the episode | Largest event against one side of open interest | Result of the taker | Gain of the opposing accounts, 24 h | Largest share of the liquidated account's opening volume traded against them |
|---|---|---|---|---|---|---|---|
| FARTCOIN | 8 April 2026 | 3 | 16.72M | 33 % | $-$1.59M | 32.2k | 4 % |
| XPL | 1 November 2026 | 8 | 12.31M | 3 % | $-$550.7k | 165.5k | 21 % |
| xyz:GOOGL | 28 October 2026 | 1 | 7.25M | 10 % | $-$180.1k | 390.3k | 4 % |
| FARTCOIN | 15 June 2026 | 1 | 7.13M | 48 % | $-$89.3k | 199.2k | 28 % |

The fourth prediction was that every manipulation-shaped event with a book has $N>K_{\rm lin}$. **It held**: 13 of 13; in 2 of them $s_{\rm obs}$ was not positive, so the cap is zero and the comparison is empty. The three episodes of the community vault are its three largest losses of the year. The criteria describe a shape. They do not establish intent, and the archive cannot: it has no orders, so placements and cancellations are not seen, and no spot-venue books, so a push of the oracle cannot be measured. In one of the four episodes at least a quarter of the liquidated account's opening volume was traded directly against the accounts that later gained. No account is identified here.

**What this establishes.** (1) The mechanism the model describes occurs: positions large against their market are handed to the vault, the price continues, and the vault loses; for the community vault this happened in the year at a scale of 2.29M against 23.08M gained on the other episodes, and the builder-deployed venues' liquidators lost 1.28M net. (2) The loss formula's premise, a transfer at a price beyond the mark that leaves the vault the forfeited margin, holds in 97 % of the vault's takeovers and not in the rest. (3) The static cap computed from the venue's own book did not predict which episodes lose. On the validator-operated venue it marks the sizes at which the large losses occurred, which is the weaker statement; on the builder-deployed venues it does not do that either. (4) The standing book understated the vault's cost of unwinding. (5) Every manipulation-shaped event was above the static cap: four episodes in three markets, among them the vault's three largest losses of the year. None of this bears on the theorems, which are arithmetic given their assumptions; it bears on how far the static quantities of Section 8 describe realised outcomes, and the answer is: at best as a threshold for where losses can be large, and not as a predictor. Under a stricter episode rule, which discards every market in which the vaults held any residual position at their first fill and leaves 115 episodes, the same two predictions fail (5 of 25 against 15 of 71; median ratio 13.9).

**Limits.** One venue and one year, in which a single day outside the tested window holds most of the backstop notional. Maximum leverage is taken as of 14 December 2026. Books are the top 20 levels once a minute, on the venue itself; $K_{\rm lin}$ is an extrapolation and not the cap of Section 8, which uses spot books. Open interest comes from 12 position snapshots and is the nearest earlier one. Results are realised profit and loss as the venue reports it on each fill. The archive is a frozen copy and was not checked against the venue.
<!-- GENERATED:RESERVOIR:END -->

## 8. Snapshot of public order books

<!-- GENERATED:SNAPSHOT:BEGIN -->
**Data.** Snapshot `20261214T221248Z` (complete). Venue-level data were fetched at 2026-12-14 22:12:48 UTC; all order books were fetched between 2026-12-14 22:12:48 UTC and 2026-12-14 22:28:44 UTC. The books were therefore not captured at one instant. The raw responses are not redistributed (see `DATA.md`); the snapshot is identified by the file list and SHA-256 hashes in `data/manifests/20261214T221248Z.sha256.csv`, and the tables were produced from it by `scripts/compute_table.py`.

**Method.** For each of the 179 listed validator-operated Hyperliquid perpetual markets: $s = 1/(3L_{\max})$ and $w=\max(1/L_{\max},0.1)$ from the `meta` endpoint; open interest as one side of the market, half the `openInterest` field of `metaAndAssetCtxs`, valued at the mark price (next paragraph); $C(\delta)$ from the stored spot books of the eight external venues named in the oracle documentation [S4], with the documented weights. Every venue is pushed to the same target, the Hyperliquid oracle price times $1+\delta$. A venue is dropped for a market if its mid price differs from the oracle by more than 5 %. One venue's endpoint (Bitfinex) returns prices aggregated to three significant figures; its cost is bracketed by treating each level as a bucket of that width.

**The unit of open interest.** The model's $N$ is one leg, so the quantity to compare with $K^*$ is one side of the market: the sum of the long positions, which equals the sum of the short positions. It is the most one actor could hold and the most the vault could inherit. The `openInterest` field of `metaAndAssetCtxs` counts both sides, so every figure below uses half of it. The documentation read here does not state the unit; the evidence is arithmetic. A trade of size $q$ changes one side of the market by $-q$, $0$ or $+q$, so a one-sided field can change by at most $q$ across it and a two-sided field by at most $2q$. `scripts/check_oi_unit.py` makes the check from public data: it polls the field for a short time, fetches the recent trades of the markets whose field changed, and divides each isolated change by the size traded around it. The stored result (`data/processed/oi_unit_check.json`: 5 runs on 2026-12-15, 600 seconds of polling in all) gave, for validator-operated markets: 116 isolated changes, 50 of them twice the traded size, 31 between once and twice, 1 equal to it, 34 below it, 0 above twice; builder-deployed (`xyz`) markets: 66 isolated changes, 35 of them twice the traded size, 8 between once and twice, 1 equal to it, 22 below it, 0 above twice. In total 124 of 182 isolated changes were larger than the traded size, which a one-sided field cannot produce, and 85 were exactly twice it.

Public endpoints return a limited number of price levels, so at a given push a venue's cost is known only if its asks are visible up to the target and its bids absorb the inventory; otherwise only a lower bound is known. For each push on a grid of 120 geometric points up to 5.0 the calculation takes the cheapest set of venues holding at least half the observed oracle weight, *among the venues whose cost is known*. That is the cost of a strategy the visible books allow, so the reported $K^*$, the minimum over the grid of that cost divided by $\varphi$, is an **upper bound on the static cap, given the oracle composition assumed**: open interest above it is above the static cap. Three things about the composition are not known, and each is handled by a second, deliberately unfavourable calculation ("strict" below):

- *The tie rule.* With the documented weights a set of venues can hold exactly half the weight, and whether that moves the median is not documented. In 77 of the 178 markets (36% of open interest) the cheapest set holds exactly half. The strict calculation requires more than half.
- *Unobserved components.* The documentation also lists Hyperliquid's own spot market (weight 1) and, where there are few spot sources, an external perpetual price. Neither is in the data, and venues dropped by the 5 % check may still be in the oracle. The strict calculation adds one unit of weight for the first two, plus the weight of every dropped venue, as weight that cannot be moved.
- *Unlisted or refused.* A venue that returned no book is treated as not listing the asset. The stored responses do not distinguish that from a refused request or from a ticker the venue writes differently; if such a venue is in the oracle, both calculations understate the weight to be moved.

Next to the upper bound the table carries a lower bound, the cheapest majority with every venue at its lower bound and the unobserved weight moving for free, minimised over the same grid points (not over every push: the cost is a step function, so the infimum between grid points can be slightly lower). The lower bound exists for 176 markets; the two bounds coincide in 28, are within a factor of two in 125, and their median ratio is 1.56 (largest 79.6). A further figure requires *all* observed venues to be moved and is reported only where every venue's cost is known.

The two markets whose oracle is documented as Hyperliquid's own spot market (HYPE, PURR) [S4, S21] are evaluated from the Hyperliquid spot book, read at five aggregation levels to cover the range and bracketed in the same bucket-wise way, which gives an upper bound. The documentation adds an external perpetual price as a second input of equal weight for such oracles; under the at-least-half convention moving the spot market alone moves the median, under the strict convention it does not, and so these two markets have no strict figure.

**Headline.** At the snapshot, open interest exceeded the static safe cap in **176 of the 178 markets evaluated**, which hold 2,835.1M of the 2,835.4M of open interest listed on one side (99.99%; the venue's two-sided field sums to 5,670.7M). The median ratio of open interest to $K^*$ was 40.9 (smallest 0.18, largest 2,187). Under the strict calculation the count is **171 of 174**, holding 80.1% of listed open interest, with a median ratio of 21.5 (largest 856); 4 markets (REZ, MOVE, HYPE, PURR) have no strict figure, and the first of the Hyperliquid-spot markets among them, HYPE, holds most of the open interest that the strict count does not cover. The count is stable across the two calculations; the magnitudes are not, and the ratios should be read with that in mind.

In 2 markets (NXPC, ACE) open interest was at or below the lower bound at every grid point; in none did it lie between the bounds; 1 (BIGTIME) could not be evaluated because no half of the oracle weight was visible beyond the backstop threshold. Requiring every observed venue to be moved, 111 of the 124 markets where that could be computed still exceeded the cap (median ratio 4.71). In 12 markets the minimum lies at the edge of the visible range.

All of these figures apply Theorem 3, that is an uncapped backstop ($V=\infty$). The venue has since March 2025 capped its liquidator and added ADL beyond the cap (Section 1.3); under Theorem 4 the loss is then at most $V$ and the profit at most $(V-s^2D)^+$, but $V$ is not published (Section 8.4).

**How to read this.** It does *not* say that these markets can be profitably manipulated. It says that the resting depth of the oracle venues, taken alone and with no credit for replenishment, arbitrage, the median construction of the mark price or the venue's own controls, is too small to make current open interest safe by Theorem 3, by a factor of 21.5 to 40.9 at the median. In other words the static order book is not what protects these markets. For the largest assets the static figure is far from reality: it prices a push of a few percent on the most actively arbitraged markets in existence as if nobody responded. The ratio is best read as a *required resilience multiple*: the factor by which the real cost of holding the oracle away from fair value must exceed the static sweep cost for an actor controlling a leg as large as one whole side of the open interest to have no profitable push; by Corollary 4 it is also the largest loss per dollar of static spot cost. It is useful for ranking markets and for sizing isolation buckets, not as an estimate of exploitability. Section 11 lists the reasons the static cost is a severe underestimate for actively arbitraged assets.

The largest ratios say the least. They come from markets where the spot pairs given oracle weight here are nearly empty: the static cost of the push at the minimum is below 1,000 dollars in 22 markets and below 10,000 in 114 (median 5.5k). Whether pairs that thin really carry the documented weight in the venue's oracle is exactly what limitation 5 says is not known; under the strict calculation the largest ratio falls from 2,187 to 856.

Ten largest markets by open interest (USD; "Push at min." is the $\delta$ at which $C/\varphi$ is smallest; "bound" marks a market where upper and lower bounds differ, "edge" a minimum at the edge of the visible range; the tables round to the nearest figure, and the CSV named below holds full precision):

<!-- cols: 0.135 0.06 0.11 0.09 0.08 0.08 0.10 0.125 0.09 0.11 -->
| Market | $L_{\max}$ | Open interest, one side | $K^*$ | Push at min. | Route | OI / $K^*$ | OI / $K^*$, all venues | Venues | Note |
|---|---|---|---|---|---|---|---|---|---|
| BTC | 40 | 1.07bn | 15.54M | 0.02 | exit | 68.9 | n/a | 8 | bound |
| HYPE | 10 | 562.18M | 20.68M | 0.29 | exit | 27.2 | n/a | 1 | bound edge |
| ETH | 25 | 547.55M | 6.67M | 0.03 | exit | 82.1 | n/a | 8 | bound |
| SOL | 20 | 129.26M | 2.09M | 0.15 | exit | 62.0 | n/a | 8 | bound |
| ZEC | 10 | 88.38M | 642.5k | 0.10 | exit | 138 | n/a | 7 | bound |
| XRP | 20 | 34.76M | 595.1k | 0.05 | exit | 58.4 | n/a | 8 | bound |
| NEAR | 10 | 31.57M | 526.6k | 0.24 | exit | 59.9 | n/a | 8 | bound |
| LIT | 5 | 27.03M | 51.1k | 0.35 | exit | 529 | 134 | 5 | bound |
| VVV | 3 | 25.20M | 80.3k | 0.23 | exit | 314 | 19.7 | 6 | bound |
| PUMP | 10 | 20.49M | 107.6k | 0.07 | exit | 190 | 24.2 | 7 | bound |

Ten highest ratios:

<!-- cols: 0.135 0.06 0.11 0.09 0.08 0.08 0.10 0.125 0.09 0.11 -->
| Market | $L_{\max}$ | Open interest, one side | $K^*$ | Push at min. | Route | OI / $K^*$ | OI / $K^*$, all venues | Venues | Note |
|---|---|---|---|---|---|---|---|---|---|
| MELANIA | 3 | 457.7k | 209 | 0.52 | exit | 2,187 | 181 | 4 |  |
| FARTCOIN | 10 | 3.22M | 2.1k | 0.25 | exit | 1,534 | 322 | 4 | bound |
| MON | 5 | 9.94M | 9.1k | 0.33 | exit | 1,095 | 200 | 7 | bound |
| CASHCAT | 3 | 3.37M | 3.7k | 0.56 | exit | 921 | 424 | 3 | bound |
| XTEN | 3 | 2.77M | 4.8k | 1.12 | exit | 577 | 12.9 | 3 | bound |
| LIT | 5 | 27.03M | 51.1k | 0.35 | exit | 529 | 134 | 5 | bound |
| GRIFFAIN | 3 | 366.7k | 693 | 1.49 | exit | 529 | 121 | 4 |  |
| STBL | 3 | 671.0k | 1.8k | 4.69 | exit | 370 | 7.93 | 4 |  |
| WLFI | 5 | 3.08M | 8.5k | 0.85 | exit | 363 | 15.3 | 7 | bound |
| VVV | 3 | 25.20M | 80.3k | 0.23 | exit | 314 | 19.7 | 6 | bound |

Eight lowest ratios:

<!-- cols: 0.135 0.06 0.11 0.09 0.08 0.08 0.10 0.125 0.09 0.11 -->
| Market | $L_{\max}$ | Open interest, one side | $K^*$ | Push at min. | Route | OI / $K^*$ | OI / $K^*$, all venues | Venues | Note |
|---|---|---|---|---|---|---|---|---|---|
| ACE | 3 | 70.7k | 394.1k | 0.13 | exit | 0.18 | 0.12 | 3 | bound edge |
| NXPC | 3 | 61.6k | 269.4k | 0.12 | exit | 0.23 | n/a | 5 | bound edge |
| HEMI | 3 | 160.9k | 64.5k | 0.21 | exit | 2.49 | n/a | 3 |  |
| PEOPLE | 3 | 60.4k | 20.7k | 0.45 | exit | 2.91 | n/a | 6 | bound |
| APEX | 3 | 136.2k | 36.9k | 0.96 | exit | 3.69 | 3.64 | 2 | bound |
| TRB | 3 | 146.7k | 36.1k | 0.47 | exit | 4.06 | 1.03 | 5 |  |
| RENDER | 5 | 598.0k | 145.6k | 0.36 | exit | 4.11 | 0.21 | 7 | bound |
| HYPER | 3 | 26.3k | 6.2k | 0.59 | exit | 4.26 | n/a | 5 |  |

Status of all 179 markets:

- evaluated: 96
- upper bound: cheapest majority not fully visible: 74
- evaluated; minimum at edge of visible range: 6
- upper bound from the aggregated Hyperliquid spot book: 2
- not evaluated: no half of the oracle weight is visible beyond the backstop threshold: 1

Here "evaluated" means that, at the push where the reported minimum lies, the cheapest majority of the observed venues was fully visible and none of its books was price-aggregated.

The full table, including the per-route caps, the lower bound, the strict figure, the figures net of fees, at the highest margin tier and at initial margin, the closed-form value $4s\hat D$ with $\hat D$ read at $\delta=2s$, the venues used and excluded, and the depth of the perpetual's own book within $s$ of the mid, is in `data/processed/20261214T221248Z/hyperliquid_markets.csv` and on the web page.

### 8.1 After fees and funding

Theorem 5 with the venue's base perpetual fees (0.045 % taker, 0.015 % maker [S38]), an assumed spot fee of 0.10 % per side, and funding paid by the winning leg at the documented cap of 0.5 % per hour [S39] for 1 hour at the pushed price. One hour at the cap is a round figure, not a worst case: the March 2025 push was held for more than two hours, at funding rates a tenth of the cap or less. With these costs taken off, open interest still exceeds the fee-adjusted static cap in **176 of 178 markets** (median ratio 37.8). The adjustment is small for low-leverage markets, where the forfeited margin dominates, and not small for the highest-leverage ones: at 40x, $\sigma$ is 1.7 times $s$. It does not change the count. This is Theorem 5 with $q=0$, a statement about static books with the gain paid out; it is not a forecast.

Between that count and a manipulation that pays in practice stand everything the static model leaves out (Section 11) and, among the venue's own controls, two that the model can at least name. First, the position has to be admitted. A new leg adds to open interest, so what matters is the headroom between current open interest and the venue's cap, which is not public; a market that has reached its cap admits nothing more. Section 8.3 compares levels (is the venue's cap above or below $K^*$) and gives the one thing that can be said about headroom. Second, the gain must survive the venue's response. For a linear book Theorem 5 gives the cap $4sD/(1-q)^2$ when the gain is cancelled with probability $q$: the median market is inside that cap only if $q \ge$ 84% (78% on the strict figure). The venue settled one manipulated market at the entry price in March 2025 (Section 1.2). No source read here says that this is now a rule, or that the on-chain delisting vote [S40] can set the settlement price; the documented settlement on delisting is the one-hour average of the oracle [S22], which would pay a push that is held for the hour. What $q$ a manipulator should assume cannot be measured.

### 8.2 Margin tiers and the starting margin

33 markets, holding 2.63bn of open interest on one side, have more than one margin tier. By Proposition 1 tiers do not change the cap when the leg can be split across accounts. For a single account holding the whole leg, the most favourable case for the venue is the margin of the highest tier; evaluated with that margin, open interest still exceeds the bound in 33 of the 33.

The tables take $s=b$, the lowest margin ratio an open account can have. Section 2 explains why an account cannot simply withdraw down to that level and how it can get there otherwise. With $s=1/L_{\max}$ instead, the initial margin at maximum leverage and the level the documented withdrawal rule enforces, open interest exceeds the bound in **174 of the 175** markets where the visible books reach far enough to evaluate it (median ratio 26.0); the exception is PURR, and HEMI, NXPC, ACE could not be evaluated at that margin.

### 8.3 The venue's own open-interest caps

*Validator-operated markets.* The API does not return these caps (Section 1.1). It returns a list of markets "at their open-interest cap", and what can be said rests on that list and on Proposition 2. It compares the *level* of the cap with $K^*$.

*What the list means* was measured on one builder-deployed market of the venue's testnet (below). The market was not on the list with reported open interest at 0.8929 of its cap and was on it at 0.9175 and above, on the way up and on the way down. While it was listed, 3 orders that opened more were still filled; orders were refused only when open interest after the order would have exceeded the cap. Being listed had one effect of its own: a sell priced more than 1 % below the oracle price was refused with the text "Cannot place order 0.01 more aggressive than oracle when open interest is at cap" (one order). The list is therefore a band that begins at about nine tenths of the cap, not the set of markets whose cap has been reached, and Proposition 2 is stated with a threshold $\theta$ for that reason. Whether validator-operated markets on the main network are listed by the same rule is not established: it is assumed that they run the same exchange software as the market measured.

*Units.* Proposition 2 uses no number in the venue's unit; it needs only that the venue compares its cap with open interest in one and the same unit. On the market measured both are two-sided. For validator-operated markets the unit of the cap is not known and that much is assumed. A cap on the two-sided figure is a cap of half that amount on each side, and it is this one-side equivalent that is compared below with $K^*$, a cap on one side. The price at which the venue values open interest for its test can differ from the mark price used here (on the testnet it fitted the larger of the oracle price and the order's price). The smallest ratio of open interest to $K^*$ among the markets counted in the first item is 2.49, so a difference of a few per cent in price changes no count.

- **Markets not on the list.** By Proposition 2 (i) their cap is above current open interest. This uses only that a market whose open interest has reached its cap is listed, which holds for any threshold $\theta\le 1$; where the band begins does not matter. In 174 of them open interest is itself above $K^*$ (169 on the strict figure), so the venue's cap is above $K^*$ whatever its value. In at least 174 of 178 evaluated markets, holding 99.92% of listed open interest, **the venue's own cap does not keep open interest inside the static safe cap** (169 of 174 and 79.9% on the strict figure). If the measured threshold applies, more follows: the cap is above 1.09 times current open interest, so open interest 9% higher than today's would still be inside the venue's cap in each of these markets. How fast it could be added is a separate limit (Section 8.4).
- **Markets on the list.** `perpsAtOpenInterestCap` named 2 listed markets at the snapshot: SAGA (open interest on one side 813.5k, 11.2 times $K^*$); HMSTR (open interest on one side 910.7k, 171 times $K^*$). A listed market need not be full. Proposition 2 (ii) gives a cap below 1.12 times current open interest, and a listed market may still admit new positions, up to about a tenth of its cap. One side of the contracts now open is worth 11.2 and 171 times today's $K^*$, so the cap is below 12.6 and 192 times $K^*$; it is below $K^*$ itself only if the cap, the price or the books have moved by about that factor since those contracts were admitted. (The endpoint also names delisted markets, among them JELLY, with zero open interest.)

The venue has said caps would be "dynamic relative to market cap" [S8]. The rule and its level are not published and are not estimated here.

In summary, the venue's cap can be below $K^*$ (the market protected by it, in the model's terms) in at most 4 of 178 markets, holding 0.08% of open interest; the venue allows open interest above $K^*$ in at least 174 (99.92% of open interest); and current open interest is already above $K^*$ in 176 (99.99%). On the strict figure the last two counts are 169 and 171 of 174. None of these counts depends on where the list begins.

*Builder-deployed exchanges.* Here the caps are published [S41, S42]. At the snapshot 192 builder-deployed markets were listed with 4.26bn of open interest as the venue reports it, both sides counted (2.13bn on one side), against per-market caps summing to 20.03bn: `xyz`: 133 markets, reported open interest 4.17bn against an exchange-wide cap of 10.00bn; `io`: 23 markets, reported open interest 79.67M against an exchange-wide cap of 500.00M; `para`: 35 markets, reported open interest 10.05M against an exchange-wide cap of 50.00M; `mkts`: 1 market, reported open interest 163.5k against an exchange-wide cap of 100.00M. None was on the "at cap" list of its exchange.

Whether a published cap limits the two-sided figure or one side of it is not documented. An experiment on the venue's testnet [S43] settles it for the case measured. On 15 December 2026 two test accounts traded with each other in one builder-deployed market (`tenx:SMH`, per-market cap 1,000 dollars) in steps of 0.02 to 0.20 contracts until an order was refused, then stepped back and forward to narrow the point. A trade in which both accounts opened moved the reported field by 2 times its size, as on the main network. Of 16 orders that would have opened more, 9 were filled and 7 refused, each refusal with the text "Asset open interest is at cap". Valued at the price that fits best (below), the reported field after the largest accepted order was worth 990.80 dollars, 0.9908 of the cap; the smallest refused order would have made it 1,000.68, 1.0007 of the cap. Whichever candidate price is used (the oracle price, the order's price, the mark shown), every refusal fell between 0.986 and 1.016 of the cap in the two-sided figure, which is 0.493 to 0.508 of the cap on one side, and no accepted order went above 0.991. A cap on one side would not have bound before twice that open interest. From one and the same level an order of 0.03 contracts was filled and an order of 0.04 refused, so the test is on open interest after the order. **The per-market cap is compared with the two-sided figure that the venue reports.** The price that places all 16 orders on the right side of the cap is the larger of the oracle price and the order's price (the oracle price alone misplaces 2, the order's price alone 1); that is a fit to these orders, not a documented rule, and the two-sided finding does not depend on it. The reduced log is `data/processed/cap_unit_testnet.json`; `scripts/check_cap_unit.py` recomputes every figure of this paragraph from it, and `scripts/cap_unit_experiment.py` is the script that sent the orders.

The limits of this evidence: it is the testnet, one market, one cap value and one day; the main network is assumed to run the same exchange software. Only the per-market cap was reached, so nothing was learned about the cap on a whole exchange or the cap on size. Validator-operated markets, whose caps are not published, were not tested.

On this reading the median builder-deployed market used 5% of its cap at the snapshot and the fullest 72%; none was at nine tenths of its cap or more, which agrees with the empty lists. These markets are mostly equities, indices, commodities and rates whose oracle is set by the deployer, not a weighted median of the eight spot venues, and each exchange has its own backstop with a fall-back to ADL [S23]. $K^*$ cannot be computed for them from the data collected here: the cost of moving a deployer's price feed for a listed equity is not a spot order-book sweep. The comparison of cap with $K^*$ therefore cannot be made where the caps are public, and the caps are not public where $K^*$ can be computed. The six largest by open interest:

<!-- cols: 0.18 0.09 0.26 0.17 0.16 0.12 -->
| Market | $L_{\max}$ | Open interest, both sides (reported) | Published cap | Reported / cap | On the list |
|---|---|---|---|---|---|
| xyz:ANT | 10 | 537.83M | 750.00M | 72% | no |
| xyz:XYZ100 | 30 | 478.25M | 1.00bn | 48% | no |
| xyz:SP500 | 50 | 470.49M | 1.25bn | 38% | no |
| xyz:NVDA | 10 | 380.67M | 1.00bn | 38% | no |
| xyz:GOLD | 25 | 202.47M | 750.00M | 27% | no |
| xyz:GOOGL | 20 | 187.84M | 500.00M | 38% | no |

The full list is in `data/processed/20261214T221248Z/builder_markets.csv`.

### 8.4 The venue's changes since March 2025, in the model's terms

- **A capped liquidator with ADL beyond it** [S8, S40]. This is the bucket of Theorem 4: the vault's loss is limited to some $V$ and, on the exit route, the manipulator's profit to $(V - s^2D)^+$. The announced cap is on the liquidator vault, which serves a group of markets, not on one market; neither the cap nor the ADL threshold is published, so $V$ is unknown and Theorem 4 cannot be evaluated. For scale: a bucket removes the profit motive on the exit route at any size only if $V \le s^2 D$, and $s^2D=sK^*/4$ for a linear book, a small fraction of $K^*$. The ranking of ADL by profit and leverage [S6] supports the theorem's assumption that the manipulator's own winning leg is the one deleveraged.
- **Caps "dynamic relative to market cap"** [S8]. This lowers $K$. Section 8.3 could bound the caps only from below.
- **Delisting by on-chain validator vote** [S40]. The documented consequence of delisting is settlement at the one-hour average of the oracle [S22]. In the model that is a requirement to hold the push for an hour, which raises the real cost of the push and is outside the static $C$. Settlement at the entry price, as in March 2025, is the event of probability $q$ in Theorem 5; it was a discretionary act, and no source read here makes it a rule.
- **Margin tiers** [S3]. Proposition 1: no effect on a leg split across accounts; a larger $s$ for a single account, hence, for a linear book, a proportionally larger cap.
- **A higher margin requirement on withdrawals** [S9]. This acts on both $w$ and $s$: it closes the withdraw route further (with the documented $w=\max(1/L,0.1)$ that route does not bind, Corollary 1), and it prevents an account from withdrawing its margin down towards $b$, which is the reason Section 8.2 also reports $s=1/L_{\max}$.
- **Not in the model at all:** the rejection of orders that "would increase open interest too quickly" [S41] and the limits on market-order size [S21], both of which slow the building of a position.

**Lighter.** The public market-details endpoint [S28], fetched at 2026-12-14 22:12:53 UTC, listed 218 active perpetual markets assigned to 6 distinct strategy indices, with close-out margin fractions between 0.008 and 0.133 (median 0.040). With $s$ equal to the close-out fraction the linear cap is $4sD$, so $K^*/D$ ranges from 0.032 to 0.53. The collateral allocated to each strategy is not published in the sources found, so Theorem 4 could not be evaluated numerically. As a proxy only, applying the same spot books to the 98 Lighter markets whose ticker matches an evaluated Hyperliquid market (which assumes, without verification, that Lighter's index providers draw on the same venues), reported open interest exceeded the proxy bound in 93 of 98 (median ratio 7.81). Lighter's reported open interest counts one side and is used as it is. Its documentation does not say so; the check is the same arithmetic as for Hyperliquid, made exact by the fact that Lighter's public trade list gives each party's position before the trade, so the change of one side of the market over an interval is known with its sign. In the stored result of `scripts/check_oi_unit.py --lighter` (`data/processed/oi_unit_check_lighter.json`: 2 runs on 2026-12-15, 840 seconds of polling, 6 markets at a time) the field changed by exactly that amount in 11 of 11 usable intervals and by twice it in 0. Lighter's per-order book endpoint was not used for the tables because its responses contain account identifiers; the trade list read by the check contains them too, and the script keeps only times, sizes and position sizes, and stores only counts.
<!-- GENERATED:SNAPSHOT:END -->

## 9. Numerical validation

The package `backstop_bound` contains the closed forms (`model.py`), exact order-book cost functions and the weighted-median oracle (`book.py`), and a discrete-event simulator (`sim.py`). The simulator matches spot orders level by level, publishes a weighted-median oracle every 3 seconds, runs margin checks, book liquidation with the 20 % partial rule and cooldown, backstop takeover, withdrawal subject to the floor $w$, bucket exhaustion with auto-deleveraging, and tracks the cash of every account. It uses only synthetic books and has no network code.

The tests (`pytest`, with `hypothesis` generating random books and parameters) check that:

- on random non-linear books the simulated vault loss equals $N(\delta-s)$ and the simulated profit equals the loss minus an independently computed cost, to rounding error, and that venue-side cash sums to zero (Theorems 1 and 2);
- on fine linear books the simulated profit changes sign at $N=4sD_{\text{maj}}$ (Theorem 3), and the closed-form optimum matches the simulated profit;
- the numerical cap computed from random books is never profitable when simulated;
- the withdraw route gives $N[(1-w)\delta-w]$ less cost and a realised vault loss of the same amount;
- with a bucket the vault's loss never exceeds $V$, the profit equals $\min\{N(\delta-s),V\}$ less cost, and the piecewise cap of Theorem 4 is a threshold (also checked by brute force over a grid);
- third-party asks on the perpetual book conserve the total first-round loss and leave the manipulator's profit unchanged; when every fill is at or below the final price, as in the simulated case, they reduce the vault's loss, and the numerical example of Remark 1, in which a fill above the final price raises it, is checked by direct arithmetic (Remark 1).

The simulator implements the same model as the theorems, so these tests check the algebra and the bookkeeping; they are not evidence about real markets. Theorem 5 and Proposition 1 are not simulated; their closed forms are tested against direct numerical minimisation and against the tier schedule's defining properties. `tests/test_tables.py` pins the figures quoted in Sections 7 and 8 to the stored tables.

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

### 9.1 Machine-checked statements

The algebraic statements of Sections 4 to 6 have been formalised and proved in Lean 4, in a separate repository named `perp-lean` (files `Backstop.lean`, `BackstopFees.lean` and `NotionalBook.lean`, commit `e0b204f`, in which 393 theorems are audited for the axioms they use), against this paper and `docs/THEOREMS.md`. The statements there are over an arbitrary linearly ordered field, for an upward push against a short; a square root is replaced by a non-negative number with the stated square, and an infimum by a greatest-lower-bound statement on an explicit set.

Formalised as stated: Theorem 1 (the loss formula and its path independence, the break-even price, the transfer condition, the budget bound); the conservation in Remark 1 for any fills, and the statement that the vault's loss does not rise when every fill is at or below the final price, together with the counterexample quoted there; Theorem 2; Theorem 3 in general and for the quadratic cost, including attainment of both infima; Corollary 1 for $L_{\max}>1$; Corollary 2 for the quadratic cost; Corollaries 3 and 4; Theorem 4's profit bound and piecewise cap, and $K^*(V)\ge 4sE$; Theorem 5 parts 1 to 4 and Corollary 6; Proposition 1; Proposition 2 in the form with a threshold (`cap_bounds_threshold`), with the remark that an unlisted market's cap is above its open interest whenever a market that has reached its cap is listed (`cap_above_of_unlisted`, `listed_of_at_cap`), the headroom of an unlisted market (`unlisted_headroom`), the bounds when the threshold is known only to lie in a band (`cap_bounds_threshold_band`, `listed_cap_le_mul`) and the one-side reading of a two-sided cap (`cap_bounds_one_side`); the finite weighted-median cost bounds and the constant-product formula of Section 5.2.

Not formalised:

- Theorem 1: the clause "equality if and only if $b(1+s)=0$" in the transfer condition is proved in one direction only (strict inequality for $b>0$); the loss after auto-deleveraging has closed the position is not modelled, the formalised loss being the formula $\min\{N(\delta-s)^+,V\}$ at a given price.
- Theorem 3: uniqueness of the minimising push ("attained only at").
- Corollary 2: the generalisation to every cost with $C(\delta)/\delta\to0$ (a limit).
- Corollary 5: real exponents; it is proved for integer exponents only.
- Theorem 4: that the supremum of the profit equals $(V-Es^2)^+$, the case of equality in $K^*(V)\ge4sE$, and the continuity and monotonicity of $K^*(V)$ in $V$.
- Theorem 5: the case $\alpha>0$, $\sigma\le0$ is proved for the quadratic cost only, not for a general cost with $C(\delta)/\delta\to0$; uniqueness of the minimising push in part 3.
- Section 5.2: the integral formula for $C_i(\delta)$ and the first-order claims. The linear-book cost is taken there as the definition of the cost function.

The formalisation checks algebra and order-book combinatorics. It does not check assumptions A1 to A7, the condition under which the function in Theorem 5 is the profit ($\psi\ge0$ or $s=b$), or any number computed from market data.

## 10. Prior work, and what is new here

- **Auto-deleveraging.** Chitra [S30] gives a formal model of ADL and an empirical study of the October 2025 event on Hyperliquid. It does not treat manipulation of a backstop vault or open-interest caps.
- **Cost of oracle manipulation.** Müller, Moumeni and Messaoudi [S31] define the cost of manipulating oracles built on automated market makers as the least mark-to-market loss needed to move the oracle by a given factor, give closed forms, and study weighted means and medians. Hernando-Veciana [S37] studies means against medians as manipulation-resistant benchmarks. Judging from their abstracts, which is all that was read, neither connects the cost to a derivative venue's backstop or to position limits. The quadratic cost of sweeping a linear book used in Section 5.2 is elementary and standard.
- **Incident analyses.** Post-mortems of the March 2025 incident [S13, S15, S16, S32] describe the mechanism and propose remedies qualitatively; one suggests heuristic caps such as open interest of 10 to 20 % of circulating market value [S32]. None that was found derives a cap from depth and margin parameters.
- **Withdraw-and-abandon.** The pattern is known from the 2022 Mango Markets incident [S36].

What appears to be new, to the limited extent of the search carried out for this paper, is the assembly and not the ingredients: stating the accounting identity $L=N(\delta-s)^+$ for the backstop's loss in a form observable through the break-even price; the reduction of both extraction routes to $N\varphi_r(\delta)-C(\delta)$; the closed-form cap $\min\{4sD,4wD/(1-w)^2\}$ and its interpretation as damage per dollar; and the piecewise cap under bucket isolation, including the size-independent threshold $V\le s^2D$. What is not new: the ingredients. The literature search was a small number of web queries; the methodologies that venues and risk consultancies use to set open-interest caps, some of which may already size caps from a manipulation cost, were not reviewed. A closer precedent may well exist.

## 11. Limitations

1. **Static books (A5).** This is the dominant limitation. Real books refill, arbitrageurs trade against a displaced price, and a push has to be held for several oracle updates. The static cost is a lower bound that can be far below the real cost for an actively arbitraged asset, and correspondingly the static cap far below what is safe in practice. The static cap is informative for assets whose price is formed on a few thin venues, which is the case the March 2025 incident represents.
2. **Mark equals oracle (A1).** Real mark prices are medians of three inputs. Moving only the spot oracle moves one input; the manipulator must also move the venue's own book or the external perpetual prices. The model gives this protection no credit. In the other direction, the venue's own book enters two of the three inputs and can be moved without touching the spot venues; the model does not price that route, so $K^*$ is not a cap against it.
3. **Attackable notional and headroom.** The snapshot compares the cap with one whole side of the open interest (half the venue's two-sided field, Section 8). One actor rarely holds all of it; the comparison is a ceiling. A new position adds to open interest, so whether it would be admitted depends on the headroom under the venue's cap and on the venue's limit on how fast open interest may grow, neither of which is public.
4. **One direction.** Only upward pushes against shorts are tabulated. Downward pushes need inventory to sell and are bounded by $\delta<1$.
5. **Oracle composition.** The per-asset composition of the oracle is not public. The tables assume every listed venue on which the asset was found contributes with the documented weight, and identify assets by ticker with a 5 % price check and no check of spread or staleness. Venues are queried by the bare ticker (for Kraken the USDT pair first, then USD; for Bitfinex the USDT pair first), with no table of venue-specific symbols, so a venue that lists the asset under another code, or refused the request, counts as not listing it. Hyperliquid's own spot market and the external perpetual input are not in the data. The tie-breaking rule at exactly half the weight is not documented; the main figures assume the rule that favours the manipulator, and the strict figures of Section 8 assume the opposite and treat unobserved weight as unmovable. Very thin spot pairs are given full documented weight, which is what produces the largest ratios.
6. **Truncated data.** Public endpoints return a limited number of price levels. Where the cheapest majority of venues is not fully visible the reported cap is an upper bound on the static cap, which is the direction needed to conclude that open interest is above it; the lower bound reported next to it holds only over the pushes examined. One market could not be evaluated at all.
7. **Reversion (A6) and exits (A7).** The exit route assumes the winning leg can be closed at the mark against the vault or through ADL. In March 2025 the vault did not buy its short back and the market was settled instead. The withdraw route assumes the price returns to its start; the exit route assumes the vault buys back at the peak. If outside buyers join the move, as happened when other exchanges listed the token during the March 2025 incident [S11, S13], the manipulator's spot inventory may be sold at a gain and $C$ can be negative. No cap of this form covers that case.
8. **Preparation.** A manipulator may depress the price before opening the position, so that part of the later rise is a recovery that costs little [S13]. In the model this is a lower $C$.
9. **The venue's response.** Theorem 5 covers fees, funding and a fixed probability that the gain is cancelled. It does not cover financing costs, a response whose likelihood depends on the size or visibility of the push, frozen accounts, or legal consequences. The venue's discretion decided the actual outcome in March 2025, and a rational manipulator's estimate of $q$ is the quantity on which the practical conclusion turns; it cannot be measured.
10. **Actors who do not seek profit.** Section 1.5 and Corollary 4.
11. **Verification.** Each source in Section 13 was fetched and its text searched for every figure quoted from it. Three sources could be read only as extracts returned by a retrieval tool and one [S36] not at all; they are marked there. Three papers [S30, S31, S37] were read as abstracts only.
12. **The venue's caps.** The caps of validator-operated markets are not published. Section 8.3 rests on Proposition 2 alone: it bounds each cap from one side and says nothing about its level. What the venue's "at cap" list means, and that a published cap limits the two-sided figure, were measured on one builder-deployed market of the venue's testnet on one day (about nine tenths of the cap for the list; the cap itself, in the two-sided figure, for refusals). That the main network and validator-operated markets behave the same way is assumed, not established; the count of markets whose cap is above $K^*$ needs only that a market which has reached its cap is listed. The floor on headroom in Section 8.3 depends on the measured threshold and is conditional in the same way.
13. **One snapshot.** Section 8 describes one quarter of an hour on one day, with books fetched one after another over sixteen minutes and treated as simultaneous. Counts and ratios move with open interest and with the books.
14. **Markets with a Hyperliquid spot oracle, and builder-deployed markets.** The two markets priced from Hyperliquid's own spot book depend on the oracle's tie-breaking rule (Section 8). Builder-deployed markets, which hold open interest of the same order as the validator-operated ones, are outside the evaluation: their oracles are set by their deployers.
15. **Starting margin.** The headline takes $s=b$; how an account gets there is discussed in Section 2, and Section 8.2 gives the count at $s=1/L_{\max}$.
16. **Funding.** Section 8.1 charges one hour of funding at the cap. A push held longer at the cap would cost more; in March 2025 funding was far below the cap.
17. **The venue's capped liquidator.** The headline applies Theorem 3 ($V=\infty$). The venue's liquidator has been capped since 2025, with ADL beyond the cap; the cap is not published, so Theorem 4 could not be applied.
18. **Static quantities and realised outcomes.** In the year of takeovers examined in Section 7.2 a static cap computed from the venue's own book did not predict which takeovers cost the vault, and the standing book understated the vault's cost of unwinding. That comparison used the venue's book, 20 levels once a minute, not the spot books of Section 8, on one venue for one year. The archive has no orders and no spot-venue books: it shows the shape of an event, not its cause.

## 12. Reproducing the numbers

See `README.md`. `docs/THEOREMS.md` restates every result with all hypotheses, for mechanical checking, and lists what is and is not machine-checked; `docs/REVIEW.md` records what was checked and how. In brief: `pytest` runs the validation and `scripts/record_tests.py` records its result lines; `scripts/pull_snapshot.py` collects a time-stamped raw snapshot into `data/raw/`, which is kept out of the repository (`DATA.md` explains why and lists what is published in its place); `scripts/compute_table.py` produces the per-market tables from a raw snapshot; `scripts/pull_jelly_history.py` reads the venue's minute data for 26 March 2025 and `scripts/jelly_calibration.py` produces Section 7.1; the scripts of `scripts/reservoir/` produce Section 7.2 from the public archive [S44]; `scripts/check_oi_unit.py` and `scripts/check_cap_unit.py` recompute the two unit checks of Section 8 (the second from the stored log of the testnet experiment, without network access); `tests/test_tables.py` pins the headline figures quoted in this paper to the stored tables; `scripts/build_outputs.py` writes the generated blocks of this paper, the README and the web page.

## 13. Sources

Sources were read on 14 and 15 December 2026 (UTC) unless a later date is given. Each was fetched directly and its text searched for the figures quoted from it. Where a direct fetch was refused, the entry says "extract only": the source was read through a retrieval tool that returns extracts, and its figures stand as transcribed from those.

- [S1] Hyperliquid Docs, "Liquidations". <https://hyperliquid.gitbook.io/hyperliquid-docs/trading/liquidations>
- [S2] Hyperliquid Docs, "Margining". <https://hyperliquid.gitbook.io/hyperliquid-docs/trading/margining>
- [S3] Hyperliquid Docs, "Margin tiers". <https://hyperliquid.gitbook.io/hyperliquid-docs/trading/margin-tiers>
- [S4] Hyperliquid Docs, "Oracle". <https://hyperliquid.gitbook.io/hyperliquid-docs/hypercore/oracle>
- [S5] Hyperliquid Docs, "Robust price indices". <https://hyperliquid.gitbook.io/hyperliquid-docs/trading/robust-price-indices>
- [S6] Hyperliquid Docs, "Auto-deleveraging". <https://hyperliquid.gitbook.io/hyperliquid-docs/trading/auto-deleveraging>
- [S7] Hyperliquid announcements channel (public web view), message no. 332 on the delisting of JELLY perpetuals, time-stamped 26 March 2025, 15:45 UTC. <https://t.me/s/hyperliquid_announcements/332>
- [S8] Hyperliquid announcements channel (public web view), message no. 334: settlement refund, account of the incident and risk changes, time-stamped 27 March 2025, 17:43 UTC. <https://t.me/s/hyperliquid_announcements/334>
- [S9] Hyperliquid announcements channel (public web view), message no. 325, time-stamped 13 March 2025, on the margin requirement on transfers, and the neighbouring messages on the ETH position and leverage changes. <https://t.me/s/hyperliquid_announcements/325>
- [S10] Cointelegraph, timeline of the JELLY incident on Hyperliquid. <https://cointelegraph.com/news/timeline-jelly-token-exploit-hyperliquid>
- [S11] The Block, "Hyperliquid delists JELLYJELLY memecoin amid whale manipulation fiasco" (26 March 2025). Extract only (HTTP 403). <https://www.theblock.co/post/348314/hyperliquid-delists-jellyjelly-memecoin-amid-whale-manipulation-fiasco>
- [S12] CoinDesk, report on the delisting of JELLYJELLY after the vault was squeezed (26 March 2025). Extract only (HTTP 429). <https://www.coindesk.com/markets/2025/03/26/hyperliquid-delists-jellyjelly-after-vault-squeezed-in-usd13m-tussle>
- [S13] ForkLog, long-form review of the incident, citing the venue's report. <https://forklog.com/en/the-price-of-popularity-and-a-lesson-for-all-hyperliquid/>
- [S14] Crypto Briefing, "Hyperliquid ditches JELLYJELLY, profits $700K as whale's gambit backfires" (26 March 2025). <https://cryptobriefing.com/hyperliquid-market-manipulation-jelly/>
- [S15] OAK Research, "Hyperliquid and the JELLY attack: context, vulnerability and team solution" (28 March 2025). <https://oakresearch.io/en/analyses/investigations/hyperliquid-jelly-attack-context-vulnerability-team-solution>
- [S16] Rekt, "Hyperliquidate II". <https://rekt.news/hyperliquidate2>
- [S17] The Defiant, "Hyperliquid to compensate JELLYJELLY traders and strengthen risk protocols" (extract only: headline and summary; HTTP 403). <https://thedefiant.io/hyperliquid-to-compensate-jellyjelly-traders-and-strengthen-risk-protocols>
- [S18] crypto.news, report on the risk changes after the incident (28 March 2025). <https://crypto.news/hyperliquid-implements-security-upgrades-following-jelly-liquidation-incident/>
- [S19] Metaverse Post, report on the compensation and the risk changes (28 March 2025). <https://mpost.io/hyperliquid-to-compensate-users-with-jelly-long-positions-and-strengthen-risk-management-following-whale-manipulation-incident>
- [S20] Hyperliquid public API, `POST https://api.hyperliquid.xyz/info` with types `meta`, `metaAndAssetCtxs`, `l2Book`, `perpsAtOpenInterestCap`, `perpDexs`, `perpDexLimits`, `spotMeta`, `candleSnapshot`, `fundingHistory`, `recentTrades`. The raw responses are not redistributed; see `DATA.md`.
- [S21] Hyperliquid Docs, "Contract specifications". <https://hyperliquid.gitbook.io/hyperliquid-docs/trading/contract-specifications>
- [S22] Hyperliquid Docs, "Delisting". <https://hyperliquid.gitbook.io/hyperliquid-docs/trading/delisting>
- [S23] Hyperliquid Docs, "HIP-3: Builder-deployed perpetuals". <https://hyperliquid.gitbook.io/hyperliquid-docs/hyperliquid-improvement-proposals-hips/hip-3-builder-deployed-perpetuals>
- [S24] Hyperliquid Docs, "Protocol vaults". <https://hyperliquid.gitbook.io/hyperliquid-docs/hypercore/vaults/protocol-vaults>
- [S25] Lighter Docs, "Liquidations and LLP (insurance fund)". <https://docs.lighter.xyz/trading/liquidations-and-llp-insurance-fund>
- [S26] Lighter Docs, "LLP strategies". <https://docs.lighter.xyz/trading/liquidations-and-llp-insurance-fund/llp-strategies>
- [S27] Lighter Docs, "Fair price marking". <https://docs.lighter.xyz/trading/fair-price-marking>
- [S28] Lighter public API, `GET https://mainnet.zklighter.elliot.ai/api/v1/orderBookDetails`, and for the check of the unit of open interest `GET .../api/v1/recentTrades`. The raw response is not redistributed; see `DATA.md`.
- [S29] Halborn, explanation of the November 2025 incident on Hyperliquid (14 November 2025). <https://halborn.com/blog/post/explained-the-hyperliquid-hack-november-2025>
- [S30] T. Chitra, "Autodeleveraging: impossibilities and optimization", arXiv:2512.01112 (2025). Abstract only. <https://arxiv.org/abs/2512.01112>
- [S31] S. Müller, N. Moumeni and A. Messaoudi, "Cost of manipulation in AMM-based oracles", arXiv:2606.03548 (2026). Abstract only. <https://arxiv.org/abs/2606.03548>
- [S32] N. Thogiti, blog post on the anatomy of the JELLY incident (27 March 2025). <https://thogiti.github.io/2025/03/27/Anatomy-DEX-Exploit-Hyperliquid-Perp-JELLY.html>
- [S33] Cointelegraph, report on the margin changes after the 4M liquidation loss (13 March 2025). <https://cointelegraph.com/news/hyperliquid-ups-margin-rules-4m-liquidation-loss>
- [S34] OneKey blog, retrospective on the incident (the account that describes the inherited position as a long). <https://onekey.so/blog/ecosystem/hyperliquid-incident-postmortem/>
- [S35] Arkham, research note on the JELLYJELLY incident (26 March 2025). <https://arkm.com/research/jellyjelly-exploit-on-hyperliquid>
- [S36] Blockworks, "Mango Markets mangled by oracle manipulation for $112M" (October 2022). Not retrieved (HTTP 403); the incident is described here only from search-result summaries. <https://blockworks.co/news/mango-markets-mangled-by-oracle-manipulation-for-112m>
- [S37] A. Hernando-Veciana, "From means to medians: optimal benchmark design", arXiv:2506.22142 (2025). Abstract only. <https://arxiv.org/abs/2506.22142>
- [S38] Hyperliquid Docs, "Fees". <https://hyperliquid.gitbook.io/hyperliquid-docs/trading/fees>
- [S39] Hyperliquid Docs, "Funding". <https://hyperliquid.gitbook.io/hyperliquid-docs/trading/funding>
- [S40] Hyperliquid announcements channel (public web view): message no. 335 (28 March 2025) on on-chain validator voting for delisting; no. 352 (30 April 2025) on the fourth component vault and the liquidator for illiquid assets; nos. 367, 374, 380 and 382 (21 May to 10 June 2025) on the activation of margin tiers. <https://t.me/s/hyperliquid_announcements/335>
- [S41] Hyperliquid Docs, "Info endpoint: perpetuals" (`perpsAtOpenInterestCap`, `perpDexLimits`), and the list of order rejection reasons in the API documentation. <https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint/perpetuals>
- [S42] Hyperliquid Docs, "HIP-3 deployer actions" (open-interest caps of builder-deployed markets). <https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/hip-3-deployer-actions>
- [S43] Hyperliquid testnet, `https://api.hyperliquid-testnet.xyz` (info and exchange endpoints), used on 15 December 2026 for the experiment of Section 8.3 with two test accounts and test funds. The reduced log is `data/processed/cap_unit_testnet.json`.
- [S44] Hydromancer. *Reservoir: Hyperliquid historical market data.* <https://docs.hydromancer.xyz/reservoir>. Frozen copy published as the Hugging Face dataset `Hydromancer/hyperliquid-reservoir`, <https://huggingface.co/datasets/Hydromancer/hyperliquid-reservoir>, licence CC BY 4.0; credit: Hydromancer, <https://hydromancer.xyz>. Read on 15 and 16 December 2026. Used in Section 7.2.
- [S45] Hyperliquid info endpoint, `vaultDetails` for the community vault (the list of its child vault addresses), read on 15 December 2026; stored as `data/processed/reservoir/vault_addresses.json`.

Sources that could not be used: the venue's posts on X (not retrievable; the same announcements were read on its Telegram channel), a Blockworks Research note on the incident (HTTP 403), a CryptoRank summary of the rule changes (HTTP 403), and a "risks" page of the Hyperliquid documentation (HTTP 404).
