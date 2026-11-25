import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import duckdb

DB = f"{_DATA_ROOT}/us_mortgage/output/duckdb/us_mortgage.duckdb"
c = duckdb.connect(DB, read_only=True)
c.execute("SET threads = 1")
TASK_ID = 'us_mortgage.g11w_31'

query = """
 SELECT coalesce(b.derived_race, 'Unattributed') AS race, count(*) AS applications
 FROM {population} a LEFT JOIN dim_borrower_segment b USING (borrower_segment_id)
 GROUP BY 1 ORDER BY 1
"""
rows = c.execute(query.format(population='fact_hmda_applications')).fetchall()
leader = sorted(rows, key=lambda row: (-row[1], row[0]))[0]
answer = dict(race_counts=[dict(race=r, applications=n) for r,n in rows], largest_race=leader[0], largest_race_applications=leader[1], largest_race_share_pct=round(100*leader[1]/sum(n for r,n in rows),2))
replicas = '(SELECT base.borrower_segment_id FROM (SELECT application_id FROM fact_applications UNION ALL SELECT application_id FROM fact_hmda_applications UNION ALL SELECT application_id FROM origination_applications) stacked JOIN fact_hmda_applications base USING(application_id))'
wrong = c.execute(query.format(population=replicas)).fetchall()
naive = dict(largest_race_applications=max(n for r,n in wrong))
tolerances = dict(largest_race_share_pct=0.01)

fingerprints = {key: {"correct": value, "naive": naive.get(key), "tol": tolerances.get(key, 0), "context": key} for key, value in answer.items()}
print(json.dumps({"task_id": TASK_ID, "answer": answer, "fingerprints": fingerprints}, sort_keys=True, separators=(",", ":")))
