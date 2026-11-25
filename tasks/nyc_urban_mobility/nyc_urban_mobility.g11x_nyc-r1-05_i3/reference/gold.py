import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g11x_gold_core import payment_mix

if __name__ == "__main__":
    result = payment_mix("2025-03", 1)
    print(json.dumps({"task_id": "nyc_urban_mobility.g11x_nyc-r1-05_i3", **result}, sort_keys=True, separators=(",", ":")))
