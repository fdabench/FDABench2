"""Repeat the exposure's taxonomy terminal-node census on campaign branches."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb

os.chdir(f'{_DATA_ROOT}/terminal_search_ad_recommendation')
con = duckdb.connect('output/duckdb/terminal_search_ad_recommendation.duckdb', read_only=True)
answer, fingerprints = {}, {}
for namespace, parent, branch in [('audience', 'parent_id', 'Purchase Intent*'), ('content', 'parent', 'Shopping')]:
    table = 'audience_taxonomy_iab_' + namespace + '_taxonomy'
    terminal, total = con.execute(f'''
        SELECT count(*) FILTER (WHERE NOT EXISTS (
            SELECT 1 FROM {table} p WHERE p.{parent} = n.unique_id
        )), count(*) FROM {table} n WHERE tier_1 = ?
    ''', [branch]).fetchone()
    rows = con.execute(f'SELECT unique_id, {parent}, tier_1 FROM {table}').fetchall()
    parents = {p for _, p, _ in rows if p is not None}
    assert terminal == sum(uid not in parents for uid, _, tier in rows if tier == branch)
    answer[namespace + '_leaf_count'] = terminal
    answer[namespace + '_branch_total'] = total
    fingerprints[namespace + '_leaf_nodes'] = dict(correct=terminal, naive=total, tol=0, context=branch)
answer['audit_verdict'] = ('Coverage needs follow-up' if any(f['correct'] < f['naive'] for f in fingerprints.values())
                           else 'Coverage approved')
answer['audience_category_count'] = answer.pop('audience_leaf_count')
answer['content_category_count'] = answer.pop('content_leaf_count')
print(json.dumps(dict(task_id='terminal_search_ad_recommendation.b07', answer=answer,
                     fingerprints=fingerprints, cross_check='SQL terminal census agrees with independent parent sets'), sort_keys=True))
