import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb


DB_DIR = f"{_DATA_ROOT}/us_automotive_quality_supply_chain"
DB_PATH = os.path.join(DB_DIR, "output/duckdb/us_automotive_quality_supply_chain.duckdb")
TASK_ID = "us_automotive_quality_supply_chain.18"


def main():
    os.chdir(DB_DIR)
    con = duckdb.connect(DB_PATH, read_only=True)

    source_rows = con.execute(
        "SELECT COUNT(*) FROM fact_manufacturer_communication"
    ).fetchone()[0]
    applicability_rows = con.execute(
        """
        SELECT COUNT(*)
        FROM fact_manufacturer_communication
        CROSS JOIN UNNEST(string_split(model_year, ',')) AS u(tok)
        WHERE TRIM(tok) = '2024'
        """
    ).fetchone()[0]
    communication_count = con.execute(
        """
        SELECT COUNT(DISTINCT nhtsa_id_number)
        FROM fact_manufacturer_communication
        CROSS JOIN UNNEST(string_split(model_year, ',')) AS u(tok)
        WHERE TRIM(tok) = '2024'
        """
    ).fetchone()[0]
    repeated_rows = applicability_rows - communication_count
    scalar_row_count = con.execute(
        """
        SELECT COUNT(*)
        FROM fact_manufacturer_communication
        WHERE model_year LIKE '%2024%'
        """
    ).fetchone()[0]

    grouped_count = con.execute(
        """
        SELECT COUNT(*)
        FROM (
          SELECT nhtsa_id_number
          FROM fact_manufacturer_communication
          CROSS JOIN UNNEST(string_split(model_year, ',')) AS u(tok)
          WHERE TRIM(tok) = '2024'
          GROUP BY nhtsa_id_number
        )
        """
    ).fetchone()[0]

    assert source_rows == 6000
    assert applicability_rows == 2110
    assert scalar_row_count == 2110
    assert communication_count == 256
    assert grouped_count == communication_count
    assert repeated_rows == 1854
    assert scalar_row_count != communication_count

    answer = {
        "communication_count": int(communication_count),
        "applicability_rows": int(applicability_rows),
    }
    fingerprints = {
        "source_rows": {"correct": int(source_rows), "naive": None, "tol": 0, "context": "rows"},
        "year_2024_applicability_rows": {"correct": int(applicability_rows), "naive": None, "tol": 0, "context": "rows"},
        "distinct_2024_communications": {"correct": int(communication_count), "naive": int(scalar_row_count), "tol": 0, "context": "communications"},
        "grouped_2024_communications": {"correct": int(grouped_count), "naive": int(scalar_row_count), "tol": 0, "context": "communications"},
        "repeated_2024_product_rows": {"correct": int(repeated_rows), "naive": 0, "tol": 0, "context": "rows"},
    }

    answer.update({})
    result = {
        "task_id": TASK_ID,
        "answer": answer,
        "cross_check": "agree:2024 exploded applicability and grouped NHTSA communication identities",
        "fingerprints": fingerprints,
    }
    print(json.dumps(result, separators=(",", ":"), sort_keys=True))


if __name__ == "__main__":
    main()
