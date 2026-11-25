import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import subprocess
import duckdb

SCENARIO = f"{_DATA_ROOT}/us_aviation_ops"
CSV = os.path.join(SCENARIO, "output/datasets/flight_event/tables/bts_ontime/year=2024/2024-01.csv")

os.chdir(SCENARIO)
con = duckdb.connect(os.path.join(SCENARIO, "output/duckdb/us_aviation_ops.duckdb"), read_only=True)

row = con.execute(
    "SELECT count(*) AS n, count(DISTINCT FlightDate) AS days, "
    "count(DISTINCT Origin) AS origins, count(DISTINCT Dest) AS destinations, "
    "count(DISTINCT Reporting_Airline) AS carriers "
    "FROM read_csv_auto(?, all_varchar=true)", [CSV]
).fetchone()
n, days, origins, destinations, carriers = [int(x) for x in row]
assert n == 547271
assert days == 31
assert origins == 334
assert destinations == 334
assert carriers == 15

line_count = int(subprocess.check_output(["wc", "-l", CSV], text=True).split()[0]) - 1
assert line_count == n

answer = {"flight_count": n}
source_rows = n
january_records = n
dashboard_flights = n
final_count = n
assert source_rows == 547271
assert january_records == 547271
assert dashboard_flights == 547271
assert final_count == 547271
fingerprints = {
    "source_rows": {"correct": source_rows, "naive": None, "tol": 0, "context": "rows"},
    "january_records": {"correct": january_records, "naive": None, "tol": 0, "context": "records"},
    "dashboard_flights": {"correct": dashboard_flights, "naive": None, "tol": 0, "context": "flights"},
    "final_count": {"correct": final_count, "naive": None, "tol": 0, "context": "count"}
}
print(json.dumps({"task_id": "us_aviation_ops.27", "answer": answer,
                  "cross_check": "agree:duckdb-row-count-and-physical-line-count",
                  "fingerprints": fingerprints}, sort_keys=True, separators=(",", ":")))
