import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
from pathlib import Path

import duckdb


SCENARIO = f"{_DATA_ROOT}/us_mortgage"
os.chdir(SCENARIO)
DB = Path(SCENARIO) / "output/duckdb/us_mortgage.duckdb"

con = duckdb.connect(str(DB), read_only=True)
joined = """
    SELECT f.application_id, f.activity_year,
           p.occupancy_type, p.total_units,
           l.lien_status, l.business_or_commercial_purpose,
           l.open_end_line_of_credit
    FROM fact_hmda_applications AS f
    JOIN dim_property AS p USING (property_id)
    JOIN dim_loan_features AS l USING (loan_feature_id)
"""

base_rows = con.execute("SELECT COUNT(*) FROM (" + joined + ")").fetchone()[0]
assert base_rows == 2_835_026
base_distinct = con.execute(
    "SELECT COUNT(DISTINCT application_id) FROM (" + joined + ")"
).fetchone()[0]
assert base_distinct == base_rows

occ_rows = con.execute(
    "SELECT COUNT(*) FROM (" + joined + ") q WHERE occupancy_type='1'"
).fetchone()[0]
occ_naive = con.execute(
    "SELECT COUNT(*) FROM (" + joined + ") q WHERE occupancy_type IN ('1','2')"
).fetchone()[0]
unit_rows = con.execute(
    "SELECT COUNT(*) FROM (" + joined + ") q WHERE total_units='1'"
).fetchone()[0]
unit_naive = con.execute(
    "SELECT COUNT(*) FROM (" + joined + ") q WHERE total_units IN ('1','2','3','4')"
).fetchone()[0]
lien_rows = con.execute(
    "SELECT COUNT(*) FROM (" + joined + ") q WHERE lien_status='1'"
).fetchone()[0]
lien_naive = con.execute(
    "SELECT COUNT(*) FROM (" + joined + ") q WHERE lien_status IN ('1','2')"
).fetchone()[0]
consumer_rows = con.execute(
    "SELECT COUNT(*) FROM (" + joined + ") q WHERE business_or_commercial_purpose='2'"
).fetchone()[0]
consumer_naive = con.execute(
    "SELECT COUNT(*) FROM (" + joined + ") q WHERE business_or_commercial_purpose IN ('1','2')"
).fetchone()[0]
closed_rows = con.execute(
    "SELECT COUNT(*) FROM (" + joined + ") q WHERE open_end_line_of_credit='2'"
).fetchone()[0]
closed_naive = con.execute(
    "SELECT COUNT(*) FROM (" + joined + ") q WHERE open_end_line_of_credit IN ('1','2')"
).fetchone()[0]

assert (occ_rows, occ_naive) == (2_538_187, 2_622_313)
assert (unit_rows, unit_naive) == (2_506_429, 2_807_788)
assert (lien_rows, lien_naive) == (2_378_301, 2_835_026)
assert (consumer_rows, consumer_naive) == (2_617_219, 2_767_580)
assert (closed_rows, closed_naive) == (2_299_503, 2_768_333)

segment_pred = """
    occupancy_type='1' AND total_units='1' AND lien_status='1'
    AND business_or_commercial_purpose='2' AND open_end_line_of_credit='2'
"""
segment_rows = con.execute(
    "SELECT COUNT(*) FROM (" + joined + ") q WHERE " + segment_pred
).fetchone()[0]
segment_distinct = con.execute(
    "SELECT COUNT(DISTINCT application_id) FROM (" + joined + ") q WHERE " + segment_pred
).fetchone()[0]
assert segment_rows == 1_743_717 and segment_distinct == segment_rows

cross = con.execute("""
    SELECT COUNT(*)
    FROM fact_hmda_applications AS f
    WHERE f.property_id IN (
        SELECT property_id FROM dim_property
        WHERE occupancy_type='1' AND total_units='1'
    )
      AND f.loan_feature_id IN (
        SELECT loan_feature_id FROM dim_loan_features
        WHERE lien_status='1'
          AND business_or_commercial_purpose='2'
          AND open_end_line_of_credit='2'
      )
""").fetchone()[0]
assert cross == segment_rows

for correct, naive in [
    (occ_rows, occ_naive), (unit_rows, unit_naive), (lien_rows, lien_naive),
    (consumer_rows, consumer_naive), (closed_rows, closed_naive),
]:
    assert correct != naive

answer = {
    "segment_count": segment_rows,
    "occupancy_scope": "principal residence",
    "unit_scope": "one unit",
    "lien_scope": "first lien",
    "consumer_scope": "consumer purpose",
    "open_end_scope": "closed end",
}
fingerprints = {
    "base_application_rows": {"correct": base_rows, "naive": None, "tol": 0, "context": "applications"},
    "principal_residence_rows": {"correct": occ_rows, "naive": occ_naive, "tol": 0, "context": "applications"},
    "one_unit_rows": {"correct": unit_rows, "naive": unit_naive, "tol": 0, "context": "applications"},
    "first_lien_rows": {"correct": lien_rows, "naive": lien_naive, "tol": 0, "context": "applications"},
    "consumer_rows": {"correct": consumer_rows, "naive": consumer_naive, "tol": 0, "context": "applications"},
    "closed_end_rows": {"correct": closed_rows, "naive": closed_naive, "tol": 0, "context": "applications"},
    "segment_rows": {"correct": segment_rows, "naive": None, "tol": 0, "context": "segment rows"},
    "segment_distinct_application_ids": {"correct": segment_distinct, "naive": None, "tol": 0, "context": "application IDs"},
}

print(json.dumps({
    "task_id": "us_mortgage.15",
    "answer": answer,
    "cross_check": "agree:joined-dimensions-vs-dimension-key-semi-join",
    "fingerprints": fingerprints,
}, sort_keys=True, separators=(",", ":")))
