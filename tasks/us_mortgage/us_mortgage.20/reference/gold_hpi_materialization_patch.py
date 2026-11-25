"""Correct HPI materialization implementation used by the hidden suite."""
from __future__ import annotations
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")

import csv
import datetime as dt
from pathlib import Path


SCENARIO = Path(f"{_DATA_ROOT}/us_mortgage")
RAW_DIR = SCENARIO / "output/datasets/environment/macro/raw/fhfa_hpi"
SERIES = ("NYSTHPI", "USSTHPI", "NYXRSA")


def load_observations(raw_dir: Path = RAW_DIR) -> list[dict]:
    """Expand each source series into keyed observation rows."""
    rows: list[dict] = []
    for series_id in SERIES:
        path = raw_dir / f"{series_id}.csv"
        with path.open(newline="", encoding="utf-8") as handle:
            for rec in csv.DictReader(handle):
                date = dt.date.fromisoformat(rec["observation_date"])
                rows.append(
                    {
                        "observation_date": date,
                        "index_value": float(rec[series_id]),
                        "series_id": series_id,
                        "geo_scope": "NY" if series_id != "USSTHPI" else "US",
                        "report_year": date.year,
                        "report_quarter": (date.month - 1) // 3 + 1,
                    }
                )
    rows.sort(key=lambda r: (r["observation_date"], r["series_id"]))
    return rows


def materialize(output_csv: str | Path, raw_dir: Path = RAW_DIR) -> int:
    """Write the repaired relation and return its row count."""
    rows = load_observations(raw_dir)
    target = Path(output_csv)
    target.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "observation_date",
        "index_value",
        "series_id",
        "geo_scope",
        "report_year",
        "report_quarter",
    ]
    with target.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            out = dict(row)
            out["observation_date"] = out["observation_date"].isoformat()
            writer.writerow(out)
    return len(rows)


def metric(con, metric, series=None, year=None):
    rows = load_observations()
    if metric == "hpi_rows":
        return len(rows)
    if metric == "hpi_series_rows":
        if series not in SERIES:
            raise ValueError(f"unknown HPI series: {series}")
        return sum(row["series_id"] == series for row in rows)
    if metric == "hpi_year_rows":
        if year is None:
            raise ValueError("year is required")
        return sum(row["report_year"] == int(year) for row in rows)
    if metric == "hpi_key_duplicates":
        keys = [(row["observation_date"], row["series_id"]) for row in rows]
        return len(keys) - len(set(keys))
    if metric == "hpi_distinct_dates":
        return len({row["observation_date"] for row in rows})
    if metric == "hpi_date_span_days":
        dates = [row["observation_date"] for row in rows]
        return (max(dates) - min(dates)).days
    if metric == "pmms_manifest_rows":
        return con.execute("SELECT count(*) FROM fact_pmms_weekly").fetchone()[0]
    if metric == "pmms_declared_rows":
        return con.execute("SELECT row_count FROM fact_pmms_weekly").fetchone()[0]
    if metric == "fred_manifest_rows":
        return con.execute("SELECT count(*) FROM fact_fred_rates_daily").fetchone()[0]
    if metric == "fred_declared_rows":
        return con.execute("SELECT row_count FROM fact_fred_rates_daily").fetchone()[0]
    raise ValueError(f"unknown metric: {metric}")
