import re, subprocess
from bs4 import BeautifulSoup
from pathlib import Path

def composition(html_path):
    soup=BeautifulSoup(Path(html_path).read_text(), 'html.parser')
    heading=next(h for h in soup.find_all(['h2','h3']) if 'Influenza Vaccine Composition for' in h.get_text())
    lists=[]
    for s in heading.next_siblings:
        if getattr(s,'name',None) in ('h2','h3'): break
        if getattr(s,'name',None)=='ul':
            vals=[]
            for li in s.find_all('li'):
                m=re.search(r'\b[AB]/[^\s(,;]+', li.get_text(' ',strip=True));
                if m: vals.append(m.group(0))
            if vals: lists.append(vals)
    assert len(lists)>=2
    return lists[:2]

def printed_page(pdf_path, lists):
    text=subprocess.run(['pdftotext','-layout',str(pdf_path),'-'],capture_output=True,text=True,check=True).stdout
    pages=text.split('\f'); hits=[]
    for i,p in enumerate(pages,1):
        if all(v in p for group in lists for v in group):
            m=re.search(r'(\d+)\s*$',p)
            if m: hits.append(int(m.group(1)))
    assert hits
    return hits[0]


def g11s_rs_composition_answers(source_path, purpose):
    """Derive a briefing or artwork inventory from an ACIP composition section."""
    rosters = composition(source_path)
    counts = [len(roster) for roster in rosters]
    b_counts = [sum(strain.startswith('B/') for strain in roster) for roster in rosters]
    if len(set(counts)) != 1 or len(set(b_counts)) != 1:
        raise ValueError('The requested per-panel counts differ between formulations')
    if purpose == 'c':
        return {
            'components_per_formulation': counts[0],
            'b_components_per_formulation': b_counts[0],
            'egg_components': rosters[0],
            'cell_recombinant_components': rosters[1],
            'source_document': 'output/documents/public_health_communication/cdc_mmwr_rr/raw/' + Path(source_path).name,
        }
    if purpose in ('n1', 'k'):
        return {
            'total_rows': sum(counts),
            'rows_per_panel': counts[0],
            'b_rows': sum(b_counts),
            'b_row_share_pct': round(100 * sum(b_counts) / sum(counts), 2),
        }
    if purpose == 'n2':
        strains = sorted({strain for roster in rosters for strain in roster})
        b_total = sum(strain.startswith('B/') for strain in strains)
        return {
            'glossary': strains,
            'total_entries': len(strains),
            'b_entries': b_total,
            'b_entry_share_pct': round(100 * b_total / len(strains), 2),
        }
    raise ValueError('Unknown composition deliverable: ' + purpose)


def g11s_rs_revision_payload(task_path):
    """Execute both documented rules for the same requested deliverable."""
    import json
    from sources import src

    task = json.loads(Path(task_path).read_text())
    purpose = task['task_id'].rsplit('_', 1)[-1]
    paths = {
        'old': 'documents/public_health_communication/cdc_mmwr_rr/raw/rr7202a1_acip_flu_2023_24.html',
        'new': 'documents/public_health_communication/cdc_mmwr_rr/raw/rr7305a1_acip_flu_2024_25.html',
    }
    alternatives = {}
    for period, relative_path in paths.items():
        alternatives[period] = g11s_rs_composition_answers(
            src(relative_path, scenario='us_respiratory_surveillance'), purpose)
        if 'source_document' in alternatives[period]:
            alternatives[period]['source_document'] = 'output/' + relative_path
    answer = alternatives[task['period']]
    other = alternatives['new' if task['period'] == 'old' else 'old']
    fingerprints = {
        field: {
            'correct': value,
            'naive': other[field],
            'tol': 0.01 if isinstance(value, (int, float)) else 0,
            'context': 'Applying the other ACIP composition recommendation to the requested briefing or artwork.',
        }
        for field, value in answer.items()
    }
    return {'task_id': task['task_id'], 'answer': answer, 'fingerprints': fingerprints}
