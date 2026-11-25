"""Published attendance budgets selected by the documented release date."""

import json
import re
from datetime import datetime
from pathlib import Path

import duckdb
import openpyxl

import sys, os; sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_shared")); from sources import src


def cost_release_metadata():
    evidence = 'documents/schema_spec/data_dictionary/IPEDS202425Tablesdoc.xlsx'
    workbook = openpyxl.load_workbook(src(evidence, scenario='ipeds'),
                                     read_only=True, data_only=True)
    try:
        def records(prefix):
            sheet = next(sheet for sheet in workbook if sheet.title.startswith(prefix))
            rows = iter(sheet.values)
            headers = next(rows)
            return [dict(zip(headers, row)) for row in rows]

        table = next(row for row in records('tables')
                     if row['TableName'].startswith('COST1_'))
        variables = [row for row in records('varTable')
                     if row['TableName'] == table['TableName']]
    finally:
        workbook.close()
    current_year = int(re.search(r'\d{4}', table['YearCoverage'])[0])
    titles = {
        'resident': 'Published in-state tuition and fees',
        'nonresident': 'Published out-of-state tuition and fees',
        'books': 'Books and supplies',
        'housing': 'On campus, food and housing',
        'other': 'On campus, other expenses',
    }
    columns = {}
    for rule, year in [('old', current_year - 1), ('new', current_year)]:
        academic_year = f'{year}-{str(year + 1)[-2:]}'
        columns[rule] = {}
        for component, title in titles.items():
            matches = [row['VarName'] for row in variables
                       if row['VarTitle'] == f'{title} {academic_year}'
                       and re.fullmatch(r'chg\d+ay\d+', row['VarName'], re.IGNORECASE)]
            if len(matches) != 1:
                raise ValueError(f'Ambiguous cost definition: {title} {academic_year}')
            columns[rule][component] = matches[0]
    return {
        'evidence': 'output/' + evidence,
        'release_date': table['Release_date'],
        'current_year': current_year,
        'columns': columns,
        'data': f'datasets/raw/Cost1/year={current_year}/part-0.parquet',
        'directory': f'datasets/raw/HD/year={current_year}/part-0.parquet',
    }


def attendance_budget(task_id):
    task_path = Path(__file__).resolve().parents[1] / task_id / 'reference' / 'task_full.json'
    task = json.loads(task_path.read_text())
    question = task['question']
    metadata = cost_release_metadata()
    dates = re.findall(r'\b[A-Z][a-z]+ \d{1,2}, \d{4}\b', question)
    context_date = datetime.strptime(dates[-1], '%B %d, %Y')
    release_date = datetime.strptime(metadata['release_date'], '%B %Y')
    if (context_date.year, context_date.month) == (release_date.year, release_date.month):
        raise ValueError('Release metadata does not establish the day within its month')
    selected = 'old' if context_date < release_date else 'new'
    if selected != task['period']:
        raise ValueError('Task period disagrees with the request context and release notice')
    values = {}
    with duckdb.connect() as connection:
        directory = connection.execute(
            'SELECT UNITID, INSTNM FROM read_parquet(?)',
            [src(metadata['directory'], scenario='ipeds')],
        ).fetchall()
        matches = [unitid for unitid, name in directory if name in question]
        if len(matches) != 1:
            raise ValueError('The request must identify one directory institution')
        for rule, columns in metadata['columns'].items():
            projection = ', '.join(f'TRY_CAST("{column}" AS BIGINT)'
                                   for column in columns.values())
            rows = connection.execute(
                f'SELECT {projection} FROM read_parquet(?) WHERE UNITID = ?',
                [src(metadata['data'], scenario='ipeds'), matches[0]],
            ).fetchall()
            if len(rows) != 1 or any(value is None or value < 0 for value in rows[0]):
                raise ValueError('Budget requires one complete published cost record')
            costs = dict(zip(columns, rows[0]))
            living = sum(costs[key] for key in ('books', 'housing', 'other'))
            values[rule] = {
                'resident_tuition_fees_usd': costs['resident'],
                'nonresident_tuition_fees_usd': costs['nonresident'],
                'resident_on_campus_budget_usd': costs['resident'] + living,
                'nonresident_on_campus_budget_usd': costs['nonresident'] + living,
            }
    other = 'new' if selected == 'old' else 'old'
    fingerprints = {
        field: {'field': field, 'correct': value, 'naive': values[other][field],
                'tol': 1, 'context': 'Published attendance budget under the other reference year'}
        for field, value in values[selected].items()
    }
    return {'task_id': task_id, 'answer': values[selected], 'fingerprints': fingerprints}
