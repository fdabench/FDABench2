import json,sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1].parent))
from g8f_gold_core import compute
answer,fingerprints=compute('all','2023-06','r3_10_generalized')
rows=answer['by_class_borough']
answer.pop('denominator_rule',None)
answer['residual_location_rows']=sum(int(r['unknown_borough_rows']) for r in rows)
for row in answer['by_class_borough']: row['residual_location_rows']=row.pop('unknown_borough_rows')
fingerprints['residual_location_rows']=fingerprints.pop('unknown_borough_rows')
answer['class_count']=len(set(r['class_label'] for r in rows))
answer['share_sum']=round(sum(float(r['share']) for r in rows),6)
fingerprints.update({'class_count':{'context':'published service classes','correct':answer['class_count'],'naive':1,'tol':0},'residual_location_rows':{'context':'left-join pickup coverage','correct':answer['residual_location_rows'],'naive':0,'tol':0},'share_sum':{'context':'combined-class denominator reconciliation','correct':answer['share_sum'],'naive':0.0,'tol':1e-9}})
print(json.dumps({'task_id':'nyc_urban_mobility.g8f_nyc-r1-10_generalized','answer':answer,'fingerprints':fingerprints},ensure_ascii=False,sort_keys=True,separators=(',',':')))
