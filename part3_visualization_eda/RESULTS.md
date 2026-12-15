# Part 3 results and interpretations

## Profile and distributions

The panel has **4,368 rows × 31 columns** (8 coins × 546 UTC dates); the modelling set contains **3,237 coin-days** with trusted sentiment, today's return and tomorrow's return. Columns with missing values are: sent_roll7 63.16%, vol_30 37.52%, vol_regime 37.52%, sent_change 36.45%, sent_lag2 22.64%, sent_lag1 22.55%, trusted_sentiment 22.44%, early_avg 18.04%, vol_7 11.33%, late_avg 8.77%, ret_next3 3.53%, ret_lag1 3.23%, ret_next 3.09%, ret 3.09%, avg_score 2.82%, n_posts 2.82%, n_posts_all 2.82%, avg_score_all 2.82%, pos_share 2.82%, neg_share 2.82%, volume_usd 2.34%, price_index_100 1.56%, open 1.56%, low 1.56%, close 1.56%, high 1.56%. Return skew is **-0.254** and trusted sentiment skew is **-0.010**. The 1.5×IQR rule flags **112** returns; they are kept because large simulated stress moves are part of the distribution and deleting them would alter the question.

## Chart 1 — Rebased prices

The rebased lines put coins with very different dollar prices on the same starting point. At the final date, the index values range from 47.6 to 214.8; the dispersion shows that the synthetic paths diverge over the snapshot. A line chart fits repeated daily measurements and makes timing and relative movement visible.

## Chart 2 — Post volume

After deduplication, 32,426 posts remain; 3,748 meet the bot-like rule and 28,678 do not. The busiest UTC hour is 14:00, while the daily series shows bursts rather than a constant flow. A two-panel time-series chart suits both a calendar trend and an hour-of-day cycle, with the account rule separated by colour.

## Chart 3 — Returns and sentiment distributions

Daily returns are centered near zero but have a left tail (skew -0.254); sentiment skew is -0.010. The IQR rule flags 112 price returns, retained as plausible synthetic extremes rather than erased. A violin plot compares coin-specific return shapes, while a histogram shows the concentration and asymmetry in sentiment.

## Chart 4 — Sentiment today and tomorrow's return

The pooled correlation is 0.0485; average next-day log returns by low-to-high sentiment quintile are Q0 -0.0008, Q1 -0.0039, Q2 -0.0010, Q3 0.0044, Q4 0.0022. The scatter shows how much points overlap around the fitted line; quintile means make the monotonic pattern (or its absence) easier to inspect. Scatter and grouped bars match a continuous relationship and a simple ordered summary.

## Chart 5 — Lag-correlation profile

The largest signed correlation occurs at **k=-1** (r=0.2778); the same-day link at k=0 is 0.2416, while the one-day lead at k=+1 is 0.0485. A peak at k=-1 means sentiment on day t is most strongly associated with the prior day's return, consistent with mood reacting to price; the next-day link is much weaker and does not support a useful lead claim. A lag-profile line chart makes timing shifts directly comparable and shows sign changes across the ±7-day window.

## Chart 6 — Coin-by-lag heatmap

Coin-specific correlations vary across both coins and offsets; the cells should be read as noisy descriptions because each coin contributes far fewer trusted days than the pooled total. The pool is not eight independent replications: coin returns and same-day posts share dates and broad market shocks. A diverging heatmap is suited to comparing signs and relative strength across a two-dimensional coin × lag grid.

## Time of day

| period | n_same_day | corr_same_day | n_next_day | corr_next_day |
| --- | --- | --- | --- | --- |
| early (00-11 UTC) | 3419 | 0.0339 | 3419 | 0.0162 |
| late (12-23 UTC) | 3806 | 0.2610 | 3806 | 0.0487 |

Late-day sentiment has a stronger same-day link (r=0.261) than next-day link (r=0.049); early-day links are near zero (same day 0.034, next day 0.016). This pattern fits mood reacting to prices within the day more than leading them. Half-day sample sizes differ, and timing relative to the UTC close still prevents a causal claim.

## Uncertainty

The date-cluster bootstrap 95% interval for the pooled lead correlation is **[0.0096, 0.0875]** from 2,000 resamples of whole dates. It describes how the estimate moves when sampled dates change under this procedure; it does not cover model misspecification or prove causation. Within-coin sentiment permutation gives a two-sided p-value of **0.0090** from 2,000 shuffles. The per-coin intervals overlap broadly and should not be used to rank coins: their samples are small, dates are shared, and multiple comparisons inflate apparent extremes.

## Chart 7 — Per-coin uncertainty intervals

The pooled lead estimate is 0.048; only 1 of eight per-coin 95% intervals stay above zero, and the intervals overlap substantially. These intervals show how imprecise the coin-level estimates are and should not be used to rank coins, since dates and shocks are shared and each sample is smaller. An interval plot is the clearest way to compare each point estimate with its uncertainty and the zero reference.

## Sensitivity

| variant | minimum_posts | n_model | lead_corr | same_day_corr |
| --- | --- | --- | --- | --- |
| Extended lexicon; humans; ≥3 | 3 | 3237 | 0.0485 | 0.2416 |
| Starter lexicon; humans; ≥3 | 3 | 3237 | 0.0495 | 0.2221 |
| Extended lexicon; bots kept; ≥3 | 3 | 3303 | 0.0366 | 0.1922 |
| Extended lexicon; humans; ≥2 | 2 | 3742 | 0.0353 | 0.2226 |
| Extended lexicon; humans; ≥5 | 5 | 2153 | 0.0760 | 0.2871 |

Changing the lexicon moves the next-day correlation from 0.0495 (starter) to 0.0485 (extended); keeping bots changes it to 0.0366. Moving the human-post threshold from 2 to 5 changes it from 0.0353 to 0.0760. The thresholds and lexicon can matter as much as the measured association, which is why results should be shown across defensible alternatives.

A paired line chart keeps the same-day and next-day correlations directly comparable across the five defensible scoring and filtering variants.

## Volatility regimes and rolling correlation

calm: r=0.070, n=658, 95% CI [-0.006, 0.148], normal: r=0.035, n=710, 95% CI [-0.035, 0.110], turbulent: r=0.011, n=730, 95% CI [-0.060, 0.083]. The regime intervals overlap if the data do not separate them; any differences are conditional on this tercile assignment and these dates. The rolling plot ranges from -0.036 to 0.155, showing that short-window estimates vary more than the full-sample result. Regime-specific intervals quantify sampling noise; a rolling line shows how unstable estimates can be through time.

A regime estimate plot with uncertainty bars shows group differences and their noise, while the rolling line shows time variation over consecutive 90-day windows.

## Business memo

To: Head of Research

Across this frozen synthetic sample, daily human English sentiment and next-day log returns have a pooled correlation of **0.048** (date-cluster 95% interval **[0.010, 0.088]**); the same-day correlation is **0.242** and the one-day lead is **0.048**. The profile's largest signed value is at k=-1, so the data do not show a stable, clearly stronger one-day mood lead. At the pooled level, the desk could reasonably conclude that sentiment and prices co-vary modestly in this generated dataset and that timing-sensitive checks are useful. It could not conclude that mood causes returns, that the association will persist, or that any coin has a reliable edge: each coin has only a few hundred trusted days, the eight coins share dates and shocks, many cleaning and lag choices were examined, and all observations are synthetic. The largest data-quality caveat is that the social sample includes spam-like promotional bursts and a language tag that cannot verify the text itself; the simple dictionary also misses context. Next, validate the scoring and thresholds on a separately labelled, time-stamped sample, preregister one lead hypothesis, and test it out of sample before anyone treats sentiment as a signal.

Look-ahead was avoided by aligning sentiment on day t only with the return from close t to close t+1, requiring consecutive calendar observations for every return, and using lagged sentiment/returns only through `groupby().shift`. The next-day return is an outcome, never an input; date-cluster resampling keeps coins from the same day together.
