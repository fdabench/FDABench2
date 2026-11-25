import json
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
from g8f_gold_core import compute
TASK_ID = "eu_electricity_market.g8f_eu-r1-03_near"
EVENT = "EU-R1-03"
ENTITY = "ES"
PERIOD = "2026"
SHAPE = "rebuild_boundary"
if __name__ == "__main__":
    answer, fingerprints, data_checks = compute(EVENT, ENTITY, PERIOD, SHAPE)
    answer["boundary_status"] = {"partial_calendar_year":"Part of a calendar year","complete_calendar_year":"Full calendar year"}.get(answer["boundary_status"], answer["boundary_status"])
    print(json.dumps({"task_id": TASK_ID, "answer": answer, "fingerprints": fingerprints, "data_checks": data_checks}, sort_keys=True, separators=(",", ":")))
