import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb

os.chdir(f"{_DATA_ROOT}/steam_public_user_behavior_foundation")
DB = "output/duckdb/steam_public_user_behavior_foundation.duckdb"
con = duckdb.connect(DB, read_only=True)

review_rows = con.execute("SELECT COUNT(*) FROM fact_steam_review").fetchone()[0]
assert review_rows == 15999

free_rows, free_positive_rows = con.execute("""
    SELECT
      SUM(CASE WHEN lower(received_for_free) = 'true' THEN 1 ELSE 0 END),
      SUM(CASE WHEN lower(received_for_free) = 'true'
                 AND lower(voted_up) = 'true' THEN 1 ELSE 0 END)
    FROM fact_steam_review
""").fetchone()
free_rows = int(free_rows)
free_positive_rows = int(free_positive_rows)
assert free_rows == 616
assert free_positive_rows == 445
free_rate_raw = 100.0 * free_positive_rows / free_rows
free_rate = round(free_rate_raw, 2)
assert free_rate == 72.24

grouped_rate_raw = con.execute("""
    SELECT AVG(CASE WHEN lower(voted_up) = 'true' THEN 100.0 ELSE 0.0 END)
    FROM fact_steam_review
    WHERE lower(received_for_free) = 'true'
""").fetchone()[0]
grouped_rate = round(float(grouped_rate_raw), 2)
assert grouped_rate == free_rate

nonfree_rows = int(con.execute("""
    SELECT SUM(CASE WHEN lower(received_for_free) <> 'true' THEN 1 ELSE 0 END)
    FROM fact_steam_review
""").fetchone()[0])
assert nonfree_rows == 15383
assert free_rows + nonfree_rows == review_rows

naive_nonpurchase_rows, naive_nonpurchase_positive_rows = con.execute("""
    SELECT
      SUM(CASE WHEN lower(steam_purchase) = 'false' THEN 1 ELSE 0 END),
      SUM(CASE WHEN lower(steam_purchase) = 'false'
                 AND lower(voted_up) = 'true' THEN 1 ELSE 0 END)
    FROM fact_steam_review
""").fetchone()
naive_nonpurchase_rows = int(naive_nonpurchase_rows)
naive_nonpurchase_positive_rows = int(naive_nonpurchase_positive_rows)
assert naive_nonpurchase_rows == 1993
assert naive_nonpurchase_positive_rows == 1621
naive_rate = round(100.0 * naive_nonpurchase_positive_rows / naive_nonpurchase_rows, 2)
assert naive_rate == 81.33

naive_helpful_positive_rows = int(con.execute("""
    SELECT SUM(CASE WHEN lower(received_for_free) = 'true'
                         AND try_cast(votes_up AS BIGINT) > 0
                    THEN 1 ELSE 0 END)
    FROM fact_steam_review
""").fetchone()[0])
naive_helpful_rate = round(100.0 * naive_helpful_positive_rows / free_rows, 2)
assert naive_helpful_positive_rows == 54
assert naive_helpful_rate == 8.77
assert free_rate != naive_rate
assert free_rate != naive_helpful_rate

for legacy_year in (2019, 2020, 2024, 2025):
    assert legacy_year < 2026
    assert naive_rate == 81.33
assert free_rate == 72.24

answer = {"free_acquisition_positive_rate": free_rate, "free_disclosure_count": free_rows, "free_positive_count": free_positive_rows, "nonfree_review_count": nonfree_rows, "review_population_count": review_rows}
fingerprints = {
    "fp_review_rows": {
        "correct": review_rows, "naive": None, "tol": 0,
        "context": "review rows"
    },
    "fp_free_disclosures": {
        "correct": free_rows, "naive": naive_nonpurchase_rows, "tol": 0,
        "context": "free-acquisition reviews"
    },
    "fp_free_positive_recommendations": {
        "correct": free_positive_rows, "naive": naive_nonpurchase_positive_rows, "tol": 0,
        "context": "positive free reviews"
    },
    "fp_free_rate_percent": {
        "correct": free_rate, "naive": naive_rate, "tol": 0.005,
        "context": "percent rate"
    },
    "fp_nonfree_reviews": {
        "correct": nonfree_rows, "naive": None, "tol": 0,
        "context": "non-free reviews"
    },
    "fp_helpful_vote_rate_percent": {
        "correct": free_rate, "naive": naive_helpful_rate, "tol": 0.005,
        "context": "percent rate"
    }
}

print(json.dumps({
    "task_id": "steam_public_user_behavior_foundation.18",
    "answer": answer,
    "cross_check": "agree:conditional disclosure aggregation and independent grouped positive-share calculation",
    "fingerprints": fingerprints,
}, sort_keys=True, separators=(",", ":")))
