#!/usr/bin/env python3
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import statistics

import duckdb


SCENARIO = f"{_DATA_ROOT}/ipeds"
DB_PATH = "output/duckdb/ipeds.duckdb"


def main() -> None:
    os.chdir(SCENARIO)
    con = duckdb.connect(DB_PATH, read_only=True)

    universe_rows = int(con.execute(
        """
        SELECT COUNT(*)
        FROM fact_scorecard_institution
        WHERE control IN ('2', '3')
        """
    ).fetchone()[0])
    observed_rows, median_value, mean_value = con.execute(
        """
        SELECT COUNT(*),
               MEDIAN(TRY_CAST(earnings_md_10yr AS DOUBLE)),
               AVG(TRY_CAST(earnings_md_10yr AS DOUBLE))
        FROM fact_scorecard_institution
        WHERE control IN ('2', '3')
          AND TRY_CAST(earnings_md_10yr AS DOUBLE) IS NOT NULL
        """
    ).fetchone()
    observed_rows = int(observed_rows)
    median_value = float(median_value)
    mean_value = float(mean_value)
    unavailable_rows = universe_rows - observed_rows

    eligible = [
        float(row[0])
        for row in con.execute(
            """
            SELECT earnings_md_10yr
            FROM fact_scorecard_institution
            WHERE control IN ('2', '3')
              AND TRY_CAST(earnings_md_10yr AS DOUBLE) IS NOT NULL
            ORDER BY unitid
            """
        ).fetchall()
    ]
    python_median = float(statistics.median(eligible))

    assert universe_rows == 4226
    assert observed_rows == len(eligible) == 3167
    assert unavailable_rows == 1059
    assert median_value == python_median == 38933.0
    assert abs(mean_value - median_value) > 1.0

    nonprofit_observed_rows, nonprofit_median = con.execute(
        """
        SELECT COUNT(*), MEDIAN(TRY_CAST(earnings_md_10yr AS DOUBLE))
        FROM fact_scorecard_institution
        WHERE control = '2'
          AND TRY_CAST(earnings_md_10yr AS DOUBLE) IS NOT NULL
        """
    ).fetchone()
    nonprofit_observed_rows = int(nonprofit_observed_rows)
    nonprofit_median = float(nonprofit_median)
    nonprofit_universe_rows = int(con.execute(
        """
        SELECT COUNT(*)
        FROM fact_scorecard_institution
        WHERE control = '2'
        """
    ).fetchone()[0])
    assert nonprofit_universe_rows == 1901
    assert nonprofit_observed_rows == 1422
    assert nonprofit_median == 52213.5

    headline = int(round(median_value))
    naive_average_headline = int(round(mean_value))
    naive_nonprofit_headline = int(round(nonprofit_median))
    assert headline == 38933
    assert headline != naive_average_headline
    assert headline != naive_nonprofit_headline

    fingerprints = {
        "private_universe_rows": {
            "correct": universe_rows,
            "naive": nonprofit_universe_rows,
            "tol": 0,
            "context": "private rows",
        },
        "private_unavailable_rows": {"correct": unavailable_rows, "naive": 0, "tol": 0, "context": "unavailable rows"},
        "private_observed_earnings_rows": {
            "correct": observed_rows,
            "naive": nonprofit_observed_rows,
            "tol": 0,
            "context": "earnings institutions",
        },
        "private_earnings_median": {
            "correct": median_value,
            "naive": mean_value,
            "tol": 0,
            "context": "dollars",
        },
        "private_earnings_headline": {
            "correct": headline,
            "naive": naive_average_headline,
            "tol": 0,
            "context": "USD",
        },
        "private_nonprofit_median": {
            "correct": median_value,
            "naive": nonprofit_median,
            "tol": 0,
            "context": "earnings median",
        },
    }
    for ref, fp in fingerprints.items():
        if fp["naive"] is not None:
            assert abs(float(fp["correct"]) - float(fp["naive"])) > fp["tol"], ref

    answer = {"private_earnings": headline, "private_universe_rows": universe_rows, "private_observed_earnings_rows": observed_rows, "private_unavailable_rows": unavailable_rows}
    print(json.dumps({
        "task_id": "ipeds.09",
        "answer": answer,
        "cross_check": "agree:duckdb median and Python sorted-value median",
        "fingerprints": fingerprints,
    }, sort_keys=True, separators=(",", ":")))
    con.close()


if __name__ == "__main__":
    main()
