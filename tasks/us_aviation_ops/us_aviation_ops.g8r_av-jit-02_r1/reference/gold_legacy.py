import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g8r_gold_core import compute
answer, fingerprints, checks = compute("ATL", "2024-01")
print(json.dumps({"task_id":"us_aviation_ops.g8r_av-jit-02_r1","answer":answer,"fingerprints":fingerprints,"data_checks":checks}, sort_keys=True, separators=(",", ":")))
