# BTCUSDT pullback experiment 01

Rules fixed on 28 December 2026 before inspecting outside-sample returns. No grid search or retuning. This is a research screen. Passing it would justify more testing only.

## Samples

Use UTC bar opens and a fresh 1,000 USDT account per period and variant. First signals can occur on the first test candle and first entries at the next open. Use earlier history only for indicator warm-up.

- Development uses the prior account replay window, 2025-06-06 21:00 through 2026-11-03 19:00 inclusive. Initialize indicators from January 2024.
- Check transfer to two earlier, unused calendar years, 2022 and 2023. Warm up from December 2021. Earlier history is a retrospective check.
- Forward holdout runs from 2026-11-05 00:00 through 2026-12-27 23:00. Initialize from the original January 2024 series and include the four missing November 4 hours before scoring. If public inputs cannot be validated, mark the corresponding period unavailable. Never substitute development data.

## Four fixed comparisons

1. Baseline uses the existing hourly pullback rule, a 2 ATR stop, 3 ATR target and 24-hour limit. It was chosen using the earlier development results.
2. Entry changes alone retain the baseline exits. Exclude high hourly volatility (24-hour realized volatility divided by its trailing 168-hour median at least 1.5). Require EMA20 above EMA50 for longs and below for shorts on the latest completed four-hour candle. Require 24 complete hours out of position after an exit.
3. Exit changes alone retain the original entries. Keep the initial 2 ATR stop, omit the target, trail by 2 current hourly ATRs from each completed close without loosening the stop, and exit after 72 bars. Changes take effect on the following bar.
4. The candidate combines both changes. It is the only variant evaluated for advancement.

Keep the existing account size, daily risk checks, fee, slippage, funding and intrabar ordering conventions. Separate cutoff exits from naturally completed trades. Compare net return, drawdown, trade count, fees, and signed funding for every variant.

## Decision criteria

Require at least 30 naturally completed candidate trades in each earlier year and 10 in the short forward period. In every outside period require positive net P&L including costs both with and without the final forced trade, better total return than the baseline, and no worse maximum drawdown. Insufficient observations or missing inputs cannot constitute a pass. Evaluate each period separately. Neither this rule nor any comparison enables paper or live entries.
