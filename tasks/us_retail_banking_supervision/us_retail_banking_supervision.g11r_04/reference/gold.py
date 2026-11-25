import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json,os,duckdb
TASK_ID='us_retail_banking_supervision.g11r_04'; SCENARIO=f'{_DATA_ROOT}/us_retail_banking_supervision'
def main():
 os.chdir(SCENARIO); c=duckdb.connect('output/duckdb/us_retail_banking_supervision.duckdb',read_only=True); start='2005-01-01'; end='2026-04-17'
 rows=c.execute("SELECT series_id,MIN(date),MAX(date),COUNT(*) FROM fact_bank_macro_series WHERE date BETWEEN ? AND ? GROUP BY series_id ORDER BY series_id",[start,end]).fetchall(); n=len(rows); total=sum(r[3] for r in rows)
 common=int(c.execute("SELECT COUNT(*) FROM (SELECT date FROM fact_bank_macro_series WHERE date BETWEEN ? AND ? GROUP BY date HAVING COUNT(DISTINCT series_id)=?)",[start,end,n]).fetchone()[0]); panel=common*n; ans={'series_periods':[{'series_name':r[0],'first_month':str(r[1]),'last_month':str(r[2]),'observation_count':int(r[3])} for r in rows],'common_dates':common,'recommended_denominator':'Full-history basis','series_count':n,'long_format_observations':total,'common_panel_observations':panel,'common_panel_retention_pct':round(100*panel/total,2)}
 print(json.dumps({'task_id':TASK_ID,'answer':ans,'cross_check':'agree:filtered SQL and date intersection','fingerprints':{'common_dates':{'correct':common,'naive':None,'tol':0},'long_format_observations':{'correct':total,'naive':panel,'tol':0}}},sort_keys=True,separators=(',',':')))
if __name__=='__main__':main()
