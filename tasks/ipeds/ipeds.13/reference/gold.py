import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import math
import os

import duckdb


os.chdir(f"{_DATA_ROOT}/ipeds")
con = duckdb.connect("output/duckdb/ipeds.duckdb", read_only=True)

row = con.execute(
    """
    SELECT
      count(*) AS snapshot_rows,
      count(*) FILTER (WHERE control IN ('2','3')) AS private_rows,
      count(*) FILTER (
        WHERE control IN ('2','3') AND try_cast(completion_c150_4 AS DOUBLE) IS NOT NULL
      ) AS available_rows,
      count(*) FILTER (
        WHERE control IN ('2','3') AND try_cast(completion_c150_4 AS DOUBLE) IS NULL
      ) AS unavailable_rows,
      avg(try_cast(completion_c150_4 AS DOUBLE)) FILTER (
        WHERE control IN ('2','3') AND try_cast(completion_c150_4 AS DOUBLE) IS NOT NULL
      ) AS private_rate,
      avg(try_cast(completion_c150_4 AS DOUBLE)) FILTER (WHERE control='2') AS nonprofit_rate,
      count(*) FILTER (
        WHERE control='2' AND try_cast(completion_c150_4 AS DOUBLE) IS NOT NULL
      ) AS nonprofit_available
    FROM fact_scorecard_institution
    """
).fetchone()
snapshot_rows, private_rows, available_rows, unavailable_rows, private_rate, nonprofit_rate, nonprofit_available = row
assert snapshot_rows == 6273
assert private_rows == 4226
assert available_rows == 1456
assert unavailable_rows == 2770
assert private_rate is not None and math.isfinite(private_rate)
assert nonprofit_rate is not None and math.isfinite(nonprofit_rate)
assert available_rows + unavailable_rows == private_rows
rounded_rate = round(float(private_rate), 4)
assert rounded_rate == 0.55

records = con.execute(
    "SELECT control, completion_c150_4 FROM fact_scorecard_institution ORDER BY unitid"
).fetchall()
private_values = []
nonprofit_values = []
for control, raw in records:
    try:
        value = float(raw)
    except (TypeError, ValueError):
        value = None
    if control in ("2", "3"):
        if value is None or not math.isfinite(value):
            continue
        private_values.append(value)
        if control == "2":
            nonprofit_values.append(value)
assert len(private_values) == available_rows
assert len(nonprofit_values) == nonprofit_available
python_rate = sum(private_values) / len(private_values)
python_nonprofit_rate = sum(nonprofit_values) / len(nonprofit_values)
assert abs(python_rate - float(private_rate)) < 1e-12
assert abs(python_nonprofit_rate - float(nonprofit_rate)) < 1e-12
assert abs(float(private_rate) - float(nonprofit_rate)) > 1e-6

fingerprints = {
    "snapshot_rows": {"correct": int(snapshot_rows), "naive": None, "tol": 0, "context": "rows"},
    "private_control_rows": {"correct": int(private_rows), "naive": int(con.execute("SELECT count(*) FROM fact_scorecard_institution WHERE control='2'").fetchone()[0]), "tol": 0, "context": "private institutions"},
    "available_private_rates": {"correct": int(available_rows), "naive": int(nonprofit_available), "tol": 0, "context": "available rates"},
    "unavailable_private_rates": {"correct": int(unavailable_rows), "naive": None, "tol": 0, "context": "unavailable rates"},
    "private_completion_mean": {"correct": float(private_rate), "naive": float(nonprofit_rate), "tol": 1e-10, "context": "completion rate"},
}
assert fingerprints["private_control_rows"]["correct"] != fingerprints["private_control_rows"]["naive"]
assert fingerprints["available_private_rates"]["correct"] != fingerprints["available_private_rates"]["naive"]
assert abs(fingerprints["private_completion_mean"]["correct"] - fingerprints["private_completion_mean"]["naive"]) > fingerprints["private_completion_mean"]["tol"]

answer = {"private_rows": int(private_rows), "institutions": int(available_rows),
          "unavailable_rates": int(unavailable_rows),
          "private_completion_rate": rounded_rate,
          "nonprofit_available": int(nonprofit_available)}
print(json.dumps({
    "task_id": "ipeds.13",
    "answer": answer,
    "cross_check": "agree:DuckDB aggregate and independent Python recomputation; NA exclusion and private-scope contrast verified",
    "fingerprints": fingerprints,
}, sort_keys=True, separators=(",", ":")))
