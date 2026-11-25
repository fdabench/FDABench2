"""Separate lab-stream reconciliation at the warehouse record grain."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
from pathlib import Path
import duckdb
from bs4 import BeautifulSoup
ROOT = Path(f'{_DATA_ROOT}/us_respiratory_surveillance')
c = duckdb.connect(str(ROOT / 'output/duckdb/us_respiratory_surveillance.duckdb'),read_only=True)
c.execute('SET threads=1')
text = BeautifulSoup((ROOT/'output/documents/methodology/respiratory_data_methodology/raw/ilinet_overview.html').read_text(),'html.parser').get_text(' ',strip=True)
separate = 'reports from public health and clinical laboratories are presented separately' in text
assert separate
clinical, public = 'cdc_resp_naat_positivity', 'cdc_fluview_nrevss'
rows = c.execute('SELECT source_id,total_specimens,positive_count FROM fact_virology_weekly WHERE source_id IN (?,?) ORDER BY ALL',[clinical,public]).fetchall()
ledger=[]
for source in sorted((clinical,public)):
    group=[r for r in rows if r[0]==source]
    usable=[r for r in group if r[1] is not None and r[2] is not None]
    ledger.append({'source':source,'usable_rows':len(usable),'excluded_rows':len(group)-len(usable),
                   'specimens':int(sum(r[1] for r in usable)),'positives':int(sum(r[2] for r in usable))})
by={r['source']:r for r in ledger}
def pct(r): return round(100*r['positives']/r['specimens'],6)
pooled=round(100*sum(r['positives'] for r in ledger)/sum(r['specimens'] for r in ledger),6)
answer={'pool_allowed':not separate,'clinical_percent':pct(by[clinical]),'public_health_percent':pct(by[public]),
        'combined_stream_percent':pooled,'source_reconciliation':ledger}
sql = c.execute("""SELECT source_id,count(*),sum(total_specimens),sum(positive_count) FROM fact_virology_weekly
 WHERE source_id IN (?,?) AND total_specimens IS NOT NULL AND positive_count IS NOT NULL GROUP BY source_id ORDER BY source_id""",[clinical,public]).fetchall()
assert [(r['source'],r['usable_rows'],r['specimens'],r['positives']) for r in ledger]==sql
fingerprints={
 'pooling':{'field':'clinical_percent','correct':answer['clinical_percent'],'naive':pooled,'tol':1e-6},
 'source_swap':{'field':'clinical_percent','correct':answer['clinical_percent'],'naive':answer['public_health_percent'],'tol':1e-6},
 'unweighted_stream_rates':{'field':'combined_stream_percent','correct':pooled,'naive':round(sum(pct(r) for r in ledger)/len(ledger),6),'tol':1e-6}}
print(json.dumps({'task_id':Path(__file__).parents[1].name,'answer':answer,'fingerprints':fingerprints,
 'cross_check':'Python source ledgers agree with SQL paired-count sums'},sort_keys=True,separators=(',',':')))
