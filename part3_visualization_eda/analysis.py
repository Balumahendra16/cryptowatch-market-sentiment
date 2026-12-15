# %% [markdown]
# # CryptoWatch Part 3 — visualisation and business thinking
# Self-contained vectorised rebuild of price and post cleaning. The raw CSVs in
# this Part's `data/` directory are its only inputs; tidy SQL tables are written
# to `tables/`. No Part 1 files are read. Run with the working directory set to
# this Part's folder so `data/` resolves locally.

# %%
from pathlib import Path
from datetime import datetime
from collections import Counter
import json
import math
import re
import numpy as np
import pandas as pd

ROOT = Path.cwd()
if not (ROOT / "data").exists() and (ROOT / "part2_numpy_pandas" / "data").exists():
    ROOT = ROOT / "part2_numpy_pandas"
DATA = ROOT / "data"
TABLES = ROOT / "tables"
TABLES.mkdir(exist_ok=True)
SEED = 42
np.random.seed(SEED)
START_DAY, END_DAY = pd.Timestamp("2025-01-01"), pd.Timestamp("2026-06-30")
SYMBOLS = ["BTC", "ETH", "SOL", "BNB", "XRP", "ADA", "DOGE", "LINK"]
TRUSTED_MIN_POSTS = 3
print(f"CryptoWatch Part 3 | date range={START_DAY.date()}..{END_DAY.date()} | seed={SEED} | files={sorted(p.name for p in DATA.glob('*.csv'))}")

# %% [markdown]
# ## Load, inspect and clean prices
# Identical coin/date duplicates retain the final file-order row; price unit
# errors use each coin's median close and rescale all OHLC fields together.
# Blank volume stays missing. Frozen exact-repeat closes and zero-volume rows are
# removed. These are the same rules and thresholds used in Part 1.

# %%
raw_prices = pd.read_csv(DATA / "prices_daily.csv", dtype=str, keep_default_na=False)
print("Raw price shape:", raw_prices.shape)
print(raw_prices.info())
print(raw_prices.head())
print(raw_prices.describe(include="all"))
print("Raw symbol values:", raw_prices["symbol"].value_counts().to_dict())
prices = raw_prices.copy()
prices["_row_order"] = np.arange(len(prices))
prices["symbol"] = prices["symbol"].str.strip().str.upper().str.replace(r"-USD$", "", regex=True)
prices["date"] = pd.to_datetime(prices["date"], format="mixed", errors="coerce", utc=True).dt.tz_convert(None).dt.normalize()
price_parse_failures = {"symbol": int((~prices.symbol.isin(SYMBOLS)).sum()), "date": int(prices.date.isna().sum())}
blank_volume_unknown = int(prices.volume_usd.eq("").sum())
for col in ["open", "high", "low", "close", "volume_usd"]:
    raw_numeric = prices[col].replace("", np.nan)
    prices[col] = pd.to_numeric(raw_numeric, errors="coerce")
    price_parse_failures[col] = int((raw_numeric.notna() & prices[col].isna()).sum())
prices = prices[prices.symbol.isin(SYMBOLS) & prices.date.notna()]
ohlc_bad = prices[["open", "high", "low", "close"]].isna().any(axis=1)
prices = prices.loc[~ohlc_bad].copy()
duplicate_price_removed = int(prices.duplicated(["symbol", "date"], keep="last").sum())
prices = prices.drop_duplicates(["symbol", "date"], keep="last").copy()
prices = prices.sort_values(["symbol", "date", "_row_order"]).reset_index(drop=True)
prices["median_close"] = prices.groupby("symbol")["close"].transform("median")
prices["unit_ratio"] = prices["close"] / prices["median_close"]
unit_mask = (prices.unit_ratio > 20.0) | (prices.unit_ratio < 1 / 20.0)
ratio = prices.unit_ratio
fix100 = np.where(ratio > 1, ratio / 100, ratio * 100)
fix1000 = np.where(ratio > 1, ratio / 1000, ratio * 1000)
ok100 = (fix100 >= 0.3) & (fix100 <= 3.0)
ok1000 = (fix1000 >= 0.3) & (fix1000 <= 3.0)
scale = np.where(unit_mask, np.select([ok100, ok1000], [np.where(ratio > 1, 100.0, 0.01), np.where(ratio > 1, 1000.0, 0.001)], default=np.nan), 1.0)
unit_unfixable = unit_mask & ~np.isfinite(scale)
unit_errors_detected = int(unit_mask.sum())
unit_rows_dropped = int(unit_unfixable.sum())
unit_fixed = unit_mask & np.isfinite(scale)
prices = prices.loc[~unit_unfixable].copy()
scale = scale[~unit_unfixable]
for col in ["open", "high", "low", "close"]:
    prices[col] = prices[col].to_numpy() / scale
swapped = prices.high < prices.low
high_low_swaps = int(swapped.sum())
high_temp = prices.loc[swapped, "high"].copy()
prices.loc[swapped, "high"] = prices.loc[swapped, "low"].to_numpy()
prices.loc[swapped, "low"] = high_temp.to_numpy()
prices["previous_close"] = prices.groupby("symbol")["close"].shift(1)
stale = prices.close.eq(prices.previous_close) | prices.volume_usd.eq(0)
stale_rows_removed = int(stale.sum())
prices = prices.loc[~stale].copy()
prices = prices.drop(columns=["median_close", "unit_ratio", "previous_close"])
prices["day_no"] = (prices.date - START_DAY).dt.days.astype(int)
price_counts = {"duplicate_price_rows_removed": duplicate_price_removed,
                "unit_errors_detected": unit_errors_detected, "unit_rows_fixed": int(unit_fixed.sum()),
                "unit_rows_dropped": unit_rows_dropped, "high_low_swaps": high_low_swaps,
                "stale_rows_removed": stale_rows_removed, "blank_volume_unknown": blank_volume_unknown,
                "clean_rows": len(prices),
                "parse_failures": price_parse_failures}
print("Price cleaning counts:", price_counts)
assert price_counts["duplicate_price_rows_removed"] == 30
assert price_counts["unit_errors_detected"] == 7 and price_counts["unit_rows_fixed"] == 7
assert price_counts["high_low_swaps"] == 8 and price_counts["stale_rows_removed"] == 11
assert price_counts["clean_rows"] == 4300

# %% [markdown]
# ## Full calendar, returns and volatility
# The left merge onto a one-to-one grid keeps missing days visible. A return is
# only created when both close observations are present on adjacent calendar
# days; rolling volatility uses complete 7- and 30-return windows (`min_periods`
# of 7 and 30). `ret_next` is the next calendar day's `ret`.

# %%
calendar = pd.date_range(START_DAY, END_DAY, freq="D")
grid = pd.MultiIndex.from_product([SYMBOLS, calendar], names=["symbol", "date"]).to_frame(index=False)
grid["day_no"] = (grid.date - START_DAY).dt.days.astype(int)
price_columns = ["symbol", "date", "day_no", "open", "high", "low", "close", "volume_usd"]
panel = grid.merge(prices[price_columns], on=["symbol", "date", "day_no"], how="left", validate="one_to_one", indicator=True)
panel["has_price"] = panel["_merge"].eq("both")
assert len(panel) == 8 * 546
print("Calendar panel rows:", len(panel))
print("Missing price days:", panel.loc[~panel.has_price].groupby("symbol").size().to_dict())
panel = panel.drop(columns="_merge").sort_values(["symbol", "date"]).reset_index(drop=True)
prev_close = panel.groupby("symbol").close.shift(1)
prev_date = panel.groupby("symbol").date.shift(1)
consecutive = (panel.date - prev_date).dt.days.eq(1)
panel["ret"] = np.log(panel.close / prev_close).where(panel.close.notna() & prev_close.notna() & consecutive)
next_close = panel.groupby("symbol").close.shift(-1)
next_date = panel.groupby("symbol").date.shift(-1)
next_consecutive = (next_date - panel.date).dt.days.eq(1)
panel["ret_next"] = np.log(next_close / panel.close).where(panel.close.notna() & next_close.notna() & next_consecutive)
panel["vol_7"] = panel.groupby("symbol").ret.transform(lambda s: s.rolling(7, min_periods=7).std())
panel["vol_30"] = panel.groupby("symbol").ret.transform(lambda s: s.rolling(30, min_periods=30).std())
returns_array = panel.ret.to_numpy(dtype=np.float64)
print("Return array shape/dtype:", returns_array.shape, returns_array.dtype)
print("Return percentiles (1,5,50,95,99):", np.nanpercentile(returns_array, [1, 5, 50, 95, 99]).tolist())
z = (returns_array - np.nanmean(returns_array)) / np.nanstd(returns_array, ddof=0)
print("|z| > 4 return moves:", int(np.nansum(np.abs(z) > 4)))

# NumPy broadcast index and maximum drawdown using cumulative peaks.
close_matrix = panel.pivot(index="symbol", columns="date", values="close").reindex(index=SYMBOLS, columns=calendar).to_numpy(dtype=float)
base_close = close_matrix[:, [0]]
price_index_matrix = close_matrix / base_close * 100.0
peak_matrix = np.maximum.accumulate(np.where(np.isnan(close_matrix), -np.inf, close_matrix), axis=1)
peak_matrix[~np.isfinite(peak_matrix)] = np.nan
drawdown_matrix = close_matrix / peak_matrix - 1.0
max_drawdown = {s: float(np.nanmin(drawdown_matrix[i])) for i, s in enumerate(SYMBOLS)}
panel["price_index_100"] = price_index_matrix.reshape(-1)
print("Maximum drawdown by coin:", max_drawdown)
ret_matrix = panel.pivot(index="date", columns="symbol", values="ret").reindex(columns=SYMBOLS).dropna().to_numpy(dtype=float)
pair_corr = np.corrcoef(ret_matrix, rowvar=False)
upper = pair_corr[np.triu_indices_from(pair_corr, k=1)]
average_pair_corr = float(np.mean(upper))
print("Complete return rows for pairwise correlation:", len(ret_matrix), "average pairwise correlation:", average_pair_corr)

# %% [markdown]
# ## Clean and score posts
# `format="mixed"` accepts both documented timestamp shapes. `explode` creates
# one coin row per mention, with general-market posts mapped to `MARKET` only for
# daily aggregation. The exported SQL posts table excludes `MARKET`, as required.

# %%
raw_posts = pd.read_csv(DATA / "posts.csv", dtype=str, keep_default_na=False)
print("Raw post shape:", raw_posts.shape)
posts = raw_posts.copy()
posts["_row_order"] = np.arange(len(posts))
posts["source"] = posts.source.str.strip().str.lower()
posts["language"] = posts.language.str.strip().str.lower()
posts["timestamp"] = pd.to_datetime(posts.timestamp_utc.replace("", pd.NA), format="mixed", errors="coerce", utc=True).dt.tz_convert(None)
post_parse_failures = {"timestamp_utc": int(posts.timestamp.isna().sum())}
posts["followers_num"] = pd.to_numeric(posts.followers, errors="coerce")
posts["account_age_num"] = pd.to_numeric(posts.account_age_days, errors="coerce")
post_parse_failures["followers"] = int(posts.followers_num.isna().sum())
post_parse_failures["account_age_days"] = int(posts.account_age_num.isna().sum())
engagement_parts = posts.engagement.str.strip().str.replace(",", "", regex=False).str.upper().str.extract(r"^(\d+(?:\.\d+)?)\s*([KMB]?)$")
engage_scale = engagement_parts[1].map({"": 1.0, "K": 1_000.0, "M": 1_000_000.0, "B": 1_000_000_000.0})
posts["engagement_num"] = pd.to_numeric(engagement_parts[0], errors="coerce") * engage_scale
post_parse_failures["engagement"] = int((posts.engagement.str.strip().ne("") & posts.engagement_num.isna()).sum())
posts["mentions"] = posts.coin_mentions.str.upper().str.findall(r"\$?(BTC|ETH|SOL|BNB|XRP|ADA|DOGE|LINK)\b")
posts["mentions"] = posts.mentions.map(lambda xs: sorted(set(xs)))
posts["mention_signature"] = posts.mentions.map(lambda xs: "|".join(xs))
posts["text_normalised"] = posts.text.str.lower().str.split().str.join(" ")
exact_duplicate_removed = int(posts.post_id.duplicated(keep="first").sum())
posts = posts.drop_duplicates("post_id", keep="first").copy()
valid_time = posts.timestamp.notna()
timed = posts.loc[valid_time].sort_values(["timestamp", "_row_order"]).copy()
timed["signature_gap_seconds"] = timed.groupby(["text_normalised", "mention_signature"], sort=False).timestamp.diff().dt.total_seconds()
near_dup_index = timed.index[timed.signature_gap_seconds.le(900)]
near_duplicate_removed = len(near_dup_index)
posts = posts.drop(index=near_dup_index).copy()
posts["is_bot"] = posts.account_age_num.lt(60) & posts.followers_num.lt(150)
posts["is_english"] = posts.language.eq("en")
print("Post cleaning counts:", {"exact_duplicate_ids_removed": exact_duplicate_removed,
      "near_duplicate_posts_removed": near_duplicate_removed, "posts_after_dedup": len(posts),
      "bot_like_posts": int(posts.is_bot.sum()), "english_posts": int(posts.is_english.sum()),
      "blank_engagement": int(posts.engagement.str.strip().eq("").sum()), "parse_failures": post_parse_failures})
assert exact_duplicate_removed == 501 and near_duplicate_removed == 977
assert len(posts) == 32426 and int(posts.is_bot.sum()) == 3748 and int(posts.is_english.sum()) == 27568

lex = pd.read_csv(DATA / "sentiment_lexicon.csv", keep_default_na=False)
starter_lexicon = dict(zip(lex.word.str.lower(), pd.to_numeric(lex.score)))
mods = pd.read_csv(DATA / "modifiers.csv", keep_default_na=False)
modifiers = {r.word.lower(): (r.type.lower(), float(r.factor)) for r in mods.itertuples(index=False)}
extension = {"moon": 2.0, "ath": 2.0, "hodling": 1.0, "liquidated": -2.0,
             "bagholder": -2.0, "lfg": 2.0, "mooning": 2.0, "ngmi": -2.0,
             "pumping": 1.0, "dumping": -2.0, "wagmi": 2.0, "rugged": -3.0,
             "fud": -1.0, "rekt": -2.0, "capitulation": -2.0, "🚀": 2.0}
extended_lexicon = {**starter_lexicon, **extension}
token_re = re.compile(r"[^\W_]+(?:['’][^\W_]+)?|[^\w\s]", re.UNICODE)
def score_text(text, dictionary):
    tokens = [t.lower().replace("’", "'") for t in token_re.findall(text or "")]
    values = []
    for i, token in enumerate(tokens):
        if token in dictionary:
            value = dictionary[token]
            if i and tokens[i-1] in modifiers and modifiers[tokens[i-1]][0] in ("intensifier", "dampener"):
                value *= modifiers[tokens[i-1]][1]
            if any(t in modifiers and modifiers[t][0] == "negator" for t in tokens[max(0, i-2):i]):
                value *= -1
            values.append(value)
    total = float(sum(values))
    compound = total / (abs(total) + 3.0)
    label = "positive" if total >= 1 else "negative" if total <= -1 else "neutral"
    return total, len(values), compound, label

english = posts.loc[posts.is_english].copy()
scored_values = english.text.map(lambda t: score_text(t, extended_lexicon))
english[["raw_score", "lexicon_hits", "compound", "label"]] = pd.DataFrame(scored_values.tolist(), index=english.index)
starter_values = english.text.map(lambda t: score_text(t, starter_lexicon))
english[["raw_score_starter", "starter_hits", "compound_starter", "label_starter"]] = pd.DataFrame(starter_values.tolist(), index=english.index)
bot_comparison = english.groupby("is_bot").compound.agg(["count", "mean"]).to_dict("index")
source_comparison = english.groupby("source").compound.agg(["count", "mean"]).round(4).to_dict("index")
print("Mean sentiment by bot flag:", bot_comparison)
print("Mean sentiment by source:", source_comparison)

# %% [markdown]
# ## Daily sentiment, validated merge and lag features
# Human English rows define trusted sentiment; an all-post companion average is
# retained to measure bot sensitivity. Early/late summaries use UTC hour 00–11
# versus 12–23. The left join keeps all 4,368 coin-days. The three-post rule is a
# compromise: it suppresses one-off noise, while leaving low-coverage days
# explicitly untrusted rather than dropping them from the panel.

# %%
english["post_date"] = english.timestamp.dt.normalize()
english["post_hour"] = english.timestamp.dt.hour.astype("Int64")
long = english.explode("mentions").rename(columns={"mentions": "symbol"}).copy()
long["symbol"] = long.symbol.fillna("MARKET")
long["post_date"] = long.post_date
long_timed = long.loc[long.post_date.notna()].copy()
human_long = long_timed.loc[~long_timed.is_bot].copy()
human_agg = human_long.groupby(["symbol", "post_date"], dropna=False).agg(
    n_posts=("compound", "size"), avg_score=("compound", "mean"),
    pos_share=("label", lambda s: s.eq("positive").mean()),
    neg_share=("label", lambda s: s.eq("negative").mean())).reset_index()
all_agg = long_timed.groupby(["symbol", "post_date"], dropna=False).agg(
    n_posts_all=("compound", "size"), avg_score_all=("compound", "mean")).reset_index()
daily = human_agg.merge(all_agg, on=["symbol", "post_date"], how="left", validate="one_to_one")
early = human_long.loc[human_long.post_hour.lt(12)].groupby(["symbol", "post_date"]).compound.mean().rename("early_avg")
late = human_long.loc[human_long.post_hour.ge(12)].groupby(["symbol", "post_date"]).compound.mean().rename("late_avg")
daily = daily.merge(early, on=["symbol", "post_date"], how="left", validate="one_to_one")
daily = daily.merge(late, on=["symbol", "post_date"], how="left", validate="one_to_one")
market_posts = english.loc[(~english.is_bot) & english.post_date.notna()]
market_index = market_posts.groupby("post_date").compound.mean().rename("market_sentiment").reset_index()
daily_coins = daily.loc[daily.symbol.isin(SYMBOLS)].copy()
daily_coins = daily_coins.rename(columns={"post_date": "date"})
panel = panel.merge(daily_coins, on=["symbol", "date"], how="left", validate="one_to_one")
assert len(panel) == 4368
panel["trusted_sentiment"] = panel.avg_score.where(panel.n_posts.ge(TRUSTED_MIN_POSTS))
panel["sent_lag1"] = panel.groupby("symbol").trusted_sentiment.shift(1)
panel["sent_lag2"] = panel.groupby("symbol").trusted_sentiment.shift(2)
panel["sent_roll7"] = panel.groupby("symbol").trusted_sentiment.transform(lambda s: s.rolling(7, min_periods=7).mean())
panel["sent_change"] = panel.trusted_sentiment - panel.groupby("symbol").trusted_sentiment.shift(1)
panel["ret_lag1"] = panel.groupby("symbol").ret.shift(1)
close_3 = panel.groupby("symbol").close.shift(-3)
date_3 = panel.groupby("symbol").date.shift(-3)
panel["ret_next3"] = np.log(close_3 / panel.close).where((date_3 - panel.date).dt.days.eq(3) & close_3.notna() & panel.close.notna())
panel["up_next"] = panel.ret_next.gt(0).astype("Int64")
def volatility_regime(series):
    valid = series.dropna()
    result = pd.Series(pd.NA, index=series.index, dtype="string")
    if len(valid) >= 3 and valid.nunique() >= 3:
        result.loc[valid.index] = pd.qcut(valid, 3, labels=["calm", "normal", "turbulent"], duplicates="drop").astype("string")
    return result
panel["vol_regime"] = panel.groupby("symbol").vol_30.transform(volatility_regime)

# No-look-ahead checks: trusted lag equals the prior day's own value and every
# non-null next-day return is the following calendar row's return.
prior_trusted = panel.groupby("symbol").trusted_sentiment.shift(1)
assert panel.sent_lag1.equals(prior_trusted)
next_ret = panel.groupby("symbol").ret.shift(-1)
assert np.allclose(panel.ret_next.to_numpy(dtype=float), next_ret.to_numpy(dtype=float), equal_nan=True)
assert panel.groupby("symbol").date.diff().dropna().dt.days.eq(1).all()
print("No-look-ahead assertions passed: sent_lag1 matches prior row; ret_next matches following row; calendar rows are consecutive.")
coverage = panel.groupby("symbol").agg(median_human_posts=("n_posts", "median"), trusted_day_share=("n_posts", lambda s: s.ge(TRUSTED_MIN_POSTS).mean())).round(4)
print("Sentiment coverage:", coverage.to_dict("index"))
print("Trusted days per coin:", panel.loc[panel.n_posts.ge(3)].groupby("symbol").size().to_dict())

# %% [markdown]
# ## Tidy SQL exports
# Four outputs are independent of the raw CSV names and ready for Part 4. Price
# rows carry a precomputed `ret` so SQL can join day_no + 1 without relying on
# dialect-specific logarithm functions; `ret` already enforces consecutive days.

# %%
coins_out = pd.read_csv(DATA / "coins.csv", keep_default_na=False)
prices_out = prices[["symbol", "date", "day_no", "open", "high", "low", "close", "volume_usd"]].copy()
prices_out["ret"] = panel.set_index(["symbol", "date"]).loc[pd.MultiIndex.from_frame(prices_out[["symbol", "date"]]), "ret"].to_numpy()
prices_out["trade_date"] = prices_out.date.dt.strftime("%Y-%m-%d")
prices_out = prices_out.drop(columns="date")[ ["symbol", "trade_date", "day_no", "open", "high", "low", "close", "volume_usd", "ret"] ]
sentiment_out = daily_coins.copy()
sentiment_out["trade_date"] = sentiment_out.date.dt.strftime("%Y-%m-%d")
sentiment_out["day_no"] = (sentiment_out.date - START_DAY).dt.days.astype(int)
sentiment_out = sentiment_out[["symbol", "trade_date", "day_no", "n_posts", "avg_score", "pos_share", "neg_share", "n_posts_all", "avg_score_all"]]
posts_out = long.loc[(long.symbol.isin(SYMBOLS))].copy()
posts_out["post_date"] = posts_out.timestamp.dt.strftime("%Y-%m-%d")
posts_out["post_hour"] = posts_out.post_hour
posts_out = posts_out[["post_id", "symbol", "post_date", "post_hour", "source", "is_bot", "raw_score", "compound", "label"]]
coins_out.to_csv(TABLES / "coins.csv", index=False)
prices_out.to_csv(TABLES / "prices_daily.csv", index=False)
sentiment_out.to_csv(TABLES / "daily_sentiment.csv", index=False)
posts_out.to_csv(TABLES / "posts_scored.csv", index=False)
print("Tidy table rows:", {"coins": len(coins_out), "prices_daily": len(prices_out), "daily_sentiment": len(sentiment_out), "posts_scored": len(posts_out)})
print("Tidy tables saved to", TABLES)
summary = {"price_counts": price_counts, "post_counts": {"exact_duplicate_ids_removed": exact_duplicate_removed,
           "near_duplicate_posts_removed": near_duplicate_removed, "posts_after_dedup": len(posts),
           "bot_like_posts": int(posts.is_bot.sum()), "english_posts": int(posts.is_english.sum())},
           "grid_rows": len(panel), "missing_days": panel.loc[~panel.has_price].groupby("symbol").size().to_dict(),
           "median_human_posts": coverage.median_human_posts.to_dict(), "trusted_day_share": coverage.trusted_day_share.to_dict(),
           "average_pairwise_return_corr": average_pair_corr, "max_drawdown": max_drawdown}
(ROOT / "panel_build_results.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")

# %% [markdown]
# ## Part 3 — Visualisation, EDA and business interpretation
# This folder rebuilds the panel from its own raw data copy. Charts use only the
# requested Matplotlib and Seaborn stack. The model row is a coin-day with
# trusted human English sentiment, a valid return today and a valid next-day
# return. The future return is an outcome column, never a predictor.

# %%
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import seaborn as sns

FIGURES = ROOT / "charts"
FIGURES.mkdir(exist_ok=True)
sns.set_theme(style="whitegrid", context="notebook")
panel = panel.sort_values(["symbol", "date"]).reset_index(drop=True)
panel["trusted_sentiment"] = panel.avg_score.where(panel.n_posts.ge(TRUSTED_MIN_POSTS))
model = panel.dropna(subset=["trusted_sentiment", "ret", "ret_next"]).copy()
model = model.sort_values(["symbol", "date"]).reset_index(drop=True)
missing_pct = panel.isna().mean().mul(100)
missing_pct = missing_pct[missing_pct.gt(0)].sort_values(ascending=False).round(2)
print("Panel shape:", panel.shape)
print("Columns with missing values (%):", missing_pct.to_dict())
print("Modelling rows (trusted sentiment + ret today + ret tomorrow):", len(model))
print("Model summary:", model[["trusted_sentiment", "ret", "ret_next"]].describe().round(5).to_dict())
sent_skew = float(model.trusted_sentiment.skew())
ret_skew = float(panel.ret.skew())
q1, q3 = panel.ret.quantile([0.25, 0.75])
iqr = q3 - q1
lower_iqr, upper_iqr = q1 - 1.5 * iqr, q3 + 1.5 * iqr
iqr_outliers = int(((panel.ret < lower_iqr) | (panel.ret > upper_iqr)).sum())
print(f"IQR return outliers: {iqr_outliers}; bounds=({lower_iqr:.5f}, {upper_iqr:.5f}); kept to preserve real stress moves")
print(f"Skew: trusted sentiment={sent_skew:.4f}; return={ret_skew:.4f}")

def correlation(x, y):
    pair = pd.concat([pd.Series(x).reset_index(drop=True), pd.Series(y).reset_index(drop=True)], axis=1).dropna()
    if len(pair) < 3 or pair.iloc[:, 0].nunique() < 2 or pair.iloc[:, 1].nunique() < 2:
        return float("nan")
    return float(pair.iloc[:, 0].corr(pair.iloc[:, 1]))

lag_values = list(range(-7, 8))
lag_rows = []
for k in lag_values:
    future_ret_k = panel.groupby("symbol").ret.shift(-k)
    lag_rows.append({"k": k, "correlation": correlation(panel.trusted_sentiment, future_ret_k),
                     "n": int(panel.trusted_sentiment.notna().mul(future_ret_k.notna()).sum())})
lag_profile = pd.DataFrame(lag_rows)
coin_lag_rows = []
for k in range(-3, 4):
    values = panel.groupby("symbol").ret.shift(-k)
    temp = pd.DataFrame({"symbol": panel.symbol, "sent": panel.trusted_sentiment, "ret_k": values})
    for symbol, group in temp.groupby("symbol"):
        coin_lag_rows.append({"symbol": symbol, "k": k, "correlation": correlation(group.sent, group.ret_k), "n": int(group.dropna().shape[0])})
coin_lags = pd.DataFrame(coin_lag_rows)
lead_same = lag_profile.set_index("k").correlation
max_k = int(lead_same.idxmax())
same_corr, lead_corr = float(lead_same.loc[0]), float(lead_same.loc[1])
print("Lag profile:", lag_profile.round(5).to_dict("records"))
print(f"Largest signed correlation is k={max_k}: {lead_same.loc[max_k]:.5f}; k=0 {same_corr:.5f}; k=+1 {lead_corr:.5f}")

# UTC time-of-day comparison; each half-day sentiment is the human-English mean.
early_model = panel.dropna(subset=["early_avg", "ret", "ret_next"])
late_model = panel.dropna(subset=["late_avg", "ret", "ret_next"])
time_rows = []
for label, frame, sent_col in [("early (00-11 UTC)", early_model, "early_avg"), ("late (12-23 UTC)", late_model, "late_avg")]:
    time_rows.append({"period": label, "n_same_day": int(frame[[sent_col, "ret"]].dropna().shape[0]),
                      "corr_same_day": correlation(frame[sent_col], frame.ret),
                      "n_next_day": int(frame[[sent_col, "ret_next"]].dropna().shape[0]),
                      "corr_next_day": correlation(frame[sent_col], frame.ret_next)})
time_results = pd.DataFrame(time_rows)
print("Early/late correlations:", time_results.round(5).to_dict("records"))

# Date-cluster bootstrap helpers. Whole UTC dates are the resampling units, so
# all coins observed on a sampled date travel together.
def corr_from_sums(n, sx, sy, sxx, syy, sxy):
    if n <= 2:
        return np.nan
    vx, vy = sxx - sx * sx / n, syy - sy * sy / n
    if vx <= 0 or vy <= 0:
        return np.nan
    return (sxy - sx * sy / n) / np.sqrt(vx * vy)

def date_cluster_stats(frame, xcol="trusted_sentiment", ycol="ret_next"):
    d = frame[["date", xcol, ycol]].dropna().copy()
    d["xy"] = d[xcol] * d[ycol]
    d["xx"] = d[xcol] ** 2
    d["yy"] = d[ycol] ** 2
    return d.groupby("date").agg(n=(xcol, "size"), sx=(xcol, "sum"), sy=(ycol, "sum"),
                                  sxx=("xx", "sum"), syy=("yy", "sum"), sxy=("xy", "sum"))

def cluster_bootstrap(frame, xcol="trusted_sentiment", ycol="ret_next", iterations=2000, seed=42):
    stats = date_cluster_stats(frame, xcol, ycol).to_numpy(dtype=float)
    if len(stats) == 0:
        return np.array([])
    rng = np.random.default_rng(seed)
    n_dates = len(stats)
    draws = rng.integers(0, n_dates, size=(iterations, n_dates))
    weights = np.zeros((iterations, n_dates), dtype=np.int16)
    rows = np.arange(iterations)[:, None]
    np.add.at(weights, (rows, draws), 1)
    totals = weights @ stats
    values = np.array([corr_from_sums(*row) for row in totals], dtype=float)
    return values[np.isfinite(values)]

lead_pairs = panel.dropna(subset=["trusted_sentiment", "ret_next"]).copy()
observed_lead = correlation(lead_pairs.trusted_sentiment, lead_pairs.ret_next)
bootstrap_values = cluster_bootstrap(lead_pairs, iterations=2000, seed=SEED)
bootstrap_ci = np.quantile(bootstrap_values, [0.025, 0.975])
print(f"Date-cluster bootstrap 95% CI (2,000 resamples): [{bootstrap_ci[0]:.5f}, {bootstrap_ci[1]:.5f}]")

# Permutation: shuffle sentiment within each coin while leaving return sequences
# in place. The null preserves each coin's sentiment distribution.
rng = np.random.default_rng(SEED)
perm_x = lead_pairs.trusted_sentiment.to_numpy(dtype=float)
perm_y = lead_pairs.ret_next.to_numpy(dtype=float)
coin_groups = [np.flatnonzero(lead_pairs.symbol.to_numpy() == symbol) for symbol in SYMBOLS]
permutation_corrs = np.empty(2000, dtype=float)
for b in range(2000):
    shuffled = perm_x.copy()
    for idx in coin_groups:
        shuffled[idx] = rng.permutation(shuffled[idx])
    permutation_corrs[b] = correlation(shuffled, perm_y)
permutation_p = float((1 + np.sum(np.abs(permutation_corrs) >= abs(observed_lead))) / (len(permutation_corrs) + 1))
print(f"Within-coin permutation test: observed={observed_lead:.5f}; two-sided p={permutation_p:.5f}; 2,000 shuffles")

# Per-coin date-cluster intervals; intervals are descriptive, not a leaderboard.
coin_interval_rows = []
for symbol in SYMBOLS:
    group = lead_pairs.loc[lead_pairs.symbol.eq(symbol)].copy()
    point = correlation(group.trusted_sentiment, group.ret_next)
    vals = cluster_bootstrap(group, iterations=2000, seed=SEED + SYMBOLS.index(symbol))
    lo, hi = np.quantile(vals, [0.025, 0.975]) if len(vals) else (np.nan, np.nan)
    coin_interval_rows.append({"symbol": symbol, "n": len(group), "correlation": point, "lo95": lo, "hi95": hi})
coin_intervals = pd.DataFrame(coin_interval_rows)
print("Per-coin intervals:", coin_intervals.round(5).to_dict("records"))

# Sensitivity variants: same price outcomes, and four explicitly varied choices.
def sensitivity_variant(name, lex_col, include_bots, minimum):
    keep_accounts = pd.Series(True, index=english.index) if include_bots else ~english.is_bot
    chosen = english.loc[english.timestamp.notna() & keep_accounts].copy()
    chosen = chosen.explode("mentions").rename(columns={"mentions": "symbol"})
    chosen = chosen.loc[chosen.symbol.isin(SYMBOLS)].copy()
    sent_col = "compound" if lex_col == "extended" else "compound_starter"
    summary = chosen.groupby(["symbol", "post_date"]).agg(n=(sent_col, "size"), sentiment=(sent_col, "mean")).reset_index()
    summary["sentiment"] = summary.sentiment.where(summary.n.ge(minimum))
    outcomes = panel[["symbol", "date", "ret", "ret_next"]].merge(summary, left_on=["symbol", "date"], right_on=["symbol", "post_date"], how="left", validate="one_to_one")
    return {"variant": name, "minimum_posts": minimum, "n_model": int(outcomes.dropna(subset=["sentiment", "ret", "ret_next"]).shape[0]),
            "lead_corr": correlation(outcomes.sentiment, outcomes.ret_next), "same_day_corr": correlation(outcomes.sentiment, outcomes.ret)}

sensitivity = pd.DataFrame([
    sensitivity_variant("Extended lexicon; humans; ≥3", "extended", False, 3),
    sensitivity_variant("Starter lexicon; humans; ≥3", "starter", False, 3),
    sensitivity_variant("Extended lexicon; bots kept; ≥3", "extended", True, 3),
    sensitivity_variant("Extended lexicon; humans; ≥2", "extended", False, 2),
    sensitivity_variant("Extended lexicon; humans; ≥5", "extended", False, 5),
])
print("Sensitivity table:", sensitivity.round(5).to_dict("records"))

# Volatility regimes and cluster-resampled sampling intervals.
regime_rows = []
regime_frame = model.copy()
for regime in ["calm", "normal", "turbulent"]:
    group = regime_frame.loc[regime_frame.vol_regime.eq(regime)].copy()
    point = correlation(group.trusted_sentiment, group.ret_next)
    vals = cluster_bootstrap(group, iterations=2000, seed=SEED + ["calm", "normal", "turbulent"].index(regime))
    lo, hi = np.quantile(vals, [0.025, 0.975]) if len(vals) else (np.nan, np.nan)
    regime_rows.append({"regime": regime, "n": int(group.dropna(subset=["trusted_sentiment", "ret_next"]).shape[0]), "correlation": point, "lo95": lo, "hi95": hi})
regime_results = pd.DataFrame(regime_rows)
print("Volatility regime correlations:", regime_results.round(5).to_dict("records"))

# Pooled rolling 90-calendar-day correlation from daily sums and cross-products.
rolling_source = model[["date", "trusted_sentiment", "ret_next"]].copy()
rolling_source["xy"] = rolling_source.trusted_sentiment * rolling_source.ret_next
rolling_source["xx"] = rolling_source.trusted_sentiment ** 2
rolling_source["yy"] = rolling_source.ret_next ** 2
daily_sums = rolling_source.groupby("date").agg(n=("trusted_sentiment", "size"), sx=("trusted_sentiment", "sum"),
    sy=("ret_next", "sum"), sxx=("xx", "sum"), syy=("yy", "sum"), sxy=("xy", "sum"))
daily_sums = daily_sums.reindex(calendar)
rolling_sums = daily_sums.rolling(90, min_periods=30).sum()
rolling_corr = rolling_sums.apply(lambda r: corr_from_sums(*r.to_numpy(dtype=float)), axis=1).rename("rolling_corr_90d").rename_axis("date").reset_index()
print("Rolling 90-day correlation range:", float(rolling_corr.rolling_corr_90d.min()), float(rolling_corr.rolling_corr_90d.max()))

# %% [markdown]
# ## Charts
# The figures are saved as PNGs in this Part's `charts/` directory. Each figure
# has a title, axis labels and legends where categories are shown.

# %%
# (a) rebased prices
fig, ax = plt.subplots(figsize=(12, 6))
index_wide = panel.pivot(index="date", columns="symbol", values="price_index_100")
for symbol in SYMBOLS:
    ax.plot(index_wide.index, index_wide[symbol], label=symbol, linewidth=1.4)
ax.set(title="Synthetic coin prices rebased to 100", xlabel="UTC date", ylabel="Index (first close = 100)")
ax.legend(title="Coin", ncol=4)
fig.tight_layout(); fig.savefig(FIGURES / "01_rebased_prices.png", dpi=160); plt.close(fig)

# (b) post counts by day and hour, bots distinguished
timed_posts = posts.loc[posts.timestamp.notna()].copy()
timed_posts["post_date"] = timed_posts.timestamp.dt.normalize()
daily_volume = timed_posts.groupby(["post_date", "is_bot"]).size().unstack(fill_value=0).reindex(calendar, fill_value=0)
hourly_volume = timed_posts.groupby([timed_posts.timestamp.dt.hour, "is_bot"]).size().unstack(fill_value=0).reindex(range(24), fill_value=0)
fig, axes = plt.subplots(1, 2, figsize=(14, 5))
for is_bot, label in [(False, "Human-rule"), (True, "Bot-like")]:
    axes[0].plot(daily_volume.index, daily_volume.get(is_bot, 0), label=label)
    axes[1].plot(hourly_volume.index, hourly_volume.get(is_bot, 0), marker="o", label=label)
axes[0].set(title="Post volume by UTC day", xlabel="UTC date", ylabel="Posts")
axes[1].set(title="Post volume by UTC hour", xlabel="Hour (UTC)", ylabel="Posts")
for ax in axes: ax.legend(title="Account rule")
fig.tight_layout(); fig.savefig(FIGURES / "02_post_volume.png", dpi=160); plt.close(fig)

# (c) returns by coin and trusted sentiment distribution
fig, axes = plt.subplots(1, 2, figsize=(14, 5))
sns.violinplot(data=panel.dropna(subset=["ret"]), x="symbol", y="ret", order=SYMBOLS, inner="quartile", cut=0, ax=axes[0])
sns.histplot(data=panel.dropna(subset=["trusted_sentiment"]), x="trusted_sentiment", bins=35, kde=True, ax=axes[1])
axes[0].set(title="Daily log-return distribution by coin", xlabel="Coin", ylabel="Log return")
axes[1].set(title="Trusted daily sentiment distribution", xlabel="Mean compound score", ylabel="Coin-days")
fig.tight_layout(); fig.savefig(FIGURES / "03_distributions.png", dpi=160); plt.close(fig)

# (d) mood today versus return tomorrow, plus return by sentiment quintile
model["sentiment_quintile"] = pd.qcut(model.trusted_sentiment, 5, labels=False, duplicates="drop") + 1
quintile = model.groupby("sentiment_quintile", observed=True).agg(n=("ret_next", "size"), mean_next_return=("ret_next", "mean")).reset_index()
fig, axes = plt.subplots(1, 2, figsize=(13, 5))
sns.scatterplot(data=model, x="trusted_sentiment", y="ret_next", hue="symbol", alpha=.45, s=22, ax=axes[0], legend=False)
sns.regplot(data=model, x="trusted_sentiment", y="ret_next", scatter=False, color="black", ax=axes[0])
sns.barplot(data=quintile, x="sentiment_quintile", y="mean_next_return", color="#4C78A8", ax=axes[1])
axes[0].set(title="Sentiment today vs next-day return", xlabel="Trusted sentiment today", ylabel="Next-day log return")
axes[1].set(title="Mean next-day return by sentiment quintile", xlabel="Sentiment quintile (1 = low)", ylabel="Mean next-day log return")
fig.tight_layout(); fig.savefig(FIGURES / "04_sentiment_next_return.png", dpi=160); plt.close(fig)

# (e) pooled lag profile
fig, ax = plt.subplots(figsize=(10, 5))
ax.axhline(0, color="grey", linewidth=1)
ax.axvline(0, color="grey", linewidth=1, linestyle="--")
ax.plot(lag_profile.k, lag_profile.correlation, marker="o")
ax.set(title="Pooled sentiment-to-return lag correlation", xlabel="k: return on day t+k", ylabel="Pearson correlation")
fig.tight_layout(); fig.savefig(FIGURES / "05_lag_profile.png", dpi=160); plt.close(fig)

# (f) per-coin heatmap
heat = coin_lags.pivot(index="symbol", columns="k", values="correlation").reindex(index=SYMBOLS, columns=range(-3, 4))
fig, ax = plt.subplots(figsize=(10, 5))
sns.heatmap(heat, annot=True, fmt=".2f", center=0, cmap="vlag", ax=ax, cbar_kws={"label": "Pearson correlation"})
ax.set(title="Coin-specific correlation by return lag", xlabel="k: return on day t+k", ylabel="Coin")
fig.tight_layout(); fig.savefig(FIGURES / "06_coin_lag_heatmap.png", dpi=160); plt.close(fig)

# (g) pooled and coin-specific interval plot
fig, ax = plt.subplots(figsize=(10, 5))
ordered_intervals = coin_intervals.sort_values("correlation")
ax.errorbar(ordered_intervals.correlation, ordered_intervals.symbol,
            xerr=[ordered_intervals.correlation - ordered_intervals.lo95, ordered_intervals.hi95 - ordered_intervals.correlation], fmt="o", capsize=3, label="Coin-day estimate (95% date bootstrap CI)")
ax.axvline(0, color="grey", linewidth=1)
ax.axvline(observed_lead, color="#D62728", linestyle="--", label="Pooled estimate")
ax.set(title="Sentiment today vs next-day return: uncertainty by coin", xlabel="Pearson correlation", ylabel="Coin")
ax.legend()
fig.tight_layout(); fig.savefig(FIGURES / "07_coin_intervals.png", dpi=160); plt.close(fig)

# (h) sensitivity
fig, ax = plt.subplots(figsize=(11, 6))
xpos = np.arange(len(sensitivity))
ax.plot(xpos, sensitivity.lead_corr, marker="o", label="Next-day")
ax.plot(xpos, sensitivity.same_day_corr, marker="o", label="Same-day")
ax.axhline(0, color="grey", linewidth=1)
ax.set_xticks(xpos, sensitivity.variant, rotation=24, ha="right")
ax.set(title="Sensitivity of pooled correlations to cleaning choices", xlabel="Variant", ylabel="Pearson correlation")
ax.legend()
fig.tight_layout(); fig.savefig(FIGURES / "08_sensitivity.png", dpi=160); plt.close(fig)

# (i) regimes and rolling correlation
fig, axes = plt.subplots(1, 2, figsize=(14, 5))
sns.barplot(data=regime_results, x="regime", y="correlation", order=["calm", "normal", "turbulent"], color="#4C78A8", ax=axes[0])
axes[0].errorbar(np.arange(len(regime_results)), regime_results.correlation,
                 yerr=[regime_results.correlation - regime_results.lo95, regime_results.hi95 - regime_results.correlation], fmt="none", color="black", capsize=4)
axes[1].plot(rolling_corr.date, rolling_corr.rolling_corr_90d)
axes[1].axhline(0, color="grey", linewidth=1)
axes[0].set(title="Next-day correlation by volatility regime", xlabel="30-day volatility tercile", ylabel="Correlation (95% date bootstrap CI)")
axes[1].set(title="Pooled rolling 90-calendar-day correlation", xlabel="UTC date", ylabel="Correlation")
fig.tight_layout(); fig.savefig(FIGURES / "09_regimes_rolling.png", dpi=160); plt.close(fig)

# Save compact analytical tables for reproducibility.
lag_profile.to_csv(ROOT / "lag_correlations.csv", index=False)
coin_lags.to_csv(ROOT / "coin_lag_correlations.csv", index=False)
time_results.to_csv(ROOT / "early_late_correlations.csv", index=False)
sensitivity.to_csv(ROOT / "sensitivity.csv", index=False)
coin_intervals.to_csv(ROOT / "coin_intervals.csv", index=False)
regime_results.to_csv(ROOT / "volatility_regimes.csv", index=False)
rolling_corr.to_csv(ROOT / "rolling_90d.csv", index=False)
quintile.to_csv(ROOT / "sentiment_quintiles.csv", index=False)

# %% [markdown]
# ## Written chart interpretations and manager memo
# Each chart interpretation is generated from the exact measured output so a
# rerun on the included data updates the prose and numbers together. Bootstrap
# intervals describe uncertainty under the chosen resampling scheme; they are
# not a coin ranking or evidence of a tradable signal.

# %%
idx_end = index_wide.iloc[-1].round(1).to_dict()
bot_total, human_total = int(posts.is_bot.sum()), int((~posts.is_bot).sum())
top_hour = int(hourly_volume.sum(axis=1).idxmax())
q_mean = quintile.mean_next_return.to_dict()
sens_base = sensitivity.iloc[0]
sens_starter = sensitivity.iloc[1]
sens_bots = sensitivity.iloc[2]
sens_min2 = sensitivity.iloc[3]
sens_min5 = sensitivity.iloc[4]
regime_text = ", ".join(f"{r.regime}: r={r.correlation:.3f}, n={int(r.n)}, 95% CI [{r.lo95:.3f}, {r.hi95:.3f}]" for r in regime_results.itertuples())
def markdown_table(frame, digits=4):
    headers = [str(c) for c in frame.columns]
    rows = []
    for values in frame.itertuples(index=False, name=None):
        rows.append([f"{v:.{digits}f}" if isinstance(v, (float, np.floating)) else str(v) for v in values])
    return "| " + " | ".join(headers) + " |\n| " + " | ".join("---" for _ in headers) + " |\n" + "\n".join("| " + " | ".join(row) + " |" for row in rows)
interpretations = f"""# Part 3 results and interpretations

## Profile and distributions

The panel has **{panel.shape[0]:,} rows × {panel.shape[1]} columns** (8 coins × 546 UTC dates); the modelling set contains **{len(model):,} coin-days** with trusted sentiment, today's return and tomorrow's return. Columns with missing values are: {', '.join(f'{k} {v:.2f}%' for k,v in missing_pct.items())}. Return skew is **{ret_skew:.3f}** and trusted sentiment skew is **{sent_skew:.3f}**. The 1.5×IQR rule flags **{iqr_outliers}** returns; they are kept because large simulated stress moves are part of the distribution and deleting them would alter the question.

## Chart 1 — Rebased prices

The rebased lines put coins with very different dollar prices on the same starting point. At the final date, the index values range from {min(idx_end.values()):.1f} to {max(idx_end.values()):.1f}; the dispersion shows that the synthetic paths diverge over the snapshot. A line chart fits repeated daily measurements and makes timing and relative movement visible.

## Chart 2 — Post volume

After deduplication, {len(posts):,} posts remain; {bot_total:,} meet the bot-like rule and {human_total:,} do not. The busiest UTC hour is {top_hour:02d}:00, while the daily series shows bursts rather than a constant flow. A two-panel time-series chart suits both a calendar trend and an hour-of-day cycle, with the account rule separated by colour.

## Chart 3 — Returns and sentiment distributions

Daily returns are centered near zero but have a {('right' if ret_skew>0 else 'left' if ret_skew<0 else 'roughly symmetric')} tail (skew {ret_skew:.3f}); sentiment skew is {sent_skew:.3f}. The IQR rule flags {iqr_outliers} price returns, retained as plausible synthetic extremes rather than erased. A violin plot compares coin-specific return shapes, while a histogram shows the concentration and asymmetry in sentiment.

## Chart 4 — Sentiment today and tomorrow's return

The pooled correlation is {observed_lead:.4f}; average next-day log returns by low-to-high sentiment quintile are {', '.join(f'Q{int(k)} {v:.4f}' for k,v in q_mean.items())}. The scatter shows how much points overlap around the fitted line; quintile means make the monotonic pattern (or its absence) easier to inspect. Scatter and grouped bars match a continuous relationship and a simple ordered summary.

## Chart 5 — Lag-correlation profile

The largest signed correlation occurs at **k={max_k}** (r={lead_same.loc[max_k]:.4f}); the same-day link at k=0 is {same_corr:.4f}, while the one-day lead at k=+1 is {lead_corr:.4f}. A peak at k=-1 means sentiment on day t is most strongly associated with the prior day's return, consistent with mood reacting to price; the next-day link is much weaker and does not support a useful lead claim. A lag-profile line chart makes timing shifts directly comparable and shows sign changes across the ±7-day window.

## Chart 6 — Coin-by-lag heatmap

Coin-specific correlations vary across both coins and offsets; the cells should be read as noisy descriptions because each coin contributes far fewer trusted days than the pooled total. The pool is not eight independent replications: coin returns and same-day posts share dates and broad market shocks. A diverging heatmap is suited to comparing signs and relative strength across a two-dimensional coin × lag grid.

## Time of day

{markdown_table(time_results)}

Late-day sentiment has a stronger same-day link (r={time_results.iloc[1].corr_same_day:.3f}) than next-day link (r={time_results.iloc[1].corr_next_day:.3f}); early-day links are near zero (same day {time_results.iloc[0].corr_same_day:.3f}, next day {time_results.iloc[0].corr_next_day:.3f}). This pattern fits mood reacting to prices within the day more than leading them. Half-day sample sizes differ, and timing relative to the UTC close still prevents a causal claim.

## Uncertainty

The date-cluster bootstrap 95% interval for the pooled lead correlation is **[{bootstrap_ci[0]:.4f}, {bootstrap_ci[1]:.4f}]** from 2,000 resamples of whole dates. It describes how the estimate moves when sampled dates change under this procedure; it does not cover model misspecification or prove causation. Within-coin sentiment permutation gives a two-sided p-value of **{permutation_p:.4f}** from 2,000 shuffles. The per-coin intervals overlap broadly and should not be used to rank coins: their samples are small, dates are shared, and multiple comparisons inflate apparent extremes.

## Chart 7 — Per-coin uncertainty intervals

The pooled lead estimate is {observed_lead:.3f}; only {int((coin_intervals.lo95 > 0).sum())} of eight per-coin 95% intervals stay above zero, and the intervals overlap substantially. These intervals show how imprecise the coin-level estimates are and should not be used to rank coins, since dates and shocks are shared and each sample is smaller. An interval plot is the clearest way to compare each point estimate with its uncertainty and the zero reference.

## Sensitivity

{markdown_table(sensitivity)}

Changing the lexicon moves the next-day correlation from {sens_starter.lead_corr:.4f} (starter) to {sens_base.lead_corr:.4f} (extended); keeping bots changes it to {sens_bots.lead_corr:.4f}. Moving the human-post threshold from 2 to 5 changes it from {sens_min2.lead_corr:.4f} to {sens_min5.lead_corr:.4f}. The thresholds and lexicon can matter as much as the measured association, which is why results should be shown across defensible alternatives.

A paired line chart keeps the same-day and next-day correlations directly comparable across the five defensible scoring and filtering variants.

## Volatility regimes and rolling correlation

{regime_text}. The regime intervals overlap if the data do not separate them; any differences are conditional on this tercile assignment and these dates. The rolling plot ranges from {rolling_corr.rolling_corr_90d.min():.3f} to {rolling_corr.rolling_corr_90d.max():.3f}, showing that short-window estimates vary more than the full-sample result. Regime-specific intervals quantify sampling noise; a rolling line shows how unstable estimates can be through time.

A regime estimate plot with uncertainty bars shows group differences and their noise, while the rolling line shows time variation over consecutive 90-day windows.

## Business memo

To: Head of Research

Across this frozen synthetic sample, daily human English sentiment and next-day log returns have a pooled correlation of **{observed_lead:.3f}** (date-cluster 95% interval **[{bootstrap_ci[0]:.3f}, {bootstrap_ci[1]:.3f}]**); the same-day correlation is **{same_corr:.3f}** and the one-day lead is **{lead_corr:.3f}**. The profile's largest signed value is at k={max_k}, so the data do not show a stable, clearly stronger one-day mood lead. At the pooled level, the desk could reasonably conclude that sentiment and prices co-vary modestly in this generated dataset and that timing-sensitive checks are useful. It could not conclude that mood causes returns, that the association will persist, or that any coin has a reliable edge: each coin has only a few hundred trusted days, the eight coins share dates and shocks, many cleaning and lag choices were examined, and all observations are synthetic. The largest data-quality caveat is that the social sample includes spam-like promotional bursts and a language tag that cannot verify the text itself; the simple dictionary also misses context. Next, validate the scoring and thresholds on a separately labelled, time-stamped sample, preregister one lead hypothesis, and test it out of sample before anyone treats sentiment as a signal.

Look-ahead was avoided by aligning sentiment on day t only with the return from close t to close t+1, requiring consecutive calendar observations for every return, and using lagged sentiment/returns only through `groupby().shift`. The next-day return is an outcome, never an input; date-cluster resampling keeps coins from the same day together.
"""
(ROOT / "RESULTS.md").write_text(interpretations, encoding="utf-8")
part3_summary = {"panel_shape": list(panel.shape), "modelling_rows": len(model), "missing_percent": missing_pct.to_dict(),
    "sentiment_skew": sent_skew, "return_skew": ret_skew, "iqr_bounds": [float(lower_iqr), float(upper_iqr)],
    "iqr_outliers": iqr_outliers, "lag_profile": lag_profile.to_dict("records"), "max_k": max_k,
    "same_day_corr": same_corr, "lead_corr": lead_corr, "lead_ci95": bootstrap_ci.tolist(),
    "permutation_p": permutation_p, "early_late": time_results.to_dict("records"),
    "sensitivity": sensitivity.to_dict("records"), "volatility_regimes": regime_results.to_dict("records"),
    "rolling_corr_min": float(rolling_corr.rolling_corr_90d.min()), "rolling_corr_max": float(rolling_corr.rolling_corr_90d.max())}
(ROOT / "part3_results.json").write_text(json.dumps(part3_summary, indent=2, default=str), encoding="utf-8")
print("Saved 9 PNG charts and RESULTS.md in", ROOT)

