# A loss bound and a safe open-interest cap for liquidation-backstop vaults

*Working paper, version 0.1 (December 2026). Author: Patrick S J Loughran.*

## Abstract

Several perpetual-futures venues run a vault that takes over liquidated positions the order book cannot absorb. In March 2025 such a vault inherited a short position in a thinly traded token whose price was then pushed up several-fold; the unrealised loss reached roughly 10 to 13.5 million US dollars before the venue's validators force-settled the market. This paper gives a small model of that failure mode and answers three questions. (1) How much can a manipulator force the vault to lose? If the liquidated leg has entry notional $N$ and margin ratio $s$ when the push begins, and the oracle is moved by a fraction $\delta$, the vault's loss is exactly $N(\delta-s)^+$, whatever the path. (2) When is this profitable? The manipulator's profit is the vault's loss minus the cost $C(\delta)$ of moving the oracle; a second route, withdrawing unrealised profit and abandoning the winning leg, yields $N[(1-w)\delta-w]-C(\delta)$ where $w$ is the margin the venue forces the account to leave behind. (3) What open-interest cap removes the incentive? $K^* = \min_r \inf_\delta C(\delta)/\varphi_r(\delta)$; for a linear order book with depth coefficient $D$ this is $K^*=\min\{4sD,\;4wD/(1-w)^2\}$. A vault whose loss per market group is limited to $V$ (bucket isolation with auto-deleveraging) changes the cap to a piecewise expression and makes the attack unprofitable at any size when $V\le s^2D$. The closed forms are validated by a discrete-event simulator and property-based tests. Applied to public figures for the March 2025 incident the loss formula gives 10.3 to 15.2 million dollars against reported figures of 10 to 13.5 million. Applied to a snapshot of public order books it shows that the *static* depth of oracle venues is far too small to justify current open interest on its own; what protects these markets in practice lies outside the static model, and the paper says so plainly.

The framing is defensive: the results are a risk bound for vault depositors and a parameter rule for venue designers.

## 1. Background and verified facts

This section records what could be established from primary and reputable secondary sources. Source keys such as [S1] refer to Section 13, which lists every URL and the date it was read. Where sources disagree, or a fact could not be verified, this is stated.

### 1.1 Hyperliquid: liquidation, backstop and prices

- **Maintenance margin.** A position is liquidated when account equity falls below the maintenance margin, which is half the initial margin at the asset's maximum leverage: from 1.25 % for a 40x asset to 16.7 % for a 3x asset [S1, S2].
- **Book liquidation.** The engine first sends market orders to the order book. For positions above 100,000 USDC only 20 % is sent at first, followed by a 30-second cooldown [S1].
- **Backstop liquidation.** If equity falls below two thirds of the maintenance margin without the book having closed the position, the position and its margin are transferred to the liquidator vault, which is a component strategy of the community vault HLP. The maintenance margin is not returned to the user [S1].
- **Mark price.** Liquidations use the mark price, the median of three inputs: the oracle price plus a 150-second moving average of the gap between the venue's mid price and the oracle; the median of the venue's best bid, best ask and last trade; and a weighted median of perpetual mid prices on five centralised exchanges [S5].
- **Oracle price.** Validators publish a spot oracle price every 3 seconds: the weighted median of spot mid prices on Binance (weight 3), OKX (2), Bybit (2), Kraken, KuCoin, Gate, MEXC, Bitfinex and Hyperliquid spot (1 each), with exceptions for assets whose primary liquidity is on Hyperliquid spot, and with an external perpetual price added when fewer than three spot components exist [S4].
- **Withdrawing unrealised profit.** Margin may be withdrawn only while the remaining margin is at least `max(initial_margin_required, 0.1 * total_position_value)` [S2]. *Disagreement:* the venue's March 2025 announcement described the new rule as a "20 % margin ratio" on margin transfers [S9]; the documentation read for this paper states the 10 % form. The paper uses the documented form and reports the sensitivity.
- **Margin tiers.** Larger positions have lower maximum leverage, hence higher maintenance margin [S3]. The public `meta` endpoint returns each market's maximum leverage and margin table [S20].
- **Auto-deleveraging (ADL).** When an account's value turns negative, profitable traders on the other side are closed against it at the previous mark price, ranked by profit and leverage [S6].
- **Order and position limits.** Market orders are limited to between 0.5 and 30 million dollars depending on maximum leverage; the contract specification lists the position limit as "N/A" [S21].
- **Open-interest caps.** No documentation page describing the cap formula was found. The venue's post-mortem states that the cap "is a dynamic function of global liquidity and OI on other venues including major CEXs" [S8]. The public API lists the markets currently at their cap (`perpsAtOpenInterestCap`) but, as far as could be established, not the numerical caps of the venue's own markets. *Unverified:* whether the numerical caps are published anywhere.
- **Delisting.** The documentation says a delisted perpetual settles at the 1-hour time-weighted oracle price [S22]. The March 2025 market was instead settled at the price at which the manipulator had opened the position [S7, S8].
- **Builder-deployed markets.** Each builder-deployed exchange has its own on-chain backstop liquidator and falls back to ADL when that liquidator cannot absorb a position [S23]. This is a form of the isolation studied in Section 6.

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
| Manipulator's deposits and withdrawals | 7.17M in, 6.26M out, about 0.9M frozen | S10 |
| Maximum leverage of the market | 3x (public API, market flagged delisted) | S20 |

Points of disagreement or doubt:

- The size of the short ranges from 4 to 8 million dollars across outlets. The venue's figure (4M) and the on-chain token counts (392 to 421 million tokens at 0.0095) agree with each other; the larger figures are not used.
- Two outlets give the oracle price before settlement as 0.50 [S12, S16]. This is ten times the roughly 0.05 implied by the reported fourfold rise, the refund price and the reported market capitalisation; it is treated here as an error in those reports.
- One retrospective describes the vault as having inherited a long position [S34]; every other source, including the venue, describes a short.
- Whether the manipulator removed margin to force the liquidation is stated by press reports [S14, S15, S13] but not in the venue's post-mortem [S8].
- The oracle for this market is described by one outlet as fed from decentralised exchanges [S12]. The oracle's composition for this market at the time could not be verified.
- The on-chain analysis most often cited by the press could not be retrieved directly (HTTP 403) [S35]; its figures are quoted second-hand from [S10].

### 1.3 Rule changes after the incident

Announced by the venue [S8]: the liquidator vault is given "a tight cap" that is a small percentage of the vault's total value and is rebalanced less often; ADL is triggered if the liquidator's loss exceeds a threshold, instead of collateral being moved automatically from the other strategies; open-interest caps are to be made "dynamic relative to market cap"; validators vote on-chain to delist assets that fall below thresholds. Two weeks earlier, after a separate loss of about 4 million dollars on a large ETH position, the venue had raised the margin required after withdrawals and reduced maximum leverage for the largest assets [S9, S33]. *Unverified:* no numerical value for the liquidator cap, the ADL threshold or the new open-interest formula was found.

### 1.4 Lighter: liquidation waterfall and bucket isolation

Lighter's documentation [S25] defines three margin fractions per market, close-out < maintenance < initial. Below maintenance, the engine places immediate-or-cancel orders at the account's "zero price" (the price that leaves its health unchanged). Below the close-out requirement, the public pool LLP takes over the positions, provided LLP itself stays above its own initial-margin requirement; positions it cannot take are auto-deleveraged. LLP's collateral is divided into "strategies", each covering a group of markets: a strategy's loss is limited to its allocated collateral, and if that collateral is exhausted the strategy's markets are auto-deleveraged while other strategies are unaffected [S26]. Each market's strategy is published as `strategy_index` in the public market-details endpoint, together with the margin fractions and open interest [S28]. The index price comes from a combination of oracle providers and the mark price is the median of an impact price, the index plus a capped premium, and a median of centralised-exchange mark prices [S27]. *Unverified:* the collateral allocated to each strategy, and the venues behind the index price.

### 1.5 A later incident with a different mechanism

In November 2025 a trader reportedly spent about 3 million dollars across 19 accounts building leveraged long positions in another token on the same venue, supported them with a large resting bid, then removed the bid; the positions were liquidated and the vault absorbed about 4.9 million dollars of bad debt, the trader losing the 3 million [S29]. The price was moved on the venue's own book, not through the oracle, and the trader lost money. The episode matters here for one reason: a cap that only removes the *profit* motive does not stop an actor willing to pay to damage the vault. Section 5.3 therefore also bounds the damage per dollar spent.

## 2. Model and assumptions

One perpetual market on one venue. Prices are quoted against a stable unit of account. The oracle price is $p$; initially $p=p_0$. A push is a relative move $\delta\ge 0$: $p = p_0(1+\delta)$. The analysis is written for an upward push against a short position; the mirror case (a downward push against a long) is identical with $\delta\in[0,1)$.

**The manipulator** controls two accounts on the venue. The *losing* account holds a short of $Q$ contracts, the *winning* account a long of $Q$ contracts, both opened at $p_0$ against each other, so that the entry notional is $N = Qp_0$. Nothing requires the other side of the winning leg to be the manipulator's own account; this matters in Section 6.

**Venue parameters.**

- $m$: maintenance margin fraction; $b<m$: the margin ratio below which the backstop takes a position over ($b=\tfrac23 m$ and $m=1/(2L_{\max})$ on Hyperliquid, so $b = 1/(3L_{\max})$; $b$ is the close-out fraction on Lighter).
- $s$: the margin ratio (equity divided by $N$) of the losing account when the push begins. The venue's rules imply $s\ge b$.
- $w\in[0,1)$: the margin ratio, relative to *current* notional, that an account must keep when it withdraws unrealised profit ($w=\max(1/L,0.1)$ under the documented Hyperliquid rule, where $L\le L_{\max}$ is the leverage the user has set; on Lighter the initial-margin fraction, an inference from the documented rule that an account must remain above its initial-margin requirement after any operation [S25]).
- $K$: the open-interest cap. The manipulator's leg cannot exceed it: $N\le K$.
- $V\in(0,\infty]$: the largest loss the backstop will absorb on this market (or market group) before the venue auto-deleverages. $V=\infty$ means the whole vault stands behind the position.

**Cost of moving the oracle.** $C(\delta)$ is the least net amount the manipulator must lose in the spot markets that feed the oracle in order to hold it at $p_0(1+\delta)$ for as long as the venue needs to act on it, including the loss on disposing of whatever was bought. $C$ is non-decreasing with $C(0)=0$. Section 5.2 specialises it.

**Assumptions.**

- **A1 (mark equals oracle).** Margin checks and liquidations use the oracle price. Real mark prices are medians that also contain the venue's own book and external perpetual prices [S5, S27]; A1 is the worst case in which those other components follow the oracle.
- **A2 (backstop rule).** When the losing account's equity falls below $b$ times its notional and the book has not closed it, the vault receives the whole position and all of the account's remaining equity, positive or negative.
- **A3 (empty perp book).** No resting third-party orders absorb the liquidation. Relaxed in Remark 1.
- **A4 (no fees, funding or interest).** These only add to the manipulator's cost.
- **A5 (static spot books).** $C$ is computed from order books as they stand: no replenishment, no arbitrage between venues. This understates $C$, so it understates the safe cap. It is the main limitation of the numerical results and is discussed in Section 11.
- **A6 (reversion).** After the push ends the oracle returns to $p_0$.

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
\Pi^* \;=\; \max_{r,\;N,\;\delta}\; \Big[\min\{N\,\varphi_r(\delta)^+,\;V\} - C(\delta)\Big]
\quad\text{subject to}\quad 0\le N\le K,\;\; \delta\ge 0,\;\; C(\delta)\le B ,
$$

where $B$ is the capital the manipulator can commit to the spot markets. (The margin posted on the venue is returned or already counted in $\varphi_r$, so it is a financing requirement, not a cost.) The venue's problem is the dual: choose $K$, and possibly $V$, $s$ and $w$ through its margin rules, so that $\Pi^*\le 0$.

The objective is linear in $N$ up to the bucket limit, so the manipulator always takes $N=K$ when $V=\infty$. The whole question is then one-dimensional: does the line $N\varphi_r(\delta)$ rise above the cost curve $C(\delta)$ anywhere?

## 4. The loss bound

**Theorem 1 (loss of the backstop).** Assume A1 to A4 and let the losing account have entry notional $N$ and margin ratio $s$ when the push begins. For every price path that reaches $p_0(1+\delta)$:

1. the vault's mark-to-market loss on the inherited position is $L(\delta) = \min\{N(\delta-s)^+,\,V\}$;
2. the vault's break-even price is $p_e = p_0(1+s)$, independent of the price at which the transfer happened, and with $Q_v$ the inherited quantity $L = Q_v\,(p-p_e)^+$ when $V=\infty$;
3. for a manipulator limited to spot capital $B$, the loss is at most $N\,(C^{-1}(B)-s)^+$, where $C^{-1}(B)=\sup\{\delta: C(\delta)\le B\}$.

*Proof.* Let the transfer happen when the mark is $p_1=p_0(1+g)$. The losing account's equity is then its starting equity less its loss, $e_1 = sN - Q(p_1-p_0) = N(s-g)$, which may be negative if the price jumped through the threshold. By A2 the vault receives a short of $Q$ contracts marked at $p_1$ together with $e_1$. At any later price $p=p_0(1+\delta)$ the vault's profit and loss is $e_1 - Q(p-p_1) = N(s-g) - N(\delta-g) = -N(\delta-s)$. The term in $g$ cancels, which proves path-independence and (1) for $V=\infty$; the bucket limit caps the loss at $V$ by definition. Setting the profit and loss to zero gives $p_e=p_0(1+s)$, which is (2). The transfer does happen before the loss region is reached: the trigger is $N(s-g) < b\,N(1+g)$, that is $g > (s-b)/(1+b)$, and $(s-b)/(1+b) < s$. For (3), a manipulator with budget $B$ can reach at most $\delta=C^{-1}(B)$ and $L$ is non-decreasing in $\delta$. $\blacksquare$

**Remark 1 (order-book absorption).** If resting third-party asks on the perpetual book take $Q_a$ contracts of the liquidation before the backstop acts, the vault inherits $Q_v = Q-Q_a$ and its loss falls. The makers who sold are now short and carry the difference: the vault's loss plus their mark-to-market loss still equals $N(\delta-s)$. Book depth on the perpetual therefore changes who bears the loss, not the manipulator's gain. This is why the cap in Section 5 does not depend on the perpetual's own depth. (The simulator checks this conservation; see Section 9.)

**Remark 2 (unbounded without a budget).** With $V=\infty$ the loss has no upper bound in $\delta$. What bounds it is the manipulator's cost, which is the subject of the next section, or a bucket limit, which is the subject of Section 6.

## 5. Profitability and the safe cap

### 5.1 Profit

**Theorem 2 (profit of the manipulator).** Assume A1 to A6 and $V=\infty$.

1. *Exit route.* For $\delta\ge s$ the manipulator's profit is $\Pi_E = N(\delta-s) - C(\delta)$: the vault's loss less the cost of moving the oracle.
2. *Withdraw route.* If $(1-w)\delta > w$ the manipulator's profit is $\Pi_W = N[(1-w)\delta - w] - C(\delta)$, and the vault's realised loss after the reversion is $N[(1-w)\delta-w]$.
3. Doing both (backstopping the losing leg and abandoning the winning leg) yields $\Pi_W - sN$ and is dominated by the withdraw route alone.

*Proof.* (1) The losing account forfeits its whole equity $sN$ (A2). The winning account gains $Q(p-p_0)=N\delta$ and realises it by selling to the vault at $p$. Net on the venue: $N\delta - sN$; net of the spot cost: $\Pi_E$. By Theorem 1 the venue-side gain equals the vault's loss, as it must, the perpetual being zero-sum. (2) At the peak the winning account's equity is its deposit plus $N\delta$ and its notional is $N(1+\delta)$; it may withdraw everything except $wN(1+\delta)$, so it takes out its deposit plus $N\delta - wN(1+\delta)$. On the reversion (A6) the account's remaining equity is $wN(1+\delta)-N\delta<0$; it is liquidated and, by A2 and A3, the vault inherits it and bears the shortfall $N\delta - wN(1+\delta)$. A fully margined losing leg returns to zero profit and loss at $p_0$. (3) follows by adding the forfeited $sN$. $\blacksquare$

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

**Theorem 3 (safe open-interest cap).** Under the assumptions of Theorem 2, no push is profitable for any attackable notional $N\le K$ if and only if

$$
K \;\le\; K^* \;=\; \min_{r\in\{E,W\}}\;\; \inf_{\delta:\;\varphi_r(\delta)>0}\; \frac{C(\delta)}{\varphi_r(\delta)} .
$$

For a linear book, $C(\delta)=cD\delta^2$:

$$
K^* \;=\; \min\Big\{\,4\,c\,s\,D\;,\;\; \frac{4\,c\,w\,D}{(1-w)^2}\Big\},
$$

the first term attained at $\delta_E=2s$ and the second at $\delta_W = 2w/(1-w)$.

*Proof.* $\Pi_r\le0$ for all $\delta$ if and only if $N\le C(\delta)/\varphi_r(\delta)$ wherever $\varphi_r(\delta)>0$ (elsewhere the profit is at most $-C(\delta)\le0$). Taking the infimum over $\delta$ and the minimum over routes gives the first statement. For the quadratic cost, $\delta^2/(\delta-s)$ has derivative $\delta(\delta-2s)/(\delta-s)^2$, which vanishes on $\delta>s$ only at $\delta=2s$, a minimum, with value $4s$. Likewise $\delta^2/((1-w)\delta-w)$ is minimised at $\delta=2w/(1-w)$ with value $4w/(1-w)^2$. $\blacksquare$

**Corollary 1 (venue parameters).** With $s=b=1/(3L_{\max})$ and $w=\max(1/L_{\max},0.1)$, the exit route binds for every $L_{\max}\ge1$ and

$$
K^* \;=\; \frac{4\,c\,D}{3\,L_{\max}} .
$$

If the venue's rules prevent the losing account from reaching the backstop threshold other than through the push itself, so that $s=1/L_{\max}$, the cap is three times larger, $4cD/L_{\max}$, still below the withdraw-route cap $4cwD/(1-w)^2$ because $w\ge 1/L_{\max}$.

**Corollary 2 (the margin buffer is what makes a cap possible).** If $s=0$ then $K^*=0$: gain is linear in $\delta$ and cost quadratic, so some small push is always profitable. A positive cap exists only because the manipulator must forfeit margin.

**Corollary 3 (best response above the cap).** For a linear book, $V=\infty$, exit route and $N>4csD$, the profit-maximising push is $\delta^*=N/(2cD)$ with profit $N^2/(4cD)-Ns$ and vault loss $N\,(N/(2cD)-s)$.

**Corollary 4 (damage per dollar).** The ratio of the vault's loss to the manipulator's spot cost, $N(\delta-s)/(cD\delta^2)$, is largest at $\delta=2s$, where it equals $N/(4csD)=N/K^*$. The ratio of open interest to the safe cap is therefore also the largest damage an attacker can do per dollar spent, whether or not the attacker profits.

**Corollary 5 (convex power-law cost).** If $C(\delta)=\kappa\,\delta^{\gamma}$ with $\gamma>1$, the exit-route cap is $\kappa\,\gamma^{\gamma}s^{\gamma-1}/(\gamma-1)^{\gamma-1}$, attained at $\delta=\gamma s/(\gamma-1)$.

**Numerical procedure.** When the books are not linear, evaluate $C(\delta)$ on a grid directly from the order books (Section 5.2), divide by $\varphi_r(\delta)$, and take the minimum. This is what `scripts/compute_table.py` does. If the book data are truncated, the minimum is only over the pushes the data cover, and the largest push examined must be reported with the result.

## 6. Bucket isolation

Suppose the backstop's loss on this market, or on the group of markets that share a collateral bucket, is limited to $V$; beyond that the venue auto-deleverages the vault's position against the winning side at the price where the bucket is exhausted. This is the design documented by Lighter [S26], the design announced by Hyperliquid for its liquidator vault after March 2025 [S8], and the design of builder-deployed exchanges [S23].

**Theorem 4 (isolated bucket).** Assume A1 to A5, the exit route, a linear book with $E=cD$, and that the winning side that is auto-deleveraged is the manipulator's own account. Then:

1. the vault's loss is at most $V$ and the manipulator's profit is $\min\{N(\delta-s)^+,V\}-E\delta^2$;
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

*Proof.* (1) Auto-deleveraging closes the vault's short against the winning long at the price at which the vault's loss equals $V$, so the long's gain net of the forfeited margin is capped at $V$. (2) For a given $\delta$ the gain is at most $V$, and it is zero unless $\delta>s$, in which case the cost exceeds $Es^2$. (3) Let $\delta_V = s+V/N$ be the push that exhausts the bucket and $\delta^*=N/(2E)$ the unconstrained optimum. If $\delta^*\le\delta_V$ the bucket does not bind and the attack is profitable exactly when $N>4sE$ (Theorem 3). If $\delta^*>\delta_V$ the best push is $\delta_V$, with profit $V-E(s+V/N)^2$, which is positive exactly when $\sqrt{V/E}>s+V/N$, that is when $V>s^2E$ and $N>V/(\sqrt{V/E}-s)$. The bucket binds, $\delta^*>\delta_V$, exactly when $N^2-2EsN-2EV>0$; at $N=4sE$ this reads $V<4s^2E$, and the left side increases in $N$ thereafter. Hence for $V\ge4s^2E$ the first notional above $4sE$ is already profitable and unconstrained, while for $s^2E<V<4s^2E$ every $N$ between $4sE$ and $V/(\sqrt{V/E}-s)$ is in the binding regime and unprofitable. The two thresholds are ordered consistently: writing $v=V/(s^2E)$, $V/(\sqrt{V/E}-s) = sE\,v/(\sqrt v-1)\ge 4sE$ for every $v>1$, with equality at $v=4$, so no notional at or below $4sE$ is profitable in either regime. For $V\le s^2E$ no push is profitable by (2). $\blacksquare$

Two consequences for design. First, a bucket smaller than $s^2E$ removes the profit motive at *any* open interest: the manipulator cannot recover even the cost of pushing the price through the forfeited margin. Second, a bucket only helps the cap when it is small relative to the market's depth, $V<4s^2E$; a large bucket leaves $K^*=4sE$ unchanged and merely limits the loss.

**Remark 3 (what the bucket does not do).** The bound on *profit* relies on the auto-deleveraged counterparty being the manipulator. On the withdraw route the manipulator has already taken the money out when the loss appears; if the other side of the open interest is held by third parties, the bucket caps the vault's loss at $V$ and the remainder is taken from those third parties through auto-deleveraging. Bucket isolation protects depositors in every case; it protects other traders only in combination with a withdrawal floor $w$ large enough to close the withdraw route, $K\le 4cwD/(1-w)^2$.

## 7. Calibration against the March 2025 incident

Historical order books for the token are not available, so the cost side of the model cannot be calibrated. The loss side can. The inputs are the reported figures of Section 1.2; the arithmetic is reproduced by `scripts/jelly_calibration.py`.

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

- **Order of magnitude.** Between the refund price and the approximate peak the formula gives a loss of 10.30M to 15.18M. The reported peak figures are 10M, 12M and 13.5M. The two larger figures fall inside the model's range and correspond to prices of 0.0419 and 0.0457, both between the refund price and the reported peak; the rounded 10M figure sits 3 % below the lower end.
- **Sign and size at settlement.** Settling at 0.0095 gives the vault a gain of 698.5k, against the venue's "about 700k" and the tracker's 703k. Conversely, the tracker's 703k implies an entry price of 0.011293, within 0.1 % of the 0.011282 reported separately.
- **The margin ratio.** The implied $s$ of 0.188 lies between the backstop threshold for a 3x market, $b$ = 0.111, and the initial margin at maximum leverage, 0.333. It is close to the 20 % margin ratio on transfers that the venue had announced two weeks earlier [S9]. This is consistent with margin having been withdrawn down to that floor before the push, as the press reported, but does not prove it.
- **What depth would have been needed.** *Estimate, extrapolating a linear book over a move of several hundred percent.* A loss of 12M at $\delta$ = 3.41 exceeds the cost of the push if $D$ < 1.03M, that is if the venues carrying half the oracle weight held less than about 10.3k of asks per 1 % of price. For the inherited position to have been inside the safe cap $4sD$, $D$ would have had to be at least 8.38M with $s=b$, or 4.96M with the implied $s$: roughly 49.6k to 83.8k of asks per 1 %.
<!-- GENERATED:JELLY:END -->

What this does and does not show. Theorem 1 is an accounting identity, so given the inherited size, the break-even price and the price path, agreement is expected; the calibration confirms that the published figures are mutually consistent under the model and that the model reproduces the size of the loss (within the range of the reports) and its sign at settlement. It is not an out-of-sample prediction. It also cannot say whether the push was profitable: the forced settlement at the entry price removed the winning legs' gains, an intervention outside the model, and reports put the manipulator's on-venue result between a loss of a few thousand dollars and a loss of about 0.9 million depending on whether frozen funds were recovered [S10], excluding any spot-market result.

## 8. Snapshot of public order books

<!-- GENERATED:SNAPSHOT:BEGIN -->
**Data.** Snapshot `20261214T163430Z` (complete). Venue-level data were fetched at 2026-12-14 16:34:30 UTC; all order books were fetched between 2026-12-14 16:34:30 UTC and 2026-12-14 16:59:35 UTC. The books were therefore not captured at one instant. The raw responses are not redistributed (see `DATA.md`); the snapshot is identified by the file list and SHA-256 hashes in `data/manifests/20261214T163430Z.sha256.csv`, and the table was produced from it by `scripts/compute_table.py`.

**Method.** For each of the 179 listed Hyperliquid perpetual markets: $s = 1/(3L_{\max})$ and $w=\max(1/L_{\max},0.1)$ from the `meta` endpoint; open interest (one side, at mark) from `metaAndAssetCtxs`; $C(\delta)$ from the stored spot books of the eight external venues named in the oracle documentation [S4], with the documented weights, using the cheapest set of venues holding at least half the weight; $K^*$ by the numerical procedure of Section 5.3 on a grid of 120 geometric points up to 5.0, using only pushes whose cost the visible books determine exactly. A second figure requires *all* venues to be moved. A venue is dropped for a market if its mid price differs from the Hyperliquid oracle by more than 5 %.

**Headline.** At the snapshot, open interest exceeded the static safe cap $K^*$ in **160 of the 161 markets that could be evaluated** (18 of 179 could not). The median ratio of open interest to $K^*$ was 60.8 (smallest 0.25, largest 4,396). Requiring every venue to be moved, 125 of 132 evaluable markets still exceeded the cap (median ratio 9.02). In 59 of the 161 evaluated markets the minimum lies at the edge of the visible book range, so the true static cap may be lower still.

**Coverage.** The evaluated markets hold 915.50M of the 5.74bn of open interest listed (16%). Most of the markets that could not be evaluated are the deepest ones, for which public endpoints return too few price levels to cover a push as large as the backstop threshold; two (HYPE and PURR) are set aside because their oracle is documented as based on Hyperliquid's own spot market [S4, S21]. The largest markets not evaluated are BTC (2.13bn), HYPE (1.15bn), ETH (1.13bn), ZEC (177.34M), XRP (69.64M), NEAR (67.95M). Nothing is claimed about them.

**How to read this.** It does *not* say that these markets can be profitably manipulated. It says that the resting depth of the oracle venues, taken alone and with no credit for replenishment, arbitrage, the median construction of the mark price or the venue's own controls, is too small to make current open interest safe by Theorem 3 in all but 1 of the evaluated markets, by a factor of 60.8 at the median. In other words the static order book is not what protects these markets. The ratio is best read as a *required resilience multiple*: the factor by which the real cost of holding the oracle away from fair value must exceed the static sweep cost for an actor controlling a leg as large as the whole open interest to have no profitable push; by Corollary 4 it is also the largest damage per dollar of static cost. It is useful for ranking markets and for sizing isolation buckets, not as an estimate of exploitability. Section 11 lists the reasons the static cost is a severe underestimate for actively arbitraged assets.

Ten largest evaluated markets by open interest (USD; "Push at min." is the $\delta$ at which $C/\varphi$ is smallest):

<!-- cols: 0.11 0.06 0.10 0.10 0.09 0.11 0.12 0.12 0.09 0.08 -->
| Market | $L_{\max}$ | Open interest | $K^*$ | Push at min. | Route | OI / $K^*$ | OI / $K^*$, all venues | Venues | Note |
|---|---|---|---|---|---|---|---|---|---|
| SOL | 20 | 261.80M | 2.00M | 0.04 | exit | 131 | 2.93 | 8 |  |
| LIT | 5 | 56.48M | 68.0k | 0.18 | exit | 831 | 169 | 5 |  |
| VVV | 3 | 51.60M | 256.5k | 0.12 | exit | 201 | 15.3 | 6 | edge |
| PUMP | 10 | 43.40M | 264.5k | 0.08 | exit | 164 | 61.7 | 7 | edge |
| XMR | 5 | 39.89M | 389.7k | 0.21 | exit | 102 | n/a | 2 |  |
| ENA | 10 | 35.73M | 206.8k | 0.08 | exit | 173 | 40.6 | 8 |  |
| AAVE | 10 | 35.28M | 235.1k | 0.06 | exit | 150 | n/a | 8 | edge |
| WLD | 10 | 20.63M | 272.6k | 0.05 | exit | 75.7 | 19.5 | 7 | edge |
| MON | 5 | 20.23M | 13.8k | 1.52 | exit | 1,461 | 407 | 7 |  |
| DOGE | 10 | 19.50M | 3.00M | 0.04 | exit | 6.49 | 2.18 | 8 | edge |

Ten highest ratios:

<!-- cols: 0.11 0.06 0.10 0.10 0.09 0.11 0.12 0.12 0.09 0.08 -->
| Market | $L_{\max}$ | Open interest | $K^*$ | Push at min. | Route | OI / $K^*$ | OI / $K^*$, all venues | Venues | Note |
|---|---|---|---|---|---|---|---|---|---|
| MELANIA | 3 | 937.6k | 213 | 0.49 | exit | 4,396 | 249 | 4 |  |
| FARTCOIN | 10 | 6.74M | 2.0k | 0.21 | exit | 3,359 | 846 | 4 |  |
| CASHCAT | 3 | 7.07M | 3.3k | 0.61 | exit | 2,155 | 1,133 | 3 |  |
| MON | 5 | 20.23M | 13.8k | 1.52 | exit | 1,461 | 407 | 7 |  |
| GRIFFAIN | 3 | 753.0k | 767 | 0.33 | exit | 981 | 171 | 4 |  |
| LIT | 5 | 56.48M | 68.0k | 0.18 | exit | 831 | 169 | 5 |  |
| WLFI | 5 | 6.30M | 7.9k | 0.62 | exit | 799 | 29.0 | 7 |  |
| STBL | 3 | 1.37M | 1.8k | 1.59 | exit | 782 | 13.5 | 4 |  |
| MEGA | 3 | 7.77M | 11.7k | 0.37 | exit | 662 | 211 | 7 |  |
| PONS | 3 | 7.06M | 11.7k | 0.52 | exit | 604 | 52.7 | 6 |  |

Eight lowest ratios:

<!-- cols: 0.11 0.06 0.10 0.10 0.09 0.11 0.12 0.12 0.09 0.08 -->
| Market | $L_{\max}$ | Open interest | $K^*$ | Push at min. | Route | OI / $K^*$ | OI / $K^*$, all venues | Venues | Note |
|---|---|---|---|---|---|---|---|---|---|
| ACE | 3 | 150.1k | 598.6k | 0.12 | exit | 0.25 | 0.18 | 3 | edge |
| ICP | 5 | 1.44M | 468.0k | 0.09 | exit | 3.08 | 0.90 | 7 | edge |
| RENDER | 5 | 1.23M | 372.9k | 0.11 | exit | 3.29 | n/a | 7 | edge |
| TRX | 10 | 7.63M | 2.12M | 0.04 | exit | 3.61 | 0.55 | 8 | edge |
| XLM | 5 | 3.38M | 901.0k | 0.08 | exit | 3.75 | 0.54 | 8 | edge |
| LTC | 10 | 9.93M | 2.24M | 0.04 | exit | 4.43 | 0.73 | 8 | edge |
| CAKE | 3 | 894.1k | 181.6k | 0.18 | exit | 4.92 | n/a | 6 |  |
| ORDI | 3 | 157.8k | 31.0k | 0.16 | exit | 5.10 | 0.43 | 6 |  |

Status of all 179 markets:

- evaluated: 102
- evaluated; minimum at edge of visible range: 59
- not evaluated: visible books cover no push beyond the backstop threshold: 16
- not evaluated: oracle documented as based on Hyperliquid spot: 2

The full table, including the per-route caps, the closed-form value $4s\hat D$ with $\hat D$ read at $\delta=2s$, the venues used and excluded, and the depth of the perpetual's own book within $s$ of the mid, is in `data/processed/20261214T163430Z/hyperliquid_markets.csv` and on the web page.

**Lighter.** The public market-details endpoint [S28], fetched at 2026-12-14 16:34:40 UTC, listed 218 active perpetual markets assigned to 6 distinct strategy indices, with close-out margin fractions between 0.008 and 0.133 (median 0.040). With $s$ equal to the close-out fraction the linear cap is $4sD$, so $K^*/D$ ranges from 0.032 to 0.53. The collateral allocated to each strategy is not published in the sources found, so Theorem 4 could not be evaluated numerically. As a proxy only, applying the same spot books to the 81 Lighter markets whose ticker matches an evaluated Hyperliquid market (which assumes, without verification, that Lighter's index providers draw on the same venues), reported open interest exceeded the proxy cap in 72 of 81 (median ratio 5.87). Lighter's per-order book endpoint was deliberately not used because its responses contain account identifiers.
<!-- GENERATED:SNAPSHOT:END -->

## 9. Numerical validation

The package `backstop_bound` contains the closed forms (`model.py`), exact order-book cost functions and the weighted-median oracle (`book.py`), and a discrete-event simulator (`sim.py`). The simulator matches spot orders level by level, publishes a weighted-median oracle every 3 seconds, runs margin checks, book liquidation with the 20 % partial rule and cooldown, backstop takeover, withdrawal subject to the floor $w$, bucket exhaustion with auto-deleveraging, and tracks the cash of every account. It uses only synthetic books and has no network code.

The tests (`pytest`, with `hypothesis` generating random books and parameters) check that:

- on random non-linear books the simulated vault loss equals $N(\delta-s)$ and the simulated profit equals the loss minus an independently computed cost, to rounding error, and that venue-side cash sums to zero (Theorems 1 and 2);
- on fine linear books the simulated profit changes sign at $N=4sD_{\text{maj}}$ (Theorem 3), and the closed-form optimum matches the simulated profit;
- the numerical cap computed from random books is never profitable when simulated;
- the withdraw route gives $N[(1-w)\delta-w]$ less cost and a realised vault loss of the same amount;
- with a bucket the vault's loss never exceeds $V$, the profit equals $\min\{N(\delta-s),V\}$ less cost, and the piecewise cap of Theorem 4 is a threshold (also checked by brute force over a grid);
- third-party asks on the perpetual book reduce the vault's loss, leave the manipulator's profit unchanged, and conserve the total first-round loss (Remark 1).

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

## 10. Prior work, and what is new here

- **Auto-deleveraging.** Chitra [S30] gives a formal model of ADL and an empirical study of the October 2025 event on Hyperliquid. It does not treat manipulation of a backstop vault or open-interest caps.
- **Cost of oracle manipulation.** Müller, Moumeni and Messaoudi [S31] define the cost of manipulating oracles built on automated market makers as the least mark-to-market loss needed to move the oracle by a given factor, give closed forms, and study weighted means and medians. Hernando-Veciana [S37] studies means against medians as manipulation-resistant benchmarks. Neither connects the cost to a derivative venue's backstop or to position limits. The quadratic cost of sweeping a linear book used in Section 5.2 is elementary and standard.
- **Incident analyses.** Post-mortems of the March 2025 incident [S13, S15, S16, S32] describe the mechanism and propose remedies qualitatively; one suggests heuristic caps such as open interest of 10 to 20 % of circulating market value [S32]. None that was found derives a cap from depth and margin parameters.
- **Withdraw-and-abandon.** The pattern is known from the 2022 Mango Markets incident [S36].

What appears to be new, to the limited extent of the search carried out for this paper: the path-independent identity $L=N(\delta-s)^+$ for the backstop's loss and its observable form through the break-even price; the reduction of both extraction routes to $N\varphi_r(\delta)-C(\delta)$; the closed-form cap $\min\{4sD,4wD/(1-w)^2\}$ and its interpretation as damage per dollar; and the piecewise cap under bucket isolation, including the size-independent threshold $V\le s^2D$. What is not new: the ingredients. The literature search was a small number of web queries and should not be read as exhaustive; a closer precedent may exist.

## 11. Limitations

1. **Static books (A5).** This is the dominant limitation. Real books refill, arbitrageurs trade against a displaced price, and a push has to be held for several oracle updates. The static cost is a lower bound that can be far below the real cost for an actively arbitraged asset, and correspondingly the static cap far below what is safe in practice. The static cap is informative for assets whose price is formed on a few thin venues, which is the case the March 2025 incident represents.
2. **Mark equals oracle (A1).** Real mark prices are medians of three inputs. Moving only the spot oracle moves one input; the manipulator must also move the venue's own book or the external perpetual prices. The model gives this protection no credit.
3. **Attackable notional.** The snapshot compares the cap with total open interest. One actor rarely holds all of it; the comparison is a ceiling.
4. **One direction.** Only upward pushes against shorts are tabulated. Downward pushes need inventory to sell and are bounded by $\delta<1$.
5. **Oracle composition.** The per-asset composition of the oracle is not public; the tables assume every listed venue on which the asset trades contributes with the documented weight, identify assets by ticker with a 5 % price check, and assume the documented tie-breaking convention that favours the manipulator.
6. **Truncated data.** Public endpoints return a limited number of price levels. Caps are computed only over pushes the data cover.
7. **Reversion (A6) and exits.** The withdraw route assumes the price returns to its start; the exit route assumes the vault buys back at the peak. If outside buyers join the move, as happened when other exchanges listed the token during the March 2025 incident [S11, S13], the manipulator's spot inventory may be sold at a gain and $C$ can be negative. No cap of this form covers that case.
8. **Preparation.** A manipulator may depress the price before opening the position, so that part of the later rise is a recovery that costs little [S13]. In the model this is a lower $C$.
9. **Fees, funding, financing and the venue's discretionary responses** (freezing accounts, forced settlement) are outside the model. The last of these decided the actual outcome in March 2025.
10. **Actors who do not seek profit.** Section 1.5 and Corollary 4.
11. **Verification.** Web sources were read through an automated retrieval tool that returns extracts and summaries; numbers were transcribed from those. Anyone relying on a figure should re-read the source.

## 12. Reproducing the numbers

See `README.md`. In brief: `pytest` runs the validation and `scripts/record_tests.py` records its result lines; `scripts/pull_snapshot.py` collects a time-stamped raw snapshot into `data/raw/`, which is kept out of the repository (`DATA.md` explains why and lists what is published in its place); `scripts/compute_table.py` produces the per-market table from a raw snapshot; `scripts/jelly_calibration.py` produces Section 7; `scripts/build_outputs.py` writes the generated blocks of this paper, the README and the web page.

## 13. Sources

All sources were read on 14 December 2026 (UTC). "Second-hand" means the fact is quoted from another outlet that could not itself be retrieved.

- [S1] Hyperliquid Docs, "Liquidations". <https://hyperliquid.gitbook.io/hyperliquid-docs/trading/liquidations>
- [S2] Hyperliquid Docs, "Margining". <https://hyperliquid.gitbook.io/hyperliquid-docs/trading/margining>
- [S3] Hyperliquid Docs, "Margin tiers". <https://hyperliquid.gitbook.io/hyperliquid-docs/trading/margin-tiers>
- [S4] Hyperliquid Docs, "Oracle". <https://hyperliquid.gitbook.io/hyperliquid-docs/hypercore/oracle>
- [S5] Hyperliquid Docs, "Robust price indices". <https://hyperliquid.gitbook.io/hyperliquid-docs/trading/robust-price-indices>
- [S6] Hyperliquid Docs, "Auto-deleveraging". <https://hyperliquid.gitbook.io/hyperliquid-docs/trading/auto-deleveraging>
- [S7] Hyperliquid announcements channel (public web view), message no. 332 on the delisting of JELLY perpetuals. The web view shows times but not calendar dates; press reports date it 26 March 2025. <https://t.me/s/hyperliquid_announcements/331>
- [S8] Hyperliquid announcements channel (public web view), message no. 333: settlement refund, account of the incident and risk changes. Press reports date the corresponding post 27 March 2025 [S19]. <https://t.me/s/hyperliquid_announcements/333>
- [S9] Hyperliquid announcements channel (public web view), messages no. 324 to 328 on the ETH position, leverage changes and the margin requirement on transfers; dated 12 to 15 March 2025 by [S33]. <https://t.me/s/hyperliquid_announcements/331>
- [S10] Cointelegraph, timeline of the JELLY incident on Hyperliquid. <https://cointelegraph.com/news/timeline-jelly-token-exploit-hyperliquid>
- [S11] The Block, "Hyperliquid delists JELLYJELLY memecoin amid whale manipulation fiasco" (26 March 2025). <https://www.theblock.co/post/348314/hyperliquid-delists-jellyjelly-memecoin-amid-whale-manipulation-fiasco>
- [S12] CoinDesk, report on the delisting of JELLYJELLY after the vault was squeezed (26 March 2025). <https://www.coindesk.com/markets/2025/03/26/hyperliquid-delists-jellyjelly-after-vault-squeezed-in-usd13m-tussle>
- [S13] ForkLog, long-form review of the incident, citing the venue's report. <https://forklog.com/en/the-price-of-popularity-and-a-lesson-for-all-hyperliquid/>
- [S14] Crypto Briefing, "Hyperliquid ditches JELLYJELLY, profits $700K as whale's gambit backfires" (26 March 2025). <https://cryptobriefing.com/hyperliquid-market-manipulation-jelly/>
- [S15] OAK Research, "Hyperliquid and the JELLY attack: context, vulnerability and team solution" (28 March 2025). <https://oakresearch.io/en/analyses/investigations/hyperliquid-jelly-attack-context-vulnerability-team-solution>
- [S16] Rekt, "Hyperliquidate II". <https://rekt.news/hyperliquidate2>
- [S17] The Defiant, "Hyperliquid to compensate JELLYJELLY traders and strengthen risk protocols" (only the headline and summary could be retrieved). <https://thedefiant.io/hyperliquid-to-compensate-jellyjelly-traders-and-strengthen-risk-protocols>
- [S18] crypto.news, report on the risk changes after the incident (28 March 2025). <https://crypto.news/hyperliquid-implements-security-upgrades-following-jelly-liquidation-incident/>
- [S19] Metaverse Post, report on the compensation and the risk changes (28 March 2025). <https://mpost.io/hyperliquid-to-compensate-users-with-jelly-long-positions-and-strengthen-risk-management-following-whale-manipulation-incident>
- [S20] Hyperliquid public API, `POST https://api.hyperliquid.xyz/info` with types `meta`, `metaAndAssetCtxs`, `l2Book`, `perpsAtOpenInterestCap`. The raw responses are not redistributed; see `DATA.md`.
- [S21] Hyperliquid Docs, "Contract specifications". <https://hyperliquid.gitbook.io/hyperliquid-docs/trading/contract-specifications>
- [S22] Hyperliquid Docs, "Delisting". <https://hyperliquid.gitbook.io/hyperliquid-docs/trading/delisting>
- [S23] Hyperliquid Docs, "HIP-3: Builder-deployed perpetuals". <https://hyperliquid.gitbook.io/hyperliquid-docs/hyperliquid-improvement-proposals-hips/hip-3-builder-deployed-perpetuals>
- [S24] Hyperliquid Docs, "Protocol vaults". <https://hyperliquid.gitbook.io/hyperliquid-docs/hypercore/vaults/protocol-vaults>
- [S25] Lighter Docs, "Liquidations and LLP (insurance fund)". <https://docs.lighter.xyz/trading/liquidations-and-llp-insurance-fund>
- [S26] Lighter Docs, "LLP strategies". <https://docs.lighter.xyz/trading/liquidations-and-llp-insurance-fund/llp-strategies>
- [S27] Lighter Docs, "Fair price marking". <https://docs.lighter.xyz/trading/fair-price-marking>
- [S28] Lighter public API, `GET https://mainnet.zklighter.elliot.ai/api/v1/orderBookDetails`. The raw response is not redistributed; see `DATA.md`.
- [S29] Halborn, explanation of the November 2025 incident on Hyperliquid (14 November 2025). <https://halborn.com/blog/post/explained-the-hyperliquid-hack-november-2025>
- [S30] T. Chitra, "Autodeleveraging: impossibilities and optimization", arXiv:2512.01112 (2025). <https://arxiv.org/abs/2512.01112>
- [S31] S. Müller, N. Moumeni and A. Messaoudi, "Cost of manipulation in AMM-based oracles", arXiv:2606.03548 (2026). <https://arxiv.org/abs/2606.03548>
- [S32] N. Thogiti, blog post on the anatomy of the JELLY incident (27 March 2025). <https://thogiti.github.io/2025/03/27/Anatomy-DEX-Exploit-Hyperliquid-Perp-JELLY.html>
- [S33] Cointelegraph, report on the margin changes after the 4M liquidation loss (13 March 2025). <https://cointelegraph.com/news/hyperliquid-ups-margin-rules-4m-liquidation-loss>
- [S34] OneKey blog, retrospective on the incident (the account that describes the inherited position as a long). <https://onekey.so/blog/ecosystem/hyperliquid-incident-postmortem/>
- [S35] Arkham, research note on the JELLYJELLY incident (26 March 2025). Not retrieved (HTTP 403); cited second-hand through [S10]. <https://arkm.com/research/jellyjelly-exploit-on-hyperliquid>
- [S36] Blockworks, "Mango Markets mangled by oracle manipulation for $112M" (October 2022). Not retrieved (HTTP 403); the incident is described here only from search-result summaries. <https://blockworks.co/news/mango-markets-mangled-by-oracle-manipulation-for-112m>
- [S37] A. Hernando-Veciana, "From means to medians: optimal benchmark design", arXiv:2506.22142 (2025). <https://arxiv.org/abs/2506.22142>

Sources that could not be used: the venue's posts on X (not retrievable; the same announcements were read on its Telegram channel), a Blockworks Research note on the incident (HTTP 403), a CryptoRank summary of the rule changes (HTTP 403), and a "risks" page of the Hyperliquid documentation (HTTP 404).
