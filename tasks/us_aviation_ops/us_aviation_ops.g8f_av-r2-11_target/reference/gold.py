import json
import os
import sys
os.environ.setdefault('DATA_SPACE','us_aviation_ops')

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
from g8f_gold_core import compute

TASK_ID = "us_aviation_ops.g8f_av-r2-11_target"
ENTITY = "fact_weather_hourly and flight_event_bts_ontime"
PERIOD = "2024 weather-linked review"
CONTRACT = "weather_coverage_target"

if __name__ == "__main__":
    answer, fingerprints = compute(ENTITY, PERIOD, CONTRACT)
    print(json.dumps({"task_id": TASK_ID, "answer": answer, "fingerprints": fingerprints}, sort_keys=True, separators=(",", ":")))
