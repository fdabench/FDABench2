#!/usr/bin/env python3
import os
import json,sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_shared"))
from g9s_gold_core import legacy_task
import io,contextlib
b=io.StringIO()
with contextlib.redirect_stdout(b): legacy_task("us_aviation_ops.12")
out=json.loads(b.getvalue().strip().splitlines()[-1])
def tr(x):
    if isinstance(x,dict): return {k:tr(v) for k,v in x.items()}
    if isinstance(x,list): return [tr(v) for v in x]
    return {'gate_arrival_time':'Gate-based arrival','gate_arrival_delay_includes_taxi_in':'Gate-based delay','touchdown_time':'Touchdown-based arrival','DivArrDelay':'Final arrival delay','ArrDelay':'Ordinary arrival delay','Gate-based arrival':'Gate-based arrival','Touchdown-based arrival':'Touchdown-based arrival','Gate-based delay':'Gate-based delay','Touchdown-based delay':'Touchdown-based delay'}.get(x,x)
out=tr(out)
print(json.dumps(out,sort_keys=True,separators=(",",":")))
