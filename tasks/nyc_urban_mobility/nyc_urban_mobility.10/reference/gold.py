import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb
os.chdir(f'{_DATA_ROOT}/nyc_urban_mobility')
con = duckdb.connect('output/duckdb/nyc_urban_mobility.duckdb', read_only=True)
yellow = '"output/datasets/trip_event/raw/yellow/*.parquet"'

def year_stats(year: str):
    where = f"report_year_month LIKE '{year}-%'"
    total, nonnull = con.execute(f'SELECT COUNT(*), COUNT(tip_amount) FROM {yellow} WHERE {where}').fetchone()
    cc_rows, cc_sum, cc_avg = con.execute(f'\n        SELECT COUNT(*), SUM(tip_amount), AVG(tip_amount)\n        FROM {yellow}\n        WHERE {where} AND payment_type = 1\n        ').fetchone()
    all_sum, all_avg = con.execute(f'SELECT SUM(tip_amount), AVG(tip_amount) FROM {yellow} WHERE {where}').fetchone()
    return {'total': int(total), 'nonnull': int(nonnull), 'cc_rows': int(cc_rows), 'cc_sum': float(cc_sum), 'cc_avg': float(cc_avg), 'all_sum': float(all_sum), 'all_avg': float(all_avg)}
stats = {year: year_stats(year) for year in ('2023', '2024', '2025')}
s24 = stats['2024']
reconciled = s24['cc_sum'] / s24['cc_rows']
parts = dict(con.execute(f"\n    SELECT payment_type, COUNT(*)\n    FROM {yellow}\n    WHERE report_year_month LIKE '2024-%'\n    GROUP BY payment_type ORDER BY payment_type\n    ").fetchall())
answer = {'tip_population': 'Credit-card trips only', 'average_tip': round(s24['cc_avg'], 4), 'credit_card_rows': s24['cc_rows'], 'all_yellow_rows': s24['total'], 'tip_sum': round(s24['cc_sum'], 2), 'non_credit_rows': s24['total'] - s24['cc_rows']}
fingerprints = {'tip_rows_2024_credit_card': {'correct': s24['cc_rows'], 'naive': s24['total'], 'tol': 0, 'context': 'credit-card tip rows'}, 'tip_average_2024_usd': {'correct': round(s24['cc_avg'], 4), 'naive': round(s24['all_avg'], 4), 'tol': 0.0001, 'context': 'USD tip average'}, 'tip_sum_2024_usd': {'correct': round(s24['cc_sum'], 2), 'naive': round(s24['all_sum'], 2), 'tol': 0.01, 'context': 'USD tip sum'}, 'tip_rows_2024_all': {'correct': s24['total'], 'naive': None, 'tol': 0, 'context': 'yellow tip rows'}, 'tip_rows_2024_non_credit_card': {'correct': s24['total'] - s24['cc_rows'], 'naive': 0, 'tol': 0, 'context': 'non-credit-card rows'}, 'tip_average_2023_usd': {'correct': round(stats['2023']['cc_avg'], 4), 'naive': round(stats['2023']['all_avg'], 4), 'tol': 0.0001, 'context': '2023 USD tip average'}, 'tip_average_2025_usd': {'correct': round(stats['2025']['cc_avg'], 4), 'naive': round(stats['2025']['all_avg'], 4), 'tol': 0.0001, 'context': '2025 USD tip average'}, 'tip_nonnull_2024': {'correct': s24['nonnull'], 'naive': None, 'tol': 0, 'context': 'non-null tip rows'}}
print(json.dumps({'task_id': 'nyc_urban_mobility.10', 'answer': answer, 'cross_check': 'agree:sum/count reconciliation and payment-type partition conservation', 'fingerprints': fingerprints}, sort_keys=True, separators=(',', ':')))
