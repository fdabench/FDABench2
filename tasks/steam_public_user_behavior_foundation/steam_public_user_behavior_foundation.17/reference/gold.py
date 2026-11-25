import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb

os.chdir(f"{_DATA_ROOT}/steam_public_user_behavior_foundation")
DB = "output/duckdb/steam_public_user_behavior_foundation.duckdb"
con = duckdb.connect(DB, read_only=True)

review_rows = con.execute("""
    SELECT COUNT(*) FROM fact_steam_review
""").fetchone()[0]
paid_rows = con.execute("""
    SELECT COUNT(*)
    FROM fact_steam_review
    WHERE steam_purchase = 'True'
""").fetchone()[0]
early_access_rows = con.execute("""
    SELECT COUNT(*)
    FROM fact_steam_review
    WHERE written_during_early_access = 'True'
""").fetchone()[0]
paid_early_access_rows = con.execute("""
    SELECT COUNT(*)
    FROM fact_steam_review
    WHERE steam_purchase = 'True'
      AND written_during_early_access = 'True'
""").fetchone()[0]
paid_non_early_rows = con.execute("""
    SELECT COUNT(*)
    FROM fact_steam_review
    WHERE steam_purchase = 'True'
      AND written_during_early_access = 'False'
""").fetchone()[0]
null_predicate_rows = con.execute("""
    SELECT COUNT(*)
    FROM fact_steam_review
    WHERE steam_purchase IS NULL OR written_during_early_access IS NULL
""").fetchone()[0]
duplicate_recommendation_keys = con.execute("""
    SELECT COUNT(*)
    FROM (
      SELECT recommendationid
      FROM fact_steam_review
      GROUP BY recommendationid
      HAVING COUNT(*) > 1
    )
""").fetchone()[0]

matrix = con.execute("""
    SELECT steam_purchase, written_during_early_access, COUNT(*) AS n
    FROM fact_steam_review
    GROUP BY steam_purchase, written_during_early_access
""").fetchall()
matrix_map = {(str(a), str(b)): int(n) for a, b, n in matrix}
matrix_intersection = matrix_map[("True", "True")]
assert matrix_intersection == paid_early_access_rows
assert sum(matrix_map.values()) == review_rows

naive_pre_release_paid_rows = con.execute("""
    SELECT COUNT(*)
    FROM fact_steam_review AS r
    JOIN dim_game AS g USING (steam_appid)
    WHERE r.steam_purchase = 'True'
      AND epoch(to_timestamp(CAST(r.timestamp_created AS BIGINT)))
          < epoch(try_strptime(g.release_date, '%b %-d, %Y'))
""").fetchone()[0]

assert review_rows == 15999
assert paid_rows == 14006
assert early_access_rows == 800
assert paid_early_access_rows == 643
assert paid_non_early_rows == 13363
assert null_predicate_rows == 0
assert duplicate_recommendation_keys == 0
assert naive_pre_release_paid_rows == 0
assert naive_pre_release_paid_rows != paid_early_access_rows
assert paid_rows != review_rows
assert early_access_rows != naive_pre_release_paid_rows
assert early_access_rows != paid_early_access_rows

answer = {"early_access_paid_reviews": int(paid_early_access_rows)}
fingerprints = {
    "fp_review_rows": {
        "correct": int(review_rows), "naive": None, "tol": 0,
        "context": "reviews"
    },
    "fp_paid_scope_rows": {
        "correct": int(paid_rows), "naive": int(review_rows), "tol": 0,
        "context": "paid reviews"
    },
    "fp_early_access_flag_rows": {
        "correct": int(early_access_rows), "naive": int(naive_pre_release_paid_rows), "tol": 0,
        "context": "Early Access reviews"
    },
    "fp_paid_early_access_rows": {
        "correct": int(paid_early_access_rows), "naive": int(naive_pre_release_paid_rows), "tol": 0,
        "context": "paid Early Access reviews"
    },
    "fp_unscoped_early_access_rows": {
        "correct": int(paid_early_access_rows), "naive": int(early_access_rows), "tol": 0,
        "context": "paid Early Access reviews"
    },
    "fp_paid_non_early_rows": {
        "correct": int(paid_non_early_rows), "naive": None, "tol": 0,
        "context": "paid non-Early Access reviews"
    },
    "fp_null_predicate_rows": {
        "correct": int(null_predicate_rows), "naive": None, "tol": 0,
        "context": "null predicate rows"
    },
    "fp_duplicate_recommendation_keys": {
        "correct": int(duplicate_recommendation_keys), "naive": None, "tol": 0,
        "context": "duplicate recommendation keys"
    }
}

print(json.dumps({
    "task_id": "steam_public_user_behavior_foundation.17",
    "answer": answer,
    "cross_check": "agree:direct predicate intersection and independent 2x2 contingency-table cross-check",
    "fingerprints": fingerprints,
}, sort_keys=True, separators=(",", ":")))
