import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from a9f_gold_core import sme_mix
if __name__ == "__main__":
    answer, fingerprints = sme_mix("2017-07","2017-09","g-cloud-8")
    answer = {k: answer[k] for k in ['sales_lines', 'award_time_sme_lines', 'award_time_sme_sales_gbp', 'current_sme_sales_gbp', 'all_sales_gbp', 'value_share_pct', 'line_share_pct', 'status_shift_gbp', 'repeated_business_groups', 'business_groups']}
    print(json.dumps({"task_id": 'uk_gcloud_saas.11', "answer": answer, "fingerprints": fingerprints}, sort_keys=True, separators=(",", ":")))
