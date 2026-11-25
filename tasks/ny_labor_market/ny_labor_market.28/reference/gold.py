#!/usr/bin/env python3
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g9s_gold_core import _con, emit
con = _con()
rows = con.execute("""SELECT f.series_id, f.year, f.period, d.seasonal, x.qcew_industry_code
FROM fact_ces_monthly_ny f JOIN dim_ces_series_ny d USING(series_id)
LEFT JOIN xw_ces_industry_naics x ON d.industry_code=x.ces_industry_code
WHERE f.year=?""",[2025]).fetchall()
total=len(rows); mapped=sum(r[4] is not None for r in rows); unmapped=total-mapped
assert len({r[:3] for r in rows}) == total
assert {r[3] for r in rows} == {'S','U'}
sa=[r for r in rows if r[3]=='S']; sa_mapped=sum(r[4] is not None for r in sa)
answer={'retained_percent':round(mapped*100/total,4),'unmapped_rows':unmapped,'total_rows':total,'mapped_rows':mapped}
check=con.execute("""SELECT COUNT(*), COUNT(*) FILTER(WHERE d.industry_code IN
(SELECT ces_industry_code FROM xw_ces_industry_naics WHERE qcew_industry_code IS NOT NULL))
FROM fact_ces_monthly_ny f JOIN dim_ces_series_ny d USING(series_id) WHERE f.year=?""",[2025]).fetchone()
assert check == (total,mapped)
naive={'retained_percent':round(sa_mapped*100/len(sa),4),'unmapped_rows':len(sa)-sa_mapped,'total_rows':len(sa),'mapped_rows':sa_mapped}
fp={k:{'correct':v,'naive':naive[k],'tol':0.0001 if k=='retained_percent' else 0,'context':'percent' if k=='retained_percent' else 'rows'} for k,v in answer.items()}
assert all(v['correct'] != v['naive'] for v in fp.values())
emit('ny_labor_market.28',{'answer':answer,'fingerprints':fp,'cross_check':'Left bridge coverage agrees with independent industry membership counts'})
