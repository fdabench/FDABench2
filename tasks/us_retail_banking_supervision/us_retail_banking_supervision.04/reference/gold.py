import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import os,json,duckdb
TASK_ID="us_retail_banking_supervision.04"; DATA=f"{_DATA_ROOT}/us_retail_banking_supervision"
def main():
 os.chdir(DATA); c=duckdb.connect("output/duckdb/us_retail_banking_supervision.duckdb",read_only=True)
 entities=int(c.execute("SELECT count(*) FROM dim_company").fetchone()[0]); variants=int(c.execute("SELECT sum(json_array_length(json_keys(raw_name_variants))) FROM dim_company").fetchone()[0]); affiliates=int(c.execute("SELECT sum(json_array_length(json_keys(raw_name_variants))) FILTER(WHERE json_array_length(json_keys(raw_name_variants))>1) FROM dim_company").fetchone()[0]); unresolved=int(c.execute("""WITH e AS (SELECT unnest(json_keys(raw_name_variants)) raw FROM dim_company), n AS (SELECT DISTINCT \"Company\" raw FROM cfpb_complaints) SELECT count(*) FROM n LEFT JOIN e ON n.raw=e.raw WHERE e.raw IS NULL""").fetchone()[0]); bridge=variants+unresolved; exact=int(c.execute("SELECT count(DISTINCT c.\"Company\") FROM cfpb_complaints c JOIN dim_company d ON c.\"Company\"=d.company_name_canonical").fetchone()[0])
 ans={"dimension_entities":entities,"source_variant_rows":variants,"bridge_rows":bridge,"names_requiring_resolution":unresolved,"affiliate_review_rows":affiliates,"canonical_name_matches":exact}
 fp={"bridge_rows":{"correct":bridge,"naive":exact,"tol":0},"names_requiring_resolution":{"correct":unresolved,"naive":0,"tol":0},"source_variant_rows":{"correct":variants,"naive":None,"tol":0},"affiliate_review_rows":{"correct":affiliates,"naive":0,"tol":0},"dimension_entities":{"correct":entities,"naive":None,"tol":0}}
 print(json.dumps({"task_id":TASK_ID,"answer":ans,"fingerprints":fp,"cross_check":"agree:dimension variant census and unresolved left anti-join"},separators=(",",":")))
if __name__=='__main__': main()
