import json,sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1].parent))
from g8f_gold_core import compute
answer,fingerprints=compute(2,'2024-06','r1_05_near')
rows=answer['payment_type_counts']
answer.pop('zero_label',None)
answer['missing_code_count']=sum(int(r['trip_count']) for r in rows if r.get('payment_type') is None)
answer['payment_code_count']=sum(1 for r in rows if r.get('payment_type') is not None)
answer['share_sum']=round(sum(float(r['share']) for r in rows),6)
fingerprints.update({'missing_code_count':{'context':'explicit missing payment bucket','correct':answer['missing_code_count'],'naive':1,'tol':0},'payment_code_count':{'context':'coded payment categories','correct':answer['payment_code_count'],'naive':1,'tol':0},'share_sum':{'context':'all-trip denominator reconciliation','correct':answer['share_sum'],'naive':0.0,'tol':1e-9}})
print(json.dumps({'task_id':'nyc_urban_mobility.g8f_nyc-r1-05_near','answer':answer,'fingerprints':fingerprints},ensure_ascii=False,sort_keys=True,separators=(',',':')))
