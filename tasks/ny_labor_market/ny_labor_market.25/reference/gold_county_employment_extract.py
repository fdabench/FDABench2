"""Correct reference implementation for the public repair module."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
from pathlib import Path
import duckdb

DATA_ROOT = Path(f"{_DATA_ROOT}/ny_labor_market")
DB = DATA_ROOT / "output/duckdb/ny_labor_market.duckdb"


def _con():
    return duckdb.connect(str(DB), read_only=True)


def _relation(c):
    return """(
      SELECT f.AREATYPE, f.AREA, f.YEAR, f.QUARTER, f.NAICS,
             d.naics_title AS industry_label, f.Owner,
             f.TOTWAGE, f.MNTH1EMP, f.MNTH2EMP, f.MNTH3EMP
      FROM fact_nys_qcew_quarterly f
      JOIN dim_naics d ON f.NAICS = d.naics_code
    )"""


def _year_counts(c):
    return {int(y): int(n) for y, n in c.execute(
        "SELECT YEAR, COUNT(*) FROM fact_nys_qcew_quarterly GROUP BY YEAR"
    ).fetchall()}


def _area_counts(c):
    return {str(a): int(n) for a, n in c.execute(
        "SELECT AREATYPE, COUNT(*) FROM fact_nys_qcew_quarterly GROUP BY AREATYPE"
    ).fetchall()}


def run_case(operation: str, year=None, areatype=None, naics=None, **kwargs):
    del kwargs
    c = _con()
    rel = _relation(c)
    if operation == "module_smoke":
        return 1
    if operation in {"row_count", "joined_rows"}:
        return int(c.execute(f"SELECT COUNT(*) FROM {rel}").fetchone()[0])
    if operation == "build_all":
        n = int(c.execute(f"SELECT COUNT(*) FROM {rel}").fetchone()[0])
        return {"row_count": n, "regression_status": "pass" if _regression(c, rel, n) else "fail"}
    if operation == "year_rows":
        return _year_counts(c).get(int(year), 0)
    if operation == "area_type_rows":
        return _area_counts(c).get(str(areatype), 0)
    if operation == "label_for_code":
        row = c.execute("SELECT naics_title FROM dim_naics WHERE naics_code = ?", [str(naics)]).fetchone()
        return row[0] if row else None
    if operation == "key_preservation":
        n = int(c.execute("SELECT COUNT(*) FROM fact_nys_qcew_quarterly").fetchone()[0])
        full = int(c.execute("""SELECT COUNT(DISTINCT AREATYPE || '|' || AREA || '|' ||
              CAST(YEAR AS VARCHAR) || '|' || QUARTER || '|' || NAICS || '|' || Owner)
              FROM fact_nys_qcew_quarterly""").fetchone()[0])
        return full == n
    if operation == "regression_check":
        n = int(c.execute(f"SELECT COUNT(*) FROM {rel}").fetchone()[0])
        return _regression(c, rel, n)
    if operation == "source_rows":
        return int(c.execute("SELECT COUNT(*) FROM fact_nys_qcew_quarterly").fetchone()[0])
    raise ValueError(f"unknown operation: {operation}")


def _regression(c, rel, n):
    source = int(c.execute("SELECT COUNT(*) FROM fact_nys_qcew_quarterly").fetchone()[0])
    missing_labels = int(c.execute(f"SELECT COUNT(*) FROM {rel} WHERE industry_label IS NULL").fetchone()[0])
    full = int(c.execute("""SELECT COUNT(DISTINCT AREATYPE || '|' || AREA || '|' ||
          CAST(YEAR AS VARCHAR) || '|' || QUARTER || '|' || NAICS || '|' || Owner)
          FROM fact_nys_qcew_quarterly""").fetchone()[0])
    source_wages = c.execute("SELECT SUM(CAST(TOTWAGE AS DOUBLE)) FROM fact_nys_qcew_quarterly").fetchone()[0]
    enriched_wages = c.execute(f"SELECT SUM(CAST(TOTWAGE AS DOUBLE)) FROM {rel}").fetchone()[0]
    return n == source == full and missing_labels == 0 and abs(float(source_wages) - float(enriched_wages)) < 0.5


if __name__ == "__main__":
    import argparse, json
    ap = argparse.ArgumentParser()
    ap.add_argument("--operation", required=True)
    ap.add_argument("--year", type=int)
    ap.add_argument("--areatype")
    ap.add_argument("--naics")
    args = ap.parse_args()
    print(json.dumps(run_case(args.operation, args.year, args.areatype, args.naics), sort_keys=True))
