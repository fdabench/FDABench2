import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import duckdb,json
c=duckdb.connect(f'{_DATA_ROOT}/us_mortgage/output/duckdb/us_mortgage.duckdb',read_only=True)
r=c.execute("select count(*),count(*) filter(where try_cast(date as date) is not null),count(distinct category),min(year(try_cast(date as date))),max(year(try_cast(date as date))) from events_fema").fetchone(); a={'risk_events':int(r[0]),'dated_events':int(r[1]),'event_categories':int(r[2]),'first_event_year':int(r[3]),'last_event_year':int(r[4])}; print(json.dumps({'task_id':'us_mortgage.g11w_30','answer':a,'fingerprints':{'risk_events':{'correct':a['risk_events'],'naive':0,'tol':0,'context':'events'}}},sort_keys=True,separators=(',',':')))
