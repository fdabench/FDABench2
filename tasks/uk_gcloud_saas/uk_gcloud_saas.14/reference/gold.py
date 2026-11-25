import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from a9f_gold_core import connection, duration_balance, policy_terms

if __name__ == "__main__":
    answer, fingerprints = duration_balance('2018-Q3', '2026-Q2', '14', False)
    with connection() as c:
        rows = c.execute('''
            SELECT duration_months
            FROM fact_procurement_award
            WHERE slice_key BETWEEN ? AND ?
        ''', ['2018-Q3', '2026-Q2']).fetchall()
    numeric = []
    for (value,) in rows:
        try:
            numeric.append(float(value))
        except (TypeError, ValueError):
            pass
    compliant_48 = sum(value <= answer['maximum_months'] for value in numeric)
    initial_months, _ = policy_terms('14')
    compliant_initial = sum(value <= initial_months for value in numeric)
    fingerprints.update({
        'numeric_duration_rows': {
            'correct': len(numeric), 'naive': None, 'tol': 0,
            'context': 'duration rows',
        },
        'compliant_rows_48_months': {
            'correct': compliant_48, 'naive': compliant_initial, 'tol': 0,
            'context': 'compliant rows',
        },
        'naive_rows_36_months': {
            'correct': compliant_initial, 'naive': compliant_48, 'tol': 0,
            'context': 'initial-term rows',
        },
        'over_cap_rows': {
            'correct': len(numeric) - compliant_48, 'naive': 0, 'tol': 0,
            'context': 'over-cap rows',
        },
    })
    print(json.dumps({"task_id": 'uk_gcloud_saas.14', "answer": answer, "fingerprints": fingerprints},sort_keys=True,separators=(",", ":")))
