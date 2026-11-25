"""Rebuild a pediatric monthly death-share chart from the continuing product."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import re
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
import duckdb
from bs4 import BeautifulSoup

ROOT = Path(f'{_DATA_ROOT}/us_respiratory_surveillance')
START, END = '2024-04-01', '2024-06-30'
doc = BeautifulSoup((ROOT / 'output/documents/methodology/respiratory_data_methodology/raw/nchs_pi_mortality_methodology.html').read_text(), 'html.parser').get_text(' ', strip=True)
low, high = map(int, re.search(r'Empty data cells represent death counts between (\d+)[–-](\d+)', doc).groups())
with duckdb.connect(str(ROOT / 'output/duckdb/us_respiratory_surveillance.duckdb'), read_only=True) as c:
    c.execute('SET threads=1')
    rows = c.execute("""SELECT w.week_end, m.deaths, m.total_deaths
        FROM fact_pi_mortality_weekly_natl m JOIN dim_mmwr_week w
          ON m.mmwr_year::INT=w.mmwr_year::INT AND m.mmwr_week::INT=w.mmwr_week::INT
        WHERE m.state_code='US' AND m.pathogen_code='COVID'
          AND m.demographic_type='Age Group' AND m.demographic_value='0-17 years'
          AND w.week_end::DATE BETWEEN ?::DATE AND ?::DATE
        ORDER BY w.week_end""", [START, END]).fetchall()
    assert rows and len(rows) == len({r[0] for r in rows})
    def pct(n, d):
        return round(float(Decimal(n) * 100 / Decimal(d)), 6)
    months = defaultdict(list)
    for date, deaths, total in rows:
        months[date[:7]].append((None if deaths is None or not deaths.strip() else int(Decimal(deaths)), int(Decimal(total))))
    chart = []
    for month, cells in sorted(months.items()):
        numeric = sum(v for v, _ in cells if v is not None)
        blanks = sum(v is None for v, _ in cells)
        denominator = sum(t for _, t in cells)
        chart.append(dict(month=month, lower_pct=pct(numeric+low*blanks, denominator), upper_pct=pct(numeric+high*blanks, denominator)))
    known = sum(int(Decimal(v)) for _, v, _ in rows if v is not None and v.strip())
    blank_count = sum(v is None or not v.strip() for _, v, _ in rows)
    total = sum(int(Decimal(t)) for _, _, t in rows)
    answer = dict(monthly_intervals=chart, quarter_lower_pct=pct(known+low*blank_count, total),
                  quarter_upper_pct=pct(known+high*blank_count, total), all_cause_deaths=total)
    stale = c.execute("""SELECT s.covid_19_deaths, s.total_deaths
        FROM fact_pi_mortality_weekly_state s JOIN dim_mmwr_week w
          ON s.mmwr_year::INT=w.mmwr_year::INT AND s.mmwr_week::INT=w.mmwr_week::INT
        WHERE s.state_code='US' AND s.age_group_code='0-17 years'
          AND s.mmwr_year::INT=(SELECT max(mmwr_year::INT) FROM fact_pi_mortality_weekly_state)
          AND month(w.week_end::DATE) BETWEEN month(?::DATE) AND month(?::DATE)
        ORDER BY w.week_end""", [START, END]).fetchall()
    stale_total = sum(int(Decimal(t)) for _, t in stale if t is not None)
    stale_lower = sum(low if v is None or not v.strip() else int(Decimal(v)) for v, _ in stale)
    fingerprints = {
        'retired_state_year_fallback': dict(field='quarter_lower_pct', correct=answer['quarter_lower_pct'], naive=pct(stale_lower, stale_total), tol=1e-6),
        'suppression_zero': dict(field='quarter_lower_pct', correct=answer['quarter_lower_pct'], naive=pct(known, total), tol=1e-6),
        'mean_weekly_percent': dict(field='quarter_upper_pct', correct=answer['quarter_upper_pct'], naive=round(float(sum(Decimal(high if v is None or not v.strip() else v)*100/Decimal(t) for _, v, t in rows)/len(rows)),6), tol=1e-6)
    }
assert all(f['correct'] != f['naive'] for f in fingerprints.values())
print(json.dumps(dict(task_id=Path(__file__).parents[1].name, answer=answer, fingerprints=fingerprints), sort_keys=True, separators=(',', ':')))
