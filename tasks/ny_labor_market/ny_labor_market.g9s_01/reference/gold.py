#!/usr/bin/env python3
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g9s_gold_core import _con, emit
con = _con()
rows = con.execute("""SELECT total_qtrly_wages, TRY_CAST(taxable_qtrly_wages AS DOUBLE)
FROM fact_qcew_quarterly_ny WHERE area_fips='36000' AND own_code='0'
AND industry_code='10' AND agglvl_code='50' AND size_code='0' AND year=? AND qtr=?""", [2024,'1']).fetchall()
assert len(rows) == 1
compensation, taxable = map(float, rows[0])
answer = {'qcew_compensation': round(compensation), 'taxable_wages': round(taxable),
          'taxable_share_pct': round(taxable*100/compensation,4), 'wages_outside_taxable_base': round(compensation - taxable)}
ratio = con.execute("SELECT ?::DOUBLE / ? * 100", [taxable, compensation]).fetchone()[0]
assert round(ratio,4) == answer['taxable_share_pct']
fp = {
 'compensation_scope_usd': {'correct':round(compensation),'naive':round(taxable),'tol':0,'context':'US dollars'},
 'taxable_wages': {'correct':round(taxable),'naive':round(compensation),'tol':0,'context':'US dollars'},
 'wages_outside_taxable_base': {'correct':answer['wages_outside_taxable_base'],'naive':round(taxable - compensation),'tol':0,'context':'US dollars'},
 'taxable_share_pct': {'correct':answer['taxable_share_pct'],'naive':round(compensation*100/taxable,4),'tol':0.0001,'context':'percent'}}
assert all(v['correct'] != v['naive'] for v in fp.values())
emit('ny_labor_market.g9s_01', {'answer':answer,'fingerprints':fp,'cross_check':'Unique state record; Python ratio agrees with SQL ratio'})
