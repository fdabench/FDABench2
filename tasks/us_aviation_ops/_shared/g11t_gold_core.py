"""Runtime intake-sample replay for the AV-REV-02 reporting definition change."""
import datetime as dt
import json
from pathlib import Path
import re
import subprocess

from sources import src


def av_rev_02_sources():
    paths = {
        'sample': 'documents/regulation/dot_atcr_monthly/raw/atcr-2023-01.pdf',
        'notice': 'documents/regulation/dot_atcr_monthly/raw/atcr-2025-03.pdf',
    }
    texts = {
        name: subprocess.check_output(
            ['pdftotext', '-layout', src(path, 'us_aviation_ops'), '-'], text=True)
        for name, path in paths.items()
    }
    sample_page = next(page for page in texts['sample'].split('\f')
                       if 'INDUSTRY TOTALS' in page and 'INFO REQUESTS' in page)
    header = next(line for line in sample_page.splitlines()
                  if 'COMPLAINTS' in line and 'INFO REQUESTS' in line)
    columns = re.split(r'\s{2,}', header.strip())
    if len(columns) % 2 or columns[:len(columns) // 2] != columns[len(columns) // 2:]:
        raise ValueError('Intake sample comparison columns are not aligned')
    columns = columns[:len(columns) // 2]
    rows = {}
    for line in sample_page.splitlines():
        cells = re.split(r'\s{2,}', line.strip())
        if len(cells) == 1 + 2 * len(columns) and all(
                re.fullmatch(r'[\d,]+', cell) for cell in cells[1:]):
            rows[cells[0]] = dict(zip(columns, (int(cell.replace(',', ''))
                                                for cell in cells[1:1 + len(columns)])))
    if not rows or 'INDUSTRY TOTALS' not in rows:
        raise ValueError('Could not read the standing intake sample')
    for column in columns:
        if sum(row[column] for name, row in rows.items() if name != 'INDUSTRY TOTALS') != rows['INDUSTRY TOTALS'][column]:
            raise ValueError('Intake sample does not reconcile to its industry total')
    old_text = ' '.join(texts['sample'].split())
    old_match = re.search(r'Summary - Table 1 gives the total number of (\w+)', old_text)
    new_text = ' '.join(texts['notice'].split())
    notice = re.search(
        r'DOT has also revised the format of the Air Travel Consumer Report.*?'
        r'consumer submissions \((.*?)\) as opposed to complaints, for the period from '
        r'(\w+ \d{4}), until the date its system is modernized\.', new_text)
    if not old_match or not notice:
        raise ValueError('Could not read the governing measure definitions')
    categories = [old_match.group(1).split(), re.split(r',\s*(?:and\s+)?', notice.group(1))]
    aliases = {'inquiries': 'INFO REQUESTS'}
    mapped = [[aliases.get(name, name.upper()) for name in group] for group in categories]
    if any(column not in columns for group in mapped for column in group):
        raise ValueError('A governing intake category has no sample column')
    return {
        'paths': paths, 'rows': rows, 'categories': categories, 'columns': mapped,
        'effective': dt.datetime.strptime(notice.group(2), '%B %Y').date(),
        'quote': notice.group(0),
        'old_quote': old_match.group(0),
    }


def av_rev_02_result(role):
    task_id = f'us_aviation_ops.g11t_av_rev_02_{role}'
    task = json.loads((Path(__file__).resolve().parents[1] / task_id / 'reference' / 'task_full.json').read_text())
    sources = av_rev_02_sources()
    minutes = re.search(r'Budget (\d+) analyst minutes per contact', task['question'])
    if not minutes:
        raise ValueError('The request must supply the workload assumption')
    minutes = int(minutes.group(1))
    context = dt.date.fromisoformat(task.get('archived_when', task['when']))
    current = int(context >= sources['effective'])
    pairs = {
        'p1': [('us', 'U.S. AIRLINES'), ('foreign', 'FOREIGN AIRLINES')],
        'p2': [('industry', 'INDUSTRY TOTALS'), ('us', 'U.S. AIRLINES')],
        'c': [('industry', 'INDUSTRY TOTALS'), ('us', 'U.S. AIRLINES')],
        'n1': [('us', 'U.S. AIRLINES'), ('foreign', 'FOREIGN AIRLINES')],
        'n2': [('foreign', 'FOREIGN AIRLINES'), ('agents', 'TRAVEL AGENTS')],
        'k': [('industry', 'INDUSTRY TOTALS'), ('us', 'U.S. AIRLINES')],
    }[role]
    answers = []
    for columns, categories in zip(sources['columns'], sources['categories']):
        answer = {}
        for prefix, row in pairs:
            contacts = sum(sources['rows'][row][column] for column in columns)
            answer[f'{prefix}_contacts'] = contacts
            answer[f'{prefix}_hours'] = round(contacts * minutes / 60, 6)
        if task['revision_role'] in ('P', 'C'):
            answer['intake_categories'] = [name.capitalize() for name in categories]
        answers.append(answer)
    answer, other = answers[current], answers[1 - current]
    fingerprints = {
        field: {'correct': value, 'naive': other[field],
                'tol': 0.01 if field.endswith('_hours') else 0.5 if field.endswith('_contacts') else 0}
        for field, value in answer.items() if value != other[field]
    }
    return {'task_id': task_id, 'answer': answer, 'fingerprints': fingerprints}, answers, sources
