# %% [markdown]
# # CryptoWatch Part 2 — NumPy and Pandas wrangling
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
print(f"CryptoWatch Part 2 | date range={START_DAY.date()}..{END_DAY.date()} | seed={SEED} | files={sorted(p.name for p in DATA.glob('*.csv'))}")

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
market_index.to_csv(TABLES / "market_daily_index.csv", index=False)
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
(ROOT / "part2_results.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
