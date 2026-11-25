import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from a9f_gold_core import sme_supplier_concentration
if __name__ == '__main__':
    answer, fingerprints = sme_supplier_concentration('g-cloud-6', '2017-01', '2017-12')
    print(json.dumps({'task_id': 'uk_gcloud_saas.24', 'answer': answer, 'fingerprints': fingerprints}, sort_keys=True, separators=(',', ':')))
