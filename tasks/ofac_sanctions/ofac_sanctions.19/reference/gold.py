#!/usr/bin/env python3
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import unicodedata
import duckdb

DB = f'{_DATA_ROOT}/ofac_sanctions/output/duckdb/ofac_sanctions.duckdb'

def main():
    con = duckdb.connect(DB, read_only=True)
    rows = con.execute('SELECT alias_uid, alias_name FROM fact_sdn_alias ORDER BY alias_uid').fetchall()
    def audit(names):
        sizes = [(uid, len(name.encode('utf-8'))) for uid, name in names]
        largest = sorted(sizes, key=lambda x: (-x[1], x[0]))[0]
        return {'payload_bytes': sum(n for _, n in sizes),
                'maximum_name_bytes': largest[1],
                'overflow_records': sum(n > 64 for _, n in sizes),
                'largest_alias_uid': largest[0]}
    answer = audit(rows)
    naive = audit([(uid, unicodedata.normalize('NFKD', name).encode('ascii', 'ignore').decode()) for uid, name in rows])
    check = con.execute("SELECT sum(octet_length(encode(alias_name))), max(octet_length(encode(alias_name))), count(*) FILTER (WHERE octet_length(encode(alias_name)) > 64) FROM fact_sdn_alias").fetchone()
    assert tuple(answer[k] for k in ('payload_bytes', 'maximum_name_bytes', 'overflow_records')) == check
    fingerprints = {k: {'correct': v, 'naive': naive[k], 'tol': 0} for k, v in answer.items()}
    print(json.dumps({'task_id': 'ofac_sanctions.19', 'answer': answer, 'fingerprints': fingerprints, 'cross_check': 'agree:Python UTF-8 encoding and DuckDB byte aggregation'}, sort_keys=True))

if __name__ == '__main__':
    main()
