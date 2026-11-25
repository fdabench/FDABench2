import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb

os.chdir(f"{_DATA_ROOT}/steam_public_user_behavior_foundation")
DB = "output/duckdb/steam_public_user_behavior_foundation.duckdb"
con = duckdb.connect(DB, read_only=True)

title_rows = con.execute("""
    WITH review_counts AS (
      SELECT steam_appid, COUNT(DISTINCT recommendationid)::BIGINT AS review_count
      FROM fact_steam_review
      GROUP BY steam_appid
    ), genre_rollup AS (
      SELECT steam_appid, COUNT(*)::BIGINT AS genre_count
      FROM bridge_game_genre
      GROUP BY steam_appid
    )
    SELECT COUNT(*)::BIGINT
    FROM review_counts r
    JOIN genre_rollup g USING (steam_appid)
""").fetchone()[0]
review_total = con.execute("""
    SELECT SUM(review_count)::BIGINT FROM (
      SELECT steam_appid, COUNT(DISTINCT recommendationid)::BIGINT AS review_count
      FROM fact_steam_review GROUP BY steam_appid
    )
""").fetchone()[0]
genre_relationships = con.execute("SELECT COUNT(*)::BIGINT FROM bridge_game_genre").fetchone()[0]
assert title_rows == 20
assert review_total == 15999
assert genre_relationships == 54

raw_reviews = con.execute(
    "SELECT steam_appid, recommendationid FROM fact_steam_review ORDER BY steam_appid, recommendationid"
).fetchall()
reviews_by_title = {}
for appid, recommendationid in raw_reviews:
    reviews_by_title.setdefault(appid, set()).add(recommendationid)
raw_genres = con.execute(
    """SELECT steam_appid, genre_id, genre_description, genre_order
       FROM bridge_game_genre
       ORDER BY steam_appid, TRY_CAST(genre_order AS INTEGER), genre_description, genre_id"""
).fetchall()
genres_by_title = {}
for appid, genre_id, description, order in raw_genres:
    genres_by_title.setdefault(appid, []).append((description, genre_id))
assert len(reviews_by_title) == title_rows
assert sum(len(v) for v in reviews_by_title.values()) == review_total
assert sum(len(v) for v in genres_by_title.values()) == genre_relationships

naive_bridge_titles = con.execute("SELECT COUNT(*)::BIGINT FROM bridge_game_genre").fetchone()[0]
naive_joined_review_rows = con.execute("""
    SELECT COUNT(*)::BIGINT
    FROM fact_steam_review r JOIN bridge_game_genre g USING (steam_appid)
""").fetchone()[0]
naive_joined_review_total = con.execute("""
    SELECT SUM(review_count)::BIGINT FROM (
      SELECT r.steam_appid, COUNT(*)::BIGINT AS review_count
      FROM fact_steam_review r JOIN bridge_game_genre g USING (steam_appid)
      GROUP BY r.steam_appid
    )
""").fetchone()[0]
cap = con.execute("""
    SELECT MAX(review_count)::BIGINT FROM (
      SELECT steam_appid, COUNT(DISTINCT recommendationid)::BIGINT AS review_count
      FROM fact_steam_review GROUP BY steam_appid
    )
""").fetchone()[0]
naive_cap_total = int(title_rows * cap)
assert naive_bridge_titles == 54
assert naive_joined_review_rows == 43197
assert naive_joined_review_total == 43197
assert cap == 800
assert naive_cap_total == 16000
assert naive_bridge_titles != title_rows
assert naive_joined_review_rows != title_rows
assert naive_joined_review_total != review_total
assert naive_cap_total != review_total

naive_duplicate_review_keys = con.execute("""
    SELECT COUNT(*)::BIGINT FROM (
      SELECT r.recommendationid
      FROM fact_steam_review r JOIN bridge_game_genre g USING (steam_appid)
      GROUP BY r.recommendationid HAVING COUNT(*) > 1
    )
""").fetchone()[0]
artifact_duplicate_title_keys = con.execute("""
    WITH title_rows AS (
      SELECT steam_appid FROM fact_steam_review GROUP BY steam_appid
    )
    SELECT COUNT(*)::BIGINT FROM (
      SELECT steam_appid FROM title_rows GROUP BY steam_appid HAVING COUNT(*) > 1
    )
""").fetchone()[0]
assert naive_duplicate_review_keys == 12799
assert artifact_duplicate_title_keys == 0

answer = {
    "artifact_path": "submission/genre_review_denominator.parquet",
    "row_grain": "title",
    "title_count": int(title_rows),
    "genre_relationship_count": int(genre_relationships),
    "total_review_count": int(review_total),
}
fingerprints = {
    "fp_title_rows": {"correct": int(title_rows), "naive": int(naive_bridge_titles), "tol": 0, "context": "title rows"},
    "fp_review_rows": {"correct": int(review_total), "naive": int(naive_cap_total), "tol": 0, "context": "review rows"},
    "fp_genre_relationships": {"correct": int(genre_relationships), "naive": None, "tol": 0, "context": "genre relationships"},
    "fp_joined_review_genre_rows": {"correct": int(title_rows), "naive": int(naive_joined_review_rows), "tol": 0, "context": "joined review rows"},
    "fp_joined_review_total": {"correct": int(review_total), "naive": int(naive_joined_review_total), "tol": 0, "context": "review totals"},
    "fp_duplicate_review_keys": {"correct": 0, "naive": int(naive_duplicate_review_keys), "tol": 0, "context": "duplicate review keys"},
    "fp_duplicate_title_keys": {"correct": int(artifact_duplicate_title_keys), "naive": None, "tol": 0, "context": "duplicate title keys"},
}
print(json.dumps({
    "task_id": "steam_public_user_behavior_foundation.03",
    "answer": answer,
    "cross_check": "agree:SQL title/genre aggregation and independent row-level reduction",
    "fingerprints": fingerprints,
}, sort_keys=True, separators=(",", ":")))
