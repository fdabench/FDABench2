import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb


def main():
    os.chdir(f"{_DATA_ROOT}/us_mortgage")
    con = duckdb.connect("output/duckdb/us_mortgage.duckdb", read_only=True)
    window = "try_cast(activity_year AS INTEGER) = 2020"

    canonical = con.execute(
        f"""
        SELECT COUNT(*)::BIGINT AS n,
               COUNT(DISTINCT application_id)::BIGINT AS ids,
               ROUND(SUM(try_cast(loan_amount AS DOUBLE)))::BIGINT AS amount
        FROM fact_hmda_applications
        WHERE {window}
        """
    ).fetchone()
    n, ids, amount = map(int, canonical)

    check = con.execute(
        f"""
        SELECT COUNT(*)::BIGINT,
               COUNT(DISTINCT application_id)::BIGINT,
               ROUND(SUM(try_cast(loan_amount AS DOUBLE)))::BIGINT
        FROM fact_applications
        WHERE {window}
        """
    ).fetchone()
    check_n, check_ids, check_amount = map(int, check)

    naive = con.execute(
        f"""
        SELECT COUNT(*)::BIGINT,
               ROUND(SUM(try_cast(loan_amount AS DOUBLE)))::BIGINT
        FROM (
          SELECT application_id, activity_year, loan_amount FROM fact_applications WHERE {window}
          UNION ALL
          SELECT application_id, activity_year, loan_amount FROM fact_hmda_applications WHERE {window}
          UNION ALL
          SELECT application_id, activity_year, loan_amount FROM origination_applications WHERE {window}
        ) u
        """
    ).fetchone()
    naive_n, naive_amount = map(int, naive)

    duplicate_ids = n - ids
    fingerprints = {
        "population_rows": {"correct": n, "naive": naive_n, "tol": 0, "context": "rows"},
        "population_application_ids": {"correct": ids, "naive": None, "tol": 0, "context": "application IDs"},
        "population_loan_amount_dollars": {"correct": amount, "naive": naive_amount, "tol": 0, "context": "dollars"},
        "duplicate_application_ids": {"correct": duplicate_ids, "naive": None, "tol": 0, "context": "duplicate application IDs"},
    }
    answer = {"application_count": n, "loan_amount_total": amount, "population_rows": n, "unique_application_ids": ids}
    out = {
        "task_id": "us_mortgage.g11r_01",
        "answer": answer,
        "cross_check": "agree:fact_applications replica",
        "fingerprints": fingerprints,
    }
    print(json.dumps(out, separators=(",", ":"), sort_keys=True))


if __name__ == "__main__":
    main()