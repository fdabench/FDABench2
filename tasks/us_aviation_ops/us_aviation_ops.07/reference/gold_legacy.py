#!/usr/bin/env python3
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb

SCENARIO = f"{_DATA_ROOT}/us_aviation_ops"
DB = SCENARIO + "/output/duckdb/us_aviation_ops.duckdb"
os.chdir(SCENARIO)

con = duckdb.connect(DB, read_only=True)
con.execute("PRAGMA threads=8")

normalized = """
WITH flights AS (
  SELECT trim(Tail_Number) AS tail_raw,
         trim(Tail_Number) AS canonical_tail
  FROM flight_event_bts_ontime
  WHERE trim(coalesce(Tail_Number, '')) <> ''
), registry AS (
  SELECT 'N' || trim(n_number) AS canonical_tail
  FROM dim_aircraft_registry
)
SELECT
  (SELECT count(*) FROM flights) AS nonempty_tail_rows,
  (SELECT count(*) FROM flights f JOIN registry r USING (canonical_tail)) AS registry_matches,
  (SELECT count(*) FROM flights f LEFT JOIN registry r USING (canonical_tail)
   WHERE r.canonical_tail IS NULL) AS unmatched_tail_rows,
  (SELECT count(*) FROM flights f JOIN dim_aircraft_registry r
   ON f.tail_raw = trim(r.n_number)) AS direct_equality_matches
"""
stats = con.execute(normalized).fetchone()
nonempty, matched, unmatched, naive_direct = map(int, stats)
total_flights = int(con.execute("SELECT count(*) FROM flight_event_bts_ontime").fetchone()[0])
naive_inner_unmatched = int(con.execute("SELECT count(*) FROM (SELECT 1 FROM flight_event_bts_ontime WHERE trim(coalesce(Tail_Number,'')) <> '' LIMIT 0)").fetchone()[0])
snapshot_label = str(con.execute("SELECT min(snapshot_date) FROM dim_aircraft_registry").fetchone()[0])
assert total_flights == 20928579
assert nonempty == 20880440
assert matched == 19766619
assert unmatched == 1113821
assert nonempty == matched + unmatched
assert naive_direct == 333705
assert naive_inner_unmatched == 0
assert snapshot_label == "2026-07-08"
snapshot_labels = int(con.execute("SELECT count(DISTINCT snapshot_date) FROM dim_aircraft_registry").fetchone()[0])
assert snapshot_labels == 1

cross = con.execute("""
WITH reg AS (SELECT DISTINCT 'N' || trim(n_number) AS k FROM dim_aircraft_registry),
tails AS (
 SELECT trim(Tail_Number) AS k
 FROM flight_event_bts_ontime
 WHERE trim(coalesce(Tail_Number,'')) <> ''
)
SELECT (SELECT count(*) FROM tails t WHERE t.k IN (SELECT k FROM reg)),
       (SELECT count(*) FROM tails t WHERE t.k NOT IN (SELECT k FROM reg))
""").fetchone()
assert tuple(map(int, cross)) == (matched, unmatched)

answer = {
    "artifact_path": "submission/tail_registry_linkage.parquet",
    "row_count": nonempty,
    "key_fields": ["flight_year", "flight_date", "reporting_carrier", "tail_identifier"],
    "matched_rows": matched,
    "unmatched_rows": unmatched,
    "snapshot_label": snapshot_label
}
fingerprints = {
    "nonempty_tail_rows": {"correct": nonempty, "naive": total_flights, "tol": 0, "context": "tail rows"},
    "registry_matched_rows": {"correct": matched, "naive": naive_direct, "tol": 0, "context": "matched rows"},
    "unmatched_tail_rows": {"correct": unmatched, "naive": naive_inner_unmatched, "tol": 0, "context": "unmatched rows"},
    "canonical_tail_rows": {"correct": nonempty, "naive": None, "tol": 0, "context": "canonical tail rows"}
    ,"registry_snapshot_labels": {"correct": snapshot_labels, "naive": None, "tol": 0, "context": "snapshot labels"}
}
print(json.dumps({"task_id": "us_aviation_ops.07", "answer": answer,
                  "cross_check": "agree:canonical-prefix join and independent anti-join",
                  "fingerprints": fingerprints}, separators=(",", ":")))
