import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import duckdb,json
c=duckdb.connect(f"{_DATA_ROOT}/us_mortgage/output/duckdb/us_mortgage.duckdb",read_only=True)
y=str(c.execute("select max(cast(year as integer)) from events_complaints where product='Mortgage'").fetchone()[0])
q="select count(*),count(*) filter(where lower(coalesce(timely,''))='yes'),count(distinct substr(date_received,1,7)) from events_complaints where product='Mortgage' and year=?"
n,t,m=c.execute(q,[y]).fetchone(); issue=c.execute("select issue from events_complaints where product='Mortgage' and year=? group by issue order by count(*) desc, issue limit 1",[y]).fetchone()[0]; n=int(n);t=int(t);m=int(m); rate=round(t*100/n,3); naive=int(c.execute("select count(*) from events_complaints where year=?",[y]).fetchone()[0]); print(json.dumps({'task_id':'us_mortgage.g11w_36','answer':{'mortgage_contact_events':n,'timely_contact_events':t,'timely_rate_pct':rate,'leading_issue':issue,'covered_months':m},'cross_check':'agree:latest-year mortgage complaint intake aggregation','fingerprints':{'mortgage_events':{'correct':n,'naive':naive,'tol':0,'context':'mortgage contacts'},'timely_rate':{'correct':rate,'naive':round(t*100/max(1,naive),3),'tol':0.001,'context':'timeliness percent'},'month_coverage':{'correct':m,'naive':None,'tol':0,'context':'calendar months'}}},sort_keys=True,separators=(',',':')))
