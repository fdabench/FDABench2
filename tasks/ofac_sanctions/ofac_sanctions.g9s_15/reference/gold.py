import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json, duckdb
c = duckdb.connect(f'{_DATA_ROOT}/ofac_sanctions/output/duckdb/ofac_sanctions.duckdb', read_only=True)
rows = c.execute("select crosslist_id, list, on_ofac_sdn, match_strength from bridge_crosslist_entity where list='uk'").fetchall()
total = len(rows)
marked = sum(str(r[2]).lower() == 'true' for r in rows)
exact = sum(str(r[2]).lower() == 'true' and str(r[3]).lower() == 'exact' for r in rows)
pct = round(marked * 100.0 / total, 4)
answer = dict(bridge_rows=total, ofac_sdn_true_rows=marked, exact_match_rows=exact, true_match_pct=pct, join_key_rule='Comparison-supplied identifiers')
fp = {'confirmed_rows': {'correct':marked, 'naive':total, 'tol':0, 'context':'rows'}, 'confirmed_share': {'correct':pct, 'naive':100.0, 'tol':0.0001, 'context':'percent'}}
print(json.dumps({'task_id':'ofac_sanctions.g9s_15','answer':answer,'fingerprints':fp,'cross_check':'UK candidate rows and evidence strength evaluated within the bridge'},sort_keys=True,separators=(',',':')))
