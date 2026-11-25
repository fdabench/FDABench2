#!/usr/bin/env python3
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json, os, duckdb
TASK_ID='steam_public_user_behavior_foundation.16'; ROOT=f'{_DATA_ROOT}/steam_public_user_behavior_foundation'; DB=os.path.join(ROOT,'output/duckdb/steam_public_user_behavior_foundation.duckdb')
def main():
 c=duckdb.connect(DB,read_only=True); w="review_created_month BETWEEN '2026-04' AND '2026-05'"
 captured,paid,paid_positive,free_nonpurchase,early_paid=c.execute(f"SELECT COUNT(*),COUNT(*) FILTER(WHERE lower(steam_purchase)='true'),COUNT(*) FILTER(WHERE lower(steam_purchase)='true' AND lower(voted_up)='true'),COUNT(*) FILTER(WHERE lower(received_for_free)='true' AND lower(steam_purchase)<>'true'),COUNT(*) FILTER(WHERE lower(written_during_early_access)='true' AND lower(steam_purchase)='true') FROM fact_steam_review WHERE {w}").fetchone()
 helpful=c.execute(f"SELECT COUNT(*) FROM fact_steam_review WHERE {w} AND lower(steam_purchase)='true' AND TRY_CAST(votes_up AS INTEGER)>0").fetchone()[0]; nonpurchase=c.execute(f"SELECT COUNT(*) FROM fact_steam_review WHERE {w} AND lower(steam_purchase)<>'true'").fetchone()[0]; all_early=c.execute(f"SELECT COUNT(*) FROM fact_steam_review WHERE {w} AND lower(written_during_early_access)='true'").fetchone()[0]
 rate=round(100.0*paid_positive/paid,2); answer={'captured_review_rows':int(captured),'paid_review_rows':int(paid),'paid_positive_rows':int(paid_positive),'paid_positive_rate_pct':rate,'access_exception_rows':int(free_nonpurchase),'early_access_paid_rows':int(early_paid)}
 fps={'captured_rows':{'correct':int(captured),'naive':int(paid),'tol':0,'context':'capture denominator'},'paid_rows':{'correct':int(paid),'naive':int(captured),'tol':0,'context':'purchase scope'},'paid_positive_rows':{'correct':int(paid_positive),'naive':int(helpful),'tol':0,'context':'recommendation rows'},'positive_rate_all_rows':{'correct':rate,'naive':round(100.0*paid_positive/captured,2),'tol':0.005,'context':'rate denominator'},'positive_rate_helpful_proxy':{'correct':rate,'naive':round(100.0*helpful/paid,2),'tol':0.005,'context':'recommendation definition'},'free_nonpurchase_rows':{'correct':int(free_nonpurchase),'naive':int(nonpurchase),'tol':0,'context':'free checkbox versus purchase inverse'},'early_access_paid_rows':{'correct':int(early_paid),'naive':int(all_early),'tol':0,'context':'purchase intersection'}}
 print(json.dumps({'task_id':TASK_ID,'answer':answer,'cross_check':'April-May capture reconciled with documented API flags','fingerprints':fps},sort_keys=True,separators=(',',':')))
if __name__=='__main__': main()
