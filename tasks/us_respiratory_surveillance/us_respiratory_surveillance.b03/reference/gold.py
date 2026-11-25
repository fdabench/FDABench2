#!/usr/bin/env python3
import contextlib, io, json, runpy
_buf=io.StringIO()
with contextlib.redirect_stdout(_buf):
    runpy.run_path(__file__.replace('gold.py','gold_impl.py'), run_name='__main__')
obj=json.loads([x for x in _buf.getvalue().splitlines() if x.strip()][-1]); fp=obj.get('fingerprints') or {}
obj['answer']={
 'universal_age_floor': obj['answer']['universal_age_floor'],
 'risk_based_band': {'60_74_INCREASED_RISK_ONLY':'Current recommendation classification','60_PLUS_SHARED_DECISION':'Prior recommendation classification'}[obj['answer']['risk_based_band']],
 'prior_rule_age_floor': fp['prior_shared_decision_age_floor']['correct'],
 'recommendation_pages_with_both_rules': fp['recommendation_pages_with_both_rules']['correct'],
 'recommendation_year': fp['recommendation_year']['correct'],
 'risk_band_width': fp['updated_risk_band_width']['correct']}
print(json.dumps(obj, sort_keys=True, separators=(',',':')))
