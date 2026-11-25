#!/usr/bin/env python3
"""Executable gold answer for us_mortgage.21."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb


SCENARIO = f"{_DATA_ROOT}/us_mortgage"
DB_PATH = "output/duckdb/us_mortgage.duckdb"


def main() -> None:
    os.chdir(SCENARIO)
    con = duckdb.connect(DB_PATH, read_only=True)

    row = con.execute(
        """
        SELECT
          COUNT(*) AS application_rows,
          COUNT(*) FILTER (WHERE try_cast(loan_to_value_ratio AS DOUBLE) IS NOT NULL) AS ltv_nonnull,
          COUNT(*) FILTER (
            WHERE try_cast(loan_to_value_ratio AS DOUBLE) IS NOT NULL
              AND (try_cast(loan_to_value_ratio AS DOUBLE) < 0
                   OR try_cast(loan_to_value_ratio AS DOUBLE) > 100)
          ) AS ltv_out_of_range,
          AVG(try_cast(loan_to_value_ratio AS DOUBLE)) AS ltv_naive_mean,
          AVG(try_cast(loan_to_value_ratio AS DOUBLE)) FILTER (
            WHERE try_cast(loan_to_value_ratio AS DOUBLE) BETWEEN 0 AND 100
          ) AS ltv_valid_mean,
          COUNT(*) FILTER (WHERE action_taken IN ('3','4','5','7')) AS rate_missing_actions,
          COUNT(*) FILTER (WHERE try_cast(income AS DOUBLE) > 0) AS income_numeric_rows,
          SUM(try_cast(income AS DOUBLE)) FILTER (WHERE try_cast(income AS DOUBLE) > 0) AS income_sum_thousands,
          COUNT(*) FILTER (WHERE interest_rate IS NOT NULL) AS observed_rate_rows
        FROM fact_hmda_applications
        WHERE activity_year BETWEEN '2020' AND '2024'
        """
    ).fetchone()
    (
        application_rows,
        ltv_nonnull,
        ltv_out_of_range,
        ltv_naive_mean,
        ltv_valid_mean,
        rate_missing_actions,
        income_numeric_rows,
        income_sum_thousands,
        observed_rate_rows,
    ) = row
    application_rows = int(application_rows)
    ltv_nonnull = int(ltv_nonnull)
    ltv_out_of_range = int(ltv_out_of_range)
    rate_missing_actions = int(rate_missing_actions)
    income_numeric_rows = int(income_numeric_rows)
    observed_rate_rows = int(observed_rate_rows)
    ltv_naive_mean = float(ltv_naive_mean)
    ltv_valid_mean = float(ltv_valid_mean)
    income_sum_thousands = float(income_sum_thousands)

    records = con.execute(
        """
        SELECT activity_year, action_taken, loan_to_value_ratio, interest_rate, income
        FROM fact_hmda_applications
        WHERE activity_year BETWEEN '2020' AND '2024'
        ORDER BY activity_year, application_id
        """
    ).fetchall()
    assert len(records) == application_rows
    py_ltv = [float(r[2]) for r in records if r[2] is not None and str(r[2]).strip() != ""]
    py_valid_ltv = [v for v in py_ltv if 0 <= v <= 100]
    py_out_of_range = [v for v in py_ltv if v < 0 or v > 100]
    py_rate_missing = [r for r in records if r[1] in {"3", "4", "5", "7"}]
    py_income = [float(r[4]) for r in records if r[4] is not None and str(r[4]).strip() != "" and float(r[4]) > 0]
    py_observed_rates = [r for r in records if r[3] is not None and str(r[3]).strip() != ""]
    assert len(py_ltv) == ltv_nonnull
    assert len(py_valid_ltv) == ltv_nonnull - ltv_out_of_range
    assert len(py_out_of_range) == ltv_out_of_range
    assert len(py_rate_missing) == rate_missing_actions
    assert len(py_income) == income_numeric_rows
    assert len(py_observed_rates) == observed_rate_rows
    py_naive_mean = sum(py_ltv) / len(py_ltv)
    py_valid_mean = sum(py_valid_ltv) / len(py_valid_ltv)
    py_income_sum = sum(py_income)
    assert abs(py_naive_mean - ltv_naive_mean) < 1e-10
    assert abs(py_valid_mean - ltv_valid_mean) < 1e-10
    assert abs(py_income_sum - income_sum_thousands) < 1e-10










    mean_ltv = round(ltv_valid_mean, 3)
    findings = [
        {
            "defect_kind": "out_of_range_ltv",
            "location": "fact_hmda_applications.loan_to_value_ratio",
            "magnitude": ltv_out_of_range,
            "naive_mean_ltv": round(ltv_naive_mean, 6),
            "valid_mean_ltv": round(ltv_valid_mean, 6),
            "expected_treatment": "range_policy",
        },
        {
            "defect_kind": "missing_interest_rate_by_action",
            "location": "fact_hmda_applications.interest_rate[action_taken in 3,4,5,7]",
            "magnitude": rate_missing_actions,
            "expected_treatment": "rate_coverage_policy",
        },
        {
            "defect_kind": "income_thousands_unit",
            "location": "fact_hmda_applications.income",
            "magnitude": income_numeric_rows,
            "naive_total_dollars": round(income_sum_thousands, 3),
            "correct_total_dollars": round(income_sum_thousands * 1000, 3),
            "expected_treatment": "income_scale_policy",
        },
    ]
    with open(os.path.join(os.path.dirname(__file__), "gold_findings.json"), encoding="utf-8") as fh:
        assert json.load(fh) == findings

    fingerprints = {
        "application_population_rows": {"correct": application_rows, "naive": None, "tol": 0, "context": "application rows"},
        "ltv_nonnull_rows": {"correct": ltv_nonnull, "naive": None, "tol": 0, "context": "LTV rows"},
        "ltv_out_of_range_rows": {"correct": ltv_out_of_range, "naive": 0, "tol": 0, "context": "LTV rows"},
        "ltv_valid_mean_percent": {"correct": round(ltv_valid_mean, 6), "naive": round(ltv_naive_mean, 6), "tol": float("0.000001"), "context": "LTV percent"},
        "action_rate_missing_rows": {"correct": rate_missing_actions, "naive": 0, "tol": 0, "context": "interest-rate rows"},
        "income_numeric_rows": {"correct": income_numeric_rows, "naive": 0, "tol": 0, "context": "income rows"},
        "income_total_dollars": {"correct": round(income_sum_thousands * 1000, 3), "naive": round(income_sum_thousands, 3), "tol": float("0.001"), "context": "income dollars"},
    }
    for ref, fp in fingerprints.items():
        if fp["naive"] is not None:
            assert abs(fp["correct"] - fp["naive"]) > fp["tol"], ref

    answer = {"mean_ltv": mean_ltv, "findings": findings}
    answer.update({'ltv_valid_count': ltv_nonnull - ltv_out_of_range, 'ltv_excluded_count': ltv_out_of_range})
    print(json.dumps({
        "task_id": "us_mortgage.21",
        "answer": answer,
        "cross_check": "agree:SQL range profile and ordered Python recomputation",
        "fingerprints": fingerprints,
    }, sort_keys=True, separators=(",", ":")))
    con.close()


if __name__ == "__main__":
    main()
