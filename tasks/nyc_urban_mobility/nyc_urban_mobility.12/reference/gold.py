"""Realized pooled-service compensation, with passenger-time weighting."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from a9f_rebuild_support import connection, document, source, money, fingerprint, emit

doc = document('tlc_data_dictionaries/data_dictionary_trip_records_hvfhs.pdf')
assert 'Total time in seconds for passenger trip' in doc
assert 'not including tolls or tips and net of commission' in doc
assert 'share the vehicle with another passenger who booked' in doc
assert 'separately at any point during the trip' in doc
con = connection()
con.execute("""CREATE TEMP TABLE pooled_pay AS SELECT shared_request_flag, shared_match_flag, trip_time,
 cast(driver_pay AS DECIMAL(18,4)) AS pay,
 cast(base_passenger_fare AS DECIMAL(18,4)) AS fare,
 cast(tips AS DECIMAL(18,4)) AS tip,
 cast(tolls AS DECIMAL(18,4)) AS toll
 FROM read_parquet(?) WHERE trip_time > 0""",
 [source('datasets/trip_event/raw/fhvhv/fhvhv_tripdata_2025-01.parquet')])
n,pay,fare,seconds,gross,unweighted = con.execute("""SELECT count(*),sum(pay),sum(fare),sum(trip_time),
 sum(pay+tip+toll),avg(pay*3600.0/trip_time)
 FROM pooled_pay WHERE shared_match_flag='Y'""").fetchone()
request_pay = con.execute("SELECT sum(pay) FROM pooled_pay WHERE shared_request_flag='Y'").fetchone()[0]
unmatched = con.execute("SELECT sum(pay) FROM pooled_pay WHERE shared_request_flag='Y' AND shared_match_flag='N'").fetchone()[0]
cells = con.execute('SELECT shared_request_flag,shared_match_flag,count(*),sum(pay),sum(trip_time) FROM pooled_pay GROUP BY 1,2').fetchall()
assert n == sum(r[2] for r in cells if r[1]=='Y')
assert pay == sum(r[3] for r in cells if r[1]=='Y')
assert seconds == sum(r[4] for r in cells if r[1]=='Y')
hourly = round(float(pay)*3600/seconds,6)
answer = dict(pooled_trip_rows=n, net_compensation_usd=money(pay),
              passenger_fare_gap_usd=money(fare-pay), passenger_hours=round(seconds/3600,6),
              net_usd_per_hour=hourly, requested_unmatched_pay_usd=money(unmatched))
fps = {k:fingerprint(v, context='passenger hours' if k=='passenger_hours' else 'USD' if 'usd' in k else 'trips') for k,v in answer.items()}
fps['request_substitution'] = fingerprint(answer['net_compensation_usd'], money(request_pay), .01, 'USD')
fps['fare_substitution'] = fingerprint(answer['net_compensation_usd'], money(fare), .01, 'USD')
fps['tips_tolls_added'] = fingerprint(answer['net_compensation_usd'], money(gross), .01, 'USD')
fps['trip_rate_average'] = fingerprint(hourly,round(float(unweighted),6),.000001,'USD per passenger hour')
emit('nyc_urban_mobility.12',answer,fps,'agree:request/match cells reconcile realized-service counts, compensation and duration')
