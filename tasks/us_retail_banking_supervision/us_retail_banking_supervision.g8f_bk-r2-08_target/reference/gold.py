import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import g8f_gold_core as core
TASK_ID = "us_retail_banking_supervision.g8f_bk-r2-08_target"
answer = core.run(TASK_ID, "cfpb_target_geography")
answer["answer"]["release_decision"] = {"do_not_publish":"do not publish","publish":"publish"}[answer["answer"]["release_decision"]]
print(json.dumps(answer, sort_keys=True, separators=(",", ":")))
