import json,sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1].parent))
from g8f_gold_core import compute
answer,fingerprints=compute('all','2024-01','r2_05_exposure')
answer['flags_independent']=False
print(json.dumps({'task_id':'nyc_urban_mobility.g8f_nyc-r2-05_exposure','answer':answer,'fingerprints':fingerprints},ensure_ascii=False,sort_keys=True,separators=(',',':')))
