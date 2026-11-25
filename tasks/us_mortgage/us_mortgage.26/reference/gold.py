import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb


def main():
    os.chdir(f"{_DATA_ROOT}/us_mortgage")
    con = duckdb.connect("output/duckdb/us_mortgage.duckdb", read_only=True)
    window = "try_cast(activity_year AS INTEGER) BETWEEN 2020 AND 2024"

    rows = con.execute(
        f"""
        SELECT try_cast(activity_year AS INTEGER) AS activity_year,
               COUNT(*)::BIGINT AS application_count,
               COUNT(DISTINCT application_id)::BIGINT AS distinct_application_ids
        FROM fact_hmda_applications
        WHERE {window}
        GROUP BY 1
        ORDER BY 1
        """
    ).fetchall()
    assert [r[0] for r in rows] == [2020, 2021, 2022, 2023, 2024]
    assert all(r[1] == r[2] for r in rows)

    total_rows = sum(r[1] for r in rows)


    check = con.execute(
        f"""
        SELECT try_cast(activity_year AS INTEGER) AS activity_year,
               COUNT(*)::BIGINT AS application_count
        FROM fact_applications
        WHERE {window}
        GROUP BY 1
        ORDER BY 1
        """
    ).fetchall()
    assert check == [(r[0], r[1]) for r in rows]

    naive_rows = con.execute(
        f"""
        SELECT try_cast(activity_year AS INTEGER) AS activity_year, COUNT(*)::BIGINT AS application_count
        FROM (
          SELECT activity_year, application_id FROM fact_applications WHERE {window}
          UNION ALL
          SELECT activity_year, application_id FROM fact_hmda_applications WHERE {window}
          UNION ALL
          SELECT activity_year, application_id FROM origination_applications WHERE {window}
        ) u
        GROUP BY 1
        ORDER BY 1
        """
    ).fetchall()
    expected_naive = [(r[0], r[1] * 3) for r in rows]
    assert naive_rows == expected_naive
    assert all(n[1] != r[1] for n, r in zip(naive_rows, rows))

    answer = {"annual_counts": [{"activity_year": str(year), "application_count": int(count)} for year, count, _ in rows]}
    answer.update({'total_applications': total_rows, 'peak_year': str(max(rows, key=lambda r: (r[1], -r[0]))[0]), 'peak_applications': int(max(r[1] for r in rows)), 'first_to_last_change': int(rows[-1][1] - rows[0][1])})
    fingerprints = {
        "annual_2020_applications": {"correct": int(rows[0][1]), "naive": int(naive_rows[0][1]), "tol": 0, "context": "2020 applications"},
        "annual_2021_applications": {"correct": int(rows[1][1]), "naive": int(naive_rows[1][1]), "tol": 0, "context": "2021 applications"},
        "annual_2022_applications": {"correct": int(rows[2][1]), "naive": int(naive_rows[2][1]), "tol": 0, "context": "2022 applications"},
        "annual_2023_applications": {"correct": int(rows[3][1]), "naive": int(naive_rows[3][1]), "tol": 0, "context": "2023 applications"},
        "annual_2024_applications": {"correct": int(rows[4][1]), "naive": int(naive_rows[4][1]), "tol": 0, "context": "2024 applications"},
        "annual_population_rows": {"correct": total_rows, "naive": total_rows * 3, "tol": 0, "context": "annual application rows"},
    }
    print(json.dumps({"task_id": "us_mortgage.26", "answer": answer, "cross_check": "agree:fact_applications grouped counts", "fingerprints": fingerprints}, separators=(",", ":"), sort_keys=True))


if __name__ == "__main__":
    main()
