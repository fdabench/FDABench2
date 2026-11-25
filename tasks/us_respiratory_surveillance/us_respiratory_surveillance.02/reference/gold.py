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
for _old,_new in {'audit_ambiguous_age_codes':'audit_age_dimension_review_count','audit_source_aware_ili_join_rows':'audit_matched_ili_rows'}.items():
    if _old in ans: ans[_new]=ans.pop(_old)
print(json.dumps(obj, sort_keys=True, separators=(',',':')))
