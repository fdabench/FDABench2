import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb


os.chdir(f"{_DATA_ROOT}/steam_public_user_behavior_foundation")


def run():
    con = duckdb.connect(
        "output/duckdb/steam_public_user_behavior_foundation.duckdb", read_only=True
    )

    catalog_rows = con.execute("SELECT count(*) FROM dim_game").fetchone()[0]
    free_titles = con.execute(
        """SELECT count(*) FROM dim_game
           WHERE lower(trim(is_free)) = 'true'"""
    ).fetchone()[0]
    free_appids = con.execute(
        """SELECT steam_appid FROM dim_game
           WHERE CAST(is_free AS BOOLEAN) ORDER BY steam_appid"""
    ).fetchall()
    free_titles_independent = len(free_appids)
    assert catalog_rows == 20
    assert free_titles == 7
    assert free_titles == free_titles_independent

    missing_price_titles = con.execute(
        "SELECT count(*) FROM dim_game WHERE price_final IS NULL"
    ).fetchone()[0]
    assert missing_price_titles == 9
    assert free_titles != missing_price_titles

    review_rows = con.execute("SELECT count(*) FROM fact_steam_review").fetchone()[0]
    free_reviews = con.execute(
        """SELECT count(*) FROM fact_steam_review
           WHERE lower(trim(received_for_free)) = 'true'"""
    ).fetchone()[0]
    projected_free_reviews = con.execute(
        """SELECT count(*) FROM fact_review_purchase_signal
           WHERE lower(trim(received_for_free)) = 'true'"""
    ).fetchone()[0]
    projection_mismatches = con.execute(
        """SELECT count(*) FROM fact_steam_review r
           FULL OUTER JOIN fact_review_purchase_signal p
             ON r.recommendationid = p.recommendationid
           WHERE r.recommendationid IS NULL OR p.recommendationid IS NULL
              OR lower(trim(r.received_for_free)) <> lower(trim(p.received_for_free))"""
    ).fetchone()[0]
    assert review_rows == 15999
    assert free_reviews == 616
    assert projected_free_reviews == free_reviews
    assert projection_mismatches == 0

    nonpurchase_reviews = con.execute(
        """SELECT count(*) FROM fact_steam_review
           WHERE lower(trim(steam_purchase)) = 'false'"""
    ).fetchone()[0]
    assert nonpurchase_reviews == 1993
    assert free_reviews != nonpurchase_reviews

    release_slice = con.execute(
        """WITH g AS (
                 SELECT *, regexp_extract(release_date, '(\\d{4})', 1)::INTEGER AS release_year
                 FROM dim_game
             )
             SELECT count(*),
                    sum(CASE WHEN lower(trim(is_free))='true' THEN 1 ELSE 0 END),
                    sum(CASE WHEN price_final IS NULL THEN 1 ELSE 0 END)
             FROM g WHERE release_year BETWEEN 2013 AND 2017"""
    ).fetchone()
    release_slice = tuple(int(x) for x in release_slice)
    assert release_slice == (9, 4, 5)

    month_rows = {}
    for month in ("2026-04", "2026-05"):
        row = con.execute(
            """SELECT count(*),
                      sum(CASE WHEN lower(trim(received_for_free))='true' THEN 1 ELSE 0 END),
                      sum(CASE WHEN lower(trim(steam_purchase))='false' THEN 1 ELSE 0 END)
               FROM fact_steam_review WHERE review_created_month=?""",
            [month],
        ).fetchone()
        month_rows[month] = tuple(int(x) for x in row)
    assert month_rows["2026-04"] == (992, 22, 200)
    assert month_rows["2026-05"] == (15007, 594, 1793)

    fingerprints = {
        "catalog_title_rows": {
            "correct": int(catalog_rows),
            "naive": int(missing_price_titles),
            "tol": 0,
            "context": "catalog titles",
        },
        "catalog_free_to_play_titles": {
            "correct": int(free_titles),
            "naive": int(missing_price_titles),
            "tol": 0,
            "context": "free-to-play titles",
        },
        "catalog_free_2013_2017_titles": {
            "correct": release_slice[1],
            "naive": release_slice[2],
            "tol": 0,
            "context": "free-to-play titles",
        },
        "review_rows": {
            "correct": int(review_rows),
            "naive": None,
            "tol": 0,
            "context": "review rows",
        },
        "review_free_acquisition_disclosures": {
            "correct": int(free_reviews),
            "naive": int(nonpurchase_reviews),
            "tol": 0,
            "context": "free-acquisition reviews",
        },
        "review_free_2026_04": {
            "correct": month_rows["2026-04"][1],
            "naive": month_rows["2026-04"][2],
            "tol": 0,
            "context": "free-acquisition reviews",
        },
        "review_free_2026_05": {
            "correct": month_rows["2026-05"][1],
            "naive": month_rows["2026-05"][2],
            "tol": 0,
            "context": "free-acquisition reviews",
        },
        "review_projection_mismatches": {
            "correct": int(projection_mismatches),
            "naive": None,
            "tol": 0,
            "context": "review flag mismatches",
        },
    }
    return {
        "task_id": "steam_public_user_behavior_foundation.12",
        "answer": {
            "free_to_play_titles": int(free_titles),
            "free_acquisition_reviews": int(free_reviews),
        },
        "cross_check": "agree:dim_game is_free and appid enumeration; review fact and purchase-signal projection",
        "fingerprints": fingerprints,
    }


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True, separators=(",", ":")))
