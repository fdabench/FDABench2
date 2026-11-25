"""Repeat the exposure's full-payload vintage comparison for 2025 -> 2026."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import math
from pathlib import Path

TASK_ID = "eu_electricity_market.g8f_eu-r2-02_near"
RAW = Path(f"{_DATA_ROOT}/eu_electricity_market/output/datasets/generation/raw/generation")


def compute():
    older = json.loads((RAW / "FR__y2025.json").read_text())
    newer = json.loads((RAW / "FR__y2026.json").read_text())
    old_names = {p["name"] for p in older["production_types"]}
    new_names = {p["name"] for p in newer["production_types"]}
    by_name = {p["name"]: p["data"] for p in newer["production_types"]}
    stamps = newer["unix_seconds"]
    step = stamps[1] - stamps[0]
    assert all(b - a == step for a, b in zip(stamps, stamps[1:]))
    hours = step / 3600
    values = {}
    for name in ("Battery", "Battery Consumption"):
        assert len(by_name[name]) == len(stamps)
        values[name] = round(math.fsum(float(v) for v in by_name[name] if v is not None) * hours, 3)
    net = round(sum(values.values()), 3)
    answer = {"new_types": sorted(new_names - old_names), "storage_signed_mwh": values, "net_storage_mwh": net}
    omitted_charge = round(math.fsum(v for k, v in values.items() if "Consumption" not in k), 3)
    unsigned_net = round(math.fsum(abs(v) for v in values.values()), 3)
    hourly_sum = round(math.fsum(float(v) for v in by_name["Battery"] if v is not None), 3)
    fingerprints = {
        "net_without_charging": {"correct": net, "naive": omitted_charge, "tol": 0.001, "context": "MWh; keep discharge only"},
        "net_unsigned": {"correct": net, "naive": unsigned_net, "tol": 0.001, "context": "MWh; turn charging positive"},
        "discharge_hourly_assumption": {"correct": values["Battery"], "naive": hourly_sum, "tol": 0.001, "context": "MWh; assume each raw point spans one hour"},
    }
    return {"task_id": TASK_ID, "answer": answer, "fingerprints": fingerprints,
            "data_checks": {"old_type_count": len(old_names), "new_type_count": len(new_names), "step_seconds": step, "points": len(stamps)}}


if __name__ == "__main__":
    print(json.dumps(compute(), sort_keys=True, separators=(",", ":")))
