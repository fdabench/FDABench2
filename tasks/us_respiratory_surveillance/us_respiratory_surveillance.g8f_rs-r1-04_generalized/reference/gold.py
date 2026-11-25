import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
from collections import Counter,defaultdict
from pathlib import Path
import duckdb

def release_disposition(product_count, conflicting_keys, unmatched_rows):
    product = 'Keep products distinct' if product_count > 1 else 'Combine products'
    status = '; review pending.' if conflicting_keys or unmatched_rows else '; review complete.'
    return product + status

DB=f"{_DATA_ROOT}/us_respiratory_surveillance/output/duckdb/us_respiratory_surveillance.duckdb"
c=duckdb.connect(DB,read_only=True)
cols="state_code,mmwr_year,mmwr_week,age_group_code,pathogen_code,dose_class,demographic_level,season_label,source_id,coverage_pct,ci_half_width,unweighted_sample_size"
rows=[tuple(None if x is None else str(x) for x in r) for r in c.execute("SELECT "+cols+" FROM fact_vaccination_coverage_weekly_2 WHERE mmwr_year=2025 AND mmwr_week='53'").fetchall()]
legacy=[tuple(None if x is None else str(x) for x in r) for r in c.execute("SELECT "+cols+" FROM fact_vaccination_coverage_weekly WHERE mmwr_year=2025 AND mmwr_week='53'").fetchall()]
counts=Counter((r[8],r[4]) for r in rows)
covid=[r for r in rows if r[8]=='cdc_covid_vax_jurisdiction' and r[4]=='COVID']; old=[r for r in legacy if r[8]=='cdc_covid_vax_jurisdiction' and r[4]=='COVID']
groups=defaultdict(list)
for r in covid: groups[r[:9]].append(r[9:])
conflicts=sum(len(set(v))>1 for v in groups.values())
unmatched=sum((Counter(covid)-Counter(old)).values())+sum((Counter(old)-Counter(covid)).values())
products=[{'source_label':s,'pathogen_label':p,'row_count':n} for (s,p),n in sorted(counts.items())]
all_groups=defaultdict(list)
for r in rows: all_groups[r[:9]].append(r[9:])
snapshot_conflicts=sum(len(set(v))>1 for v in all_groups.values())
answer={'product_rows':products,'jurisdiction_observation_count':len(groups),'measurement_review_count':conflicts,'unmatched_observation_count':unmatched,'union_caveat':release_disposition(len(counts),snapshot_conflicts,unmatched)}
fingerprints={
 'count_all_products_as_covid':{'field':'jurisdiction_observation_count','correct':len(groups),'naive':len(all_groups),'tol':0},
 'every_repeat_is_conflict':{'field':'measurement_review_count','correct':conflicts,'naive':sum(len(v)-1 for v in groups.values()),'tol':0},
 'pool_streams':{'field':'product_rows','correct':products,'naive':[{'source_label':'combined','pathogen_label':'ALL','row_count':len(rows)}],'tol':0},
 'covid_only_release_review':{'field':'union_caveat','correct':answer['union_caveat'],'naive':release_disposition(len(counts),conflicts,unmatched),'tol':0}
}
assert all(f['correct'] != f['naive'] for f in fingerprints.values())
print(json.dumps({'task_id':Path(__file__).parents[1].name,'answer':answer,'fingerprints':fingerprints},sort_keys=True,separators=(',',':')))
