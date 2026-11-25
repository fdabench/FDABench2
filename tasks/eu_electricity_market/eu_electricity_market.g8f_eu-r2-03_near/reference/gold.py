import json
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
from g8f_gold_core import compute
TASK_ID = 'eu_electricity_market.g8f_eu-r2-03_near'
EVENT = 'EU-R2-03'
ENTITY = 'DE-LU'
PERIOD = '2025-04-01 through 2025-06-30'
SHAPE = 'near'

if __name__ == "__main__":
    answer, fingerprints, data_checks = compute(EVENT, ENTITY, PERIOD, SHAPE)
    renames = {
        "weighted_total_eur_mwh": "source_comparison_total",
        "unweighted_total_eur_mwh": "allocation_total_check",
        "allocation_overstatement": "allocation_gap",
    }
    answer = {renames.get(k, k): v for k, v in answer.items()}
    fingerprints = {renames.get(k, k): v for k, v in fingerprints.items()}
    print(json.dumps({"task_id": TASK_ID, "answer": answer, "fingerprints": fingerprints, "data_checks": data_checks}, sort_keys=True, separators=(",", ":")))
