"""Closed-case KPI release audit; every count comes from the complaint feed."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
from collections import Counter
import duckdb

TASK_ID = 'us_retail_banking_supervision.07'
DATA = f'{_DATA_ROOT}/us_retail_banking_supervision'


def main():
    os.chdir(DATA)
    con = duckdb.connect('output/duckdb/us_retail_banking_supervision.duckdb', read_only=True)
    con.execute('''CREATE TEMP VIEW cohort AS
        SELECT trim("Company response to consumer") AS response,
               upper(trim("Consumer disputed?")) AS disputed,
               upper(trim("Timely response?")) AS timely
        FROM cfpb_complaints
        WHERE try_cast("Date received" AS DATE) >= DATE '2025-01-01'
          AND try_cast("Date received" AS DATE) < DATE '2026-01-01'
          AND "Product" = 'Credit card' ''')
    total, closed, eligible, timely_yes, timely_known = con.execute('''
        SELECT count(*), count(*) FILTER (WHERE starts_with(response, 'Closed')),
          count(*) FILTER (WHERE starts_with(response, 'Closed') AND disputed IN ('YES','NO')),
          count(*) FILTER (WHERE starts_with(response, 'Closed') AND timely = 'YES'),
          count(*) FILTER (WHERE starts_with(response, 'Closed') AND timely IN ('YES','NO'))
        FROM cohort''').fetchone()
    assert timely_known == closed, 'closed-case timeliness needs a missing-response policy'
    groups = con.execute('SELECT response, disputed, timely, count(*) FROM cohort GROUP BY ALL').fetchall()
    census = Counter()
    for response, disputed, timely, n in groups:
        census['all'] += n
        if response and response.startswith('Closed'):
            census['closed'] += n
            census['eligible'] += n if disputed in {'YES', 'NO'} else 0
            census['timely'] += n if timely == 'YES' else 0
    assert (total, closed, eligible, timely_yes) == tuple(census[k] for k in ['all','closed','eligible','timely'])
    assert sum(n for _, _, _, n in groups) == total
    decision = ('Rate supportable' if eligible else 'Rate not supportable')
    answer = {
        'cohort_rows': total, 'closed_rows': closed, 'eligible_dispute_rows': eligible,
        'timely_closed_rows': timely_yes,
        'timely_closed_pct': round(timely_yes / timely_known * 100, 6),
        'dispute_release_decision': decision,
    }
    coerced_eligible = con.execute('''SELECT count(*) FROM cohort
        WHERE starts_with(response,'Closed') AND disputed IN ('YES','NO','N/A')''').fetchone()[0]
    all_yes, all_known = con.execute("SELECT count(*) FILTER(WHERE timely='YES'), count(*) FILTER(WHERE timely IN ('YES','NO')) FROM cohort").fetchone()
    fingerprints = {
        'eligible_dispute_rows': {'correct': eligible, 'naive': coerced_eligible, 'tol': 0},
        'closed_rows': {'correct': closed, 'naive': total, 'tol': 0},
        'timely_closed_pct': {'correct': answer['timely_closed_pct'], 'naive': round(all_yes / all_known * 100, 6), 'tol': 0.000001},
        'dispute_release_decision': {'correct': decision, 'naive': ('Rate supportable' if coerced_eligible else 'Rate not supportable')},
    }
    aliases = {}
    for name, fp in fingerprints.items():
        fp['field'] = aliases.get(name, name)
    assert all(v['correct'] != v['naive'] for v in fingerprints.values())
    print(json.dumps({'task_id': TASK_ID, 'answer': answer, 'fingerprints': fingerprints,
                      'cross_check': 'agree:conditional SQL aggregates and independent grouped-response census'}, sort_keys=True))


if __name__ == '__main__':
    main()
