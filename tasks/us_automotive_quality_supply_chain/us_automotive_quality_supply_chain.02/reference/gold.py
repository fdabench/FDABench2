import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
from decimal import Decimal, ROUND_HALF_UP

import duckdb


TASK_ID = "us_automotive_quality_supply_chain.02"
SCENARIO_ROOT = f"{_DATA_ROOT}/us_automotive_quality_supply_chain"
DB_PATH = os.path.join(SCENARIO_ROOT, "output/duckdb/us_automotive_quality_supply_chain.duckdb")


def main():
    os.chdir(SCENARIO_ROOT)
    con = duckdb.connect(database=DB_PATH, read_only=True)

    row_count = con.execute(
        "SELECT COUNT(*) FROM fact_defect_investigation"
    ).fetchone()[0]
    distinct_investigations = con.execute(
        """
        SELECT COUNT(DISTINCT NULLIF(TRIM(investigation_row_id), ''))
        FROM fact_defect_investigation
        """
    ).fetchone()[0]
    identifierless_rows = con.execute(
        """
        SELECT COUNT(*)
        FROM fact_defect_investigation
        WHERE investigation_row_id IS NULL OR TRIM(investigation_row_id) = ''
        """
    ).fetchone()[0]
    identifierless_share_raw = identifierless_rows / row_count
    identifierless_share = float(
        Decimal(str(identifierless_share_raw)).quantize(
            Decimal("0.0001"), rounding=ROUND_HALF_UP
        )
    )

    grouped_total = con.execute(
        """
        SELECT COALESCE(SUM(n), 0)
        FROM (
          SELECT source_file, COUNT(*) AS n
          FROM fact_defect_investigation
          GROUP BY source_file
        )
        """
    ).fetchone()[0]
    source_investigation_rows = con.execute(
        """
        SELECT COUNT(*)
        FROM fact_defect_investigation
        WHERE source_file LIKE '%nhtsa_investigations_flat%'
        """
    ).fetchone()[0]
    raw_investigation_rows = con.execute(
        """
        SELECT COUNT(*)
        FROM read_csv_auto(
          'output/datasets/nhtsa_investigations_flat/raw/FLAT_INV_extracted/FLAT_INV.txt',
          union_by_name=true, all_varchar=true
        )
        """
    ).fetchone()[0]

    assert row_count == 777700
    assert distinct_investigations == 154019
    assert identifierless_rows == 623681
    assert grouped_total == row_count
    assert source_investigation_rows == distinct_investigations == raw_investigation_rows
    assert round(identifierless_share_raw, 4) == identifierless_share == 0.802

    naive_distinct_investigations = row_count
    naive_identifierless_share = 0.0
    assert naive_distinct_investigations != distinct_investigations
    assert naive_identifierless_share != identifierless_share

    fingerprints = {
        "mounted_rows": {
            "correct": row_count,
            "naive": None,
            "tol": 0,
            "context": "row_count",
        },
        "distinct_nonempty_investigation_ids": {
            "correct": distinct_investigations,
            "naive": None,
            "tol": 0,
            "context": "investigations",
        },
        "keyed_population": {
            "correct": source_investigation_rows,
            "naive": None,
            "tol": 0,
            "context": "investigations",
        },
        "coverage_rows": {
            "correct": identifierless_rows,
            "naive": 0,
            "tol": 0,
            "context": "rows",
        },
        "identifierless_share": {
            "correct": identifierless_share_raw,
            "naive": naive_identifierless_share,
            "tol": 1e-9,
            "context": "share",
        },
        "identifierless_share_rounded": {
            "correct": identifierless_share,
            "naive": naive_identifierless_share,
            "tol": 0.00005,
            "context": "share",
        },
        "crosscheck_rows": {"correct": int(source_investigation_rows), "naive": int(row_count), "tol": 0, "context": "source rows"},
        "duplicate_nonempty_ids": {
            "correct": con.execute(
                """
                SELECT COUNT(*)
                FROM (
                  SELECT TRIM(investigation_row_id) AS id
                  FROM fact_defect_investigation
                  WHERE investigation_row_id IS NOT NULL
                    AND TRIM(investigation_row_id) <> ''
                  GROUP BY 1
                  HAVING COUNT(*) > 1
                )
                """
            ).fetchone()[0],
            "naive": None,
            "tol": 0,
            "context": "IDs",
        },
    }
    assert fingerprints["duplicate_nonempty_ids"]["correct"] == 0

    answer = {
        "row_count": row_count,
        "distinct_investigations": distinct_investigations,
        "coverage_share": identifierless_share,
        "coverage_rows": identifierless_rows,
        "crosscheck_rows": source_investigation_rows,
    }
    out = {
        "task_id": TASK_ID,
        "answer": answer,
        "cross_check": "agree:mounted source-file grouping and raw FLAT_INV keyed-row count",
        "fingerprints": fingerprints,
    }
    print(json.dumps(out, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
