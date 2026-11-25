"""Enrollment funding calculations for the batch IPEDS targets."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
from pathlib import Path

import duckdb
import openpyxl


def funding_population(year, state, student_level, public_only=False):
    root = Path(f'{_DATA_ROOT}/ipeds/output')
    book = openpyxl.load_workbook(
        root / 'documents/schema_spec/data_dictionary/EFFY2024_dict.xlsx',
        read_only=True, data_only=True,
    )
    codes = {
        row[1]: str(row[2]) for row in book['Frequencies'].values
        if row[1] in ('EFFYLEV', 'LSTUDY') and row[3] == student_level
    }
    book.close()
    assert set(codes) == {'EFFYLEV', 'LSTUDY'}
    enrollment = str(root / f'datasets/raw/EFFY/year={year}/part-0.parquet')
    directory = str(root / f'datasets/raw/HD/year={year}/part-0.parquet')
    with duckdb.connect() as con:
        con.execute('''CREATE TEMP TABLE cohort AS
            SELECT TRIM(e.UNITID) AS unitid,
                   TRIM(e.EFFYLEV) = ? AS overall_row,
                   TRY_CAST(e.EFYTOTLT AS BIGINT) AS students,
                   TRY_CAST(e.EFYTOTLM AS BIGINT) AS men,
                   TRY_CAST(e.EFYTOTLW AS BIGINT) AS women
            FROM read_parquet(?) e
            JOIN read_parquet(?) h ON TRIM(e.UNITID) = TRIM(h.UNITID)
            WHERE TRIM(e.LSTUDY) = ? AND TRIM(h.STABBR) = ?
              AND (NOT ? OR TRIM(h.CONTROL) = '1')''',
            [codes['EFFYLEV'], enrollment, directory, codes['LSTUDY'],
             state, public_only])
        rows, institutions, invalid = con.execute('''SELECT
            COUNT(*) FILTER (WHERE overall_row),
            COUNT(DISTINCT unitid),
            COUNT(*) FILTER (WHERE students IS NULL OR men IS NULL OR women IS NULL
                            OR students < 0 OR men < 0 OR women < 0)
            FROM cohort''').fetchone()
        assert rows == institutions and rows > 0
        assert invalid == 0
        populations = {}
        for name, predicate in [('correct', 'overall_row'), ('naive', 'TRUE')]:
            populations[name] = con.execute(f'''SELECT unitid,
                SUM(students)::BIGINT, SUM(men)::BIGINT, SUM(women)::BIGINT
                FROM cohort WHERE {predicate} GROUP BY unitid ORDER BY unitid''').fetchall()
    return populations


def graduate_aid_answer(population, dollars_per_student):
    students = sum(row[1] for row in population)
    return {
        'graduate_students': students,
        'men': sum(row[2] for row in population),
        'women': sum(row[3] for row in population),
        'aid_budget_usd': students * dollars_per_student,
    }


def outreach_reserve_answer(population, minimum_students, dollars_per_student, ceiling):
    eligible = [row for row in population if row[1] >= minimum_students]
    students = sum(row[1] for row in eligible)
    budget = students * dollars_per_student
    return {
        'eligible_institutions': len(eligible),
        'covered_undergraduates': students,
        'reserve_usd': budget,
        'funding_assessment': ('Within the reserve ceiling' if budget <= ceiling
                               else 'Additional funding needed'),
    }


def compute_kdependent_funding(task_id):
    if task_id == 'ipeds.g11k_ip-r2-02_t1':
        populations = funding_population(2024, 'TX', 'Graduate')
        answers = {name: graduate_aid_answer(rows, 75)
                   for name, rows in populations.items()}
        context = ('Treat every graduate study-level row as a disjoint enrollment '
                   'group, pooling annual totals with full-time and part-time detail.')
    elif task_id == 'ipeds.g11k_ip-r2-02_t2':
        populations = funding_population(2022, 'FL', 'Undergraduate', public_only=True)
        answers = {name: outreach_reserve_answer(rows, 10000, 25, 25000000)
                   for name, rows in populations.items()}
        context = ('Sum all undergraduate study-level rows within each institution '
                   'before applying eligibility, treating overlapping detailed '
                   'categories as disjoint populations.')
    else:
        raise ValueError(task_id)
    answer, naive = answers['correct'], answers['naive']
    fingerprints = {
        field: {'correct': value, 'naive': naive[field],
                'tol': 0.5 if isinstance(value, int) else 0,
                'context': context}
        for field, value in answer.items()
    }
    return {'task_id': task_id, 'answer': answer, 'fingerprints': fingerprints}


def print_kdependent_funding(task_id):
    print(json.dumps(compute_kdependent_funding(task_id), sort_keys=True, separators=(',', ':')))
