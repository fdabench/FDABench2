import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from a9f_gold_core import buyer_supplier_profile
if __name__ == '__main__':
    answer, fingerprints = buyer_supplier_profile('g-cloud-8', '2017-07', '2018-06')
    print(json.dumps({'task_id': 'uk_gcloud_saas.g8f_uk-r2-03_target', 'answer': answer, 'fingerprints': fingerprints}, sort_keys=True, separators=(',', ':')))
