# Hourly failure exit on original entries · fixed comparison

Reuse the [daily and four-hour study](daily-breakout-protocol.md) through
December 27, 2026 UTC. Preserve the 125 original seven-day windows, the
85 EMA-confirmed entries at 01:00 UTC and the 40 skips. Use the same side,
entry price and frozen 20-day channel boundary in both arms. No hourly
entry test, intrabar stop, replacement trade or sizing changes.

Baseline exits at the open 168 hours after entry. The alternative uses the
[hourly failure exit](multitimeframe-protocol.md) alone. Starting with the
entry candle, find the first completed hourly close strictly below the broken
upper boundary for a long, or above the broken lower boundary for a short.
Exit one hour after that candle closes at the open, capped by the original
expiry. Ignore subsequent recovery during the execution delay.

Apply adverse slippage and fees to both fills and signed funding after entry
through the exit open. Use basis points of raw entry notional. Compare the
policies on all 125 opportunities, counting skips as zero. Also report per
trade results, wins, worst outcome, average of the five worst outcomes,
time held, both periods and sides. Count early exits that help or hurt,
including exits turning eventual gains into losses and the reverse. Remove
each policy's own best three trades to assess concentration.

Use the original paired month bootstrap and decision criteria for alternative
net and improvement per opportunity. Draw 10,000 samples with seed 20261228,
including empty months, and use the 1.25th and 98.75th percentiles. The
100-trade minimum already exceeds available entries. These are exploratory
results on previously studied history. Keep paper settings and prospective
records unchanged.
