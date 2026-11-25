#!/usr/bin/env python3
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import csv
import json
from pathlib import Path
import duckdb

ROOT = Path(f'{_DATA_ROOT}/ofac_sanctions')

def main():
    con = duckdb.connect(str(ROOT / 'output/duckdb/ofac_sanctions.duckdb'), read_only=True)
    source = ROOT / 'output/datasets/sdn_designation/tables/ofac_sdn_list/fact_sdn_id_document.csv'
    parents = dict(con.execute('SELECT entity_uid, primary_name FROM fact_sdn_entity WHERE snapshot_date = (SELECT max(snapshot_date) FROM fact_sdn_entity)').fetchall())
    with source.open(newline='') as f:
        docs = [r for r in csv.DictReader(f) if r['doc_type'] == 'Passport' and r['issuing_country_iso'] == 'Lebanon' and r['entity_uid'] in parents]
    def manifest(values):
        return sorted([{'entity_uid': r['entity_uid'], 'doc_uid': r['doc_uid'], 'primary_name': parents[r['entity_uid']], 'passport_number': values[r['doc_uid']]} for r in docs], key=lambda r: (r['entity_uid'], r['doc_uid']))
    values = {r['doc_uid']: r['doc_value'] for r in docs}
    def summarize(records):
        identifiers = [r['passport_number'] for r in records]
        return {'passport_manifest': records, 'exported_documents': len(records), 'covered_entities': len({r['entity_uid'] for r in records}), 'distinct_passport_numbers': len(set(identifiers))}
    answer = summarize(manifest(values))
    numeric = dict(con.execute('SELECT doc_uid, doc_value FROM fact_sdn_id_document').fetchall())
    naive = summarize(manifest({k: '' if numeric[k] is None else str(numeric[k]) for k in values}))
    verified = con.execute("SELECT doc_uid, doc_value FROM read_csv(?, all_varchar=true) WHERE doc_type = 'Passport' AND issuing_country_iso = 'Lebanon' AND entity_uid IN (SELECT entity_uid FROM fact_sdn_entity WHERE snapshot_date = (SELECT max(snapshot_date) FROM fact_sdn_entity))", [str(source)]).fetchall()
    assert dict(verified) == values
    fingerprints = {k: {'correct': v, 'naive': naive[k] if naive[k] != v else None, 'tol': 0} for k, v in answer.items()}
    print(json.dumps({'task_id': 'ofac_sanctions.g11w_24', 'answer': answer, 'fingerprints': fingerprints, 'cross_check': 'agree:CSV reader and DuckDB all-VARCHAR source recovery'}, sort_keys=True, ensure_ascii=False))

if __name__ == '__main__':
    main()
