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
<!-- GENERATED:JELLY:END -->

What this does and does not show. Theorem 1 is an accounting identity, so given the inherited size, the break-even price and the price path, agreement is expected; the calibration confirms that the published figures are mutually consistent under the model and that the model reproduces the size of the loss (within the range of the reports) and its sign at settlement. It is not an out-of-sample prediction. On the profit side the event fixes the venue-side terms of Theorems 2 and 5 (the gain on paper, the forfeited margin, fees and funding) and shows that assumption A3 held; it does not fix the spot-side cost, and the forced settlement at the entry price, the event of probability $q$ in Theorem 5, removed the gain.

### 7.2 Backstop liquidations from July 2025 to November 2026

<!-- GENERATED:RESERVOIR:BEGIN -->
<!-- GENERATED:RESERVOIR:END -->

## 8. Snapshot of public order books

<!-- GENERATED:SNAPSHOT:BEGIN -->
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
