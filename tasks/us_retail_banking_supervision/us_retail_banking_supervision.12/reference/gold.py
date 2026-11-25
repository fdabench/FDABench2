import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb


os.chdir(f"{_DATA_ROOT}/us_retail_banking_supervision")
con = duckdb.connect(
    "output/duckdb/us_retail_banking_supervision.duckdb", read_only=True
)

occ_rows = con.execute(
    "SELECT count(*) FROM fact_occ_enforcement_action"
).fetchone()[0]
assert occ_rows == 697
occ_charters = con.execute(
    "SELECT count(DISTINCT charter_number) FROM fact_occ_enforcement_action"
).fetchone()[0]
assert occ_charters == 221

bridge_sql = """
WITH matched AS (
  SELECT o.charter_number, d.bank_id, d.fdic_cert
  FROM fact_occ_enforcement_action AS o
  JOIN dim_bank_institution AS d
    ON try_cast(d.charter_number AS DOUBLE) = o.charter_number
)
SELECT
  count(*) AS bridge_rows,
  count(DISTINCT bank_id) AS distinct_institutions,
  count(*) FILTER (WHERE NULLIF(trim(fdic_cert), '') IS NOT NULL)
    AS financially_linked_rows,
  count(*) FILTER (WHERE NULLIF(trim(fdic_cert), '') IS NULL)
    AS certificate_missing_rows
FROM matched
"""
bridge_rows, distinct_institutions, financially_linked_rows, certificate_missing_rows = (
    con.execute(bridge_sql).fetchone()
)
assert bridge_rows == occ_rows == 697
assert distinct_institutions == occ_charters == 221
assert financially_linked_rows == 0
assert certificate_missing_rows == 697
bridge_row_delta = int(bridge_rows - occ_rows)
assert bridge_row_delta == 0

check_rows, check_institutions, check_financial_rows = con.execute(
    """
    SELECT
      (SELECT count(*)
         FROM fact_occ_enforcement_action o
        WHERE EXISTS (
          SELECT 1 FROM dim_bank_institution d
           WHERE try_cast(d.charter_number AS DOUBLE) = o.charter_number
        )),
      (SELECT count(DISTINCT o.charter_number)
         FROM fact_occ_enforcement_action o
        WHERE EXISTS (
          SELECT 1 FROM dim_bank_institution d
           WHERE try_cast(d.charter_number AS DOUBLE) = o.charter_number
        )),
      (SELECT count(*)
         FROM fact_occ_enforcement_action o
        WHERE EXISTS (
          SELECT 1 FROM dim_bank_institution d
           WHERE try_cast(d.charter_number AS DOUBLE) = o.charter_number
             AND NULLIF(trim(d.fdic_cert), '') IS NOT NULL
        ))
    """
).fetchone()
assert (check_rows, check_institutions, check_financial_rows) == (
    bridge_rows,
    distinct_institutions,
    financially_linked_rows,
)

naive_financial_rows = bridge_rows
naive_distinct_institutions = occ_rows
assert naive_financial_rows != financially_linked_rows
assert naive_distinct_institutions != distinct_institutions

answer = {
    "matched_action_rows": int(bridge_rows),
    "distinct_institutions": int(distinct_institutions),
    "financially_linked_rows": int(financially_linked_rows),
    "coverage_statement": "no_fdic_financial_continuation",
    "occ_action_rows": int(occ_rows),
    "certificate_missing_rows": int(certificate_missing_rows),
    "bridge_row_delta": bridge_row_delta,
}
fingerprints = {
    "occ_action_rows": {
        "correct": int(occ_rows),
        "naive": None,
        "tol": 0,
        "context": "OCC rows",
    },
    "bridge_distinct_institutions": {
        "correct": int(distinct_institutions),
        "naive": int(naive_distinct_institutions),
        "tol": 0,
        "context": "institutions",
    },
    "charter_bridge_rows": {
        "correct": int(bridge_rows),
        "naive": None,
        "tol": 0,
        "context": "charter bridge rows",
    },
    "fdic_certificate_rows": {
        "correct": int(financially_linked_rows),
        "naive": int(naive_financial_rows),
        "tol": 0,
        "context": "FDIC certificate rows",
    },
    "certificate_missing_rows": {
        "correct": int(certificate_missing_rows),
        "naive": None,
        "tol": 0,
        "context": "certificate missing rows",
    },
    "bridge_row_delta": {
        "correct": bridge_row_delta,
        "naive": None,
        "tol": 0,
        "context": "bridge row delta",
    },
}
print(
    json.dumps(
        {
            "task_id": "us_retail_banking_supervision.12",
            "answer": answer,
            "cross_check": "agree:charter-bridge",
            "fingerprints": fingerprints,
        },
        separators=(",", ":"),
    )
)
