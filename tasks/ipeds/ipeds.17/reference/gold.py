import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
from pathlib import Path

import duckdb

os.chdir(f"{_DATA_ROOT}/ipeds")
RAW = Path("output/datasets/raw")
YEARS = [2019, 2020, 2021, 2022, 2023, 2024]


def columns(path: Path):
    con = duckdb.connect("output/duckdb/ipeds.duckdb", read_only=True)
    try:
        return [r[0] for r in con.execute(f"describe select * from read_parquet('{path.as_posix()}')").fetchall()]
    finally:
        con.close()


def unitid_column(path: Path):
    cols = columns(path)
    if "UNITID" in cols:
        return "UNITID"
    candidates = [c for c in cols if c.lstrip("ï»¿").upper() == "UNITID"]
    assert len(candidates) == 1, candidates
    return candidates[0]


def count_rows(component, year):
    path = RAW / component / f"year={year}" / "part-0.parquet"
    con = duckdb.connect("output/duckdb/ipeds.duckdb", read_only=True)
    try:
        return int(con.execute(f"select count(*) from read_parquet('{path.as_posix()}')").fetchone()[0])
    finally:
        con.close()


def count_distinct_unitid(component, year):
    path = RAW / component / f"year={year}" / "part-0.parquet"
    key = unitid_column(path)
    con = duckdb.connect("output/duckdb/ipeds.duckdb", read_only=True)
    try:
        return int(con.execute(f"select count(distinct \"{key}\") from read_parquet('{path.as_posix()}')").fetchone()[0])
    finally:
        con.close()


def main():
    hd_rows = {str(y): count_rows("HD", y) for y in YEARS}
    hd_ids = {str(y): count_distinct_unitid("HD", y) for y in YEARS}
    assert hd_rows == {"2019": 6559, "2020": 6440, "2021": 6289, "2022": 6256, "2023": 6163, "2024": 6072}
    assert hd_ids == hd_rows
    raw_2023_cols = columns(RAW / "HD" / "year=2023" / "part-0.parquet")
    naive_2023 = 0 if "UNITID" not in raw_2023_cols else count_distinct_unitid("HD", 2023)
    corrected_2023 = hd_ids["2023"]
    assert naive_2023 == 0 and corrected_2023 == 6163 and corrected_2023 != naive_2023
    other_years_status = all(hd_rows[str(y)] == hd_ids[str(y)] for y in YEARS if y != 2023)
    assert other_years_status is True
    other_years_row_total = sum(hd_rows[str(y)] for y in YEARS if y != 2023)
    assert other_years_row_total == 31616
    answer = {"patched": True, "directory_rows_2023": hd_rows["2023"],
              "distinct_unitid_2023": hd_ids["2023"],
              "duplicate_unitids_2023": hd_rows["2023"] - hd_ids["2023"],
              "other_years_row_total": other_years_row_total,
              "other_years_status": other_years_status}
    fingerprints = {
        "directory_rows_2023": {"correct": corrected_2023, "naive": naive_2023, "tol": 0, "context": "institutions"},
        "distinct_unitid_2023": {"correct": corrected_2023, "naive": naive_2023, "tol": 0, "context": "UNITID institutions"},
        "directory_rows_2019": {"correct": hd_rows["2019"], "naive": None, "tol": 0, "context": "directory rows"},
        "all_directory_rows": {"correct": sum(hd_rows.values()), "naive": None, "tol": 0, "context": "directory rows"},
        "duplicate_unitids_2023": {"correct": corrected_2023 - hd_ids["2023"], "naive": None, "tol": 0, "context": "duplicate UNITID rows"}
    }
    path = RAW / "HD" / "year=2023" / "part-0.parquet"
    key = unitid_column(path)
    con = duckdb.connect("output/duckdb/ipeds.duckdb", read_only=True)
    try:
        ids = {r[0] for r in con.execute(f"select \"{key}\" from read_parquet('{path.as_posix()}') order by \"{key}\"").fetchall()}
    finally:
        con.close()
    assert len(ids) == corrected_2023 == 6163
    print(json.dumps({"task_id": "ipeds.17", "answer": answer, "cross_check": "agree:quoted-BOM UNITID distinct set and normalized directory count", "fingerprints": fingerprints}, sort_keys=True))


if __name__ == "__main__":
    main()
