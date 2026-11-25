"""Prioritize regional-issuer outreach using complaint workload per issuer."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
from collections import defaultdict
from fractions import Fraction
import duckdb

TASK_ID = 'us_retail_banking_supervision.22'
DATA = f'{_DATA_ROOT}/us_retail_banking_supervision'


def main():
    os.chdir(DATA)
    con = duckdb.connect('output/duckdb/us_retail_banking_supervision.duckdb', read_only=True)
    con.execute('''CREATE TEMP VIEW regional AS
        SELECT trim("Institution Name") issuer, "State (Multiple)" states
        FROM fact_cc_terms_survey
        WHERE try_cast("Report Date" AS DATE) =
              (SELECT max(try_cast("Report Date" AS DATE)) FROM fact_cc_terms_survey)
          AND "Availability of Credit Card Plan" = 'Regional' ''')
    con.execute('''CREATE TEMP VIEW complaints AS
        SELECT upper(trim("State")) state, count(*) n
        FROM cfpb_complaints
        WHERE try_cast("Date received" AS DATE) >= DATE '2025-01-01'
          AND try_cast("Date received" AS DATE) < DATE '2026-01-01'
          AND "Product" = 'Credit card' AND "Issue" = 'Fees or interest'
        GROUP BY 1''')
    sql = '''WITH bridge AS (
        SELECT DISTINCT issuer, upper(trim(u.state)) state
        FROM regional, unnest(string_split(states, ';')) u(state)
        WHERE trim(u.state) <> ''
      ), denominator AS (
        SELECT b.state, count(DISTINCT issuer) issuers, list(DISTINCT issuer ORDER BY issuer) roster
        FROM bridge b JOIN dim_geography_state g ON b.state = g.state_code
        GROUP BY b.state HAVING count(DISTINCT issuer) >= 2
      ) SELECT d.state, c.n, d.issuers, c.n::DOUBLE / d.issuers pressure, d.roster
        FROM denominator d JOIN complaints c ON c.state = d.state
        ORDER BY pressure DESC, d.state ASC'''
    ranking = con.execute(sql).fetchall()
    covered_states = int(con.execute('''SELECT count(DISTINCT upper(trim(u.unnest)))
        FROM regional, unnest(string_split(states, ';')) u
        JOIN dim_geography_state g ON upper(trim(u.unnest)) = g.state_code
        WHERE trim(u.unnest) <> '' ''').fetchone()[0])
    states = {r[0] for r in con.execute('SELECT state_code FROM dim_geography_state').fetchall()}
    complaint_counts = dict(con.execute('SELECT state,n FROM complaints').fetchall())
    raw = con.execute('SELECT issuer,states FROM regional').fetchall()

    def rank(mode):
        membership = defaultdict(set)
        for row_no, (issuer, cell) in enumerate(raw):
            tokens = (cell or '').split(';')
            if mode == 'first_state':
                tokens = tokens[:1]
            for token in tokens:
                state = token.strip().upper()
                if state in states:
                    membership[state].add(row_no if mode == 'product_rows' else issuer)
        return sorted([(s, complaint_counts[s], len(v), sorted(v))
                       for s, v in membership.items() if len(v) >= 2 and s in complaint_counts],
                      key=lambda r: (-Fraction(r[1], r[2]), r[0]))

    independent = rank('correct')
    assert [(s, n, d, names) for s, n, d, _, names in ranking] == independent

    def output(row):
        state, n, denominator, names = row
        return {'priority_state': state, 'fee_complaints': n, 'regional_issuers': denominator,
                'covered_states': covered_states,
                'complaints_per_issuer': round(n / denominator, 6), 'outreach_issuers': names}

    answer = output(independent[0])
    naive = output(rank('first_state')[0])
    plan_naive = rank('product_rows')[0]
    fingerprints = {
        'priority_state': {'correct': answer['priority_state'], 'naive': naive['priority_state']},
        'fee_complaints': {'correct': answer['fee_complaints'], 'naive': naive['fee_complaints'], 'tol': 0},
        'complaints_per_issuer': {'correct': answer['complaints_per_issuer'], 'naive': naive['complaints_per_issuer'], 'tol': 0.000001},
        'regional_issuers': {'correct': answer['regional_issuers'], 'naive': plan_naive[2], 'tol': 0},
        'outreach_issuers': {'correct': answer['outreach_issuers'], 'naive': naive['outreach_issuers']},
        'product_weighted_pressure': {'correct': answer['complaints_per_issuer'], 'naive': round(plan_naive[1] / plan_naive[2], 6), 'tol': 0.000001},
    }
    aliases = {'product_weighted_pressure': 'complaints_per_issuer'}
    for name, fp in fingerprints.items():
        fp['field'] = aliases.get(name, name)
    assert all(v['correct'] != v['naive'] for v in fingerprints.values())
    print(json.dumps({'task_id': TASK_ID, 'answer': answer, 'fingerprints': fingerprints,
                      'cross_check': 'agree:SQL issuer bridge and independent Python sets with rational ranking'}, sort_keys=True))


if __name__ == '__main__':
    main()
