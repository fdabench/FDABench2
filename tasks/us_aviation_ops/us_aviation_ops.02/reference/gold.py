#!/usr/bin/env python3
"""Cancellation coverage with annual reconciliation and imputation ablation."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import duckdb
c=duckdb.connect(f'{_DATA_ROOT}/us_aviation_ops/output/duckdb/us_aviation_ops.duckdb',read_only=True)
c.execute('SET threads=4')
c.execute("""CREATE TEMP TABLE cancelled AS
 SELECT try_cast(Year AS INTEGER) y, try_cast(DepDelayMinutes AS DOUBLE) dep,
        try_cast(ArrDelayMinutes AS DOUBLE) arr FROM flight_event_bts_ontime
 WHERE try_cast(Year AS INTEGER) BETWEEN 2023 AND 2025 AND try_cast(Cancelled AS DOUBLE)=1""")
n,dn,an,observed,filled_dn,filled_an=c.execute("""SELECT count(*),count(*) FILTER(WHERE dep IS NULL),
 count(*) FILTER(WHERE arr IS NULL),count(dep),count(*) FILTER(WHERE coalesce(dep,0) IS NULL),
 count(*) FILTER(WHERE coalesce(arr,0) IS NULL) FROM cancelled""").fetchone()
annual=[{'year':y,'cancelled_rows':rows,'departure_observed_rows':obs}
 for y,rows,obs in c.execute('SELECT y,count(*),count(dep) FROM cancelled GROUP BY y ORDER BY y').fetchall()]
assert sum(x['cancelled_rows'] for x in annual)==n
assert sum(x['departure_observed_rows'] for x in annual)==observed
answer=dict(cancelled_flights=n,departure_delay_missing_share=round(dn/n,4),
 arrival_delay_missing_share=round(an/n,4),departure_observed_rows=observed,
 annual_cancellation_audit=annual,
 implication='Retain unavailable observations' if dn or an else 'Impute unavailable observations')
naive=dict(departure_delay_missing_share=round(filled_dn/n,4),arrival_delay_missing_share=round(filled_an/n,4),
 departure_observed_rows=c.execute('SELECT count(coalesce(dep,0)) FROM cancelled').fetchone()[0])
fp={k:{'correct':answer[k],'naive':v,'tol':0,'context':'Cancellation-only population; zero-imputation ablation'} for k,v in naive.items()}
print(json.dumps({'task_id':'us_aviation_ops.02','answer':answer,'fingerprints':fp,
 'cross_check':'Annual cancellation and departure-observation counts reconcile to direct totals.'},sort_keys=True,separators=(',',':')))
