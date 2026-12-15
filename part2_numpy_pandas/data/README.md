# CryptoWatch - Dataset README

## 1. Read this first: the data is synthetic

Every file in this folder is **synthetic**. It was produced by a seeded random-number generator (seed 42) that is held by the program team, so every student receives exactly the same files.
The coin names (Bitcoin, Ethereum...) are real, but the prices, volumes, posts, authors and engagement numbers are simulated. **Nothing here is real market history, and no finding from this data may be presented as a finding about the real crypto market.** Nothing in this project is investment or financial advice.

"Real-time" in the project title means a **frozen snapshot**: the files cover 1 January 2025 to 30 June 2026 (546 calendar days) as if the desk had exported everything on 1 July 2026. Nothing is downloaded at build time or run time, and nothing is updated while you work.

## 2. Files

| File | Rows | What it is |
|---|---:|---|
| `prices_daily.csv` | 4,341 | Daily open/high/low/close/volume for 8 coins, deliberately messy |
| `posts.csv` | 33,904 | Social / news posts that mention coins, deliberately messy |
| `sentiment_lexicon.csv` | 67 | Starter lexicon `word,score` (scores -3..+3). You extend it |
| `modifiers.csv` | 10 | Negators, intensifiers and dampeners `word,type,factor` |
| `coins.csv` | 8 | Reference table `symbol,name,category` |

Total size is about 4 MB. Read every file with `pd.read_csv(...)`; the Problem Statement says which Part may use which functions.

## 3. Data dictionary

### `prices_daily.csv`
| Column | Type as stored | Meaning / known problems |
|---|---|---|
| `date` | text | Day, UTC. Mostly `YYYY-MM-DD`; a small share are `YYYY/MM/DD` |
| `symbol` | text | Ticker. Messy: `BTC`, `btc`, ` BTC `, `Btc`, `BTC-USD` all mean Bitcoin |
| `open`, `high`, `low`, `close` | float | Prices in USD (synthetic). See section 4 |
| `volume_usd` | float | Traded value in USD. A few blanks; some zeros |

### `posts.csv`
| Column | Type as stored | Meaning / known problems |
|---|---|---|
| `post_id` | text | `P000001`... Some ids appear more than once |
| `timestamp_utc` | text | Mostly `YYYY-MM-DD HH:MM:SS`; a small share are ISO `YYYY-MM-DDTHH:MM:SSZ`; a handful are blank |
| `source` | text | `twitter`, `reddit`, `news`, `telegram`, with casing and whitespace problems (`Twitter`, `NEWS`, ` reddit `) |
| `author_handle` | text | Account name |
| `followers` | int | Follower count |
| `account_age_days` | int | Age of the account in days |
| `coin_mentions` | text | Coins the post is about: `BTC`, `$eth`, `sol,BTC`, `ADA;doge`... Blank = general market post |
| `text` | text | The post |
| `engagement` | text | Likes + shares, as a number, a blank (a few percent), or abbreviated text such as `1.2K` (= 1,200) for a small share of posts |
| `language` | text | `en`, `es`, `pt`, `hi`, with `EN` casing and blanks; the tag is not always right |

### `sentiment_lexicon.csv`, `modifiers.csv`, `coins.csv`
* Lexicon: 33 positive and 34 negative words, scores between -3 and +3, e.g. `bullish,2`, `crash,-3`.
* Modifiers: negators (`not`, `never`, `no`, `hardly`; factor -1), intensifiers (`very` 1.5, `extremely` 2.0, `really` 1.3, `super` 1.5), dampeners (`slightly` 0.5, `somewhat` 0.7).
* Coins: `BTC, ETH, SOL, BNB, XRP, ADA, DOGE, LINK` with a name and a category.

## 4. What is messy (finding and handling it is part of the work)

| File | What to look for |
|---|---|
| prices | duplicate rows (identical, or the same `symbol` and `date` with a different volume); prices quoted in the wrong unit; `high` below `low`; a price feed that freezes (repeated prices, zero volume); missing days, including a multi-day outage; blank volumes; inconsistent symbol spelling and two date formats |
| posts | repeated `post_id`s; near-identical copy-pasted posts from different accounts a few minutes apart; blank or differently formatted timestamps; inconsistent `source`, `language` and `coin_mentions` spelling and separators; blank or abbreviated engagement; posts in other languages that an English word list cannot score; accounts that look automated; crypto slang and emoji that the starter lexicon does not know |

The cleaning rules and thresholds you must use are in the Problem Statement ("Conventions you must use"). The counts you obtain are yours to report: they are not listed here.

## 5. How the text was built

Posts are assembled from short sentence templates filled with words, so that a word-list scorer has something to find. Real social text is far messier (sarcasm, misspellings, long threads), so a scorer on real posts would be less accurate than on this data.

## 6. Using real data instead (for later)

To swap in real data keep the column names and formats above. Expect different messiness, real bots, many languages and a different (probably much weaker or even absent) relationship, and re-check every cleaning rule before trusting any number.

## 7. Optional stretch: what "real-time" would mean (described only, nothing here is executed)

The snapshot could be replaced by live data without any account or key, using free public market-data endpoints. For prices, an exchange's public candle endpoint (for example the Coinbase Exchange public `products/BTC-USD/candles` endpoint with `granularity=86400`) returns one row per day with time, low, high, open, close and volume; those would be reshaped into the `prices_daily.csv` columns (note that the column order differs from ours). For text, public RSS feeds of crypto news headlines could play the role of the `news` source. A real feed would add rate limits, outages, a different definition of "day" and timestamps in several formats, so the cleaning in Parts 1 and 2 would have to be re-checked. **Check the provider's current documentation and terms before relying on any endpoint; this README does not guarantee that any of them is available.** Social posts from major platforms generally require keys and agreements, so they are not part of this stretch.
