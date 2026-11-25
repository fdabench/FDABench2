import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json,os,duckdb
os.chdir(f'{_DATA_ROOT}/steam_public_user_behavior_foundation'); c=duckdb.connect('output/duckdb/steam_public_user_behavior_foundation.duckdb',read_only=True)
a='218620'; rows=c.execute("select count(distinct recommendationid) from fact_steam_review where steam_appid=? and review_created_month='2026-04'",[a]).fetchone()[0]; genres=c.execute('select count(*) from bridge_game_genre where steam_appid=?',[a]).fetchone()[0]
ans={'artifact_path':'submission/genre_review_denominator.parquet','row_grain':'Title-level record','title_count':1,'genre_relationship_count':int(genres),'total_review_count':int(rows)}
print(json.dumps({'task_id':'steam_public_user_behavior_foundation.g11r_04','answer':ans,'cross_check':'agree:filtered title and genre counts','fingerprints':{'fp_title_rows':{'correct':1,'naive':None,'tol':0,'context':'title rows'},'fp_review_rows':{'correct':int(rows),'naive':None,'tol':0,'context':'review rows'},'fp_genre_relationships':{'correct':int(genres),'naive':None,'tol':0,'context':'genre relationships'}}},sort_keys=True,separators=(',',':')))
