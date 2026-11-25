import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import duckdb,json
DB=f'{_DATA_ROOT}/ofac_sanctions/output/duckdb/ofac_sanctions.duckdb'
def run():
 c=duckdb.connect(DB,read_only=True); typ='individual'
 e=int(c.execute("select count(*) from fact_sdn_entity where entity_type=?",[typ]).fetchone()[0])
 vals={}
 for key,t in [('address_rows','fact_sdn_address'),('alias_rows','fact_sdn_alias'),('identity_document_rows','fact_sdn_id_document')]: vals[key]=int(c.execute(f"select count(*) from {t} x join fact_sdn_entity e using(entity_uid) where e.entity_type=?",[typ]).fetchone()[0])
 vals['entity_count']=e
 vals['all_detail_join_rows']=int(c.execute("select count(*) from fact_sdn_entity e join fact_sdn_address a using(entity_uid) join fact_sdn_alias al using(entity_uid) join fact_sdn_id_document d using(entity_uid) where e.entity_type=?",[typ]).fetchone()[0])
 vals['entity_grain_rule']='Population record view'
 fps={'entity_count':{'correct':e,'naive':vals['all_detail_join_rows'],'tol':0,'context':'entities'},'join_inflation':{'correct':vals['all_detail_join_rows'],'naive':e,'tol':0,'context':'rows'}}
 return {'task_id':'ofac_sanctions.g11r_02','answer':vals,'fingerprints':fps}
if __name__=='__main__': print(json.dumps(run(),sort_keys=True,separators=(',',':')))
