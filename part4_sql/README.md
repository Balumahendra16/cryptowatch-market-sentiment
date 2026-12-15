# Part 4 — SQL questions and management summary

## Tools and run order

This Part uses SQLite through Python's built-in `sqlite3` as the permitted fallback. The queries use standard joins, grouping, CTEs and window functions and run in both SQLite and MySQL 8.0+. `run_sql.py` enables SQLite foreign-key checks, runs `schema.sql`, loads the four CSVs with `executemany`, runs `queries.sql`, and writes the exact outputs to `query_results.md`.

```text
python -m pip install -r requirements.txt
python run_sql.py
```

Run `run_sql.ipynb` top to bottom from this folder for the same workflow. For MySQL Workbench, execute `schema.sql` first, import the four CSVs from `data/` into the matching table names, then execute the statements in `queries.sql` in order. There are no RIGHT/FULL OUTER joins, SQL `CORR()`/`SQRT()`, or date functions. `day_no + 1` identifies tomorrow.

## Tables and data preparation

The four tables are independent copies in this Part's `data/` folder. They are the Part 2 tidy CSV outputs: coins (8), cleaned valid prices (4,300), daily human English sentiment with at least one post (4,245), and English post/coin rows (28,094). `prices_daily.ret` is an added log-return field from Pandas, null whenever dates are not consecutive. This avoids depending on `LN()` support or different SQL math semantics. Sentiment stays sparse at one row per coin-day with at least one human English post; the SQL applies the trusted threshold `n_posts >= 3`. Posts without a coin mention are not in `posts_scored`.

All four tables have primary keys; each price, sentiment and scored-post row references `coins(symbol)`. The price and daily-sentiment keys use `(symbol, day_no)`; scored posts use `(post_id, symbol)` because one post can mention more than one coin. Nullable values are limited to unknown volume, a return after a calendar gap, and missing post timestamp/hour. Row counts are checked with explicit `SELECT COUNT(*)` statements in Q00 and with `row_counts.json`; the loaded counts match all four CSVs and SQLite reports **zero foreign-key violations**.

## Query design and interpretation

Q01–Q04 demonstrate filters, aliases, ordering, limits, distinct values, aggregates and HAVING. Q05 uses an INNER JOIN because it asks only for price/sentiment pairs that exist on both sides. Q06 uses a LEFT JOIN because its question starts with all valid price days and must retain days without sentiment. Q07 uses LAG and a consecutive-day guard; Q08 uses a seven-row moving average over observed valid price rows (the raw price table omits unavailable days); Q09 ranks days per coin. Q10 is the central NTILE(5) query. Q11 returns correlation ingredients, which Python combines. Q12 compares human-only and all-post daily sentiment; Q13 compares early/late sentiment on same-day up/down returns.

The central query has 3,286 eligible trusted coin-days. The lowest sentiment quintile averages **−9.86 basis points** next day, while the highest averages **+21.97 basis points**; their up-day shares are 0.488 and 0.531. These ordered groups are descriptive and do not imply causation. Q11's cross-check matches Pandas to within 1e−10: the lead correlation is **0.048486** on 3,286 rows; the same-day correlation is **0.241568** on 3,283 rows. The row counts differ because each return is calculated only when its own previous calendar day exists.

## Summary for the head of research

Across this frozen synthetic sample, daily human English sentiment has a small correlation of **0.048** with the next day's log return (3,286 observations); the same-day correlation is **0.242** and the strongest lag-profile link is the prior day's return at k = −1 (**0.278**). High-sentiment quintile days average about **22.0 basis points** next day versus **−9.9 basis points** for the lowest quintile, but the relationship is not a stable lead signal: sentiment aligns more with an already observed price move than with tomorrow's return. The desk could conclude that sentiment and price co-vary modestly in this generated sample and that timing deserves further study. It could not claim that mood causes returns or that the pattern will persist. The biggest data caveats are promotional bot-like posts and an unverified language tag; the dictionary also misses sarcasm and context. The dataset is synthetic, each coin has only a few hundred trusted days, shared dates make pooled rows dependent, and testing many lags and thresholds raises false-discovery risk. Next, validate the scorer on a separately labelled real-text sample, preregister one timing hypothesis and evaluate it out of sample before considering any signal.

## Executed queries and real output

The appendix below includes the 14 SQL statements and their actual SQLite outputs from the included CSVs, followed by the SQL/Pandas cross-check.
## Q00 | Explicit SELECT COUNT(*) row counts for all loaded tables

```sql
SELECT 'coins' AS table_name, COUNT(*) AS row_count FROM coins
UNION ALL
SELECT 'prices_daily' AS table_name, COUNT(*) AS row_count FROM prices_daily
UNION ALL
SELECT 'daily_sentiment' AS table_name, COUNT(*) AS row_count FROM daily_sentiment
UNION ALL
SELECT 'posts_scored' AS table_name, COUNT(*) AS row_count FROM posts_scored;
```

| table_name | row_count |
| --- | --- |
| coins | 8 |
| prices_daily | 4300 |
| daily_sentiment | 4245 |
| posts_scored | 28094 |

## Q01 | Filter, alias, order and limit

```sql
SELECT symbol, trade_date AS date_utc, close_price AS close_usd, ret AS log_return
FROM prices_daily
WHERE symbol = 'BTC'
ORDER BY day_no DESC
LIMIT 5;
```

| symbol | date_utc | close_usd | log_return |
| --- | --- | --- | --- |
| BTC | 2026-06-30 | 41076.766834 | -0.038443 |
| BTC | 2026-06-29 | 42686.631176 | 0.015403 |
| BTC | 2026-06-28 | 42034.165758 | 0.004221 |
| BTC | 2026-06-27 | 41857.111042 | 0.004811 |
| BTC | 2026-06-26 | 41656.221971 | -0.018372 |

## Q02 | Distinct sources

```sql
SELECT DISTINCT source AS post_source
FROM posts_scored
ORDER BY post_source;
```

| post_source |
| --- |
| news |
| reddit |
| telegram |
| twitter |

## Q03 | Source-level post, bot and sentiment aggregates

```sql
SELECT source AS post_source, COUNT(*) AS post_rows,
       AVG(CASE WHEN is_bot = 1 THEN 1.0 ELSE 0.0 END) AS bot_share,
       AVG(compound) AS mean_compound
FROM posts_scored
GROUP BY source
ORDER BY post_rows DESC;
```

| post_source | post_rows | bot_share | mean_compound |
| --- | --- | --- | --- |
| twitter | 12921 | 0.137141 | 0.077012 |
| reddit | 6159 | 0.011690 | -0.024450 |
| telegram | 5330 | 0.305441 | 0.200699 |
| news | 3684 | 0.011129 | -0.018636 |

## Q04 | Coins with at least 300 trusted sentiment days

```sql
SELECT symbol, COUNT(*) AS trusted_days, AVG(avg_score) AS mean_human_sentiment
FROM daily_sentiment
WHERE n_posts >= 3
GROUP BY symbol
HAVING COUNT(*) >= 300
ORDER BY trusted_days DESC;
```

| symbol | trusted_days | mean_human_sentiment |
| --- | --- | --- |
| BTC | 545 | -0.002414 |
| ETH | 536 | -0.039500 |
| SOL | 473 | -0.019306 |
| DOGE | 465 | -0.026289 |
| XRP | 458 | -0.027002 |
| BNB | 342 | -0.022600 |
| ADA | 312 | -0.042101 |

## Q05 | INNER JOIN: only price days with a sentiment observation

```sql
SELECT p.symbol, p.trade_date, p.close_price, s.n_posts, s.avg_score
FROM prices_daily AS p
INNER JOIN daily_sentiment AS s
  ON p.symbol = s.symbol AND p.day_no = s.day_no
WHERE s.n_posts >= 3
ORDER BY p.day_no, p.symbol
LIMIT 8;
```

| symbol | trade_date | close_price | n_posts | avg_score |
| --- | --- | --- | --- | --- |
| ADA | 2025-01-01 | 0.460096 | 4 | -0.409524 |
| BTC | 2025-01-01 | 60499.939816 | 9 | 0.188492 |
| DOGE | 2025-01-01 | 0.152984 | 7 | 0.140091 |
| ETH | 2025-01-01 | 2957.968904 | 10 | 0.015000 |
| LINK | 2025-01-01 | 14.836501 | 4 | -0.013393 |
| SOL | 2025-01-01 | 154.167603 | 3 | -0.166667 |
| XRP | 2025-01-01 | 0.609855 | 5 | 0.030000 |
| BTC | 2025-01-02 | 59725.141405 | 12 | -0.230884 |

## Q06 | LEFT JOIN: retain every valid price day, including days without posts

```sql
SELECT p.symbol, COUNT(*) AS valid_price_days,
       SUM(CASE WHEN s.symbol IS NULL THEN 1 ELSE 0 END) AS days_without_sentiment,
       SUM(CASE WHEN s.n_posts >= 3 THEN 1 ELSE 0 END) AS trusted_sentiment_days
FROM prices_daily AS p
LEFT JOIN daily_sentiment AS s
  ON p.symbol = s.symbol AND p.day_no = s.day_no
GROUP BY p.symbol
ORDER BY p.symbol;
```

| symbol | valid_price_days | days_without_sentiment | trusted_sentiment_days |
| --- | --- | --- | --- |
| ADA | 535 | 31 | 306 |
| BNB | 537 | 23 | 338 |
| BTC | 538 | 0 | 537 |
| DOGE | 538 | 8 | 460 |
| ETH | 538 | 0 | 528 |
| LINK | 537 | 40 | 251 |
| SOL | 535 | 7 | 463 |
| XRP | 542 | 10 | 454 |

## Q07 | CTE + LAG: worst one-day returns, with the prior observed close shown

```sql
WITH price_lags AS (
    SELECT symbol, trade_date, day_no, close_price, ret,
           LAG(close_price) OVER (PARTITION BY symbol ORDER BY day_no) AS previous_close,
           LAG(day_no) OVER (PARTITION BY symbol ORDER BY day_no) AS previous_day_no
    FROM prices_daily
)
SELECT symbol, trade_date, previous_close, close_price, ret
FROM price_lags
WHERE ret IS NOT NULL AND day_no = previous_day_no + 1
ORDER BY ret ASC
LIMIT 10;
```

| symbol | trade_date | previous_close | close_price | ret |
| --- | --- | --- | --- | --- |
| DOGE | 2025-11-16 | 0.147076 | 0.119575 | -0.207006 |
| DOGE | 2025-11-02 | 0.118047 | 0.096327 | -0.203334 |
| XRP | 2025-11-02 | 0.220348 | 0.186967 | -0.164276 |
| DOGE | 2025-10-29 | 0.146766 | 0.125270 | -0.158368 |
| LINK | 2026-05-20 | 24.388869 | 20.855168 | -0.156525 |
| XRP | 2025-10-31 | 0.250362 | 0.216977 | -0.143117 |
| XRP | 2025-11-03 | 0.186967 | 0.162322 | -0.141350 |
| ADA | 2025-11-01 | 0.230637 | 0.200590 | -0.139582 |
| DOGE | 2026-04-09 | 0.213896 | 0.186164 | -0.138862 |
| DOGE | 2026-06-26 | 0.159372 | 0.139493 | -0.133227 |

## Q08 | CTE + moving AVG window: trailing seven observed price rows

```sql
WITH daily_sentiment_rows AS (
    SELECT p.symbol, p.trade_date, p.day_no,
           CASE WHEN s.n_posts >= 3 THEN s.avg_score ELSE NULL END AS avg_score
    FROM prices_daily AS p
    LEFT JOIN daily_sentiment AS s
      ON p.symbol = s.symbol AND p.day_no = s.day_no
), sentiment_window AS (
    SELECT symbol, trade_date, day_no, avg_score,
           AVG(avg_score) OVER (
               PARTITION BY symbol ORDER BY day_no
               ROWS BETWEEN 6 PRECEDING AND CURRENT ROW
           ) AS avg_score_7_rows
    FROM daily_sentiment_rows
)
SELECT symbol, trade_date, avg_score, avg_score_7_rows
FROM sentiment_window
WHERE trade_date BETWEEN '2025-10-20' AND '2025-11-10'
ORDER BY symbol, day_no
LIMIT 16;
```

| symbol | trade_date | avg_score | avg_score_7_rows |
| --- | --- | --- | --- |
| ADA | 2025-10-20 | NULL | -0.165079 |
| ADA | 2025-10-21 | -0.055000 | -0.194524 |
| ADA | 2025-10-22 | -0.534524 | -0.272996 |
| ADA | 2025-10-23 | 0.330357 | -0.086389 |
| ADA | 2025-10-24 | NULL | -0.086389 |
| ADA | 2025-10-25 | NULL | -0.086389 |
| ADA | 2025-10-26 | NULL | -0.086389 |
| ADA | 2025-10-27 | -0.150000 | -0.102292 |
| ADA | 2025-10-28 | -0.464286 | -0.204613 |
| ADA | 2025-10-29 | 0.100000 | -0.045982 |
| ADA | 2025-10-30 | NULL | -0.171429 |
| ADA | 2025-10-31 | NULL | -0.171429 |
| ADA | 2025-11-01 | NULL | -0.171429 |
| ADA | 2025-11-02 | -0.359694 | -0.218495 |
| ADA | 2025-11-03 | 0.000000 | -0.180995 |
| ADA | 2025-11-04 | NULL | -0.086565 |

## Q09 | CTE + ROW_NUMBER: two most positive trusted sentiment days per coin

```sql
WITH ranked_days AS (
    SELECT symbol, trade_date, n_posts, avg_score,
           ROW_NUMBER() OVER (PARTITION BY symbol ORDER BY avg_score DESC, day_no) AS row_num
    FROM daily_sentiment
    WHERE n_posts >= 3
)
SELECT symbol, trade_date, n_posts, avg_score, row_num
FROM ranked_days
WHERE row_num <= 2
ORDER BY symbol, row_num;
```

| symbol | trade_date | n_posts | avg_score | row_num |
| --- | --- | --- | --- | --- |
| ADA | 2025-09-10 | 4 | 0.553869 | 1 |
| ADA | 2025-07-11 | 3 | 0.532143 | 2 |
| BNB | 2026-06-18 | 3 | 0.550325 | 1 |
| BNB | 2025-02-15 | 3 | 0.514286 | 2 |
| BTC | 2026-01-04 | 12 | 0.466640 | 1 |
| BTC | 2026-03-27 | 6 | 0.461310 | 2 |
| DOGE | 2026-06-02 | 4 | 0.608631 | 1 |
| DOGE | 2025-07-02 | 4 | 0.555069 | 2 |
| ETH | 2025-09-15 | 7 | 0.554592 | 1 |
| ETH | 2026-06-02 | 10 | 0.475595 | 2 |
| LINK | 2025-01-24 | 3 | 0.628385 | 1 |
| LINK | 2025-08-22 | 3 | 0.583333 | 2 |
| SOL | 2025-12-29 | 3 | 0.607143 | 1 |
| SOL | 2026-05-10 | 3 | 0.541667 | 2 |
| XRP | 2025-11-11 | 3 | 0.557143 | 1 |
| XRP | 2025-01-15 | 3 | 0.547619 | 2 |

## Q10 | Central query: trusted sentiment today, return tomorrow, NTILE quintiles

```sql
WITH trusted_days AS (
    SELECT symbol, trade_date, day_no, n_posts, avg_score
    FROM daily_sentiment
    WHERE n_posts >= 3
), lead_rows AS (
    SELECT s.symbol, s.trade_date, s.day_no, s.n_posts, s.avg_score,
           p_next.ret AS ret_next
    FROM trusted_days AS s
    INNER JOIN prices_daily AS p_today
      ON p_today.symbol = s.symbol AND p_today.day_no = s.day_no
    INNER JOIN prices_daily AS p_next
      ON p_next.symbol = s.symbol AND p_next.day_no = s.day_no + 1
    WHERE p_next.ret IS NOT NULL
), quintiles AS (
    SELECT symbol, trade_date, avg_score, ret_next,
           NTILE(5) OVER (ORDER BY avg_score) AS sentiment_quintile
    FROM lead_rows
)
SELECT sentiment_quintile, COUNT(*) AS coin_days,
       AVG(avg_score) AS mean_sentiment,
       AVG(ret_next) * 10000.0 AS mean_next_return_bps,
       AVG(CASE WHEN ret_next > 0 THEN 1.0 ELSE 0.0 END) AS up_day_share
FROM quintiles
GROUP BY sentiment_quintile
ORDER BY sentiment_quintile;
```

| sentiment_quintile | coin_days | mean_sentiment | mean_next_return_bps | up_day_share |
| --- | --- | --- | --- | --- |
| 1 | 658 | -0.341107 | -9.855749 | 0.487842 |
| 2 | 657 | -0.150720 | -38.170695 | 0.445967 |
| 3 | 657 | -0.022318 | -13.763076 | 0.482496 |
| 4 | 657 | 0.103662 | 41.921393 | 0.560122 |
| 5 | 657 | 0.293105 | 21.974856 | 0.531202 |

## Q11 | Correlation ingredients for Python: separate lead and same-day samples

```sql
WITH trusted_days AS (
    SELECT symbol, trade_date, day_no, avg_score
    FROM daily_sentiment
    WHERE n_posts >= 3
), same_day AS (
    SELECT s.avg_score AS x, p.ret AS y
    FROM trusted_days AS s
    INNER JOIN prices_daily AS p
      ON p.symbol = s.symbol AND p.day_no = s.day_no
    WHERE p.ret IS NOT NULL
), lead_day AS (
    SELECT s.avg_score AS x, p_next.ret AS y
    FROM trusted_days AS s
    INNER JOIN prices_daily AS p_today
      ON p_today.symbol = s.symbol AND p_today.day_no = s.day_no
    INNER JOIN prices_daily AS p_next
      ON p_next.symbol = s.symbol AND p_next.day_no = s.day_no + 1
    WHERE p_next.ret IS NOT NULL
)
SELECT 'lead: sentiment_t vs return_t+1' AS metric, COUNT(*) AS n,
       AVG(x) AS mean_x, AVG(y) AS mean_y, AVG(x * y) AS mean_xy,
       AVG(x * x) AS mean_x2, AVG(y * y) AS mean_y2
FROM lead_day
UNION ALL
SELECT 'same-day: sentiment_t vs return_t' AS metric, COUNT(*) AS n,
       AVG(x) AS mean_x, AVG(y) AS mean_y, AVG(x * y) AS mean_xy,
       AVG(x * x) AS mean_x2, AVG(y * y) AS mean_y2
FROM same_day;
```

| metric | n | mean_x | mean_y | mean_xy | mean_x2 | mean_y2 |
| --- | --- | --- | --- | --- | --- | --- |
| lead: sentiment_t vs return_t+1 | 3286 | -0.023572 | 0.000042 | 0.000368 | 0.051453 | 0.001140 |
| same-day: sentiment_t vs return_t | 3283 | -0.023309 | -0.000259 | 0.001965 | 0.051418 | 0.001293 |

## Q12 | Bot impact per coin: human-only versus all-post daily means

```sql
SELECT symbol, COUNT(*) AS days_with_human_posts,
       AVG(avg_score) AS mean_human_sentiment,
       AVG(avg_score_all) AS mean_all_post_sentiment,
       AVG(avg_score_all) - AVG(avg_score) AS all_minus_human
FROM daily_sentiment
GROUP BY symbol
ORDER BY symbol;
```

| symbol | days_with_human_posts | mean_human_sentiment | mean_all_post_sentiment | all_minus_human |
| --- | --- | --- | --- | --- |
| ADA | 514 | -0.042235 | 0.019511 | 0.061746 |
| BNB | 520 | -0.019436 | -0.018863 | 0.000573 |
| BTC | 546 | -0.002410 | -0.002036 | 0.000374 |
| DOGE | 538 | -0.024347 | 0.096234 | 0.120581 |
| ETH | 546 | -0.040220 | -0.041383 | -0.001163 |
| LINK | 506 | -0.011660 | -0.011587 | 0.000073 |
| SOL | 539 | -0.019378 | 0.024596 | 0.043975 |
| XRP | 536 | -0.031480 | -0.031975 | -0.000495 |

## Q13 | Same-day up/down returns by UTC half-day, human English posts only

```sql
WITH half_day AS (
    SELECT symbol, post_date,
           CASE WHEN post_hour < 12 THEN 'early_00_11' ELSE 'late_12_23' END AS utc_half,
           AVG(compound) AS mean_half_sentiment
    FROM posts_scored
    WHERE is_bot = 0 AND post_date IS NOT NULL AND post_hour IS NOT NULL
    GROUP BY symbol, post_date,
             CASE WHEN post_hour < 12 THEN 'early_00_11' ELSE 'late_12_23' END
), direction_rows AS (
    SELECT h.symbol, h.post_date, h.utc_half, h.mean_half_sentiment,
           CASE WHEN p.ret > 0 THEN 'up' WHEN p.ret < 0 THEN 'down' ELSE 'flat' END AS return_direction
    FROM half_day AS h
    INNER JOIN prices_daily AS p
      ON p.symbol = h.symbol AND p.trade_date = h.post_date
    WHERE p.ret IS NOT NULL
)
SELECT utc_half, return_direction, COUNT(*) AS coin_days,
       AVG(mean_half_sentiment) AS mean_sentiment
FROM direction_rows
GROUP BY utc_half, return_direction
ORDER BY utc_half, return_direction;
```

| utc_half | return_direction | coin_days | mean_sentiment |
| --- | --- | --- | --- |
| early_00_11 | down | 1704 | -0.024774 |
| early_00_11 | up | 1768 | -0.014100 |
| late_12_23 | down | 1908 | -0.094861 |
| late_12_23 | up | 1950 | 0.040197 |
## SQL/Pandas correlation cross-check

| metric | n | SQL correlation | Pandas correlation | absolute difference |
| --- | --- | --- | --- | --- |
| lead: sentiment_t vs return_t+1 | 3286 | 0.048486 | 0.048486 | 0.000000 |
| same-day: sentiment_t vs return_t | 3283 | 0.241568 | 0.241568 | 0.000000 |

The lead and same-day correlations use separate eligible row sets. A lead return needs a valid `ret` on day t+1; a same-day return needs a valid `ret` on day t. Both definitions match the Pandas panel's consecutive-calendar-day log returns.
