import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb


SCENARIO_ROOT = f"{_DATA_ROOT}/us_respiratory_surveillance"

os.chdir(SCENARIO_ROOT)
con = duckdb.connect("output/duckdb/us_respiratory_surveillance.duckdb", read_only=True)

flagged_entities = int(
    con.sql(
        """
        SELECT COUNT(DISTINCT state_code)
        FROM dim_state
        WHERE CAST(in_rsv_net AS INTEGER) = 1
        """
    ).fetchone()[0]
)
assert flagged_entities == 23

fact_entities = int(
    con.sql(
        """
        SELECT COUNT(DISTINCT state_code)
        FROM fact_hospitalization_weekly
        WHERE pathogen_code = 'RSV'
          AND surveillance_network = 'RSV-NET'
        """
    ).fetchone()[0]
)
assert fact_entities == 15

wyoming_flag = int(
    con.sql(
        "SELECT CAST(in_rsv_net AS INTEGER) FROM dim_state WHERE state_code = '56'"
    ).fetchone()[0]
)
wyoming_fact_rows = int(
    con.sql(
        """
        SELECT COUNT(*)
        FROM fact_hospitalization_weekly
        WHERE state_code = '56'
          AND pathogen_code = 'RSV'
          AND surveillance_network = 'RSV-NET'
        """
    ).fetchone()[0]
)
assert wyoming_flag == 0
assert wyoming_fact_rows == 0

if wyoming_flag == 1 and wyoming_fact_rows > 0:
    wyoming_status = "covered_with_facts"
elif wyoming_flag == 1:
    wyoming_status = "flagged_but_no_facts"
else:
    wyoming_status = "uncovered_no_facts"
assert wyoming_status == "uncovered_no_facts"

flagged_check = int(
    con.sql(
        """
        SELECT COUNT(*)
        FROM (
          SELECT state_code
          FROM dim_state
          WHERE CAST(in_rsv_net AS INTEGER) = 1
          GROUP BY state_code
        )
        """
    ).fetchone()[0]
)
fact_check = int(
    con.sql(
        """
        SELECT COUNT(*)
        FROM (
          SELECT state_code
          FROM fact_hospitalization_weekly
          WHERE pathogen_code = 'RSV'
            AND surveillance_network = 'RSV-NET'
          GROUP BY state_code
        )
        """
    ).fetchone()[0]
)
assert flagged_check == flagged_entities
assert fact_check == fact_entities

naive_fact_entities = flagged_entities
assert naive_fact_entities != fact_entities

answer = {
    "flagged_entities": flagged_entities,
    "fact_entities": fact_entities,
    "wyoming_status": wyoming_status,
}
fingerprints = {
    "flagged_entity_count": {
        "correct": flagged_entities,
        "naive": None,
        "tol": 0,
        "context": "entities",
    },
    "rsv_fact_entity_count": {
        "correct": fact_entities,
        "naive": naive_fact_entities,
        "tol": 0,
        "context": "RSV-NET entities",
    },
    "wyoming_participation_flag": {
        "correct": wyoming_flag,
        "naive": None,
        "tol": 0,
        "context": "flag",
    },
    "wyoming_rsv_fact_rows": {
        "correct": wyoming_fact_rows,
        "naive": None,
        "tol": 0,
        "context": "RSV-NET rows",
    },
}

result = {
    "task_id": "us_respiratory_surveillance.04",
    "answer": answer,
    "cross_check": "agree:dimension-and-grouped-fact-counts",
    "fingerprints": fingerprints,
}
print(json.dumps(result, sort_keys=True, separators=(",", ":")))
