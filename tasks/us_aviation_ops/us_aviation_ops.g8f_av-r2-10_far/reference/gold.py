#!/usr/bin/env python3
"""Keep registry aircraft as the grain through state and model reconciliation."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import duckdb
c=duckdb.connect(f'{_DATA_ROOT}/us_aviation_ops/output/duckdb/us_aviation_ops.duckdb',read_only=True)
c.execute('SET threads=1')
c.execute('CREATE TEMP TABLE state_codes AS SELECT DISTINCT state_abbr FROM xw_us_state_codes')
assert c.execute('SELECT count(*)=count(DISTINCT mfr_mdl_code) FROM dim_aircraft_model').fetchone()[0]
c.execute('''CREATE TEMP TABLE fleet AS SELECT r.n_number,r.registrant_state,
 m.mfr_mdl_code linked_model,m.cruising_speed_mph speed,m.snapshot_date,s.state_abbr
 FROM dim_aircraft_registry r LEFT JOIN dim_aircraft_model m USING(mfr_mdl_code)
 LEFT JOIN state_codes s ON r.registrant_state=s.state_abbr''')
n,states,linked,zero,usable,mean,allmean,snapshot=c.execute('''SELECT count(*),count(state_abbr),
 count(linked_model),count(*) FILTER(WHERE speed=0),count(*) FILTER(WHERE speed>0),
 avg(speed) FILTER(WHERE speed>0),avg(speed),max(snapshot_date) FROM fleet''').fetchone()
assert n==c.execute('SELECT count(*) FROM dim_aircraft_registry').fetchone()[0]
answer=dict(registry_rows=n,state_matched_rows=states,model_link_rows=linked,unavailable_speed_registry_rows=zero,
 usable_speed_registry_rows=usable,usable_speed_mean_mph=round(mean,4),unavailable_speed_share=round(zero/n,6),snapshot_date=str(snapshot))
modelmean=c.execute('SELECT avg(cruising_speed_mph) FILTER(WHERE cruising_speed_mph>0) FROM dim_aircraft_model').fetchone()[0]
fp={'usable_speed_registry_rows':{'correct':usable,'naive':linked,'tol':0,'context':'Linked models incorrectly treated as usable regardless of zero speed'},
 'usable_speed_mean_mph':{'correct':answer['usable_speed_mean_mph'],'naive':round(allmean,4),'tol':0,'context':'Registry-weighted mean with zero sentinels included'},
 'model_grain_mean':{'correct':answer['usable_speed_mean_mph'],'naive':round(modelmean,4),'tol':0,'context':'Positive model catalogue average substituted for aircraft-weighted fleet average'}}
print(json.dumps({'task_id':'us_aviation_ops.g8f_av-r2-10_far','answer':answer,'fingerprints':fp,
 'cross_check':'Left reconciliations preserve the registry census; model keys and state codes cannot multiply aircraft.'},sort_keys=True,separators=(',',':')))
