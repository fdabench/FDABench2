import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
from decimal import Decimal, ROUND_HALF_UP
import duckdb
SCENARIO = f'{_DATA_ROOT}/uk_gcloud_saas'
DB = 'output/duckdb/uk_gcloud_saas.duckdb'
TABLE = 'fact_dept_spend_over25k'
TASK_ID = 'uk_gcloud_saas.04'

def main():
    os.chdir(SCENARIO)
    con = duckdb.connect(DB, read_only=True)
    row = con.execute(f"\n        SELECT\n          COUNT(*) AS total_rows,\n          COUNT(*) FILTER (\n            WHERE TRY_CAST(REGEXP_REPLACE(TRIM(amount_gbp), '[^0-9.-]', '', 'g') AS DECIMAL(20,2)) IS NOT NULL\n          ) AS usable_amount_rows,\n          SUM(TRY_CAST(REGEXP_REPLACE(TRIM(amount_gbp), '[^0-9.-]', '', 'g') AS DECIMAL(20,2))) AS parsed_total,\n          COUNT(*) FILTER (WHERE amount_gbp IS NULL) AS followup_rows,\n          COUNT(*) FILTER (WHERE TRY_CAST(amount_gbp AS DECIMAL(20,2)) IS NOT NULL) AS naive_included,\n          SUM(TRY_CAST(amount_gbp AS DECIMAL(20,2))) AS naive_total,\n          COUNT(*) FILTER (\n            WHERE amount_gbp IS NOT NULL\n              AND TRY_CAST(amount_gbp AS DECIMAL(20,2)) IS NULL\n              AND TRY_CAST(REGEXP_REPLACE(TRIM(amount_gbp), '[^0-9.-]', '', 'g') AS DECIMAL(20,2)) IS NOT NULL\n          ) AS currency_rejected_rows\n        FROM {TABLE}\n        ").fetchone()
    total_rows, usable_amount_rows, parsed_total, followup_rows, naive_included, naive_total, currency_rejected_rows = row
    total_rows = int(total_rows)
    usable_amount_rows = int(usable_amount_rows)
    followup_rows = int(followup_rows)
    naive_included = int(naive_included)
    currency_rejected_rows = int(currency_rejected_rows)
    parsed_total = Decimal(str(parsed_total)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    naive_total = Decimal(str(naive_total)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    partition_sum = int(con.execute(f"\n        SELECT SUM(n)\n        FROM (\n          SELECT\n            CASE WHEN amount_gbp IS NULL THEN 'review' ELSE 'parseable_candidate' END AS status,\n            COUNT(*) AS n\n          FROM {TABLE}\n          GROUP BY 1\n        )\n        ").fetchone()[0])
    records = con.execute(f'SELECT amount_gbp FROM {TABLE} ORDER BY department, entity, return_month_iso, payment_date, supplier_name, amount_gbp').fetchall()
    py_total = Decimal('0')
    py_included = 0
    py_review = 0
    py_currency_rejected = 0
    for raw, in records:
        if raw is None:
            py_review += 1
            continue
        cleaned = ''.join((ch for ch in str(raw).strip() if ch.isdigit() or ch in '.-'))
        if not cleaned or cleaned in {'-', '.', '-.'}:
            py_review += 1
            continue
        py_total += Decimal(cleaned)
        py_included += 1
        if ',' in str(raw) or '£' in str(raw):
            py_currency_rejected += 1
    py_total = py_total.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    assert naive_included == 29
    assert total_rows == usable_amount_rows + followup_rows
    assert partition_sum == total_rows
    assert (py_total, py_included, py_review, py_currency_rejected) == (parsed_total, usable_amount_rows, followup_rows, currency_rejected_rows)
    assert parsed_total != naive_total
    assert usable_amount_rows != naive_included
    answer = {'usable_spend_total_gbp': float(parsed_total), 'usable_amount_rows': usable_amount_rows, 'total_rows': total_rows, 'followup_rows': followup_rows, 'quality_observations': [{'defect_kind': 'currency_formatted_amounts_rejected_by_direct_cast', 'location': 'fact_dept_spend_over25k.amount_gbp', 'magnitude': currency_rejected_rows}, {'defect_kind': 'missing_amount_values', 'location': 'fact_dept_spend_over25k.amount_gbp', 'magnitude': followup_rows}]}
    fingerprints = {'total_rows': {'correct': total_rows, 'naive': None, 'tol': 0, 'context': 'extract rows'}, 'parsed_rows': {'correct': usable_amount_rows, 'naive': naive_included, 'tol': 0, 'context': 'parsed rows'}, 'followup_rows': {'correct': followup_rows, 'naive': total_rows - naive_included, 'tol': 0, 'context': 'review rows'}, 'usable_spend_total_gbp': {'correct': float(parsed_total), 'naive': float(naive_total), 'tol': 0.01, 'context': 'GBP total'}, 'currency_rejected_rows': {'correct': currency_rejected_rows, 'naive': 0, 'tol': 0, 'context': 'currency-formatted rows'}, 'partition_rows': {'correct': partition_sum, 'naive': None, 'tol': 0, 'context': 'partition rows'}}
    print(json.dumps({'task_id': TASK_ID, 'answer': answer, 'cross_check': 'agree:SQL cleaned parse and ordered Decimal recomputation', 'fingerprints': fingerprints}, sort_keys=True, separators=(',', ':')))
if __name__ == '__main__':
    main()
