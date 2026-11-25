"""Document-derived term assessments for UK-REV-01."""
import calendar
import datetime as dt
import json
import re
import subprocess
from pathlib import Path

import duckdb

from sources import src


def uk_rev_01_terms(generation):
    base = 'documents/framework/gcloud_framework_docs/schema/'
    if generation == '10':
        text = subprocess.run(
            ['pdftotext', '-layout', src(base + 'gcloud_10_framework_agreement_pdf.pdf', 'uk_gcloud_saas'), '-'],
            check=True, capture_output=True, text=True,
        ).stdout
        text = ' '.join(text.split())
        match = re.search(r'Call-Off Contract length:\s*Up to\s*(\d+)\s+months\s+plus\s*(\d+)\s+optional extension periods of up to\s*(\d+)\s+months', text, re.I)
        if not match:
            raise ValueError('G-Cloud 10 call-off clause not found')
        initial, count, extension = map(int, match.groups())
        return initial, count, extension, initial + count * extension
    if generation != '14':
        raise ValueError(generation)
    text = Path(src(base + 'gcloud_14_lot4_agreement_page.html', 'uk_gcloud_saas')).read_text()
    text = ' '.join(re.sub(r'<[^>]+>', ' ', text).split())
    match = re.search(r'initially last for up to (\d+) months.*?extend (once|twice|\d+ times) by a maximum of (\d+) months.*?total call-off length should not be for more than (\d+) months', text, re.I)
    if not match:
        raise ValueError('G-Cloud 14 call-off clause not found')
    initial, count, extension, horizon = match.groups()
    count = {'once': 1, 'twice': 2}.get(count.lower(), count.split()[0])
    return int(initial), int(count), int(extension), int(horizon)


def uk_rev_01_date(value, end=False):
    if len(value) == 7:
        year, month = map(int, value.split('-'))
        return dt.date(year, month, calendar.monthrange(year, month)[1] if end else 1)
    return dt.date.fromisoformat(value)


def uk_rev_01_assess(request, terms, eligible):
    initial, count, extension, horizon = terms
    proposed_initial = request['initial_months']
    options = request['extension_months']
    total = proposed_initial + sum(options)
    allowed = (eligible and 0 < proposed_initial <= initial and len(options) <= count
               and all(0 < months <= extension for months in options) and total <= horizon)
    return {
        'term_clearance': 'Cleared' if allowed else 'Requires revision',
        'initial_term_headroom_months': initial - proposed_initial,
        'extension_option_balance': count - len(options),
        'cleared_commitment_months': total if allowed else 0,
        'framework_horizon_months': horizon,
    }


def uk_rev_01(task_path):
    task = json.loads(Path(task_path).read_text())
    request = task['term_request']
    generation = request['framework_generation']
    with duckdb.connect(src('duckdb/uk_gcloud_saas.duckdb', 'uk_gcloud_saas'), read_only=True) as con:
        start, end = con.execute(
            'SELECT start_date, end_date FROM dim_framework WHERE framework_id = ?',
            ['g-cloud-' + generation],
        ).fetchone()
    awarded = dt.date.fromisoformat(request['award_date'])
    eligible = uk_rev_01_date(start) <= awarded <= uk_rev_01_date(end, end=True)
    answer = uk_rev_01_assess(request, uk_rev_01_terms(generation), eligible)
    other = '10' if generation == '14' else '14'
    naive = uk_rev_01_assess(request, uk_rev_01_terms(other), eligible)
    context = ('Apply G-Cloud ' + other + ' duration terms to the requested G-Cloud '
               + generation + ' call-off, holding its award eligibility fixed.')
    fingerprints = {field: {'correct': value, 'naive': naive[field], 'tol': 0,
                            'context': context} for field, value in answer.items()}
    return {'task_id': task['task_id'], 'answer': answer, 'fingerprints': fingerprints}


def print_uk_rev_01(task_path):
    print(json.dumps(uk_rev_01(task_path), sort_keys=True, separators=(',', ':')))


def uk_rev_01_pilot2(task_path):
    task = json.loads(Path(task_path).read_text())
    request = task['term_request']
    awarded = dt.date.fromisoformat(request['award_date'])
    with duckdb.connect(src('duckdb/uk_gcloud_saas.duckdb', 'uk_gcloud_saas'), read_only=True) as con:
        frameworks = con.execute(
            'SELECT framework_id, start_date, end_date FROM dim_framework'
        ).fetchall()
    active = [(uk_rev_01_date(start), framework_id) for framework_id, start, end in frameworks
              if uk_rev_01_date(start) <= awarded <= uk_rev_01_date(end, end=True)]
    if len(active) != 1:
        raise ValueError('Award date must identify one governing framework')
    generation = active[0][1].removeprefix('g-cloud-')
    other = {'10': '14', '14': '10'}[generation]
    fields = task['deliverable']['answer_spec']['fields']
    assessed = uk_rev_01_assess(request, uk_rev_01_terms(generation), True)
    counterfactual = uk_rev_01_assess(request, uk_rev_01_terms(other), True)
    answer = {field: assessed[field] for field in fields}
    context = ('Apply G-Cloud ' + other + ' duration terms to the same proposal, '
               'holding award eligibility fixed; the framework register selects G-Cloud '
               + generation + ' for the award date.')
    fingerprints = {
        field: {'correct': value, 'naive': counterfactual[field],
                'tol': fields[field].get('tolerance', 0), 'context': context}
        for field, value in answer.items()
    }
    return {'task_id': task['task_id'], 'answer': answer, 'fingerprints': fingerprints}


def print_uk_rev_01_pilot2(task_path):
    print(json.dumps(uk_rev_01_pilot2(task_path), sort_keys=True, separators=(',', ':')))
