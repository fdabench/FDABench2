import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import re

import duckdb


DB_DIR = f"{_DATA_ROOT}/us_automotive_quality_supply_chain"
TASK_ID = "us_automotive_quality_supply_chain.11"


def main():
    os.chdir(DB_DIR)
    db_path = os.path.join(DB_DIR, "output/duckdb/us_automotive_quality_supply_chain.duckdb")
    con = duckdb.connect(db_path, read_only=True)

    row_count, campaign_count = con.execute(
        "SELECT COUNT(*), COUNT(DISTINCT nhtsa_campaign_number) FROM fact_recall_campaign"
    ).fetchone()
    unknown_year_rows = con.execute(
        "SELECT COUNT(*) FROM fact_recall_campaign WHERE model_year = '9999'"
    ).fetchone()[0]
    known_year_rows = con.execute(
        "SELECT COUNT(*) FROM fact_recall_campaign WHERE model_year IS NOT NULL AND model_year <> '9999'"
    ).fetchone()[0]
    dated_rows = con.execute(
        "SELECT COUNT(*) FROM fact_recall_campaign WHERE regexp_matches(nhtsa_campaign_number, '^[0-9]{2}')"
    ).fetchone()[0]
    year_2020_rows = con.execute(
        "SELECT COUNT(*) FROM fact_recall_campaign WHERE substr(nhtsa_campaign_number,1,2)='20'"
    ).fetchone()[0]
    year_2024_rows = con.execute(
        "SELECT COUNT(*) FROM fact_recall_campaign WHERE substr(nhtsa_campaign_number,1,2)='24'"
    ).fetchone()[0]

    dedup_units = con.execute(
        """
        SELECT SUM(campaign_units) FROM (
          SELECT nhtsa_campaign_number,
                 MAX(TRY_CAST(potential_units_affected AS BIGINT)) AS campaign_units
          FROM fact_recall_campaign
          GROUP BY nhtsa_campaign_number
        )
        """
    ).fetchone()[0]

    ids = [r[0] for r in con.execute(
        "SELECT nhtsa_campaign_number FROM fact_recall_campaign ORDER BY recall_row_id"
    ).fetchall()]
    python_dated_rows = sum(bool(re.match(r"^[0-9]{2}", str(cid))) for cid in ids)

    assert row_count == 221023
    assert campaign_count == 3814
    assert unknown_year_rows == 3450
    assert known_year_rows == 217573
    assert dated_rows == 221023
    assert year_2020_rows == 50383
    assert year_2024_rows == 34015
    assert dedup_units == 155453602
    assert python_dated_rows == dated_rows

    naive_dated_rows = con.execute(
        "SELECT COUNT(*) FROM fact_recall_campaign WHERE report_received_date IS NOT NULL AND report_received_date <> ''"
    ).fetchone()[0]
    naive_known_year_rows = con.execute(
        "SELECT COUNT(*) FROM fact_recall_campaign WHERE model_year IS NOT NULL"
    ).fetchone()[0]
    naive_unknown_year_rows = row_count - naive_known_year_rows
    assert dated_rows != naive_dated_rows
    assert known_year_rows != naive_known_year_rows

    answer = {
        "patched": True,
        "rows_with_event_date": int(dated_rows),
        "year_scope_intact": bool(known_year_rows == row_count - unknown_year_rows),
    }
    fingerprints = {
        "source_rows": {"correct": int(row_count), "naive": None, "tol": 0, "context": "rows"},
        "dated_recall_rows": {"correct": int(dated_rows), "naive": int(naive_dated_rows), "tol": 0, "context": "dated rows"},
        "known_model_year_rows": {"correct": int(known_year_rows), "naive": int(naive_known_year_rows), "tol": 0, "context": "known-year rows"},
        "unknown_model_year_rows": {"correct": int(unknown_year_rows), "naive": int(naive_unknown_year_rows), "tol": 0, "context": "unknown-year rows"},
        "campaign_year_2020_rows": {"correct": int(year_2020_rows), "naive": None, "tol": 0, "context": "2020 rows"},
        "campaign_year_2024_rows": {"correct": int(year_2024_rows), "naive": None, "tol": 0, "context": "2024 rows"},
        "campaign_dedup_units": {"correct": int(dedup_units), "naive": None, "tol": 0, "context": "vehicles"},
    }
    print(json.dumps({
        "task_id": TASK_ID,
        "answer": answer,
        "cross_check": "agree:campaign-prefix date recovery and independent Python prefix count",
        "fingerprints": fingerprints,
    }, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
