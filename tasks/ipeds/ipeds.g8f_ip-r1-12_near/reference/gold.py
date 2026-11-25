#!/usr/bin/env python3
"""National coverage procedure, re-run for private nonprofit institutions."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
from pathlib import Path
import duckdb

ROOT = Path(f'{_DATA_ROOT}/ipeds/output')
method = (ROOT / 'documents/survey_methodology/08_institutional_groupings_in_ipeds.md').read_text()
assert 'Puerto Rico' in method and 'District of Columbia' in method
OTHER = ('PR', 'GU', 'VI', 'AS', 'FM', 'MH', 'MP', 'PW')
c = duckdb.connect(str(ROOT / 'duckdb/ipeds.duckdb'), read_only=True)
c.execute("""CREATE TEMP VIEW population AS
    SELECT unitid, state, TRY_CAST(earnings_md_10yr AS DOUBLE) AS earnings
    FROM fact_scorecard_institution WHERE control = '2'""")
total, numeric, med, q1, q3, states = c.execute("""
    SELECT COUNT(*), COUNT(earnings), MEDIAN(earnings),
           QUANTILE_CONT(earnings, .25), QUANTILE_CONT(earnings, .75), COUNT(DISTINCT state)
    FROM population""").fetchone()
state_rows = c.execute("""SELECT state, COUNT(*), COUNT(earnings), MEDIAN(earnings)
    FROM population GROUP BY state ORDER BY state""").fetchall()
ph = ','.join('?' for _ in OTHER)
other, other_numeric = c.execute(
    f'SELECT COUNT(*), COUNT(earnings) FROM population WHERE state IN ({ph})', OTHER
).fetchone()
restricted = c.execute(f"""SELECT COUNT(*), COUNT(earnings), MEDIAN(earnings)
    FROM population WHERE state NOT IN ({ph})""", OTHER).fetchone()
mean = c.execute('SELECT AVG(earnings) FROM population').fetchone()[0]
def rounded(value):
    return None if value is None else round(value, 2)
answer = {
    'institution_rows': total, 'distinct_state': states,
    'numeric_earnings': numeric, 'unavailable_earnings': total - numeric,
    'earnings_summary': rounded(med), 'earnings_q1': rounded(q1), 'earnings_q3': rounded(q3),
    'population_rows': other, 'population_numeric': other_numeric,
    'state_coverage': [{'state': st, 'institution_rows': n, 'numeric_earnings': nu,
                        'unavailable_earnings': n - nu, 'earnings_summary': rounded(m)}
                       for st, n, nu, m in state_rows],
}
assert sum(r['institution_rows'] for r in answer['state_coverage']) == total
assert sum(r['numeric_earnings'] for r in answer['state_coverage']) == numeric
fingerprints = {
    'states_dc_only': {'field': 'institution_rows', 'correct': total, 'naive': restricted[0],
        'tol': 0, 'context': 'Apply a fifty-state-plus-DC whitelist to the nonprofit national population.'},
    'restricted_earnings': {'field': 'earnings_summary', 'correct': rounded(med),
        'naive': rounded(restricted[2]), 'tol': .01, 'context': 'Compute the median after excluding other jurisdictions.'},
    'numeric_equals_population': {'field': 'numeric_earnings', 'correct': numeric,
        'naive': total, 'tol': 0, 'context': 'Count nonnumeric outcomes as observed earnings.'},
    'nonprofit_mean': {'field': 'earnings_summary', 'correct': rounded(med),
        'naive': rounded(mean), 'tol': .01, 'context': 'Average institution medians instead of taking their median.'},
}
c.close()
print(json.dumps({'task_id': 'ipeds.g8f_ip-r1-12_near', 'answer': answer,
                  'fingerprints': fingerprints}, sort_keys=True, separators=(',', ':')))
