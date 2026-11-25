"""Starter state QCEW enrichment module (intentionally broken)."""
from pathlib import Path
import duckdb

DATA_ROOT = Path("/data/DataScenarios/ny_labor_market")
DB = DATA_ROOT / "output/duckdb/ny_labor_market.duckdb"


def _con():
    return duckdb.connect(str(DB), read_only=True)


def _broken_relation(c):
    # Legacy display enrichment used by the shipped extract.
    return """
      (SELECT f.AREA, f.YEAR, f.QUARTER,
              d.naics_title AS NAICS,
              d.naics_title AS industry_label,
              f.Owner, f.TOTWAGE, f.MNTH1EMP, f.MNTH2EMP, f.MNTH3EMP
       FROM fact_nys_qcew_quarterly f
       JOIN dim_naics d ON f.NAICS_TITLE = d.naics_title)
    """


def run_case(operation: str, year=None, areatype=None, naics=None, **kwargs):
    """Return one deterministic metric for the hidden repair suite."""
    del kwargs
    c = _con()
    rel = _broken_relation(c)
    if operation == "module_smoke":
        return 1
    if operation in {"row_count", "joined_rows"}:
        return int(c.execute(f"SELECT COUNT(*) FROM {rel}").fetchone()[0])
    if operation == "build_all":
        n = int(c.execute(f"SELECT COUNT(*) FROM {rel}").fetchone()[0])
        return {"row_count": n, "regression_status": "fail" if n == 0 else "pass"}
    if operation == "year_rows":
        rows = c.execute("SELECT YEAR, COUNT(*) FROM fact_nys_qcew_quarterly GROUP BY YEAR").fetchall()
        return int(dict(rows).get(int(year), 0)) if int(year) in dict(rows) else 0
    if operation == "area_type_rows":
        rows = c.execute("SELECT AREATYPE, COUNT(*) FROM fact_nys_qcew_quarterly GROUP BY AREATYPE").fetchall()
        return int(dict(rows).get(str(areatype), 0))
    if operation == "label_for_code":
        row = c.execute(f"SELECT industry_label FROM {rel} WHERE NAICS = ? LIMIT 1", [str(naics)]).fetchone()
        return row[0] if row else None
    if operation == "key_preservation":
        return False
    if operation == "regression_check":
        return False
    if operation == "source_rows":
        return int(c.execute("SELECT COUNT(*) FROM fact_nys_qcew_quarterly").fetchone()[0])
    raise ValueError(f"unknown operation: {operation}")


if __name__ == "__main__":
    import argparse, json
    ap = argparse.ArgumentParser()
    ap.add_argument("--operation", required=True)
    ap.add_argument("--year", type=int)
    ap.add_argument("--areatype")
    ap.add_argument("--naics")
    args = ap.parse_args()
    print(json.dumps(run_case(args.operation, args.year, args.areatype, args.naics), sort_keys=True))
