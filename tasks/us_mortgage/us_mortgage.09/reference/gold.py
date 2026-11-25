import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb
os.chdir(f"{_DATA_ROOT}/us_mortgage")
con = duckdb.connect("output/duckdb/us_mortgage.duckdb", read_only=True)
con.execute("SET threads=1")

con.execute("CREATE TEMP VIEW scoped AS SELECT * FROM portfolio_loans WHERE deal_name IS NULL OR deal_name <> '25SPL2'")
labels = ['deal summaries','loan-month observations','transition observations','other']
rows = con.execute("""SELECT CASE WHEN tm_state IS NOT NULL OR from_state IS NOT NULL THEN 'transition observations'
 WHEN loan_seq_num IS NOT NULL THEN 'loan-month observations' WHEN deal_name IS NOT NULL THEN 'deal summaries' ELSE 'other' END, count(*) FROM scoped GROUP BY 1""").fetchall()
counts = dict(rows)
populations = [{'population':k,'row_count':counts.get(k,0)} for k in labels]
total, overlap, named = con.execute("""SELECT count(*), count(*) FILTER (WHERE deal_name IS NOT NULL AND (tm_state IS NOT NULL OR from_state IS NOT NULL)), count(*) FILTER (WHERE deal_name IS NOT NULL) FROM scoped""").fetchone()
raw = con.execute('SELECT tm_state, from_state, loan_seq_num, deal_name FROM scoped').fetchall()
check = dict.fromkeys(labels,0)
for tm,fr,loan,deal in raw:
 label = labels[2] if tm is not None or fr is not None else labels[1] if loan is not None else labels[0] if deal is not None else labels[3]
 check[label] += 1
assert all(check[p['population']]==p['row_count'] for p in populations)
assert sum(check.values()) == total
answer = {'populations':populations,'total_rows':total,'transition_name_overlap_rows':overlap,'population_reconciliation_rows':sum(check.values())}
wrong = [dict(p) for p in populations]; wrong[0]['row_count']=named; wrong[2]['row_count']-=overlap
naive = {'populations':wrong,'transition_name_overlap_rows':0}
cross_check = 'agree:SQL CASE and independent Python row classification'

fingerprints = {k: {"correct": v, "naive": naive.get(k), "tol": 0.000001 if isinstance(v, float) else 0, "context": k.replace("_", " ")} for k, v in answer.items()}
print(json.dumps({"task_id": "us_mortgage.09", "answer": answer, "cross_check": cross_check, "fingerprints": fingerprints}, sort_keys=True))
