import json
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
from g8f_gold_core import compute
TASK_ID = 'eu_electricity_market.g8f_eu-r1-01_near'
EVENT = 'EU-R1-01'
ENTITY = 'FR'
PERIOD = '2025'
SHAPE = 'monthly'

if __name__ == "__main__":
    answer, fingerprints, data_checks = compute(EVENT, ENTITY, PERIOD, SHAPE)
    answer["consumption_total_mwh"] = fingerprints["monthly_consumption_mwh"]["correct"]
    answer["coverage_hours_total"] = fingerprints["consumption_hours"]["correct"]
    answer["duplicate_factor"] = round(answer["physical_rows"] / answer["logical_rows"], 3)
    print(json.dumps({"task_id": TASK_ID, "answer": answer, "fingerprints": fingerprints, "data_checks": data_checks}, sort_keys=True, separators=(",", ":")))
