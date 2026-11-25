import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb


TASK_ID = "eu_electricity_market.08"
SCENARIO_ROOT = f"{_DATA_ROOT}/eu_electricity_market"


def main():
    os.chdir(SCENARIO_ROOT)
    con = duckdb.connect("output/duckdb/eu_electricity_market.duckdb", read_only=True)

    dedup_sql = """
        SELECT ts_utc, production_type_code, AVG(generation_mw) AS generation_mw
        FROM energycharts_de
        WHERE year = 2024
        GROUP BY ts_utc, production_type_code
    """
    counts = con.execute(
        "SELECT COUNT(*) AS physical_rows, COUNT(DISTINCT (ts_utc, production_type_code)) AS logical_rows "
        "FROM energycharts_de WHERE year = 2024"
    ).fetchone()
    physical_rows, logical_rows = map(int, counts)
    assert physical_rows == 746645
    assert logical_rows == 149329
    assert physical_rows == logical_rows * 5
    duplicate_excess_rows = physical_rows - logical_rows
    assert duplicate_excess_rows == 597316

    total, storage = con.execute(
        f"""
        SELECT
          SUM(generation_mw),
          SUM(CASE WHEN production_type_code = 'Hydro pumped storage consumption'
                   THEN generation_mw ELSE 0 END)
        FROM ({dedup_sql})
        """
    ).fetchone()
    net_generation = round(float(total), 3)
    storage_consumption = round(float(storage), 3)
    assert net_generation == 438074899.125
    assert storage_consumption == -13051405.4

    check_total, check_storage = con.execute(
        """
        SELECT SUM(generation_mw),
               SUM(CASE WHEN production_type_code = 'Hydro pumped storage consumption'
                        THEN generation_mw ELSE 0 END)
        FROM (
          SELECT DISTINCT ts_utc, production_type_code, generation_mw
          FROM energycharts_de
          WHERE year = 2024
        )
        """
    ).fetchone()
    assert round(float(check_total), 3) == net_generation
    assert round(float(check_storage), 3) == storage_consumption

    raw_total, raw_storage = con.execute(
        """
        SELECT SUM(generation_mw),
               SUM(CASE WHEN production_type_code = 'Hydro pumped storage consumption'
                        THEN generation_mw ELSE 0 END)
        FROM energycharts_de WHERE year = 2024
        """
    ).fetchone()
    naive_raw_total = round(float(raw_total), 3)
    naive_abs_storage = round(abs(float(storage_consumption)), 3)
    assert naive_raw_total == 2190374495.625
    assert naive_raw_total != net_generation
    assert naive_abs_storage != storage_consumption

    without_storage = con.execute(
        f"""
        SELECT SUM(generation_mw) FROM ({dedup_sql})
        WHERE production_type_code <> 'Hydro pumped storage consumption'
        """
    ).fetchone()[0]
    without_storage = round(float(without_storage), 3)
    assert without_storage == 451126304.525
    assert without_storage != net_generation

    year_totals = con.execute(
        """
        WITH d AS (
          SELECT year, ts_utc, production_type_code, AVG(generation_mw) AS generation_mw
          FROM energycharts_de
          WHERE year IN (2023, 2024, 2025)
          GROUP BY year, ts_utc, production_type_code
        )
        SELECT year, ROUND(SUM(generation_mw), 3)
        FROM d GROUP BY year ORDER BY year
        """
    ).fetchall()
    assert year_totals == [
        (2023, 321150887.325),
        (2024, 438074899.125),
        (2025, 433804891.975),
    ]

    answer = {
        "net_generation": net_generation,
        "storage_consumption": storage_consumption,
        "logical_observations": int(logical_rows),
        "source_record_surplus": int(duplicate_excess_rows),
        "net_generation_without_storage": without_storage,
    }
    fingerprints = {
        "de_2024_physical_rows": {"correct": physical_rows, "naive": logical_rows, "tol": 0, "context": "physical rows"},
        "de_2024_logical_rows": {"correct": logical_rows, "naive": physical_rows, "tol": 0, "context": "logical rows"},
        "de_2024_duplicate_excess_rows": {"correct": duplicate_excess_rows, "naive": 0, "tol": 0, "context": "duplicate rows"},
        "de_2024_net_generation_mwh": {"correct": net_generation, "naive": naive_raw_total, "tol": 0.001, "context": "net generation MWh"},
        "de_2024_storage_consumption_mwh": {"correct": storage_consumption, "naive": naive_abs_storage, "tol": 0.001, "context": "storage consumption MWh"},
        "de_2024_without_storage_mwh": {"correct": without_storage, "naive": net_generation, "tol": 0.001, "context": "generation MWh"},
        "de_2023_net_generation_mwh": {"correct": year_totals[0][1], "naive": 330607570.35, "tol": 0.001, "context": "2023 net generation MWh"},
        "de_2025_net_generation_mwh": {"correct": year_totals[2][1], "naive": 446541330.25, "tol": 0.001, "context": "2025 net generation MWh"},
    }
    assert abs(fingerprints["de_2024_net_generation_mwh"]["correct"] - fingerprints["de_2024_net_generation_mwh"]["naive"]) > fingerprints["de_2024_net_generation_mwh"]["tol"]
    assert abs(fingerprints["de_2024_storage_consumption_mwh"]["correct"] - fingerprints["de_2024_storage_consumption_mwh"]["naive"]) > fingerprints["de_2024_storage_consumption_mwh"]["tol"]
    assert abs(fingerprints["de_2024_without_storage_mwh"]["correct"] - fingerprints["de_2024_without_storage_mwh"]["naive"]) > fingerprints["de_2024_without_storage_mwh"]["tol"]
    assert abs(fingerprints["de_2023_net_generation_mwh"]["correct"] - fingerprints["de_2023_net_generation_mwh"]["naive"]) > fingerprints["de_2023_net_generation_mwh"]["tol"]
    assert abs(fingerprints["de_2025_net_generation_mwh"]["correct"] - fingerprints["de_2025_net_generation_mwh"]["naive"]) > fingerprints["de_2025_net_generation_mwh"]["tol"]

    print(json.dumps({
        "task_id": TASK_ID,
        "answer": answer,
        "cross_check": "agree:avg_grouped_vs_distinct_copy_collapse",
        "fingerprints": fingerprints,
    }, sort_keys=True, separators=(",", ":")))
    con.close()


if __name__ == "__main__":
    main()
