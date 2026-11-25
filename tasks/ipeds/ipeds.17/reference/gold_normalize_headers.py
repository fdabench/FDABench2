"""Corrected ingestion utility supplied privately to the grader."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
from pathlib import Path
import duckdb

RAW_ROOT = Path(f"{_DATA_ROOT}/ipeds/output/datasets/raw")


def _columns(path: Path):
    con = duckdb.connect()
    try:
        return [r[0] for r in con.execute(
            f"describe select * from read_parquet('{path.as_posix()}')"
        ).fetchall()]
    finally:
        con.close()


def _unitid_column(path: Path) -> str:
    cols = _columns(path)
    if "UNITID" in cols:
        return "UNITID"
    candidates = [c for c in cols if c.lstrip("ï»¿").upper() == "UNITID"]
    if len(candidates) != 1:
        raise ValueError(f"UNITID header not found uniquely: {candidates}")
    return candidates[0]


def _directory_count(year: int) -> int:
    path = RAW_ROOT / "HD" / f"year={year}" / "part-0.parquet"
    key = _unitid_column(path)
    con = duckdb.connect()
    try:
        n = int(con.execute(
            f"select count(distinct \"{key}\") from read_parquet('{path.as_posix()}')"
        ).fetchone()[0])
    finally:
        con.close()
    return n


def run_case(operation: str, year=None):
    years = [2019, 2020, 2021, 2022, 2023, 2024]
    if operation == "module_smoke":
        return 1
    if operation == "directory_count":
        return _directory_count(int(year))
    if operation == "all_directory_counts":
        return {str(y): _directory_count(y) for y in years}
    if operation == "header_status":
        path = RAW_ROOT / "HD" / f"year={int(year)}" / "part-0.parquet"
        cols = _columns(path)
        raw = next((c for c in cols if c.lstrip("ï»¿").upper() == "UNITID"), None)
        return {"raw_header": raw, "normalized_header": "UNITID"}
    if operation == "schema_columns":
        path = RAW_ROOT / "HD" / f"year={int(year)}" / "part-0.parquet"
        cols = _columns(path)
        normalized = ["UNITID" if c.lstrip("ï»¿").upper() == "UNITID" else c for c in cols]
        return {"column_count": len(normalized), "has_unitid": "UNITID" in normalized,
                "has_bom_unitid": "ï»¿UNITID" in normalized}
    raise ValueError(f"unknown operation: {operation}")


def metric(con, operation: str, year=None):
    """Adapter used by the deterministic python-metric suite runner."""
    del con
    return run_case(operation, year)


if __name__ == "__main__":
    import argparse, json
    ap = argparse.ArgumentParser()
    ap.add_argument("--operation", required=True)
    ap.add_argument("--year", type=int)
    args = ap.parse_args()
    print(json.dumps(run_case(args.operation, args.year), sort_keys=True))
