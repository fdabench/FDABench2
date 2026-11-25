import json, subprocess, sys
from pathlib import Path
legacy = Path(__file__).with_name('gold_legacy.py')
out = json.loads([x.strip() for x in subprocess.run([sys.executable,str(legacy)],capture_output=True,text=True,check=True).stdout.splitlines() if x.strip()][-1])
ren = {'gate_delay_observed_rows':'arrival_delay_observed_rows','strict_gate_punctual_rows':'punctual_arrival_rows','strict_gate_late_rows':'late_arrival_rows','gate_delay_mean_minutes':'arrival_delay_mean_minutes','touchdown_timestamp_rows':'arrival_timestamp_rows','gate_arrival_time':'Gate-based arrival'}
def tr(x):
    if isinstance(x,dict): return {ren.get(k,k):tr(v) for k,v in x.items()}
    if isinstance(x,list): return [tr(v) for v in x]
    return ren.get(x,x)
out=tr(out)
print(json.dumps(out,sort_keys=True,separators=(",",":")))
