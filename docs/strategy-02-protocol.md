# BTCUSDT mean reversion · experiment 02 protocol

Fixed on 28 December 2026 before scoring. The hypothesis is that extreme hourly moves in weak trends sometimes reverse far enough to cover execution costs. No optimization or change to automatic entries is part of this experiment.

## Samples

- Previously examined windows from experiment 01 (development, 2022, 2023 and November–December 2026) are descriptive comparisons only. The old forward period is no longer independent.
- Use two separate retrospective checks, February–December 2020 and January–November 2021 UTC. Start indicators in January 2020. Exclude December 2021 because experiment 01 used it for warm-up. Missing input coverage cannot count as a pass.
- Use a fresh 1,000 USDT balance per window and rule. The first signal must occur within the window. Preserve the paper risk limits, one position, and current fee, slippage and funding conventions. No new forward sample has elapsed since experiment 01.

## Fixed comparisons

1. Benchmark the unchanged experiment 01 pullback candidate with its four-hour filter, cooldown, and 72-hour trailing exit.
2. Raw reversal uses a 20-close mean with bands two population standard deviations away. Buy a close below the lower band with 14-hour Wilder RSI at most 35. Sell short above the upper band with RSI at least 65. All reversal variants enter at the next hourly open with a 2 ATR stop, 1.5 ATR target and a 12-hour time limit. Use signal-bar ATR.
3. Range adds hourly ADX(14) below 20.
4. Funding adds a veto for unusually adverse funding. For longs exclude a positive rate above its prior 30-event mean plus one population standard deviation. For shorts exclude a negative rate below the corresponding lower bound. Use only the most recent settled rate strictly before signal close and the 30 events preceding it. Missing history blocks the entry.
5. The candidate adds a cost filter. Both the distance back to the mean and the planned target distance must cover at least twice the configured round-trip fee and slippage estimate, measured from the signal close. At the current rates this requires a move of at least 0.60%. The estimate excludes future funding and gaps. Only the candidate may advance.

## Decision

In each retrospective period require at least 30 naturally completed trades, positive net return both including and excluding any position closed by the cutoff, higher total return than the pullback benchmark, and no worse hourly drawdown. Require both periods to pass for further investigation. An independent later forward test would still be needed. Report all variants, trade counts, fees, signed funding and drawdowns. Do not substitute better-looking variants or tune on validation results.
