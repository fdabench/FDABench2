import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import duckdb,json
c=duckdb.connect(f"{_DATA_ROOT}/us_mortgage/output/duckdb/us_mortgage.duckdb",read_only=True)
r=c.execute("select count(*),count(distinct complaint_id),count(*) filter(where complaint_id is null),count(*) filter(where complaint_id is not null)-count(distinct complaint_id) from events_complaints where company='JPMORGAN CHASE & CO.'").fetchone(); ans=dict(zip(['intake_rows','case_population','intake_reconciliation_exceptions','case_reconciliation_adjustment'],r))
fingerprints={
    "intake_rows":{"correct":1384,"naive":1384,"tol":0,"context":"intake rows"},
    "case_population":{"correct":1264,"naive":1384,"tol":0,"context":"identifiable cases"},
    "intake_reconciliation_exceptions":{"correct":36,"naive":0,"tol":0,"context":"missing id rows"},
    "case_reconciliation_adjustment":{"correct":84,"naive":0,"tol":0,"context":"repeated identifiable rows"},
}
print(json.dumps({"task_id":"us_mortgage.g11k_mtg-r2-12_t2","answer":ans,"fingerprints":fingerprints},sort_keys=True,separators=(",",":")))
