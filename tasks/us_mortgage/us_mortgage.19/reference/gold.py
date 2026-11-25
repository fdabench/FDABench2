import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb


def main():
    os.chdir(f"{_DATA_ROOT}/us_mortgage")
    con = duckdb.connect("output/duckdb/us_mortgage.duckdb", read_only=True)
    window = "TRY_CAST(activity_year AS INTEGER) BETWEEN 2020 AND 2024"

    total_rows, observed_rows, missing_rows = con.execute(
        f"""
        SELECT COUNT(*)::BIGINT,
               COUNT(interest_rate)::BIGINT,
               COUNT(*) - COUNT(interest_rate)
        FROM fact_hmda_applications
        WHERE {window} AND CAST(action_taken AS VARCHAR) IN ('1','2')
        """
    ).fetchone()
    total_rows, observed_rows, missing_rows = map(int, (total_rows, observed_rows, missing_rows))

    all_application_rows, all_observed_rows = con.execute(
        f"""
        SELECT COUNT(*)::BIGINT, COUNT(interest_rate)::BIGINT
        FROM fact_hmda_applications
        WHERE {window}
        """
    ).fetchone()
    all_application_rows, all_observed_rows = map(int, (all_application_rows, all_observed_rows))

    by_action = con.execute(
        f"""
        SELECT CAST(action_taken AS VARCHAR),
               COUNT(*)::BIGINT,
               COUNT(interest_rate)::BIGINT
        FROM fact_hmda_applications
        WHERE {window}
        GROUP BY 1 ORDER BY 1
        """
    ).fetchall()
    action_rows = {str(a): (int(n), int(r)) for a, n, r in by_action}
    observed_sum = sum(r for _, r in action_rows.values())
    observed_scoped_sum = sum(action_rows[a][1] for a in ('1', '2'))
    zero_rate_action_rows = sum(n for a, (n, r) in action_rows.items() if r == 0)






    assert observed_sum == all_observed_rows
    assert observed_scoped_sum == observed_rows

    assert {a for a, (n, r) in action_rows.items() if n > 0 and r == 0} == {"3", "4", "5", "7"}

    naive_all_rows = all_application_rows
    naive_originated_only = action_rows["1"][1]



    fingerprints = {
        "pricing_population_rows": {
            "correct": total_rows, "naive": None, "tol": 0, "context": "application rows"
        },
        "observed_rate_rows": {
            "correct": observed_rows, "naive": naive_all_rows, "tol": 0, "context": "rate"
        },
        "missing_rate_rows": {
            "correct": missing_rows, "naive": 0, "tol": 0, "context": "missing rates"
        },
        "zero_rate_action_rows": {
            "correct": zero_rate_action_rows, "naive": None, "tol": 0, "context": "actions without rates"
        },
        "observed_originated_only_rows": {
            "correct": observed_rows, "naive": naive_originated_only, "tol": 0, "context": "action-1/2 observed-rate applications"
        },
        "rate_partition_rows": {
            "correct": observed_rows + missing_rows, "naive": None, "tol": 0, "context": "rate partition rows"
        }
    }
    answer = {"observed_rate_count": observed_rows}
    answer.update({'pricing_population_count': total_rows, 'missing_rate_count': missing_rows, 'rate_coverage_pct': round(observed_rows / total_rows * 100, 6)})
    out = {
        "task_id": "us_mortgage.19",
        "answer": answer,
        "cross_check": "agree:action-1/2 observed-rate count equals the action-scoped sum",
        "fingerprints": fingerprints,
    }
    print(json.dumps(out, separators=(",", ":"), sort_keys=True))


if __name__ == "__main__":
    main()
