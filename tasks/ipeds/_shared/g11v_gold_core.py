import duckdb
import sys, os; sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_shared")); from sources import src

def effy(year): return src(f'datasets/raw/EFFY/year={year}/part-0.parquet')
def category_counts(year, col):
 c=duckdb.connect(); rows=c.execute(f"select {col}, count(*) from read_parquet(?) group by 1 order by 1",[effy(year)]).fetchall(); c.close(); return {str(k):int(v) for k,v in rows}


def pilot2_research_census(task_id):
    import csv
    import re
    from datetime import datetime
    import openpyxl

    suffix = task_id.rsplit('_', 1)[-1]
    regions = {'c': [], 'n1': ['Southeast AL AR FL GA KY LA MS NC SC TN VA WV',
                             'Southwest AZ NM OK TX'],
               'n2': ['Great Lakes IL IN MI OH WI', 'Plains IA KS MN MO NE ND SD'],
               'k': []}[suffix]
    evidence = 'documents/schema_spec/data_dictionary/HD2024_dict.xlsx'
    workbook = openpyxl.load_workbook(src(evidence, scenario='ipeds'),
                                     read_only=True, data_only=True)
    try:
        variables = {row[1]: row[-1] for row in workbook['Varlist'].values
                     if len(row) >= 6 and isinstance(row[1], str)}
        candidates = {}
        for name, title in variables.items():
            if isinstance(title, str) and re.search(
                    r'Carnegie Classification \d{4}:\s*(Basic|Research Activity Designation)$', title):
                candidates[int(re.search(r'\d{4}', title)[0])] = name
        old_year, new_year = sorted(candidates)[-2:]
        old_column, new_column = candidates[old_year], candidates[new_year]
        labels = {}
        for row in workbook['Frequencies'].values:
            if len(row) >= 4:
                labels.setdefault(row[1], {})[str(row[2])] = row[3]
    finally:
        workbook.close()

    def code(column, label):
        matches = [key for key, value in labels[column].items() if value == label]
        if len(matches) != 1:
            raise ValueError(f'Ambiguous dictionary label: {column}: {label}')
        return matches[0]

    definitions = {
        'old': (old_column,
                code(old_column, 'Doctoral Universities: Highest Research Activity'),
                code(old_column, 'Doctoral Universities: Higher Research Activity')),
        'new': (new_column,
                code(new_column, 'Research 1: Very High Spending and Doctorate Production'),
                code(new_column, 'Research 2: High Spending and Doctorate Production')),
    }
    with open(src('schema/data_dictionary/tables.csv', scenario='ipeds'), newline='') as handle:
        table = next(row for row in csv.DictReader(handle) if row['TableName'] == 'HD2024')
    release = datetime.strptime(table['Release_date'], '%B %Y')
    assert old_year <= 2024 < new_year <= release.year
    assert release <= datetime(2025, 10, 1)
    data_year = re.search(r'\d{4}', table['TableName'])[0]
    data_path = src(f'datasets/raw/HD/year={data_year}/part-0.parquet', scenario='ipeds')
    region_codes = [code('OBEREG', region) for region in regions]
    public = code('CONTROL', 'Public')
    private = code('CONTROL', 'Private not-for-profit')
    values = {}
    with duckdb.connect() as connection:
        for rule, (column, r1, r2) in definitions.items():
            region_filter = ''
            if region_codes:
                region_filter = ' WHERE OBEREG IN (' + ','.join('?' for _ in region_codes) + ')'
            row = connection.execute(
                f'SELECT count(*) FILTER (WHERE "{column}" = ?), '
                f'count(*) FILTER (WHERE "{column}" = ?), '
                f'count(*) FILTER (WHERE "{column}" = ? AND CONTROL = ?), '
                f'count(*) FILTER (WHERE "{column}" = ? AND CONTROL = ?) '
                'FROM read_parquet(?)' + region_filter,
                [r1, r2, r1, public, r1, private, data_path, *region_codes],
            ).fetchone()
            values[rule] = dict(zip(
                ['r1_institutions', 'r2_institutions', 'public_r1', 'private_nonprofit_r1'], row))
    selected = 'old' if suffix == 'k' else 'new'
    other = 'new' if selected == 'old' else 'old'
    fingerprints = {
        field: {'field': field, 'correct': value, 'naive': values[other][field],
                'tol': 0.1, 'context': 'Carnegie research census under the other classification baseline'}
        for field, value in values[selected].items()
    }
    return {'task_id': task_id, 'answer': values[selected], 'fingerprints': fingerprints}
