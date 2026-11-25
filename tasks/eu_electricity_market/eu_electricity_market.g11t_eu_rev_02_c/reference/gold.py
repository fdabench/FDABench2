import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_shared"))
from g11t_gold_core import compute_settlement_revision02

task_dir = Path(__file__).resolve().parents[1]
result = compute_settlement_revision02(task_dir)
print(json.dumps({"task_id": task_dir.name, "answer": result["answer"],
                  "fingerprints": result["fingerprints"]},
                 sort_keys=True, separators=(",", ":")))
