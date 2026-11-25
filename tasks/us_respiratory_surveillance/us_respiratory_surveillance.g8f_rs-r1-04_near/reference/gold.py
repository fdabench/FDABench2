"""Repeat the product migration audit on the summer US observation slice."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
from collections import Counter, defaultdict
from pathlib import Path
import duckdb

ROOT = Path(f'{_DATA_ROOT}/us_respiratory_surveillance/output')
with duckdb.connect(str(ROOT / 'duckdb/us_respiratory_surveillance.duckdb'), read_only=True) as c:
    columns = 'state_code,mmwr_year,mmwr_week,age_group_code,pathogen_code,dose_class,demographic_level,season_label,source_id,coverage_pct,ci_half_width,unweighted_sample_size'
    scope = " WHERE state_code='US' AND mmwr_year::INT=2024 AND mmwr_week::INT BETWEEN 27 AND 39"
    rows = c.execute('SELECT '+columns+' FROM fact_vaccination_coverage_weekly_2'+scope).fetchall()
    standalone = c.execute('SELECT '+columns+' FROM fact_vaccination_coverage_weekly'+scope).fetchall()
rows = [tuple(None if x is None else str(x) for x in r) for r in rows]
standalone = [tuple(None if x is None else str(x) for x in r) for r in standalone]
counts = Counter((r[8],r[4]) for r in rows)
covid = [r for r in rows if r[8]=='cdc_covid_vax_jurisdiction' and r[4]=='COVID']
legacy = [r for r in standalone if r[8]=='cdc_covid_vax_jurisdiction' and r[4]=='COVID']
groups = defaultdict(list)
for r in covid:
    groups[r[:9]].append(r[9:])
conflicts = sum(len(set(values))>1 for values in groups.values())
a,b = Counter(covid),Counter(legacy)
unmatched = sum((a-b).values())+sum((b-a).values())
assert unmatched == 0
surplus = sum(n-1 for n in a.values())
answer = dict(product_rows=[dict(source_label=s,pathogen_label=p,row_count=n) for (s,p),n in sorted(counts.items())],
              jurisdiction_observation_count=len(groups),measurement_review_count=conflicts,record_reconciliation_adjustment=surplus)
fingerprints = {
    'pooled_product_keys':dict(field='jurisdiction_observation_count',correct=len(groups),naive=len({r[:9] for r in rows}),tol=0),
    'all_repeats_are_conflicts':dict(field='measurement_review_count',correct=conflicts,naive=sum(len(v)>1 for v in groups.values()),tol=0),
    'collapse_conflicting_measurements':dict(field='record_reconciliation_adjustment',correct=surplus,naive=len(covid)-len(groups),tol=0)
}
assert all(f['correct']!=f['naive'] for f in fingerprints.values())
print(json.dumps(dict(task_id=Path(__file__).parents[1].name,answer=answer,fingerprints=fingerprints),sort_keys=True,separators=(',',':')))
