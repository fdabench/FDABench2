#!/usr/bin/env python3
"""Gold solution for the season-scoped CDC national ILI baseline task."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import re

import duckdb


TASK_ID = "us_respiratory_surveillance.10"
SCENARIO = f"{_DATA_ROOT}/us_respiratory_surveillance"
DB = os.path.join(SCENARIO, "output/duckdb/us_respiratory_surveillance.duckdb")
DOC = os.path.join(
    SCENARIO,
    "output/documents/methodology/respiratory_data_methodology/raw/ilinet_overview.html",
)


def latest_week_summary(con, table, baseline, low_activity):
    q = f"""
        WITH ranked AS (
          SELECT mmwr_year, mmwr_week, TRY_CAST(ili AS DOUBLE) AS ili,
                 ROW_NUMBER() OVER (
                   PARTITION BY mmwr_year, mmwr_week, state_code, age_group_code
                   ORDER BY TRY_CAST(issue AS INTEGER) DESC, issue DESC
                 ) AS rn
          FROM {table}
          WHERE state_code = 'US' AND age_group_code = 'total'
        )
        SELECT COUNT(*) AS week_rows,
               COUNT(*) FILTER (WHERE ili > {baseline}) AS above_baseline,
               COUNT(*) FILTER (WHERE ili > {low_activity}) AS above_low_activity
        FROM ranked
        WHERE rn = 1
    """
    return tuple(int(x) for x in con.execute(q).fetchone())


def all_snapshot_rows(con, table):
    n = con.execute(
        f"SELECT COUNT(*) FROM {table} WHERE state_code = 'US' AND age_group_code = 'total'"
    ).fetchone()[0]
    return int(n)


def extract_baseline(html):
    m = re.search(
        r"During the 2025-2026 influenza season,\s*the national baseline is\s*([0-9]+(?:\.[0-9]+)?)%",
        html,
        flags=re.I,
    )
    assert m, "season-specific baseline sentence missing"
    direct = round(float(m.group(1)), 1)

    rendered = re.sub(r"<[^>]+>", " ", html)
    rendered = re.sub(r"&ndash;|&#x2013;", "-", rendered)
    rendered = re.sub(r"\s+", " ", rendered)
    m2 = re.search(
        r"2025-2026 influenza season, the national baseline is\s*([0-9]+(?:\.[0-9]+)?)%",
        rendered,
        flags=re.I,
    )
    assert m2, "rendered methodology sentence missing"
    rendered_value = round(float(m2.group(1)), 1)
    assert direct == rendered_value

    low = re.search(
        r"non-influenza time period.*?less than\s*([0-9]+(?:\.[0-9]+)?)%",
        rendered,
        flags=re.I,
    )
    assert low, "low-activity definition missing"
    low_activity = round(float(low.group(1)), 1)
    return direct, low_activity


def main():
    os.chdir(SCENARIO)
    con = duckdb.connect(DB, read_only=True)
    with open(DOC, "r", encoding="utf-8") as fh:
        html = fh.read()

    baseline, naive_baseline = extract_baseline(html)
    week_rows, above_31, above_20 = latest_week_summary(con, "fact_ili_weekly", baseline, naive_baseline)
    parquet_rows, parquet_31, parquet_20 = latest_week_summary(con, "fact_ili_weekly_parquet", baseline, naive_baseline)
    snapshot_rows = all_snapshot_rows(con, "fact_ili_weekly")

    assert baseline == 3.1
    assert naive_baseline == 2.0
    assert week_rows == 172
    assert snapshot_rows == 9833
    assert (above_31, above_20) == (53, 103)
    assert (parquet_rows, parquet_31, parquet_20) == (week_rows, above_31, above_20)

    assert baseline != naive_baseline
    assert above_31 != above_20

    answer = {
        "baseline_percent": baseline,
        "interpretation": "Reference option",
    }
    fingerprints = {
        "season_baseline_percent": {
            "correct": baseline, "naive": naive_baseline, "tol": 0,
            "context": "baseline"
        },
        "latest_national_week_rows": {
            "correct": week_rows, "naive": snapshot_rows, "tol": 0,
            "context": "weekly rows"
        },
        "weeks_above_season_baseline": {
            "correct": above_31, "naive": above_20, "tol": 0,
            "context": "weeks"
        },
        "parquet_crosscheck_weeks": {
            "correct": parquet_31, "naive": None, "tol": 0,
            "context": "weeks"
        }
    }
    for ref, fp in fingerprints.items():
        if fp["naive"] is not None:
            assert abs(fp["correct"] - fp["naive"]) > fp["tol"], ref

    print(json.dumps({
        "task_id": TASK_ID,
        "answer": answer,
        "cross_check": "agree:HTML extraction and parquet latest-week threshold counts",
        "fingerprints": fingerprints,
    }, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
