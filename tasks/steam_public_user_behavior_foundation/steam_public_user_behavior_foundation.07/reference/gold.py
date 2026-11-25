import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb


os.chdir(f"{_DATA_ROOT}/steam_public_user_behavior_foundation")
DB = "output/duckdb/steam_public_user_behavior_foundation.duckdb"
con = duckdb.connect(DB, read_only=True)

catalog_titles = con.execute(
    "SELECT COUNT(DISTINCT steam_appid) FROM dim_game"
).fetchone()[0]
score_missing_direct = con.execute(
    """
    SELECT COUNT(*)
    FROM dim_game
    WHERE metacritic_score IS NULL
    """
).fetchone()[0]
score_missing_complement = con.execute(
    "SELECT COUNT(*) - COUNT(metacritic_score) FROM dim_game"
).fetchone()[0]
literal_nan_rows = con.execute(
    """
    SELECT COUNT(*)
    FROM dim_game
    WHERE metacritic_score = 'NaN'
    """
).fetchone()[0]
available_score_titles = con.execute(
    """
    SELECT COUNT(*)
    FROM dim_game
    WHERE metacritic_score IS NOT NULL
    """
).fetchone()[0]

assert catalog_titles == 20
assert score_missing_direct == 8
assert score_missing_complement == score_missing_direct
assert literal_nan_rows == 0
assert available_score_titles + score_missing_direct == catalog_titles

rating_descriptor_titles = con.execute(
    """
    SELECT COUNT(DISTINCT steam_appid)
    FROM bridge_game_content_descriptor
    WHERE descriptor_id IN ('1', '2', '5')
    """
).fetchone()[0]
rating_descriptor_titles_cross = con.execute(
    """
    SELECT COUNT(*)
    FROM (
      SELECT DISTINCT g.steam_appid
      FROM dim_game AS g
      JOIN bridge_game_content_descriptor AS d
        ON g.steam_appid = d.steam_appid
      WHERE d.descriptor_id IN ('1', '2', '5')
    )
    """
).fetchone()[0]

naive_rating_titles = con.execute(
    """
    SELECT COUNT(*)
    FROM (
      SELECT DISTINCT steam_appid
      FROM bridge_game_content_descriptor
      WHERE descriptor_id IN ('1', '2', '5')
      UNION
      SELECT DISTINCT steam_appid
      FROM bridge_game_category
      WHERE category_id = '35'
    )
    """
).fetchone()[0]
interactive_only_titles = con.execute(
    """
    SELECT COUNT(*)
    FROM (
      SELECT DISTINCT steam_appid
      FROM bridge_game_category
      WHERE category_id = '35'
      EXCEPT
      SELECT DISTINCT steam_appid
      FROM bridge_game_content_descriptor
      WHERE descriptor_id IN ('1', '2', '5')
    )
    """
).fetchone()[0]

scored_descriptor_titles = con.execute(
    """
    SELECT COUNT(DISTINCT d.steam_appid)
    FROM bridge_game_content_descriptor AS d
    JOIN dim_game AS g ON g.steam_appid = d.steam_appid
    WHERE d.descriptor_id IN ('1', '2', '5')
      AND g.metacritic_score IS NOT NULL
    """
).fetchone()[0]
naive_scored_descriptor_titles = con.execute(
    """
    SELECT COUNT(DISTINCT d.steam_appid)
    FROM (
      SELECT DISTINCT steam_appid
      FROM bridge_game_content_descriptor
      WHERE descriptor_id IN ('1', '2', '5')
      UNION
      SELECT DISTINCT steam_appid
      FROM bridge_game_category
      WHERE category_id = '35'
    ) AS d
    JOIN dim_game AS g ON g.steam_appid = d.steam_appid
    WHERE g.metacritic_score <> 'NaN'
    """
).fetchone()[0]

descriptor_duplicate_rows = con.execute(
    """
    SELECT COUNT(*) - COUNT(DISTINCT (steam_appid, descriptor_id))
    FROM bridge_game_content_descriptor
    """
).fetchone()[0]
score_partition_gap = catalog_titles - (available_score_titles + score_missing_direct)

assert rating_descriptor_titles == 12
assert rating_descriptor_titles_cross == rating_descriptor_titles
assert naive_rating_titles == 16
assert interactive_only_titles == 4
assert scored_descriptor_titles == 7
assert naive_scored_descriptor_titles == 10
assert descriptor_duplicate_rows == 0
assert score_partition_gap == 0
assert naive_rating_titles != rating_descriptor_titles
assert naive_scored_descriptor_titles != scored_descriptor_titles

missing_value_form = (
    "SQL NULL" if score_missing_direct > 0 and literal_nan_rows == 0 else "literal NaN"
)
assert missing_value_form == "SQL NULL"

audit_verdict = (
    "pass"
    if score_partition_gap == 0
    and rating_descriptor_titles == rating_descriptor_titles_cross
    else "fail"
)
assert audit_verdict == "pass"

answer = {
    "missing_score_titles": int(score_missing_direct),
    "missing_value_form": missing_value_form,
    "rating_content_titles": int(rating_descriptor_titles),
    "catalog_title_count": int(catalog_titles),
    "scored_descriptor_titles": int(scored_descriptor_titles),
    "score_partition_gap": int(score_partition_gap),
}
fingerprints = {
    "fp_catalog_titles": {
        "correct": int(catalog_titles), "naive": None, "tol": 0,
        "context": "catalog titles",
    },
    "fp_missing_score_titles": {
        "correct": int(score_missing_direct), "naive": 0, "tol": 0,
        "context": "missing score titles",
    },
    "fp_nan_literal_rows": {
        "correct": int(literal_nan_rows), "naive": None, "tol": 0,
        "context": "literal NaN rows",
    },
    "fp_available_score_titles": {
        "correct": int(available_score_titles), "naive": int(catalog_titles), "tol": 0,
        "context": "available score titles",
    },
    "fp_rating_content_titles": {
        "correct": int(rating_descriptor_titles), "naive": int(naive_rating_titles), "tol": 0,
        "context": "rating content titles",
    },
    "fp_interactive_only_titles": {
        "correct": int(interactive_only_titles), "naive": None, "tol": 0,
        "context": "interactive-only titles",
    },
    "fp_scored_descriptor_titles": {
        "correct": int(scored_descriptor_titles), "naive": int(naive_scored_descriptor_titles), "tol": 0,
        "context": "scored descriptor titles",
    },
    "fp_descriptor_duplicate_rows": {
        "correct": int(descriptor_duplicate_rows), "naive": None, "tol": 0,
        "context": "descriptor duplicate rows",
    },
    "fp_score_partition_gap": {
        "correct": int(score_partition_gap), "naive": None, "tol": 0,
        "context": "score partition gap",
    },
}

print(json.dumps({
    "task_id": "steam_public_user_behavior_foundation.07",
    "answer": answer,
    "cross_check": "agree:NULL complement and independent descriptor join; authority excludes In-App Purchases",
    "fingerprints": fingerprints,
}, sort_keys=True, separators=(",", ":")))
