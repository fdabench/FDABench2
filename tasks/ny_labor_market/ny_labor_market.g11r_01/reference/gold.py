"""Runtime reference for ny_labor_market.g11r_01; source routine: ny_labor_market.02."""
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g11w_gold_core import g11r_ownership_wages

if __name__ == '__main__':
    result = g11r_ownership_wages(2024, 2)
    print(json.dumps(dict(task_id=Path(__file__).resolve().parents[1].name, **result),
                     sort_keys=True, separators=(',', ':')))
