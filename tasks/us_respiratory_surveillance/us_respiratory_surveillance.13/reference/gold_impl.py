import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb


TASK_ID = "us_respiratory_surveillance.13"
SCENARIO_ROOT = f"{_DATA_ROOT}/us_respiratory_surveillance"
DB = f"{SCENARIO_ROOT}/output/duckdb/us_respiratory_surveillance.duckdb"


def main():
    os.chdir(SCENARIO_ROOT)
    con = duckdb.connect(DB, read_only=True)

    row_count = int(con.sql("SELECT COUNT(*) FROM fact_pi_mortality_weekly_state").fetchone()[0])
    entity_count = int(con.sql("SELECT COUNT(DISTINCT state_code) FROM fact_pi_mortality_weekly_state").fetchone()[0])
    week_count = int(con.sql("SELECT COUNT(DISTINCT mmwr_year || '-W' || lpad(mmwr_week, 2, '0')) FROM fact_pi_mortality_weekly_state").fetchone()[0])
    age_count = int(con.sql("SELECT COUNT(DISTINCT age_group_code) FROM fact_pi_mortality_weekly_state").fetchone()[0])
    observed_sum = int(con.sql("SELECT COALESCE(SUM(TRY_CAST(covid_19_deaths AS BIGINT)), 0) FROM fact_pi_mortality_weekly_state").fetchone()[0])
    suppressed_cells = int(con.sql("SELECT COUNT(*) FROM fact_pi_mortality_weekly_state WHERE covid_19_deaths IS NULL").fetchone()[0])
    lower_bound = observed_sum + suppressed_cells

    assert row_count == 8944
    assert entity_count == 52
    assert week_count == 43
    assert age_count == 4
    expected_grid_rows = entity_count * week_count * age_count
    assert row_count == expected_grid_rows
    assert observed_sum == 220495
    assert suppressed_cells == 3145
    assert lower_bound == 223640

    values = con.sql("SELECT covid_19_deaths FROM fact_pi_mortality_weekly_state ORDER BY state_code, mmwr_year, mmwr_week, age_group_code").fetchall()
    py_observed = sum(int(v[0]) for v in values if v[0] is not None)
    py_suppressed = sum(1 for v in values if v[0] is None)
    assert py_observed == observed_sum
    assert py_suppressed == suppressed_cells
    assert py_observed + py_suppressed == lower_bound

    naive_total = observed_sum
    assert naive_total == 220495
    assert naive_total != lower_bound

    answer = {
        "lower_bound_deaths": lower_bound,
        "blank_meaning": "SUPPRESSED_1_TO_9_DEATHS",
    }
    fingerprints = {
        "mortality_table_rows": {"correct": row_count, "naive": None, "tol": 0, "context": "mortality rows"},
        "expected_mortality_grid_rows": {"correct": expected_grid_rows, "naive": None, "tol": 0, "context": "expected mortality grid rows"},
        "mortality_entities": {"correct": entity_count, "naive": None, "tol": 0, "context": "mortality entities"},
        "mortality_weeks": {"correct": week_count, "naive": None, "tol": 0, "context": "mortality weeks"},
        "suppressed_mortality_cells": {"correct": suppressed_cells, "naive": 0, "tol": 0, "context": "suppressed death cells"},
        "observed_covid_deaths": {"correct": observed_sum, "naive": None, "tol": 0, "context": "observed deaths"},
        "lower_bound_covid_deaths": {"correct": lower_bound, "naive": naive_total, "tol": 0, "context": "lower-bound deaths"},
    }
    result = {
        "task_id": TASK_ID,
        "answer": answer,
        "cross_check": "agree:SQL-sum-plus-null-count-and-independent-row-iteration",
        "fingerprints": fingerprints,
    }
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
