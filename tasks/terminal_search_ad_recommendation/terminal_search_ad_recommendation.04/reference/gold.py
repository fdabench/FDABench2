import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import datetime as dt
import json
import re
from pathlib import Path
import os

import duckdb


SCENARIO = f"{_DATA_ROOT}/terminal_search_ad_recommendation"
os.chdir(SCENARIO)
DB = "output/duckdb/terminal_search_ad_recommendation.duckdb"
con = duckdb.connect(DB, read_only=True)
con.execute("SET TimeZone='UTC'")

rating_rows = con.execute(
    """
    SELECT CAST(timestamp AS BIGINT) AS epoch_seconds
    FROM content_interaction_movielens_small
    WHERE rating IS NOT NULL AND timestamp IS NOT NULL
    ORDER BY epoch_seconds
    """
).fetchall()
epochs = [int(row[0]) for row in rating_rows]
min_epoch = epochs[0]
max_epoch = epochs[-1]

def iso_date(epoch_seconds: int) -> str:
    return dt.datetime.fromtimestamp(epoch_seconds, tz=dt.timezone.utc).date().isoformat()

earliest = iso_date(min_epoch)
latest = iso_date(max_epoch)

naive_min_epoch = min_epoch // 1000
naive_max_epoch = max_epoch // 1000
naive_earliest = iso_date(naive_min_epoch)
naive_latest = iso_date(naive_max_epoch)
assert naive_earliest != earliest
assert naive_latest != latest

earliest_year = int(earliest[:4])
latest_year = int(latest[:4])
naive_earliest_year = int(naive_earliest[:4])
naive_latest_year = int(naive_latest[:4])

duplicate_key_excess = int(
    con.execute(
        """
        SELECT COUNT(*) - COUNT(DISTINCT userId || '|' || movieId || '|' || timestamp)
        FROM content_interaction_movielens_small
        WHERE rating IS NOT NULL AND timestamp IS NOT NULL
        """
    ).fetchone()[0]
)
assert duplicate_key_excess == 0

csv_path = "output/datasets/content_interaction/tables/movielens_small/ratings.csv"
csv_n, csv_min, csv_max = con.execute(
    f"""
    SELECT COUNT(*), MIN(CAST(timestamp AS BIGINT)), MAX(CAST(timestamp AS BIGINT))
    FROM read_csv_auto('{csv_path}')
    """
).fetchone()
assert int(csv_n) == len(rating_rows)
assert int(csv_min) == min_epoch
assert int(csv_max) == max_epoch
assert iso_date(int(csv_min)) == earliest
assert iso_date(int(csv_max)) == latest

answer = {
    'rating_observation_rows': len(rating_rows),
    "earliest_date": earliest,
    "latest_date": latest,
    "timestamp_unit": re.search(r"Timestamps represent (\w+) since", Path("output/documents/content_interaction/movielens_small/ml_latest_small_readme.html").read_text()).group(1),
}
fingerprints = {
    "rating_observation_rows": {
        "correct": len(rating_rows),
        "naive": None,
        "tol": 0,
        "context": "rating rows",
    },
    "min_epoch_seconds": {
        "correct": min_epoch,
        "naive": naive_min_epoch,
        "tol": 0,
        "context": "epoch seconds",
    },
    "max_epoch_seconds": {
        "correct": max_epoch,
        "naive": naive_max_epoch,
        "tol": 0,
        "context": "epoch seconds",
    },
    "earliest_date_year": {
        "correct": earliest_year,
        "naive": naive_earliest_year,
        "tol": 0,
        "context": "date",
    },
    "latest_date_year": {
        "correct": latest_year,
        "naive": naive_latest_year,
        "tol": 0,
        "context": "date",
    },
    "duplicate_rating_keys": {
        "correct": duplicate_key_excess,
        "naive": None,
        "tol": 0,
        "context": "duplicate rating keys",
    },
}

print(json.dumps({
    "task_id": "terminal_search_ad_recommendation.04",
    "answer": answer,
    "cross_check": "agree:DuckDB ratings slice and delivered ratings.csv",
    "fingerprints": fingerprints,
}, sort_keys=True, separators=(",", ":")))
