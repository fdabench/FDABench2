import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb


START = "2015-01-01"
END = "2024-12-31"


def main():
    os.chdir(f"{_DATA_ROOT}/us_mortgage")
    con = duckdb.connect("output/duckdb/us_mortgage.duckdb", read_only=True)
    where = f"date BETWEEN '{START}' AND '{END}'"

    total, distinct_dates = con.execute(
        f"SELECT COUNT(*)::BIGINT, COUNT(DISTINCT date)::BIGINT FROM macro WHERE {where}"
    ).fetchone()
    total, distinct_dates = int(total), int(distinct_dates)
    excess = total - distinct_dates

    grouped = con.execute(
        f"""
        SELECT COALESCE(SUM(rows_for_date), 0)::BIGINT,
               COUNT(*)::BIGINT,
               COALESCE(SUM(GREATEST(rows_for_date - 1, 0)), 0)::BIGINT,
               COALESCE(SUM(CASE WHEN rows_for_date > 1 THEN rows_for_date ELSE 0 END), 0)::BIGINT
        FROM (
          SELECT date, COUNT(*)::BIGINT AS rows_for_date
          FROM macro
          WHERE {where}
          GROUP BY date
        ) grouped_dates
        """
    ).fetchone()
    grouped_total, grouped_dates, grouped_excess, duplicate_date_rows = map(int, grouped)
    assert (grouped_total, grouped_dates, grouped_excess) == (total, distinct_dates, excess)
    assert total == 3340
    assert distinct_dates == 2677
    assert excess == 663
    assert duplicate_date_rows == 1286

    naive_total = distinct_dates
    naive_excess = 0
    assert naive_total != total
    assert naive_excess != excess

    fingerprints = {
        "macro_window_rows": {"correct": total, "naive": naive_total, "tol": 0, "context": "macro rows"},
        "macro_window_distinct_dates": {"correct": distinct_dates, "naive": None, "tol": 0, "context": "distinct dates"},
        "macro_window_excess_rows": {"correct": excess, "naive": naive_excess, "tol": 0, "context": "excess rows"},
        "duplicate_date_rows": {"correct": duplicate_date_rows, "naive": None, "tol": 0, "context": "duplicate date rows"},
    }
    answer = {
        "total_rows": total,
        "distinct_dates": distinct_dates,
        "excess_rows": excess,
        "date_key_verdict": "Multiple observations share a date" if excess > 0 else "One observation per date",
    }
    out = {
        "task_id": "us_mortgage.08",
        "answer": answer,
        "cross_check": "agree:grouped date counts",
        "fingerprints": fingerprints,
    }
    print(json.dumps(out, separators=(",", ":"), sort_keys=True))


if __name__ == "__main__":
    main()
