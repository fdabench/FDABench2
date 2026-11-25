import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import math
import os
import duckdb

TASK_ID = "eu_electricity_market.b03"
SCENARIO_ROOT = f"{_DATA_ROOT}/eu_electricity_market"
RAW = os.path.join(SCENARIO_ROOT, "output/datasets/generation/raw/generation")


def read_vintage(year):
    with open(os.path.join(RAW, f"FR__y{year}.json"), encoding="utf-8") as fh:
        return json.load(fh)


def main():
    os.chdir(SCENARIO_ROOT)
    con = duckdb.connect("output/duckdb/eu_electricity_market.duckdb", read_only=True)
    d24, d25 = read_vintage(2024), read_vintage(2025)
    names24 = [p["name"] for p in d24["production_types"]]
    names25 = [p["name"] for p in d25["production_types"]]
    set24, set25 = set(names24), set(names25)
    assert len(names24) == 18 and len(names25) == 20
    assert len(set24) == len(names24) and len(set25) == len(names25)
    new_types = sorted(set25 - set24)
    assert new_types == ["Battery", "Battery Consumption"]

    ts25 = d25["unix_seconds"]
    assert len(ts25) == 35041
    steps = [b - a for a, b in zip(ts25, ts25[1:])]
    assert set(steps) == {900}
    interval_h = 900.0 / 3600.0
    by_name = {p["name"]: p["data"] for p in d25["production_types"]}
    battery = [v for v in by_name["Battery"] if v is not None]
    consumption = [v for v in by_name["Battery Consumption"] if v is not None]
    assert len(battery) == 23499 and len(consumption) == 23499
    discharge_mwh = math.fsum(battery) * interval_h
    charge_mwh = math.fsum(consumption) * interval_h
    net_mwh = discharge_mwh + charge_mwh
    assert round(discharge_mwh, 3) == 49443.375
    assert round(charge_mwh, 3) == -75507.425
    assert round(net_mwh, 3) == -26064.050
    assert min(consumption) < 0 and max(battery) > 0

    p25 = os.path.join(RAW, "FR__y2025.json").replace("'", "''")
    db_names = [r[0] for r in con.execute(
        f"SELECT p.name FROM read_json_auto('{p25}') t, UNNEST(t.production_types) AS u(p) ORDER BY p.name"
    ).fetchall()]
    assert db_names == sorted(names25)
    db_sums = dict(con.execute(
        f"SELECT p.name, sum(v) FROM read_json_auto('{p25}') t, UNNEST(t.production_types) AS u(p), UNNEST(p.data) AS x(v) WHERE p.name IN ('Battery','Battery Consumption') GROUP BY p.name"
    ).fetchall())
    assert math.isclose(db_sums["Battery"] * interval_h, discharge_mwh, abs_tol=1e-5)
    assert math.isclose(db_sums["Battery Consumption"] * interval_h, charge_mwh, abs_tol=1e-5)

    naive_new_types = []
    naive_net_mwh = round(discharge_mwh, 3)
    assert naive_new_types != new_types
    assert abs(round(net_mwh, 3) - naive_net_mwh) > 0.001

    fingerprints = {
        "vintage_2024_category_count": {"correct": 18, "naive": 20, "tol": 0, "context": "2024 category rows"},
        "vintage_2025_category_count": {"correct": 20, "naive": 18, "tol": 0, "context": "2025 category rows"},
        "new_storage_type_count": {"correct": len(new_types), "naive": 0, "tol": 0, "context": "new storage types"},
        "storage_discharge_mwh": {"correct": round(discharge_mwh, 3), "naive": None, "tol": 0.001, "context": "Battery discharge MWh"},
        "storage_charge_mwh": {"correct": round(charge_mwh, 3), "naive": 0.0, "tol": 0.001, "context": "Battery Consumption MWh"},
        "net_storage_mwh": {"correct": round(net_mwh, 3), "naive": naive_net_mwh, "tol": 0.001, "context": "net storage MWh"},
        "battery_nonnull_rows": {"correct": len(battery), "naive": 0, "tol": 0, "context": "Battery data rows"}
    }
    for fp in fingerprints.values():
        if fp["naive"] is not None:
            assert abs(float(fp["correct"]) - float(fp["naive"])) > fp["tol"]
    answer = {
        "new_types": new_types,
        "net_rule": "Net storage exchange",
        "storage_discharge_mwh": round(discharge_mwh, 3),
        "storage_charge_mwh": round(charge_mwh, 3),
        "storage_nonnull_rows": int(len(battery) + len(consumption)),
    }
    print(json.dumps({"task_id": TASK_ID, "answer": answer, "cross_check": "agree:JSON arrays and DuckDB read_json_auto sums", "fingerprints": fingerprints}, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
