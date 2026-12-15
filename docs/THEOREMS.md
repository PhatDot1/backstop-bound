# Precise statements of the results

This file restates every result of `paper/backstop_bound.md` as a statement about real numbers, with all hypotheses explicit, so that each can be checked mechanically without reading the paper. The economic reading of each symbol is given once, in Section 0, and is not needed for the proofs. Where writing these statements exposed a gap in the paper's proofs, Section 8 says what was changed.

Scope. Everything here is for an upward push against a short. For a downward push the exit-route statements hold with $1+g$ replaced by $1-g$ in the transfer rule; the withdraw-route statements do not (the extracted fraction becomes $(1+w)\delta-w$), and nothing below is claimed for that case.

Numbering. Statement numbers follow this file, not the paper: for Theorem 4 the paper's parts 2 and 3 are statements 1 and 2 here, and statement 3 here is additional; for Proposition 1 the paper's part (ii) (a leg split across first-tier accounts starts at $b_0$) is an immediate consequence of (i) and has no separate statement here.

Conventions. All quantities are real. $x^+ = \max\{x,0\}$. $\inf\emptyset = +\infty$. "Profitable" means strictly positive profit.

## 0. Symbols

| Symbol | Domain | Reading |
|---|---|---|
| $p_0$ | $p_0>0$ | oracle price when the push begins |
| $Q$ | $Q>0$ | size of each leg in contracts |
| $N$ | $N = Qp_0 > 0$ | entry notional of each leg (one side: the long leg and the short leg each have notional $N$) |
| $\delta$ | $\delta\ge0$ | relative push: the price is $p=p_0(1+\delta)$ |
| $s$ | $s\ge0$ ($s>0$ where stated) | equity of the losing account divided by $N$ when the push begins |
| $b$ | $0\le b\le s$ ($b>0$ in the paper) | backstop threshold: the account is transferred when equity $<b\,\times$ current notional |
| $w$ | $0\le w<1$ | margin ratio, on current notional, that must remain after a withdrawal |
| $V$ | $0<V\le\infty$ | largest loss the backstop absorbs before auto-deleveraging |
| $C$ | $C:[0,\infty)\to[0,\infty)$, non-decreasing, $C(0)=0$ | spot-side cost of holding the price at $p_0(1+\delta)$ |
| $E$ | $E>0$ | coefficient of a quadratic cost, $C(\delta)=E\delta^2$ ($E=cD$ in the paper) |
| $K$ | $K\ge0$ | open-interest cap, on one side of the market: admissible legs have $0<N\le K$ |

## 1. Accounting model (definitions used by Theorems 1 and 2)

**D1 (losing account).** A short of $Q$ contracts opened at $p_0$ with equity $sN$. At price $p_0(1+g)$, $g\ge0$, its equity is $e(g)=N(s-g)$ and its notional is $N(1+g)$.

**D2 (transfer rule).** The account is *transferable* at $g$ when $e(g) < b\,N(1+g)$. A *transfer at $g_1$* gives the vault the short of $Q$ contracts, marked at $p_0(1+g_1)$, together with the amount $e(g_1)$ (which may be negative). No part of the position is closed in the order book before the transfer (assumption A3 of the paper).

**D3 (vault's profit and loss).** After a transfer at $g_1$, at price $p_0(1+\delta)$ the vault's profit and loss is $\mathrm{PnL}_v(\delta) = e(g_1) - Q\,(p_0(1+\delta) - p_0(1+g_1))$. Its loss is $L_\infty(\delta) = (-\mathrm{PnL}_v(\delta))^+$ and, with a bucket limit, $L(\delta)=\min\{L_\infty(\delta),V\}$.

**D4 (winning account).** A long of $Q$ contracts opened at $p_0$ with deposit $d\ge0$. At price $p_0(1+\delta)$ its equity is $d+N\delta$ and its notional $N(1+\delta)$.

## 2. Theorem 1 (loss of the backstop)

**Hypotheses.** $N>0$, $0\le b\le s$, $0<V\le\infty$, and a transfer at some $g_1\ge0$ (D1 to D3).

**Statement.**

1. For every $\delta\ge0$ and every $g_1\ge 0$: $\mathrm{PnL}_v(\delta) = -N(\delta-s)$. Hence $L_\infty(\delta)=N(\delta-s)^+$ and $L(\delta)=\min\{N(\delta-s)^+,V\}$, independent of $g_1$.
2. $\mathrm{PnL}_v(\delta)=0$ if and only if $\delta = s$, that is at the price $p_e=p_0(1+s)$; and $L_\infty = Q\,(p-p_e)^+$ with $p=p_0(1+\delta)$.
3. (Transfer precedes loss.) The account is transferable at $g$ if and only if $g>(s-b)/(1+b)$. Moreover $(s-b)/(1+b)\le s$, with equality if and only if $b(1+s)=0$. In particular, if $b>0$ the account is transferable at every $g\ge s$; if $b=0$ it is transferable at every $g>s$.
4. (Budget.) If $B\ge0$ and $\delta^{\max}=\sup\{\delta\ge0: C(\delta)\le B\}<\infty$, then $L_\infty(\delta)\le N(\delta^{\max}-s)^+$ for every $\delta$ with $C(\delta)\le B$.

**Proof sketch.** (1) $e(g_1) - N(\delta-g_1) = N(s-g_1)-N(\delta-g_1)$. (3) $N(s-g)<bN(1+g) \iff s-b<g(1+b)$. (4) Monotonicity of $x\mapsto N(x-s)^+$.

**Remark (order-book absorption, Remark 1 of the paper).** Let $Q=Q_v+Q_a$ with $Q_v,Q_a\ge0$. Third parties sell $Q_a$ contracts to the liquidation in fills $(q_k,x_k)$, $\sum_k q_k=Q_a$, at any prices $x_k>0$; the vault then receives $Q_v$ contracts at the transfer price $p_1$ together with the account's remaining equity $e' = sN - Q(p_1-p_0) - \sum_k q_k(x_k-p_1)$. At a final price $p=p_0(1+\delta)$ the vault's profit and loss is $e'-Q_v(p-p_1)$ and the third parties' is $\sum_k q_k(x_k-p)$.

1. (Conservation.) The two sum to $-N(\delta-s)$, for any fills.
2. (Reduction.) If $x_k\le p$ for every $k$, the vault's profit and loss is at least $-N(\delta-s)$: absorption does not increase its loss.
3. (The condition is needed.) $Q=10$, $p_0=100$, $s=1/10$, $p_1=120$, $p=125$, one fill of 5 at 130: the vault loses 175 against 150 with no fill; the third parties gain 25.

An earlier text of the paper said the vault's loss "falls" without the condition in 2; that was false and is corrected.

## 3. Theorem 2 (profit of the manipulator)

**Hypotheses.** D1 to D4, $V=\infty$, $N>0$, $s\ge0$, $0\le w<1$, cost function $C$ as in Section 0. The winning account can be closed at the pushed price and the venue pays out its gain (A7), and after the push the price returns to $p_0$ (A6, used only in part 2).

**Definitions.** $\varphi_E(\delta)=\delta-s$ and $\varphi_W(\delta)=(1-w)\delta-w$.

**Statement.**

1. (Exit route.) Suppose the losing account has been transferred and the winning account closes at $p_0(1+\delta)$. Then the manipulator's total profit (both accounts, plus spot) is $\Pi_E(N,\delta)=N\varphi_E(\delta)-C(\delta)$. If no transfer has happened and both legs are closed at $p_0(1+\delta)$, the total profit is $-C(\delta)$.
2. (Withdraw route.) Suppose the losing account is fully margined and never transferred. If $\varphi_W(\delta)\le0$ no amount beyond the deposit can be withdrawn and the total profit is $-C(\delta)$. Suppose $\varphi_W(\delta)>0$. If the winning account withdraws $d + N\delta - wN(1+\delta)$ at $p_0(1+\delta)$ (the most that leaves equity $wN(1+\delta)$) and the price returns to $p_0$, then the winning account's equity at $p_0$ is $wN(1+\delta)-N\delta = -N\varphi_W(\delta) <0$; the manipulator's total profit is $\Pi_W(N,\delta)=N\varphi_W(\delta)-C(\delta)$; and the shortfall left to the vault is $N\varphi_W(\delta)$.
3. Combining a transferred losing leg with the withdraw route yields $\Pi_W - sN \le \Pi_W$.

**Proof sketch.** (1) Winning leg: $+N\delta$. Losing account: its whole equity $sN$ is lost (D2 gives $e(g_1)$ to the vault and the account's cumulative loss is $sN - 0$). Sum $N\delta-sN$. Without a transfer the legs cancel: $+N\delta-N\delta$. (2) Withdrawn amount minus deposit is $N\delta-wN(1+\delta)=N\varphi_W(\delta)$; the losing leg's profit and loss at $p_0$ is $0$.

## 4. Theorem 3 (safe cap)

This is a statement about functions only.

**Hypotheses.** $C:[0,\infty)\to[0,\infty)$ (no monotonicity or continuity is needed). $\varphi:[0,\infty)\to\mathbb R$ arbitrary. Define $\Pi(N,\delta)=N\varphi(\delta)-C(\delta)$ where $\varphi(\delta)>0$, and assume the profit is at most $-C(\delta)\le0$ where $\varphi(\delta)\le0$ (this is what Theorem 2 gives: where $\varphi_r(\delta)\le 0$ the route is either unavailable or yields $N\varphi_r(\delta)-C(\delta)\le -C(\delta)$). Let
$$K^*_\varphi=\inf\{C(\delta)/\varphi(\delta) : \delta\ge0,\ \varphi(\delta)>0\}.$$

**Statement (general).** For $K\ge0$: [for all $N\in(0,K]$ and all $\delta\ge0$ with $\varphi(\delta)>0$, $N\varphi(\delta)-C(\delta)\le0$] if and only if $K\le K^*_\varphi$.

With two routes, $K^*=\min\{K^*_{\varphi_E},K^*_{\varphi_W}\}$ and the same equivalence holds for "no route and no $\delta$ gives positive profit".

**Statement (quadratic cost).** Let $E>0$, $C(\delta)=E\delta^2$.

- If $s>0$: $\inf_{\delta>s}E\delta^2/(\delta-s)=4sE$, attained only at $\delta=2s$. If $s=0$ the infimum is $0$ (not attained).
- If $0<w<1$: $\inf_{\delta>w/(1-w)}E\delta^2/((1-w)\delta-w)=4wE/(1-w)^2$, attained only at $\delta=2w/(1-w)$. If $w=0$ the infimum is $0$.
- Hence for $s>0$, $0<w<1$: $K^*=\min\{4sE,\,4wE/(1-w)^2\}$.
- The equivalence is over the two routes of Theorem 2 with no budget constraint. Dividing $N$ between the routes at one push gives $N_1\varphi_E+N_2\varphi_W-C\le\max_r N\varphi_r - C$ for $N_1+N_2=N$, $N_i\ge0$.

**Corollary 1.** For every real $L\ge1$, with $s=1/(3L)$ and $w=\max\{1/L,\,1/10\}$ (and $w<1$, i.e. $L>1$): $4s\le 4w/(1-w)^2$, so $K^*=4E/(3L)$. For $L=1$ the withdraw route does not exist ($w=1$) and $K^*=4E/3$. More generally $s\le w$ and $0<w<1$ imply $4s\le4w/(1-w)^2$.

**Corollary 2.** $s=0$ and $C(\delta)=E\delta^2$ (more generally $C(\delta)/\delta\to0$ as $\delta\to0$) imply $K^*=0$: for every $N>0$ there is $\delta>0$ with $N\delta-E\delta^2>0$ (take $\delta=N/(2E)$).

**Corollary 3.** For $s\ge0$, $N>0$: $\max_{\delta\ge0}[N(\delta-s)-E\delta^2]=N^2/(4E)-Ns$, attained at $\delta^*=N/(2E)$; it is positive if and only if $N>4sE$; and $N(\delta^*-s)=N(N/(2E)-s)$.

**Corollary 4.** For $s>0$, $N>0$: $\sup_{\delta>s}N(\delta-s)/(E\delta^2)=N/(4sE)$, attained at $\delta=2s$.

**Corollary 5.** For $\kappa>0$, $\gamma>1$, $s>0$: $\inf_{\delta>s}\kappa\delta^\gamma/(\delta-s)=\kappa\gamma^\gamma s^{\gamma-1}/(\gamma-1)^{\gamma-1}$, attained at $\delta=\gamma s/(\gamma-1)$.

## 5. Theorem 4 (isolated bucket)

**Hypotheses.** $E>0$, $s>0$, $0<V<\infty$. Profit function $\Pi_V(N,\delta)=\min\{N(\delta-s)^+,V\}-E\delta^2$ for $N>0$, $\delta\ge0$. (This is the profit for $\delta\ge s$ and an upper bound on it for $\delta<s$, where the true profit is non-positive; the statements below are unaffected. The mark is treated as continuous, so that auto-deleveraging happens exactly when the loss reaches $V$.) (Reading: exit route; the auto-deleveraged counterparty is the manipulator's own winning account, so its gain net of forfeited margin is capped at $V$.)

**Statement.**

1. $\sup_{N>0,\delta\ge0}\Pi_V(N,\delta) \le (V-Es^2)^+$; more precisely $\Pi_V(N,\delta)<V-Es^2$ whenever $\Pi_V(N,\delta)>0$, and the supremum equals $(V-Es^2)^+$ (approached as $N\to\infty$, $\delta\downarrow s$ with $N(\delta-s)\ge V$).
2. Define
$$K^*(V)=\begin{cases}+\infty,& V\le s^2E,\\ V/(\sqrt{V/E}-s),& s^2E<V<4s^2E,\\ 4sE,& V\ge4s^2E.\end{cases}$$
Then for every $N>0$: [there exists $\delta\ge0$ with $\Pi_V(N,\delta)>0$] if and only if $N>K^*(V)$.
3. $K^*(V)\ge4sE$ for every $V$, with equality if and only if $V\ge4s^2E$; and $K^*$ is continuous and non-increasing in $V$ on $(s^2E,\infty)$.

**Proof sketch.** (1) $\Pi_V>0$ forces $\delta>s$, so $E\delta^2>Es^2$, and the gain is at most $V$. (2) Fix $N$ and write $r=\sqrt{V/E}$. A profitable $\delta$ exists iff some $\delta$ satisfies both $E\delta^2<N(\delta-s)$ and $E\delta^2<V$. The first set is the open interval $(\delta_-,\delta_+)$ with $\delta_\pm=(N\pm\sqrt{N^2-4sEN})/(2E)$, non-empty iff $N>4sE$; the second is $\{\delta<r\}$. They meet iff $N>4sE$ and $\delta_-<r$. Now $\delta_-<r$ iff [$r\ge N/(2E)$] or [$r<N/(2E)$ and $Er^2-Nr+Ns<0$], and $Er^2-Nr+Ns<0\iff N(r-s)>Er^2\iff$ [$r>s$ and $N>Er^2/(r-s)$]. So a profitable push exists iff
$$N>4sE\quad\text{and}\quad\big[\,N\le2Er\ \ \text{or}\ \ (r>s\ \text{and}\ N>Er^2/(r-s))\,\big].$$
If $r\le s$ both alternatives fail for every $N>4sE$ (the first because $2Er\le2Es<4sE$). If $s<r<2s$ the first fails for $N>4sE$ (as $2Er<4sE$) and the condition is $N>Er^2/(r-s)$, which already implies $N>4sE$ by (3). If $r\ge2s$ then $Er^2/(r-s)\le2Er$ (equivalent to $r\ge2s$), so the two alternatives cover every $N$ and the condition is $N>4sE$. Finally $Er^2/(r-s)=V/(\sqrt{V/E}-s)$, and $r\le s$, $s<r<2s$, $r\ge2s$ are $V\le s^2E$, $s^2E<V<4s^2E$, $V\ge4s^2E$. (3) With $v=V/(s^2E)>1$: $V/(\sqrt{V/E}-s)=sE\,v/(\sqrt v-1)$ and $v-4(\sqrt v-1)=(\sqrt v-2)^2\ge0$.

*Note for formalisation.* The paper proves statement 2 by a case split on whether the bucket binds at the unconstrained optimum $N/(2E)$. The derivation above, through the roots $\delta_\pm$, is equivalent and has no case in which an inequality is left implicit; see Section 8.

## 6. Theorem 5 (fees, funding, discretionary settlement)

**Hypotheses.** $s\ge0$; $f_o\ge0$; $0\le f_c<1$; $\psi\in\mathbb R$; $0\le q<1$; $N>0$; $C$ as in Section 0; the losing leg has been transferred at the pushes considered (true for every $\delta>0$ if $s=b$, and for every $\delta>\sigma/\alpha$ if $\psi\ge0$, because then $\sigma\ge s$ and $\alpha\le1$). Reading: with probability $1-q$ the winning leg receives $N\delta-f_cN(1+\delta)$, with probability $q$ it receives $0$; in both cases the manipulator pays $sN+f_oN+\psi N(1+\delta)+C(\delta)$. $q$ does not depend on $N$ or $\delta$. The manipulator maximises expected profit.

**Definitions.** $\alpha=(1-q)(1-f_c)-\psi$, $\sigma=s+f_o+(1-q)f_c+\psi$.

**Statement.**

1. The expected profit is $\bar\Pi(N,\delta)=N(\alpha\delta-\sigma)-C(\delta)$. (Identity: $(1-q)(\delta-f_c(1+\delta))-s-f_o-\psi(1+\delta)=\alpha\delta-\sigma$.)
2. $\alpha+\sigma=1-q+s+f_o>0$, so $\alpha\le0$ implies $\sigma>0$, and then $\bar\Pi\le0$ for all $N,\delta$. If $\alpha>0$: [for all $N\in(0,K]$, $\delta\ge0$: $\bar\Pi(N,\delta)\le0$] iff $K\le K^*_5:=\inf\{C(\delta)/(\alpha\delta-\sigma):\alpha\delta>\sigma\}$ (Theorem 3 with $\varphi=\alpha\delta-\sigma$; the paper states the case $\sigma>0$. If $\alpha>0$ and $\sigma\le0$ the set $\{\alpha\delta>\sigma\}$ is all of $\delta>0$ and, for $C(\delta)/\delta\to0$, $K^*_5=0$.) In `model.py`, `gain_coefficients` raises an error when $\alpha\le0$ instead of returning an infinite cap, and `safe_cap_affine` also accepts $\sigma=0$, where it returns the infimum $\kappa/\alpha$.
3. Let $E>0$, $\kappa\ge0$, $\alpha>0$, $\sigma>0$, $C(\delta)=E\delta^2+\kappa\delta$. Then $K^*_5=(2E\delta^\circ+\kappa)/\alpha$ with $\delta^\circ=(\sigma+\sqrt{\sigma^2+\alpha\kappa\sigma/E})/\alpha$, attained only at $\delta^\circ$.
4. With $\kappa=0$: $K^*_5=4E\sigma/\alpha^2$. With $f_o=f_c=\psi=\kappa=0$ and $s>0$: $K^*_5=4sE/(1-q)^2$.

**Corollary 6.** Let $s>0$, $E>0$, $\rho>1$, $N=\rho\cdot4sE$, no fees or funding. Then [$\forall\delta$: $\bar\Pi(N,\delta)\le0$] iff $q\ge1-\rho^{-1/2}$.

**Proof sketch.** (3) $g(\delta)=(E\delta^2+\kappa\delta)/(\alpha\delta-\sigma)$ on $\delta>\sigma/\alpha$; numerator of $g'$ is $P(\delta)=\alpha E\delta^2-2E\sigma\delta-\kappa\sigma$; $P(\sigma/\alpha)=-E\sigma^2/\alpha-\kappa\sigma<0$ and $P\to\infty$, so the unique root above $\sigma/\alpha$ is $\delta^\circ$ and it is the minimiser; at a root of $P$, $g=(2E\delta+\kappa)/\alpha$.

## 7. Propositions

**Proposition 1 (margin tiers).** *Hypotheses.* An integer $k\ge0$; $0=n_0<n_1<\dots<n_k$; $L_0>L_1>\dots>L_k>0$; $\rho_j=1/(2L_j)$; $d_0=0$, $d_j=d_{j-1}+n_j(\rho_j-\rho_{j-1})$; for $N>0$ in $[n_j,n_{j+1})$ (with $n_{k+1}=\infty$), $\mathrm{mm}(N)=\rho_jN-d_j$ and $b(N)=\tfrac23\,\mathrm{mm}(N)/N$. Let $K^*(s)=\inf_{\delta>s}C(\delta)/(\delta-s)$ for a cost function $C\ge0$.

*Statement.* (The threshold of a position is evaluated on its current notional $N(1+g)$; since $b$ is non-decreasing, an account that starts at $b(N)$ is transferable at every $g>0$, and Theorem 1 does not depend on the transfer point, so only $b(N)$ enters.) (i) $\mathrm{mm}$ is continuous on $(0,\infty)$; $d_j\ge0$; $b$ is non-decreasing; $b(N)=1/(3L_0)$ for $0<N<n_1$ (for all $N$ if $k=0$); $b(N)\le1/(3L_k)$ for all $N$. (ii) $s\mapsto K^*(s)$ is non-decreasing on $[0,\infty)$. (iii) Let $P(N)$ be the proposition "$\exists\delta>b(N)$: $N(\delta-b(N))-C(\delta)>0$". Then $N\le K^*(1/(3L_0))\Rightarrow\neg P(N)$, and $N>K^*(1/(3L_k))\Rightarrow P(N)$.

*Proof sketch.* (i) $d_j=\sum_{i\le j}n_i(\rho_i-\rho_{i-1})\ge0$; on tier $j$, $\mathrm{mm}(N)/N=\rho_j-d_j/N$ is non-decreasing; at $n_j$ the two pieces agree by the definition of $d_j$. (ii) For $s\le s'$ and $\delta>s'$: $C/(\delta-s)\le C/(\delta-s')$, and the infimum on the left is over a larger set. (iii) $\neg P(N)\iff N\le K^*(b(N))$ (Theorem 3 for the single value $N$), then (i) and (ii).

**Proposition 2 (unpublished cap).** *Hypotheses.* Reals $K_v>0$, $O\ge0$, $K^*$, a threshold $0<\theta\le1$ and a Boolean $A$ ("on the venue's 'at cap' list") with $A\iff O\ge\theta K_v$. *Statement.* $\neg A\Rightarrow K_v>O/\theta\ge O$; $\neg A\wedge O>K^*\Rightarrow K_v>K^*$; $A\Rightarrow K_v\le O/\theta$. *Remarks.* The conclusion $\neg A\Rightarrow K_v>O$ needs only $O\ge K_v\Rightarrow A$. Versions up to 0.2.2 stated the case $\theta=1$ ($A\iff O\ge K_v$; $\neg A\Rightarrow K_v>O$; $A\Rightarrow K_v\le O$). The general form, the one-direction remark, the headroom bound $K_v-O>(1/\theta-1)O$ and the band form (for $0<\theta_{lo}\le\theta\le\theta_{hi}$: $\neg A\Rightarrow K_v>O/\theta_{hi}$, $A\Rightarrow K_v\le O/\theta_{lo}$) are formalised (Section 9). The value of $\theta$ is empirical (between 0.8929 and 0.9175 on the one testnet market where it was measured, Section 8.3 of the paper).

**Cost of a weighted-median oracle (Section 5.2 of the paper), finite form.** *Hypotheses.* A finite index set $I$, weights $\omega_i>0$, costs $c_i\ge0$, $W=\sum_i\omega_i$. $C_{\text{maj}}=\min\{\sum_{i\in S}c_i: S\subseteq I,\ \sum_{i\in S}\omega_i\ge W/2\}$, $C_{\text{all}}=\sum_ic_i$. *Statement.* $C_{\text{maj}}\le C_{\text{all}}$. If $c_i\le\bar c_i$ for all $i$ and $J\subseteq I$, then $C_{\text{maj}}\le\min\{\sum_{i\in S}\bar c_i:S\subseteq J,\ \sum_{i\in S}\omega_i\ge W/2\}$ (the minimum over a subfamily with larger costs: this is the upper bound used in Section 8 of the paper, with $J$ the venues whose cost is fully visible and $\bar c_i=c_i$ on $J$). If $\underline c_i\le c_i$ for all $i$ then $\min_S\sum_{i\in S}\underline c_i\le C_{\text{maj}}$ (the lower bound).

**Constant-product pool (used in Section 7 of the paper).** For $x_0,y_0>0$, $r\ge1$: the reserves $(x_0/\sqrt r,\ y_0\sqrt r)$ have the same product and price ratio $r\,y_0/x_0$; the quote paid is $y_0(\sqrt r-1)$, the tokens received $x_0(1-1/\sqrt r)$, worth $y_0(1-1/\sqrt r)$ at the old price; the difference is $y_0(\sqrt r+1/\sqrt r-2)\ge0$.

## 8. What changed in the paper's proofs while writing these statements

- **Theorem 2, part 1.** The paper stated the exit-route formula "for $\delta\ge s$". The formula $N(\delta-s)-C(\delta)$ holds at every $\delta$ at which the transfer has happened, including $(s-b)/(1+b)<\delta<s$, where it is negative; if the transfer has not happened the profit is $-C(\delta)$. The statement and proof now say this. Theorem 3 needs exactly the consequence "profit $\le -C(\delta)\le 0$ wherever $\varphi\le0$".
- **Theorem 3.** The hypotheses $s>0$ and $C\ge0$ are now stated, "profitable" is stated as strict, and the proof covers the case where the infimum is not attained ($N=K^*$ has no strictly profitable push).
- **Theorem 4.** Hypotheses $s>0$ and $0<V<\infty$ are now stated. The proof in the paper is correct but compresses the case $V\ge4s^2E$: it asserts that every $N>4sE$ in the binding regime is profitable. (It is true: in that regime $N>Es+\sqrt{E^2s^2+2EV}$, and with $v=V/(s^2E)\ge4$ one has $(1+\sqrt{1+2v})(\sqrt v-1)\ge v$, but the paper does not write this out.) Section 5 above gives a derivation through the roots $\delta_\pm$ that leaves no such step implicit. The paper's proof text is unchanged apart from the hypotheses, and points here.
- **Assumption A4.** The paper said fees and funding "only add to the manipulator's cost". That is false for funding, which the winning leg can receive; in the March 2025 event it did. A4 is now stated as a simplification, and Theorem 5 treats funding of either sign.
- **Assumption A7** (the venue pays the gain) was implicit; it is now explicit and Theorem 5 relaxes it.
- **Remark 1** (order-book absorption). Conservation holds for any fills. The sentence "its loss falls" was false in general (counterexample in Section 2 above, found by the Lean formalisation); the paper now states it only for fills at or below the final price.
- **Second pass (review).** The mirror case was wrongly called identical; it is now excluded from every statement that uses $w$. Theorem 1 with a finite bucket is stated for the running maximum of the push. Theorem 2 part 2 now covers $\varphi_W\le0$. Theorem 3 says "on either route, with no budget limit" and its proof no longer claims $N\varphi_r-C$ as an upper bound where $\varphi_r<0$ without a transfer. Theorem 4 part 1 is "at most, with equality for $\delta\ge s$". Theorem 5 part 2 states when the converse holds and covers $\sigma\le0$. Corollary 2 is restricted to costs with $C(\delta)/\delta\to0$. Corollary 4 is stated for the exit route and for spot cost only. The optimisation problem of Section 3 no longer caps the withdraw route at $V$.

## 9. Machine-checked

The statements of this file have been formalised in Lean 4 in a separate repository named `perp-lean` (files `Backstop.lean`, `BackstopFees.lean`, `NotionalBook.lean`; commit `e0b204f`, 393 theorems audited for the axioms they use), over an arbitrary linearly ordered field. A square root is replaced by a non-negative witness with the stated square; an infimum by a greatest-lower-bound statement; no limit is used.

**Formalised as stated.**

- Theorem 1: statements 1 to 4 (with the exception below), and the three statements of the absorption remark in Section 2.
- Theorem 2: all parts.
- Theorem 3: the general equivalence; the quadratic cost, both infima and their attainment; that dividing a leg between the routes does no better than the better route.
- Corollary 1 for $L_{\max}>1$ and separately at $L_{\max}=1$; Corollary 2 for the quadratic cost; Corollaries 3 and 4; Corollary 5 for integer exponents.
- Theorem 4: the profit bound, the piecewise cap, $K^*(V)\ge4sE$.
- Theorem 5: parts 1 to 4; Corollary 6.
- Proposition 1; Proposition 2 in the form with a threshold (`cap_bounds_threshold`), with the remark that an unlisted market's cap is above its open interest whenever a market that has reached its cap is listed (`cap_above_of_unlisted`, `listed_of_at_cap`), the headroom of an unlisted market (`unlisted_headroom`), the bounds when the threshold is known only to lie in a band (`cap_bounds_threshold_band`, `listed_cap_le_mul`) and the one-side reading of a two-sided cap (`cap_bounds_one_side`), all in `BackstopFees.lean`; the finite weighted-median bounds; the constant-product formula.

**Not formalised.**

- Theorem 1: "equality if and only if $b(1+s)=0$" in statement 3 is proved in one direction only (strict for $b>0$). The loss after auto-deleveraging has closed the position is not modelled.
- Theorem 3: uniqueness of the minimiser.
- Corollary 2: the generalisation to every cost with $C(\delta)/\delta\to0$.
- Corollary 5: real exponents.
- Theorem 4: that the supremum of the profit equals $(V-Es^2)^+$; the equality case of $K^*(V)\ge4sE$; continuity and monotonicity of $K^*(V)$ in $V$.
- Theorem 5: the case $\alpha>0$, $\sigma\le0$ for a general cost (proved for the quadratic cost only); uniqueness of the minimiser in part 3.
- Section 5.2 of the paper: the integral formula for $C_i(\delta)$ and the first-order claims.

The formalisation does not check the modelling assumptions A1 to A7 or any number computed from data.
