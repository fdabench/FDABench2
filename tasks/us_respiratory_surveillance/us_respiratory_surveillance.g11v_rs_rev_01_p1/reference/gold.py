import os,sys,json,re,subprocess
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_shared")); sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "_shared")); sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_shared"))
os.environ.setdefault('DATA_SPACE','us_respiratory_surveillance')
from sources import src
from g11v_gold_core import composition,printed_page

def composition_printed_page(pdf_path, lists):
    """Find the printed page containing the titled composition subsection."""
    text=subprocess.run(['pdftotext','-layout',str(pdf_path),'-'],capture_output=True,text=True,check=True).stdout
    pages=text.split('\f')
    hits=[]
    for page in pages:
        if 'Influenza Vaccine Composition for' in page and all(strain in page for group in lists for strain in group):
            match=re.search(r'(\d+)\s*$',page)
            if match: hits.append(int(match.group(1)))
    assert len(hits)==1
    return hits[0]
old=composition(src('documents/public_health_communication/cdc_mmwr_rr/raw/rr7202a1_acip_flu_2023_24.html')); new=composition(src('documents/public_health_communication/cdc_mmwr_rr/raw/rr7305a1_acip_flu_2024_25.html')); use={'C':new,'N':new,'K':old,'P':old}['P']; naive={'C':old,'N':old,'K':new,'P':new}['P']
pdf=src('documents/public_health_communication/cdc_acip_recommendations/raw/acip_flu_'+('2024_25.pdf' if 'P' in ('C','N') else '2023_24.pdf'))
ans={'component_count':len(use[0]),'egg_components':use[0],'cell_recombinant_components':use[1],'platform_differences':[{'egg':a,'cell_recombinant':b} for a,b in zip(use[0],use[1]) if a!=b],'printed_page':composition_printed_page(pdf,use)}
fp={k:{'correct':ans[k],'naive':(len(naive[0]) if k=='component_count' else naive[0] if k=='egg_components' else naive[1] if k=='cell_recombinant_components' else printed_page(src('documents/public_health_communication/cdc_acip_recommendations/raw/acip_flu_'+('2023_24.pdf' if 'P' in ('C','N') else '2024_25.pdf')),naive)),'tol':0,'context':'season-specific ACIP recommendation'} for k in ['component_count','egg_components','cell_recombinant_components','printed_page']}
print(json.dumps({'task_id':os.path.basename(os.path.dirname(os.path.dirname(__file__))),'answer':ans,'fingerprints':fp},separators=(',',':')))
