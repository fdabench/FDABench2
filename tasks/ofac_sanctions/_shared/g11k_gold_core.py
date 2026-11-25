"""Data-derived business aggregates and counterfactuals for OFAC batch targets."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
from pathlib import Path
from decimal import Decimal
import json
import duckdb


def identifier_capacity(con, root, p, naive=False):
    if naive:
        relation = "fact_sdn_id_document"
        params = [p['document_type']]
        present = "doc_value IS NOT NULL"
    else:
        relation = "read_csv(?, all_varchar=true)"
        params = [str(root / 'output/datasets/sdn_designation/tables/ofac_sdn_list/fact_sdn_id_document.csv'), p['document_type']]
        present = "doc_value IS NOT NULL AND trim(doc_value) <> ''"
    keys, holders = con.execute(f"""
        SELECT count(DISTINCT doc_value), count(DISTINCT entity_uid)
        FROM {relation} WHERE doc_type = ? AND {present}
    """, params).fetchone()
    return {
        'subscription_keys': keys,
        'covered_entities': holders,
        'annual_fee_usd': float(Decimal(keys) * Decimal(str(p['dollars_per_key']))),
        'remaining_capacity': p['capacity'] - keys,
    }


def catalog_title_quote(con, root, p, naive=False):
    if naive:
        relation = "dim_general_license d JOIN fact_general_license_event e ON d.gl_id = e.gl_id"
        eligibility = "e.event_date >= CAST(? AS DATE) AND e.event_date < CAST(? AS DATE)"
    else:
        relation = "dim_general_license d"
        eligibility = """EXISTS (
            SELECT 1 FROM fact_general_license_event e WHERE e.gl_id = d.gl_id
            AND e.event_date >= CAST(? AS DATE) AND e.event_date < CAST(? AS DATE)
        )"""
    characters = int(con.execute(f"""
        SELECT coalesce(sum(length(d.short_title)), 0) FROM {relation}
        WHERE d.program_code = ? AND {eligibility}
    """, [p['catalog_program'], p['start'], p['end']]).fetchone()[0])
    fee = Decimal(characters) * Decimal(str(p['dollars_per_character']))
    balance = Decimal(str(p['budget'])) - fee
    return {
        'title_characters': characters,
        'quoted_fee_usd': float(fee),
        'budget_balance_usd': float(balance),
        'budget_decision': 'Within budget' if balance >= 0 else 'Additional funding needed',
    }


def run_gold(private_path, config):
    path = Path(private_path).resolve()
    task = json.loads((path.parents[1] / 'task.json').read_text())
    root = Path(f'{_DATA_ROOT}/ofac_sanctions')
    calculate = {'identifiers': identifier_capacity, 'titles': catalog_title_quote}[config['routine']]
    with duckdb.connect(str(root / 'output/duckdb/ofac_sanctions.duckdb'), read_only=True) as con:
        answer = calculate(con, root, config['parameters'])
        naive = calculate(con, root, config['parameters'], naive=True)
    fingerprints = {field: {'correct': value, 'naive': naive[field],
                           'tol': config['tolerances'][field], 'context': config['context']}
                    for field, value in answer.items()}
    print(json.dumps({'task_id': task['task_id'], 'answer': answer, 'fingerprints': fingerprints},
                     sort_keys=True, separators=(',', ':'), allow_nan=False))
