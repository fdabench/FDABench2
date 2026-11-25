import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1].parent))
from a9f_rebuild_support import connection,source
con=connection(); path=source('datasets/trip_event/raw/fhvhv/fhvhv_tripdata_2024-06.parquet')
rows=con.execute("""SELECT wav_request_flag request_flag,wav_match_flag match_flag,count(*) trip_count FROM read_parquet(?) WHERE hvfhs_license_num='HV0005' GROUP BY 1,2 ORDER BY 1,2""",[path]).fetchall()
total,requested,accessible,both,without_req,mean_pay=con.execute("SELECT count(*),count(*) FILTER(WHERE wav_request_flag='Y'),count(*) FILTER(WHERE wav_match_flag='Y'),count(*) FILTER(WHERE wav_request_flag='Y' AND wav_match_flag='Y'),count(*) FILTER(WHERE wav_request_flag='N' AND wav_match_flag='Y'),avg(driver_pay) FROM read_parquet(?) WHERE hvfhs_license_num='HV0005'",[path]).fetchone()
answer={'wav_cells':[{'wav_request_flag':str(a),'wav_match_flag':str(b),'trip_count':int(n)} for a,b,n in rows],'total_trip_rows':int(total),'requested_trip_rows':int(requested),'accessible_trip_rows':int(accessible),'accessible_without_request_rows':int(without_req),'mean_driver_pay':round(float(mean_pay),6),'accessible_share_pct':round(accessible/total*100,6)}
fps={'total_trip_rows':{'correct':int(total),'naive':int(accessible),'tol':0,'context':'all selected trips'},'requested_trip_rows':{'correct':int(requested),'naive':int(accessible),'tol':0,'context':'advance requests'},'accessible_trip_rows':{'correct':int(accessible),'naive':int(requested),'tol':0,'context':'completed accessible trips'},'accessible_without_request_rows':{'correct':int(without_req),'naive':0,'tol':0,'context':'request/delivery contingency'},'mean_driver_pay':{'correct':answer['mean_driver_pay'],'naive':0.0,'tol':1e-6,'context':'net driver compensation'},'accessible_share_pct':{'correct':answer['accessible_share_pct'],'naive':round(requested/total*100,6),'tol':1e-6,'context':'percent'}}
print(json.dumps({'task_id':'nyc_urban_mobility.g8f_nyc-r1-03_near','answer':answer,'fingerprints':fps},ensure_ascii=False,sort_keys=True,separators=(',',':')))
