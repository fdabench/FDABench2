import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb

os.chdir(f"{_DATA_ROOT}/steam_public_user_behavior_foundation")
DB = "output/duckdb/steam_public_user_behavior_foundation.duckdb"
con = duckdb.connect(DB, read_only=True)

review_rows, review_apps = con.execute(
    "SELECT COUNT(*), COUNT(DISTINCT steam_appid) FROM fact_steam_review"
).fetchone()
spy_rows, spy_apps = con.execute(
    "SELECT COUNT(*), COUNT(DISTINCT steam_appid) FROM fact_steamspy_metrics"
).fetchone()
assert review_rows == 15999
assert review_apps == 20
assert spy_rows == 20
assert spy_apps == 20
spy_duplicate_appids = con.execute("""
    SELECT COUNT(*) FROM (
      SELECT steam_appid FROM fact_steamspy_metrics
      GROUP BY steam_appid HAVING COUNT(*) > 1
    )
""").fetchone()[0]
assert spy_duplicate_appids == 0

appid_pairs = con.execute("""
    SELECT COUNT(*)
    FROM fact_steamspy_metrics AS s
    JOIN dim_game AS d ON s.steam_appid = d.steam_appid
""").fetchone()[0]
name_pairs = con.execute("""
    SELECT COUNT(*)
    FROM fact_steamspy_metrics AS s
    JOIN dim_game AS d ON s.name = d.name
""").fetchone()[0]
name_mismatches = con.execute("""
    SELECT COUNT(*)
    FROM fact_steamspy_metrics AS s
    JOIN dim_game AS d ON s.steam_appid = d.steam_appid
    WHERE s.name <> d.name
""").fetchone()[0]
assert appid_pairs == 20
assert name_pairs == 16
assert name_mismatches == 4

naive_name_title = con.execute("""
    SELECT s.name
    FROM fact_steamspy_metrics AS s
    JOIN dim_game AS d ON s.name = d.name
    ORDER BY TRY_CAST(s.owners_high AS BIGINT) - TRY_CAST(s.owners_low AS BIGINT) DESC,
             s.name ASC
    LIMIT 1
""").fetchone()[0]
assert naive_name_title == "Dota 2"

owner_rows = con.execute("""
    SELECT d.name,
           TRY_CAST(s.owners_low AS BIGINT) AS low_estimate,
           TRY_CAST(s.owners_high AS BIGINT) AS high_estimate
    FROM fact_steamspy_metrics AS s
    JOIN dim_game AS d ON s.steam_appid = d.steam_appid
    ORDER BY d.name
""").fetchall()
assert len(owner_rows) == 20
assert all(r[1] is not None and r[2] is not None and r[2] >= r[1] for r in owner_rows)
ranked = sorted(
    [(name, int(high) - int(low)) for name, low, high in owner_rows],
    key=lambda x: (-x[1], x[0]),
)
selected_title, selected_span = ranked[0]
max_span = selected_span
tie_count = sum(span == max_span for _, span in ranked)
assert selected_title == "Apex Legends™"
assert max_span == 100000000
assert tie_count == 4

max_span_2 = con.execute("""
    SELECT MAX(TRY_CAST(owners_high AS BIGINT) - TRY_CAST(owners_low AS BIGINT))
    FROM fact_steamspy_metrics
""").fetchone()[0]
tie_count_2 = con.execute("""
    SELECT COUNT(*)
    FROM fact_steamspy_metrics
    WHERE TRY_CAST(owners_high AS BIGINT) - TRY_CAST(owners_low AS BIGINT) = ?
""", [max_span_2]).fetchone()[0]
assert max_span_2 == max_span
assert tie_count_2 == tie_count

naive_review_count_span = con.execute("""
    SELECT MAX(n) - MIN(n)
    FROM (SELECT steam_appid, COUNT(*) AS n
          FROM fact_steam_review GROUP BY steam_appid)
""").fetchone()[0]
assert naive_review_count_span == 1
naive_directly_comparable = True
correct_directly_comparable = False
assert naive_directly_comparable != correct_directly_comparable
assert naive_name_title != selected_title
assert naive_review_count_span != selected_span

answer = {
    "directly_comparable": False,
    "widest_owner_range_title": selected_title,
    "widest_owner_range_span": int(selected_span),
}
fingerprints = {
    "fp_review_capture_rows": {
        "correct": int(review_rows), "naive": None, "tol": 0,
        "context": "review rows"
    },
    "fp_owner_estimator_rows": {
        "correct": int(spy_rows), "naive": None, "tol": 0,
        "context": "owner estimator rows"
    },
    "fp_spy_duplicate_appids": {
        "correct": int(spy_duplicate_appids), "naive": None, "tol": 0,
        "context": "duplicate estimator app IDs"
    },
    "fp_appid_pairs": {
        "correct": int(appid_pairs), "naive": int(name_pairs), "tol": 0,
        "context": "paired titles"
    },
    "fp_name_mismatches": {
        "correct": int(name_mismatches), "naive": None, "tol": 0,
        "context": "name mismatches"
    },
    "fp_max_owner_span": {
        "correct": int(selected_span), "naive": int(naive_review_count_span), "tol": 0,
        "context": "owner span"
    },
    "fp_widest_span_tie_count": {
        "correct": int(tie_count), "naive": None, "tol": 0,
        "context": "widest span titles"
    },
    "fp_review_count_span": {
        "correct": int(naive_review_count_span), "naive": None, "tol": 0,
        "context": "review-count span"
    },
    "fp_owner_max_crosscheck": {
        "correct": int(max_span_2), "naive": None, "tol": 0,
        "context": "owner maximum"
    },
}
print(json.dumps({
    "task_id": "steam_public_user_behavior_foundation.15",
    "answer": answer,
    "cross_check": "agree:app-id pairing and independent owner-bound max/tie aggregate",
    "fingerprints": fingerprints,
}, sort_keys=True, separators=(",", ":")))
