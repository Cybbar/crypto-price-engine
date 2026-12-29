# Hourly retests of daily BTCUSDT breakouts · design fixed before scoring

Reuse the [daily breakout schedule](daily-breakout-protocol.md) and reconciled
history through December 27, 2026. Keep all 125 seven-day windows, including
40 rejected by daily and four-hour EMA20/50 confirmation. No replacement
entries, changes to forward logs or paper orders. These dates have been studied
before. The 85 eligible windows already fall short of the 100-trade minimum.

## Decisions

- Baseline enters at 01:00 UTC after a confirmed daily close outside the
  preceding 20-day channel and exits 168 hours later.
- Freeze the broken channel boundary. From 00:00 through 23:00 UTC on the
  first day after the signal, look for the first completed hourly candle
  touching the level and closing strictly back on the breakout side. A long
  requires low ≤ upper and close > upper. A short requires high ≥ lower and
  close < lower. A prior failure to hold the level does not cancel the search.
  Enter at the open one hour after the qualifying candle closes. Otherwise skip.
- Entry-only comparison holds until the original expiry. The full rule exits
  at the first open one hour after a candle at or after entry closes strictly
  across the frozen level against the position, or at expiry if earlier.
  Keep the level fixed and ignore price changes during the execution delay.
- Use the same funding and adverse fills as the baseline. Include funding
  after the actual entry through the exit open. Give every original opportunity
  equal weight and record skipped windows as zero. No leverage or compounding.

## Comparison

Report both periods (2020–23 and 2024–26), both sides, worst trades, and
means with each policy's best three trades removed. Decompose the change
into the impact of skips, delayed entry and early exit. Primary comparison
is full rule minus baseline per opportunity. Entry-only is diagnostic.
Use the original paired month bootstrap for full rule net and improvement
(10,000 draws, seed 20261228, 1.25th and 98.75th percentiles, empty months
included). Keep the original support, stability and outlier criteria. No
optimization of the retest window, filters or exit after scoring.
