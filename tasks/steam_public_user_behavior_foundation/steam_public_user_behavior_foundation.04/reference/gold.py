import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb

os.chdir(f"{_DATA_ROOT}/steam_public_user_behavior_foundation")
DB = "output/duckdb/steam_public_user_behavior_foundation.duckdb"
con = duckdb.connect(DB, read_only=True)

deal_rows = con.execute("""
    SELECT COUNT(*)
    FROM fact_cheapshark_deal
""").fetchone()[0]
distinct_titles = con.execute("""
    SELECT COUNT(DISTINCT d.steamAppID)
    FROM fact_cheapshark_deal AS d
    JOIN dim_game AS g ON g.steam_appid = d.steamAppID
""").fetchone()[0]
offers_by_title = con.execute("""
    SELECT d.steamAppID, COUNT(DISTINCT d.storeID) AS offer_count
    FROM fact_cheapshark_deal AS d
    JOIN dim_game AS g ON g.steam_appid = d.steamAppID
    GROUP BY d.steamAppID
""").fetchall()
max_offers_per_title = max(row[1] for row in offers_by_title)

max_row_offers = con.execute("""
    SELECT MAX(offer_count)
    FROM (
      SELECT d.steamAppID, COUNT(*) AS offer_count
      FROM fact_cheapshark_deal AS d
      JOIN dim_game AS g ON g.steam_appid = d.steamAppID
      GROUP BY d.steamAppID
    )
""").fetchone()[0]
duplicate_deal_ids = con.execute("""
    SELECT COUNT(*)
    FROM (
      SELECT dealID
      FROM fact_cheapshark_deal
      GROUP BY dealID
      HAVING COUNT(*) > 1
    )
""").fetchone()[0]
duplicate_title_store_pairs = con.execute("""
    SELECT COUNT(*)
    FROM (
      SELECT steamAppID, storeID
      FROM fact_cheapshark_deal
      GROUP BY steamAppID, storeID
      HAVING COUNT(*) > 1
    )
""").fetchone()[0]
unmatched_catalog_titles = con.execute("""
    SELECT COUNT(*)
    FROM fact_cheapshark_deal AS d
    LEFT JOIN dim_game AS g ON g.steam_appid = d.steamAppID
    WHERE g.steam_appid IS NULL
""").fetchone()[0]

assert deal_rows == 52
assert distinct_titles == 11
assert max_offers_per_title == 11
assert max_row_offers == max_offers_per_title
assert duplicate_deal_ids == 0
assert duplicate_title_store_pairs == 0
assert unmatched_catalog_titles == 0

naive_titles = deal_rows
assert naive_titles != distinct_titles

answer = {
    "titles_with_deals": int(distinct_titles),
    "max_offers_per_title": int(max_offers_per_title),
    "deal_rows": int(deal_rows),
    "unmatched_catalog_titles": int(unmatched_catalog_titles),
}
fingerprints = {
    "fp_deal_rows": {
        "correct": int(deal_rows), "naive": None, "tol": 0,
        "context": "deal rows"
    },
    "fp_titles_with_deals": {
        "correct": int(distinct_titles), "naive": int(naive_titles), "tol": 0,
        "context": "titles"
    },
    "fp_max_offers_per_title": {
        "correct": int(max_offers_per_title), "naive": None, "tol": 0,
        "context": "offers"
    },
    "fp_duplicate_deal_ids": {
        "correct": int(duplicate_deal_ids), "naive": None, "tol": 0,
        "context": "duplicate deal IDs"
    },
    "fp_duplicate_title_store_pairs": {
        "correct": int(duplicate_title_store_pairs), "naive": None, "tol": 0,
        "context": "store pairs"
    },
    "fp_unmatched_catalog_titles": {
        "correct": int(unmatched_catalog_titles), "naive": None, "tol": 0,
        "context": "unmatched titles"
    },
}

print(json.dumps({
    "task_id": "steam_public_user_behavior_foundation.04",
    "answer": answer,
    "cross_check": "agree:distinct-title catalog join and independent row-count/store-pair aggregation",
    "fingerprints": fingerprints,
}, sort_keys=True, separators=(",", ":")))
