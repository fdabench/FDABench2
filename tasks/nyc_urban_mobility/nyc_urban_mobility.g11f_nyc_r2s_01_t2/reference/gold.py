"""Compute standard tariff rollout decision from shipped evidence and records."""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g11f_gold_core import r2s_compute

answer, fingerprints = r2s_compute('NYC-R2S-01', 't2')
print(json.dumps({"task_id": 'nyc_urban_mobility.g11f_nyc_r2s_01_t2', "answer": answer},
                 sort_keys=True, separators=(",", ":")))
