import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import g8f_gold_core as core
TASK_ID = "us_retail_banking_supervision.g8f_bk-r2-07_target"
answer = core.run(TASK_ID, "occ_target_reconciliation")
answer["answer"]["reconciliation_share"] = answer["answer"].pop("duplicate_share")
answer["fingerprints"]["reconciliation_share"] = answer["fingerprints"].pop("duplicate_share")
print(json.dumps(answer, sort_keys=True, separators=(",", ":")))
