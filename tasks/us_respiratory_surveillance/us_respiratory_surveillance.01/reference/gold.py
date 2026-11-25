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

key_map={'audit_ili_duplicate_excess': 'coverage_record_difference', 'audit_ili_entity_keys': 'coverage_entity_count', 'audit_ili_issue_values': 'coverage_release_count', 'audit_ili_snapshot_rows': 'coverage_record_count', 'audit_weekly_product_count': 'coverage_product_count'}
for _old,_new in key_map.items():
    if _old in ans: ans[_new]=ans.pop(_old)
print(json.dumps(obj, sort_keys=True, separators=(',',':')))
