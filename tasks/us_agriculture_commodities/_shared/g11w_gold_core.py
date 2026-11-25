import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import duckdb

DB = f"{_DATA_ROOT}/us_agriculture_commodities/output/duckdb/us_agriculture_commodities.duckdb"


def _one_series(state, commodity, date):
    con = duckdb.connect(DB, read_only=True)
    row = con.execute(
        """SELECT Value FROM fact_crop_progress_weekly
           WHERE state_name=? AND commodity_desc=? AND statisticcat_desc='PROGRESS'
             AND unit_desc='PCT PLANTED' AND week_ending=?""",
        [state, commodity, date],
    ).fetchone()
    series = con.execute(
        """SELECT Value FROM fact_crop_progress_weekly
           WHERE state_name=? AND commodity_desc=? AND statisticcat_desc='PROGRESS'
             AND unit_desc='PCT PLANTED' AND year=2024 ORDER BY week_ending""",
        [state, commodity],
    ).fetchall()
    con.close()
    assert row is not None and len(series) > 1
    value = float(row[0])
    values = [float(x[0]) for x in series]
    answer = {
        "stored_percentage_points": round(value, 1),
        "normalized_fraction": round(value / 100.0, 3),
        "annual_observation_count": len(values),
        "annual_min_percentage_points": round(min(values), 1),
        "annual_max_percentage_points": round(max(values), 1),
    }
    return {"answer": answer, "fingerprints": {
        "stored_percentage_points": {"correct": value, "naive": value * 100.0, "tol": 0.0, "context": "percentage-point scale"},
        "normalized_fraction": {"correct": value / 100.0, "naive": value, "tol": 0.0005, "context": "fraction conversion"},
        "annual_observation_count": {"correct": len(values), "naive": len(values), "tol": 0, "context": "weekly records"},
    }}


def task_10():
    return _one_series("IOWA", "SOYBEANS", "2024-04-14")

def _price_task(year, month):
    con=duckdb.connect(DB,read_only=True)
    rows=con.execute("""SELECT Value FROM fact_nass_annual_production WHERE commodity_desc='WHEAT' AND location_desc='IDAHO' AND year=? AND statisticcat_desc='PRICE RECEIVED' AND unit_desc='$ / BU' AND reference_period_desc=?""",[year,month]).fetchall(); con.close()
    vals=[float(r[0]) for r in rows if r[0] is not None]; total=len(rows); miss=total-len(vals); s=sum(vals); m=s/len(vals)
    ans={'commodity':'WHEAT','location':'IDAHO','year':year,'reference_period':month,'total_rows':total,'observed_rows':len(vals),'missing_rows':miss,'observed_value_sum':round(s,6),'observed_value_mean':round(m,6)}
    return {'answer':ans,'fingerprints':{'observed_value_mean':{'correct':m,'naive':s/total,'tol':0.0,'context':'NULL excluded'}}}
def task_07(): return _price_task(2023,'JAN')
def task_08(): return _price_task(2022,'FEB')
def task_09():
    con=duckdb.connect(DB,read_only=True)
    rows=con.execute("""SELECT location_desc,reference_period_desc,Value FROM fact_nass_annual_production WHERE commodity_desc='WHEAT' AND location_desc IN ('IDAHO','MONTANA') AND year=2023 AND statisticcat_desc='PRICE RECEIVED' AND unit_desc='$ / BU' AND reference_period_desc IN ('JAN','FEB','MAR','APR','MAY','JUN')""").fetchall(); con.close()
    vals=[float(r[2]) for r in rows if r[2] is not None]; s=sum(vals); total=len(rows)
    return {'answer':{'locations':['IDAHO','MONTANA'],'months':['JAN','FEB','MAR','APR','MAY','JUN'],'total_rows':total,'observed_rows':len(vals),'missing_rows':total-len(vals),'observed_value_sum':round(s,6),'observed_value_mean':round(s/len(vals),6),'zero_filled_mean':round(s/total,6)},'fingerprints':{'zero_filled_mean':{'correct':s/total,'naive':s/len(vals),'tol':0.0,'context':'missing as zero'}}}


def task_11():
    return _one_series("ILLINOIS", "CORN", "2024-05-19")


def task_12():
    con = duckdb.connect(DB, read_only=True)
    rows = con.execute(
        """SELECT unit_desc, Value FROM fact_crop_progress_weekly
           WHERE state_name='IOWA' AND commodity_desc='CORN' AND statisticcat_desc='PROGRESS'
             AND week_ending=DATE '2024-05-19'
             AND unit_desc IN ('PCT PLANTED','PCT EMERGED') ORDER BY unit_desc"""
    ).fetchall()
    con.close()
    assert len(rows) == 2
    vals = {unit: float(value) for unit, value in rows}
    mean_points = sum(vals.values()) / len(vals)
    answer = {
        "planted_percentage_points": round(vals["PCT PLANTED"], 1),
        "emerged_percentage_points": round(vals["PCT EMERGED"], 1),
        "planting_emergence_gap_points": round(vals["PCT PLANTED"] - vals["PCT EMERGED"], 1),
        "mean_progress_percentage_points": round(mean_points, 1),
        "mean_progress_fraction": round(mean_points / 100.0, 3),
        "measures_reported": len(vals),
    }
    return {"answer": answer, "fingerprints": {
        "mean_progress_percentage_points": {"correct": mean_points, "naive": mean_points * 100.0, "tol": 0.0, "context": "percentage-point scale"},
        "mean_progress_fraction": {"correct": mean_points / 100.0, "naive": mean_points, "tol": 0.0005, "context": "fraction conversion"},
    }}


def emit(task_id, payload):
    import json
    print(json.dumps({"task_id": task_id, "answer": payload["answer"], "fingerprints": payload["fingerprints"]}, sort_keys=True))

def task_r04():
    con=duckdb.connect(DB,read_only=True)
    rows=con.execute("select domain_desc,domaincat_desc,Value from fact_nass_annual_production where commodity_desc='CORN' and location_desc='ILLINOIS' and year=2022 and statisticcat_desc='AREA PLANTED' and unit_desc='PCT BY SIZE GROUP' and reference_period_desc='YEAR' order by domain_desc,domaincat_desc").fetchall(); con.close()
    from collections import defaultdict
    g=defaultdict(list)
    for d,cat,v in rows:g[str(d)].append((str(cat),float(v)))
    ans={'domain_category_highlights':[{'domain':d,'category':cat,'percentage':v} for d in sorted(g) for cat,v in g[d]],'highest_percentage_by_domain':[{'domain':d,'percentage':max(v for _,v in g[d])} for d in sorted(g)],'domain_count':len(g),'source_row_count':len(rows),'unit':'PCT BY SIZE GROUP'}
    return {'answer':ans,'fingerprints':{'strata_sum_check':{'correct':sum(v for x in g.values() for _,v in x),'naive':max(v for x in g.values() for _,v in x),'tol':0,'context':'domain strata sum'},'domain_count':{'correct':len(g),'naive':1,'tol':0,'context':'domains'}}}
def task_r_price(state,month):
    return _price_task(2023,month) if state=='IDAHO' else _price_task(2023,month)
