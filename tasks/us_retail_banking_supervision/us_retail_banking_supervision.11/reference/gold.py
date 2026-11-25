#!/usr/bin/env python3
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb


TASK_ID = "us_retail_banking_supervision.11"
SCENARIO = f"{_DATA_ROOT}/us_retail_banking_supervision"


def main():
    os.chdir(SCENARIO)
    con = duckdb.connect(
        "output/duckdb/us_retail_banking_supervision.duckdb", read_only=True
    )

    period_rows = con.execute(
        """
        SELECT
          series_id,
          MIN(date) AS first_month,
          MAX(date) AS last_month,
          COUNT(*) AS observation_count
        FROM fact_bank_macro_series
        GROUP BY series_id
        ORDER BY series_id
        """
    ).fetchall()
    assert len(period_rows) == 6
    series_periods = [
        {
            "series_name": str(series_id),
            "first_month": str(first_month),
            "last_month": str(last_month),
            "observation_count": int(observation_count),
        }
        for series_id, first_month, last_month, observation_count in period_rows
    ]

    total_observations = int(
        con.execute("SELECT COUNT(*) FROM fact_bank_macro_series").fetchone()[0]
    )
    series_count = int(
        con.execute(
            "SELECT COUNT(DISTINCT series_id) FROM fact_bank_macro_series"
        ).fetchone()[0]
    )
    common_dates = int(
        con.execute(
            """
            SELECT COUNT(*)
            FROM (
              SELECT date
              FROM fact_bank_macro_series
              GROUP BY date
              HAVING COUNT(DISTINCT series_id) = (
                SELECT COUNT(DISTINCT series_id) FROM fact_bank_macro_series
              )
            )
            """
        ).fetchone()[0]
    )
    common_panel_observations = int(common_dates * series_count)
    retention_pct = round(100.0 * common_panel_observations / total_observations, 2)

    assert series_count == 6
    assert total_observations == 2248
    assert common_dates == 85
    assert common_panel_observations == 510
    assert retention_pct == 22.69
    assert [x[0] for x in period_rows] == [
        "CORCCACBS",
        "DRCCLACBS",
        "DRCLACBS",
        "REVOLSL",
        "TDSP",
        "TOTALSL",
    ]
    assert [x[3] for x in period_rows] == [165, 141, 157, 700, 85, 1000]

    raw_rows = con.execute(
        "SELECT series_id, date FROM fact_bank_macro_series"
    ).fetchall()
    by_series = {}
    for series_id, date in raw_rows:
        by_series.setdefault(series_id, []).append(date)
    assert len(raw_rows) == total_observations
    assert len(by_series) == series_count
    assert [
        (sid, min(by_series[sid]), max(by_series[sid]), len(by_series[sid]))
        for sid in sorted(by_series)
    ] == [
        (x["series_name"], x["first_month"], x["last_month"], x["observation_count"])
        for x in series_periods
    ]
    date_sets = [set(values) for values in by_series.values()]
    assert len(set.intersection(*date_sets)) == common_dates
    assert common_panel_observations == len(
        [(sid, date) for sid, date in raw_rows if date in set.intersection(*date_sets)]
    )

    naive_observation_denominator = common_panel_observations
    naive_common_dates = int(
        con.execute(
            "SELECT COUNT(DISTINCT date) FROM fact_bank_macro_series"
        ).fetchone()[0]
    )
    common_date_values = {
        row[0]
        for row in con.execute(
            """
            SELECT date
            FROM fact_bank_macro_series
            GROUP BY date
            HAVING COUNT(DISTINCT series_id) = (
              SELECT COUNT(DISTINCT series_id) FROM fact_bank_macro_series
            )
            """
        ).fetchall()
    }
    naive_inner_periods = [
        {
            "series_name": str(series_id),
            "first_month": str(first_month),
            "last_month": str(last_month),
            "observation_count": int(observation_count),
        }
        for series_id, first_month, last_month, observation_count in con.execute(
            """
            SELECT series_id, MIN(date), MAX(date), COUNT(*)
            FROM fact_bank_macro_series
            WHERE date IN (SELECT UNNEST(?))
            GROUP BY series_id
            ORDER BY series_id
            """,
            [list(common_date_values)],
        ).fetchall()
    ]
    assert naive_observation_denominator != total_observations
    assert naive_common_dates != common_dates
    assert naive_inner_periods != series_periods

    answer = {
        "series_periods": series_periods,
        "common_dates": common_dates,
        "recommended_denominator": "Full-history basis",
        "series_count": series_count,
        "long_format_observations": total_observations,
        "common_panel_observations": common_panel_observations,
        "common_panel_retention_pct": retention_pct,
    }
    fingerprints = {
        "series_count": {
            "correct": series_count,
            "naive": None,
            "tol": 0,
            "context": "macro series",
        },
        "long_format_observations": {
            "correct": total_observations,
            "naive": naive_observation_denominator,
            "tol": 0,
            "context": "macro observations",
        },
        "common_dates": {
            "correct": common_dates,
            "naive": naive_common_dates,
            "tol": 0,
            "context": "common dates",
        },
        "common_panel_observations": {
            "correct": common_panel_observations,
            "naive": total_observations,
            "tol": 0,
            "context": "common-date observations",
        },
        "common_panel_retention_pct": {
            "correct": retention_pct,
            "naive": 100.0,
            "tol": 0.01,
            "context": "observation retention percent",
        },
    }
    assert fingerprints["long_format_observations"]["correct"] != fingerprints[
        "long_format_observations"
    ]["naive"]
    assert fingerprints["common_dates"]["correct"] != fingerprints["common_dates"]["naive"]
    assert fingerprints["common_panel_observations"]["correct"] != fingerprints[
        "common_panel_observations"
    ]["naive"]
    assert fingerprints["common_panel_retention_pct"]["correct"] != fingerprints[
        "common_panel_retention_pct"
    ]["naive"]

    print(
        json.dumps(
            {
                "task_id": TASK_ID,
                "answer": answer,
                "cross_check": "agree:SQL-period-aggregate-and-Python-date-intersection",
                "fingerprints": fingerprints,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
    )


if __name__ == "__main__":
    main()
