"""Texas year-end issue reconciliation with revisions kept separate from visits."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
from decimal import Decimal
from pathlib import Path
import duckdb
ROOT=Path(f'{_DATA_ROOT}/us_respiratory_surveillance')
c=duckdb.connect(str(ROOT/'output/duckdb/us_respiratory_surveillance.duckdb'),read_only=True)
c.execute('SET threads=1')
rows=c.sql("""SELECT issue,age_group_code,cast(num_ili AS BIGINT),cast(num_patients AS BIGINT),ili
 FROM fact_ili_weekly WHERE state_code='48' AND mmwr_year='2025' AND mmwr_week='53'
 ORDER BY cast(issue AS INTEGER),age_group_code""").fetchall()
assert len(rows)==len({r[:2] for r in rows})
latest=max(int(r[0]) for r in rows)
current=[r for r in rows if int(r[0])==latest]
by_age=[]
for age in sorted({r[1] for r in rows}):
    history=[r for r in rows if r[1]==age]
    first,last=history[0],history[-1]
    by_age.append({'age_label':age,'first_ili_percent':float(Decimal(first[4])),
                   'latest_ili_percent':float(Decimal(last[4])),
                   'change_pp':float(Decimal(last[4])-Decimal(first[4]))})
answer={'latest_issue':str(latest),'all_issue_rows':len(rows),'latest_issue_rows':len(current),
 'ili_visits':sum(r[2] for r in current),'patient_visits':sum(r[3] for r in current),'by_age':by_age}
sql=c.sql("""SELECT count(*),sum(cast(num_ili AS BIGINT)),sum(cast(num_patients AS BIGINT))
 FROM fact_ili_weekly WHERE state_code='48' AND mmwr_year='2025' AND mmwr_week='53'
 AND cast(issue AS INTEGER)=(SELECT max(cast(issue AS INTEGER)) FROM fact_ili_weekly
 WHERE state_code='48' AND mmwr_year='2025' AND mmwr_week='53')""").fetchone()
assert sql==(len(current),answer['ili_visits'],answer['patient_visits'])
first_issue=min(int(r[0]) for r in rows)
fingerprints={
 'historical_visits_pooled':{'field':'patient_visits','correct':answer['patient_visits'],'naive':sum(r[3] for r in rows),'tol':0},
 'historical_ili_pooled':{'field':'ili_visits','correct':answer['ili_visits'],'naive':sum(r[2] for r in rows),'tol':0},
 'history_discarded':{'field':'all_issue_rows','correct':len(rows),'naive':len(current),'tol':0},
 'first_release_retained':{'field':'ili_visits','correct':answer['ili_visits'],'naive':sum(r[2] for r in rows if int(r[0])==first_issue),'tol':0}}
print(json.dumps({'task_id':Path(__file__).parents[1].name,'answer':answer,'fingerprints':fingerprints,
 'cross_check':'Issue-age keys unique; selected-issue totals agree with independent SQL aggregate'},sort_keys=True,separators=(',',':')))
