import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb


SCENARIO_DIR = f"{_DATA_ROOT}/us_mortgage"
DB_PATH = os.path.join(SCENARIO_DIR, "output", "duckdb", "us_mortgage.duckdb")
ACS_CSV = os.path.join(
    SCENARIO_DIR, "output", "datasets", "origination", "hmda", "ext_acs_tract.csv"
)
PUDB_CSV = os.path.join(
    SCENARIO_DIR, "output", "datasets", "origination", "hmda", "ext_pudb_sf_ctf.csv"
)


def main():
    os.chdir(SCENARIO_DIR)
    con = duckdb.connect(DB_PATH, read_only=True)
    try:
        total, tract_rows, enterprise_rows, rows_without_context = con.execute(
            """
            SELECT
              COUNT(*) AS total_rows,
              COUNT(*) FILTER (WHERE acs_year IS NOT NULL) AS first_context_group_rows,
              COUNT(*) FILTER (
                WHERE enterprise IS NOT NULL AND activity_year IS NOT NULL
              ) AS second_context_group_rows,
              COUNT(*) FILTER (
                WHERE acs_year IS NULL
                  AND enterprise IS NULL
                  AND activity_year IS NULL
              ) AS rows_without_context
            FROM origination_hmda
            """
        ).fetchone()
        total = int(total)
        tract_rows = int(tract_rows)
        enterprise_rows = int(enterprise_rows)
        rows_without_context = int(rows_without_context)

        assert total == 767708
        assert tract_rows == 27026
        assert enterprise_rows == 719197
        assert rows_without_context == 21485

        partition_sum = tract_rows + enterprise_rows + rows_without_context
        assert partition_sum == total
        overlap_rows = con.execute(
            """
            SELECT COUNT(*)
            FROM origination_hmda
            WHERE (acs_year IS NOT NULL AND enterprise IS NOT NULL)
               OR (acs_year IS NOT NULL AND activity_year IS NOT NULL)
               OR (enterprise IS NOT NULL AND activity_year IS NULL)
            """
        ).fetchone()[0]
        assert int(overlap_rows) == 0

        naive_all_rows = total
        naive_tract_rows = total - naive_all_rows
        naive_unmarked_rows = total - naive_all_rows
        assert naive_all_rows != enterprise_rows
        assert naive_all_rows != tract_rows
        assert naive_tract_rows != tract_rows
        assert naive_unmarked_rows != rows_without_context

        csv_tract_rows = int(
            con.execute(f"SELECT COUNT(*) FROM read_csv_auto('{ACS_CSV}', header=true)").fetchone()[0]
        )
        csv_enterprise_rows = int(
            con.execute(f"SELECT COUNT(*) FROM read_csv_auto('{PUDB_CSV}', header=true)").fetchone()[0]
        )
        assert csv_tract_rows == tract_rows
        assert csv_enterprise_rows == enterprise_rows
        assert total - csv_tract_rows - csv_enterprise_rows == rows_without_context

        answer = {
            "first_context_group_rows": tract_rows,
            "second_context_group_rows": enterprise_rows,
            "rows_without_context": rows_without_context,
            "staging_rows": total,
        }
        fingerprints = {
            "staging_total_rows": {
                "correct": total,
                "naive": None,
                "tol": 0,
                "context": "rows",
            },
            "first_context_group_rows": {
                "correct": tract_rows,
                "naive": naive_tract_rows,
                "tol": 0,
                "context": "rows",
            },
            "second_context_group_rows": {
                "correct": enterprise_rows,
                "naive": naive_all_rows,
                "tol": 0,
                "context": "rows",
            },
            "rows_without_context": {
                "correct": rows_without_context,
                "naive": naive_unmarked_rows,
                "tol": 0,
                "context": "rows",
            },
            "reported_unmarked_rows": {
                "correct": rows_without_context,
                "naive": naive_unmarked_rows,
                "tol": 0,
                "context": "rows",
            },
            "partition_conservation_rows": {
                "correct": partition_sum,
                "naive": None,
                "tol": 0,
                "context": "rows",
            },
        }
        assert fingerprints["second_context_group_rows"]["correct"] != fingerprints["second_context_group_rows"]["naive"]
        assert fingerprints["rows_without_context"]["correct"] != fingerprints["rows_without_context"]["naive"]
        assert fingerprints["first_context_group_rows"]["correct"] != fingerprints["first_context_group_rows"]["naive"]

        print(
            json.dumps(
                {
                    "task_id": "us_mortgage.03",
                    "answer": answer,
                    "cross_check": "agree:marker partition and independent ACS/PUDB source counts",
                    "fingerprints": fingerprints,
                },
                sort_keys=True,
                separators=(",", ":"),
            )
        )
    finally:
        con.close()


if __name__ == "__main__":
    main()
