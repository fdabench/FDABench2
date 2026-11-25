"""Rank make-level campaign workload while preserving unlisted makes."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
from collections import defaultdict

import duckdb


def summarize(pairs):
    by_make = defaultdict(set)
    for make, campaign in pairs:
        by_make[make].add(campaign)
    ranked = sorted(by_make, key=lambda name: (-len(by_make[name]), name))
    leaders = ranked[:5]
    assignments = sum(len(campaigns) for campaigns in by_make.values())
    return {
        'priority_makes': leaders,
        'represented_makes': len(by_make),
        'campaign_assignments': assignments,
        'priority_campaign_assignments': sum(len(by_make[make]) for make in leaders),
        'priority_workload_share_pct': round(sum(len(by_make[make]) for make in leaders) / assignments * 100, 3),
    }


def main():
    root = f'{_DATA_ROOT}/us_automotive_quality_supply_chain'
    os.chdir(root)
    con = duckdb.connect(root + '/output/duckdb/us_automotive_quality_supply_chain.duckdb', read_only=True)
    lookup_rows = con.execute('SELECT make_name FROM dim_make ORDER BY make_name').fetchall()
    lookup = {name.strip().upper(): name.strip().upper() for (name,) in lookup_rows}
    assert len(lookup) == len(lookup_rows)
    rows = con.execute("""SELECT make, nhtsa_campaign_number FROM fact_recall_campaign
        WHERE nhtsa_campaign_number LIKE '24%' ORDER BY make, nhtsa_campaign_number""").fetchall()
    pairs = {(lookup.get(make.strip().upper(), make.strip().upper()), campaign) for make, campaign in rows}
    answer = summarize(pairs)
    sql = con.execute("""WITH assignments AS (
        SELECT DISTINCT coalesce(upper(trim(d.make_name)), upper(trim(r.make))) make,
            r.nhtsa_campaign_number campaign
        FROM fact_recall_campaign r LEFT JOIN dim_make d
          ON upper(trim(r.make)) = upper(trim(d.make_name))
        WHERE r.nhtsa_campaign_number LIKE '24%')
        SELECT make, count(*) FROM assignments GROUP BY make ORDER BY count(*) DESC, make""").fetchall()
    assert answer['priority_makes'] == [make for make, _ in sql[:5]]
    assert answer['represented_makes'] == len(sql)
    assert answer['campaign_assignments'] == sum(count for _, count in sql)
    assert answer['priority_campaign_assignments'] == sum(count for _, count in sql[:5])
    inner = summarize({(lookup[make.strip().upper()], campaign) for make, campaign in rows
                       if make.strip().upper() in lookup})
    bucket = summarize({(lookup.get(make.strip().upper(), 'UNMAPPED'), campaign) for make, campaign in rows})
    fingerprints = {}
    for method, result in [('sampled_lookup_inner_join', inner), ('unmatched_make_bucket', bucket)]:
        for field, value in result.items():
            if value != answer[field]:
                fingerprints[method + '.' + field] = {
                    'field': field, 'correct': answer[field], 'naive': value, 'tol': 0}
    assert inner['priority_makes'] != answer['priority_makes']
    assert bucket['priority_makes'] != answer['priority_makes']
    con.close()
    print(json.dumps({'task_id': 'us_automotive_quality_supply_chain.g11r_11',
                      'answer': answer, 'fingerprints': fingerprints,
                      'cross_check': 'SQL left-join ranking agrees with independent Python normalized campaign sets.'},
                     sort_keys=True, separators=(',', ':')))


if __name__ == '__main__':
    main()
