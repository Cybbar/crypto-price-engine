# Four-hour recurrence review · December 28, 2026

This is a retrospective investigation of the [38 previously observed four-hour signals](order-flow-study.md). Their outcomes and calendar concentration are known. The checks below describe dependence on market conditions and model updates. They provide no independent confirmation of profitability.

## Fixed comparisons

1. Reproduce the original monthly fits, next-open timing, 30 bp threshold, four-hour exclusion period, signed funding and fill costs. Split the original signals into 2022 and the subsequent period. Record each feature's contribution to the model prediction as the clipped standardized value times its fitted slope. Include the intercept separately. Also check whether the separately fitted control without taker data crossed the same threshold in the same direction at that hour.
2. Group signals into the same episode when consecutive starts are less than 24 hours apart. Compare all starts with just the first start per episode, dropping each episode in turn, and removing the best three outcomes. These sensitivity checks are descriptive.
3. Keep each 2022 monthly fit unchanged, including its training means, scales and coefficients. Apply all twelve to January 2023 through December 27, 2026 without refitting. Report all versions and compare them with the original monthly updates on the same dates. Their outputs reuse the same future prices and cannot be pooled as independent observations.
4. Search for later hours resembling the original 2022 signals using all nine inputs. Standardize and clip using only the January 2022 fit. For each 2022 signal, find the nearest signal in a different 24-hour episode using Euclidean distance. Use the median of these nearest distances as the matching radius. Compare each later hour with the closest 2022 signal and keep the first match per episode. Use the reference signal's direction. Report all matches, including ones that do not pass the original forecast threshold.

No thresholds are optimized on the later returns. The similarity check uses a profile learned from known 2022 signals. It is sensitive to scale, clipping and correlations among features. Compare its results with the original minimum of 100 observations across 24 months, and retain the original decision unless new evidence justifies further independent testing.

## Findings

The 38 signals were all long and clustered in 11 episodes across eight months. The mean net result was +72.03 bp per signal and +76.44 bp using only the first signal per episode. Dropping any one episode left the mean between +55.48 and +109.53 bp. The date split shows why those averages deserve caution.

| Period | Signals | Episodes | Mean net bp | First per episode, mean net bp |
| --- | ---: | ---: | ---: | ---: |
| 2022 | 35 | 9 | +45.10 | +17.80 |
| 2023 onward | 3 | 2 | +386.17 | +340.29 |

Removing the three best 2022 outcomes reduced that year's mean to −14.07 bp. Across all 38 forecasts, trailing returns and volatility contributed an average of +30.17 bp combined. The three imbalance features contributed −0.84 bp combined. These contributions describe the fitted predictions. Refitting without imbalance also changes the other coefficients. The control cleared the same threshold in 16 cases.

Freezing the 2022 fits produced 3–21 later signals per fit across 2–11 active months. The similarity search found 44 later hours. Keeping the first per episode left 18 observations across 15 months, with eight positive outcomes and a mean of −37.82 bp. Neither check reached the minimum of 100 observations across 24 months. The original decision stands.

## Reproduction

With the [study inputs](order-flow-study.md) in place, choose an unused output directory.

```bash
python -m src.data.four_hour_review --output reports/four_hour_review_replay
```

Inspect `summary.csv` for sensitivity checks, `events.csv` and `profile.csv` for contributions, `frozen.csv` for each monthly fit and `matched_hours.csv` for all matches.
