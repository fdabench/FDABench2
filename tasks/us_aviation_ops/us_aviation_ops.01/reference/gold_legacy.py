import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
from pathlib import Path
import subprocess
import duckdb

SCENARIO = f"{_DATA_ROOT}/us_aviation_ops"
os.chdir(SCENARIO)
con = duckdb.connect("output/duckdb/us_aviation_ops.duckdb", read_only=True)
assert "flight_event_bts_ontime" in {r[0] for r in con.execute("SHOW TABLES").fetchall()}

base = Path("output/datasets/flight_event/tables/bts_ontime")
files_2024 = sorted((base / "year=2024").glob("*.csv"))
assert len(files_2024) == 12

def data_rows(paths):
    total = 0
    for p in paths:
        total += int(subprocess.check_output(["wc", "-l", str(p)], text=True).split()[0]) - 1
    return total

n_2024 = data_rows(files_2024)
n_all = data_rows(sorted(base.glob("year=*/**/*.csv")))
years = sorted({p.parent.name.split("=", 1)[1] for p in base.glob("year=*/*.csv")})
assert n_2024 == 7079061
assert n_all == 20928579
assert years == ["2023", "2024", "2025"]

wc_total = 0
for p in files_2024:
    with p.open("rb") as fh:
        wc_total += sum(1 for _ in fh) - 1
assert wc_total == n_2024

scope_doc = Path("output/documents/methodology/aviation_data_methodology/raw/bts_ontime_table_info.html").read_text(errors="ignore").lower()
for phrase in ("reporting carrier", "non-stop domestic flights", "origin and destination airport"):
    assert phrase in scope_doc

answer = {"record_count": n_2024, "grain_description": "reporting_carrier_nonstop_domestic_flight"}
fingerprints = {
    "rows_2024": {"correct": n_2024, "naive": n_all, "tol": 0, "context": "record"},
    "rows_2024_recount": {"correct": wc_total, "naive": None, "tol": 0, "context": "record"},
    "source_year_count": {"correct": len(years), "naive": 1, "tol": 0, "context": "years"},
    "all_source_rows": {"correct": n_all, "naive": n_2024, "tol": 0, "context": "rows"},
}
assert fingerprints["rows_2024"]["correct"] != fingerprints["rows_2024"]["naive"]
assert fingerprints["source_year_count"]["correct"] != fingerprints["source_year_count"]["naive"]
print(json.dumps({"task_id": "us_aviation_ops.01", "answer": answer,
                  "cross_check": "agree:2024 partition line count and independent wc recount; scope text present",
                  "fingerprints": fingerprints}, sort_keys=True))
