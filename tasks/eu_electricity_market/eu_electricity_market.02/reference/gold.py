import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
__TASKDIR__ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
from pathlib import Path
import duckdb

TASK_ID = "eu_electricity_market.02"
SCENARIO = f"{_DATA_ROOT}/eu_electricity_market"
NOTE = Path(os.path.join(__TASKDIR__, "./inbox/france_2024_generation_note.json"))

os.chdir(SCENARIO)
db = duckdb.connect("output/duckdb/eu_electricity_market.duckdb", read_only=True)

note = json.loads(NOTE.read_text())
published = float(note["headline_total"])
assert note["unit"] == "MWh"

raw_n, logical_n, raw_sum = db.sql("""
    SELECT COUNT(*)::BIGINT,
           COUNT(DISTINCT ts_utc || '|' || production_type_code)::BIGINT,
           SUM(generation_mw)
    FROM energycharts_fr
    WHERE year = 2024
""").fetchone()
assert round(raw_sum, 3) == round(published, 3)

correct_raw, duplicate_excess = db.sql("""
    WITH per_key AS (
      SELECT ts_utc, production_type_code,
             MAX(generation_mw) AS generation_mw,
             COUNT(*) AS copies
      FROM energycharts_fr
      WHERE year = 2024
      GROUP BY ts_utc, production_type_code
    )
    SELECT SUM(generation_mw), SUM(copies - 1)::BIGINT
    FROM per_key
""").fetchone()
assert duplicate_excess == raw_n - logical_n
conflicts = db.sql("SELECT COUNT(*) FROM (SELECT ts_utc, production_type_code FROM energycharts_fr WHERE year=2024 GROUP BY 1,2 HAVING COUNT(DISTINCT generation_mw)>1)").fetchone()[0]
assert conflicts == 0
corrected = round(float(correct_raw), 3)

distinct_sum = db.sql("""
    SELECT SUM(generation_mw)
    FROM (SELECT DISTINCT ts_utc, production_type_code, generation_mw
          FROM energycharts_fr WHERE year = 2024)
""").fetchone()[0]
assert round(float(distinct_sum), 3) == corrected

inflation = round(published / corrected, 3)
assert round(raw_sum, 3) != corrected

fingerprints = {
    "fr_published_total": {"correct": round(published, 3), "naive": None, "tol": 0.001, "context": "published MWh"},
    "fr_physical_rows": {"correct": int(raw_n), "naive": None, "tol": 0, "context": "France generation rows"},
    "fr_rows_2024": {"correct": int(logical_n), "naive": int(raw_n), "tol": 0, "context": "France generation rows"},
    "fr_duplicate_excess": {"correct": int(duplicate_excess), "naive": 0, "tol": 0, "context": "duplicate rows"},
    "fr_generation_total_mwh": {"correct": corrected, "naive": round(float(raw_sum), 3), "tol": 0.001, "context": "France generation MWh"},
    "fr_inflation_factor": {"correct": inflation, "naive": 1.0, "tol": 0.001, "context": "inflation factor"}
}
for ref, fp in fingerprints.items():
    if fp["naive"] is not None:
        assert fp["correct"] != fp["naive"]

answer = {
    "logical_observations": int(logical_n),
    "source_row_surplus": int(duplicate_excess),
    "corrected_total": corrected,
    "inflation_factor": inflation,
    "verdict": "Headline is consistent" if abs(published-corrected) <= 0.001 else "Reject the headline"
}
print(json.dumps({"task_id": TASK_ID, "answer": answer,
                  "cross_check": "agree:grouped-max and distinct-row sums; raw note total pinned",
                  "fingerprints": fingerprints}, separators=(",", ":"), sort_keys=False))
