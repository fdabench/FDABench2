import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import re

import duckdb


os.chdir(f"{_DATA_ROOT}/us_aviation_ops")
conn = duckdb.connect("output/duckdb/us_aviation_ops.duckdb", read_only=True)

doc_path = "output/documents/methodology/aviation_data_methodology/raw/bts_ontime_table_info.html"
html = open(doc_path, encoding="utf-8").read()
arrival_match = re.search(
    r"Actual Arrival Times</TD>.*?<TD[^>]*>(.*?)</TD>", html, flags=re.I | re.S
)
assert arrival_match, "Actual Arrival Times definition missing"
arrival_definition = re.sub(r"<[^>]+>", " ", arrival_match.group(1))
arrival_definition = re.sub(r"&#160;|&nbsp;", " ", arrival_definition, flags=re.I)
arrival_definition = re.sub(r"\s+", " ", arrival_definition).strip()
assert "Gate arrival time is the instance when the pilot sets the aircraft parking brake" in arrival_definition

delay_match = re.search(
    r"Arrival Delay</TD>.*?<TD[^>]*>(.*?)</TD>", html, flags=re.I | re.S
)
assert delay_match, "Arrival Delay definition missing"
delay_definition = re.sub(r"<[^>]+>", " ", delay_match.group(1))
delay_definition = re.sub(r"&#160;|&nbsp;", " ", delay_definition, flags=re.I)
delay_definition = re.sub(r"\s+", " ", delay_definition).strip()
assert "actual arrival time minus the scheduled arrival time" in delay_definition
taxi_in_present = bool(re.search(r"Taxi-In Time", html, flags=re.I))

actual_arrival_event = (
    "gate_arrival_time"
    if re.search(r"Gate arrival time is the instance", arrival_definition, flags=re.I)
    else "wheels_on_touchdown_time"
)
metric_implication = (
    "gate_arrival_delay_includes_taxi_in"
    if actual_arrival_event == "gate_arrival_time" and taxi_in_present
    else "touchdown_only_delay_excludes_taxi_in"
)
assert actual_arrival_event == "gate_arrival_time"
assert metric_implication == "gate_arrival_delay_includes_taxi_in"

q = """
WITH x AS (
  SELECT
    try_cast(ArrDelay AS DOUBLE) AS gate_delay,
    try_cast(substr(WheelsOn, 1, 2) AS DOUBLE) * 60
      + try_cast(substr(WheelsOn, 3, 2) AS DOUBLE) AS wheels_on_minute,
    try_cast(substr(CRSArrTime, 1, 2) AS DOUBLE) * 60
      + try_cast(substr(CRSArrTime, 3, 2) AS DOUBLE) AS scheduled_arrival_minute
  FROM flight_event_bts_ontime
  WHERE ArrDelay IS NOT NULL AND WheelsOn IS NOT NULL AND CRSArrTime IS NOT NULL
), y AS (
  SELECT
    gate_delay,
    CASE
      WHEN wheels_on_minute - scheduled_arrival_minute > 720
        THEN wheels_on_minute - scheduled_arrival_minute - 1440
      WHEN wheels_on_minute - scheduled_arrival_minute < -720
        THEN wheels_on_minute - scheduled_arrival_minute + 1440
      ELSE wheels_on_minute - scheduled_arrival_minute
    END AS wheels_on_delay
  FROM x
  WHERE wheels_on_minute IS NOT NULL AND scheduled_arrival_minute IS NOT NULL
)
SELECT count(*), avg(gate_delay), avg(wheels_on_delay),
       avg(gate_delay - wheels_on_delay)
FROM y
"""
joined_rows, gate_delay_mean, wheels_on_delay_mean, mean_delta = conn.execute(q).fetchone()
joined_rows = int(joined_rows)
gate_delay_mean = float(gate_delay_mean)
wheels_on_delay_mean = float(wheels_on_delay_mean)
mean_delta = float(mean_delta)

assert joined_rows == 20588134
assert abs(gate_delay_mean - 7.413833910348553) < 1e-12
assert abs(wheels_on_delay_mean - (-2.500774718097327)) < 1e-12
assert abs(mean_delta - 9.91460862844588) < 1e-12
assert abs(gate_delay_mean - wheels_on_delay_mean) > 1.0

answer = {
    "actual_arrival_event": actual_arrival_event,
    "metric_implication": metric_implication,
    "documented_gate_delay_mean_minutes": round(gate_delay_mean, 6),
}
cross_check = "agree:BTS methodology wording and ArrDelay-vs-wheels-on independent reconstruction"
fingerprints = {
    "gate_arrival_delay_mean_minutes": {
        "correct": gate_delay_mean,
        "naive": wheels_on_delay_mean,
        "tol": 1e-12,
        "context": "arrival delay minutes",
    },
    "wheels_on_delay_mean_minutes": {
        "correct": gate_delay_mean,
        "naive": wheels_on_delay_mean,
        "tol": 1e-12,
        "context": "wheels-on delay minutes",
    },
    "gate_minus_wheels_delay_delta_minutes": {
        "correct": mean_delta,
        "naive": None,
        "tol": 1e-12,
        "context": "delay minutes",
    },
    "arrival_delay_joined_rows": {
        "correct": joined_rows,
        "naive": None,
        "tol": 0,
        "context": "arrival delay rows",
    },
}
for ref, fp in fingerprints.items():
    if fp["naive"] is not None:
        assert abs(float(fp["correct"]) - float(fp["naive"])) > fp["tol"], ref

print(json.dumps({
    "task_id": "us_aviation_ops.12",
    "answer": answer,
    "cross_check": cross_check,
    "fingerprints": fingerprints,
}, sort_keys=True, separators=(",", ":")))
