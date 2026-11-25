"""Runtime reference routines for rebalanced electricity-market instances."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")

import importlib.util
import math
from pathlib import Path

import duckdb


def eu_r2_02_i3():
    source = Path(__file__).resolve().parents[1] / "eu_electricity_market.b03/reference/gold.py"
    spec = importlib.util.spec_from_file_location("eu_r2_02_baseline", source)
    baseline = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(baseline)
    older, newer = baseline.read_vintage(2023), baseline.read_vintage(2025)
    old_names = [p["name"] for p in older["production_types"]]
    new_names = [p["name"] for p in newer["production_types"]]
    assert len(set(old_names)) == len(old_names)
    assert len(set(new_names)) == len(new_names)
    additions = sorted(set(new_names) - set(old_names))
    stamps = newer["unix_seconds"]
    steps = {b - a for a, b in zip(stamps, stamps[1:])}
    assert len(steps) == 1
    hours = steps.pop() / 3600
    series = {p["name"]: p["data"] for p in newer["production_types"]}
    names = ("Battery", "Battery Consumption")
    assert all(len(series[name]) == len(stamps) for name in names)
    values = {name: [v for v in series[name] if v is not None] for name in names}
    energies = {name: math.fsum(values[name]) * hours for name in names}

    raw_path = str(Path(baseline.RAW) / "FR__y2025.json").replace("'", "''")
    with duckdb.connect(str(Path(baseline.SCENARIO_ROOT) / "output/duckdb/eu_electricity_market.duckdb"), read_only=True) as con:
        db_names = [row[0] for row in con.execute(
            f"SELECT p.name FROM read_json_auto('{raw_path}') t, UNNEST(t.production_types) AS u(p) ORDER BY p.name"
        ).fetchall()]
        assert db_names == sorted(new_names)
        db_sums = dict(con.execute(
            f"SELECT p.name, sum(v) FROM read_json_auto('{raw_path}') t, UNNEST(t.production_types) AS u(p), UNNEST(p.data) AS x(v) WHERE p.name IN ('Battery','Battery Consumption') GROUP BY p.name"
        ).fetchall())
    assert all(math.isclose(db_sums[name] * hours, energies[name], abs_tol=1e-5) for name in names)
    assert additions and min(values["Battery Consumption"]) < 0 < max(values["Battery"])
    discharge = round(energies["Battery"], 3)
    charging = round(energies["Battery Consumption"], 3)
    net = round(sum(energies.values()), 3)
    count = sum(len(values[name]) for name in names)
    fingerprints = {
        "new_storage_type_count": {"correct": len(additions), "naive": 0, "tol": 0, "context": "New categories in the 2025 France download relative to 2023"},
        "battery_charge_mwh": {"correct": charging, "naive": 0.0, "tol": 0.001, "context": "Charging energy omitted from storage accounting"},
        "net_storage_mwh": {"correct": net, "naive": discharge, "tol": 0.001, "context": "Discharge-only storage reconciliation in MWh"},
        "unsigned_charging_mwh": {"correct": charging, "naive": abs(charging), "tol": 0.001, "context": "Charging energy with its source sign discarded"},
        "storage_nonnull_rows": {"correct": count, "naive": len(stamps) * len(names), "tol": 0, "context": "Counting missing storage readings as observations"},
    }
    assert all(abs(fp["correct"] - fp["naive"]) > fp["tol"] for fp in fingerprints.values())
    return {
        "task_id": "eu_electricity_market.g11x_eu-r2-02_i3",
        "answer": {
            "new_types": additions,
            "net_rule": "combine the signed readings",
            "battery_discharge_mwh": discharge,
            "battery_charge_mwh": charging,
            "storage_nonnull_rows": count,
        },
        "cross_check": "agree:JSON arrays and DuckDB read_json_auto sums",
        "fingerprints": fingerprints,
        "data_checks": {
            "older_category_count": len(old_names),
            "newer_category_count": len(new_names),
            "interval_seconds": hours * 3600,
            "points_per_series": len(stamps),
            "nonnull_per_series": {name: len(values[name]) for name in names},
            "missing_per_series": {name: len(stamps) - len(values[name]) for name in names},
            "negative_charging_readings": sum(v < 0 for v in values["Battery Consumption"]),
            "positive_discharge_readings": sum(v > 0 for v in values["Battery"]),
            "net_storage_mwh": net,
        },
    }


def eu_r2_03_i2(artifact_output=None):
    """Build the Q2 2025 DE-LU country allocation and its audit answer."""
    scenario_root = f"{_DATA_ROOT}/eu_electricity_market"
    db_path = Path(scenario_root) / "output/duckdb/eu_electricity_market.duckdb"
    with duckdb.connect(str(db_path), read_only=True) as con:
        source = con.execute(
            """
            SELECT ts_utc, day_ahead_price_eur_mwh
            FROM fact_price_hourly
            WHERE bidding_zone_id='DE-LU' AND year=2025
              AND ts_utc >= '2025-04-01T00:00:00Z'
              AND ts_utc <= '2025-06-30T23:00:00Z'
            ORDER BY ts_utc
            """
        ).fetchall()
        assert len(source) == 2184
        assert len({r[0] for r in source}) == 2184
        bridge = con.execute(
            """
            SELECT country_iso2, CAST(share_pct AS DOUBLE)
            FROM bridge_zone_country
            WHERE bidding_zone_id='DE-LU'
            ORDER BY country_iso2
            """
        ).fetchall()
        assert bridge == [("DE", 97.0), ("LU", 3.0)]
        raw = con.execute(
            """
            SELECT ts_utc, MAX(day_ahead_price_eur_mwh)
            FROM prices_de_lu
            WHERE year=2025
              AND ts_utc >= '2025-04-01T00:00:00Z'
              AND ts_utc <= '2025-06-30T23:00:00Z'
            GROUP BY ts_utc ORDER BY ts_utc
            """
        ).fetchall()
        assert raw == source
        raw_count = con.execute(
            """
            SELECT COUNT(*) FROM prices_de_lu
            WHERE year=2025
              AND ts_utc >= '2025-04-01T00:00:00Z'
              AND ts_utc <= '2025-06-30T23:00:00Z'
            """
        ).fetchone()[0]
        assert raw_count == 6552

    rows = []
    for hour_utc, price in source:
        for country, share in bridge:
            allocated = None if price is None else price * share / 100.0
            rows.append((hour_utc, country, share, price, allocated))
    rows.sort(key=lambda r: (r[0], r[1]))
    assert len(rows) == 4368
    assert len(rows) == len({(r[0], r[1]) for r in rows})

    if artifact_output:
        export = duckdb.connect()
        export.execute(
            "CREATE TABLE allocation(hour_utc VARCHAR, country VARCHAR, share_pct DOUBLE, "
            "source_price_eur_mwh DOUBLE, allocated_price_eur_mwh DOUBLE)"
        )
        export.executemany("INSERT INTO allocation VALUES (?, ?, ?, ?, ?)", rows)
        export.execute(
            "COPY (SELECT * FROM allocation ORDER BY hour_utc, country) TO ? (FORMAT PARQUET)",
            [str(artifact_output)],
        )
        assert export.execute("SELECT COUNT(*) FROM allocation").fetchone()[0] == 4368
        export.close()

    checksum = round(sum(r[4] for r in rows if r[4] is not None), 2)
    per_country = {
        country: round(sum(r[4] for r in rows if r[1] == country and r[4] is not None), 4)
        for country in ("DE", "LU")
    }
    assert checksum == 152294.60
    assert per_country == {"DE": 147725.7620, "LU": 4568.8380}
    naive_full_copy = round(sum(r[1] for r in source) * 2.0, 2)
    naive_primary_only = round(per_country["DE"], 2)
    naive_share_total = 200.0
    fingerprints = {
        "source_zone_rows": {"correct": len(source), "naive": raw_count, "tol": 0, "context": "rows"},
        "source_duplicate_rows": {"correct": 0, "naive": raw_count - len(source), "tol": 0, "context": "duplicate rows in canonical source"},
        "artifact_rows": {"correct": len(rows), "naive": raw_count * 2, "tol": 0, "context": "rows"},
        "bridge_share_total_pct": {"correct": 100.0, "naive": naive_share_total, "tol": 0.0, "context": "share percent"},
        "de_allocated_eur_mwh": {"correct": per_country["DE"], "naive": round(sum(r[1] for r in source), 4), "tol": 0.0001, "context": "EUR/MWh"},
        "lu_allocated_eur_mwh": {"correct": per_country["LU"], "naive": round(sum(r[1] for r in source), 4), "tol": 0.0001, "context": "EUR/MWh"},
        "allocation_checksum_eur_mwh_hours": {"correct": checksum, "naive": naive_full_copy, "tol": 0.005, "context": "EUR/MWh-hours"},
        "observed_2025_q2_hours": {"correct": len(source), "naive": 2184 - 1, "tol": 0, "context": "hours"},
        "primary_country_total_eur_mwh_hours": {"correct": per_country["DE"], "naive": naive_primary_only, "tol": 0.005, "context": "EUR/MWh-hours"},
    }
    assert fingerprints["source_zone_rows"]["correct"] != fingerprints["source_zone_rows"]["naive"]
    assert fingerprints["source_duplicate_rows"]["correct"] != fingerprints["source_duplicate_rows"]["naive"]
    assert fingerprints["artifact_rows"]["correct"] != fingerprints["artifact_rows"]["naive"]
    assert fingerprints["bridge_share_total_pct"]["correct"] != fingerprints["bridge_share_total_pct"]["naive"]
    assert abs(fingerprints["allocation_checksum_eur_mwh_hours"]["correct"] - fingerprints["allocation_checksum_eur_mwh_hours"]["naive"]) > fingerprints["allocation_checksum_eur_mwh_hours"]["tol"]
    return {
        "task_id": "eu_electricity_market.g11x_eu-r2-03_i2",
        "answer": {
            "artifact_path": "submission/2/de_lu_exposure_q2_2025.parquet",
            "allocation_balance_delta": 0.0,
            "reconciliation_ok": True,
        },
        "cross_check": "agree:fact_price_hourly_vs_deduplicated_prices_de_lu",
        "fingerprints": fingerprints,
    }
