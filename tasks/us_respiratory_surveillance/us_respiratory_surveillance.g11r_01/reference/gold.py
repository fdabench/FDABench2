"""Bound the supported state P&I total and locate the national handoff."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import re
from pathlib import Path
from bs4 import BeautifulSoup
import duckdb

ROOT = Path(f'{_DATA_ROOT}/us_respiratory_surveillance/output')
text = BeautifulSoup((ROOT / 'documents/methodology/respiratory_data_methodology/raw/nchs_pi_mortality_methodology.html').read_text(), 'html.parser').get_text(' ', strip=True)
bounds = re.search(r'Empty data cells represent death counts between (\d+)[–-](\d+)', text)
assert bounds
low, high = map(int, bounds.groups())
with duckdb.connect(str(ROOT / 'duckdb/us_respiratory_surveillance.duckdb'), read_only=True) as c:
    state_end = c.execute('SELECT max(mmwr_year::INT*100+mmwr_week::INT) FROM fact_pi_mortality_weekly_state').fetchone()[0]
    national_end = c.execute('SELECT max(mmwr_year::INT*100+mmwr_week::INT) FROM fact_pi_mortality_weekly_natl').fetchone()[0]
    rows = c.execute("""SELECT state_code, mmwr_week, age_group_code, pneumonia_or_influenza
        FROM fact_pi_mortality_weekly_state WHERE mmwr_year='2023' AND mmwr_week::INT BETWEEN 40 AND 52 AND state_code <> 'US'""").fetchall()
    national_geos = {x[0] for x in c.execute('SELECT DISTINCT state_code FROM fact_pi_mortality_weekly_natl').fetchall()}
selected = [r for r in rows if r[2] == 'All Ages']
assert len(selected) == len({(r[0],r[1]) for r in selected})

def bound(rs, replacement):
    return sum(int(r[3]) if r[3] is not None else replacement for r in rs)

def week(key):
    return f'{key//100:04d}-W{key%100:02d}'

answer = dict(state_last_week=week(state_end), national_last_week=week(national_end),
              state_pi_lower=bound(selected, low), state_pi_upper=bound(selected, high),
              state_observed_weeks=len({r[1] for r in selected}),
              handling='Keep later national figures separate' if national_end > state_end and national_geos == {'US'} else 'Continue the state series')
fingerprints = {
    'state_last_week': dict(correct=answer['state_last_week'], naive=week(national_end), tol=0, context='Using the national endpoint for state coverage'),
    'state_pi_lower': dict(correct=answer['state_pi_lower'], naive=bound(selected, 0), tol=0, context='Treating suppressed state P&I cells as zero'),
    'state_pi_upper': dict(correct=answer['state_pi_upper'], naive=bound(rows, high), tol=0, context='Adding age components to the All Ages P&I totals')}
print(json.dumps(dict(task_id='us_respiratory_surveillance.g11r_01',answer=answer,fingerprints=fingerprints),sort_keys=True,separators=(',',':')))
