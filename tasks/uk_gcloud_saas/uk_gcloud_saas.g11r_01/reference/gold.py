import json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from a9f_gold_core import buyer_reconciliation
answer,fingerprints=buyer_reconciliation("g-cloud-8","2017-07","2017-09")
print(json.dumps({"task_id":"uk_gcloud_saas.g11r_01","answer":answer,"fingerprints":fingerprints},sort_keys=True,separators=(",",":")))
