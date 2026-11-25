import json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from a9f_gold_core import procurement_buyer_event_profile
if __name__ == '__main__':
 answer, fingerprints = procurement_buyer_event_profile('2025-Q3','2025-Q4')
 print(json.dumps({'task_id': 'uk_gcloud_saas.g8f_uk-r1-03_far', 'answer': answer, 'fingerprints': fingerprints}, sort_keys=True, separators=(',',':')))
