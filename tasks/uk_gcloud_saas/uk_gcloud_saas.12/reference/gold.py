import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from a9f_gold_core import buyer_reconciliation
if __name__ == "__main__":
    answer, fingerprints = buyer_reconciliation("g-cloud-8","2017-07","2017-09")
    answer = {k: answer[k] for k in ['sales_lines', 'sector_count', 'central_lines', 'central_sales_gbp', 'wider_sales_gbp', 'all_sales_gbp', 'central_value_share_pct', 'central_line_share_pct', 'central_plus_wider_share_pct']}
    print(json.dumps({"task_id": 'uk_gcloud_saas.12', "answer": answer, "fingerprints": fingerprints}, sort_keys=True, separators=(",", ":")))
