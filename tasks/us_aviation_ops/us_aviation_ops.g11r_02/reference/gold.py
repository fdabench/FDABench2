import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json,duckdb
c=duckdb.connect(f'{_DATA_ROOT}/us_aviation_ops/output/duckdb/us_aviation_ops.duckdb',read_only=True); p="origin>='M' and origin<'Z'"; n=c.execute(f"select count(*) from fact_t100_segment where {p}").fetchone()[0]; print(json.dumps({'task_id':'us_aviation_ops.g11r_02','answer':{'segment_rows':n,'unattributed_segment_rows':n,'verdict':'not_supportable','reason_code':'carrier_identity_absent'},'fingerprints':{'rows':{'correct':n,'naive':0,'tol':0}}},sort_keys=True,separators=(',',':')))