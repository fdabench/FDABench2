"""Compute cash gratuity income audit from shipped evidence and records."""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g11f_gold_core import r2s_compute

answer, fingerprints = r2s_compute('NYC-R2S-02', 'src')
answer['cash_tip_coverage_count'] = answer.pop('unmeasured_cash_tip_rides')
print(json.dumps({"task_id": 'nyc_urban_mobility.g11f_nyc_r2s_02_src', "answer": answer},
                 sort_keys=True, separators=(",", ":")))
