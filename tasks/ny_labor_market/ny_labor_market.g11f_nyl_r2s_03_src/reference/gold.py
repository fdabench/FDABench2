import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_shared"))
from g11f_gold_core import nyl_r2s_empire

result = nyl_r2s_empire("src")
print(json.dumps(result, sort_keys=True))
