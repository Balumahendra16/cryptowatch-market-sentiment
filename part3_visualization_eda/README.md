# Part 3 — Visualisation, EDA and business thinking

## Run

From this folder, install the dependencies and run `python analysis.py`, or open `analysis.ipynb` and run it top to bottom from this folder. The analysis rebuilds the panel from this Part's own `data/` copy. It makes no external calls.

```text
python -m pip install -r requirements.txt
python analysis.py
```

The nine saved Matplotlib/Seaborn PNG charts are in [charts/](charts/). The complete chart-by-chart interpretations, profile, sensitivity table, uncertainty discussion, limitations and the 150–250 word memo are in [RESULTS.md](RESULTS.md). The script also writes the lag, time-of-day, sensitivity, interval, regime and rolling-correlation tables as CSVs beside this README.

## Main results

The complete coin-day panel has **4,368 rows × 31 columns**. It has **3,237** modelling rows where a coin-day has trusted sentiment, a return today and a return tomorrow. Separate timing-pair samples contain 3,283 trusted same-day pairs and 3,286 trusted next-day pairs because gaps can invalidate one return without invalidating the other. The one-day lead estimate and bootstrap use the next-day pair sample.

The lag profile's largest signed correlation is **k = −1 (r = 0.2778)**, followed by the same-day link **k = 0 (r = 0.2416)**; the next-day lead **k = +1 is 0.0485**. This is more consistent with mood reacting to a prior price move than mood leading price. Late-day sentiment links more strongly to same-day returns (r = 0.2610) than next-day returns (r = 0.0487); early-day links are small (0.0339 and 0.0162).

The date-cluster bootstrap interval for the next-day estimate is **[0.0096, 0.0875]** across 2,000 whole-date resamples. Within-coin sentiment permutation gives p = **0.0090** over 2,000 shuffles. These results show a small association in this generated sample; the permutation ignores serial structure and the bootstrap interval does not correct for trying multiple lags, lexicons or thresholds. Only BTC's per-coin interval stays fully above zero; intervals are not a ranking because coins share dates and market shocks.

The 1.5×IQR rule flags **112** returns (bounds −0.08056 to 0.08122); they are kept as synthetic stress moves. Return skew is −0.254 and trusted sentiment skew is −0.010. Sensitivity is material: next-day r ranges from **0.0366** with bots kept to **0.0760** with a five-post threshold; the starter lexicon gives 0.0495. Calm, normal and turbulent regime correlations are 0.070, 0.035 and 0.011, with all three date-bootstrap intervals crossing zero. The rolling 90-day correlation ranges from −0.036 to 0.155.

## What the data can support

The snapshot is synthetic, the posts include promotional spam, the language tag is imperfect, and the dictionary scorer cannot resolve sarcasm or true intent. A small positive next-day correlation and a low permutation p-value are not evidence of causation or a trading edge. The strongest link occurs before the sentiment day; the contemporaneous link is much larger than the next-day link. The memo recommends external labelled validation, one preregistered lead hypothesis and an out-of-sample test before treating sentiment as a candidate signal. Look-ahead controls are documented in `RESULTS.md`.
