import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb


DB_DIR = f"{_DATA_ROOT}/us_automotive_quality_supply_chain"
TASK_ID = "us_automotive_quality_supply_chain.16"


def main():
    os.chdir(DB_DIR)
    db_path = os.path.join(DB_DIR, "output/duckdb/us_automotive_quality_supply_chain.duckdb")
    con = duckdb.connect(db_path, read_only=True)

    row_count = con.execute("SELECT COUNT(*) FROM fact_recall_campaign").fetchone()[0]
    campaign_count = con.execute(
        "SELECT COUNT(DISTINCT nhtsa_campaign_number) FROM fact_recall_campaign"
    ).fetchone()[0]
    grouped_campaign_count = con.execute(
        """
        SELECT COUNT(*)
        FROM (
          SELECT nhtsa_campaign_number
          FROM fact_recall_campaign
          GROUP BY nhtsa_campaign_number
        )
        """
    ).fetchone()[0]
    duplicate_rows = row_count - grouped_campaign_count
    raw_units = con.execute(
        """
        SELECT SUM(TRY_CAST(potential_units_affected AS BIGINT))
        FROM fact_recall_campaign
        """
    ).fetchone()[0]
    campaign_units = con.execute(
        """
        SELECT SUM(campaign_units)
        FROM (
          SELECT nhtsa_campaign_number,
                 MAX(TRY_CAST(potential_units_affected AS BIGINT)) AS campaign_units
          FROM fact_recall_campaign
          GROUP BY nhtsa_campaign_number
        )
        """
    ).fetchone()[0]

    assert row_count == 221023
    assert campaign_count == 3814
    assert grouped_campaign_count == campaign_count
    assert duplicate_rows == 217209
    assert raw_units == 119491854287
    assert campaign_units == 155453602
    assert raw_units != campaign_units

    independent_units = con.execute(
        """
        SELECT SUM(TRY_CAST(potential_units_affected AS BIGINT))
        FROM (
          SELECT nhtsa_campaign_number, potential_units_affected,
                 ROW_NUMBER() OVER (
                   PARTITION BY nhtsa_campaign_number
                   ORDER BY TRY_CAST(potential_units_affected AS BIGINT) DESC,
                            recall_row_id
                 ) AS rn
          FROM fact_recall_campaign
        )
        WHERE rn = 1
        """
    ).fetchone()[0]
    assert independent_units == campaign_units

    answer = {
        "campaign_count": int(campaign_count),
        "campaign_groups": int(grouped_campaign_count),
        "archive_total": round(float(campaign_units), 2),
        "source_rows": int(row_count),
        "record_count_adjustment": int(duplicate_rows),
        "raw_product_units": int(raw_units),
    }
    fingerprints = {
        "source_rows": {
            "correct": int(row_count), "naive": None, "tol": 0, "context": "rows"
        },
        "campaign_groups": {
            "correct": int(grouped_campaign_count),
            "naive": int(row_count),
            "tol": 0,
            "context": "campaigns",
        },
        "record_count_adjustment": {
            "correct": int(duplicate_rows), "naive": 0, "tol": 0, "context": "rows"
        },
        "raw_product_units": {
            "correct": int(raw_units), "naive": None, "tol": 0, "context": "vehicles"
        },
        "campaign_units": {
            "correct": int(campaign_units),
            "naive": int(raw_units),
            "tol": 0,
            "context": "vehicles",
        },
        "independent_campaign_units": {
            "correct": int(independent_units),
            "naive": int(raw_units),
            "tol": 0,
            "context": "vehicles",
        },
    }
    result = {
        "task_id": TASK_ID,
        "answer": answer,
        "cross_check": "agree:campaign MAX units and deterministic row-number selection",
        "fingerprints": fingerprints,
    }
    print(json.dumps(result, separators=(",", ":"), sort_keys=True))


if __name__ == "__main__":
    main()
