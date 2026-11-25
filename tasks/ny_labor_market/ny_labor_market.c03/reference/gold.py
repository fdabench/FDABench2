import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import csv
import json
import os
import sys

import duckdb
from pypdf import PdfReader

TASK_ID = "ny_labor_market.c03"
SCENARIO = f"{_DATA_ROOT}/ny_labor_market"
os.chdir(SCENARIO)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_shared")); sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "_shared"))
os.environ.setdefault("DATA_SPACE", "ny_labor_market")
from sources import src

PDF_PATH = src("documents/methodology/bls_handbook/hom_jlt.pdf")
FACT_PATH = src("datasets/job_openings/tables/bls_jolts/fact_jolts_state_monthly_ny.parquet")
RATELEVEL_PATH = src("datasets/job_openings/raw/bls_jolts/jt.ratelevel")
SERIES_ID = "JTS000000360000000JOL"

pdf_text = " ".join((page.extract_text() or "") for page in PdfReader(PDF_PATH).pages)
pdf_text = " ".join(pdf_text.split())
scope_sentence = (
    "Excluded are positions open only to internal transfers, promotions or demotions, or recall from layoffs. "
    "Also excluded are openings for positions with start dates more than 30 days in the future, positions for which employees "
    "have been hired but the employees have not yet reported for work, and positions to be filled by employees of temporary "
    "help agencies, employee leasing companies, outside contractors, or consultants."
)
assert scope_sentence in pdf_text
scope_exclusions = [
    "internal transfers, promotions or demotions, or recall from layoffs",
    "start dates more than 30 days in the future",
    "employees have been hired but the employees have not yet reported for work",
    "temporary help agencies, employee leasing companies, outside contractors, or consultants",
]
for phrase in scope_exclusions:
    assert phrase in pdf_text

con = duckdb.connect("output/duckdb/ny_labor_market.duckdb", read_only=True)
rows = con.execute(
    """
    SELECT trim(series_id) AS series_id, year, period, report_month,
           try_cast(trim(value) AS DOUBLE) AS level_thousands, src_file
    FROM read_parquet(?)
    WHERE trim(series_id) = ? AND year = '2024' AND period = 'M12'
    ORDER BY src_file
    """,
    [FACT_PATH, SERIES_ID],
).fetchall()
assert len(rows) == 2
assert {r[5] for r in rows} == {"jt.data.1.AllItems", "jt.data.2.JobOpenings"}
assert {r[3] for r in rows} == {"2024-12"}
unique_observations = {(r[0], r[1], r[2], r[3], float(r[4])) for r in rows}
assert len(unique_observations) == 1
raw_level_thousands = next(iter(unique_observations))[4]
duplicate_source_rows = len(rows) - len(unique_observations)
assert duplicate_source_rows == 1

with open(RATELEVEL_PATH, newline="", encoding="utf-8", errors="replace") as handle:
    rate_rows = list(csv.DictReader(handle, delimiter="\t"))
level_rows = [r for r in rate_rows if r.get("ratelevel_code", "").strip() == "L"]
assert len(level_rows) == 1
source_unit = level_rows[0].get("ratelevel_text", "").strip()
assert source_unit == "Level - In Thousands"
scale_factor = 1000 if "thousand" in source_unit.lower() else 1
assert scale_factor == 1000
positions = int(round(raw_level_thousands * scale_factor))
naive_positions = int(round(raw_level_thousands))
assert positions != naive_positions

warehouse = con.execute(
    """
    SELECT COUNT(DISTINCT report_month), AVG(value)
    FROM fact_jolts_state_monthly_ny
    WHERE trim(series_id) = ? AND year = 2024 AND period = 'M12'
    """,
    [SERIES_ID],
).fetchone()
assert warehouse[0] == 1 and float(warehouse[1]) == raw_level_thousands
warehouse_positions = int(round(float(warehouse[1]) * scale_factor))
assert warehouse_positions == positions

answer = {"positions": positions, "scope_exclusions": scope_exclusions, "published_openings_level": raw_level_thousands}
fingerprints = {
    "december_source_rows": {"correct": len(rows), "naive": 1, "tol": 0, "context": "December rows"},
    "deduplicated_opening_records": {"correct": len(unique_observations), "naive": len(rows), "tol": 0, "context": "opening records"},
    "duplicate_source_rows": {"correct": duplicate_source_rows, "naive": 0, "tol": 0, "context": "duplicate rows"},
    "raw_openings_thousands": {"correct": raw_level_thousands, "naive": None, "tol": 0, "context": "thousand openings"},
    "positions_scale_factor": {"correct": scale_factor, "naive": 1, "tol": 0, "context": "positions"},
    "openings_positions": {"correct": positions, "naive": naive_positions, "tol": 0, "context": "positions"},
    "scope_exclusion_count": {"correct": len(scope_exclusions), "naive": 0, "tol": 0, "context": "exclusions"},
    "warehouse_positions": {"correct": warehouse_positions, "naive": None, "tol": 0, "context": "warehouse positions"},
}
print(json.dumps({"task_id": TASK_ID, "answer": answer,
                  "cross_check": "agree:handbook exclusions and parquet/warehouse December level",
                  "fingerprints": fingerprints}, sort_keys=True, separators=(",", ":")))
