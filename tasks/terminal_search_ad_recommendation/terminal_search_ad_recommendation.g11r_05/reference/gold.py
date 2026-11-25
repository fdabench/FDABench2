import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json,os,duckdb
os.chdir(f"{_DATA_ROOT}/terminal_search_ad_recommendation")
c=duckdb.connect("output/duckdb/terminal_search_ad_recommendation.duckdb",read_only=True)
q="CAST(movieId AS INT) BETWEEN 1000 AND 1999"
r=c.execute(f"select count(*) filter(where title is not null or genres is not null),count(*) filter(where imdbId is not null or tmdbId is not null),count(*) filter(where rating is not null),count(*) filter(where tag is not null),count(*) from content_interaction_movielens_small where {q}").fetchone()
a=dict(zip(['metadata_rows','link_rows','rating_rows','tag_rows','total_rows'],map(int,r)))
print(json.dumps({'task_id':'terminal_search_ad_recommendation.g11r_05','answer':a,'fingerprints':{'total':{'correct':a['total_rows'],'naive':124003,'tol':0}}},separators=(',',':')))
