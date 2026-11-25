import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb


os.chdir(f"{_DATA_ROOT}/terminal_search_ad_recommendation")
db = f"{_DATA_ROOT}/terminal_search_ad_recommendation/output/duckdb/terminal_search_ad_recommendation.duckdb"
con = duckdb.connect(db, read_only=True)

total_rows, rating_rows, nonrating_rows = con.execute(
    """
    SELECT COUNT(*),
           COUNT(*) FILTER (WHERE rating IS NOT NULL),
           COUNT(*) FILTER (WHERE rating IS NULL)
    FROM content_interaction_movielens_small
    """
).fetchone()
raw_mean = con.execute(
    """
    SELECT AVG(CAST(rating AS DOUBLE))
    FROM content_interaction_movielens_small
    WHERE rating IS NOT NULL
    """
).fetchone()[0]
rating_sum = con.execute(
    """
    SELECT SUM(CAST(rating AS DOUBLE))
    FROM content_interaction_movielens_small
    WHERE rating IS NOT NULL
    """
).fetchone()[0]
rating_key_count = con.execute(
    """
    SELECT COUNT(DISTINCT (userId, movieId, timestamp))
    FROM content_interaction_movielens_small
    WHERE rating IS NOT NULL
    """
).fetchone()[0]

total_rows = int(total_rows)
rating_rows = int(rating_rows)
nonrating_rows = int(nonrating_rows)
raw_mean = float(raw_mean)
rating_sum = float(rating_sum)
rating_key_count = int(rating_key_count)
mean_rating = round(raw_mean, 5)

assert rating_key_count == rating_rows
assert round(rating_sum / rating_rows, 5) == mean_rating

values = [
    float(row[0])
    for row in con.execute(
        """
        SELECT CAST(rating AS DOUBLE)
        FROM content_interaction_movielens_small
        WHERE rating IS NOT NULL
        ORDER BY userId, movieId, timestamp
        """
    ).fetchall()
]
assert len(values) == rating_rows
assert round(sum(values), 5) == round(rating_sum, 5)
assert round(sum(values) / len(values), 5) == mean_rating

naive_mean, naive_denominator = con.execute(
    """
    SELECT AVG(COALESCE(CAST(rating AS DOUBLE), 0.0)), COUNT(*)
    FROM content_interaction_movielens_small
    """
).fetchone()
naive_mean = float(naive_mean)
naive_denominator = int(naive_denominator)
assert naive_denominator == total_rows
assert naive_denominator != rating_rows
assert abs(mean_rating - round(naive_mean, 5)) > 0.00001

answer = {
    'rating_sum': rating_sum,
    'excluded_rows': nonrating_rows,
    "mean_rating": mean_rating,
    "rating_denominator": rating_rows,
}

fingerprints = {
    "fp_union_rows": {
        "correct": total_rows,
        "naive": None,
        "tol": 0,
        "context": "union rows",
    },
    "fp_rating_rows": {
        "correct": rating_rows,
        "naive": naive_denominator,
        "tol": 0,
        "context": "rating",
    },
    "fp_nonrating_rows": {
        "correct": nonrating_rows,
        "naive": None,
        "tol": 0,
        "context": "non-rating rows",
    },
    "fp_rating_key_count": {
        "correct": rating_key_count,
        "naive": None,
        "tol": 0,
        "context": "rating",
    },
    "fp_rating_sum": {
        "correct": rating_sum,
        "naive": None,
        "tol": 0.00001,
        "context": "star points",
    },
    "fp_mean_rating_raw": {
        "correct": raw_mean,
        "naive": naive_mean,
        "tol": 0.0000001,
        "context": "rating",
    },
    "fp_mean_rating": {
        "correct": mean_rating,
        "naive": round(naive_mean, 5),
        "tol": 0.00001,
        "context": "rating",
    },
}

print(
    json.dumps(
        {
            "task_id": "terminal_search_ad_recommendation.12",
            "answer": answer,
            "cross_check": "agree:SQL rating-scope aggregate and independent ordered Python recomputation",
            "fingerprints": fingerprints,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
)
