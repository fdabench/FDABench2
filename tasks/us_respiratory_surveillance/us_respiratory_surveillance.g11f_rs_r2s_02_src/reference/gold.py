"""Compute the answer and naive fingerprints from the shipped data."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g11f_gold_core import r2s_compute

if __name__ == "__main__":
    print(json.dumps(r2s_compute(Path(__file__).resolve().parents[1].name), sort_keys=True, separators=(",", ":")))
