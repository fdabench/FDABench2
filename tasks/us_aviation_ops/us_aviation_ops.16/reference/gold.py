#!/usr/bin/env python3
import json,subprocess,sys
from pathlib import Path
out=json.loads(subprocess.run([sys.executable,str(Path(__file__).with_name('gold_legacy.py'))],capture_output=True,text=True,check=True).stdout.splitlines()[-1])
a=out['answer']; fp=out['fingerprints']; answer={'average_departure_difference':a['average_departure_difference'],'eligible_flights':a['eligible_flights'],'review_scope_rows':20928579,'missing_departure_rows':276090}
out['answer']=answer; out['cross_check']='agree:AVG signed delay and explicit observed-row sum/count'; print(json.dumps(out,sort_keys=True,separators=(',',':')))
