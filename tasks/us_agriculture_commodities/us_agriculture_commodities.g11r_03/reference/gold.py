import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import os,duckdb,json
DB=f"{_DATA_ROOT}/us_agriculture_commodities/output/duckdb/us_agriculture_commodities.duckdb"
c=duckdb.connect(DB,read_only=True)
where="commodity_desc='CORN' AND location_desc='IOWA' AND year=2024 AND statisticcat_desc='AREA PLANTED' AND unit_desc='PCT BY SIZE GROUP' AND reference_period_desc='YEAR'"
rows=c.execute("select domain_desc,domaincat_desc,Value from fact_nass_annual_production where "+where+" order by domain_desc,domaincat_desc").fetchall()
assert rows
from collections import defaultdict
g=defaultdict(list)
for dom,cat,v in rows:g[str(dom)].append((str(cat),float(v)))
if 4<6:
 ans={'domain_category_highlights':[{'domain':d,'category':cat,'percentage':v} for d in sorted(g) for cat,v in g[d]],'highest_percentage_by_domain':[{'domain':d,'percentage':max(v for _,v in g[d])} for d in sorted(g)],'domain_count':len(g),'source_row_count':len(rows),'unit':'share of planted acreage'}
 fp={'strata_sum_check':{'correct':round(sum(v for x in g.values() for _,v in x),3),'naive':round(max(v for x in g.values() for _,v in x),3),'tol':0,'context':'domain strata sum'},'source_row_count':{'correct':len(rows),'naive':len(set(r[1] for r in rows)),'tol':0,'context':'rows'},'domain_count':{'correct':len(g),'naive':1,'tol':0,'context':'domains'}}
else:
 av={d:sum(v for _,v in x)/len(x) for d,x in g.items()}; ans={'domain_average_percentages':[{'domain':d,'average_percentage':round(av[d],3)} for d in sorted(av)],'leading_domain':max(av,key=av.get),'categories_by_domain':[{'domain':d,'category_count':len(g[d])} for d in sorted(g)],'source_row_count':len(rows),'unit':'share of planted acreage'}; fp={'strata_sum_check':{'correct':round(sum(v for x in g.values() for _,v in x),3),'naive':round(max(v for x in g.values() for _,v in x),3),'tol':0,'context':'domain strata sum'},'source_row_count':{'correct':len(rows),'naive':len(set(r[1] for r in rows)),'tol':0,'context':'rows'},'leading_domain':{'correct':ans['leading_domain'],'naive':max(g,key=lambda d:sum(v for _,v in g[d])),'tol':0,'context':'domain average'}}
print(json.dumps({'task_id':'us_agriculture_commodities.g11r_03','answer':ans,'cross_check':'domain-aware query recomputed from NASS rows','fingerprints':fp},sort_keys=True,separators=(',',':')))
