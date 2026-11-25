#!/usr/bin/env python3
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb


SCENARIO = f"{_DATA_ROOT}/ipeds"
DB_PATH = "output/duckdb/ipeds.duckdb"


def main() -> None:
    os.chdir(SCENARIO)
    con = duckdb.connect(DB_PATH, read_only=True)
    row = con.execute(
        """
        SELECT COUNT(*) AS total_rows,
               COUNT(*) FILTER (WHERE completion_c150_4 = 'NA') AS unavailable_rows,
               COUNT(*) FILTER (WHERE completion_c150_4 <> 'NA') AS available_rows,
               SUM(TRY_CAST(completion_c150_4 AS DOUBLE)) AS available_sum,
               AVG(TRY_CAST(completion_c150_4 AS DOUBLE)) AS available_mean,
               AVG(COALESCE(TRY_CAST(completion_c150_4 AS DOUBLE), 0.0)) AS zero_filled_mean
        FROM fact_scorecard_institution
        """
    ).fetchone()
    total_rows, unavailable_rows, available_rows, available_sum, available_mean, zero_filled_mean = row
    total_rows, unavailable_rows, available_rows = map(int, (total_rows, unavailable_rows, available_rows))
    available_sum, available_mean, zero_filled_mean = map(float, (available_sum, available_mean, zero_filled_mean))

    values = [r[0] for r in con.execute(
        "SELECT completion_c150_4 FROM fact_scorecard_institution ORDER BY unitid"
    ).fetchall()]
    py_unavailable = sum(v == "NA" for v in values)
    py_available = [float(v) for v in values if v != "NA"]
    py_mean = sum(py_available) / len(py_available)
    assert len(values) == total_rows
    assert py_unavailable == unavailable_rows
    assert len(py_available) == available_rows
    assert abs(py_mean - available_mean) < 1e-12

    assert total_rows == 6273
    assert unavailable_rows == 4010
    assert available_rows == 2263
    assert round(available_sum, 4) == 1179.5279
    assert round(available_mean, 10) == 0.5212231109
    assert round(zero_filled_mean, 10) == 0.1880325044
    assert available_mean != zero_filled_mean

    findings = [{
        "defect_kind": "unavailable_sentinel",
        "location": "fact_scorecard_institution.completion_c150_4",
        "magnitude": unavailable_rows,
    }]
    fingerprints = {
        "snapshot_rows": {"correct": total_rows, "naive": None, "tol": 0, "context": "rows"},
        "available_records": {"correct": available_rows, "naive": total_rows, "tol": 0, "context": "records"},
        "unavailable_na_records": {"correct": unavailable_rows, "naive": 0, "tol": 0, "context": "records"},
        "available_records": {"correct": available_rows, "naive": total_rows, "tol": 0, "context": "records"},
        "available_sum_rate": {"correct": round(available_sum, 4), "naive": None, "tol": 0.00005, "context": "rate sum"},
        "available_mean_rate": {"correct": round(available_mean, 4), "naive": round(zero_filled_mean, 4), "tol": 0.00005, "context": "mean rate"},
        "zero_filled_mean_rate": {"correct": round(available_mean, 4), "naive": round(zero_filled_mean, 4), "tol": 0.00005, "context": "completion rate"},
        "availability_partition_rows": {"correct": available_rows + unavailable_rows, "naive": None, "tol": 0, "context": "rows"},
    }
    for ref, fp in fingerprints.items():
        if fp["naive"] is not None:
            assert abs(fp["correct"] - fp["naive"]) > fp["tol"], ref

    print(json.dumps({
        "task_id": "ipeds.03",
        "answer": {"available_mean": round(available_mean, 4), "available_records": available_rows, "unavailable_records": unavailable_rows, "findings": findings},
        "cross_check": "agree:sentinel-filtered SQL aggregate and ordered Python recomputation",
        "fingerprints": fingerprints,
    }, sort_keys=True, separators=(",", ":")))
    con.close()


if __name__ == "__main__":
    main()
