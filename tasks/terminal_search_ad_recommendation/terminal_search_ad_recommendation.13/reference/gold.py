import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
from collections import Counter
from fractions import Fraction
import duckdb

SCENARIO = f'{_DATA_ROOT}/terminal_search_ad_recommendation'
TASK_ID = 'terminal_search_ad_recommendation.13'
BUDGET = 10000


def allocate(counts):
    total = sum(counts.values())
    quotas = {name: Fraction(BUDGET * n, total) for name, n in counts.items()}
    placements = {name: int(q) for name, q in quotas.items()}
    remaining = BUDGET - sum(placements.values())
    order = sorted(quotas, key=lambda name: (-(quotas[name] - placements[name]), name))
    for name in order[:remaining]:
        placements[name] += 1
    largest = min(placements, key=lambda name: (-placements[name], name))
    return {
        'branch_allocations': [{'branch': name, 'placements': placements[name]} for name in sorted(placements)],
        'largest_branch': largest,
        'largest_allocation': placements[largest],
        'largest_share': round(placements[largest] / BUDGET, 5),
    }


def main():
    con = duckdb.connect(f'{SCENARIO}/output/duckdb/terminal_search_ad_recommendation.duckdb', read_only=True)
    rows = con.execute('SELECT unique_id, parent_id, tier_1, tier_2 FROM audience_taxonomy_iab_audience_taxonomy').fetchall()
    parents = {parent for _, parent, _, _ in rows if parent is not None}
    candidates = [(uid, branch.strip()) for uid, _, family, branch in rows
                  if family and family.strip().rstrip('*') == 'Purchase Intent' and branch]
    counts = Counter(branch for uid, branch in candidates if uid not in parents)
    answer = allocate(counts)
    naive = allocate(Counter(branch for _, branch in candidates))
    direct = dict(con.execute("""
        SELECT trim(n.tier_2), count(*) FROM audience_taxonomy_iab_audience_taxonomy n
        WHERE rtrim(trim(n.tier_1), '*') = 'Purchase Intent' AND n.tier_2 IS NOT NULL
          AND NOT EXISTS (SELECT 1 FROM audience_taxonomy_iab_audience_taxonomy p WHERE p.parent_id=n.unique_id)
        GROUP BY 1
    """).fetchall())
    assert direct == counts
    assert sum(row['placements'] for row in answer['branch_allocations']) == BUDGET
    assert answer['branch_allocations'] != naive['branch_allocations']
    fingerprints = {key: {'correct': answer[key], 'naive': naive[key], 'tol': 0}
                    for key in ('largest_allocation', 'largest_share')}
    assert all(v['correct'] != v['naive'] for v in fingerprints.values())
    print(json.dumps({'task_id': TASK_ID, 'answer': answer, 'fingerprints': fingerprints,
                      'cross_check': 'agree:Python branch population vs independent SQL aggregation; allocation conserves pilot budget'}, sort_keys=True))


if __name__ == '__main__':
    main()
