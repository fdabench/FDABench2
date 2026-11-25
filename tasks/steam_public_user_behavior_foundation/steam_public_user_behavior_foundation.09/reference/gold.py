import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
from collections import Counter

import duckdb


TASK_ID = "steam_public_user_behavior_foundation.09"
DB = f"{_DATA_ROOT}/steam_public_user_behavior_foundation/output/duckdb/steam_public_user_behavior_foundation.duckdb"


def main():
    os.chdir(f"{_DATA_ROOT}/steam_public_user_behavior_foundation")
    con = duckdb.connect(DB, read_only=True)

    counts = con.execute(
        """
        SELECT steam_appid, count(*) AS review_count
        FROM fact_steam_review
        GROUP BY steam_appid
        ORDER BY steam_appid
        """
    ).fetchall()
    assert len(counts) == 20
    per_title = [int(row[1]) for row in counts]
    minimum = min(per_title)
    maximum = max(per_title)
    assert minimum == 799
    assert maximum == 800

    months = [row[0] for row in con.execute(
        "SELECT DISTINCT review_created_month FROM fact_steam_review "
        "WHERE review_created_month IS NOT NULL ORDER BY review_created_month"
    ).fetchall()]
    assert months == ["2026-04", "2026-05"]

    total_rows = int(con.execute("SELECT count(*) FROM fact_steam_review").fetchone()[0])
    title_count = int(con.execute("SELECT count(DISTINCT steam_appid) FROM fact_steam_review").fetchone()[0])
    latest_month = con.execute("SELECT max(review_created_month) FROM fact_steam_review").fetchone()[0]
    latest_only_months = [latest_month]
    assert total_rows == 15999
    assert title_count == 20

    raw = con.execute(
        "SELECT steam_appid, review_created_month FROM fact_steam_review "
        "ORDER BY steam_appid, review_created_month, recommendationid"
    ).fetchall()
    by_title = Counter(row[0] for row in raw)
    python_months = sorted({row[1] for row in raw if row[1] is not None})
    assert min(by_title.values()) == minimum
    assert max(by_title.values()) == maximum
    assert python_months == months

    naive_minimum = total_rows
    naive_maximum = total_rows
    naive_months = latest_only_months
    assert naive_minimum != minimum
    assert naive_maximum != maximum
    assert naive_months != months

    schema = [
        {"name": "minimum_per_title", "type": "integer"},
        {"name": "maximum_per_title", "type": "integer"},
        {"name": "captured_row_count", "type": "integer"},
        {"name": "captured_title_count", "type": "integer"},
        {"name": "observed_months", "type": "string"},
        {"name": "limitation_code", "type": "string"},
        {"name": "limitation_note", "type": "string"},
    ]
    answer = {
        "artifact_path": "submission/review_sample_note.csv",
        "schema": schema,
        "captured_row_count": total_rows,
        "captured_title_count": title_count,
        "minimum_per_title": minimum,
        "maximum_per_title": maximum,
        "observed_months": months,
        "limitation_code": "capped_recent_sample_not_population_census",
    }
    fingerprints = {
        "review_row_count": {"correct": total_rows, "naive": None, "tol": 0},
        "title_count": {"correct": title_count, "naive": None, "tol": 0},
        "per_title_minimum": {"correct": minimum, "naive": naive_minimum, "tol": 0},
        "per_title_maximum": {"correct": maximum, "naive": naive_maximum, "tol": 0},
        "observed_month_count": {"correct": len(months), "naive": len(naive_months), "tol": 0},
        "latest_month_row_count": {
            "correct": int(sum(1 for row in raw if row[1] == latest_month)),
            "naive": None,
            "tol": 0,
        },
    }
    print(json.dumps({"task_id": TASK_ID, "answer": answer,
                      "cross_check": "agree:grouped per-title counts and independent fetched-row counts",
                      "fingerprints": fingerprints}, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
