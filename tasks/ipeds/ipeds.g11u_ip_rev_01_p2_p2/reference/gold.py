import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "_shared"
sys.path.insert(0, str(ROOT))
from g11u_gold_core import old_period_research_census

if __name__ == '__main__':
    result = old_period_research_census(Path(__file__).resolve().parents[1].name)
    print(json.dumps(result, sort_keys=True, separators=(',', ':')))
