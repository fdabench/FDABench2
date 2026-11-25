import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb
os.chdir(f"{_DATA_ROOT}/us_mortgage")
con = duckdb.connect("output/duckdb/us_mortgage.duckdb", read_only=True)
con.execute("SET threads=1")

joined="""FROM fact_hmda_applications f JOIN dim_property p USING(property_id) JOIN dim_loan_features l USING(loan_feature_id) WHERE f.activity_year='2024'"""
pred=""" AND p.occupancy_type='1' AND p.total_units='1' AND l.lien_status='1' AND l.business_or_commercial_purpose='2' AND l.open_end_line_of_credit='2'"""
n=con.execute('SELECT count(*) '+joined+pred).fetchone()[0]
check=con.execute("""SELECT count(*) FROM fact_hmda_applications WHERE activity_year='2024' AND property_id IN (SELECT property_id FROM dim_property WHERE occupancy_type='1' AND total_units='1') AND loan_feature_id IN (SELECT loan_feature_id FROM dim_loan_features WHERE lien_status='1' AND business_or_commercial_purpose='2' AND open_end_line_of_credit='2')""").fetchone()[0]
assert n==check
codes=con.execute('SELECT DISTINCT p.occupancy_type,p.total_units,l.lien_status,l.business_or_commercial_purpose,l.open_end_line_of_credit '+joined+pred).fetchall()
assert len(codes)==1
maps=[{'1':'principal residence','2':'second residence','3':'investment property'},{'1':'one unit','2':'two units'},{'1':'first lien','2':'subordinate lien'},{'1':'business purpose','2':'consumer purpose'},{'1':'open end','2':'closed end'}]
answer={'segment_count':n,**dict(zip(['occupancy_scope','unit_scope','lien_scope','consumer_scope','open_end_scope'],[m[c] for m,c in zip(maps,codes[0])]))}
naive={'segment_count':con.execute('SELECT count(*) '+joined+pred.replace(" AND l.business_or_commercial_purpose='2'",'')).fetchone()[0]}
cross_check='agree:dimension joins and independent dimension-key semi-joins'

fingerprints = {k: {"correct": v, "naive": naive.get(k), "tol": 0.000001 if isinstance(v, float) else 0, "context": k.replace("_", " ")} for k, v in answer.items()}
print(json.dumps({"task_id": "us_mortgage.16", "answer": answer, "cross_check": cross_check, "fingerprints": fingerprints}, sort_keys=True))
