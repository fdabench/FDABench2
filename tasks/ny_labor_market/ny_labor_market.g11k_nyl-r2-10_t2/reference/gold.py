import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g11k_gold_core import survey_fd_target

def main():
    result = survey_fd_target(2)
    print(json.dumps({"task_id": "ny_labor_market.g11k_nyl-r2-10_t2", **result}, sort_keys=True, separators=(",", ":")))

if __name__ == "__main__":
    main()
