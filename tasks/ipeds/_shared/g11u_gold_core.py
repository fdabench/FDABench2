import csv
import re
from datetime import datetime

import duckdb
import openpyxl

import sys, os; sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_shared")); from sources import src


def _labels(workbook):
    labels = {}
    for row in workbook['Frequencies'].values:
        if len(row) >= 4:
            labels.setdefault(row[1], {})[str(row[2])] = row[3]
    return labels


def _label_code(labels, column, wanted):
    matches = [key for key, value in labels[column].items() if value == wanted]
    if len(matches) != 1:
        raise ValueError(f'Ambiguous dictionary label: {column}: {wanted}')
    return matches[0]


def old_period_research_census(task_id):
    suffix = task_id.rsplit('_', 1)[-1]
    scope = {
        'p1': ['Mid East DE DC MD NJ NY PA', 'New England CT ME MA NH RI VT'],
        'p2': ['Great Lakes IL IN MI OH WI', 'Plains IA KS MN MO NE ND SD'],
    }[suffix]

    workbook = openpyxl.load_workbook(
        src('documents/schema_spec/data_dictionary/HD2024_dict.xlsx', scenario='ipeds'),
        read_only=True,
        data_only=True,
    )
    try:
        variables = {
            row[1]: row[-1]
            for row in workbook['Varlist'].values
            if len(row) >= 6 and isinstance(row[1], str)
        }
        old_candidates = [
            (int(re.search(r'\d{4}', title)[0]), name)
            for name, title in variables.items()
            if isinstance(title, str)
            and re.search(r'Carnegie Classification \d{4}:\s*Basic$', title)
        ]
        new_candidates = [
            (int(re.search(r'\d{4}', title)[0]), name)
            for name, title in variables.items()
            if isinstance(title, str)
            and re.search(r'Carnegie Classification \d{4}:\s*Research Activity Designation$', title)
        ]
        old_year, old_column = sorted(old_candidates)[-1]
        new_year, new_column = sorted(new_candidates)[-1]
        labels = _labels(workbook)
    finally:
        workbook.close()

    old_r1 = _label_code(labels, old_column, 'Doctoral Universities: Highest Research Activity')
    old_r2 = _label_code(labels, old_column, 'Doctoral Universities: Higher Research Activity')
    new_r1 = _label_code(labels, new_column, 'Research 1: Very High Spending and Doctorate Production')
    new_r2 = _label_code(labels, new_column, 'Research 2: High Spending and Doctorate Production')
    public = _label_code(labels, 'CONTROL', 'Public')
    nonprofit = _label_code(labels, 'CONTROL', 'Private not-for-profit')
    regions = [_label_code(labels, 'OBEREG', value) for value in scope]

    with open(src('schema/data_dictionary/tables.csv', scenario='ipeds'), newline='') as handle:
        table = next(row for row in csv.DictReader(handle) if row['TableName'] == 'HD2024')
    release = datetime.strptime(table['Release_date'], '%B %Y')
    assert old_year <= 2024 < new_year <= release.year
    data_year = re.search(r'\d{4}', table['TableName'])[0]
    data_path = src(f'datasets/raw/HD/year={data_year}/part-0.parquet', scenario='ipeds')

    region_filter = 'OBEREG IN (' + ','.join('?' for _ in regions) + ')'
    query = (
        'SELECT count(*) FILTER (WHERE "{column}" = ?), '
        'count(*) FILTER (WHERE "{column}" = ?), '
        'count(*) FILTER (WHERE "{column}" = ? AND CONTROL = ?), '
        'count(*) FILTER (WHERE "{column}" = ? AND CONTROL = ?) '
        'FROM read_parquet(?) WHERE ' + region_filter
    )
    params_tail = [data_path, *regions]
    with duckdb.connect() as connection:
        old_values = connection.execute(
            query.format(column=old_column),
            [old_r1, old_r2, old_r1, public, old_r1, nonprofit, *params_tail],
        ).fetchone()
        new_values = connection.execute(
            query.format(column=new_column),
            [new_r1, new_r2, new_r1, public, new_r1, nonprofit, *params_tail],
        ).fetchone()

    fields = ['r1_institutions', 'r2_institutions', 'public_r1', 'private_nonprofit_r1']
    old_answer = dict(zip(fields, (int(value) for value in old_values)))
    new_answer = dict(zip(fields, (int(value) for value in new_values)))
    fingerprints = {
        field: {
            'field': field,
            'correct': old_answer[field],
            'naive': new_answer[field],
            'tol': 0.1,
            'context': 'Research-peer census under the classification used for the December 2024 planning request',
        }
        for field in fields
    }
    return {'task_id': task_id, 'answer': old_answer, 'fingerprints': fingerprints}
