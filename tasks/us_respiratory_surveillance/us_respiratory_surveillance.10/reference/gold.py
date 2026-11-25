#!/usr/bin/env python3
import contextlib, io, json, runpy
_buf=io.StringIO()
with contextlib.redirect_stdout(_buf):
    runpy.run_path(__file__.replace('gold.py','gold_impl.py'), run_name='__main__')
lines=[x for x in _buf.getvalue().splitlines() if x.strip()]
obj=json.loads(lines[-1])
ans=obj.setdefault('answer',{})
fp=obj.get('fingerprints') or {}
for name,v in fp.items():
    if not isinstance(v,dict) or v.get('correct') is None: continue
    key='audit_'+''.join(ch if ch.isalnum() else '_' for ch in name).strip('_')
    if key not in ans: ans[key]=v['correct']
if ans.get('interpretation') == 'Seasonal reference threshold': ans['interpretation'] = 'Reference option'
elif ans.get('interpretation') == 'Low-activity screening cutoff': ans['interpretation'] = 'Screening option'
print(json.dumps(obj, sort_keys=True, separators=(',',':')))
