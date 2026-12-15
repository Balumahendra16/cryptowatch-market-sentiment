# Part 2 — NumPy and Pandas wrangling

## Run

From this folder, install the listed dependencies and run `python analysis.py`, or run `analysis.ipynb` top to bottom with this folder as the working directory. The notebook and script are self-contained and read only this folder's raw `data/` files. They make no network calls.

```text
python -m pip install -r requirements.txt
python analysis.py
```

## Cleaning and validation

The source files are synthetic, produced by the program team's seeded generator (seed 42), and cover 2025-01-01 through 2026-06-30. Prices have inconsistent case/spacing and `-USD` suffixes, two date formats, duplicate coin-days, seven unit errors, upside-down highs/lows, 34 blank volumes, frozen closes, 68 total missing coin-days and a few zero-volume rows. Symbols are normalized; `format="mixed"` parses dates; the last file-order normalized `(symbol, date)` row wins; blanks in volume stay NaN; per-coin medians detect unit errors and all OHLC values are rescaled together; upside-down highs/lows are swapped; exact previous-close repeats and zero-volume records are dropped.

The vectorized price pass reproduces Part 1's asserted counts: **30** duplicate rows, **7** unit errors (all fixed), **8** high/low swaps, **11** stale rows and **4,300** valid prices. There are no symbol, date or OHLC parse failures; the 34 blank volumes are explicitly counted. The complete calendar is **8 × 546 = 4,368** rows, with missing price days ADA 11, BNB 9, BTC 8, DOGE 8, ETH 8, LINK 9, SOL 11 and XRP 4.

The return is `ln(close_t / close_(t-1))` only when both dates are consecutive. `ret_next` is the following calendar day's guarded return. Rolling standard deviations use 7 and 30 complete returns (`min_periods=7` and `30`). The return array has shape `(4368,)`, dtype `float64`; percentiles (1, 5, 50, 95, 99) are −0.0890, −0.0562, 0.0002, 0.0523 and 0.0831. There are 11 moves with |z| > 4. Mean pairwise return correlation on 424 complete dates is 0.4305. NumPy broadcasting rebases each close series to 100; `maximum.accumulate` computes per-coin drawdowns.

## Posts, sentiment and merge

The posts pass accepts both timestamp formats, parses numeric/K/M/B engagement, normalizes source/language, parses valid tickers and applies the same exact/near-duplicate rules. It removes **501** duplicate IDs and **977** near-duplicates, leaving **32,426** rows; **3,748** are bot-like and **27,568** are English. There are 12 blank/invalid timestamps; followers and account ages parse without failures. Blank engagement is unknown (980 after deduplication; 1,007 before deduplication). The starter and 16 observed slang/emoji additions are copied into this Part. Extended English-post scorer coverage is **70.7%**; mean compound sentiment is 0.6586 for flagged bot-like posts versus −0.0232 for other English posts. Source means: news −0.0196, Reddit −0.0250, Telegram 0.2017 and Twitter 0.0792.

Each post is exploded to its mentioned coins; a blank mention becomes `MARKET` for the market-wide human index. Coin-day sentiment uses human, English posts only. The table also includes all-post mean/count fields to show bot impact and separate UTC 00–11 / 12–23 means. Daily sentiment is left-merged with `validate="one_to_one"`; the row count remains 4,368. Trusted sentiment requires at least 3 human English posts. The threshold filters sparse/noisy one-offs but leaves untrusted days visible; it gives uneven coverage (47.1% of LINK days and 99.8% of BTC days are trusted), so cross-coin comparisons must report coverage.

No-look-ahead checks confirm `sent_lag1` equals the prior calendar row, `ret_next` equals the following row's guarded return, and all grid dates are consecutive. Other features are `sent_lag2`, a trailing seven-day sentiment mean, daily sentiment change, prior return, guarded next-three-day return, next-day up flag and per-coin 30-day-volatility tercile.

## Exports

The four requested SQL tables are in [tables/](tables/): `coins.csv` (8 rows), `prices_daily.csv` (4,300 valid price rows plus the guarded `ret` column), `daily_sentiment.csv` (4,245 coin-days with at least one human English post; the trusted rule is applied later), and `posts_scored.csv` (28,094 English post/coin rows; market-only posts omitted). `market_daily_index.csv` is an additional human market-wide series. The `ret` column lets SQL join `day_no + 1` without a dialect-specific log function. Counts and summary values are in [part2_results.json](part2_results.json).
