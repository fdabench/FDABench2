"""Reconcile vaccination products without arbitrarily discarding conflicting keys."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
from collections import Counter, defaultdict
from pathlib import Path
import duckdb

ROOT = Path(f'{_DATA_ROOT}/us_respiratory_surveillance/output')
with duckdb.connect(str(ROOT / 'duckdb/us_respiratory_surveillance.duckdb'), read_only=True) as c:
    columns = 'state_code,mmwr_year,mmwr_week,age_group_code,pathogen_code,dose_class,demographic_level,season_label,source_id,coverage_pct,ci_half_width,unweighted_sample_size'
    rows = c.execute('SELECT '+columns+' FROM fact_vaccination_coverage_weekly_2').fetchall()
    standalone = c.execute('SELECT '+columns+' FROM fact_vaccination_coverage_weekly').fetchall()
rows = [tuple(None if x is None else str(x) for x in r) for r in rows]
standalone = [tuple(None if x is None else str(x) for x in r) for r in standalone]
counts = Counter((r[8],r[4]) for r in rows)
covid = [r for r in rows if r[8]=='cdc_covid_vax_jurisdiction' and r[4]=='COVID']
legacy = [r for r in standalone if r[8]=='cdc_covid_vax_jurisdiction' and r[4]=='COVID']
groups = defaultdict(list)
for r in covid:
    groups[r[:9]].append(r[9:])
conflicts = sum(len(set(values)) > 1 for values in groups.values())
a,b = Counter(covid),Counter(legacy)
unmatched = sum((a-b).values())+sum((b-a).values())
answer = dict(product_rows=[dict(source_label=s,pathogen_label=p,row_count=n) for (s,p),n in sorted(counts.items())],
              covid_distinct_keys=len(groups), covid_review_groups=conflicts,
              standalone_unmatched_rows=unmatched,
              union_caveat='Separate products pending reconciliation' if len(counts)>1 and conflicts else 'single_comparable_product')
fingerprints = {
    'covid_distinct_keys': dict(correct=len(groups),naive=len({r[:9] for r in rows}),tol=0,context='Counting all union products as COVID keys'),
    'covid_review_groups': dict(correct=conflicts,naive=sum(len(v)>1 for v in groups.values()),tol=0,context='Equating every repeated key with conflicting measures')}
assert all(x['correct']!=x['naive'] for x in fingerprints.values())
print(json.dumps(dict(task_id='us_respiratory_surveillance.08',answer=answer,fingerprints=fingerprints),sort_keys=True,separators=(',',':')))
