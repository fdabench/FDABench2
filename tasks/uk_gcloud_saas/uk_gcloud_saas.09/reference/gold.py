import json, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from a9f_gold_core import connection, fp


def adjudicated_definition_coverage():
    """Reconcile the complete search catalogue with the detail/document sample."""
    with connection() as c:
        detail_rows = c.execute('''
            SELECT s.service_id, d.document_type, d.fetch_status
            FROM dim_service s
            LEFT JOIN fact_service_document d USING(service_id)
            WHERE s.snapshot_date='2026-05'
        ''').fetchall()
        listed_rows = c.execute('''
            SELECT DISTINCT service_id
            FROM catalog_gcloud_service_search_g14
            WHERE snapshot_date='2026-05'
        ''').fetchall()
        inventory_rows, ok_document_rows = c.execute('''
            SELECT count(*), count(*) FILTER (WHERE fetch_status='ok')
            FROM fact_service_document
        ''').fetchone()

    listed = {r[0] for r in listed_rows}
    detail_services = {r[0] for r in detail_rows}
    inventory = {
        r[0] for r in detail_rows
        if r[1] and re.search(r'service[-_ ]definition', r[1], re.I)
    }
    fetched = {
        r[0] for r in detail_rows
        if r[1] and re.search(r'service[-_ ]definition', r[1], re.I)
        and r[2] == 'ok'
    }
    literal = {
        r[0] for r in detail_rows
        if (r[1] or '').lower() == 'service_definition' and r[2] == 'ok'
    }
    listed_fetched = listed & fetched
    definition_rows = sum(
        1 for r in detail_rows
        if r[1] and re.search(r'service[-_ ]definition', r[1], re.I)
    )
    fetched_definition_rows = sum(
        1 for r in detail_rows
        if r[1] and re.search(r'service[-_ ]definition', r[1], re.I)
        and r[2] == 'ok'
    )
    duplicate_fetched_rows = fetched_definition_rows - len(fetched)
    answer = {
        'listed_services': len(listed),
        'definition_inventory_services': len(inventory),
        'readable_definition_services': len(fetched),
        'readable_share_pct': round(100 * len(listed_fetched) / len(listed), 4),
        'uncovered_services': len(listed - fetched),
        'missing_inventory_service_ids': sorted(detail_services - inventory),
    }
    fingerprints = {}
    fingerprints.update(fp(
        'document_inventory_rows', int(inventory_rows), None,
        'Document inventory rows', 0,
    ))
    fingerprints.update(fp(
        'service_definition_inventory_rows', definition_rows, 0,
        'Filename-pattern service-definition inventory rows', 0,
    ))
    fingerprints.update(fp(
        'service_definition_inventory_services', len(inventory), 0,
        'Filename-pattern service-definition inventory services', 0,
    ))
    fingerprints.update(fp(
        'fetched_service_definition_rows', fetched_definition_rows,
        definition_rows, 'Fetched service-definition rows', 0,
    ))
    fingerprints.update(fp(
        'fetched_service_definition_services', len(fetched), len(inventory),
        'Fetched service-definition services', 0,
    ))
    fingerprints.update(fp(
        'literal_service_definition_services', len(fetched), len(literal),
        'Literal service_definition services', 0,
    ))
    fingerprints.update(fp(
        'planned_service_definition_services', len(inventory - fetched), None,
        'Planned service-definition services', 0,
    ))
    fingerprints.update(fp(
        'fetched_ok_document_rows', int(ok_document_rows), int(inventory_rows),
        'Fetched ok document rows', 0,
    ))
    fingerprints.update(fp(
        'fetched_service_definition_duplicate_rows', duplicate_fetched_rows,
        fetched_definition_rows, 'Duplicate fetched service-definition rows', 0,
    ))
    fingerprints.update(fp(
        'listed_services', len(listed), len(detail_services),
        'Detail snapshot used instead of the complete search catalogue', 0,
    ))
    fingerprints.update(fp(
        'readable_definition_services', len(fetched), len(inventory),
        'Inventory interpreted as retrieved evidence', 0,
    ))
    fingerprints.update(fp(
        'literal_type_count', len(fetched), len(literal),
        'Literal service_definition filter', 0,
    ))
    fingerprints.update(fp(
        'readable_share_pct', answer['readable_share_pct'],
        round(100 * len(listed_fetched) / len(detail_services), 4),
        'Detail snapshot denominator omits search-catalogue services', 0.0001,
    ))
    fingerprints.update(fp(
        'inventory_only_share_pct', answer['readable_share_pct'],
        round(100 * len(fetched) / len(inventory), 4),
        'Inventory-only denominator omits listed services', 0.0001,
    ))
    fingerprints.update(fp(
        'uncovered_services', answer['uncovered_services'],
        len(detail_services - fetched),
        'Detail snapshot used as the uncovered-service population', 0,
    ))
    return answer, fingerprints

if __name__ == "__main__":
    answer, fingerprints = adjudicated_definition_coverage()
    print(json.dumps({"task_id": 'uk_gcloud_saas.09', "answer": answer, "fingerprints": fingerprints},sort_keys=True,separators=(",", ":")))
