# %% [markdown]
# # CryptoWatch Part 1 — Python foundations
# This notebook-compatible script uses Pandas only to read text CSVs and convert
# them to lists of dictionaries. All cleaning, lookups, counts and scoring below
# use Python's standard library. The source data is a frozen synthetic snapshot.
# Run with the working directory set to this Part's folder; all inputs are in data/.

# %%
from pathlib import Path
from datetime import date, datetime, timedelta
from collections import Counter, defaultdict
from statistics import median
import json
import math
import random
import re
import pandas as pd

ROOT = Path.cwd()
if not (ROOT / "data").exists() and (ROOT / "part1_python_foundations" / "data").exists():
    ROOT = ROOT / "part1_python_foundations"
DATA = ROOT / "data"
START_DAY = date(2025, 1, 1)
END_DAY = date(2026, 6, 30)
SEED = 42
random.seed(SEED)
UNIT_RATIO = 20.0
MIN_SCALE_RATIO, MAX_SCALE_RATIO = 0.3, 3.0
STALE_VOLUME = 0.0
BOT_AGE_DAYS, BOT_FOLLOWERS = 60, 150
TRUSTED_MIN_POSTS = 3
START_TIME = datetime.now().astimezone().isoformat(timespec="seconds")
FILES = ["coins.csv", "prices_daily.csv", "posts.csv", "sentiment_lexicon.csv", "modifiers.csv"]
print(f"CryptoWatch Part 1 | files={FILES} | dates={START_DAY}..{END_DAY} | seed={SEED} | started={START_TIME}")

# %% [markdown]
# ## Load tables and build lookup dictionaries
# Read every field as text so blanks remain explicit. `load_table` is reusable,
# has a default row limit and returns ordinary dictionaries for later steps.

# %%
def load_table(path, name, max_rows=None):
    frame = pd.read_csv(path, dtype=str, keep_default_na=False, nrows=max_rows)
    records = frame.to_dict("records")
    print(f"{name}: {len(records):,} rows")
    return records

coins = load_table(DATA / "coins.csv", "coins")
price_raw = load_table(DATA / "prices_daily.csv", "prices_daily")
posts_raw = load_table(DATA / "posts.csv", "posts")
lex_raw = load_table(DATA / "sentiment_lexicon.csv", "sentiment_lexicon")
mods_raw = load_table(DATA / "modifiers.csv", "modifiers")
coin_names = {r["symbol"].strip().upper(): r["name"].strip() for r in coins}
coin_categories = {r["symbol"].strip().upper(): r["category"].strip() for r in coins}
lexicon = {r["word"].strip().lower(): float(r["score"]) for r in lex_raw}
modifiers = {r["word"].strip().lower(): (r["type"].strip().lower(), float(r["factor"])) for r in mods_raw}
valid_symbols = set(coin_names)

# %% [markdown]
# ## Price cleaning
# Decisions: symbols are stripped, upper-cased and lose a trailing `-USD`; the
# two documented calendar formats are accepted. The last row in file order wins
# for duplicate coin-days. Blank volume stays unknown (None), because missing is
# not evidence of zero trading. Unit fixes rescale OHLC together so candle shape
# remains coherent. Upside-down highs/lows are swapped. Rows with a repeated
# close or zero volume are treated as frozen/stale and removed.

# %%
def normalise_symbol(value):
    return value.strip().upper().removesuffix("-USD")

def parse_day(value):
    value = value.strip()
    for fmt in ("%Y-%m-%d", "%Y/%m/%d"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            pass
    return None

def parse_number(value):
    if value is None or str(value).strip() == "":
        return None
    try:
        number = float(value)
        if math.isfinite(number):
            return number
    except (TypeError, ValueError):
        pass
    return None

price_counts = Counter()
price_parse_failures = Counter()
price_by_key = {}
for row in price_raw:
    item = dict(row)
    item["symbol"] = normalise_symbol(row.get("symbol", ""))
    item["date"] = parse_day(row.get("date", ""))
    if item["symbol"] not in valid_symbols:
        price_parse_failures["symbol"] += 1
        continue
    if item["date"] is None:
        price_parse_failures["date"] += 1
        continue
    bad = False
    for field in ("open", "high", "low", "close"):
        item[field] = parse_number(row.get(field, ""))
        if item[field] is None:
            price_parse_failures[field] += 1
            bad = True
    volume_text = row.get("volume_usd", "").strip()
    item["volume_usd"] = parse_number(volume_text)
    if not volume_text:
        price_counts["blank_volume_unknown"] += 1
    elif item["volume_usd"] is None:
        price_parse_failures["volume_usd"] += 1
        item["volume_usd"] = None
    if bad:
        price_counts["dropped_missing_ohlc"] += 1
        continue
    key = (item["symbol"], item["date"])
    if key in price_by_key:
        price_counts["duplicate_price_rows_removed"] += 1
    price_by_key[key] = item
price_records = list(price_by_key.values())
medians = {s: median([r["close"] for r in price_records if r["symbol"] == s]) for s in valid_symbols}
kept_units = []
for row in price_records:
    ratio = row["close"] / medians[row["symbol"]]
    if ratio > UNIT_RATIO or ratio < 1 / UNIT_RATIO:
        price_counts["unit_errors_detected"] += 1
        options = (100.0, 1000.0) if ratio > 1 else (0.01, 0.001)
        fix = None
        for factor in options:
            candidate = row["close"] / factor if ratio > 1 else row["close"] / factor
            if MIN_SCALE_RATIO <= candidate / medians[row["symbol"]] <= MAX_SCALE_RATIO:
                fix = factor
                break
        if fix is None:
            price_counts["unit_rows_dropped"] += 1
            continue
        for field in ("open", "high", "low", "close"):
            row[field] /= fix
        price_counts["unit_rows_fixed"] += 1
    if row["high"] < row["low"]:
        row["high"], row["low"] = row["low"], row["high"]
        price_counts["high_low_swaps"] += 1
    kept_units.append(row)
price_records = sorted(kept_units, key=lambda r: (r["symbol"], r["date"]))
clean_prices = []
previous_close = {}
for row in price_records:
    prev = previous_close.get(row["symbol"])
    if (prev is not None and row["close"] == prev) or row["volume_usd"] == STALE_VOLUME:
        price_counts["stale_rows_removed"] += 1
        previous_close[row["symbol"]] = row["close"]
        continue
    clean_prices.append(row)
    previous_close[row["symbol"]] = row["close"]
price_counts["clean_rows"] = len(clean_prices)
print("Price cleaning counts:", dict(price_counts))
print("Price parse failures by field:", dict(price_parse_failures))

# %% [markdown]
# ## Missing days with sets
# A set difference makes outages explicit; the nested summary keeps each coin's
# totals and longest missing run together. The all-coin intersection counts days
# where every coin has a valid cleaned close.

# %%
expected_days = set(START_DAY + timedelta(days=i) for i in range((END_DAY - START_DAY).days + 1))
price_days = {s: {r["date"] for r in clean_prices if r["symbol"] == s} for s in valid_symbols}
missing_summary = {}
for symbol in sorted(valid_symbols):
    missing = expected_days - price_days[symbol]
    ordered = sorted(missing)
    i = 0
    longest = 0
    while i < len(ordered):
        run = 1
        while i + run < len(ordered) and ordered[i + run] == ordered[i] + timedelta(days=run):
            run += 1
        longest = max(longest, run)
        i += run
    missing_summary[symbol] = {"missing_days": len(missing), "longest_missing_run": longest}
all_coin_days = set.intersection(*(price_days[s] for s in sorted(valid_symbols)))
print("Missing days / longest run:", missing_summary)
print("Days with all eight coins valid:", len(all_coin_days))

# %% [markdown]
# ## Post cleaning and bot inspection
# Post IDs keep their first row. Near-duplicates are identified after sorting
# valid timestamps and compare the normalised text plus the sorted coin set;
# blank timestamps cannot establish a time-window duplicate and are retained
# unless their ID repeats. Engagement blanks remain unknown; `1.2K` is parsed as
# 1,200. English is an explicit cleaned tag filter, not language detection.

# %%
def parse_timestamp(value):
    value = (value or "").strip()
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M:%S"):
            try:
                return datetime.strptime(value, fmt)
            except ValueError:
                pass
    return None

def parse_engagement(value):
    value = (value or "").strip().replace(",", "")
    if not value:
        return None
    match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*([KMB])?", value, re.I)
    if not match:
        return None
    suffix = (match.group(2) or "").upper()
    scale = {"": 1, "K": 1_000, "M": 1_000_000, "B": 1_000_000_000}[suffix]
    return float(match.group(1)) * scale

def parse_mentions(value):
    found = set()
    for token in re.split(r"[,;]", value or ""):
        symbol = token.strip().upper().lstrip("$").strip()
        symbol = symbol.removesuffix("-USD")
        if symbol in valid_symbols:
            found.add(symbol)
    return sorted(found)

post_counts = Counter()
post_parse_failures = Counter()
seen_ids = set()
posts = []
for index, row in enumerate(posts_raw):
    post_id = row.get("post_id", "").strip()
    if post_id in seen_ids:
        post_counts["exact_duplicate_ids_removed"] += 1
        continue
    seen_ids.add(post_id)
    item = dict(row)
    item["_index"] = index
    item["post_id"] = post_id
    item["timestamp"] = parse_timestamp(row.get("timestamp_utc", ""))
    if item["timestamp"] is None:
        post_parse_failures["timestamp_utc"] += 1
    for field in ("followers", "account_age_days"):
        try:
            item[field + "_int"] = int(row.get(field, ""))
        except (TypeError, ValueError):
            item[field + "_int"] = None
            post_parse_failures[field] += 1
    item["engagement_value"] = parse_engagement(row.get("engagement", ""))
    if not row.get("engagement", "").strip():
        post_counts["blank_engagement_unknown"] += 1
    elif item["engagement_value"] is None:
        post_parse_failures["engagement"] += 1
    item["source_clean"] = row.get("source", "").strip().lower()
    item["language_clean"] = row.get("language", "").strip().lower()
    item["mentions"] = parse_mentions(row.get("coin_mentions", ""))
    item["text_normalised"] = " ".join(row.get("text", "").lower().split())
    item["bot_like"] = (item["account_age_days_int"] is not None and item["followers_int"] is not None
                        and item["account_age_days_int"] < BOT_AGE_DAYS and item["followers_int"] < BOT_FOLLOWERS)
    posts.append(item)
signature_last_time = {}
near_drop_ids = set()
for item in sorted((p for p in posts if p["timestamp"] is not None), key=lambda p: (p["timestamp"], p["_index"])):
    signature = (item["text_normalised"], tuple(item["mentions"]))
    prior = signature_last_time.get(signature)
    if prior is not None and item["timestamp"] - prior <= timedelta(minutes=15):
        near_drop_ids.add(item["post_id"])
    signature_last_time[signature] = item["timestamp"]
posts = [p for p in posts if p["post_id"] not in near_drop_ids]
post_counts["near_duplicate_posts_removed"] = len(near_drop_ids)
post_counts["posts_after_dedup"] = len(posts)
post_counts["bot_like_posts"] = sum(p["bot_like"] for p in posts)
post_counts["english_posts"] = sum(p["language_clean"] == "en" for p in posts)
print("Post cleaning counts:", dict(post_counts))
print("Post parse failures by field:", dict(post_parse_failures))
bot_posts = [p for p in posts if p["bot_like"]]
bot_handles = Counter(p["author_handle"].strip().lower() for p in bot_posts)
bot_texts = Counter(p["text_normalised"] for p in bot_posts)
bot_coins = Counter(s for p in bot_posts for s in p["mentions"])
print("Most active flagged handles:", bot_handles.most_common(8))
print("Most common flagged texts:", bot_texts.most_common(8))
print("Coins targeted by flagged accounts:", bot_coins.most_common())

# %% [markdown]
# ## Transparent lexicon scorer and extension
# Every matched word contributes its lexicon score; an immediately preceding
# intensifier/dampener multiplies it, while any negator among the previous two
# tokens flips the sign. The compound score is bounded to (-1, 1). This simple
# rule misses sarcasm and context, so it is an auditable index rather than a
# claim about a writer's true intent.

# %%
TOKEN_RE = re.compile(r"[^\W_]+(?:['’][^\W_]+)?|[^\w\s]", re.UNICODE)
def tokenize(text):
    return [token.lower().replace("’", "'") for token in TOKEN_RE.findall(text or "")]

def score_text(text, lexicon, modifiers):
    tokens = tokenize(text)
    total = 0.0
    hits = 0
    for i, token in enumerate(tokens):
        if token in lexicon:
            value = lexicon[token]
            hits += 1
            if i > 0 and tokens[i - 1] in modifiers:
                modifier_type, factor = modifiers[tokens[i - 1]]
                if modifier_type in ("intensifier", "dampener"):
                    value *= factor
            previous = tokens[max(0, i - 2):i]
            if any(t in modifiers and modifiers[t][0] == "negator" for t in previous):
                value *= -1
            total += value
    return total, hits

def label_from_total(total):
    if total >= 1:
        return "positive"
    elif total <= -1:
        return "negative"
    else:
        return "neutral"

def compound_from_total(total):
    return total / (abs(total) + 3.0)

hand_tests = [
    ("amazing", "positive"), ("awesome", "positive"), ("crash", "negative"),
    ("not bullish", "negative"), ("very good", "positive"), ("slightly bad", "neutral"),
    ("no gain", "negative"), ("extremely crash", "negative"), ("", "neutral"), ("very", "neutral"),
    ("blorptastic", "neutral"),
]
for sentence, expected in hand_tests:
    total, hits = score_text(sentence, lexicon, modifiers)
    assert label_from_total(total) == expected, (sentence, total, hits, expected)
assert score_text("blorptastic", lexicon, modifiers)[1] == 0
print(f"Hand-written scorer tests passed: {len(hand_tests)}")

# %%
english_posts = [p for p in posts if p["language_clean"] == "en"]
stop_words = set("a an and are as at be been but by can for from have i in is it its of on or our that the their this to was we with you your what wallet use now do has has been seeing market coin price very today also all about signals call volume trading me going guaranteed 100x join group t gem staking fees new anyone know apy thinking month network".split())
coin_tokens = {token.lower() for token in valid_symbols}
coin_tokens.update(name.lower() for name in coin_names.values())
unknown = Counter()
for p in english_posts:
    total, hits = score_text(p["text"], lexicon, modifiers)
    if hits == 0:
        unknown.update(t for t in tokenize(p["text"]) if t not in lexicon and t not in modifiers
                       and t not in stop_words and t not in coin_tokens and (t.isalnum() or not t.isascii()))
unknown_top = unknown.most_common(80)
print("Frequent unknown tokens in zero-hit English posts:", unknown_top)
extension = {"moon": 2.0, "ath": 2.0, "hodling": 1.0, "liquidated": -2.0,
             "bagholder": -2.0, "lfg": 2.0, "mooning": 2.0, "ngmi": -2.0,
             "pumping": 1.0, "dumping": -2.0, "wagmi": 2.0, "rugged": -3.0,
             "fud": -1.0, "rekt": -2.0, "capitulation": -2.0, "🚀": 2.0}
extended_lexicon = dict(lexicon)
extended_lexicon.update(extension)
extension_counts = {word: unknown[word] for word in extension}
print("Selected slang/emoji frequencies from the zero-hit Counter:", extension_counts)
starter_hits = 0
extended_hits = 0
label_counts = Counter()
for p in english_posts:
    starter_total, starter_n = score_text(p["text"], lexicon, modifiers)
    extended_total, extended_n = score_text(p["text"], extended_lexicon, modifiers)
    starter_hits += starter_n > 0
    extended_hits += extended_n > 0
    p["raw_score"], p["lexicon_hits"] = extended_total, extended_n
    p["compound"] = compound_from_total(extended_total)
    p["label"] = label_from_total(extended_total)
    label_counts[p["label"]] += 1
print(f"English scorer coverage: starter={starter_hits/len(english_posts):.1%}, extended={extended_hits/len(english_posts):.1%}")
print("English post labels (extended):", dict(label_counts))

# %% [markdown]
# ## Data structures, control flow and refactoring
# A list of dictionaries holds mutable cleaned rows; a tuple is a compact,
# immutable post/date/coin/score key. Sets suit membership and intersection/
# difference; `Counter` with slicing finds top contributors; a nested dictionary
# naturally represents source → label → count. The loop examples below show
# character iteration, indexed `range`, and a `while` loop whose `continue` skips
# spaces and whose `break` stops at a punctuation boundary. Parsing and scoring
# were repeated in several places, so reusable `parse_number`, `parse_mentions`
# and `score_text` functions keep rules consistent and easier to revise.

# %%
sample_text = "Mood, then price!"
characters = []
for ch in sample_text:
    characters.append(ch)
indexed_first = [sample_text[i] for i in range(min(5, len(sample_text)))]
word_chars = []
i = 0
while i < len(sample_text):
    if sample_text[i].isspace():
        i += 1
        continue
    if sample_text[i] in "!?":
        break
    word_chars.append(sample_text[i])
    i += 1
print("Loop examples:", characters[:8], indexed_first, "".join(word_chars))
scope_demo_value = "global"
def show_scope():
    local_only = "local value"
    scope_demo_value = "shadowed inside function"
    return local_only, scope_demo_value
local_result, shadow_result = show_scope()
assert scope_demo_value == "global" and "local_only" not in globals()
print("Scope example:", local_result, shadow_result, scope_demo_value)
post_keys = [(p["post_id"], p["timestamp"].date() if p["timestamp"] else None,
              tuple(p["mentions"]), p.get("compound")) for p in english_posts]
source_label_counts = defaultdict(Counter)
for p in english_posts:
    source_label_counts[p["source_clean"]][p["label"]] += 1
post_coin_sets = {p["post_id"]: set(p["mentions"]) for p in english_posts}
print("Example tuple:", post_keys[0] if post_keys else None)
print("Example set difference:", post_coin_sets.get(english_posts[0]["post_id"], set()) - post_coin_sets.get(english_posts[1]["post_id"], set()))
print("Top English authors:", Counter(p["author_handle"].strip().lower() for p in english_posts).most_common()[:5])
print("Nested source → label counts:", {source: dict(counts) for source, counts in source_label_counts.items()})

# %% [markdown]
# ## Summary and reproducibility
# The source rows are never modified in place; all thresholds are named near the
# top, and a fixed seed is declared for later resampling work. Every parse
# failure and cleaning decision is counted. The hand trace for `not very bullish`
# is: tokens are `not`, `very`, `bullish`; bullish contributes +2, `very` scales
# it to +3, and `not` lies within the previous two tokens so the contribution is
# -3; one lexicon hit gives compound -0.5 and the negative label.

# %%
trace_total, trace_hits = score_text("not very bullish", lexicon, modifiers)
price_report = dict(price_counts)
price_report.update({f"parse_fail_{k}": v for k, v in price_parse_failures.items()})
price_report["valid_calendar_days_all_coins"] = len(all_coin_days)
post_report = dict(post_counts)
post_report.update({f"parse_fail_{k}": v for k, v in post_parse_failures.items()})
post_report["english_scored"] = len(english_posts)
post_report["english_starter_hit_posts"] = starter_hits
post_report["english_extended_hit_posts"] = extended_hits
post_report["positive_posts"] = label_counts["positive"]
post_report["neutral_posts"] = label_counts["neutral"]
post_report["negative_posts"] = label_counts["negative"]
report = {"price": price_report, "post": post_report, "missing_days": missing_summary,
          "extension": extension, "unknown_top_80": unknown_top,
          "extension_counts": extension_counts,
          "trace_not_very_bullish": {"total": trace_total, "hits": trace_hits,
                                      "compound": compound_from_total(trace_total),
                                      "label": label_from_total(trace_total)}}
(ROOT / "part1_counts.json").write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
print("Wrote part1_counts.json")
