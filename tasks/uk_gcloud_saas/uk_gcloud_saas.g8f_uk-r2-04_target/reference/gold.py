import json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from a9f_gold_core import filing_legal_form_history
if __name__ == '__main__':
 answer, fingerprints = filing_legal_form_history('2026-08-27')
 print(json.dumps({'task_id': 'uk_gcloud_saas.g8f_uk-r2-04_target', 'answer': answer, 'fingerprints': fingerprints}, sort_keys=True, separators=(',',':')))
