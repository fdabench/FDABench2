import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb


SCENARIO = f"{_DATA_ROOT}/steam_public_user_behavior_foundation"
DB = os.path.join(SCENARIO, "output", "duckdb", "steam_public_user_behavior_foundation.duckdb")


def main():
    os.chdir(SCENARIO)
    con = duckdb.connect(DB, read_only=True)

    current_rows, current_positive, current_helpful = con.execute(
        """
        SELECT COUNT(*)::BIGINT,
               SUM(CASE WHEN LOWER(voted_up) = 'true' THEN 1 ELSE 0 END)::BIGINT,
               SUM(CASE WHEN TRY_CAST(votes_up AS INTEGER) > 0 THEN 1 ELSE 0 END)::BIGINT
        FROM fact_steam_review
        """
    ).fetchone()
    assert current_rows == 15999
    assert current_positive == 13548
    assert current_helpful == 1668
    assert current_positive != current_helpful

    historical_rows, historical_positive, historical_helpful = con.execute(
        """
        SELECT COUNT(*)::BIGINT,
               SUM(CASE WHEN LOWER(TRIM(recommendation)) = 'recommended' THEN 1 ELSE 0 END)::BIGINT,
               SUM(CASE WHEN TRY_CAST(helpful AS INTEGER) > 0 THEN 1 ELSE 0 END)::BIGINT
        FROM fact_zenodo_historical_steam_review
        WHERE SUBSTR(date_posted, 1, 4) = '2018'
        """
    ).fetchone()
    assert historical_rows == 127064
    assert historical_positive == 82708
    assert historical_helpful == 9210
    assert historical_positive != historical_helpful

    current_values = con.execute(
        "SELECT voted_up, votes_up FROM fact_steam_review ORDER BY recommendationid"
    ).fetchall()
    py_current_positive = sum(1 for voted, _ in current_values if str(voted).lower() == "true")
    py_current_helpful = sum(
        1 for _, votes in current_values
        if votes is not None and str(votes).strip().lstrip('-').isdigit() and int(votes) > 0
    )
    historical_values = con.execute(
        """
        SELECT recommendation, helpful
        FROM fact_zenodo_historical_steam_review
        WHERE SUBSTR(date_posted, 1, 4) = '2018'
        ORDER BY zenodo_review_id
        """
    ).fetchall()
    py_historical_positive = sum(
        1 for recommendation, _ in historical_values
        if str(recommendation).strip().lower() == "recommended"
    )
    py_historical_helpful = sum(
        1 for _, helpful in historical_values
        if helpful is not None and str(helpful).strip().lstrip('-').isdigit() and int(helpful) > 0
    )
    assert py_current_positive == current_positive
    assert py_current_helpful == current_helpful
    assert py_historical_positive == historical_positive
    assert py_historical_helpful == historical_helpful

    current_partition_rows = con.execute(
        """
        SELECT SUM(CASE WHEN LOWER(voted_up) IN ('true', 'false') THEN 1 ELSE 0 END)::BIGINT
        FROM fact_steam_review
        """
    ).fetchone()[0]
    historical_partition_rows = con.execute(
        """
        SELECT SUM(CASE WHEN LOWER(TRIM(recommendation)) IN ('recommended', 'not recommended') THEN 1 ELSE 0 END)::BIGINT
        FROM fact_zenodo_historical_steam_review
        WHERE SUBSTR(date_posted, 1, 4) = '2018'
        """
    ).fetchone()[0]
    assert current_partition_rows == 15999
    assert historical_partition_rows == 127064

    fingerprints = {
        "current_review_rows": {"correct": int(current_rows), "naive": None, "tol": 0, "context": "current review rows"},
        "current_positive_recommendations": {"correct": int(current_positive), "naive": int(current_helpful), "tol": 0, "context": "current recommendation reviews"},
        "historical_2018_review_rows": {"correct": int(historical_rows), "naive": None, "tol": 0, "context": "2018 historical reviews"},
        "historical_2018_positive_recommendations": {"correct": int(historical_positive), "naive": int(historical_helpful), "tol": 0, "context": "2018 recommendation reviews"},
        "current_sentiment_partition_rows": {"correct": int(current_partition_rows), "naive": int(current_positive), "tol": 0, "context": "current sentiment rows"},
        "historical_sentiment_partition_rows": {"correct": int(historical_partition_rows), "naive": int(historical_positive), "tol": 0, "context": "2018 sentiment rows"}
    }
    answer = {"positive_recommendations": int(current_positive)}
    print(json.dumps({"task_id": "steam_public_user_behavior_foundation.11", "answer": answer, "cross_check": "agree:SQL aggregation and independent ordered Python recount across current and 2018 sources", "fingerprints": fingerprints}, sort_keys=False))


if __name__ == "__main__":
    main()
