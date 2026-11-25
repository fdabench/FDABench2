import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json, duckdb

DB=f'{_DATA_ROOT}/ofac_sanctions/output/duckdb/ofac_sanctions.duckdb'

def main():
    c=duckdb.connect(DB, read_only=True)
    entities=int(c.execute('select count(distinct entity_uid) from fact_sdn_entity').fetchone()[0])
    covered=int(c.execute('select count(distinct entity_uid) from fact_sdn_program_designation').fetchone()[0])
    nonlatin=int(c.execute("select count(distinct entity_uid) from fact_sdn_alias where alias_script <> 'Latin'").fetchone()[0])
    total, missing, infinite, finite = c.execute("""
        select count(*), count(*) filter (where doc_value is null),
               count(*) filter (where isinf(doc_value)),
               count(*) filter (where doc_value is not null and isfinite(doc_value))
        from fact_sdn_id_document
    """).fetchone()
    total, missing, infinite, finite = map(int, (total, missing, infinite, finite))
    answer={'distinct_sdn_entities':entities,'program_coverage':round(100.0*covered/entities,4),
            'alias_script_coverage':round(100.0*nonlatin/entities,4),
            'finite_usable_rows':finite,'null_rows':missing,'infinite_unusable_rows':infinite,
            'interpretation':f'{finite} identity-document records have finite values; {missing} are missing and {infinite} are infinite, so the typed value alone is not sufficient for lossless exact matching.',
            'release_month':'2026-11'}
    print(json.dumps({'task_id':'ofac_sanctions.g8r_ofc-jit-01_r6','answer':answer},separators=(',',':')))

if __name__=='__main__': main()
