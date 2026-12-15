-- Q00 | Explicit SELECT COUNT(*) row counts for all loaded tables
SELECT 'coins' AS table_name, COUNT(*) AS row_count FROM coins
UNION ALL
SELECT 'prices_daily' AS table_name, COUNT(*) AS row_count FROM prices_daily
UNION ALL
SELECT 'daily_sentiment' AS table_name, COUNT(*) AS row_count FROM daily_sentiment
UNION ALL
SELECT 'posts_scored' AS table_name, COUNT(*) AS row_count FROM posts_scored;

-- Q01 | Filter, alias, order and limit
SELECT symbol, trade_date AS date_utc, close_price AS close_usd, ret AS log_return
FROM prices_daily
WHERE symbol = 'BTC'
ORDER BY day_no DESC
LIMIT 5;

-- Q02 | Distinct sources
SELECT DISTINCT source AS post_source
FROM posts_scored
ORDER BY post_source;

-- Q03 | Source-level post, bot and sentiment aggregates
SELECT source AS post_source, COUNT(*) AS post_rows,
       AVG(CASE WHEN is_bot = 1 THEN 1.0 ELSE 0.0 END) AS bot_share,
       AVG(compound) AS mean_compound
FROM posts_scored
GROUP BY source
ORDER BY post_rows DESC;

-- Q04 | Coins with at least 300 trusted sentiment days
SELECT symbol, COUNT(*) AS trusted_days, AVG(avg_score) AS mean_human_sentiment
FROM daily_sentiment
WHERE n_posts >= 3
GROUP BY symbol
HAVING COUNT(*) >= 300
ORDER BY trusted_days DESC;

-- Q05 | INNER JOIN: only price days with a sentiment observation
SELECT p.symbol, p.trade_date, p.close_price, s.n_posts, s.avg_score
FROM prices_daily AS p
INNER JOIN daily_sentiment AS s
  ON p.symbol = s.symbol AND p.day_no = s.day_no
WHERE s.n_posts >= 3
ORDER BY p.day_no, p.symbol
LIMIT 8;

-- Q06 | LEFT JOIN: retain every valid price day, including days without posts
SELECT p.symbol, COUNT(*) AS valid_price_days,
       SUM(CASE WHEN s.symbol IS NULL THEN 1 ELSE 0 END) AS days_without_sentiment,
       SUM(CASE WHEN s.n_posts >= 3 THEN 1 ELSE 0 END) AS trusted_sentiment_days
FROM prices_daily AS p
LEFT JOIN daily_sentiment AS s
  ON p.symbol = s.symbol AND p.day_no = s.day_no
GROUP BY p.symbol
ORDER BY p.symbol;

-- Q07 | CTE + LAG: worst one-day returns, with the prior observed close shown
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

-- Q08 | CTE + moving AVG window: trailing seven observed price rows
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

-- Q09 | CTE + ROW_NUMBER: two most positive trusted sentiment days per coin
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

-- Q10 | Central query: trusted sentiment today, return tomorrow, NTILE quintiles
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

-- Q11 | Correlation ingredients for Python: separate lead and same-day samples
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

-- Q12 | Bot impact per coin: human-only versus all-post daily means
SELECT symbol, COUNT(*) AS days_with_human_posts,
       AVG(avg_score) AS mean_human_sentiment,
       AVG(avg_score_all) AS mean_all_post_sentiment,
       AVG(avg_score_all) - AVG(avg_score) AS all_minus_human
FROM daily_sentiment
GROUP BY symbol
ORDER BY symbol;

-- Q13 | Same-day up/down returns by UTC half-day, human English posts only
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
