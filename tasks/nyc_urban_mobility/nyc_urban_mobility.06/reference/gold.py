import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb

os.chdir(f"{_DATA_ROOT}/nyc_urban_mobility")
DB = "output/duckdb/nyc_urban_mobility.duckdb"
FEED = '"output/datasets/transit_baseline/raw/mta_subway/*.csv"'
con = duckdb.connect(DB, read_only=True)

profile = con.execute(f"""
    WITH keyed AS (
      SELECT station_complex_id, datetime_hour, count(*) AS n
      FROM {FEED}
      GROUP BY station_complex_id, datetime_hour
    )
    SELECT sum(n)::BIGINT AS raw_rows,
           count(*)::BIGINT AS station_hour_keys,
           (sum(n) - count(*))::BIGINT AS additional_station_rows,
           max(n)::BIGINT AS largest_observation_rows,
           count(*) FILTER (WHERE n > 1)::BIGINT AS duplicated_station_hour_keys
    FROM keyed
""").fetchone()
raw_rows, station_hour_keys, additional_station_rows, largest_observation_rows, duplicated_station_hour_keys = map(int, profile)

direct_raw_rows = int(con.execute(f"SELECT count(*) FROM {FEED}").fetchone()[0])
direct_station_hour_keys = int(con.execute(f"""
    SELECT count(*) FROM (
      SELECT DISTINCT station_complex_id, datetime_hour FROM {FEED}
    ) AS d
""").fetchone()[0])
assert direct_raw_rows == raw_rows
assert direct_station_hour_keys == station_hour_keys
assert raw_rows == 11314964
assert station_hour_keys == 11014777
assert additional_station_rows == 300187
assert largest_observation_rows == 7
assert duplicated_station_hour_keys == 247954
assert additional_station_rows > 0 and largest_observation_rows > 1

naive_station_hour_keys = raw_rows
naive_excess_rows = 0
naive_max_rows_per_observation = 1
assert naive_station_hour_keys != station_hour_keys
assert naive_excess_rows != additional_station_rows
assert naive_max_rows_per_observation != largest_observation_rows

finding = {"defect_kind": "repeated_station_hour_keys", "location": "MTA subway feed (station_complex_id, datetime_hour)", "magnitude": {
    "raw_rows": raw_rows, "distinct_station_hour_keys": station_hour_keys,
    "duplicated_station_hour_keys": duplicated_station_hour_keys, "additional_station_rows": additional_station_rows,
    "largest_observation_rows": largest_observation_rows}}
answer = {"raw_rows": raw_rows, "station_hour_keys": station_hour_keys,
          "additional_station_rows": additional_station_rows, "largest_observation_rows": largest_observation_rows,
          "findings": [finding]}
fingerprints = {
    "mta_raw_rows": {"correct": raw_rows, "naive": None, "tol": 0, "context": "rows"},
    "station_hour_distinct_keys": {"correct": station_hour_keys, "naive": None, "tol": 0, "context": "keys"},
    "station_hour_excess_rows": {"correct": additional_station_rows, "naive": 0, "tol": 0, "context": "duplicate"},
    "station_hour_max_multiplicity": {"correct": largest_observation_rows, "naive": 1, "tol": 0, "context": "rows"},
    "station_hour_duplicate_key_groups": {"correct": duplicated_station_hour_keys, "naive": 0, "tol": 0, "context": "duplicated"}}
print(json.dumps({"task_id": "nyc_urban_mobility.06", "answer": answer,
                  "cross_check": "agree:grouped grain profile and direct distinct/count path",
                  "fingerprints": fingerprints}, separators=(",", ":")))
