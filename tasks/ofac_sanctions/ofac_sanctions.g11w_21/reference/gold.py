import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import os
import sys,json,duckdb
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_shared"))
from g11w_gold_core import r3
c=duckdb.connect(f'{_DATA_ROOT}/ofac_sanctions/output/duckdb/ofac_sanctions.duckdb',read_only=True)
nulls,infs=c.execute('select count(*) filter(where doc_value is null),count(*) filter(where isinf(doc_value)) from fact_sdn_id_document').fetchone()
c.close()
x=r3('2025-10'); a=x['answer']; out={'release_month':'2025-08','distinct_sdn_entities':a['distinct_sdn_entities'],'program_coverage_pct':a['program_coverage'],'nonlatin_alias_entities':round(a['alias_script_coverage_pct']*a['distinct_sdn_entities']/100),'finite_identifier_pct':a['identifier_quality_pct'],'null_identifier_rows':int(nulls),'infinite_identifier_rows':int(infs)}
print(json.dumps({'task_id':'ofac_sanctions.g11w_21','answer':out,'fingerprints':x['fingerprints']},separators=(',',':')))
