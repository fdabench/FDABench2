import json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from a9f_rebuild_support import connection
con=connection()
rows=con.execute("""WITH b AS (SELECT try_cast(locationid AS BIGINT) zone_id,station_id,try_cast(distance_mi AS DOUBLE) distance_mi FROM bridge_zone_station)
SELECT z.locationid,b.station_id,b.distance_mi,CASE WHEN b.zone_id IS NULL THEN 'unmatched' ELSE 'matched' END
FROM dim_taxi_zone z LEFT JOIN b ON z.locationid=b.zone_id
WHERE coalesce(z.borough,'')<>'Manhattan' ORDER BY z.locationid""").fetchall()
un=sum(r[3]=='unmatched' for r in rows); matched=len(rows)-un
answer={'schema':['zone_id: BIGINT','station_id: VARCHAR','distance_mi: DOUBLE','match_status: VARCHAR'],'row_count':len(rows),'unmatched_zone_count':un,'matched_zone_count':matched,'non_manhattan_zone_count':len(rows)}
fps={'row_count':{'correct':len(rows),'naive':matched,'tol':0,'context':'non-Manhattan zone slice'},'unmatched_zone_count':{'correct':un,'naive':0,'tol':0,'context':'left-join coverage'},'matched_zone_count':{'correct':matched,'naive':len(rows),'tol':0,'context':'matched zones'},'non_manhattan_zone_count':{'correct':len(rows),'naive':69,'tol':0,'context':'zone slice'}}
print(json.dumps({'task_id':'nyc_urban_mobility.g8f_nyc-r1-04_near','answer':answer,'fingerprints':fps},ensure_ascii=False,sort_keys=True,separators=(',',':')))
