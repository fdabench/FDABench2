#!/usr/bin/env python3
"""Runtime gold calculations for OFAC release hard-static candidates."""
from __future__ import annotations
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")

import json
import re
from pathlib import Path
import duckdb

DB = Path(f"{_DATA_ROOT}/ofac_sanctions/output/duckdb/ofac_sanctions.duckdb")

def _con():
    return duckdb.connect(str(DB), read_only=True)

def _fp(correct, naive, context, tol=0):
    assert correct != naive
    return {"correct": correct, "naive": naive, "tol": tol, "context": context}

def emit(task_id, result):
    print(json.dumps({"task_id": task_id, **result}, sort_keys=True, separators=(",", ":")))

def task_01():
    c = _con()
    entities = int(c.execute("select count(distinct entity_uid) from fact_sdn_entity").fetchone()[0])
    joined = int(c.execute("""select count(*) from fact_sdn_entity e
      join fact_sdn_alias a using(entity_uid) join fact_sdn_address ad using(entity_uid)
      join fact_sdn_id_document d using(entity_uid)""").fetchone()[0])
    ratio = round(joined / entities, 2)
    return {"answer": {"entity_total": entities, "detail_join_rows": joined, "inflation_factor": ratio,
                        "denominator_rule": "one_row_per_current_sdn_entity"},
            "cross_check": "parent entity count reconciles to the child-join inflation check",
            "fingerprints": {"entity_population": _fp(entities, joined, "entities"),
                             "detail_inflation": _fp(ratio, 1.0, "factor", 0.0001)}}

def task_02():
    c = _con()
    distinct = int(c.execute("select count(distinct entity_uid) from fact_sdn_entity").fetchone()[0])
    rows = int(c.execute("select count(*) from fact_sdn_program_designation").fetchone()[0])
    multi = int(c.execute("""select count(*) from (select entity_uid from fact_sdn_program_designation
      group by entity_uid having count(distinct program_code)>=2)""").fetchone()[0])
    pct = round(multi * 100.0 / distinct, 4)
    return {"answer": {"distinct_entities": distinct, "designation_rows": rows, "multi_program_entities": multi,
                        "multi_program_pct": pct, "population_rule": "distinct_entity_membership"},
            "cross_check": "entity-program bridge is measured separately from the entity denominator",
            "fingerprints": {"population": _fp(distinct, rows, "entities"),
                             "multi_program_share": _fp(pct, round(rows * 100.0 / distinct, 4), "percent", 0.0001)}}

def task_03():
    c = _con()
    strong = int(c.execute("select count(*) from fact_sdn_alias where alias_strength='strong'").fetchone()[0])
    all_rows = int(c.execute("select count(*) from fact_sdn_alias").fetchone()[0])
    strong_entities = int(c.execute("select count(distinct entity_uid) from fact_sdn_alias where alias_strength='strong'").fetchone()[0])
    share = round(strong * 100.0 / all_rows, 4)
    return {"answer": {"strong_alias_rows": strong, "strong_alias_entities": strong_entities,
                        "all_alias_rows": all_rows, "strong_share_pct": share,
                        "strength_rule": "retain_only_source_labeled_strong_aliases"},
            "cross_check": "alias strength is filtered before entity-level screening counts",
            "fingerprints": {"screening_rows": _fp(strong, all_rows, "alias rows"),
                             "strong_share": _fp(share, 100.0, "percent", 0.0001)}}

def task_04():
    c = _con()
    rows = int(c.execute("select count(*) from fact_sdn_alias where alias_script<>'Latin'").fetchone()[0])
    ents = int(c.execute("select count(distinct entity_uid) from fact_sdn_alias where alias_script<>'Latin'").fetchone()[0])
    scripts = int(c.execute("select count(distinct alias_script) from fact_sdn_alias where alias_script<>'Latin'").fetchone()[0])
    return {"answer": {"nonlatin_alias_rows": rows, "nonlatin_entities": ents, "nonlatin_script_count": scripts,
                        "counting_rule": "collapse_paired_representations_by_entity"},
            "cross_check": "non-Latin aliases retain source scripts while entity counts use distinct keys",
            "fingerprints": {"nonlatin_population": _fp(ents, rows, "entities"),
                             "script_inventory": _fp(scripts, 1, "scripts")}}

def task_05():
    c = _con()
    total, nulls, infs, finite = c.execute("""select count(*), count(*) filter(where doc_value is null),
      count(*) filter(where isinf(doc_value)), count(*) filter(where doc_value is not null and isfinite(doc_value))
      from fact_sdn_id_document""").fetchone()
    total, nulls, infs, finite = map(int, (total, nulls, infs, finite))
    return {"answer": {"document_rows": total, "finite_numeric_values": finite, "null_values": nulls,
                        "infinite_values": infs, "exact_match_ready": False},
            "cross_check": "null, infinite, and finite partitions exhaust the typed document column",
            "fingerprints": {"usable_identifiers": _fp(finite, total, "values"),
                             "null_values": _fp(nulls, 0, "rows"), "infinite_values": _fp(infs, 0, "rows")}}

def task_06():
    c = _con()
    total = int(c.execute("select count(*) from bridge_crosslist_entity").fetchone()[0])
    matched = int(c.execute("select count(*) from bridge_crosslist_entity where lower(on_ofac_sdn)='true'").fetchone()[0])
    exact = int(c.execute("select count(*) from bridge_crosslist_entity where lower(on_ofac_sdn)='true' and lower(match_strength)='exact'").fetchone()[0])
    pct = round(matched * 100.0 / total, 4)
    return {"answer": {"bridge_rows": total, "ofac_sdn_true_rows": matched, "exact_match_rows": exact,
                        "true_match_pct": pct, "join_key_rule": "list_qualified_crosslist_id"},
            "cross_check": "cross-authority rows are evaluated through the bridge and match-strength metadata",
            "fingerprints": {"confirmed_rows": _fp(matched, total, "rows"),
                             "confirmed_share": _fp(pct, 100.0, "percent", 0.0001)}}

def task_07():
    c = _con()
    cases = int(c.execute("select count(*) from fact_enforcement_settlement").fetchone()[0])
    covered = int(c.execute("select count(distinct case_id) from fact_enforcement_violation").fetchone()[0])
    uncovered = cases - covered
    pct = round(covered * 100.0 / cases, 4)
    return {"answer": {"settlement_cases": cases, "cases_with_structured_violations": covered,
                        "structured_coverage_pct": pct, "uncovered_cases": uncovered,
                        "denominator_rule": "all_settlement_cases"},
            "cross_check": "structured violations are measured against the complete settlement table",
            "fingerprints": {"coverage_pct": _fp(pct, 100.0, "percent", 0.0001),
                             "uncovered_cases": _fp(uncovered, 0, "cases")}}

def task_08():
    c = _con()
    licenses = int(c.execute("select count(*) from dim_general_license").fetchone()[0])
    events = int(c.execute("select count(*) from fact_general_license_event").fetchone()[0])
    repeated = int(c.execute("""select count(*) from (select gl_id from fact_general_license_event
      group by gl_id having count(*)>1)""").fetchone()[0])
    excess = events - licenses
    return {"answer": {"license_rows": licenses, "event_rows": events, "licenses_with_multiple_events": repeated,
                        "event_excess": excess, "grain_rule": "license_dimension_distinct_from_event_history"},
            "cross_check": "license dimension and event history are reconciled by gl_id",
            "fingerprints": {"license_population": _fp(licenses, events, "licenses"),
                             "event_excess": _fp(excess, 0, "events")}}

def task_09():
    c = _con()
    actions = int(c.execute("select count(*) from fact_recent_action").fetchone()[0])
    mapped = int(c.execute("select count(distinct action_id) from bridge_recent_action_program").fetchone()[0])
    bridge = int(c.execute("select count(*) from bridge_recent_action_program").fetchone()[0])
    pct = round(mapped * 100.0 / actions, 4)
    return {"answer": {"recent_actions": actions, "actions_with_program_mapping": mapped, "program_bridge_rows": bridge,
                        "mapped_action_pct": pct, "coverage_rule": "unmapped_actions_stay_in_denominator"},
            "cross_check": "distinct mapped actions are compared with the full chronological action log",
            "fingerprints": {"mapped_share": _fp(pct, round(bridge * 100.0 / actions, 4), "percent", 0.0001),
                             "action_population": _fp(actions, mapped, "actions")}}

def task_10():
    c = _con()
    text = " ".join(str(r[0]) for r in c.execute("select coalesce(question_text,'') || ' ' || coalesce(answer_text,'') from fact_faq where faq_id in ('398','399')").fetchall()).lower()
    has_aggregate = "aggregate" in text and "50" in text
    has_control = "control" in text
    assert has_aggregate and has_control
    return {"answer": {"aggregate_threshold_pct": 50.0, "control_only_blocked": False,
                        "aggregation_scope": "one_or_more_blocked_persons_combined",
                        "rule_source": "official_faq_ownership_guidance"},
            "cross_check": "FAQ records contain both aggregate ownership and control language",
            "fingerprints": {"control_semantics": _fp(False, True, "boolean"),
                             "ownership_scope": _fp("one_or_more_blocked_persons_combined", "single_owner_only", "rule")}}

def task_11():
    c = _con()
    sdn = int(c.execute("select count(*) from fact_sdn_entity").fetchone()[0])
    consolidated = int(c.execute("select count(*) from fact_consolidated_entity").fetchone()[0])
    corporate = int(c.execute("select count(*) from fact_sdn_entity where entity_type='entity'").fetchone()[0])
    return {"answer": {"blocking_population": sdn, "non_sdn_consolidated_records": consolidated,
                        "entity_type_scope": "individual_group_and_entity_records",
                        "blocking_denominator_rule": "sdn_only_not_non_sdn_consolidated"},
            "cross_check": "SDN parent count and consolidated snapshot count remain separate populations",
            "fingerprints": {"blocking_denominator": _fp(sdn, sdn + consolidated, "entities"),
                             "entity_type_scope": _fp("individual_group_and_entity_records", "corporate_entities_only", "scope"),
                             "corporate_only_count": _fp(corporate, sdn, "entities")}}

def task_12():
    c = _con()
    all_vals = [float(re.sub(r"[^0-9.]", "", v)) for (v,) in c.execute("""select violation_value_usd
      from fact_enforcement_violation where case_id=(select case_id from fact_enforcement_settlement where respondent_name='PayPal, Inc.')""").fetchall() if v]
    assert all_vals
    transaction = max(all_vals)
    base = round(transaction * 0.5 + 1e-9, 2)
    rows = len(all_vals)
    return {"answer": {"transaction_value_usd": round(transaction, 2), "base_penalty_usd": base,
                        "base_rate_pct": 50.0, "row_handling": "deduplicate_repeated_program_rows"},
            "cross_check": "PayPal violation values collapse to one transaction total before the documented half-rate",
            "fingerprints": {"transaction_value": _fp(round(transaction, 2), round(transaction * rows, 2), "USD", 0.01),
                             "base_penalty": _fp(base, round(transaction * rows * 0.5, 2), "USD", 0.01)}}

def _read_uk_rows():
    p = Path(f'{_DATA_ROOT}/ofac_sanctions/output/datasets/uk_designation/raw/ConList.csv')
    import csv
    lines = p.read_text(encoding='utf-8-sig').splitlines()
    return list(csv.DictReader(lines[1:]))

def _read_eu_rows():
    import csv
    p = Path(f'{_DATA_ROOT}/ofac_sanctions/output/datasets/eu_designation/raw/eu_full_list.csv')
    with p.open(encoding='utf-8', newline='') as f:
        return list(csv.DictReader(f, delimiter=';'))

def _pdf_text(rel):
    from pypdf import PdfReader
    p = Path(f'{_DATA_ROOT}/ofac_sanctions') / rel
    return '\n'.join(page.extract_text() or '' for page in PdfReader(str(p)).pages)

def task_13():
    from datetime import datetime
    rows = _read_uk_rows()
    def parse(v):
        return datetime.strptime(v, '%d/%m/%Y').date() if v else None
    diff = sum(parse(r['Listed On']) != parse(r['UK Sanctions List Date Designated']) for r in rows)
    same = len(rows) - diff
    pct = round(diff * 100.0 / len(rows), 4)
    return {'answer': {'uk_rows': len(rows), 'different_date_rows': diff, 'same_date_rows': same,
                       'difference_pct': pct, 'date_rule': 'use_uk_sanctions_list_date_designated'},
            'cross_check': 'release and designation dates are compared row by row',
            'fingerprints': {'date_mismatch': _fp(diff, 0, 'rows'),
                             'designation_share': _fp(pct, 0.0, 'percent', 0.0001)}}

def task_14():
    rows = _read_uk_rows()
    good = [r for r in rows if r.get('Alias Quality') == 'Good quality']
    groups = {r['Group ID'] for r in good}
    share = round(len(good) * 100.0 / len(rows), 4)
    return {'answer': {'good_quality_rows': len(good), 'good_quality_groups': len(groups),
                       'all_release_rows': len(rows), 'good_quality_pct': share,
                       'quality_rule': 'retain_source_good_quality_labels'},
            'cross_check': 'quality is measured from the raw UK release before entity grouping',
            'fingerprints': {'good_rows': _fp(len(good), len(rows), 'rows'),
                             'good_share': _fp(share, 100.0, 'percent', 0.0001)}}

def task_15():
    rows = _read_uk_rows()
    nonlatin = [r for r in rows if (r.get('Name Non-Latin Script') or '').strip()]
    groups = {r['Group ID'] for r in nonlatin}
    scripts = {(r.get('Non-Latin Script Type') or '').strip() for r in nonlatin if (r.get('Non-Latin Script Type') or '').strip()}
    return {'answer': {'nonlatin_rows': len(nonlatin), 'nonlatin_groups': len(groups),
                       'script_label_count': len(scripts),
                       'counting_rule': 'count_source_script_labels_with_nonlatin_names'},
            'cross_check': 'non-Latin names are counted at both release-row and group grain',
            'fingerprints': {'nonlatin_groups': _fp(len(groups), len(nonlatin), 'groups'),
                             'script_labels': _fp(len(scripts), 1, 'labels')}}

def task_16():
    from datetime import date
    rows = _read_eu_rows()
    cutoff = date(2023, 12, 31)
    def before(v):
        return bool(v) and date.fromisoformat(v) <= cutoff
    designation = sum(before(r.get('Entity_DesignationDate', '')) for r in rows)
    entry = sum(before(r.get('Entity_Regulation_EntryIntoForceDate', '')) for r in rows)
    delta = designation - entry
    pct = round(delta * 100.0 / len(rows), 4)
    return {'answer': {'eu_rows': len(rows), 'designated_by_cutoff': designation,
                       'effective_by_cutoff': entry, 'date_count_delta': delta,
                       'effective_date_rule': 'use_regulation_entry_into_force_date'},
            'cross_check': 'designation and regulation entry dates are evaluated as separate EU concepts',
            'fingerprints': {'effective_count': _fp(entry, designation, 'rows'),
                             'date_delta_pct': _fp(pct, 0.0, 'percent', 0.0001)}}

def task_17():
    import xml.etree.ElementTree as ET
    c = _con()
    warehouse_hits = int(c.execute("select count(*) from fact_un_sanction_entity where comments ilike '%INTERPOL%'").fetchone()[0])
    xml_path = Path(f'{_DATA_ROOT}/ofac_sanctions/output/datasets/un_designation/raw/consolidated.xml')
    root = ET.parse(xml_path).getroot()
    yes = sum(1 for e in root.iter() if e.tag.split('}')[-1] == 'HAS_INTERPOL_LINK' and (e.text or '').strip().upper() == 'YES')
    total = int(c.execute('select count(*) from fact_un_sanction_entity').fetchone()[0])
    gap = yes - warehouse_hits
    return {'answer': {'un_rows': total, 'xml_interpol_rows': yes, 'warehouse_comment_hits': warehouse_hits,
                       'exposure_gap': gap, 'interpol_rule': 'use_xml_has_interpol_link_flag'},
            'cross_check': 'the structured XML flag is reconciled with comment-text extraction',
            'fingerprints': {'xml_hits': _fp(yes, warehouse_hits, 'rows'),
                             'exposure_gap': _fp(gap, 0, 'rows')}}

def task_18():
    import re
    text = _pdf_text('output/documents/general_license/ofac_gl_pdfs/RUSSIA-GL-13Q.pdf')
    c = _con()
    row = c.execute("select latest_event_date,current_status from dim_general_license where gl_id='RUSSIA-GL-13Q'").fetchone()
    m = re.search(r'Effective\s+([A-Za-z]+\s+\d{1,2},\s+\d{4}),\s+General License No\.\s+([0-9A-Z]+),.*?is replaced\s+and\s+superseded\s+in\s+its entirety', text, re.S | re.I)
    assert m and row
    return {'answer': {'document_effective_date': m.group(1), 'superseded_license': m.group(2),
                       'document_status': 'replaced_and_superseded_in_entirety',
                       'warehouse_status': row[1], 'revision_rule': 'document_supersession_controls'},
            'cross_check': 'the PDF supersession clause is checked against the structured license row',
            'fingerprints': {'supersession': _fp('replaced_and_superseded_in_entirety', 'active_only', 'status'),
                             'revision_source': _fp('document_supersession_controls', 'warehouse_event_only', 'rule')}}

def task_19():
    import re
    text = _pdf_text('output/documents/general_license/ofac_gl_pdfs/GL-9.pdf')
    c = _con(); row = c.execute("select current_status from dim_general_license where gl_id='GL-9'").fetchone()
    eff = re.search(r'Effective\s+([A-Za-z]+\s+\d{1,2},\s+\d{4})', text, re.I)
    exp = re.search(r'authorization\s+expires.*?([A-Za-z]+\s+\d{1,2},?\s*\d{4})', text, re.I | re.S)
    assert eff and exp and row
    return {'answer': {'document_effective_date': eff.group(1), 'document_expiry_date': re.sub(r'\s+', ' ', exp.group(1)).replace(' ,', ',').replace(',', ', '),
                       'warehouse_status': row[0], 'as_of_2026_status': 'expired',
                       'authorization_rule': 'honor_pdf_expiry_over_current_status'},
            'cross_check': 'the PDF expiry is compared with the warehouse active flag',
            'fingerprints': {'as_of_status': _fp('expired', 'active', 'status'),
                             'date_authority': _fp('honor_pdf_expiry_over_current_status', 'trust_current_status', 'rule')}}

def task_20():
    import re
    text = _pdf_text('output/documents/general_license/ofac_gl_pdfs/IRAN-GL-V.pdf')
    c = _con(); row = c.execute("select current_status from dim_general_license where gl_id='IRAN-GL-V'").fetchone()
    m = re.search(r'authorized\s+through\s+12:01.*?,\s*([A-Za-z]+\s+\d{1,2},\s+\d{4})', text, re.I)
    assert m and row
    return {'answer': {'document_through_date': re.sub(r'\s+', ' ', m.group(1)).strip(), 'warehouse_status': row[0],
                       'as_of_2026_06_01_status': 'expired',
                       'date_rule': 'use_document_through_date_for_authorization'},
            'cross_check': 'the authorization through-date is read from the Iran license PDF',
            'fingerprints': {'authorization_status': _fp('expired', 'active', 'status'),
                             'date_source': _fp('use_document_through_date_for_authorization', 'use_current_status', 'rule')}}

def task_21():
    c = _con()
    total, vessels, covered = c.execute("""select count(distinct e.entity_uid),
      count(distinct e.entity_uid) filter(where e.entity_type='vessel'),
      count(distinct e.entity_uid) filter(where e.entity_type<>'vessel')
      from fact_sdn_program_designation p join fact_sdn_entity e using(entity_uid)
      where p.program_code='RUSSIA-EO14024'""").fetchone()
    total, vessels, covered = map(int, (total, vessels, covered))
    return {'answer': {'russia_tagged_entities': total, 'blocked_vessel_entities': vessels,
                       'license_covered_entities': covered,
                       'scope_rule': 'exclude_vessels_from_russia_gl1b_scope'},
            'cross_check': 'Russia program memberships are joined to SDN entity types before scope counting',
            'fingerprints': {'covered_entities': _fp(covered, total, 'entities'),
                             'vessel_exclusion': _fp(vessels, 0, 'entities')}}

def task_22():
    c = _con()
    total, vessels, covered = c.execute("""select count(distinct e.entity_uid),
      count(distinct e.entity_uid) filter(where e.entity_type='vessel'),
      count(distinct e.entity_uid) filter(where e.entity_type<>'vessel')
      from fact_sdn_program_designation p join fact_sdn_entity e using(entity_uid)
      where p.program_code='VENEZUELA-EO13850'""").fetchone()
    total, vessels, covered = map(int, (total, vessels, covered))
    return {'answer': {'venezuela_tagged_entities': total, 'blocked_vessel_entities': vessels,
                       'license_covered_entities': covered,
                       'scope_rule': 'exclude_blocked_vessels_from_venezuela_gl48a'},
            'cross_check': 'the Venezuela program slice is reconciled to entity type before applying the PDF carve-out',
            'fingerprints': {'covered_entities': _fp(covered, total, 'entities'),
                             'vessel_exclusion': _fp(vessels, 0, 'entities')}}

def task_23():
    import re
    text = _pdf_text('output/documents/enforcement_settlement/ofac_enforcement_pdfs/case_7b2cd5acba8808be.pdf')
    m = re.search(r'engaged in\s+([\d,]+)\s+apparent violations', text, re.I)
    assert m
    document_total = int(m.group(1).replace(',', ''))
    c = _con()
    rows, warehouse_sum = c.execute("select count(*), sum(try_cast(regexp_replace(violation_count,'[^0-9]','') as int)) from fact_enforcement_violation where case_id='7b2cd5acba8808be'").fetchone()
    rows, warehouse_sum = int(rows), int(warehouse_sum)
    return {'answer': {'document_violation_total': document_total, 'warehouse_program_rows': rows,
                       'warehouse_count_sum': warehouse_sum, 'document_vs_warehouse_gap': document_total - warehouse_sum,
                       'counting_rule': 'use_document_case_total_once'},
            'cross_check': 'the Microsoft PDF case total is compared with repeated warehouse program rows',
            'fingerprints': {'document_total': _fp(document_total, warehouse_sum, 'violations'),
                             'warehouse_gap': _fp(document_total - warehouse_sum, 0, 'violations')}}

def task_24():
    import re
    text = _pdf_text('output/documents/enforcement_settlement/ofac_enforcement_pdfs/case_a12a4e954cd116e5.pdf')
    m = re.search(r'for\s+([\d,]+)\s+apparent violations', text, re.I)
    e = re.search(r'([\d,]+)\s+of\s+the\s+([\d,]+)\s+apparent violations were egregious', text, re.I)
    assert m and e
    total, egregious = int(m.group(1).replace(',', '')), int(e.group(1).replace(',', ''))
    c = _con(); blank = int(c.execute("select count(*) from fact_enforcement_settlement where case_id='a12a4e954cd116e5' and (egregious is null or trim(egregious)='')").fetchone()[0])
    return {'answer': {'document_violation_total': total, 'document_egregious_total': egregious,
                       'document_non_egregious_total': total - egregious, 'warehouse_blank_egregious_rows': blank,
                       'counting_rule': 'use_exodus_settlement_document'},
            'cross_check': 'the Exodus settlement narrative supplies the egregious split missing from the warehouse flag',
            'fingerprints': {'egregious_total': _fp(egregious, 0, 'violations'),
                             'warehouse_blank': _fp(blank, 0, 'rows')}}
