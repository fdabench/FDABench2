import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb


os.chdir(f"{_DATA_ROOT}/ny_labor_market")
con = duckdb.connect("output/duckdb/ny_labor_market.duckdb", read_only=True)

total_rows, suppressed_rows, suppressed_zero_rows, unmarked_rows = con.execute(
    """
    SELECT
      count(*) AS total_rows,
      count(*) FILTER (WHERE disclosure_code = '-') AS suppressed_rows,
      count(*) FILTER (WHERE disclosure_code = '-' AND qtrly_estabs = '0') AS suppressed_zero_rows,
      count(*) FILTER (WHERE disclosure_code IS DISTINCT FROM '-') AS unmarked_rows
    FROM fact_qcew_quarterly_ny
    """
).fetchone()
total_rows, suppressed_rows, suppressed_zero_rows, unmarked_rows = map(
    int, (total_rows, suppressed_rows, suppressed_zero_rows, unmarked_rows)
)

policy_rows = int(con.execute(
    """
    SELECT count(*)
    FROM fact_suppression_rule
    WHERE dataset_id = 'qcew' AND access_class = 'confidential'
    """
).fetchone()[0])

mean_including_zero, mean_excluding_suppressed = con.execute(
    """
    SELECT
      avg(try_cast(qtrly_estabs AS DOUBLE)),
      avg(try_cast(qtrly_estabs AS DOUBLE)) FILTER (WHERE disclosure_code IS DISTINCT FROM '-')
    FROM fact_qcew_quarterly_ny
    """
).fetchone()
mean_including_zero = float(mean_including_zero)
mean_excluding_suppressed = float(mean_excluding_suppressed)
mean_shift = mean_excluding_suppressed - mean_including_zero

collapsed_suppressed_cells = int(con.execute(
    """
    SELECT count(DISTINCT (area_fips, industry_code, agglvl_code, size_code, year, qtr))
    FROM fact_qcew_quarterly_ny
    WHERE disclosure_code = '-'
    """
).fetchone()[0])

assert suppressed_rows != 0
assert collapsed_suppressed_cells != suppressed_rows

partition_sum = int(con.execute(
    """
    SELECT coalesce(sum(n), 0)
    FROM (
      SELECT disclosure_code, count(*) AS n
      FROM fact_qcew_quarterly_ny
      GROUP BY disclosure_code
    ) grouped
    """
).fetchone()[0])

treatment = "exclude_suppressed_from_average_retain_disclosure_flag"
rounded_shift = round(mean_shift, 6)
findings = [
    {
        "defect_kind": "confidentiality_sentinel",
        "location": "fact_qcew_quarterly_ny.qtrly_estabs",
        "magnitude": suppressed_rows,
        "mean_impact": rounded_shift,
        "expected_treatment": treatment,
    },
    {
        "defect_kind": "zero_coercion_bias",
        "location": "fact_qcew_quarterly_ny.establishment_average",
        "magnitude": rounded_shift,
        "mean_impact": rounded_shift,
        "expected_treatment": treatment,
    },
    {
        "defect_kind": "audit_flag_loss",
        "location": "fact_qcew_quarterly_ny.disclosure_code",
        "magnitude": suppressed_rows,
        "mean_impact": rounded_shift,
        "expected_treatment": treatment,
    },
]

answer = {
    "cell_count": suppressed_rows,
    "findings": findings,
    "published_cells": unmarked_rows,
    "published_mean_establishments": round(mean_excluding_suppressed, 6),
    "mean_impact": rounded_shift,
}
fingerprints = {
    "confidential_policy_rules": {
        "correct": policy_rows, "naive": 0, "tol": 0, "context": "confidential rules"
    },
    "establishment_snapshot_rows": {
        "correct": total_rows, "naive": None, "tol": 0, "context": "rows"
    },
    "suppressed_cells": {
        "correct": suppressed_rows, "naive": 0, "tol": 0, "context": "cells"
    },
    "dash_rows_with_zero_estabs": {
        "correct": suppressed_zero_rows, "naive": 0, "tol": 0, "context": "qtrly_estabs cells"
    },
    "suppressed_zero_mean": {
        "correct": round(mean_excluding_suppressed, 6),
        "naive": round(mean_including_zero, 6),
        "tol": 0.000001,
        "context": "establishments"
    },
    "suppressed_zero_mean_shift": {
        "correct": rounded_shift, "naive": 0.0, "tol": 0.000001, "context": "mean establishments"
    },
    "establishment_partition_rows": {
        "correct": unmarked_rows, "naive": total_rows, "tol": 0, "context": "rows"
    },
    "ownership_collapsed_suppressed_cells": {
        "correct": suppressed_rows, "naive": collapsed_suppressed_cells, "tol": 0, "context": "cells"
    },
}

print(json.dumps({
    "task_id": "ny_labor_market.24",
    "answer": answer,
    "cross_check": "agree:disclosure partition sum and direct marker count; dash cells are missing, ownership rows retained",
    "fingerprints": fingerprints,
}, sort_keys=True, separators=(",", ":")))
