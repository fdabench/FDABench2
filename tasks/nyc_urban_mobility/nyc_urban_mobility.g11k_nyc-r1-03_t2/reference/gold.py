"""Compute driver retention bonus budget from source data."""
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g11k_gold_core import kdep_compute

answer, fingerprints = kdep_compute('NYC-R1-03', 2)
print(json.dumps({"task_id": 'nyc_urban_mobility.g11k_nyc-r1-03_t2', "answer": answer, "fingerprints": fingerprints}, sort_keys=True, separators=(",", ":")))
