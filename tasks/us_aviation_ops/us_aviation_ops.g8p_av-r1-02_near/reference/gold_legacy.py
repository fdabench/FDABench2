import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g8p_gold_core import compute, parse_task

TASK_ID = "us_aviation_ops.g8p_av-r1-02_near"
CONTRACT = "r1_02_near"
meta = json.loads((Path(__file__).resolve().parents[1] / "task.json").read_text())
entity, period = parse_task(meta["title"], CONTRACT)
answer, fingerprints = compute(entity, period, CONTRACT)
print(json.dumps({"task_id": TASK_ID, "answer": answer, "fingerprints": fingerprints}, separators=(",", ":")))
