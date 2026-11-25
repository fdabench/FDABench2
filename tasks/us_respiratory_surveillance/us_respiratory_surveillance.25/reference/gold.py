"""Vaccination product scope, multiplicity, and independent multiset reconciliation."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
from pathlib import Path
from collections import Counter
import duckdb
ROOT=Path(f'{_DATA_ROOT}/us_respiratory_surveillance')
c=duckdb.connect(str(ROOT/'output/duckdb/us_respiratory_surveillance.duckdb'),read_only=True)
c.execute('SET threads=1')
columns='state_code,cast(mmwr_year AS VARCHAR),mmwr_week,age_group_code,pathogen_code,dose_class,demographic_level,coverage_pct,ci_half_width,unweighted_sample_size,season_label,source_id'
combined=c.sql('SELECT '+columns+' FROM fact_vaccination_coverage_weekly_2 ORDER BY ALL').fetchall()
selected=[r for r in combined if r[-1]=='cdc_covid_vax_jurisdiction' and r[4]=='COVID']
standalone=c.sql('SELECT '+columns+" FROM fact_vaccination_coverage_weekly WHERE source_id='cdc_covid_vax_jurisdiction' AND pathogen_code='COVID' ORDER BY ALL").fetchall()
key_positions=(0,1,2,3,4,5,6,10,11)
keys=Counter(tuple(r[i] for i in key_positions) for r in selected)
excess=sum(n-1 for n in keys.values())
join_rows=sum(n*n for n in keys.values())
mismatch=sum((Counter(selected)-Counter(standalone)).values())+sum((Counter(standalone)-Counter(selected)).values())
answer={'retained_rows':len(selected),'excluded_rows':len(combined)-len(selected),
 'duplicate_key_excess':excess,'self_join_excess':join_rows-len(selected),'reconciliation_mismatches':mismatch,
 'release_decision':'Scope aligned; row-quality follow-up required' if mismatch==0 and excess>0 else 'Scope or content needs review' if mismatch else 'Scope and rows aligned'}
sql=c.sql("""WITH g AS (SELECT state_code,mmwr_year,mmwr_week,age_group_code,pathogen_code,dose_class,
 demographic_level,season_label,source_id,count(*) n FROM fact_vaccination_coverage_weekly_2
 WHERE source_id='cdc_covid_vax_jurisdiction' AND pathogen_code='COVID' GROUP BY ALL)
 SELECT sum(n),sum(n-1),sum(n*n)-sum(n) FROM g""").fetchone()
assert sql==(len(selected),excess,answer['self_join_excess'])
all_keys=Counter(tuple(r[i] for i in key_positions) for r in combined)
fingerprints={
 'unfiltered_union':{'field':'retained_rows','correct':len(selected),'naive':len(combined),'tol':0},
 'self_join_retention':{'field':'retained_rows','correct':len(selected),'naive':join_rows,'tol':0},
 'distinct_keys_as_rows':{'field':'retained_rows','correct':len(selected),'naive':len(keys),'tol':0},
 'all_products_duplicate_excess':{'field':'duplicate_key_excess','correct':excess,'naive':sum(n-1 for n in all_keys.values()),'tol':0}}
print(json.dumps({'task_id':Path(__file__).parents[1].name,'answer':answer,'fingerprints':fingerprints,
 'cross_check':'Full-row multisets reconciled to standalone COVID product; SQL key multiplicities agree with Counter'},sort_keys=True,separators=(',',':')))
