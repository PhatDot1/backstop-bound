# Data

This repository does not redistribute raw exchange data. It ships the scripts that collect it, a hash manifest of each snapshot the paper has used, and the per-market tables computed from that snapshot by the code in this repository.

## What was collected

Two snapshots, both fetched by `scripts/pull_snapshot.py` from public, unauthenticated endpoints (no API key, no account, no orders):

- `20261214T221248Z`, fetched between 2026-12-14 22:12:48 UTC and 22:28:44 UTC: 1,837 gzip-compressed JSON files, 10,251,750 bytes. This is the snapshot behind the current paper, README and web page. The table below describes it.
- `20261214T163430Z`, fetched between 2026-12-14 16:34:30 UTC and 16:59:35 UTC: 1,795 files, 10,231,003 bytes. It was used by version 0.1 of the paper and lacks the builder-exchange, Hyperliquid spot and market-value files. Its manifest is kept for the record. Its tables were removed in version 0.2.2, because they held the venue's two-sided open-interest figure in a column that now means one side; they remain in the repository's history (commit `2decbcb` and earlier, under `data/processed/20261214T163430Z/`).

| Source | Endpoint | Files |
|---|---|---|
| Hyperliquid, validator-operated markets | `POST https://api.hyperliquid.xyz/info`, types `meta`, `metaAndAssetCtxs`, `perpsAtOpenInterestCap`, and `l2Book` per market (full precision and 3 significant figures) | 361 |
| Hyperliquid, builder-deployed exchanges | same endpoint, types `perpDexs`, and per exchange `metaAndAssetCtxs`, `perpDexLimits`, `perpsAtOpenInterestCap` | 31 |
| Hyperliquid spot | same endpoint, `spotMeta`, and `l2Book` of the HYPE and PURR spot markets at five aggregation levels | 11 |
| Lighter | `GET https://mainnet.zklighter.elliot.ai/api/v1/orderBookDetails` (market-level parameters and open interest; no order books) | 1 |
| Binance | `GET https://api.binance.com/api/v3/depth` | 179 |
| OKX | `GET https://www.okx.com/api/v5/market/books-full`, fallback `/books` | 179 |
| Bybit | `GET https://api.bybit.com/v5/market/orderbook` (spot) | 179 |
| Kraken | `GET https://api.kraken.com/0/public/Depth` | 179 |
| KuCoin | `GET https://api.kucoin.com/api/v1/market/orderbook/level2_100` | 179 |
| Gate | `GET https://api.gateio.ws/api/v4/spot/order_book` | 179 |
| MEXC | `GET https://api.mexc.com/api/v3/depth` | 179 |
| Bitfinex | `GET https://api-pub.bitfinex.com/v2/book/.../P2` (prices aggregated to three significant figures) | 179 |

One file per market and venue; where a venue does not list the asset the file records the failed attempts and holds no book. The remaining file is the snapshot's own `manifest.json` (market list and run log).

Separately, `scripts/pull_jelly_history.py` reads two responses from the same Hyperliquid endpoint (`candleSnapshot` at one minute and `fundingHistory` for the delisted JELLY market on 26 March 2025) into `data/raw/jelly_event/`, also git-ignored. It publishes only what `data/processed/jelly_event.json` holds: token volumes of four intervals, a handful of prices, the closing price every five minutes over the event (30 points), and the 24 hourly funding rates of that day.

## The public archive used in Section 7.2

Section 7.2 of the paper uses a public archive and not data collected by this repository:

> Hydromancer. *Reservoir: Hyperliquid historical market data.* <https://docs.hydromancer.xyz/reservoir>

in the frozen copy published as the Hugging Face dataset `Hydromancer/hyperliquid-reservoir` (<https://huggingface.co/datasets/Hydromancer/hyperliquid-reservoir>), read anonymously on 15 and 16 December 2026. Its dataset card gives the licence as **CC BY 4.0** and asks for credit to Hydromancer with a link to <https://hydromancer.xyz>. The archive is Hydromancer's work; the tables derived from it here are this repository's and carry the same credit.

Parts read, with the coverage stated on the card: the liquidation fills (28 July 2025 to 17 November 2026) and the auto-deleveraging fills (26 August 2025 to 13 November 2026), downloaded whole (about 2.3 GB); one-minute candles and the 13 position snapshots, downloaded; the perpetual fills (18 November 2025 to 17 November 2026, about 120 GB for the validator-operated venue) and the one-minute order books of the top 20 levels (from 15 December 2025), queried in place with filters and never downloaded whole.

None of it is redistributed. `data/processed/reservoir/` holds only aggregates computed by `scripts/reservoir/`: `results.json` and `classes.json` (every figure quoted), `by_market.csv` and `by_month.csv` (counts and notional per market and per month), `episodes.csv` (one row per closed episode of a backstop taker: market, time, size, result, depth figures), `candidates.csv` and `candidates_c45.csv` (the events that passed the first three screening criteria: market, time, size, flags). The archive identifies accounts by address. No address is stored in this repository other than the venue's publicly listed vault addresses (`vault_addresses.json`, from the venue's public `vaultDetails` response); the accounts of liquidated traders, of auto-deleveraged traders and of the builder-deployed venues' liquidators are used only inside the git-ignored work directory and are not named anywhere.

## What is published instead

- `scripts/pull_snapshot.py` and `scripts/pull_jelly_history.py`: the collectors. It writes to `data/raw/<snapshot-id>/`, which is git-ignored.
- `data/manifests/<snapshot>.sha256.csv`: path, size and SHA-256 of every file of each snapshot, written by `scripts/snapshot_manifest.py`. Anyone holding a copy of the original files can check it with `scripts/snapshot_manifest.py --verify`.
- `data/processed/<snapshot>/` and `data/processed/latest.json` (the newest): the per-market tables computed by `scripts/compute_table.py`. They hold no order-book levels. Per market they hold the model inputs and outputs: maximum leverage and margin tiers, oracle price, mark price, 24-hour volume and open interest in USD from Hyperliquid's market-level endpoints (open interest both as returned, which counts both sides, and halved; see "The unit of the open-interest field" below); the computed caps and ratios; the names of the venues used; one aggregate of the perpetual's own book (ask notional within the backstop threshold); for builder-deployed markets, maximum leverage, open interest (one side, and both sides as reported) and the published open-interest cap; and, for Lighter, the published margin fractions, open interest and strategy index. Every number in the paper, the README and `site/index.html` is generated from these files by `scripts/build_outputs.py`.
- `data/processed/jelly_calibration.json`: arithmetic on publicly reported figures, each with its source key (Section 13 of the paper). No source text is stored in the repository; the paper quotes short phrases with attribution.

## The unit of the open-interest field

Hyperliquid's `openInterest` field (in `metaAndAssetCtxs`, per market, in contracts) counts both sides of every contract: long positions plus short positions. One side, which is what a single actor could hold and what the model's cap limits, is half of it. The stored tables carry both: `oi_usd` is one side at the mark price and `oi_reported_usd` (`oi_reported_both_sides_usd` in the CSV) is the field at the mark price. Version 0.2.0 of the tables stored the field under `oi_usd`.

The documentation read for this repository does not state the unit. The evidence is that across isolated trades the field changes by up to twice the traded size, which a one-sided field cannot do (a trade of size q moves one side by at most q):

- `scripts/check_oi_unit.py` polls the field for two minutes a run on public endpoints (`metaAndAssetCtxs`, `recentTrades`, `perpDexs`), and tabulates each isolated change against the size traded around it. It stores counts only, in `data/processed/oi_unit_check.json`; the stored runs (5 runs, 600 seconds of polling) found 182 isolated changes, of which 85 were exactly twice the traded size (50 on validator-operated markets, 35 on a builder-deployed exchange), 39 between once and twice, and none above twice; Section 8 of the paper quotes the same file. `tests/test_oi_unit.py` checks its arithmetic on synthetic data.

Six of the ten builder-deployed exchanges listed at the snapshot (`flx`, `hyna`, `km`, `cash`, `vntl`, `abcd`) show zero open interest because every one of their markets carries the `isDelisted` flag, at the snapshot and again on 15 December 2026; delisted markets are left out of the tables, so these exchanges contribute no rows.

The published caps of builder-deployed exchanges (`perpDexLimits`) limit the two-sided figure. This was measured on the venue's testnet on 15 December 2026: two test accounts traded with each other in one market (`tenx:SMH`, cap 1,000 dollars) until an order was refused; orders were accepted up to 0.990 of the cap in the reported two-sided figure and refused from 1.001, and the market was on the "at cap" list from about 0.9 of the cap (not at 0.8929, listed at 0.9175). The reduced log is `data/processed/cap_unit_testnet.json` (one record per order: time, size, price, the reported field, mark and oracle prices, whether the market was listed, the two accounts' signed position sizes, the result and any refusal text; no account addresses, order ids or balances), and `scripts/check_cap_unit.py` recomputes the result from it. Limits: testnet, one market, one cap value, one day; the main network is assumed to run the same exchange software. `builder_markets.csv` therefore carries one column for the use of each cap, `oi_over_cap`, the reported two-sided notional over the cap (versions 0.2.1 and 0.2.2 carried two readings), and `at_oi_cap` means "on the list", not "full". Lighter's `open_interest` counts one side and is used as reported: `scripts/check_oi_unit.py --lighter` compares its changes with the change of one side implied by the positions before each trade in Lighter's public `recentTrades` (stored counts in `data/processed/oi_unit_check_lighter.json`).

## How to collect a snapshot again

```
uv run python scripts/pull_snapshot.py --new     # re-run without --new until "complete: True"
uv run python scripts/snapshot_manifest.py       # manifest of the new snapshot
uv run python scripts/compute_table.py           # per-market tables
uv run python scripts/build_outputs.py           # paper, README block, web page
```

Order books change continuously, so a new snapshot gives different numbers from the published ones. Read the terms below before collecting, and again before publishing anything collected.

## What the terms say

Read on 14 and 15 December 2026 (UTC). None of the terms that could be read clearly permits redistribution of the data, and several forbid it, so none of the raw responses is published. This is a record of what was read, not legal advice. Where a page could not be loaded this is stated and nothing is inferred from it.

**Hyperliquid.** Terms of Use, "Last updated on June 15, 2026", <https://app.hyperliquid.xyz/terms> (the page is rendered in the browser; the text was read from the script the page loads). The terms govern the website interface. They contain no clause on the API, no licence to data and no clause on storing or redistributing market data. The nearest provisions: "4.2 Any content, information, or data made available through the Interface may be incomplete, outdated, or subject to other inaccuracies." and, among prohibited activities, "3.1.8 Automated or High-Frequency Abuses. Activity that employs bots, scripts, or other automated methods to interact with the Interface in ways that exceed reasonable usage, bypass rate limits, cause denial-of-service conditions, or disrupt the normal functioning of Hyperliquid or related systems." Silent on redistribution: not published.

**Lighter.** Terms of Service (Elliot Technologies, Inc.), "Last updated December 29, 2025", <https://lighter.xyz/terms>. Section 5 covers the API but not the data it returns: "You will not use the API in any way that causes, or may cause, damage to the Services or impairment of the availability or accessibility of the Services". There is no licence to data and no clause on storing or redistributing market data. Silent on redistribution: not published.

**OKX.** OKX API Agreement, "Last Updated: 28 July 2026", <https://www.okx.com/help/okx-api-agreement>. Section 9.4: "You may not: (a) resell, redistribute, publish, display, or otherwise make Market Data available to any third party, whether for commercial gain or otherwise, without OKX's prior written consent". On public endpoints: "The restrictions in this Section 9.4 apply equally to Market Data accessed through public endpoints as to Market Data accessed through authenticated endpoints. The fact that Market Data is publicly accessible does not grant any right to redistribute, resell, or commercially exploit that data." The same section limits use to "your own personal, non-commercial trading and account management purposes" and restricts automated extraction beyond "what is reasonably necessary for your personal trading use". Redistribution forbidden: not published.

**Bybit.** "API Terms & Conditions. Schedule - Trading Application Programming Interface Agreement" (PDF, no date in the document), <https://www.bybit.com/common-static/compliance/legal/BYBIT/df1923006718fbba8ba70d7d762b9866.pdf>. "Service Data" is "any data, or information within the dataset and content that is given by using the API". Section 5.1: "These terms do not grant you any rights over: ... b. any intellectual property found in content accessible through the APIs." Section 6.7: "You or your API Client shall not, under any circumstances, through your API Client or otherwise, repackage or resell the services, or any part thereof, API or Service Data." Section 6.9: "You or your API Client shall not commercially exploit the APIs." The help-centre article of the same title (<https://www.bybit.com/en/help-center/article/API-Terms>) did not return its body text. No permission to redistribute: not published.

**Kraken.** Terms of Service, "Last updated: December 2, 2026", <https://www.kraken.com/legal/global-terms>. Section 9: "You will not: ... use (except as expressly permitted in these Terms), license, sublicense, sell, resell, transfer, assign, distribute or otherwise commercially exploit or make available to any third party Our Content in any way, ... use any web scraping, web harvesting, or data extraction methods to extract any data from Our Content". "Our Content" is defined as "collectively (1) our services and Platforms, (2) all content, materials, software, and trademarks found on them, (3) the selection and arrangement of them, and (4) all intellectual property rights in them." No separate API terms page was found (<https://www.kraken.com/legal/api> returns HTTP 404). Redistribution forbidden: not published.

**KuCoin.** Terms of Use, "Last updated: 10/29/2026 11:30:00", <https://www.kucoin.com/legal/terms-of-use>. Article 91: "The Users are not allowed to resell or make commercial use of the Platform or any content thereof; the Users may not: collect and use product catalogues, descriptions and prices, make any derivatives of the Platform or content thereof; download or copy account information or use any data collection robots or similar data collection and extraction tools for other commercial interests. Without the written permission of the Platform, it is strictly prohibited to systematically obtain the content of the Platform to directly or indirectly create or edit collections, compilations, databases, or personal name and address records (whether or not through robots, spiders, automatic instruments, or manual operations)." No API-specific terms were found. Redistribution forbidden: not published.

**Gate.** User Agreement, "Last updated on 22 July 2026", <https://www.gate.com/legal/user-agreement>. A direct request was refused (HTTP 403); the page was read through a retrieval tool that returns excerpts, so the following are fragments, not whole clauses. Clause 16.2: "We grant you a limited, non-exclusive, non-sublicensable, and non-transferable license" ... "solely as necessary to allow you to access and use our Services and Sites for non-commercial or personal use." Clause 2.2: "You are prohibited from using any of our Services for resale purposes or for any other third parties". No API-specific agreement could be loaded. No permission to redistribute: not published.

**MEXC.** User Agreement, "Last Updated: 22 August, 2023", <https://www.mexc.com/support/articles/360031501631>. A direct request was refused (HTTP 403); the page was read through a retrieval tool, and the clause below is reassembled from the consecutive fragments it returned. Clause 17(e): "Without prior written consent from MEXC, you may not modify, replicate, duplicate, copy, download, store, further transmit, disseminate, transfer, disassemble, broadcast, publish, remove or alter any copyright statement or label, or license, sub-license, sell, mirror, design, rent, lease, private label, grant security interests in the properties or any part of the properties, or create their derivative works or otherwise take advantage of any part of the properties." Clause 17(d) prohibits, without written consent, "Data feeding or streaming services that make use of any market data of MEXC." Redistribution forbidden: not published.

**Binance.** The Terms of Use at <https://www.binance.com/en/terms> could not be loaded (the response carried navigation only), so what they say about data from `api.binance.com` is not known. What could be read is the separate "Binance Vision Dataset Terms", "Version: 1.0. Last Updated: August 26, 2026", <https://data.binance.vision/Binance_Vision-Terms_of_Use.pdf>, which cover the historical datasets "made available through data.binance.vision and associated endpoints", not the REST depth endpoint this snapshot used. For those datasets: "3.1. Datasets are provided to you under the Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International Public License" and "4.3. You shall not license, sub-license, sell, rent, lease, host, or commercially exploit the Datasets or any derivative real-time or historical data feeds." Terms for the endpoint used not read: not published.

**Bitfinex.** The pages "Bitfinex API Terms of Service" (<https://www.bitfinex.com/legal/general/api-terms/>) and "Market Data Terms" (<https://www.bitfinex.com/legal/general/market-data/>) exist but returned no body text to the tools used. Not read: not published.

