import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import duckdb, os, json, datetime as dt
os.chdir(f'{_DATA_ROOT}/terminal_search_ad_recommendation')
con=duckdb.connect('output/duckdb/terminal_search_ad_recommendation.duckdb',read_only=True); con.execute("SET TimeZone='UTC'")
rows=con.execute("SELECT CAST(timestamp AS BIGINT) ts FROM content_interaction_movielens_small WHERE rating IS NOT NULL AND timestamp IS NOT NULL").fetchall()
def year(ts): return dt.datetime.fromtimestamp(ts,tz=dt.timezone.utc).year
total=len(rows); early=sum(year(r[0])<2000 for r in rows); modern=sum(year(r[0])>=2015 for r in rows)
answer={'early_rating_count':early,'modern_rating_count':modern,'early_rating_share':round(early/total,6),'modern_rating_share':round(modern/total,6),'total_rating_count':total}
naive=lambda ts: dt.datetime.fromtimestamp(ts//1000,tz=dt.timezone.utc).year
fingerprints={'early_rating_count':{'correct':early,'naive':sum(naive(r[0])<2000 for r in rows),'tol':0,'context':'ratings'},'modern_rating_count':{'correct':modern,'naive':sum(naive(r[0])>=2015 for r in rows),'tol':0,'context':'ratings'},'total_rating_count':{'correct':total,'naive':None,'tol':0,'context':'ratings'}}
print(json.dumps({'task_id':'terminal_search_ad_recommendation.g11r_10','answer':answer,'cross_check':'agree:UTC epoch-second aggregation','fingerprints':fingerprints},sort_keys=True,separators=(',',':')))
