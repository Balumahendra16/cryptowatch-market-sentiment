"""Load the four tidy CSVs into SQLite and execute the ANSI-style query set."""
from pathlib import Path
import csv
import json
import math
import sqlite3
import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
DB_PATH = ROOT / "cryptowatch.sqlite"

def read_csv(name):
    with (DATA / name).open(newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))

def number(value):
    return None if value is None or str(value).strip() == "" else float(value)

def integer(value):
    return None if value is None or str(value).strip() == "" else int(float(value))

coins = read_csv("coins.csv")
prices = read_csv("prices_daily.csv")
sentiment = read_csv("daily_sentiment.csv")
posts = read_csv("posts_scored.csv")

if DB_PATH.exists():
    DB_PATH.unlink()
connection = sqlite3.connect(DB_PATH)
connection.execute("PRAGMA foreign_keys = ON")
connection.executescript((ROOT / "schema.sql").read_text(encoding="utf-8"))
connection.executemany("INSERT INTO coins(symbol,name,category) VALUES (?,?,?)",
                       [(r["symbol"], r["name"], r["category"]) for r in coins])
connection.executemany(
    "INSERT INTO prices_daily(symbol,trade_date,day_no,open_price,high_price,low_price,close_price,volume_usd,ret) VALUES (?,?,?,?,?,?,?,?,?)",
    [(r["symbol"], r["trade_date"], int(r["day_no"]), number(r["open"]), number(r["high"]),
      number(r["low"]), number(r["close"]), number(r["volume_usd"]), number(r["ret"])) for r in prices])
connection.executemany(
    "INSERT INTO daily_sentiment(symbol,trade_date,day_no,n_posts,avg_score,pos_share,neg_share,n_posts_all,avg_score_all) VALUES (?,?,?,?,?,?,?,?,?)",
    [(r["symbol"], r["trade_date"], int(r["day_no"]), int(r["n_posts"]), number(r["avg_score"]),
      number(r["pos_share"]), number(r["neg_share"]), int(r["n_posts_all"]), number(r["avg_score_all"])) for r in sentiment])
connection.executemany(
    "INSERT INTO posts_scored(post_id,symbol,post_date,post_hour,source,is_bot,raw_score,compound,sentiment_label) VALUES (?,?,?,?,?,?,?,?,?)",
    [(r["post_id"], r["symbol"], r["post_date"] or None, integer(r["post_hour"]), r["source"],
      int(str(r["is_bot"]).strip().lower() in ("true", "1", "yes")), number(r["raw_score"]),
      number(r["compound"]), r["label"]) for r in posts])
connection.commit()

row_counts = {table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
              for table in ("coins", "prices_daily", "daily_sentiment", "posts_scored")}
expected_counts = {"coins": len(coins), "prices_daily": len(prices),
                   "daily_sentiment": len(sentiment), "posts_scored": len(posts)}
assert row_counts == expected_counts
foreign_key_errors = connection.execute("PRAGMA foreign_key_check").fetchall()
assert not foreign_key_errors, foreign_key_errors

def parse_queries(text):
    queries = []
    title = None
    lines = []
    for line in text.splitlines():
        if line.startswith("-- Q"):
            if title is not None:
                queries.append((title, "\n".join(lines).strip().rstrip(";")))
            title, lines = line[3:].strip(), []
        elif title is not None and not line.strip().startswith("--"):
            lines.append(line)
    if title is not None:
        queries.append((title, "\n".join(lines).strip().rstrip(";")))
    return queries

def markdown_table(headers, rows):
    def show(value):
        if value is None:
            return "NULL"
        if isinstance(value, float):
            return f"{value:.6f}" if math.isfinite(value) else "NULL"
        return str(value)
    header = "| " + " | ".join(map(str, headers)) + " |"
    rule = "| " + " | ".join("---" for _ in headers) + " |"
    body = ["| " + " | ".join(show(v) for v in row) + " |" for row in rows]
    return "\n".join([header, rule, *body])

query_results = []
q11_rows = None
for title, query in parse_queries((ROOT / "queries.sql").read_text(encoding="utf-8")):
    cursor = connection.execute(query)
    rows = cursor.fetchall()
    headers = [d[0] for d in cursor.description or []]
    query_results.append(f"## {title}\n\n```sql\n{query};\n```\n\n{markdown_table(headers, rows)}\n")
    if title.startswith("Q11"):
        q11_rows = {row[0]: row for row in rows}
print("SQLite row counts:", row_counts)
print("Foreign key violations:", len(foreign_key_errors))
for block in query_results:
    print(block.split("\n", 2)[0], block.splitlines()[-1])

# Cross-check SQL correlation ingredients against Pandas using identical rows.
prices_df = pd.read_csv(DATA / "prices_daily.csv")
sent_df = pd.read_csv(DATA / "daily_sentiment.csv")
trusted = sent_df.loc[sent_df.n_posts.ge(3), ["symbol", "day_no", "avg_score"]].copy()
same = trusted.merge(prices_df[["symbol", "day_no", "ret"]], on=["symbol", "day_no"], how="inner").dropna(subset=["ret"])
next_returns = prices_df[["symbol", "day_no", "ret"]].copy()
next_returns["day_no"] -= 1
next_returns = next_returns.rename(columns={"ret": "ret_next"})
lead = trusted.merge(next_returns, on=["symbol", "day_no"], how="inner").dropna(subset=["ret_next"])
pandas_corrs = {"lead: sentiment_t vs return_t+1": (len(lead), float(lead.avg_score.corr(lead.ret_next))),
                "same-day: sentiment_t vs return_t": (len(same), float(same.avg_score.corr(same.ret)))}
def ingredients_corr(row):
    n, mean_x, mean_y, mean_xy, mean_x2, mean_y2 = row[1:]
    covariance = mean_xy - mean_x * mean_y
    variance_x = mean_x2 - mean_x * mean_x
    variance_y = mean_y2 - mean_y * mean_y
    return covariance / math.sqrt(variance_x * variance_y)

sql_corrs = {name: (int(row[1]), ingredients_corr(row)) for name, row in q11_rows.items()}
crosscheck_rows = []
for name in pandas_corrs:
    pandas_n, pandas_r = pandas_corrs[name]
    sql_n, sql_r = sql_corrs[name]
    assert pandas_n == sql_n
    assert abs(pandas_r - sql_r) < 1e-10
    crosscheck_rows.append((name, sql_n, sql_r, pandas_r, abs(pandas_r - sql_r)))
crosscheck = markdown_table(["metric", "n", "SQL correlation", "Pandas correlation", "absolute difference"], crosscheck_rows)
crosscheck_text = "## SQL/Pandas correlation cross-check\n\n" + crosscheck + "\n\nThe lead and same-day correlations use separate eligible row sets. A lead return needs a valid `ret` on day t+1; a same-day return needs a valid `ret` on day t. Both definitions match the Pandas panel's consecutive-calendar-day log returns.\n"
(ROOT / "query_results.md").write_text("# Executed SQL queries and actual SQLite outputs\n\n" + "\n".join(query_results) + crosscheck_text, encoding="utf-8")
(ROOT / "row_counts.json").write_text(json.dumps({"row_counts": row_counts, "foreign_key_violations": len(foreign_key_errors),
    "pandas_correlations": pandas_corrs, "sql_correlations": sql_corrs}, indent=2), encoding="utf-8")
print("Pandas/SQL correlation cross-check:", {k: {"n": pandas_corrs[k][0], "pandas": pandas_corrs[k][1], "sql": sql_corrs[k][1]} for k in pandas_corrs})
print("Wrote query_results.md and row_counts.json")
connection.close()
