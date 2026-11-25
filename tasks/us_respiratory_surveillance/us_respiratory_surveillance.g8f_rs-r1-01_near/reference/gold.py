import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g8f_gold_core import compute
answer, fingerprints = compute('r1_01_near', '2024-W10', 'California')
answer['issue_count']=fingerprints['issue_count']['correct']; answer['age_label_count']=len(answer.get('age_labels',[]))
print(json.dumps({'task_id':'us_respiratory_surveillance.g8f_rs-r1-01_near','answer':answer,'fingerprints':fingerprints}, sort_keys=True, separators=(',',':')))
