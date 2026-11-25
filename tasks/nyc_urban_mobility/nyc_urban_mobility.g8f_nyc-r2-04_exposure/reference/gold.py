import json,sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1].parent))
from g8f_gold_core import compute
answer,fingerprints=compute('all','2023-01','r2_04_exposure')
fingerprints['selected_repeated_rows']=fingerprints.pop('fm15_duplicate_rows')
answer['selected_report_rows']=answer.pop('fm15_rows')
answer['selected_station_hour_keys']=answer.pop('fm15_station_hour_keys')
answer['selected_repeated_rows']=answer.pop('fm15_duplicate_rows')
answer['recommendation']='Apply the selected report category before combining sources'
print(json.dumps({'task_id':'nyc_urban_mobility.g8f_nyc-r2-04_exposure','answer':answer,'fingerprints':fingerprints},ensure_ascii=False,sort_keys=True,separators=(',',':')))
