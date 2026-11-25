import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
from collections import Counter

import duckdb
import pyarrow.parquet as pq


os.chdir(f"{_DATA_ROOT}/ipeds")
DB_PATH = f"{_DATA_ROOT}/ipeds/output/duckdb/ipeds.duckdb"
PARQUET_PATH = "output/datasets/raw/EFFY/year=2022/part-0.parquet"

con = duckdb.connect(DB_PATH, read_only=True)
rel = f"read_parquet('{PARQUET_PATH}')"

reporting_rows = int(con.execute(f"select count(*) from {rel}").fetchone()[0])
groups = con.execute(
    f"select UNITID, count(*) as row_count from {rel} group by UNITID"
).fetchall()
institutions = len(groups)
max_rows_per_institution = max(int(row_count) for _, row_count in groups)
record_count_difference = sum(int(row_count) - 1 for _, row_count in groups)

naive_reporting_rows = institutions
naive_max_rows_per_institution = 1
assert reporting_rows != naive_reporting_rows
assert max_rows_per_institution != naive_max_rows_per_institution

assert reporting_rows == 117521
assert institutions == 6036
assert max_rows_per_institution == 27
assert record_count_difference == 111485

table = pq.ParquetFile(PARQUET_PATH).read(columns=["UNITID"])
unitids = table.column("UNITID").to_pylist()
py_counts = Counter(unitids)
metadata_rows = int(pq.ParquetFile(PARQUET_PATH).metadata.num_rows)
assert metadata_rows == reporting_rows
assert len(py_counts) == institutions
assert max(py_counts.values()) == max_rows_per_institution

answer = {
    "reporting_rows": reporting_rows,
    "institutions": institutions,
    "max_rows_per_institution": max_rows_per_institution,
    "record_count_difference": record_count_difference,
}
fingerprints = {
    "effy_2022_reporting_rows": {
        "correct": reporting_rows,
        "naive": naive_reporting_rows,
        "tol": 0,
        "context": "rows",
    },
    "effy_2022_institutions": {
        "correct": institutions,
        "naive": None,
        "tol": 0,
        "context": "institutions",
    },
    "effy_max_rows_per_institution": {
        "correct": max_rows_per_institution,
        "naive": naive_max_rows_per_institution,
        "tol": 0,
        "context": "rows",
    },
    "effy_duplicate_excess_rows": {
        "correct": record_count_difference,
        "naive": None,
        "tol": 0,
        "context": "rows",
    },
}
result = {
    "task_id": "ipeds.02",
    "answer": answer,
    "cross_check": "agree:parquet_rows,unitid_distinct,max_rows",
    "fingerprints": fingerprints,
}
print(json.dumps(result, sort_keys=True, separators=(",", ":")))
