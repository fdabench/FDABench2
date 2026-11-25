import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import re
import sys
from collections import Counter
from decimal import Decimal, ROUND_HALF_UP

import duckdb
import pyarrow.parquet as pq
from pypdf import PdfReader

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_shared")); sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "_shared"))
os.environ.setdefault("DATA_SPACE", "nyc_urban_mobility")
from sources import src

os.chdir(f"{_DATA_ROOT}/nyc_urban_mobility")
TASK_ID = "nyc_urban_mobility.d01"
PARQUET_REL = "datasets/trip_event/raw/yellow/yellow_tripdata_2024-01.parquet"
PDF_REL = "documents/regulation/tlc_data_dictionaries/data_dictionary_trip_records_yellow.pdf"
parquet_path = src(PARQUET_REL)
pdf_path = src(PDF_REL)

db_path = "output/duckdb/nyc_urban_mobility.duckdb"
con = duckdb.connect(db_path, read_only=True)
escaped = parquet_path.replace("'", "''")
db_rows = con.execute(
    f"SELECT VendorID, count(*)::BIGINT FROM read_parquet('{escaped}') "
    "GROUP BY VendorID ORDER BY VendorID"
).fetchall()
db_counts = {int(v): int(n) for v, n in db_rows}
db_total = int(con.execute(f"SELECT count(*)::BIGINT FROM read_parquet('{escaped}')").fetchone()[0])
con.close()

arrow_values = pq.read_table(parquet_path, columns=["VendorID"]).column("VendorID").to_pylist()
py_counts = Counter(int(v) for v in arrow_values)
py_counts = dict(sorted(py_counts.items()))
py_total = len(arrow_values)
assert db_counts == py_counts
assert db_total == py_total

pdf_text = "\n".join((page.extract_text() or "") for page in PdfReader(pdf_path).pages)
match = re.search(r"VendorID(?P<body>.*?)(?:tpep_pickup_datetime|The date and time)", pdf_text, flags=re.S | re.I)
assert match, "VendorID legend not found in declared data dictionary"
legend = {}
for code, label in re.findall(r"(?m)^\s*(\d+)\s*=\s*([^\n]+?)\s*$", match.group("body")):
    legend[int(code)] = " ".join(label.split())

observed_codes = sorted(py_counts)

def pct(count, total):
    return float((Decimal(count) * Decimal(100) / Decimal(total)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))

provider_breakdown = [
    {
        "vendor_id": code,
        "provider_name": legend[code],
        "trip_count": py_counts[code],
        "share_pct": pct(py_counts[code], py_total),
    }
    for code in observed_codes
]
total_trips = py_total
conservation_delta_rows = total_trips - sum(row["trip_count"] for row in provider_breakdown)

naive_total = total_trips - py_counts[6]
naive_breakdown = [row for row in provider_breakdown if row["vendor_id"] != 6]
naive_quirk = "numeric_vendor_ids_only"

answer = {
    "provider_breakdown": provider_breakdown,
    "total_trips": total_trips,
}
fingerprints = {
    "source_trip_rows": {"correct": total_trips, "naive": None, "tol": 0, "context": "trip rows"},
    "provider_groups_observed": {"correct": len(observed_codes), "naive": 2, "tol": 0, "context": "provider groups"},
    "vendor_1_rows": {"correct": py_counts[1], "naive": None, "tol": 0, "context": "CMT rows"},
    "vendor_2_rows": {"correct": py_counts[2], "naive": None, "tol": 0, "context": "Curb rows"},
    "vendor_6_rows": {"correct": py_counts[6], "naive": 0, "tol": 0, "context": "Myle rows"},
    "group_sum_rows": {"correct": total_trips, "naive": naive_total, "tol": 0, "context": "grouped trip rows"},
    "conservation_delta_rows": {"correct": conservation_delta_rows, "naive": py_counts[6], "tol": 0, "context": "conservation delta rows"},
    "unmapped_vendor_rows": {"correct": 0, "naive": py_counts[6], "tol": 0, "context": "unmapped rows"},
    "legend_code_count": {"correct": len(legend), "naive": None, "tol": 0, "context": "legend codes"},
}
print(json.dumps({"task_id": TASK_ID, "answer": {**answer, "provider_group_count": len(observed_codes), "group_sum_rows": total_trips, "conservation_delta_rows": conservation_delta_rows, "unmapped_vendor_rows": 0, "legend_code_count": len(legend)},
                  "cross_check": "agree:DuckDB grouped parquet and independent Arrow grouped parquet",
                  "fingerprints": fingerprints}, sort_keys=True, separators=(",", ":")))
