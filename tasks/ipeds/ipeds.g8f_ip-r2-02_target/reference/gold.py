#!/usr/bin/env python3
"""Prioritize an institution assurance queue, using actual release provenance."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
from pathlib import Path
import duckdb
import openpyxl

ROOT = Path(f'{_DATA_ROOT}/ipeds/output')
wb = openpyxl.load_workbook(ROOT / 'documents/schema_spec/data_dictionary/EFFY2024_dict.xlsx',
                          read_only=True, data_only=True)
variables = list(wb['Varlist'].values)
status_column = next(r[5] for r in variables if len(r) > 5 and r[1] == 'EFYTOTLT')
reported_code = next(r[0] for r in wb['Imputation values'].values if r[1] == 'Reported')
total_level = next(r[2] for r in wb['Frequencies'].values
                   if r[1] == 'EFFYALEV' and r[3] == 'All students total')
wb.close()
c = duckdb.connect()
effy = str(ROOT / 'datasets/raw/EFFY/year=2024/part-0.parquet')
hd = str(ROOT / 'datasets/raw/HD/year=2024/part-0.parquet')
columns = c.read_parquet(effy).columns
status_expr = f'TRIM(e."{status_column}")' if status_column in columns else 'NULL::VARCHAR'
c.execute(f"""CREATE TEMP TABLE cohort AS
    SELECT TRIM(h.UNITID) AS unitid, h.INSTNM AS institution_name,
           TRY_CAST(e.EFYTOTLT AS BIGINT) AS enrollment, {status_expr} AS status
    FROM read_parquet(?) h JOIN read_parquet(?) e
      ON TRIM(h.UNITID) = TRIM(e.UNITID)
    WHERE TRIM(h.STABBR) = 'NY' AND TRIM(h.CONTROL) = '1'
      AND TRIM(e.EFFYALEV) = ?""", [hd, effy, total_level])
n, distinct_n, measured_n, total = c.execute(
    'SELECT COUNT(*), COUNT(DISTINCT unitid), COUNT(enrollment), SUM(enrollment) FROM cohort'
).fetchone()
assert n == distinct_n == measured_n
unknown = c.execute('SELECT COUNT(*) FROM cohort WHERE status IS NULL OR status = ?', ['']).fetchone()[0]
reported_total = c.execute('SELECT SUM(enrollment) FROM cohort WHERE status = ?', [reported_code]).fetchone()[0]
followup = c.execute('SELECT COUNT(*) FROM cohort WHERE status IS DISTINCT FROM ?', [reported_code]).fetchone()[0]
queue = c.execute("""SELECT unitid, institution_name, enrollment FROM cohort
    WHERE status IS DISTINCT FROM ? ORDER BY enrollment DESC, unitid ASC LIMIT 5""",
    [reported_code]).fetchall()
answer = {
    'published_enrollment': total,
    'attributable_enrollment': None if unknown else (reported_total or 0),
    'institutions_for_review': followup,
    'priority_institutions': [{'unitid': u, 'institution_name': name, 'enrollment': enrollment}
                              for u, name, enrollment in queue],
    'release_decision': 'Hold for review' if unknown else
                        ('Proceed with limitations' if followup else 'Proceed'),
}
assumed_reported = c.execute('SELECT SUM(enrollment) FROM cohort WHERE enrollment IS NOT NULL').fetchone()[0]
assumed_followup = c.execute('SELECT COUNT(*) FROM cohort WHERE enrollment IS NULL').fetchone()[0]
all_levels = c.execute("""SELECT SUM(TRY_CAST(e.EFYTOTLT AS BIGINT))
    FROM read_parquet(?) e JOIN cohort p ON TRIM(e.UNITID) = p.unitid""", [effy]).fetchone()[0]
fingerprints = {
    'numeric_implies_reported': {'field': 'attributable_enrollment',
        'correct': answer['attributable_enrollment'], 'naive': assumed_reported, 'tol': 0,
        'context': 'Treat every numeric enrollment as reported when the status column is absent.'},
    'empty_followup_queue': {'field': 'institutions_for_review', 'correct': followup,
        'naive': assumed_followup, 'tol': 0, 'context': 'Only request provenance when the enrollment itself is missing.'},
    'overlapping_levels': {'field': 'published_enrollment', 'correct': total, 'naive': all_levels,
        'tol': 0, 'context': 'Add institution totals and overlapping undergraduate attendance/degree subgroups.'},
}
c.close()
print(json.dumps({'task_id': 'ipeds.g8f_ip-r2-02_target', 'answer': answer,
                  'fingerprints': fingerprints}, sort_keys=True, separators=(',', ':')))
