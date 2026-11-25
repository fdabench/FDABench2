"""Broken starter ingestion utility for the IPEDS repair task.

The 2023 parquet partition has a UTF-8 BOM accidentally embedded in the
UNITID header.  This starter only accepts the canonical spelling, so the
2023 directory appears to contain no joinable institutions.
"""
from pathlib import Path
import duckdb

RAW_ROOT = Path("/data/DataScenarios/ipeds/output/datasets/raw")


def _columns(path: Path):
    con = duckdb.connect()
    try:
        return [r[0] for r in con.execute(
            f"describe select * from read_parquet('{path.as_posix()}')"
        ).fetchall()]
    finally:
        con.close()


def _directory_count(year: int) -> int:
    path = RAW_ROOT / "HD" / f"year={year}" / "part-0.parquet"
    cols = _columns(path)
    # BUG: the malformed 2023 header is ignored rather than normalized.
    if "UNITID" not in cols:
        return 0
    con = duckdb.connect()
    try:
        return int(con.execute(
            f"select count(distinct UNITID) from read_parquet('{path.as_posix()}')"
        ).fetchone()[0])
    finally:
        con.close()


def run_case(operation: str, year=None):
    years = [2019, 2020, 2021, 2022, 2023, 2024]
    if operation == "module_smoke":
        return 1
    if operation == "directory_count":
        return _directory_count(int(year))
    if operation == "all_directory_counts":
        return {str(y): _directory_count(y) for y in years}
    if operation == "header_status":
        cols = _columns(RAW_ROOT / "HD" / f"year={int(year)}" / "part-0.parquet")
        return {"raw_header": next((c for c in cols if "UNITID" in c), None),
                "normalized_header": "UNITID" if "UNITID" in cols else None}
    if operation == "schema_columns":
        cols = _columns(RAW_ROOT / "HD" / f"year={int(year)}" / "part-0.parquet")
        return {"column_count": len(cols), "has_unitid": "UNITID" in cols,
                "has_bom_unitid": "ï»¿UNITID" in cols}
    raise ValueError(f"unknown operation: {operation}")


def metric(con, operation: str, year=None):
    """Adapter for the deterministic python-metric suite runner.

    The runner supplies a connection as its first argument; this module owns
    its read-only source connection, so the supplied handle is intentionally
    unused.  Keeping the adapter separate preserves ``run_case`` for local
    command-line use while exposing the callable expected by the suite.
    """
    del con
    return run_case(operation, year)


if __name__ == "__main__":
    import argparse, json
    ap = argparse.ArgumentParser()
    ap.add_argument("--operation", required=True)
    ap.add_argument("--year", type=int)
    args = ap.parse_args()
    print(json.dumps(run_case(args.operation, args.year), sort_keys=True))
