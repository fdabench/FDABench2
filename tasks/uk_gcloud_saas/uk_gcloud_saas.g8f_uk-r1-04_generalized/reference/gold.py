import json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from a9f_gold_core import parse_department_instance
if __name__ == '__main__':
 answer, fingerprints = parse_department_instance('2024-01','2024-03','dwp')
 print(json.dumps({'task_id': 'uk_gcloud_saas.g8f_uk-r1-04_generalized', 'answer': answer, 'fingerprints': fingerprints}, sort_keys=True, separators=(',',':')))
