import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
from decimal import Decimal, ROUND_HALF_UP

import duckdb

os.chdir(f"{_DATA_ROOT}/us_aviation_ops")
db_path = "output/duckdb/us_aviation_ops.duckdb"
con = duckdb.connect(db_path, read_only=True)

total_models = con.execute("SELECT COUNT(*) FROM dim_aircraft_model").fetchone()[0]
zero_models = con.execute(
    "SELECT COUNT(*) FROM dim_aircraft_model WHERE cruising_speed_mph = 0"
).fetchone()[0]
usable_models = con.execute(
    "SELECT COUNT(*) FROM dim_aircraft_model WHERE cruising_speed_mph > 0"
).fetchone()[0]
null_models = con.execute(
    "SELECT COUNT(*) FROM dim_aircraft_model WHERE cruising_speed_mph IS NULL"
).fetchone()[0]
mean_raw = con.execute(
    "SELECT AVG(cruising_speed_mph) FROM dim_aircraft_model WHERE cruising_speed_mph > 0"
).fetchone()[0]
naive_mean_raw = con.execute(
    "SELECT AVG(cruising_speed_mph) FROM dim_aircraft_model"
).fetchone()[0]
min_snap, max_snap, distinct_snap = con.execute(
    "SELECT MIN(snapshot_date), MAX(snapshot_date), COUNT(DISTINCT snapshot_date) "
    "FROM dim_aircraft_registry"
).fetchone()

assert total_models == 93874
assert zero_models == 80100
assert usable_models == 13774
assert null_models == 0
assert usable_models + zero_models + null_models == total_models
assert distinct_snap == 1 and min_snap == max_snap

speed_rows = con.execute(
    "SELECT cruising_speed_mph FROM dim_aircraft_model "
    "WHERE cruising_speed_mph > 0 ORDER BY mfr_mdl_code"
).fetchall()
py_mean = sum(r[0] for r in speed_rows) / len(speed_rows)
assert abs(py_mean - mean_raw) < 1e-12

mean_rounded = float(Decimal(str(mean_raw)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP))
naive_mean_rounded = float(Decimal(str(naive_mean_raw)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP))
snapshot_yyyymmdd = int(max_snap.strftime("%Y%m%d"))
manifest = json.load(open("output/documents/aircraft_dimension/tables/faa_aircraft_registry/snapshot.json"))
manifest_yyyymmdd = int(manifest["snapshot_date"].replace("-", ""))
assert snapshot_yyyymmdd != manifest_yyyymmdd
snapshot_scope = (
    "current_snapshot_not_historical"
    if distinct_snap == 1 and min_snap == max_snap and snapshot_yyyymmdd != manifest_yyyymmdd
    else "historical_snapshot"
)
assert snapshot_scope == "current_snapshot_not_historical"

answer = {
    "usable_model_count": usable_models,
    "mean_cruising_speed": mean_rounded,
    "snapshot_scope": snapshot_scope,
}
fingerprints = {
    "model_rows_total": {"correct": total_models, "naive": None, "tol": 0, "context": "models"},
    "zero_speed_models": {"correct": zero_models, "naive": None, "tol": 0, "context": "models"},
    "usable_models": {"correct": usable_models, "naive": total_models, "tol": 0, "context": "models"},
    "mean_usable_speed_mph": {"correct": mean_rounded, "naive": naive_mean_rounded, "tol": 0.00005, "context": "mph"},
    "materialized_snapshot_yyyymmdd": {"correct": snapshot_yyyymmdd, "naive": manifest_yyyymmdd, "tol": 0, "context": "snapshot"},
}
assert fingerprints["usable_models"]["correct"] != fingerprints["usable_models"]["naive"]
assert abs(fingerprints["mean_usable_speed_mph"]["correct"] - fingerprints["mean_usable_speed_mph"]["naive"]) > fingerprints["mean_usable_speed_mph"]["tol"]
assert fingerprints["materialized_snapshot_yyyymmdd"]["correct"] != fingerprints["materialized_snapshot_yyyymmdd"]["naive"]

print(json.dumps({"task_id": "us_aviation_ops.21", "answer": answer,
                  "cross_check": "agree:SQL/Python positive-speed mean; snapshot metadata mismatch",
                  "fingerprints": fingerprints}, separators=(",", ":")))
