import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import duckdb,json
c=duckdb.connect(f'{_DATA_ROOT}/us_mortgage/output/duckdb/us_mortgage.duckdb',read_only=True)
r=c.execute('SELECT deal_name,loan_seq_num,tm_state,from_state FROM portfolio_loans').fetchall(); tr=[x for x in r if x[2] is not None or x[3] is not None]; mo=[x for x in r if x[2] is None and x[3] is None and x[1] is not None]; ds=[x for x in r if x[2] is None and x[3] is None and x[1] is None and x[0] is not None]
ans={'deal_summary_rows':len(ds),'loan_month_rows':len(mo),'transition_rows':len(tr),'populated_transition_state_rows':sum(x[2] is not None for x in tr),'total_feed_rows':len(r)}
print(json.dumps({'task_id':'us_mortgage.g11r_12','answer':ans,'fingerprints':{}},sort_keys=True,separators=(',',':')))
