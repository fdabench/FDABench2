"""Release-scoped reference calculations for TSA-REV-01."""
from __future__ import annotations

import csv
from html.parser import HTMLParser
import json

import duckdb

from sources import src

SPACE = 'terminal_search_ad_recommendation'
RELEASE_FILES = {
    'old': 'documents/audience_taxonomy/iab_audience_taxonomy/content-taxonomy-2.2.tsv',
    'new': 'documents/audience_taxonomy/iab_audience_taxonomy/content-taxonomy-3.0.tsv',
}
RELEASE_PAGE = 'documents/audience_taxonomy/iab_content_taxonomy/content-taxonomy.html'


def read_release(period):
    with open(src(RELEASE_FILES[period], scenario=SPACE), encoding='utf-8-sig', newline='') as stream:
        next(stream)
        rows = csv.DictReader(stream, delimiter='\t')
        return {row['Unique ID'].strip(): {
            'parent': (row['Parent'] or '').strip(), 'name': row['Name'].strip(),
        } for row in rows if (row['Unique ID'] or '').strip()}


def branch(rows, root='150'):
    members, pending = set(), [root]
    while pending:
        node = pending.pop()
        if node in members:
            raise ValueError('Cycle or duplicate membership in taxonomy branch')
        members.add(node)
        pending.extend(k for k, v in rows.items() if v['parent'] == node)
    parents = {v['parent'] for v in rows.values()}
    leaves = members - parents
    return members, leaves


def inventory(rows):
    members, leaves = branch(rows)
    return {
        'branch_nodes': len(members),
        'selectable_choices': len(leaves),
        'navigation_nodes': len(members - leaves),
        'nested_choices': sum(rows[k]['parent'] != '150' for k in leaves),
    }


def qa_plan(rows):
    _, leaves = branch(rows)
    cases = len(leaves) * 3 * 2
    batches = (cases + 25 - 1) // 25
    return {'test_cases': cases, 'review_batches': batches,
            'reviewer_hours': round(cases * 5 / 60, 2),
            'unused_batch_capacity': batches * 25 - cases}


def archive_audit(rows):
    members, leaves = branch(rows)
    return {
        'selectable_choices': len(leaves),
        'direct_choices': sum(rows[k]['parent'] == '150' for k in leaves),
        'nested_choices': sum(rows[k]['parent'] != '150' for k in leaves),
        'navigation_labels': sorted(rows[k]['name'] for k in members - leaves),
    }


class ReleaseTable(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows, self.current = [], None

    def handle_starttag(self, tag, attrs):
        if tag == 'tr':
            self.current = []

    def handle_data(self, data):
        if self.current is not None:
            self.current.append(data)

    def handle_endtag(self, tag):
        if tag == 'tr' and self.current is not None:
            self.rows.append(' '.join(' '.join(self.current).split()))
            self.current = None


def publisher_compatibility():
    parser = ReleaseTable()
    with open(src(RELEASE_PAGE, scenario=SPACE), encoding='utf-8') as stream:
        parser.feed(stream.read())
    release = next(row for row in parser.rows if 'Content Taxonomy 3.0' in row and 'June 2022' in row)
    if 'non-backwards compatible' in release:
        return 'Incompatible'
    if 'backwards compatible' in release:
        return 'Compatible'
    return 'Undetermined'


def launch_reconciliation(old, new):
    with duckdb.connect(src(f'duckdb/{SPACE}.duckdb', scenario=SPACE), read_only=True) as con:
        records = con.execute('SELECT unique_id, parent, name FROM audience_taxonomy_iab_content_taxonomy').fetchall()
    delivered = {str(k).strip(): {'parent': (p or '').strip(), 'name': n.strip()} for k, p, n in records}
    if delivered != new:
        raise ValueError('Delivered content taxonomy differs from its release snapshot')
    _, old_leaves = branch(old)
    _, new_leaves = branch(delivered)
    return {
        'selectable_choices': len(new_leaves),
        'retained_choices': len(old_leaves & new_leaves),
        'removed_choices': len(old_leaves - delivered.keys()),
        'relocated_choices': len((old_leaves & delivered.keys()) - new_leaves),
        'menu': {k: delivered[k]['name'] for k in sorted(new_leaves)},
        'publisher_compatibility': publisher_compatibility(),
    }


def solve(suffix):
    old = read_release('old')
    if suffix == 'c':
        new = read_release('new')
        answer = launch_reconciliation(old, new)
        naive = {'selectable_choices': len(branch(old)[1])}
    else:
        calculation = {'p1': inventory, 'p2': qa_plan, 'k': archive_audit}[suffix]
        answer = calculation(old)
        naive = calculation(read_release('new'))
    fingerprints = {field: {'correct': answer[field], 'naive': value, 'tol': 0,
                            'context': 'Old membership applied to the launch release' if suffix == 'c'
                            else 'Launch membership substituted for the archived release'}
                    for field, value in naive.items() if answer[field] != value}
    return {'answer': answer, 'fingerprints': fingerprints}


def emit(suffix):
    print(json.dumps(solve(suffix), sort_keys=True, separators=(',', ':')))


def _staffing_plan(rows, locales, devices, minutes, batch_capacity):
    """Compute a release-specific picker QA staffing plan from terminal choices."""
    _, leaves = branch(rows)
    test_cases = len(leaves) * locales * devices
    review_batches = (test_cases + batch_capacity - 1) // batch_capacity
    return {
        'test_cases': test_cases,
        'review_batches': review_batches,
        'reviewer_hours': round(test_cases * minutes / 60, 2),
        'unused_batch_capacity': review_batches * batch_capacity - test_cases,
    }


def solve_q(suffix):
    """Answers and counterfactual fingerprints for the scoped g11q tasks."""
    old = read_release('old')
    new = read_release('new')
    if suffix == 'c':
        answer = launch_reconciliation(old, new)
        naive = {'selectable_choices': len(branch(old)[1])}
    elif suffix == 'n1':
        answer = _staffing_plan(new, locales=4, devices=3, minutes=7, batch_capacity=30)
        naive = _staffing_plan(old, locales=4, devices=3, minutes=7, batch_capacity=30)
    elif suffix == 'n2':
        answer = _staffing_plan(new, locales=2, devices=5, minutes=6, batch_capacity=20)
        naive = _staffing_plan(old, locales=2, devices=5, minutes=6, batch_capacity=20)
    elif suffix == 'k':
        answer = _staffing_plan(old, locales=2, devices=2, minutes=5, batch_capacity=24)
        naive = _staffing_plan(new, locales=2, devices=2, minutes=5, batch_capacity=24)
    else:
        raise ValueError(f'unknown g11q suffix: {suffix}')
    fingerprints = {
        field: {'correct': answer[field], 'naive': value, 'tol': 0,
                'context': 'Old membership applied to the launch release' if suffix == 'c'
                else 'Launch membership substituted for the archived release'}
        for field, value in naive.items() if answer[field] != value
    }
    return {'answer': answer, 'fingerprints': fingerprints}


def emit_q(suffix):
    print(json.dumps(solve_q(suffix), sort_keys=True, separators=(',', ':')))


def release_as_of_s(request_date):
    """Resolve a planning date against the publisher's dated release history."""
    from datetime import datetime
    import re

    parser = ReleaseTable()
    with open(src(RELEASE_PAGE, scenario=SPACE), encoding='utf-8') as stream:
        parser.feed(stream.read())
    cutoff = datetime.strptime(request_date, '%Y-%m-%d')
    releases = []
    for row in parser.rows:
        match = re.match(
            r'Content Taxonomy (\d+\.\d+).*?([A-Z][a-z]+ \d{4})', row)
        if match:
            version, month = match.groups()
            published = datetime.strptime(month, '%B %Y')
            if published <= cutoff:
                releases.append((published, version))
    if not releases:
        raise ValueError('No publisher release predates the planning request')
    _, version = max(releases)
    relative = (
        'documents/audience_taxonomy/iab_audience_taxonomy/'
        f'content-taxonomy-{version}.tsv'
    )
    with open(src(relative, scenario=SPACE), encoding='utf-8-sig', newline='') as stream:
        next(stream)
        rows = csv.DictReader(stream, delimiter='\t')
        return {row['Unique ID'].strip(): {
            'parent': (row['Parent'] or '').strip(), 'name': row['Name'].strip(),
        } for row in rows if (row['Unique ID'] or '').strip()}


def counterfactuals_s(suffix):
    """Run identical business calculations under both documented memberships."""
    old = release_as_of_s('2021-01-15')
    new = release_as_of_s('2022-07-15')
    if suffix == 'c':
        return {'old': inventory(old), 'new': inventory(new)}
    plans = {
        'n1': dict(locales=4, devices=3, minutes=7, batch_capacity=30),
        'n2': dict(locales=2, devices=5, minutes=6, batch_capacity=20),
        'k': dict(locales=2, devices=2, minutes=5, batch_capacity=24),
    }
    if suffix not in plans:
        raise ValueError(f'Unknown pilot2 task suffix: {suffix}')
    return {period: _staffing_plan(rows, **plans[suffix])
            for period, rows in (('old', old), ('new', new))}


def solve_s(suffix):
    values = counterfactuals_s(suffix)
    period = 'old' if suffix == 'k' else 'new'
    other = 'new' if period == 'old' else 'old'
    answer, naive = values[period], values[other]
    context = ('Later membership substituted for the archived planning context'
               if period == 'old' else
               'Archived membership carried into the later planning context')
    fingerprints = {
        field: {'correct': answer[field], 'naive': value,
                'tol': 0.01 if field == 'reviewer_hours' else 0.1,
                'context': context}
        for field, value in naive.items() if answer[field] != value
    }
    return {'answer': answer, 'fingerprints': fingerprints}


def emit_s(suffix):
    print(json.dumps(solve_s(suffix), sort_keys=True, separators=(',', ':')))
