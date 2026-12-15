-- CryptoWatch SQLite/MySQL-compatible schema.
-- `ret` is computed in Pandas with a consecutive-calendar-day guard so SQL can
-- use day_no + 1 and does not depend on dialect-specific date/math functions.
DROP TABLE IF EXISTS posts_scored;
DROP TABLE IF EXISTS daily_sentiment;
DROP TABLE IF EXISTS prices_daily;
DROP TABLE IF EXISTS coins;

CREATE TABLE coins (
    symbol VARCHAR(12) NOT NULL PRIMARY KEY,
    name VARCHAR(40) NOT NULL,
    category VARCHAR(40) NOT NULL
);

CREATE TABLE prices_daily (
    symbol VARCHAR(12) NOT NULL,
    trade_date CHAR(10) NOT NULL,
    day_no INTEGER NOT NULL,
    open_price DOUBLE NOT NULL,
    high_price DOUBLE NOT NULL,
    low_price DOUBLE NOT NULL,
    close_price DOUBLE NOT NULL,
    volume_usd DOUBLE,
    ret DOUBLE,
    PRIMARY KEY (symbol, day_no),
    UNIQUE (symbol, trade_date),
    FOREIGN KEY (symbol) REFERENCES coins(symbol)
);

CREATE TABLE daily_sentiment (
    symbol VARCHAR(12) NOT NULL,
    trade_date CHAR(10) NOT NULL,
    day_no INTEGER NOT NULL,
    n_posts INTEGER NOT NULL,
    avg_score DOUBLE NOT NULL,
    pos_share DOUBLE NOT NULL,
    neg_share DOUBLE NOT NULL,
    n_posts_all INTEGER NOT NULL,
    avg_score_all DOUBLE NOT NULL,
    PRIMARY KEY (symbol, day_no),
    UNIQUE (symbol, trade_date),
    FOREIGN KEY (symbol) REFERENCES coins(symbol)
);

CREATE TABLE posts_scored (
    post_id VARCHAR(24) NOT NULL,
    symbol VARCHAR(12) NOT NULL,
    post_date CHAR(10),
    post_hour INTEGER,
    source VARCHAR(24) NOT NULL,
    is_bot INTEGER NOT NULL CHECK (is_bot IN (0, 1)),
    raw_score DOUBLE NOT NULL,
    compound DOUBLE NOT NULL,
    sentiment_label VARCHAR(12) NOT NULL,
    PRIMARY KEY (post_id, symbol),
    FOREIGN KEY (symbol) REFERENCES coins(symbol)
);
