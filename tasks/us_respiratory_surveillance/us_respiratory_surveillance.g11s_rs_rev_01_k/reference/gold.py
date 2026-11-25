import json
import sys
from pathlib import Path

TASK_DIR = Path(__file__).resolve().parents[1]
ROOT = TASK_DIR.parents[3]
sys.path[:0] = [str(TASK_DIR.parent)]
from g11v_gold_core import g11s_rs_revision_payload

if __name__ == "__main__":
    print(json.dumps(g11s_rs_revision_payload(TASK_DIR / "reference" / "task_full.json"), separators=(",", ":")))
