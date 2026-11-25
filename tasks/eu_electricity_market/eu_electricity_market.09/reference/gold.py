import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
__TASKDIR__ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")

import duckdb


TASK_ID = "eu_electricity_market.09"
SCENARIO_ROOT = f"{_DATA_ROOT}/eu_electricity_market"
TASK_ROOT = __TASKDIR__
DB = "output/duckdb/eu_electricity_market.duckdb"
GOLD_ARTIFACT = os.path.join(TASK_ROOT, "reference", "germany_installed_power_2024.parquet")


def main():
    os.chdir(SCENARIO_ROOT)
    con = duckdb.connect(DB, read_only=True)
    con.execute("PRAGMA threads=1")

    rows = con.execute(
        """
        SELECT
          country_iso2,
          CAST(year AS INTEGER) AS year,
          production_type_code,
          TRY_CAST(installed_capacity_gw AS DOUBLE) AS value
        FROM generation_installed_power
        WHERE country_iso2 = 'DE' AND year = '2024'
        ORDER BY production_type_code
        """
    ).fetchall()
    assert len(rows) == 18
    assert len({(r[0], r[1], r[2]) for r in rows}) == 18
    assert [r[0] for r in rows] == ['DE'] * 18
    assert [r[1] for r in rows] == [2024] * 18

    missing = sum(r[3] is None for r in rows)
    battery_capacity = next(r[3] for r in rows if r[2] == 'Battery storage (capacity)')
    battery_power = next(r[3] for r in rows if r[2] == 'Battery storage (power)')
    excluded_categories = {
        'Battery storage (capacity)',
        'Solar DC',
        'Solar planned (EEG 2023)',
        'Wind offshore planned (WindSeeG)',
        'Wind onshore planned (EEG 2023)',
    }
    power_total = sum(r[3] for r in rows if r[3] is not None and r[2] not in excluded_categories)
    naive_all_numeric = sum(r[3] for r in rows if r[3] is not None)
    all_gw_categories = sum(
        r[3] for r in rows
        if r[3] is not None and r[2] != 'Battery storage (capacity)'
    )
    power_category_count = sum(r[2] not in excluded_categories for r in rows)
    business_units = {('GWh' if r[2] == 'Battery storage (capacity)' else 'GW') for r in rows}
    duplicate_keys = len(rows) - len({(r[0], r[1], r[2]) for r in rows})

    assert round(power_total, 3) == 274.631
    assert round(power_total + battery_capacity, 3) == 293.229
    assert round(all_gw_categories, 3) == 532.341
    assert round(naive_all_numeric, 3) == 550.939
    assert round(battery_capacity, 3) == 18.598
    assert round(battery_power, 3) == 12.642
    assert missing == 1
    assert power_category_count == 13
    assert business_units == {'GW', 'GWh'}
    assert duplicate_keys == 0

    sql_power, sql_naive, sql_storage, sql_battery_power = con.execute(
        """
        SELECT
          SUM(CASE WHEN production_type_code NOT IN (
                     'Battery storage (capacity)', 'Solar DC',
                     'Solar planned (EEG 2023)',
                     'Wind offshore planned (WindSeeG)',
                     'Wind onshore planned (EEG 2023)'
                   ) THEN TRY_CAST(installed_capacity_gw AS DOUBLE) ELSE 0 END),
          SUM(TRY_CAST(installed_capacity_gw AS DOUBLE)),
          SUM(CASE WHEN production_type_code = 'Battery storage (capacity)'
                   THEN TRY_CAST(installed_capacity_gw AS DOUBLE) ELSE 0 END),
          SUM(CASE WHEN production_type_code = 'Battery storage (power)'
                   THEN TRY_CAST(installed_capacity_gw AS DOUBLE) ELSE 0 END)
        FROM generation_installed_power
        WHERE country_iso2 = 'DE' AND year = '2024'
        """
    ).fetchone()
    assert round(sql_power, 3) == round(power_total, 3)
    assert round(sql_naive, 3) == round(naive_all_numeric, 3)
    assert round(sql_storage, 3) == round(battery_capacity, 3)
    assert round(sql_battery_power, 3) == round(battery_power, 3)

    artifact = duckdb.connect()
    artifact.execute(f"CREATE VIEW artifact AS SELECT * FROM read_parquet('{GOLD_ARTIFACT}')")
    schema = [r[0] for r in artifact.execute("DESCRIBE artifact").fetchall()]
    assert schema == [
        'country', 'year', 'category', 'value', 'business_unit',
        'included_in_power_total', 'source_note'
    ]
    assert artifact.execute("SELECT COUNT(*) FROM artifact").fetchone()[0] == len(rows)
    assert artifact.execute("SELECT COUNT(DISTINCT (country, year, category)) FROM artifact").fetchone()[0] == len(rows)
    artifact_sum = artifact.execute(
        "SELECT SUM(value) FROM artifact WHERE included_in_power_total"
    ).fetchone()[0]
    assert round(artifact_sum, 3) == round(power_total, 3)
    assert artifact.execute(
        "SELECT business_unit FROM artifact WHERE category='Battery storage (capacity)'"
    ).fetchone()[0] == 'GWh'
    assert artifact.execute(
        "SELECT included_in_power_total FROM artifact WHERE category='Battery storage (capacity)'"
    ).fetchone()[0] is False
    assert artifact.execute(
        "SELECT included_in_power_total FROM artifact WHERE category='Solar DC'"
    ).fetchone()[0] is False
    assert artifact.execute(
        "SELECT COUNT(*) FROM artifact WHERE category LIKE '% planned%' AND included_in_power_total"
    ).fetchone()[0] == 0

    answer = {
        "artifact_path": "submission/09/germany_installed_power_2024.parquet",
        "total_power": round(power_total, 3),
        "source_category_rows": int(len(rows)),
        "included_power_categories": int(power_category_count),
        "missing_capacity_rows": int(missing),
        "distinct_business_units": int(len(business_units)),
    }
    fingerprints = {
        "artifact_schema_columns": {"correct": len(schema), "naive": 6, "tol": 0, "context": "columns"},
        "battery_capacity_gwh": {"correct": round(battery_capacity, 3), "naive": 0.0, "tol": 0.001, "context": "GWh"},
        "battery_power_gw": {"correct": round(battery_power, 3), "naive": None, "tol": 0.001, "context": "GW"},
        "de_power_category_count": {"correct": power_category_count, "naive": 16, "tol": 0, "context": "power categories"},
        "de_power_total_gw": {"correct": round(power_total, 3), "naive": round(all_gw_categories, 3), "tol": 0.001, "context": "currently installed GW"},
        "distinct_business_units": {"correct": len(business_units), "naive": 1, "tol": 0, "context": "units"},
        "duplicate_category_keys": {"correct": duplicate_keys, "naive": 1, "tol": 0, "context": "duplicate keys"},
        "missing_capacity_rows": {"correct": missing, "naive": 0, "tol": 0, "context": "missing capacity rows"},
        "source_category_rows": {"correct": len(rows), "naive": None, "tol": 0, "context": "rows"},
    }
    for ref, fp in fingerprints.items():
        if fp["naive"] is not None:
            assert abs(fp["correct"] - fp["naive"]) > fp["tol"], ref

    print(json.dumps({
        "task_id": TASK_ID,
        "answer": answer,
        "cross_check": "agree:python_source_rows_vs_sql_unit_partition_and_artifact_sum",
        "fingerprints": fingerprints,
    }, sort_keys=True, separators=(",", ":")))
    artifact.close()
    con.close()


if __name__ == "__main__":
    main()
