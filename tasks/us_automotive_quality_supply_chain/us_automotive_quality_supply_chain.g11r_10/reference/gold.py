"""Reconcile the BMW portfolio from native jurisdictional campaign records."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
from collections import defaultdict
from decimal import Decimal

import duckdb


def main():
    root = f'{_DATA_ROOT}/us_automotive_quality_supply_chain'
    os.chdir(root)
    con = duckdb.connect(root + '/output/duckdb/us_automotive_quality_supply_chain.duckdb', read_only=True)
    links = con.execute("""
        SELECT nhtsa_campaign_number, tc_recall_number, match_strength, match_how
        FROM bridge_recall_crossjurisdiction WHERE upper(trim(make)) = 'BMW'
        ORDER BY crossjur_id, match_key
    """).fetchall()
    con.execute("""CREATE TEMP VIEW portfolio AS
        SELECT * FROM bridge_recall_crossjurisdiction WHERE upper(trim(make)) = 'BMW'""")
    native = {}
    for side, table, key, units in [
        ('us', 'fact_recall_campaign', 'nhtsa_campaign_number', 'potential_units_affected'),
        ('ca', 'fact_recall_campaign_ca', 'tc_recall_number', 'units_affected'),
    ]:
        rows = con.execute(f"""SELECT {key}, {units} FROM {table}
            WHERE {key} IN (SELECT {key} FROM portfolio) ORDER BY {key}, {units}""").fetchall()
        grouped = defaultdict(set)
        for campaign, value in rows:
            grouped[campaign].add(int(Decimal(value.replace(',', '').strip())))
        assert all(len(values) == 1 for values in grouped.values()), 'Native campaign values conflict'
        native[side] = {key: next(iter(values)) for key, values in grouped.items()}
        count, total = con.execute(f"""SELECT count(*), sum(units) FROM (
            SELECT {key}, max(try_cast(replace({units}, ',', '') AS BIGINT)) units
            FROM {table} WHERE {key} IN (SELECT {key} FROM portfolio) GROUP BY {key})""").fetchone()
        assert (count, total) == (len(native[side]), sum(native[side].values()))
    us, ca = native['us'], native['ca']
    assert set(us) == {row[0] for row in links}
    assert set(ca) == {row[1] for row in links}
    unresolved = sum(str(strength).lower() != 'confirmed' for _, _, strength, _ in links)
    decisions = ('Combined estimate supported', 'Separate estimates required')
    answer = {
        'us_campaigns': len(us),
        'canadian_campaigns': len(ca),
        'us_affected_units': sum(us.values()),
        'canadian_affected_units': sum(ca.values()),
        'canadian_minus_us_units': sum(ca.values()) - sum(us.values()),
        'reserve_recommendation': decisions[bool(unresolved)],
    }
    proxy = defaultdict(set)
    for uid, cid, _, _ in links:
        proxy[cid].add(us[uid])
    proxy_total = sum(max(values) for values in proxy.values())
    naive = {
        'us_bridge_multiplication': ('us_affected_units', sum(us[uid] for uid, _, _, _ in links)),
        'canadian_us_proxy': ('canadian_affected_units', proxy_total),
        'proxy_exposure_gap': ('canadian_minus_us_units', proxy_total - sum(us.values())),
        'candidate_identity_assumed': ('reserve_recommendation', decisions[0]),
    }
    fingerprints = {tag: {'field': field, 'correct': answer[field], 'naive': value, 'tol': 0}
                    for tag, (field, value) in naive.items()}
    assert all(f['correct'] != f['naive'] for f in fingerprints.values())
    con.close()
    print(json.dumps({'task_id': 'us_automotive_quality_supply_chain.g11r_10',
                      'answer': answer, 'fingerprints': fingerprints,
                      'cross_check': 'Native campaign SQL aggregation agrees with independent Decimal parsing and keyed sets.'},
                     sort_keys=True, separators=(',', ':')))


if __name__ == '__main__':
    main()
