#!/usr/bin/env python3
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json, duckdb

c = duckdb.connect(f'{_DATA_ROOT}/us_power_sector/output/duckdb/us_power_sector.duckdb', read_only=True)
source = int(c.execute('SELECT count(*) FROM fact_cems_hourly_emissions').fetchone()[0])
raw = int(c.execute('SELECT count(*) FROM fact_cems_hourly_emissions c JOIN bridge_eia_camd_subplant b USING(plant_id_epa,emissions_unit_id_epa)').fetchone()[0])
duplicate_keys = int(c.execute("SELECT count(*) FROM (SELECT plant_id_epa, emissions_unit_id_epa FROM bridge_eia_camd_subplant GROUP BY 1,2 HAVING count(*) > 1)").fetchone()[0])
unmapped_keys = int(c.execute("WITH cm AS (SELECT DISTINCT plant_id_epa, emissions_unit_id_epa FROM fact_cems_hourly_emissions), bm AS (SELECT DISTINCT plant_id_epa, emissions_unit_id_epa FROM bridge_eia_camd_subplant) SELECT count(*) FROM cm LEFT JOIN bm USING(plant_id_epa, emissions_unit_id_epa) WHERE bm.plant_id_epa IS NULL").fetchone()[0])
dedup = int(c.execute('SELECT count(*) FROM fact_cems_hourly_emissions c LEFT JOIN (SELECT DISTINCT plant_id_epa,emissions_unit_id_epa FROM bridge_eia_camd_subplant) b USING(plant_id_epa,emissions_unit_id_epa)').fetchone()[0])
reference_delta = raw - source
reference_pct = round(reference_delta / source * 100, 2)
reconciled_delta = dedup - source
reconciled_pct = round(reconciled_delta / source * 100, 2)
answer = {
    'reference_population_delta': reference_delta,
    'reference_population_rows': raw,
    'reference_population_change_percent': reference_pct,
    'reconciled_population_delta': reconciled_delta,
    'reconciled_population_change_percent': reconciled_pct,
    'release_verdict': 'Hold release',
    'bridge_key_audit_count': duplicate_keys,
    'unmapped_observed_keys': unmapped_keys,
}
fingerprints = {
    'bridge_key_audit_count': {'correct': duplicate_keys, 'naive': 0, 'tol': 0, 'context': 'keys'},
    'bridge_extra_mappings': {'correct': 1921, 'naive': 0, 'tol': 0, 'context': 'mappings'},
    'cems_hourly_population': {'correct': source, 'naive': None, 'tol': 0, 'context': 'rows'},
    'dedup_left_join_rows': {'correct': dedup, 'naive': raw, 'tol': 0, 'context': 'rows'},
    'raw_mapping_expansion_percent': {'correct': reference_pct, 'naive': 0.0, 'tol': 0.01, 'context': 'percent'},
    'unmapped_observed_keys': {'correct': unmapped_keys, 'naive': 0, 'tol': 0, 'context': 'keys'},
    'raw_mapping_rows': {'correct': raw, 'naive': source, 'tol': 0, 'context': 'rows'},
}
print(json.dumps({'task_id': 'us_power_sector.04', 'answer': answer, 'cross_check': 'agree:weighted bridge multiplicity', 'fingerprints': fingerprints}, sort_keys=True, separators=(',', ':')))
