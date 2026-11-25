import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import os,json,duckdb
os.chdir(f'{_DATA_ROOT}/ofac_sanctions'); c=duckdb.connect('output/duckdb/ofac_sanctions.duckdb',read_only=True)
def main():
 n,usable,missing,inf=c.execute("select count(*),count(*) filter(where doc_value is not null and not isinf(doc_value)),count(*) filter(where doc_value is null),count(*) filter(where isinf(doc_value)) from fact_sdn_id_document").fetchone(); a={'document_rows':n,'usable_document_rows':usable,'missing_document_rows':missing,'unusable_document_rows':inf}; print(json.dumps({'task_id':'ofac_sanctions.g11w_09','answer':a,'fingerprints':{'document_rows':{'correct':n,'naive':int(c.execute('select count(distinct entity_uid) from fact_sdn_id_document').fetchone()[0])}}},separators=(',',':')))
if __name__=='__main__': main()
