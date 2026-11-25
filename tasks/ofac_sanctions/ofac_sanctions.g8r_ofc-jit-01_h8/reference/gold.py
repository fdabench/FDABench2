import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json, duckdb

DB=f'{_DATA_ROOT}/ofac_sanctions/output/duckdb/ofac_sanctions.duckdb'

def main():
    c=duckdb.connect(DB, read_only=True)
    total, finite, missing, infinite = c.execute("""
        select count(*),
               count(*) filter (where doc_value is not null and isfinite(doc_value)),
               count(*) filter (where doc_value is null),
               count(*) filter (where isinf(doc_value))
        from fact_sdn_id_document
    """).fetchone()
    total, finite, missing, infinite = map(int, (total, finite, missing, infinite))
    answer={'document_rows':total,'finite_numeric_values':finite,
            'null_values':missing,'infinite_values':infinite,'exact_match_ready':(finite == total and missing == 0 and infinite == 0)}
    answer['finite_identifier_pct']=round(100.0*finite/total,4)
    print(json.dumps({'task_id':'ofac_sanctions.g8r_ofc-jit-01_h8','answer':answer,'fingerprints':{'document_rows':{'correct':total,'naive':finite},'finite_numeric_values':{'correct':finite,'naive':total-missing},'null_values':{'correct':missing,'naive':0},'infinite_values':{'correct':infinite,'naive':0}}}, separators=(',',':')))

if __name__=='__main__': main()
