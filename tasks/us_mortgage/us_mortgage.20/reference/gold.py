"""Deterministic gold answer for the HPI materialization repair."""
from __future__ import annotations
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")

import csv
import datetime as dt
import json
import os
from pathlib import Path

import duckdb


SCENARIO = Path(f"{_DATA_ROOT}/us_mortgage")
DB = SCENARIO / "output/duckdb/us_mortgage.duckdb"
RAW_DIR = SCENARIO / "output/datasets/environment/macro/raw/fhfa_hpi"
SERIES = ("NYSTHPI", "USSTHPI", "NYXRSA")


def read_csv_rows() -> list[tuple[dt.date, float, str]]:
    rows: list[tuple[dt.date, float, str]] = []
    for series_id in SERIES:
        with (RAW_DIR / f"{series_id}.csv").open(newline="", encoding="utf-8") as handle:
            for rec in csv.DictReader(handle):
                rows.append(
                    (
                        dt.date.fromisoformat(rec["observation_date"]),
                        float(rec[series_id]),
                        series_id,
                    )
                )
    return sorted(rows, key=lambda row: (row[0], row[2]))


def duckdb_csv_count(con: duckdb.DuckDBPyConnection, series_id: str) -> int:
    path = str(RAW_DIR / f"{series_id}.csv").replace("'", "''")
    return int(con.execute(f"SELECT count(*) FROM read_csv_auto('{path}', header=true)").fetchone()[0])


def main() -> None:
    os.chdir(SCENARIO)
    con = duckdb.connect(str(DB), read_only=True)
    rows = read_csv_rows()
    n = len(rows)
    series_counts: dict[str, int] = {}
    for series_id in SERIES:
        series_counts[series_id] = sum(row[2] == series_id for row in rows)
    keys = [(row[0], row[2]) for row in rows]
    duplicate_keys = len(keys) - len(set(keys))
    distinct_dates = len({row[0] for row in rows})
    min_date, max_date = rows[0][0], rows[-1][0]
    span_days = (max_date - min_date).days
    year_2024 = sum(row[0].year == 2024 for row in rows)

    duck_counts = {series_id: duckdb_csv_count(con, series_id) for series_id in SERIES}
    assert duck_counts == series_counts
    assert n == sum(duck_counts.values())

    manifest_rows = int(con.execute("SELECT count(*) FROM fact_fhfa_hpi_quarterly").fetchone()[0])
    declared_hpi = int(con.execute("SELECT row_count FROM fact_fhfa_hpi_quarterly").fetchone()[0])
    pmms_manifest_rows = int(con.execute("SELECT count(*) FROM fact_pmms_weekly").fetchone()[0])
    pmms_declared = int(con.execute("SELECT row_count FROM fact_pmms_weekly").fetchone()[0])
    fred_manifest_rows = int(con.execute("SELECT count(*) FROM fact_fred_rates_daily").fetchone()[0])
    fred_declared = int(con.execute("SELECT row_count FROM fact_fred_rates_daily").fetchone()[0])



    assert duplicate_keys == 0


    assert manifest_rows == 1
    assert declared_hpi == n



    naive_manifest_count = manifest_rows
    naive_date_key_duplicates = n - distinct_dates
    naive_quarterly_only_count = series_counts["NYSTHPI"] + series_counts["USSTHPI"]
    assert naive_manifest_count != n
    assert naive_date_key_duplicates != duplicate_keys
    assert naive_quarterly_only_count != n

    fingerprints = {
        "hpi_observation_rows": {
            "correct": n,
            "naive": naive_manifest_count,
            "tol": 0,
            "context": "HPI observations",
        },
        "hpi_nysthpi_rows": {
            "correct": series_counts["NYSTHPI"],
            "naive": naive_manifest_count,
            "tol": 0,
            "context": "NYSTHPI rows",
        },
        "hpi_ussthpi_rows": {
            "correct": series_counts["USSTHPI"],
            "naive": naive_manifest_count,
            "tol": 0,
            "context": "USSTHPI rows",
        },
        "hpi_nyxrsa_rows": {
            "correct": series_counts["NYXRSA"],
            "naive": naive_manifest_count,
            "tol": 0,
            "context": "NYXRSA rows",
        },
        "hpi_2024_rows": {
            "correct": year_2024,
            "naive": naive_manifest_count,
            "tol": 0,
            "context": "2024 HPI observations",
        },
        "hpi_distinct_dates": {
            "correct": distinct_dates,
            "naive": n,
            "tol": 0,
            "context": "HPI dates",
        },
        "hpi_duplicate_key_rows": {
            "correct": duplicate_keys,
            "naive": naive_date_key_duplicates,
            "tol": 0,
            "context": "duplicate HPI keys",
        },
        "hpi_date_span_days": {
            "correct": span_days,
            "naive": 0,
            "tol": 0,
            "context": "HPI days",
        },
        "pmms_declared_observations": {
            "correct": pmms_declared,
            "naive": None,
            "tol": 0,
            "context": "PMMS observations",
        },
        "fred_declared_observations": {
            "correct": fred_declared,
            "naive": None,
            "tol": 0,
            "context": "FRED-rate observations",
        },
    }
    for fp in fingerprints.values():
        if fp["naive"] is not None:
            assert abs(float(fp["correct"]) - float(fp["naive"])) > float(fp["tol"])

    answer = {"observation_count": n}
    answer.update({'new_york_observations': series_counts["NYSTHPI"], 'national_observations': series_counts["USSTHPI"], 'repeat_sales_observations': series_counts["NYXRSA"]})
    print(
        json.dumps(
            {
                "task_id": "us_mortgage.20",
                "answer": answer,
                "cross_check": "agree:raw HPI CSV parser and DuckDB CSV counts; PMMS/FRED manifests unchanged",
                "fingerprints": fingerprints,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
    )


if __name__ == "__main__":
    main()
