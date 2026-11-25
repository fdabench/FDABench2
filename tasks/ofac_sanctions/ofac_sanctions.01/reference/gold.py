import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb


def main():
    os.chdir(f"{_DATA_ROOT}/ofac_sanctions")
    con = duckdb.connect("output/duckdb/ofac_sanctions.duckdb", read_only=True)

    entity_total, = con.execute(
        """SELECT COUNT(DISTINCT entity_uid)
           FROM fact_sdn_entity
           WHERE snapshot_date = DATE '2026-04-30'"""
    ).fetchone()
    type_rows = con.execute(
        """SELECT entity_type, COUNT(*) AS n
           FROM fact_sdn_entity
           WHERE snapshot_date = DATE '2026-04-30'
           GROUP BY entity_type
           ORDER BY n DESC, entity_type"""
    ).fetchall()

    dim_total, = con.execute(
        "SELECT COUNT(DISTINCT entity_uid) FROM dim_entity"
    ).fetchone()
    type_sum = sum(int(n) for _, n in type_rows)
    assert type_sum == int(entity_total)

    naive_total, = con.execute(
        """SELECT COUNT(*)
           FROM fact_sdn_entity e
           JOIN fact_sdn_alias a USING (entity_uid)
           JOIN fact_sdn_address ad USING (entity_uid)
           JOIN fact_sdn_id_document d USING (entity_uid)
           WHERE e.snapshot_date = DATE '2026-04-30'"""
    ).fetchone()
    naive_types = con.execute(
        """SELECT e.entity_type, COUNT(*) AS n
           FROM fact_sdn_entity e
           JOIN fact_sdn_alias a USING (entity_uid)
           JOIN fact_sdn_address ad USING (entity_uid)
           JOIN fact_sdn_id_document d USING (entity_uid)
           WHERE e.snapshot_date = DATE '2026-04-30'
           GROUP BY e.entity_type
           ORDER BY n DESC, e.entity_type"""
    ).fetchall()
    assert int(entity_total) != int(naive_total)
    assert type_sum != int(naive_total)

    all_detail_entities, = con.execute(
        """SELECT COUNT(DISTINCT e.entity_uid)
           FROM fact_sdn_entity e
           JOIN fact_sdn_alias a USING (entity_uid)
           JOIN fact_sdn_address ad USING (entity_uid)
           JOIN fact_sdn_id_document d USING (entity_uid)
           WHERE e.snapshot_date = DATE '2026-04-30'"""
    ).fetchone()

    answer = {
        "entity_total": int(entity_total),
        "type_breakdown": [
            {"type": str(entity_type), "count": int(n)}
            for entity_type, n in type_rows
        ],
    }
    answer["entity_type_count"] = len(type_rows)
    answer["largest_type_share_pct"] = round(max(n for _, n in type_rows) * 100.0 / entity_total, 4)
    fingerprints = {
        "sdn_entity_rows": {
            "correct": int(entity_total),
            "naive": int(naive_total),
            "tol": 0,
            "context": "entities",
        },
        "sdn_type_rows_total": {
            "correct": int(type_sum),
            "naive": int(naive_total),
            "tol": 0,
            "context": "rows",
        },
        "sdn_entity_type_rows": {
            "correct": int(dict(type_rows)["entity"]),
            "naive": int(dict(naive_types)["entity"]),
            "tol": 0,
            "context": "entity",
        },
        "sdn_individual_type_rows": {
            "correct": int(dict(type_rows)["individual"]),
            "naive": int(dict(naive_types)["individual"]),
            "tol": 0,
            "context": "individual",
        },
        "sdn_vessel_type_rows": {
            "correct": int(dict(type_rows)["vessel"]),
            "naive": int(dict(naive_types)["vessel"]),
            "tol": 0,
            "context": "vessel",
        },
        "sdn_aircraft_type_rows": {
            "correct": int(dict(type_rows)["aircraft"]),
            "naive": int(dict(naive_types)["aircraft"]),
            "tol": 0,
            "context": "aircraft",
        },
        "dim_entity_distinct": {
            "correct": int(dim_total),
            "naive": None,
            "tol": 0,
            "context": "entities",
        },
        "all_detail_child_entities": {
            "correct": int(all_detail_entities),
            "naive": None,
            "tol": 0,
            "context": "entities",
        },
    }
    for ref, fp in fingerprints.items():
        if fp["naive"] is not None:
            assert abs(fp["correct"] - fp["naive"]) > fp["tol"], ref

    print(json.dumps({
        "task_id": "ofac_sanctions.01",
        "answer": answer,
        "cross_check": "agree:fact_sdn_entity_vs_dim_entity_and_type_sum",
        "fingerprints": fingerprints,
    }, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
