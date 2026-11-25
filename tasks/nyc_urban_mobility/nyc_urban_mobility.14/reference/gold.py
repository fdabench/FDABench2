"""Separate the launch-month NYS and MTA ledgers and physical history."""
import re
import sys
from datetime import datetime
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from a9f_rebuild_support import connection, document, source, money, fingerprint, emit

yellow = document('tlc_data_dictionaries/data_dictionary_trip_records_yellow.pdf')
state = document('tlc_actions/congestion-surcharge.html')
assert 'Total amount collected in trip for NYS congestion surcharge' in yellow
assert 'New York State Department of Taxation and Finance' in state
start = re.search(r"Congestion Relief Zone starting (Jan\. \d+, \d+)",yellow).group(1)
launch = datetime.strptime(start,'%b. %d, %Y')
con = connection()
con.execute("""CREATE TEMP TABLE launch_ledger AS SELECT tpep_pickup_datetime AS pickup,
 cast(congestion_surcharge AS DECIMAL(18,4)) AS state_fee,
 cast(cbd_congestion_fee AS DECIMAL(18,4)) AS cbd_fee
 FROM read_parquet(?)""",[source('datasets/trip_event/raw/yellow/yellow_tripdata_2025-01.parquet')])
state_sum,cbd_sum,both,cbd_only,prelaunch,cbd_populated = con.execute("""SELECT sum(state_fee),sum(cbd_fee),
 count(*) FILTER (WHERE state_fee<>0 AND cbd_fee<>0),
 count(*) FILTER (WHERE cbd_fee<>0 AND (state_fee IS NULL OR state_fee=0)),
 count(*) FILTER (WHERE pickup < ? AND cbd_fee<>0),count(cbd_fee)
 FROM launch_ledger""",[launch]).fetchone()
paths = sorted(Path(source('datasets/trip_event/raw/yellow')).glob('yellow_tripdata_202[34]-*.parquet'))
missing = sum('cbd_congestion_fee' not in {r[0].lower() for r in con.execute('DESCRIBE SELECT * FROM read_parquet(?)',[str(p)]).fetchall()} for p in paths)
assert paths
signed = con.execute('SELECT sum(state_fee),sum(cbd_fee),count(*) FROM launch_ledger GROUP BY sign(cbd_fee) ORDER BY sign(cbd_fee)').fetchall()
assert sum(r[0] for r in signed if r[0] is not None)==state_sum
assert sum(r[1] for r in signed if r[1] is not None)==cbd_sum
nonzero = con.execute('SELECT count(*) FROM launch_ledger WHERE cbd_fee<>0').fetchone()[0]
assert nonzero == both+cbd_only
answer = dict(nys_surcharge_usd=money(state_sum),cbd_fee_usd=money(cbd_sum),
              both_charged_rows=both,cbd_without_nys_rows=cbd_only,
              prelaunch_nonzero_cbd_rows=prelaunch,historical_missing_cbd_files=missing)
fps = {k:fingerprint(v, context='USD' if k.endswith('usd') else 'files' if k.endswith('files') else 'rows') for k,v in answer.items()}
fps['merged_charge_total'] = fingerprint(answer['nys_surcharge_usd'],money(state_sum+cbd_sum),.01,'USD')
fps['nonnull_as_charged'] = fingerprint(both,con.execute('SELECT count(*) FROM launch_ledger WHERE state_fee IS NOT NULL AND cbd_fee IS NOT NULL').fetchone()[0])
fps['union_schema_as_history'] = fingerprint(missing, len(paths)-missing,0,'files')
fps['all_populated_as_prelaunch'] = fingerprint(prelaunch,cbd_populated)
emit('nyc_urban_mobility.14',answer,fps,'agree:sign partitions reconcile both ledgers; CBD nonzero rows partition by state-charge presence; physical schemas inspected')
