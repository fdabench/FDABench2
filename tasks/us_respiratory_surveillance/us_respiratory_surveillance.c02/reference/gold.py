#!/usr/bin/env python3
import contextlib, io, json, runpy
_buf=io.StringIO()
with contextlib.redirect_stdout(_buf):
    runpy.run_path(__file__.replace('gold.py','gold_impl.py'), run_name='__main__')
obj=json.loads([x for x in _buf.getvalue().splitlines() if x.strip()][-1]); fp=obj.get('fingerprints') or {}
obj['answer']={
 'target_timing': {'SEPTEMBER_OR_OCTOBER':'September or October','SEPTEMBER_ONLY':'September only'}[obj['answer']['target_timing']],
 'late_timing': {'CONTINUE_AFTER_OCTOBER_WHILE_VIRUS_CIRCULATING':'Continue after October while virus circulating','STOP_AFTER_OCTOBER':'Stop after October'}[obj['answer']['late_timing']],
 'preferred_window_months': fp['preferred_window_months']['correct'],
 'preferred_window_end_month': fp['preferred_window_end_month']['correct'],
 'late_guidance_word_count': fp['late_guidance_word_count']['correct'],
 'timing_section_word_count': fp['timing_section_word_count']['correct']}
print(json.dumps(obj, sort_keys=True, separators=(',',':')))
