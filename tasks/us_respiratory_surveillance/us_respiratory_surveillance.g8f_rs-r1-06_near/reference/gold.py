"""The two-week ILI briefing procedure for the contiguous-state service area."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import re
from decimal import Decimal
from pathlib import Path
import duckdb
from bs4 import BeautifulSoup

ROOT = Path(f'{_DATA_ROOT}/us_respiratory_surveillance')
YEAR, PREVIOUS, CURRENT, VINTAGE = '2024', '10', '11', '2024'
doc = BeautifulSoup((ROOT / 'output/documents/methodology/respiratory_data_methodology/raw/ilinet_overview.html').read_text(), 'html.parser').get_text(' ', strip=True)
assert 'weighted by state population' in doc
threshold = Decimal(re.search(r'A change of greater than ([\d.]+) percentage points', doc).group(1))
with duckdb.connect(str(ROOT / 'output/duckdb/us_respiratory_surveillance.duckdb'),read_only=True) as c:
    c.execute('SET threads=1')
    rows = c.execute("""WITH r AS (
        SELECT *,row_number() OVER(PARTITION BY state_code,mmwr_year,mmwr_week,age_group_code
            ORDER BY issue::INT DESC,lag::INT) rn
        FROM fact_ili_weekly WHERE mmwr_year=? AND mmwr_week IN (?,?) AND age_group_code='total')
        SELECT r.state_code,r.mmwr_week,r.ili,p.total_population::BIGINT
        FROM r JOIN dim_acs_population_yearly p ON r.state_code=p.state_code AND p.acs_year=?
        WHERE rn=1 AND r.state_code NOT IN ('US','02','15') AND r.state_code NOT LIKE 'HHS%'
        ORDER BY r.state_code,r.mmwr_week::INT""",[YEAR,PREVIOUS,CURRENT,VINTAGE]).fetchall()
    weeks = {w:{s:(Decimal(v),p) for s,week,v,p in rows if week==w} for w in (PREVIOUS,CURRENT)}
    assert weeks[PREVIOUS].keys()==weeks[CURRENT].keys()
    population = sum(p for _,p in weeks[CURRENT].values())
    rates = {w:sum(v*p for v,p in data.values())/sum(p for _,p in data.values()) for w,data in weeks.items()}
    def category(delta, cutoff):
        return 'increasing' if delta>cutoff else 'decreasing' if delta < -cutoff else 'stable'
    changes = [weeks[CURRENT][s][0]-weeks[PREVIOUS][s][0] for s in sorted(weeks[CURRENT])]
    def tally(cutoff):
        return [dict(classification=label,states=sum(category(v,cutoff)==label for v in changes))
                for label in ('decreasing','increasing','stable')]
    answer = dict(area_ili_percent=round(float(rates[CURRENT]),6),previous_area_percent=round(float(rates[PREVIOUS]),6),
                  population_denominator=population,contributing_states=len(weeks[CURRENT]),
                  area_change_class=category(rates[CURRENT]-rates[PREVIOUS],threshold),state_change_counts=tally(threshold))
    all_snapshots = c.execute("""SELECT sum(i.ili::DOUBLE*p.total_population::DOUBLE)/sum(p.total_population::DOUBLE)
        FROM fact_ili_weekly i JOIN dim_acs_population_yearly p ON i.state_code=p.state_code AND p.acs_year=?
        WHERE i.mmwr_year=? AND i.mmwr_week=? AND i.age_group_code='total'
          AND i.state_code NOT IN ('US','02','15') AND i.state_code NOT LIKE 'HHS%'""",[VINTAGE,YEAR,CURRENT]).fetchone()[0]
    fingerprints = {
        'equal_state_weights':dict(field='area_ili_percent',correct=answer['area_ili_percent'],naive=round(float(sum(v for v,_ in weeks[CURRENT].values())/len(weeks[CURRENT])),6),tol=1e-6),
        'all_revisions':dict(field='area_ili_percent',correct=answer['area_ili_percent'],naive=round(all_snapshots,6),tol=1e-6),
        'any_nonzero_change':dict(field='state_change_counts',correct=answer['state_change_counts'],naive=tally(Decimal(0)),tol=0)
    }
assert sum(r['states'] for r in answer['state_change_counts'])==answer['contributing_states']
assert all(f['correct']!=f['naive'] for f in fingerprints.values())
print(json.dumps(dict(task_id=Path(__file__).parents[1].name,answer=answer,fingerprints=fingerprints),sort_keys=True,separators=(',',':')))
