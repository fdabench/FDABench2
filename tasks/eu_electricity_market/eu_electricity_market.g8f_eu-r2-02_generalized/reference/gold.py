import json
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
from g8f_gold_core import compute
TASK_ID = "eu_electricity_market.g8f_eu-r2-02_generalized"
EVENT = "EU-R2-02"
ENTITY = "FR"
PERIOD = "2024-2025"
SHAPE = "rebuild_generalized"
if __name__ == "__main__":
    answer, fingerprints, data_checks = compute(EVENT, ENTITY, PERIOD, SHAPE)
    for old, new in {
        "battery_nonzero_points": "storage_discharge_points",
        "consumption_nonzero_points": "storage_charge_points",
        "battery_discharge_mwh": "storage_discharge_mwh",
        "battery_charge_mwh": "storage_charge_mwh",
    }.items():
        if old in answer:
            answer[new] = answer.pop(old)
        if old in fingerprints:
            fingerprints[new] = fingerprints.pop(old)
    if answer.get("net_rule") == "add_signed_series":
        answer["net_rule"] = "Net storage exchange"
    for record in answer.get("signed_mapping", []):
        record["canonical_field"] = {
            "battery_discharge_mwh": "storage_discharge_mwh",
            "battery_charge_mwh": "storage_charge_mwh",
        }.get(record.get("canonical_field"), record.get("canonical_field"))
    print(json.dumps({"task_id": TASK_ID, "answer": answer, "fingerprints": fingerprints, "data_checks": data_checks}, sort_keys=True, separators=(",", ":")))
