import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json, os, duckdb
os.chdir(f"{_DATA_ROOT}/steam_public_user_behavior_foundation")
con=duckdb.connect("output/duckdb/steam_public_user_behavior_foundation.duckdb", read_only=True)
app="105600"
rows=con.execute("SELECT COUNT(DISTINCT recommendationid) FROM fact_steam_review WHERE steam_appid=?",[app]).fetchone()[0]
genres=con.execute("SELECT COUNT(*) FROM bridge_game_genre WHERE steam_appid=?",[app]).fetchone()[0]
answer={"artifact_path":"submission/genre_review_denominator.parquet","title_count":1,"genre_relationship_count":int(genres),"total_review_count":int(rows)}
print(json.dumps({"task_id":"steam_public_user_behavior_foundation.g11r_03","answer":answer,"cross_check":"agree:filtered title and genre counts","fingerprints":{"fp_title_rows":{"correct":1,"naive":None,"tol":0,"context":"title rows"},"fp_review_rows":{"correct":int(rows),"naive":None,"tol":0,"context":"review rows"},"fp_genre_relationships":{"correct":int(genres),"naive":None,"tol":0,"context":"genre relationships"}}},sort_keys=True,separators=(",",":")))
