import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parents[2] / "_shared"), str(HERE.parents[3] / "_shared")]
from g11f_gold_core import r2s_source, r2s_author

print(json.dumps(r2s_source(HERE.parents[1] / "task.json", r2s_author, {"appid": "440"}), sort_keys=True))
