import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb

os.chdir(f"{_DATA_ROOT}/steam_public_user_behavior_foundation")
DB = "output/duckdb/steam_public_user_behavior_foundation.duckdb"
con = duckdb.connect(DB, read_only=True)

review_rows = con.execute("SELECT COUNT(*) FROM fact_steam_review").fetchone()[0]
vote_rows = con.execute("SELECT COUNT(*) FROM fact_review_vote_signal").fetchone()[0]
assert review_rows == 15999
assert vote_rows == 15999

retained_reviews = con.execute("""
    SELECT COUNT(*)
    FROM fact_steam_review AS r
    JOIN fact_review_vote_signal AS v
      ON r.recommendationid = v.recommendationid
""").fetchone()[0]
review_key_anomaly_count = con.execute("""
    SELECT COUNT(*) FROM (
      SELECT r.recommendationid
      FROM fact_steam_review AS r
      JOIN fact_review_vote_signal AS v
        ON r.recommendationid = v.recommendationid
      GROUP BY r.recommendationid
      HAVING COUNT(*) > 1
    )
""").fetchone()[0]
assert retained_reviews == review_rows == 15999
assert review_key_anomaly_count == 0

naive_join_rows = con.execute("""
    SELECT COUNT(*)
    FROM fact_steam_review AS r
    JOIN fact_review_vote_signal AS v
      ON r.steam_appid = v.steam_appid
""").fetchone()[0]
naive_duplicate_keys = con.execute("""
    SELECT COUNT(*) FROM (
      SELECT r.recommendationid
      FROM fact_steam_review AS r
      JOIN fact_review_vote_signal AS v
        ON r.steam_appid = v.steam_appid
      GROUP BY r.recommendationid
      HAVING COUNT(*) > 1
    )
""").fetchone()[0]
assert naive_join_rows == 12798401
assert naive_duplicate_keys == 15999
assert naive_join_rows != retained_reviews
assert naive_duplicate_keys != review_key_anomaly_count

missing_vote_keys = con.execute("""
    SELECT COUNT(*)
    FROM fact_steam_review AS r
    LEFT JOIN fact_review_vote_signal AS v
      ON r.recommendationid = v.recommendationid
    WHERE v.recommendationid IS NULL
""").fetchone()[0]
extra_vote_keys = con.execute("""
    SELECT COUNT(*)
    FROM fact_review_vote_signal AS v
    LEFT JOIN fact_steam_review AS r
      ON r.recommendationid = v.recommendationid
    WHERE r.recommendationid IS NULL
""").fetchone()[0]
projection_duplicate_keys = con.execute("""
    SELECT COUNT(*) FROM (
      SELECT recommendationid
      FROM fact_review_vote_signal
      GROUP BY recommendationid
      HAVING COUNT(*) > 1
    )
""").fetchone()[0]
source_duplicate_keys = con.execute("""
    SELECT COUNT(*) FROM (
      SELECT recommendationid
      FROM fact_steam_review
      GROUP BY recommendationid
      HAVING COUNT(*) > 1
    )
""").fetchone()[0]
assert missing_vote_keys == 0
assert extra_vote_keys == 0
assert projection_duplicate_keys == 0
assert source_duplicate_keys == 0

answer = {
    "retained_reviews": int(retained_reviews),
    "review_key_anomaly_count": int(review_key_anomaly_count),
}
fingerprints = {
    "fp_review_rows": {
        "correct": int(review_rows), "naive": None, "tol": 0,
        "context": "review rows"
    },
    "fp_vote_projection_rows": {
        "correct": int(vote_rows), "naive": None, "tol": 0,
        "context": "vote projection rows"
    },
    "fp_recommendation_join_rows": {
        "correct": int(retained_reviews), "naive": int(naive_join_rows), "tol": 0,
        "context": "joined rows"
    },
    "fp_duplicate_review_keys": {
        "correct": int(review_key_anomaly_count), "naive": int(naive_duplicate_keys), "tol": 0,
        "context": "duplicate keys"
    },
    "fp_missing_vote_keys": {
        "correct": int(missing_vote_keys), "naive": None, "tol": 0,
        "context": "missing keys"
    },
    "fp_extra_vote_keys": {
        "correct": int(extra_vote_keys), "naive": None, "tol": 0,
        "context": "extra keys"
    },
    "fp_projection_duplicate_keys": {
        "correct": int(projection_duplicate_keys), "naive": None, "tol": 0,
        "context": "projection duplicate keys"
    },
    "fp_review_source_duplicate_keys": {
        "correct": int(source_duplicate_keys), "naive": None, "tol": 0,
        "context": "source duplicate keys"
    },
}
print(json.dumps({
    "task_id": "steam_public_user_behavior_foundation.01",
    "answer": answer,
    "cross_check": "agree:recommendationid join and independent anti-join/key-uniqueness checks",
    "fingerprints": fingerprints,
}, sort_keys=True, separators=(",", ":")))
