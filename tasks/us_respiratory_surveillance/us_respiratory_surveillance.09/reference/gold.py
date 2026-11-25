"""Final state reports, population weighting, and CDC change categories."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import re
from pathlib import Path
from decimal import Decimal
import duckdb
from bs4 import BeautifulSoup
ROOT = Path(f'{_DATA_ROOT}/us_respiratory_surveillance')
c = duckdb.connect(str(ROOT / 'output/duckdb/us_respiratory_surveillance.duckdb'), read_only=True)
c.execute('SET threads=1')
doc = BeautifulSoup((ROOT / 'output/documents/methodology/respiratory_data_methodology/raw/ilinet_overview.html').read_text(), 'html.parser').get_text(' ', strip=True)
assert 'weighted by state population' in doc
threshold = Decimal(re.search(r'A change of greater than ([\d.]+) percentage points', doc).group(1))
rows = c.sql("""WITH r AS (
 SELECT *, row_number() OVER(PARTITION BY state_code,mmwr_year,mmwr_week,age_group_code
 ORDER BY cast(issue AS INTEGER) DESC, cast(lag AS INTEGER)) rn
 FROM fact_ili_weekly WHERE mmwr_year='2024' AND mmwr_week IN ('51','52') AND age_group_code='total')
 SELECT r.state_code,r.mmwr_week,r.ili,cast(p.total_population AS BIGINT)
 FROM r JOIN dim_acs_population_yearly p ON r.state_code=p.state_code AND p.acs_year='2024'
 WHERE rn=1 AND r.state_code!='US' AND r.state_code NOT LIKE 'HHS%'
 ORDER BY r.state_code,cast(r.mmwr_week AS INTEGER)""").fetchall()
weeks = {w: {s: (Decimal(v), p) for s, week, v, p in rows if week == w} for w in ('51','52')}
assert weeks['51'].keys() == weeks['52'].keys()
population = sum(p for _, p in weeks['52'].values())
rates = {w: sum(v*p for v,p in data.values()) / sum(p for _,p in data.values()) for w,data in weeks.items()}
def category(delta, cutoff):
    return 'increasing' if delta > cutoff else 'decreasing' if delta < -cutoff else 'stable'
changes = [weeks['52'][s][0] - weeks['51'][s][0] for s in sorted(weeks['52'])]
def tally(cutoff):
    return [{'classification': label, 'states': sum(category(v, cutoff)==label for v in changes)}
            for label in ('decreasing', 'increasing', 'stable')]
answer = {'national_ili_percent': round(float(rates['52']),6),
          'previous_national_percent': round(float(rates['51']),6),
          'population_denominator': population, 'contributing_states': len(weeks['52']),
          'national_change_class': category(rates['52']-rates['51'], threshold),
          'state_change_counts': tally(threshold)}
naive_snapshots = c.sql("""SELECT sum(cast(i.ili AS DOUBLE)*cast(p.total_population AS DOUBLE))/sum(cast(p.total_population AS DOUBLE))
 FROM fact_ili_weekly i JOIN dim_acs_population_yearly p ON i.state_code=p.state_code AND p.acs_year='2024'
 WHERE i.mmwr_year='2024' AND i.mmwr_week='52' AND i.age_group_code='total' AND i.state_code!='US' AND i.state_code NOT LIKE 'HHS%'""").fetchone()[0]
fingerprints = {
 'equal_state_weights': {'field':'national_ili_percent','correct':answer['national_ili_percent'], 'naive':round(float(sum(v for v,p in weeks['52'].values())/len(weeks['52'])),6),'tol':1e-6},
 'all_revisions': {'field':'national_ili_percent','correct':answer['national_ili_percent'],'naive':round(naive_snapshots,6),'tol':1e-6},
 'any_nonzero_change': {'field':'state_change_counts','correct':answer['state_change_counts'],'naive':tally(Decimal(0)),'tol':0},
 'unmatched_population': {'field':'population_denominator','correct':population,'naive':c.sql("SELECT sum(cast(total_population AS BIGINT)) FROM dim_acs_population_yearly WHERE acs_year='2024'").fetchone()[0],'tol':0}}
assert sum(r['states'] for r in answer['state_change_counts']) == answer['contributing_states']
print(json.dumps({'task_id':Path(__file__).parents[1].name,'answer':answer,'fingerprints':fingerprints,
 'cross_check':'Decimal accumulation on unique state-week records; change counts reconcile to matched states'},sort_keys=True,separators=(',',':')))
