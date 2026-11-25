import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "_shared"
sys.path.insert(0, str(ROOT))
from g11t_gold_core import attendance_budget

if __name__ == "__main__":
    result = attendance_budget(Path(__file__).resolve().parents[1].name)
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))
