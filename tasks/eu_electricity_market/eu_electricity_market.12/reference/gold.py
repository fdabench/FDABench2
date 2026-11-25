import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import math
import os

import duckdb


TASK_ID = "eu_electricity_market.12"
SCENARIO_ROOT = f"{_DATA_ROOT}/eu_electricity_market"
DB = os.path.join(SCENARIO_ROOT, "output/duckdb/eu_electricity_market.duckdb")


def main():
    os.chdir(SCENARIO_ROOT)
    con = duckdb.connect(DB, read_only=True)

    rows = con.execute(
        """
        SELECT nrg_bal, CAST(value_terajoule AS DOUBLE) AS value_tj
        FROM regulation_eurostat
        WHERE geo = 'DE' AND year = '2024' AND siec = 'C0220'
          AND unit = 'TJ'
          AND nrg_bal IN ('GIC', 'FC_E', 'TI_E', 'NRG_E', 'DL')
        ORDER BY nrg_bal
        """
    ).fetchall()
    assert rows == [
        ('DL', 0.0),
        ('FC_E', 5759.542),
        ('GIC', 829394.732),
        ('NRG_E', 4860.852),
        ('TI_E', 833245.109),
    ]
    assert len(rows) == 5
    values = {code: value for code, value in rows}
    assert set(values) == {'GIC', 'FC_E', 'TI_E', 'NRG_E', 'DL'}

    all_unit_rows = con.execute(
        """
        SELECT COUNT(*)
        FROM regulation_eurostat
        WHERE geo = 'DE' AND year = '2024' AND siec = 'C0220'
          AND nrg_bal IN ('GIC', 'FC_E', 'TI_E', 'NRG_E', 'DL')
        """
    ).fetchone()[0]
    assert all_unit_rows == 15

    inland = values['GIC']
    observed_gross = math.fsum(values[k] for k in ('FC_E', 'TI_E', 'NRG_E', 'DL'))
    residual = inland - observed_gross
    assert round(inland, 3) == 829394.732
    assert round(observed_gross, 3) == 843865.503
    assert round(residual, 3) == -14470.771

    answer = {
        'statistical_difference': round(residual, 3),
        'direction': 'negative' if residual < 0 else ('positive' if residual > 0 else 'zero'),
        'tj_component_rows': int(len(rows)),
        'inland_consumption_tj': round(inland, 3),
        'observed_gross_tj': round(observed_gross, 3),
    }

    check = con.execute(
        """
        SELECT
          SUM(CASE WHEN nrg_bal = 'GIC' THEN CAST(value_terajoule AS DOUBLE) ELSE 0 END),
          SUM(CASE WHEN nrg_bal IN ('FC_E','TI_E','NRG_E','DL')
                   THEN CAST(value_terajoule AS DOUBLE) ELSE 0 END)
        FROM regulation_eurostat
        WHERE geo = 'DE' AND year = '2024' AND siec = 'C0220' AND unit = 'TJ'
        """
    ).fetchone()
    assert round(check[0], 3) == round(inland, 3)
    assert round(check[1], 3) == round(observed_gross, 3)
    assert round(check[0] - check[1], 3) == answer['statistical_difference']

    mixed = con.execute(
        """
        SELECT nrg_bal, SUM(CAST(value_terajoule AS DOUBLE)) AS v
        FROM regulation_eurostat
        WHERE geo = 'DE' AND year = '2024' AND siec = 'C0220'
          AND nrg_bal IN ('GIC', 'FC_E', 'TI_E', 'NRG_E', 'DL')
        GROUP BY nrg_bal ORDER BY nrg_bal
        """
    ).fetchall()
    assert len(mixed) == 5
    mixed_values = {code: value for code, value in mixed}
    mixed_residual = mixed_values['GIC'] - math.fsum(
        mixed_values[k] for k in ('FC_E', 'TI_E', 'NRG_E', 'DL')
    )
    assert round(mixed_residual, 3) == -18836.058
    naive_component_sum = observed_gross
    assert round(naive_component_sum, 3) == 843865.503
    assert round(residual, 3) != round(mixed_residual, 3)
    assert round(residual, 3) != round(naive_component_sum, 3)

    fingerprints = {
        'tj_component_rows': {'correct': len(rows), 'naive': int(all_unit_rows), 'tol': 0, 'context': 'TJ rows'},
        'inland_consumption_tj': {'correct': round(inland, 3), 'naive': round(mixed_values['GIC'], 3), 'tol': 0.001, 'context': 'inland consumption TJ'},
        'observed_gross_tj': {'correct': round(observed_gross, 3), 'naive': round(sum(mixed_values[k] for k in ('FC_E','TI_E','NRG_E','DL')), 3), 'tol': 0.001, 'context': 'gross consumption TJ'},
        'statistical_difference_tj': {'correct': answer['statistical_difference'], 'naive': round(naive_component_sum, 3), 'tol': 0.001, 'context': 'statistical difference TJ'},
        'unit_mixed_residual_tj': {'correct': answer['statistical_difference'], 'naive': round(mixed_residual, 3), 'tol': 0.001, 'context': 'residual TJ'},
    }
    assert fingerprints['tj_component_rows']['correct'] != fingerprints['tj_component_rows']['naive']
    assert fingerprints['inland_consumption_tj']['correct'] != fingerprints['inland_consumption_tj']['naive']
    assert fingerprints['observed_gross_tj']['correct'] != fingerprints['observed_gross_tj']['naive']
    assert fingerprints['statistical_difference_tj']['correct'] != fingerprints['statistical_difference_tj']['naive']
    assert fingerprints['unit_mixed_residual_tj']['correct'] != fingerprints['unit_mixed_residual_tj']['naive']

    print(json.dumps({
        'task_id': TASK_ID,
        'answer': answer,
        'cross_check': 'agree:component-row mapping and conditional aggregate residual',
        'fingerprints': fingerprints,
    }, sort_keys=True, separators=(',', ':')))
    con.close()


if __name__ == '__main__':
    main()
