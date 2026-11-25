import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import re

import duckdb


SCENARIO = f"{_DATA_ROOT}/us_respiratory_surveillance"
TABLES = [
    "fact_hospitalization_weekly",
    "fact_ili_weekly",
    "fact_pi_mortality_weekly_natl",
    "fact_pi_mortality_weekly_state",
    "fact_vaccination_coverage_weekly",
    "fact_vaccination_coverage_weekly_2",
    "fact_vaccination_coverage_weekly_3",
    "fact_virology_weekly",
]


def parse_documented_grains():
    grains = {}
    current = None
    with open("modeling.yaml", encoding="utf-8") as fh:
        for line in fh:
            m = re.match(r"\s*- name:\s*(\S+)", line)
            if m:
                current = m.group(1)
                continue
            m = re.match(r"\s+grain:\s*(.+?)\s*$", line)
            if m and current:
                grains[current] = m.group(1).strip().strip('"').strip("'")
    grains["fact_vaccination_coverage_weekly_2"] = grains["fact_vaccination_coverage_weekly"]
    grains["fact_vaccination_coverage_weekly_3"] = grains["fact_vaccination_coverage_weekly"]
    return grains


def mmwr_bounds(con, table):
    row = con.execute(
        f"""
        SELECT
          MIN(CAST(mmwr_year AS INTEGER) * 100 + CAST(mmwr_week AS INTEGER)),
          MAX(CAST(mmwr_year AS INTEGER) * 100 + CAST(mmwr_week AS INTEGER))
        FROM {table}
        """
    ).fetchone()
    return f"{row[0] // 100:04d}-W{row[0] % 100:02d}", f"{row[1] // 100:04d}-W{row[1] % 100:02d}"


def main():
    os.chdir(SCENARIO)
    con = duckdb.connect("output/duckdb/us_respiratory_surveillance.duckdb", read_only=True)
    available = {r[0] for r in con.execute("SHOW TABLES").fetchall()}
    assert set(TABLES) <= available
    grains = parse_documented_grains()
    products = []
    for table in sorted(TABLES):
        start, end = mmwr_bounds(con, table)
        products.append({"product": table, "period_start": start, "period_end": end, "grain": grains[table]})

    assert len(products) == 8
    expected_periods = {
        "fact_hospitalization_weekly": ("2023-W01", "2026-W15"),
        "fact_ili_weekly": ("2023-W01", "2026-W15"),
        "fact_pi_mortality_weekly_natl": ("2023-W01", "2026-W14"),
        "fact_pi_mortality_weekly_state": ("2023-W01", "2023-W43"),
        "fact_vaccination_coverage_weekly": ("2023-W39", "2026-W07"),
        "fact_vaccination_coverage_weekly_2": ("2023-W39", "2026-W07"),
        "fact_vaccination_coverage_weekly_3": ("2023-W39", "2026-W07"),
        "fact_virology_weekly": ("2023-W01", "2026-W15"),
    }
    for p in products:
        assert (p["period_start"], p["period_end"]) == expected_periods[p["product"]]

    ili_rows = con.execute("SELECT COUNT(*) FROM fact_ili_weekly").fetchone()[0]
    ili_entity_keys = con.execute(
        """
        SELECT COUNT(DISTINCT (state_code, mmwr_year, mmwr_week, age_group_code))
        FROM fact_ili_weekly
        """
    ).fetchone()[0]
    issue_values = con.execute("SELECT COUNT(DISTINCT issue) FROM fact_ili_weekly").fetchone()[0]
    duplicate_excess = ili_rows - ili_entity_keys
    naive_snapshot_rows = ili_entity_keys
    naive_duplicate_excess = ili_rows - ili_rows
    naive_snapshot_key = "mmwr_week"
    assert ili_rows == 1142828
    assert ili_entity_keys == 19892
    assert issue_values == 166
    assert duplicate_excess == 1122936
    assert naive_snapshot_rows != ili_rows
    assert naive_duplicate_excess != duplicate_excess
    assert naive_snapshot_key != "issue"

    mirror_rows, mirror_start, mirror_end = con.execute(
        """
        SELECT COUNT(*),
          MIN(CAST(mmwr_year AS INTEGER) * 100 + CAST(mmwr_week AS INTEGER)),
          MAX(CAST(mmwr_year AS INTEGER) * 100 + CAST(mmwr_week AS INTEGER))
        FROM fact_ili_weekly_parquet
        """
    ).fetchone()
    assert mirror_rows == ili_rows
    assert (mirror_start, mirror_end) == (202301, 202615)

    answer = {"products": products, "snapshot_key": "issue"}
    fingerprints = {
        "weekly_product_count": {"correct": len(products), "naive": None, "tol": 0, "context": "products"},
        "ili_snapshot_rows": {"correct": ili_rows, "naive": naive_snapshot_rows, "tol": 0, "context": "rows"},
        "ili_entity_keys": {"correct": ili_entity_keys, "naive": ili_rows, "tol": 0, "context": "keys"},
        "ili_issue_values": {"correct": issue_values, "naive": None, "tol": 0, "context": "issues"},
        "ili_duplicate_excess": {"correct": duplicate_excess, "naive": naive_duplicate_excess, "tol": 0, "context": "rows"},
    }
    print(json.dumps({"task_id": "us_respiratory_surveillance.01", "answer": answer,
                      "cross_check": "agree:ili_duckdb_vs_parquet_mirror",
                      "fingerprints": fingerprints}, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
