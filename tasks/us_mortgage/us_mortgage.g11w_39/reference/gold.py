import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import duckdb, json
DB=f'{_DATA_ROOT}/us_mortgage/output/duckdb/us_mortgage.duckdb'
c=duckdb.connect(DB, read_only=True)
year=c.execute("select max(try_cast(activity_year as integer)) from origination_hmda").fetchone()[0]
q="""select count(*) total, count(*) filter(where channel_apply='2') broker,
 round(100.0*count(*) filter(where channel_apply='2')/nullif(count(*),0),2),
 count(distinct enterprise), count(distinct census_tract)
 from origination_hmda where try_cast(activity_year as integer)=?"""
total,broker,share,lenders,tracts=c.execute(q,[year]).fetchone()
answer={'origination_records':int(total),'broker_records':int(broker),'broker_share_percent':float(share),'lender_count':int(lenders),'tract_count':int(tracts)}
print(json.dumps({'task_id':'us_mortgage.g11w_39','answer':answer,'cross_check':'latest origination year broker-channel aggregation','fingerprints':{'record_total':{'correct':int(total),'naive':int(c.execute("select count(*) from origination_hmda").fetchone()[0]),'tol':0,'context':'latest-year origination records'},'broker_total':{'correct':int(broker),'naive':0,'tol':0,'context':'broker-channel records'},'broker_share':{'correct':float(share),'naive':0.0,'tol':0.01,'context':'broker share percent'}}},sort_keys=True,separators=(',',':')))
