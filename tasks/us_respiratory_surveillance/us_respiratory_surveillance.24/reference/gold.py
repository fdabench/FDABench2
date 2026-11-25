"""Read the ACIP composition lists from HTML and locate them in the PDF."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import re
import subprocess
from pathlib import Path
from bs4 import BeautifulSoup
ROOT=Path(f'{_DATA_ROOT}/us_respiratory_surveillance/output/documents/public_health_communication')
def composition(filename):
    soup=BeautifulSoup((ROOT/'cdc_mmwr_rr/raw'/filename).read_text(),'html.parser')
    heading=next(h for h in soup.find_all('h3') if 'Influenza Vaccine Composition for' in h.get_text())
    lists=[]
    for sibling in heading.next_siblings:
        if getattr(sibling,'name',None) in ('h2','h3'): break
        if getattr(sibling,'name',None)=='ul':
            lists.append([re.search(r'\b[AB]/[^\s(]+',li.get_text(' ',strip=True)).group(0)
                          for li in sibling.find_all('li')])
    assert len(lists)==2
    return heading.get_text(' ',strip=True),lists
heading,lists=composition('rr7202a1_acip_flu_2023_24.html')
later_heading,later_lists=composition('rr7305a1_acip_flu_2024_25.html')
pdf=ROOT/'cdc_acip_recommendations/raw/acip_flu_2023_24.pdf'
text=subprocess.run(['pdftotext','-layout',str(pdf),'-'],capture_output=True,text=True,check=True).stdout
pages=text.split('\f')
candidates=[(i+1,p) for i,p in enumerate(pages)
            if 'Influenza Vaccine Composition for' in p
            and all(virus in p for group in lists for virus in group)]
assert len(candidates)==1
physical,page=candidates[0]
printed=int(re.search(r'(\d+)\s*$',page).group(1))
egg,cell=lists
assert len(egg)==len(cell)
answer={'component_count':len(egg),'egg_components':egg,'cell_recombinant_components':cell,
 'platform_differences':[{'egg':a,'cell_recombinant':b} for a,b in zip(egg,cell) if a!=b],
 'printed_page':printed}
fingerprints={
 'later_edition':{'field':'component_count','correct':len(egg),'naive':len(later_lists[0]),'tol':0},
 'egg_applied_to_both':{'field':'cell_recombinant_components','correct':cell,'naive':egg,'tol':0},
 'pdf_sheet_number':{'field':'printed_page','correct':printed,'naive':physical,'tol':0},
 'later_egg_strains':{'field':'egg_components','correct':egg,'naive':later_lists[0],'tol':0}}
assert heading != later_heading
print(json.dumps({'task_id':Path(__file__).parents[1].name,'answer':answer,'fingerprints':fingerprints,
 'cross_check':'Both HTML composition lists located independently in PDF text; printed footer extracted'},sort_keys=True,separators=(',',':')))
