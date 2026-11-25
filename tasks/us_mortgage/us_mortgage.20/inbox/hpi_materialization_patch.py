"""Broken HPI materialization helper supplied for repair."""
from pathlib import Path


SCENARIO = Path("/data/DataScenarios/us_mortgage")


def metric(con, metric, series=None, year=None):
    """Return a regression metric for the pipeline harness.

    This version reads the mounted relation directly.  The relation currently
    contains only its metadata manifest, so HPI metrics are intentionally
    incomplete until the loader is repaired.
    """
    if metric == "hpi_rows":
        return con.execute("SELECT count(*) FROM fact_fhfa_hpi_quarterly").fetchone()[0]
    if metric == "hpi_series_rows":
        # The manifest has no series column; this is the broken behavior.
        return 0
    if metric == "hpi_year_rows":
        return 0
    if metric == "hpi_key_duplicates":
        return 0
    if metric == "hpi_distinct_dates":
        return 0
    if metric == "hpi_date_span_days":
        return 0
    if metric == "pmms_manifest_rows":
        return con.execute("SELECT count(*) FROM fact_pmms_weekly").fetchone()[0]
    if metric == "pmms_declared_rows":
        return con.execute("SELECT row_count FROM fact_pmms_weekly").fetchone()[0]
    if metric == "fred_manifest_rows":
        return con.execute("SELECT count(*) FROM fact_fred_rates_daily").fetchone()[0]
    if metric == "fred_declared_rows":
        return con.execute("SELECT row_count FROM fact_fred_rates_daily").fetchone()[0]
    raise ValueError(f"unknown metric: {metric}")
