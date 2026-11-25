import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import duckdb,json
c=duckdb.connect(f"{_DATA_ROOT}/us_mortgage/output/duckdb/us_mortgage.duckdb",read_only=True)
r=c.execute("select count(*) filter(where tm_state is not null or from_state is not null),sum(try_cast(loan_count as bigint)) filter(where tm_state is not null or from_state is not null),count(*) from portfolio_loans where reporting_period='2025-12-01'").fetchone(); ans=dict(zip(['transition_rows','transition_loan_count','period_rows'],r))
print(json.dumps({"task_id":"us_mortgage.g11k_mtg-r1-13_t1","answer":ans,"fingerprints":{}},sort_keys=True,separators=(",",":")))
