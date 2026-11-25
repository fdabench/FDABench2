import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json, os, re, glob
from pathlib import Path
import duckdb
from pypdf import PdfReader
os.chdir(f'{_DATA_ROOT}/us_automotive_quality_supply_chain')
DB='output/duckdb/us_automotive_quality_supply_chain.duckdb'
PDF='output/documents/nhtsa_manufacturer_comms_flat/quality_tsb_11011217.pdf'
TEXT_GLOB='output/documents/nhtsa_manufacturer_comms_flat/tsb_summary_*_11011217.txt'
con=duckdb.connect(DB, read_only=True)
rows=con.execute("""
    SELECT communication_row_id, nhtsa_id_number, bulletin_number, model, model_year, mfr_communication_date
    FROM fact_manufacturer_communication
    WHERE upper(make)='KIA' AND upper(model)='FORTE'
      AND nhtsa_id_number='11011217' AND bulletin_number='PI2106_OWNR_301'
    ORDER BY model_year, communication_row_id
""").fetchall()
assert len(rows)==2, len(rows)
assert len({r[1] for r in rows})==1 and len({r[2] for r in rows})==1
communication_id=rows[0][1]
years=sorted({int(y.strip()) for r in rows for y in r[4].split(',') if y.strip()})
assert years == [2017,2018], years
assert rows[0][5]=='20241202'
reader=PdfReader(PDF)
pdf_text='\n'.join((p.extract_text() or '') for p in reader.pages)
assert len(reader.pages)>=1
assert re.search(r'October\s+8,\s+2021', pdf_text, re.I)
assert re.search(r'(?:RENOTIFICATION\s+)?December\s+2,\s+2024', pdf_text, re.I)
issue_date='2021-10-08'; renotification_date='2024-12-02'
assert '2017-2018 MY Kia Forte' in re.sub(r'\s+',' ',pdf_text)
summary_paths=sorted(glob.glob(TEXT_GLOB))
assert len(summary_paths)==2, summary_paths
summary_text=[Path(p).read_text() for p in summary_paths]
assert all('NHTSA ID Number: 11011217' in t for t in summary_text)
assert all('TSB/Document ID: PI2106_OWNR_301' in t for t in summary_text)
summary_years=sorted({int(re.search(r'Model Year:\s*(\d{4})',t).group(1)) for t in summary_text})
assert summary_years==years
distinct_docs=con.execute("""
 SELECT count(DISTINCT document_id) FROM fact_manufacturer_communication
 WHERE upper(make)='KIA' AND upper(model)='FORTE' AND nhtsa_id_number='11011217'
   AND bulletin_number='PI2106_OWNR_301'
""").fetchone()[0]
assert distinct_docs==1
duplicate_rows=len(rows)-distinct_docs
assert duplicate_rows==1
naive_years=[str(int(rows[0][4].split(',')[0]))]
assert naive_years != [str(y) for y in years]
naive_row_count=int(distinct_docs)
assert naive_row_count != len(rows)
answer={"communication_id":communication_id,"covered_model_years":[str(y) for y in years],"issue_date":issue_date,"renotification_date":renotification_date,"representative_row_count":len(rows)}
fingerprints={
 "distinct_notice_documents":{"correct":int(distinct_docs),"naive":2,"tol":0,"context":"documents"},
 "notice_source_rows":{"correct":len(rows),"naive":1,"tol":0,"context":"rows"},
 "covered_model_years_count":{"correct":len(years),"naive":1,"tol":0,"context":"years"},
 "latest_covered_model_year":{"correct":max(years),"naive":2017,"tol":0,"context":"model year"},
 "issue_year":{"correct":2021,"naive":2024,"tol":0,"context":"issue date"},
 "duplicate_summary_rows":{"correct":duplicate_rows,"naive":0,"tol":0,"context":"duplicate"}}
assert fingerprints['distinct_notice_documents']['correct'] != fingerprints['distinct_notice_documents']['naive']
assert fingerprints['notice_source_rows']['correct'] != fingerprints['notice_source_rows']['naive']
assert fingerprints['covered_model_years_count']['correct'] != fingerprints['covered_model_years_count']['naive']
assert fingerprints['latest_covered_model_year']['correct'] != fingerprints['latest_covered_model_year']['naive']
assert fingerprints['issue_year']['correct'] != fingerprints['issue_year']['naive']
print(json.dumps({"task_id":"us_automotive_quality_supply_chain.13","answer":answer,"cross_check":"agree:pdf_dates+summary_rows+db_rows","fingerprints":fingerprints},sort_keys=True,separators=(',',':')))
