import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import duckdb

DB = f"{_DATA_ROOT}/us_respiratory_surveillance/output/duckdb/us_respiratory_surveillance.duckdb"

def compute(task_id, state_code, state_name):
    con = duckdb.connect(DB, read_only=True)
    try:
        params = [state_code]
        row_count = int(con.execute("""SELECT COUNT(*) FROM fact_pi_mortality_weekly_state
            WHERE state_code=? AND mmwr_year='2023' AND CAST(mmwr_week AS INTEGER) BETWEEN 1 AND 43""", params).fetchone()[0])
        entity_count = int(con.execute("""SELECT COUNT(DISTINCT state_code) FROM fact_pi_mortality_weekly_state
            WHERE state_code=? AND mmwr_year='2023' AND CAST(mmwr_week AS INTEGER) BETWEEN 1 AND 43""", params).fetchone()[0])
        week_count = int(con.execute("""SELECT COUNT(DISTINCT mmwr_week) FROM fact_pi_mortality_weekly_state
            WHERE state_code=? AND mmwr_year='2023' AND CAST(mmwr_week AS INTEGER) BETWEEN 1 AND 43""", params).fetchone()[0])
        age_count = int(con.execute("""SELECT COUNT(DISTINCT age_group_code) FROM fact_pi_mortality_weekly_state
            WHERE state_code=? AND mmwr_year='2023' AND CAST(mmwr_week AS INTEGER) BETWEEN 1 AND 43""", params).fetchone()[0])
        observed_sum = int(con.execute("""SELECT COALESCE(SUM(TRY_CAST(covid_19_deaths AS BIGINT)), 0)
            FROM fact_pi_mortality_weekly_state WHERE state_code=? AND mmwr_year='2023'
            AND CAST(mmwr_week AS INTEGER) BETWEEN 1 AND 43""", params).fetchone()[0])
        suppressed_cells = int(con.execute("""SELECT COUNT(*) FROM fact_pi_mortality_weekly_state
            WHERE state_code=? AND mmwr_year='2023' AND CAST(mmwr_week AS INTEGER) BETWEEN 1 AND 43
            AND covid_19_deaths IS NULL""", params).fetchone()[0])
        lower_bound = observed_sum + suppressed_cells
        expected_grid_rows = entity_count * week_count * age_count
        assert (row_count, entity_count, week_count, age_count) == (172, 1, 43, 4)
        assert row_count == expected_grid_rows
        assert suppressed_cells > 0

        values = con.execute("""SELECT covid_19_deaths FROM fact_pi_mortality_weekly_state
            WHERE state_code=? AND mmwr_year='2023' AND CAST(mmwr_week AS INTEGER) BETWEEN 1 AND 43
            ORDER BY mmwr_week, age_group_code""", params).fetchall()
        py_observed = sum(int(v[0]) for v in values if v[0] is not None)
        py_suppressed = sum(1 for v in values if v[0] is None)
        assert py_observed == observed_sum and py_suppressed == suppressed_cells
        assert py_observed + py_suppressed == lower_bound
        naive_total = observed_sum
        assert naive_total != lower_bound
    finally:
        con.close()

    answer = {
        "lower_bound_deaths": lower_bound,
        "blank_meaning": "SUPPRESSED_1_TO_9_DEATHS",
        "audit_expected_mortality_grid_rows": expected_grid_rows,
        "audit_lower_bound_covid_deaths": lower_bound,
        "audit_mortality_entities": entity_count,
        "audit_mortality_table_rows": row_count,
        "audit_mortality_weeks": week_count,
        "audit_observed_covid_deaths": observed_sum,
        "audit_suppressed_mortality_cells": suppressed_cells,
    }
    fingerprints = {
        "mortality_table_rows": {"correct": row_count, "naive": None, "tol": 0, "context": f"{state_name} mortality rows"},
        "expected_mortality_grid_rows": {"correct": expected_grid_rows, "naive": None, "tol": 0, "context": f"{state_name} expected grid rows"},
        "mortality_entities": {"correct": entity_count, "naive": None, "tol": 0, "context": f"{state_name} mortality entities"},
        "mortality_weeks": {"correct": week_count, "naive": None, "tol": 0, "context": f"{state_name} mortality weeks"},
        "suppressed_mortality_cells": {"correct": suppressed_cells, "naive": 0, "tol": 0, "context": f"{state_name} suppressed death cells"},
        "observed_covid_deaths": {"correct": observed_sum, "naive": None, "tol": 0, "context": f"{state_name} observed deaths"},
        "lower_bound_covid_deaths": {"correct": lower_bound, "naive": naive_total, "tol": 0, "context": f"{state_name} lower-bound deaths"},
    }
    return {"task_id": task_id, "answer": answer,
            "cross_check": "agree:SQL-sum-plus-null-count-and-independent-row-iteration",
            "fingerprints": fingerprints}


def rs_r1_04_i2():
    """Reconcile the United States vaccination migration slice for 2024 weeks 27-52."""
    from collections import Counter, defaultdict
    from g8f_gold_core import _conn

    columns = (
        "state_code,mmwr_year,mmwr_week,age_group_code,pathogen_code,dose_class,"
        "demographic_level,season_label,source_id,coverage_pct,ci_half_width,"
        "unweighted_sample_size"
    )
    scope = (
        " WHERE state_code='US' AND CAST(mmwr_year AS INTEGER)=2024"
        " AND CAST(mmwr_week AS INTEGER) BETWEEN 27 AND 52"
    )
    con = _conn()
    try:
        rows = con.execute(
            "SELECT " + columns + " FROM fact_vaccination_coverage_weekly_2" + scope
        ).fetchall()
        standalone = con.execute(
            "SELECT " + columns + " FROM fact_vaccination_coverage_weekly" + scope
        ).fetchall()
    finally:
        con.close()

    rows = [tuple(None if x is None else str(x) for x in r) for r in rows]
    standalone = [tuple(None if x is None else str(x) for x in r) for r in standalone]
    counts = Counter((r[8], r[4]) for r in rows)
    covid = [r for r in rows if r[8] == "cdc_covid_vax_jurisdiction" and r[4] == "COVID"]
    legacy = [r for r in standalone if r[8] == "cdc_covid_vax_jurisdiction" and r[4] == "COVID"]
    groups = defaultdict(list)
    for r in covid:
        groups[r[:9]].append(r[9:])
    conflicts = sum(len(set(values)) > 1 for values in groups.values())
    repeated_surplus = sum(len(values) - 1 for values in groups.values())
    identical_surplus = sum(len(values) - len(set(values)) for values in groups.values())
    a, b = Counter(covid), Counter(legacy)
    unmatched = sum((a - b).values()) + sum((b - a).values())

    product_rows = [
        {"source_label": source, "pathogen_label": pathogen, "row_count": n}
        for (source, pathogen), n in sorted(counts.items())
    ]
    answer = {
        "product_rows": product_rows,
        "covid_distinct_keys": len(groups),
        "covid_conflicting_keys": conflicts,
        "standalone_unmatched_rows": unmatched,
        "union_caveat": "Keep products separate and resolve conflicting observations",
    }
    fingerprints = {
        "covid_distinct_keys": {
            "correct": len(groups), "naive": len({r[:9] for r in rows}), "tol": 0,
            "context": "Counting all union products as COVID keys",
        },
        "covid_conflicting_keys": {
            "correct": conflicts, "naive": sum(len(v) > 1 for v in groups.values()), "tol": 0,
            "context": "Equating every repeated key with conflicting measures",
        },
    }
    assert all(x["correct"] != x["naive"] for x in fingerprints.values())
    assert unmatched == 0 and conflicts > 0 and identical_surplus > 0
    return {
        "task_id": "us_respiratory_surveillance.g11x_rs-r1-04_i2",
        "answer": answer,
        "cross_check": "agree:scoped-DuckDB-and-independent-multiset-reconciliation",
        "fingerprints": fingerprints,
        "data_checks": {
            "entity": "US",
            "period": "2024-W27 through 2024-W52",
            "covid_rows": len(covid),
            "covid_distinct_keys": len(groups),
            "covid_conflicting_keys": conflicts,
            "repeated_covid_row_surplus": repeated_surplus,
            "identical_repeat_surplus": identical_surplus,
        },
    }
