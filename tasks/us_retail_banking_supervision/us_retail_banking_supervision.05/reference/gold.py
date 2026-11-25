import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import os,json,duckdb
TASK_ID="us_retail_banking_supervision.05"; DATA=f"{_DATA_ROOT}/us_retail_banking_supervision"
def main():
 os.chdir(DATA); c=duckdb.connect("output/duckdb/us_retail_banking_supervision.duckdb",read_only=True)
 q="""SELECT count(*) total,count(\"DEPDOM\") nonnull,sum(try_cast(\"DEPDOM\" AS DOUBLE)) stored_sum,sum(try_cast(\"DEPDOM\" AS DOUBLE))*1000 dollars,count(*) FILTER(WHERE try_cast(\"DEPDOM\" AS DOUBLE)=0) zero_rows,count(*) FILTER(WHERE try_cast(\"DEPDOM\" AS DOUBLE) IS NULL) null_rows FROM fact_fdic_financials_quarterly"""
 total,nonnull,stored,dollars,zeros,nulls=c.execute(q).fetchone(); total,nonnull,zeros,nulls=int(total),int(nonnull),int(zeros),int(nulls); stored=float(stored); dollars=float(dollars)
 ans={"source_rows":total,"nonnull_depdom_rows":nonnull,"stored_depdom_sum":stored,"domestic_deposits_usd":dollars,"zero_depdom_rows":zeros,"null_depdom_rows":nulls,"unit_rule":"Values stated in thousands of dollars"}
 fp={"domestic_deposits_usd":{"correct":dollars,"naive":stored,"tol":0},"stored_depdom_sum":{"correct":stored,"naive":None,"tol":0},"zero_depdom_rows":{"correct":zeros,"naive":0,"tol":0},"null_depdom_rows":{"correct":nulls,"naive":None,"tol":0},"source_rows":{"correct":total,"naive":None,"tol":0}}
 print(json.dumps({"task_id":TASK_ID,"answer":ans,"fingerprints":fp,"cross_check":"agree:stored sum and documented thousand-dollar conversion"},separators=(",",":")))
if __name__=='__main__': main()
