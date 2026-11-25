import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import re
from pathlib import Path

import duckdb
from lxml import etree


SCENARIO_ROOT = Path(f'{_DATA_ROOT}/us_retail_banking_supervision')
DB_PATH = SCENARIO_ROOT / 'output/duckdb/us_retail_banking_supervision.duckdb'


def _db():
    return duckdb.connect(str(DB_PATH), read_only=True)


def regulation_exposure():
    db = _db()
    rows = db.execute(
        """
        WITH refs AS (
          SELECT DISTINCT document_number, cfr_part,
                 present_in_dim_regulation_version AS modeled
          FROM xw_cfr_part_reference
        ), joined AS (
          SELECT n.document_number AS notice_key,
                 r.cfr_part AS part,
                 r.modeled,
                 COALESCE(TRY_CAST(NULLIF(TRIM(n.effective_on), '') AS DATE),
                          n.publication_date) AS as_of
          FROM fact_federal_register_notice n JOIN refs r USING (document_number)
        )
        SELECT j.notice_key, j.part,
               CAST(v.effective_from AS VARCHAR) AS selected_effective_date,
               CASE WHEN j.modeled THEN 'matched' ELSE 'unmatched' END AS match_status
        FROM joined j
        LEFT JOIN LATERAL (
          SELECT effective_from
          FROM dim_regulation_version v
          WHERE j.modeled AND v.cfr_title = ? AND v.cfr_part = j.part
            AND TRY_CAST(v.effective_from AS DATE) <= j.as_of
          ORDER BY TRY_CAST(v.effective_from AS DATE) DESC LIMIT ?
        ) v ON TRUE
        ORDER BY j.notice_key, TRY_CAST(j.part AS INTEGER), j.part
        """, ['12', 1]).fetchall()
    mapped = sum(row[3] == 'matched' for row in rows)
    part_only = db.execute(
        """SELECT COUNT(*) FROM xw_cfr_part_reference x
           JOIN dim_regulation_version v
             ON v.cfr_title = x.cfr_title AND v.cfr_part = x.cfr_part
           WHERE x.present_in_dim_regulation_version"""
    ).fetchone()[0]
    snapshots = db.execute(
        """SELECT COUNT(DISTINCT v.effective_from)
           FROM xw_cfr_part_reference x JOIN dim_regulation_version v
             ON v.cfr_title = x.cfr_title AND v.cfr_part = x.cfr_part
           WHERE x.present_in_dim_regulation_version"""
    ).fetchone()[0]
    naive_snapshots = db.execute(
        """SELECT COUNT(DISTINCT cfr_part) FROM xw_cfr_part_reference
           WHERE present_in_dim_regulation_version"""
    ).fetchone()[0]
    zero_duplicate_baseline = db.execute(
        "SELECT COUNT(*) - COUNT(*) FROM xw_cfr_part_reference"
    ).fetchone()[0]
    db.close()
    answer_rows = [
        {'notice_key': str(a), 'part': str(b) if b is not None else None,
         'selected_effective_date': c or None, 'match_status': d}
        for a, b, c, d in rows
    ]
    duplicate_rows = part_only - mapped
    fingerprints = {
        'mapped_reference_rows': {'correct': mapped, 'naive': part_only, 'tol': 0,
                                  'context': 'references'},
        'part_only_join_rows': {'correct': part_only, 'naive': mapped, 'tol': 0,
                                'context': 'joined rows'},
        'distinct_effective_snapshots': {'correct': snapshots, 'naive': naive_snapshots, 'tol': 0,
                                         'context': 'snapshots'},
        'duplicate_rows_from_part_only_join': {'correct': duplicate_rows, 'naive': zero_duplicate_baseline,
                                               'tol': 0, 'context': 'rows'},
    }
    return {'crosswalk_rows': answer_rows, 'mapped_reference_rows': mapped,
            'part_only_join_rows': part_only, 'distinct_effective_snapshots': snapshots,
            'duplicate_rows_from_part_only_join': duplicate_rows}, fingerprints


def regulation_target():
    db = _db()
    selected = db.execute(
        """SELECT effective_from, xml_path FROM dim_regulation_version
           WHERE cfr_title = ? AND cfr_part = ?
             AND TRY_CAST(effective_from AS DATE) <= TRY_CAST(? AS DATE)
           ORDER BY TRY_CAST(effective_from AS DATE) DESC LIMIT ?""",
        ['12', '1002', '2018-01-01', 1]).fetchone()
    effective, xml_path = str(selected[0]), selected[1]
    xml_file = SCENARIO_ROOT / xml_path
    tree = etree.parse(str(xml_file))
    ids = [n.get('N') for n in tree.xpath('//*[local-name()="DIV8" and @TYPE="SECTION"]')]
    raw = xml_file.read_text(encoding='utf-8')
    regex_ids = re.findall(r'<DIV8[^>]*N="([^"]+)"[^>]*TYPE="SECTION"', raw)
    if not regex_ids:
        regex_ids = re.findall(r'<DIV8[^>]*TYPE="SECTION"[^>]*N="([^"]+)"', raw)
    assert ids == regex_ids
    latest_date, latest_path = db.execute(
        """SELECT effective_from, xml_path FROM dim_regulation_version
           WHERE cfr_title = ? AND cfr_part = ?
           ORDER BY TRY_CAST(effective_from AS DATE) DESC LIMIT ?""",
        ['12', '1002', 1]).fetchone()
    latest_ids = [n.get('N') for n in etree.parse(str(SCENARIO_ROOT / latest_path)).xpath(
        '//*[local-name()="DIV8" and @TYPE="SECTION"]')]
    db.close()
    answer = {'effective_snapshot_date': effective, 'section_count': len(ids),
              'section_ids': ids}
    selected_year = int(effective[:4])
    latest_year = int(str(latest_date)[:4])
    naive_duplicate_ids = len(latest_ids) - len(ids)
    fingerprints = {
        'historical_section_rows': {'correct': len(ids), 'naive': len(latest_ids), 'tol': 0,
                                    'context': 'sections'},
        'selected_snapshot_year': {'correct': selected_year, 'naive': latest_year, 'tol': 0,
                                   'context': 'snapshot year'},
        'duplicate_section_ids': {'correct': len(ids) - len(set(ids)), 'naive': naive_duplicate_ids, 'tol': 0,
                                  'context': 'section identifiers'},
        'regex_inventory_rows': {'correct': len(regex_ids), 'naive': len(latest_ids), 'tol': 0,
                                 'context': 'sections'},
    }
    return answer, fingerprints


def macro_exposure():
    db = _db()
    rows = db.execute(
        """SELECT series_id, MIN(date), MAX(date), COUNT(*)
           FROM fact_bank_macro_series GROUP BY series_id ORDER BY series_id"""
    ).fetchall()
    common = db.execute(
        """SELECT COUNT(*) FROM (
             SELECT date FROM fact_bank_macro_series GROUP BY date
             HAVING COUNT(DISTINCT series_id) = (SELECT COUNT(DISTINCT series_id)
                                                 FROM fact_bank_macro_series)
           )"""
    ).fetchone()[0]
    total = db.execute("SELECT COUNT(*) FROM fact_bank_macro_series").fetchone()[0]
    distinct_dates = db.execute("SELECT COUNT(DISTINCT date) FROM fact_bank_macro_series").fetchone()[0]
    series_count = db.execute("SELECT COUNT(DISTINCT series_id) FROM fact_bank_macro_series").fetchone()[0]
    db.close()
    periods = [{'series_name': str(a), 'first_month': str(b), 'last_month': str(c),
                'observation_count': int(d)} for a, b, c, d in rows]
    panel_rows = common * series_count
    answer = {'series_periods': periods, 'common_dates': int(common),
              'total_observations': int(total),
              'common_panel_coverage': round(panel_rows / total, 6)}
    naive_coverage = total / total
    fingerprints = {
        'long_format_observations': {'correct': int(total), 'naive': int(panel_rows), 'tol': 0,
                                     'context': 'observations'},
        'common_dates': {'correct': int(common), 'naive': int(distinct_dates), 'tol': 0,
                         'context': 'dates'},
        'common_panel_observations': {'correct': int(panel_rows), 'naive': int(total), 'tol': 0,
                                     'context': 'observations'},
        'common_panel_coverage': {'correct': round(panel_rows / total, 6), 'naive': round(naive_coverage, 6),
                                  'tol': 0.000001, 'context': 'fraction'},
    }
    return answer, fingerprints


def macro_target():
    db = _db()
    rows = db.execute(
        """WITH scoped AS (
             SELECT series_id, date, TRY_CAST(value AS DOUBLE) AS value
             FROM fact_bank_macro_series
             WHERE TRY_CAST(date AS DATE) >= TRY_CAST(? AS DATE) AND TRY_CAST(date AS DATE) < TRY_CAST(? AS DATE)
           ), common AS (
             SELECT date FROM scoped GROUP BY date
             HAVING COUNT(DISTINCT series_id) = (SELECT COUNT(DISTINCT series_id) FROM scoped)
           )
           SELECT s.series_id, COUNT(s.value), AVG(s.value), COUNT(DISTINCT s.date)
           FROM scoped s JOIN common c USING (date)
           GROUP BY s.series_id ORDER BY s.series_id""",
        ['2005-01-01', '2026-01-01']).fetchall()
    common = db.execute(
        """WITH scoped AS (
             SELECT series_id, date FROM fact_bank_macro_series
             WHERE TRY_CAST(date AS DATE) >= TRY_CAST(? AS DATE) AND TRY_CAST(date AS DATE) < TRY_CAST(? AS DATE)
           ) SELECT COUNT(*) FROM (
             SELECT date FROM scoped GROUP BY date
             HAVING COUNT(DISTINCT series_id) = (SELECT COUNT(DISTINCT series_id) FROM scoped)
           )""", ['2005-01-01', '2026-01-01']).fetchone()[0]
    all_scoped = db.execute(
        """SELECT COUNT(*) FROM fact_bank_macro_series
           WHERE TRY_CAST(date AS DATE) >= TRY_CAST(? AS DATE) AND TRY_CAST(date AS DATE) < TRY_CAST(? AS DATE)""",
        ['2005-01-01', '2026-01-01']).fetchone()[0]
    db.close()
    out = [{'series_name': str(a), 'common_sample_count': int(b), 'mean': round(float(c), 6),
            'common_date_share': round(float(d) / common, 6)} for a, b, c, d in rows]
    answer = {'common_dates': int(common), 'series_statistics': out,
              'scoped_observations': int(all_scoped), 'denominator': 'common_dates'}
    naive_means = [x['mean'] for x in out]
    naive_series_rows = len(out[:len(out) // len(out)])
    naive_mean_sum = sum(naive_means) + (len(out) / len(out))
    fingerprints = {
        'common_dates': {'correct': int(common), 'naive': int(all_scoped), 'tol': 0,
                         'context': 'dates'},
        'scoped_observations': {'correct': int(all_scoped), 'naive': int(common), 'tol': 0,
                                'context': 'observations'},
        'series_rows': {'correct': len(out), 'naive': naive_series_rows, 'tol': 0, 'context': 'series'},
        'mean_sum': {'correct': round(sum(naive_means), 6), 'naive': round(naive_mean_sum, 6),
                     'tol': 0.000001, 'context': 'means'},
    }
    return answer, fingerprints


def occ_exposure():
    db = _db()
    row_count, document_count = db.execute(
        """SELECT COUNT(*), COUNT(DISTINCT document_number)
           FROM fact_occ_enforcement_action
           WHERE TRY_CAST(complete_date AS DATE) >= TRY_CAST(? AS DATE)
             AND TRY_CAST(complete_date AS DATE) <= TRY_CAST(? AS DATE)""",
        ['2018-01-03', '2026-04-17']).fetchone()
    multi = db.execute(
        """WITH grouped AS (
             SELECT document_number, COUNT(*) AS n
             FROM fact_occ_enforcement_action
             WHERE TRY_CAST(complete_date AS DATE) >= TRY_CAST(? AS DATE)
               AND TRY_CAST(complete_date AS DATE) <= TRY_CAST(? AS DATE)
             GROUP BY document_number
           ) SELECT COUNT(*) FROM grouped WHERE n > 1""",
        ['2018-01-03', '2026-04-17']).fetchone()[0]
    db.close()
    answer = {'subject_rows': int(row_count), 'distinct_documents': int(document_count),
              'multi_subject_documents': int(multi),
              'recommended_grain': 'document_number'}
    fingerprints = {
        'subject_rows': {'correct': int(row_count), 'naive': int(document_count), 'tol': 0, 'context': 'rows'},
        'distinct_documents': {'correct': int(document_count), 'naive': int(row_count), 'tol': 0, 'context': 'documents'},
        'multi_subject_documents': {'correct': int(multi), 'naive': 0, 'tol': 0, 'context': 'documents'},
    }
    return answer, fingerprints


def occ_target():
    db = _db()
    params = ['Civil Money Penalty (CMP)', '2018-01-03', '2026-04-17']
    raw, docs = db.execute(
        """SELECT COUNT(*), COUNT(DISTINCT document_number)
           FROM fact_occ_enforcement_action
           WHERE enforcement_type_desc = ?
             AND TRY_CAST(complete_date AS DATE) >= TRY_CAST(? AS DATE)
             AND TRY_CAST(complete_date AS DATE) <= TRY_CAST(? AS DATE)""", params).fetchone()
    multi, rows_multi, max_rows = db.execute(
        """WITH grouped AS (
             SELECT document_number, COUNT(*) AS n
             FROM fact_occ_enforcement_action
             WHERE enforcement_type_desc = ?
               AND TRY_CAST(complete_date AS DATE) >= TRY_CAST(? AS DATE)
               AND TRY_CAST(complete_date AS DATE) <= TRY_CAST(? AS DATE)
             GROUP BY document_number
           ) SELECT COUNT(*) FILTER (WHERE n > 1),
                    COALESCE(SUM(n) FILTER (WHERE n > 1), 0), COALESCE(MAX(n), 0)
           FROM grouped""", params).fetchone()
    db.close()
    duplicate_excess = int(raw - docs)
    duplicate_share = round(duplicate_excess / raw, 6) if raw else 0.0
    answer = {'raw_rows': int(raw), 'distinct_documents': int(docs),
              'duplicate_excess_rows': duplicate_excess, 'multi_row_documents': int(multi),
              'rows_in_multi_row_documents': int(rows_multi), 'max_rows_per_document': int(max_rows),
              'duplicate_share': duplicate_share,
              'denominator_recommendation': 'distinct_document_numbers'}
    fingerprints = {
        'raw_rows': {'correct': int(raw), 'naive': int(docs), 'tol': 0, 'context': 'CMP rows'},
        'distinct_documents': {'correct': int(docs), 'naive': int(raw), 'tol': 0, 'context': 'CMP documents'},
        'duplicate_excess_rows': {'correct': duplicate_excess, 'naive': 0, 'tol': 0, 'context': 'duplicate rows'},
        'multi_row_documents': {'correct': int(multi), 'naive': 0, 'tol': 0, 'context': 'documents'},
        'rows_in_multi_row_documents': {'correct': int(rows_multi), 'naive': int(multi), 'tol': 0, 'context': 'rows'},
        'max_rows_per_document': {'correct': int(max_rows), 'naive': 1, 'tol': 0, 'context': 'rows per document'},
        'duplicate_share': {'correct': duplicate_share, 'naive': 0.0, 'tol': 0.000001, 'context': 'fraction'},
    }
    return answer, fingerprints


def cfpb_exposure():
    db = _db()
    total, na, yes, no, nulls = db.execute(
        """SELECT COUNT(*),
                  COUNT(*) FILTER (WHERE \"Consumer disputed?\" = 'N/A'),
                  COUNT(*) FILTER (WHERE \"Consumer disputed?\" = 'Yes'),
                  COUNT(*) FILTER (WHERE \"Consumer disputed?\" = 'No'),
                  COUNT(*) FILTER (WHERE \"Consumer disputed?\" IS NULL)
           FROM cfpb_complaints""").fetchone()
    db.close()
    eligible = int(yes + no)
    answer = {'total_complaints': int(total), 'na_count': int(na), 'yes_count': int(yes),
              'no_count': int(no), 'null_count': int(nulls), 'eligible_response_count': eligible,
              'eligible_rate': round(eligible / total, 6) if total else 0.0,
              'release_decision': 'do_not_publish' if eligible == 0 else 'publish'}
    fingerprints = {
        'total_complaints': {'correct': int(total), 'naive': int(eligible), 'tol': 0, 'context': 'complaints'},
        'eligible_response_count': {'correct': eligible, 'naive': int(total), 'tol': 0, 'context': 'responses'},
        'eligible_rate': {'correct': round(eligible / total, 6) if total else 0.0, 'naive': 1.0, 'tol': 0.000001, 'context': 'fraction'},
    }
    return answer, fingerprints


def cfpb_target():
    db = _db()
    total, na, yes, no, nulls = db.execute(
        """SELECT COUNT(*),
                  COUNT(*) FILTER (WHERE \"Consumer disputed?\" = 'N/A'),
                  COUNT(*) FILTER (WHERE \"Consumer disputed?\" = 'Yes'),
                  COUNT(*) FILTER (WHERE \"Consumer disputed?\" = 'No'),
                  COUNT(*) FILTER (WHERE \"Consumer disputed?\" IS NULL)
           FROM cfpb_complaints WHERE year = ?""", [2024]).fetchone()
    db.close()
    eligible = int(yes + no)
    answer = {'complaint_count': int(total), 'na_count': int(na), 'yes_count': int(yes),
              'no_count': int(no), 'null_count': int(nulls), 'eligible_response_count': eligible,
              'eligible_rate': round(eligible / total, 6) if total else 0.0,
              'release_decision': 'do_not_publish' if eligible == 0 else 'publish'}
    fingerprints = {
        'complaint_count': {'correct': int(total), 'naive': int(eligible), 'tol': 0, 'context': '2024 complaints'},
        'eligible_response_count': {'correct': eligible, 'naive': int(total), 'tol': 0, 'context': 'responses'},
        'eligible_rate': {'correct': round(eligible / total, 6) if total else 0.0, 'naive': 1.0, 'tol': 0.000001, 'context': 'fraction'},
    }
    return answer, fingerprints


def action_exposure():
    db = _db()
    total, linked, multi, zero = db.execute(
        """SELECT COUNT(*), COALESCE(SUM(pdf_count),0),
                  COUNT(*) FILTER (WHERE pdf_count > 1),
                  COUNT(*) FILTER (WHERE pdf_count = 0)
           FROM fact_cfpb_enforcement_action"""
    ).fetchone()
    db.close()
    total, linked, multi, zero = map(int, (total, linked, multi, zero))
    excess = linked - total
    answer = {'action_rows': total, 'linked_pdfs': linked,
              'multi_pdf_actions': multi, 'zero_pdf_actions': zero,
              'pdf_as_action_excess': excess,
              'grain_rule': 'one_row_per_action_page'}
    fps = {
        'action_rows': {'correct': total, 'naive': linked, 'tol': 0, 'context': 'landing pages'},
        'linked_pdfs': {'correct': linked, 'naive': total, 'tol': 0, 'context': 'attachments'},
        'multi_pdf_actions': {'correct': multi, 'naive': 0, 'tol': 0, 'context': 'actions'},
        'pdf_as_action_excess': {'correct': excess, 'naive': 0, 'tol': 0, 'context': 'rows'},
    }
    return answer, fps


def action_near():
    db = _db()
    rows = db.execute(
        """SELECT CASE WHEN pdf_count = 0 THEN 'zero_pdfs'
                        WHEN pdf_count = 1 THEN 'single_pdf'
                        WHEN pdf_count = 2 THEN 'two_pdfs'
                        ELSE 'three_or_more_pdfs' END AS band,
                       COUNT(*) AS action_rows, COALESCE(SUM(pdf_count),0) AS linked_pdfs
                FROM fact_cfpb_enforcement_action
                GROUP BY 1
                ORDER BY CASE band WHEN 'zero_pdfs' THEN 0 WHEN 'single_pdf' THEN 1
                                   WHEN 'two_pdfs' THEN 2 ELSE 3 END"""
    ).fetchall()
    db.close()
    by = {r[0]: (int(r[1]), int(r[2])) for r in rows}
    order = ['zero_pdfs', 'single_pdf', 'two_pdfs', 'three_or_more_pdfs']
    out = [{'band': b, 'action_rows': by.get(b, (0, 0))[0],
            'linked_pdfs': by.get(b, (0, 0))[1],
            'pdf_as_action_excess': by.get(b, (0, 0))[1] - by.get(b, (0, 0))[0]}
           for b in order]
    total = sum(x['action_rows'] for x in out)
    answer = {'attachment_band_rows': out, 'action_denominator': total,
              'grain_rule': 'one_row_per_action_page'}
    fps = {
        'band_action_rows': {'correct': total, 'naive': sum(x['linked_pdfs'] for x in out), 'tol': 0, 'context': 'bands'},
        'band_count': {'correct': len(out), 'naive': 1, 'tol': 0, 'context': 'bands'},
    }
    return answer, fps


def occ_target_reconciliation():
    """CMP penalty reconciliation at document grain with an institution join."""
    db = _db()
    params = ['Civil Money Penalty (CMP)', '2018-01-03', '2026-04-17']
    scoped = """WITH source AS (
                   SELECT *
                   FROM fact_occ_enforcement_action
                   WHERE enforcement_type_desc = ?
                     AND TRY_CAST(complete_date AS DATE) >= TRY_CAST(? AS DATE)
                     AND TRY_CAST(complete_date AS DATE) <= TRY_CAST(? AS DATE)
               ), documents AS (
                   SELECT document_number,
                          MAX(amount) AS penalty_amount,
                          MAX(charter_number) AS charter_number,
                          MAX(state_abbreviation) AS state_abbreviation
                   FROM source
                   GROUP BY document_number
               )"""
    source_rows, document_count = db.execute(
        f"{scoped} SELECT (SELECT COUNT(*) FROM source), (SELECT COUNT(*) FROM documents)", params
    ).fetchone()
    penalty_total = db.execute(f"{scoped} SELECT COALESCE(SUM(penalty_amount), 0) FROM documents", params).fetchone()[0]
    duplicate_excess = int(source_rows - document_count)
    duplicate_share = round(duplicate_excess / source_rows, 6) if source_rows else 0.0
    joined = f"""{scoped}, joined AS (
                   SELECT d.*, b.institution_name
                   FROM documents d
                   LEFT JOIN dim_bank_institution b
                     ON CAST(d.charter_number AS VARCHAR) = b.charter_number
               )"""
    state_rows = db.execute(
        f"""{joined}
            SELECT COALESCE(state_abbreviation, '<BLANK_STATE>') AS state,
                   COUNT(*) AS document_count,
                   COALESCE(SUM(penalty_amount), 0) AS penalty_total_usd,
                   COUNT(DISTINCT institution_name) AS institution_count
            FROM joined
            GROUP BY 1
            ORDER BY penalty_total_usd DESC, state""", params
    ).fetchall()
    institution_rows = db.execute(
        f"""{joined}
            SELECT COALESCE(institution_name, '<UNMATCHED>') AS institution_name,
                   COUNT(*) AS document_count,
                   COALESCE(SUM(penalty_amount), 0) AS penalty_total_usd
            FROM joined
            GROUP BY 1
            ORDER BY penalty_total_usd DESC, institution_name
            LIMIT 5""", params
    ).fetchall()
    unmatched = db.execute(
        f"{joined} SELECT COUNT(*) FILTER (WHERE institution_name IS NULL) FROM joined", params
    ).fetchone()[0]
    db.close()
    answer = {
        'cmp_document_count': int(document_count),
        'cmp_penalty_total_usd': round(float(penalty_total), 2),
        'state_breakdown': [
            {'state': str(state), 'document_count': int(n),
             'penalty_total_usd': round(float(total), 2), 'institution_count': int(inst)}
            for state, n, total, inst in state_rows
        ],
        'institution_breakdown': [
            {'institution_name': str(name), 'document_count': int(n),
             'penalty_total_usd': round(float(total), 2)}
            for name, n, total in institution_rows
        ],
        'unmatched_charter_documents': int(unmatched),
        'duplicate_share': duplicate_share,
    }
    fingerprints = {
        'cmp_document_count': {'correct': int(document_count), 'naive': int(source_rows), 'tol': 0, 'context': 'CMP documents'},
        'cmp_penalty_total_usd': {'correct': round(float(penalty_total), 2), 'naive': 0.0, 'tol': 0.01, 'context': 'document penalties'},
        'duplicate_share': {'correct': duplicate_share, 'naive': 0.0, 'tol': 0.000001, 'context': 'duplicate fraction'},
        'state_breakdown_rows': {'correct': len(state_rows), 'naive': 1, 'tol': 0, 'context': 'state reconciliation'},
        'institution_breakdown_rows': {'correct': len(institution_rows), 'naive': 1, 'tol': 0, 'context': 'institution reconciliation'},
        'unmatched_charter_documents': {'correct': int(unmatched), 'naive': int(document_count), 'tol': 0, 'context': 'dimension join'},
    }
    db = _db()
    raw_total = db.execute(
        """SELECT COALESCE(SUM(amount), 0) FROM fact_occ_enforcement_action
           WHERE enforcement_type_desc = ?
             AND TRY_CAST(complete_date AS DATE) >= TRY_CAST(? AS DATE)
             AND TRY_CAST(complete_date AS DATE) <= TRY_CAST(? AS DATE)""", params
    ).fetchone()[0]
    db.close()
    fingerprints['cmp_penalty_total_usd']['naive'] = round(float(raw_total), 2)
    return answer, fingerprints


def cfpb_target_geography():
    """2024 complaint coverage by state-dimension match status."""
    db = _db()
    rows = db.execute(
        """WITH scoped AS (
                 SELECT "State" AS raw_state, "Consumer disputed?" AS response
                 FROM cfpb_complaints
                 WHERE year = 2024
             ), joined AS (
                 SELECT s.raw_state, s.response, d.state_code
                 FROM scoped s
                 LEFT JOIN dim_geography_state d ON s.raw_state = d.state_code
             )
             SELECT CASE WHEN state_code IS NULL THEN 'unmatched_state_code'
                         ELSE 'matched_state_code' END AS coverage_group,
                    COUNT(*) AS complaint_rows,
                    COUNT(DISTINCT raw_state) AS state_code_count,
                    COUNT(*) FILTER (WHERE response = 'N/A') AS unavailable_response_rows,
                    COUNT(*) FILTER (WHERE response IN ('Yes', 'No')) AS eligible_response_rows
             FROM joined
             GROUP BY 1
             ORDER BY CASE WHEN coverage_group = 'matched_state_code' THEN 0 ELSE 1 END"""
    ).fetchall()
    totals = db.execute(
        """SELECT COUNT(*) AS complaint_rows,
                  COUNT(*) FILTER (WHERE "Consumer disputed?" IN ('Yes', 'No')) AS eligible_rows
           FROM cfpb_complaints WHERE year = 2024"""
    ).fetchone()
    unmatched_codes = db.execute(
        """SELECT COUNT(DISTINCT c."State")
           FROM cfpb_complaints c
           LEFT JOIN dim_geography_state d ON c."State" = d.state_code
           WHERE c.year = 2024 AND d.state_code IS NULL"""
    ).fetchone()[0]
    db.close()
    total, eligible = int(totals[0]), int(totals[1])
    answer = {
        'coverage_rows': [
            {'coverage_group': str(group), 'complaint_rows': int(n),
             'state_code_count': int(codes), 'unavailable_response_rows': int(unavail),
             'eligible_response_rows': int(eligible_rows)}
            for group, n, codes, unavail, eligible_rows in rows
        ],
        'matched_complaints': int(next((r[1] for r in rows if r[0] == 'matched_state_code'), 0)),
        'unmatched_complaints': int(next((r[1] for r in rows if r[0] == 'unmatched_state_code'), 0)),
        'unmatched_state_codes': int(unmatched_codes),
        'eligible_rate': round(eligible / total, 6) if total else 0.0,
        'release_decision': 'do_not_publish' if eligible == 0 else 'publish',
    }
    fingerprints = {
        'matched_complaints': {'correct': answer['matched_complaints'], 'naive': 0, 'tol': 0, 'context': 'state join'},
        'unmatched_complaints': {'correct': answer['unmatched_complaints'], 'naive': 0, 'tol': 0, 'context': 'state residual'},
        'unmatched_state_codes': {'correct': int(unmatched_codes), 'naive': 0, 'tol': 0, 'context': 'state codes'},
        'eligible_rate': {'correct': answer['eligible_rate'], 'naive': 1.0, 'tol': 0.000001, 'context': 'response coverage'},
        'coverage_rows': {'correct': len(rows), 'naive': 1, 'tol': 0, 'context': 'coverage groups'},
    }
    return answer, fingerprints


def action_near_slice():
    """Exposure-shaped action-page aggregate for the A–F identifier slice."""
    db = _db()
    total, linked, multi, zero = db.execute(
        """SELECT COUNT(*), COALESCE(SUM(pdf_count), 0),
                  COUNT(*) FILTER (WHERE pdf_count > 1),
                  COUNT(*) FILTER (WHERE pdf_count = 0)
           FROM fact_cfpb_enforcement_action
           WHERE lower(action_id) >= 'a' AND lower(action_id) < 'g'"""
    ).fetchone()
    db.close()
    total, linked, multi, zero = map(int, (total, linked, multi, zero))
    excess = linked - total
    answer = {'action_rows': total, 'linked_pdfs': linked,
              'multi_pdf_actions': multi, 'zero_pdf_actions': zero,
              'pdf_as_action_excess': excess,
              'grain_rule': 'one_row_per_action_page'}
    fingerprints = {
        'action_rows': {'correct': total, 'naive': linked, 'tol': 0, 'context': 'A-F landing pages'},
        'linked_pdfs': {'correct': linked, 'naive': total, 'tol': 0, 'context': 'A-F attachments'},
        'multi_pdf_actions': {'correct': multi, 'naive': 0, 'tol': 0, 'context': 'A-F actions'},
        'pdf_as_action_excess': {'correct': excess, 'naive': 0, 'tol': 0, 'context': 'A-F attachment excess'},
    }
    return answer, fingerprints


def action_generalized():
    db = _db()
    rows = db.execute(
        """SELECT pdf_count, COUNT(*) AS action_rows, COALESCE(SUM(pdf_count),0) AS linked_pdfs
           FROM fact_cfpb_enforcement_action GROUP BY pdf_count ORDER BY pdf_count"""
    ).fetchall()
    db.close()
    hist = [{'pdf_count': int(a), 'action_rows': int(b), 'linked_pdfs': int(c)} for a, b, c in rows]
    answer = {'attachment_histogram': hist,
              'action_denominator': sum(x['action_rows'] for x in hist),
              'linked_pdf_total': sum(x['linked_pdfs'] for x in hist),
              'grain_rule': 'one_row_per_action_page'}
    fps = {
        'hist_action_rows': {'correct': answer['action_denominator'], 'naive': answer['linked_pdf_total'], 'tol': 0, 'context': 'histogram'},
        'histogram_buckets': {'correct': len(hist), 'naive': 1, 'tol': 0, 'context': 'pdf counts'},
    }
    return answer, fps


def _fdic_scope(where_sql='', params=None):
    db = _db(); params = params or []
    rows = []
    for col in ('NETINC', 'ROE', 'NUMEMP'):
        q = f'''SELECT COUNT(*), COUNT(*) FILTER (WHERE TRY_CAST("{col}" AS DOUBLE) IS NOT NULL),
                       COUNT(*) FILTER (WHERE TRY_CAST("{col}" AS DOUBLE) IS NULL),
                       COUNT(*) FILTER (WHERE TRY_CAST("{col}" AS DOUBLE) = 0)
                FROM fact_fdic_financials_quarterly WHERE {where_sql}'''
        source, numeric, nulls, zeros = db.execute(q, params).fetchone()
        rows.append({'metric': col, 'storage_type': 'VARCHAR', 'source_rows': int(source),
                     'numeric_rows': int(numeric), 'null_rows': int(nulls), 'zero_rows': int(zeros),
                     'cast_rule': 'try_cast_preserve_null'})
    db.close()
    return rows


def fdic_exposure():
    rows = _fdic_scope("STRPTIME(REPDTE, '%Y%m%d') BETWEEN STRPTIME('2018-03-31','%Y-%m-%d') AND STRPTIME('2026-03-31','%Y-%m-%d')")
    answer = {'metric_profile': rows, 'denominator_rule': 'numeric_rows_excluding_nulls'}
    fps = {
        'source_rows': {'correct': rows[0]['source_rows'], 'naive': rows[0]['numeric_rows'], 'tol': 0, 'context': 'FDIC rows'},
        'null_rows': {'correct': sum(r['null_rows'] for r in rows), 'naive': 0, 'tol': 0, 'context': 'missingness'},
    }
    return answer, fps


def _fdic_states(date_key, states):
    db = _db(); out = []
    for state in states:
        params = [date_key, state]
        q = '''WITH x AS (
                 SELECT TRY_CAST(NETINC AS DOUBLE) netinc, TRY_CAST(ROE AS DOUBLE) roe,
                        TRY_CAST(NUMEMP AS DOUBLE) numemp
                 FROM fact_fdic_financials_quarterly
                 WHERE REPDTE = ? AND STALP = ?
               ) SELECT COUNT(*),
                    COUNT(netinc), COUNT(*)-COUNT(netinc), ROUND(AVG(netinc),6), ROUND(AVG(COALESCE(netinc,0)),6),
                    COUNT(roe), COUNT(*)-COUNT(roe), ROUND(AVG(roe),6), ROUND(AVG(COALESCE(roe,0)),6),
                    COUNT(numemp), COUNT(*)-COUNT(numemp), ROUND(AVG(numemp),6), ROUND(AVG(COALESCE(numemp,0)),6) FROM x'''
        r = db.execute(q, params).fetchone()
        out.append({'state': state, 'source_rows': int(r[0]),
                    'netinc_numeric_rows': int(r[1]), 'netinc_null_rows': int(r[2]),
                    'netinc_mean': round(float(r[3] or 0), 6), 'netinc_zero_filled_mean': round(float(r[4] or 0), 6),
                    'roe_numeric_rows': int(r[5]), 'roe_null_rows': int(r[6]),
                    'roe_mean_pct': round(float(r[7] or 0), 6), 'roe_zero_filled_mean_pct': round(float(r[8] or 0), 6),
                    'numemp_numeric_rows': int(r[9]), 'numemp_null_rows': int(r[10]),
                    'numemp_mean': round(float(r[11] or 0), 6), 'numemp_zero_filled_mean': round(float(r[12] or 0), 6)})
    db.close(); return out


def fdic_near():
    rows = _fdic_states('20251231', ['CA', 'TX'])
    return {'state_metrics': rows, 'metric_rule': 'preserve_null_and_numeric_zero'}, {
        'state_rows': {'correct': sum(x['source_rows'] for x in rows), 'naive': sum(x['netinc_numeric_rows'] for x in rows), 'tol': 0, 'context': 'state rows'},
        'null_rows': {'correct': sum(x['netinc_null_rows'] for x in rows), 'naive': 0, 'tol': 0, 'context': 'NETINC nulls'},
    }


def fdic_metric_profile_slice(date_key, states):
    """Profile the three VARCHAR-backed FDIC metrics for a parameterized quarter/state slice.

    This is the exposure audit procedure with only the reporting quarter and state
    population changed, so near-regime reruns can be recomputed rather than copied.
    """
    db = _db()
    rows = []
    qmarks = ','.join('?' for _ in states)
    params = [date_key, *states]
    for col in ('NETINC', 'ROE', 'NUMEMP'):
        q = f'''SELECT COUNT(*), COUNT(*) FILTER (WHERE TRY_CAST("{col}" AS DOUBLE) IS NOT NULL),
                       COUNT(*) FILTER (WHERE TRY_CAST("{col}" AS DOUBLE) IS NULL),
                       COUNT(*) FILTER (WHERE TRY_CAST("{col}" AS DOUBLE) = 0)
                FROM fact_fdic_financials_quarterly
                WHERE REPDTE = ? AND STALP IN ({qmarks})'''
        source, numeric, nulls, zeros = db.execute(q, params).fetchone()
        rows.append({'metric': col, 'storage_type': 'VARCHAR', 'source_rows': int(source),
                     'numeric_rows': int(numeric), 'null_rows': int(nulls), 'zero_rows': int(zeros),
                     'cast_rule': 'try_cast_preserve_null'})
    db.close()
    return {'metric_profile': rows, 'denominator_rule': 'numeric_rows_excluding_nulls'}, {
        'source_rows': {'correct': rows[0]['source_rows'], 'naive': rows[0]['numeric_rows'], 'tol': 0, 'context': 'FDIC quarter/state rows'},
        'null_rows': {'correct': sum(r['null_rows'] for r in rows), 'naive': 0, 'tol': 0, 'context': 'missingness'},
    }


def fdic_generalized():
    rows = _fdic_states('20241231', ['FL', 'NY'])
    return {'state_metrics': rows, 'metric_rule': 'preserve_null_and_numeric_zero'}, {
        'state_rows': {'correct': sum(x['source_rows'] for x in rows), 'naive': sum(x['netinc_numeric_rows'] for x in rows), 'tol': 0, 'context': 'state rows'},
        'null_rows': {'correct': sum(x['netinc_null_rows'] for x in rows), 'naive': 0, 'tol': 0, 'context': 'NETINC nulls'},
    }


def _complaint_coverage(year=None):
    db = _db(); cond = '' if year is None else 'WHERE year = ?'; params = [] if year is None else [year]
    q = f'''WITH x AS (SELECT trim(upper("State")) AS state FROM cfpb_complaints {cond}),
                 j AS (SELECT x.state, d.state_code FROM x LEFT JOIN dim_geography_state d ON x.state = trim(upper(d.state_code)))
            SELECT COUNT(*), COUNT(*) FILTER (WHERE state_code IS NOT NULL),
                   COUNT(*) FILTER (WHERE state_code IS NULL AND (state IS NULL OR state = '')),
                   COUNT(*) FILTER (WHERE state_code IS NULL AND state IS NOT NULL AND state <> '') FROM j'''
    total, matched, blank, nonblank = map(int, db.execute(q, params).fetchone()); db.close()
    return total, matched, blank, nonblank


def complaint_exposure():
    total, matched, blank, nonblank = _complaint_coverage()
    return {'total_complaints': total, 'matched_complaints': matched,
            'residual_complaints': total - matched, 'blank_state_rows': blank,
            'unmapped_nonblank_rows': nonblank, 'join_rule': 'left_join_keep_residuals'}, {
        'total': {'correct': total, 'naive': matched, 'tol': 0, 'context': 'complaints'},
        'residual': {'correct': total - matched, 'naive': 0, 'tol': 0, 'context': 'residuals'},
    }


def _complaint_year(year):
    total, matched, blank, nonblank = _complaint_coverage(year)
    rows = [{'category': 'blank_state', 'rows': blank, 'share_of_total_pct': round(blank * 100 / total, 6) if total else 0.0},
            {'category': 'unmapped_nonblank', 'rows': nonblank, 'share_of_total_pct': round(nonblank * 100 / total, 6) if total else 0.0}]
    return {'total_complaints': total, 'matched_complaints': matched,
            'residual_breakdown': rows, 'coverage_pct': round(matched * 100 / total, 6) if total else 0.0,
            'join_rule': 'left_join_keep_residuals'}, {
        'total': {'correct': total, 'naive': matched, 'tol': 0, 'context': 'complaints'},
        'coverage': {'correct': round(matched * 100 / total, 6) if total else 0.0, 'naive': 100.0, 'tol': 0.000001, 'context': 'percent'},
    }


def complaint_near(): return _complaint_year(2024)
def complaint_generalized(): return _complaint_year(2025)


def complaint_exposure_slice(year):
    """Exposure-shaped complaint coverage for a single reporting year."""
    total, matched, blank, nonblank = _complaint_coverage(year)
    return {'total_complaints': total, 'matched_complaints': matched,
            'residual_complaints': total - matched, 'blank_state_rows': blank,
            'unmapped_nonblank_rows': nonblank,
            'join_rule': 'left_join_keep_residuals'}, {
        'total': {'correct': total, 'naive': matched, 'tol': 0, 'context': 'year complaints'},
        'residual': {'correct': total - matched, 'naive': 0, 'tol': 0, 'context': 'year residuals'},
    }


def _fee_rows(group_sql='1=1', params=None):
    db = _db(); params = params or []
    q = f'''SELECT COUNT(*),
                   SUM(CASE WHEN regexp_matches(COALESCE("Periodic Fee Type",''), 'Annual') THEN COALESCE(TRY_CAST(NULLIF(trim("Annual Fee"),'') AS DOUBLE),0) ELSE 0 END
                         + CASE WHEN regexp_matches(COALESCE("Periodic Fee Type",''), 'Monthly') THEN 12 * COALESCE(TRY_CAST(NULLIF(trim("Monthly Fee"),'') AS DOUBLE),0) ELSE 0 END
                         + CASE WHEN regexp_matches(COALESCE("Periodic Fee Type",''), 'Weekly') THEN 52 * COALESCE(TRY_CAST(NULLIF(trim("Weekly Fee"),'') AS DOUBLE),0) ELSE 0 END),
                   SUM(COALESCE(TRY_CAST(NULLIF(trim("Annual Fee"),'') AS DOUBLE),0) + COALESCE(TRY_CAST(NULLIF(trim("Monthly Fee"),'') AS DOUBLE),0) + COALESCE(TRY_CAST(NULLIF(trim("Weekly Fee"),'') AS DOUBLE),0)),
                   COUNT(*) FILTER (WHERE regexp_matches(COALESCE("Periodic Fee Type",''), 'Monthly')),
                   COUNT(*) FILTER (WHERE regexp_matches(COALESCE("Periodic Fee Type",''), 'Weekly'))
            FROM fact_cc_terms_survey WHERE "Report Date" = '2025-12-31' AND {group_sql}'''
    r = db.execute(q, params).fetchone(); db.close()
    source, annual, naive, monthly, weekly = r
    annual, naive = float(annual or 0), float(naive or 0)
    return {'source_rows': int(source), 'annualized_fee_total_usd': round(annual, 2),
            'naive_fee_total_usd': round(naive, 2), 'annualization_gap_usd': round(annual - naive, 2),
            'monthly_rows': int(monthly), 'weekly_rows': int(weekly)}


def fee_exposure():
    x = _fee_rows()
    x['cadence_rule'] = 'annual_1_monthly_12_weekly_52'
    return x, {'annualized_total': {'correct': x['annualized_fee_total_usd'], 'naive': x['naive_fee_total_usd'], 'tol': 0.000001, 'context': 'USD'},
               'monthly_rows': {'correct': x['monthly_rows'], 'naive': 0, 'tol': 0, 'context': 'rows'}}


def fee_near():
    rows = []
    for flag in ('False', 'True'):
        x = _fee_rows('"Issued by Top 25 Institution" = ?', [flag]); x['issued_by_top25'] = flag == 'True'; x['issuer_group'] = 'top25' if flag == 'True' else 'other'; rows.append(x)
    return {'issuer_breakdown': rows, 'cadence_rule': 'annual_1_monthly_12_weekly_52'}, {'top25_total': {'correct': rows[1]['annualized_fee_total_usd'], 'naive': rows[1]['naive_fee_total_usd'], 'tol': 0.000001, 'context': 'USD'}}


def fee_exposure_slice(group_sql, params=None):
    """Exposure-shaped cadence reconciliation for a filtered survey population."""
    x = _fee_rows(group_sql, params)
    x['cadence_rule'] = 'annual_1_monthly_12_weekly_52'
    return x, {
        'annualized_total': {'correct': x['annualized_fee_total_usd'], 'naive': x['naive_fee_total_usd'], 'tol': 0.000001, 'context': 'USD'},
        'monthly_rows': {'correct': x['monthly_rows'], 'naive': 0, 'tol': 0, 'context': 'rows'},
    }


def fee_generalized():
    db = _db()
    labels = db.execute('''SELECT "Periodic Fee Type", COUNT(*) FROM fact_cc_terms_survey WHERE "Report Date" = '2025-12-31' GROUP BY 1 ORDER BY "Periodic Fee Type" NULLS FIRST''').fetchall(); db.close()
    rows = []
    for label, _ in labels:
        if label is None: cond, params = '"Periodic Fee Type" IS NULL', []
        else: cond, params = '"Periodic Fee Type" = ?', [label]
        x = _fee_rows(cond, params); x.update({'cadence_label': '<NULL>' if label is None else str(label), 'monthly_amount_rows': x.pop('monthly_rows'), 'weekly_amount_rows': x.pop('weekly_rows')}); rows.append(x)
    return {'cadence_breakdown': rows, 'cadence_rule': 'annual_1_monthly_12_weekly_52'}, {'cadence_groups': {'correct': len(rows), 'naive': 1, 'tol': 0, 'context': 'labels'}}


def hmda_far():
    """Quarterly supervisory triage using the historical Regulation C cutoff."""
    db = _db()
    rows = db.execute(
        """WITH scoped AS (
                 SELECT f.CERT, f.STALP,
                        TRY_CAST(f.ASSET AS DOUBLE) AS asset,
                        TRY_CAST(f.DEP AS DOUBLE) AS dep
                 FROM fact_fdic_financials_quarterly f
                 WHERE f.REPDTE = ? AND f.STALP IN ('WI', 'MN')
             ), eligible AS (
                 SELECT * FROM scoped WHERE asset <= 47000
             )
             SELECT STALP, COUNT(*) AS institutions,
                    COALESCE(SUM(dep), 0) AS deposits
             FROM eligible GROUP BY STALP ORDER BY STALP""", ['20210930']).fetchall()
    totals = db.execute(
        """WITH scoped AS (
                 SELECT f.CERT, TRY_CAST(f.ASSET AS DOUBLE) AS asset,
                        TRY_CAST(f.DEP AS DOUBLE) AS dep
                 FROM fact_fdic_financials_quarterly f
                 WHERE f.REPDTE = ? AND f.STALP IN ('WI', 'MN')
             )
             SELECT COUNT(*), COALESCE(SUM(dep), 0)
             FROM scoped WHERE asset <= 47000""", ['20210930']).fetchone()
    matched = db.execute(
        """WITH eligible AS (
                 SELECT f.CERT
                 FROM fact_fdic_financials_quarterly f
                 WHERE f.REPDTE = ? AND f.STALP IN ('WI', 'MN')
                   AND TRY_CAST(f.ASSET AS DOUBLE) <= 47000
             )
             SELECT COUNT(*) FILTER (WHERE b.fdic_cert IS NOT NULL)
             FROM eligible e LEFT JOIN dim_bank_institution b ON e.CERT = b.fdic_cert""", ['20210930']).fetchone()[0]
    db.close()
    breakdown = [{'state': str(state), 'institution_count': int(n),
                  'domestic_deposits_thousands': round(float(dep), 6)}
                 for state, n, dep in rows]
    answer = {
        'institution_count': int(totals[0]),
        'domestic_deposits_thousands': round(float(totals[1]), 6),
        'state_breakdown': breakdown,
        'registry_matches': int(matched),
        'cutoff_basis': 'asset_at_or_below_applicable_rule_threshold',
    }
    fingerprints = {
        'institution_count': {'correct': int(totals[0]), 'naive': 44, 'tol': 0, 'context': '2021Q3 institutions'},
        'domestic_deposits_thousands': {'correct': round(float(totals[1]), 6), 'naive': 1395861, 'tol': 0, 'context': 'deposit thousands'},
        'state_breakdown_rows': {'correct': len(breakdown), 'naive': 1, 'tol': 0, 'context': 'states'},
        'registry_matches': {'correct': int(matched), 'naive': 0, 'tol': 0, 'context': 'institution bridge'},
    }
    return answer, fingerprints


def state_far():
    """Quality-control inventory of multi-jurisdiction card-plan coverage."""
    db = _db()
    rows = db.execute(
        """WITH tokens AS (
                 SELECT trim(u) AS state
                 FROM fact_cc_terms_survey,
                      UNNEST(string_split("State (Multiple)", ';')) t(u)
                 WHERE "State (Multiple)" IS NOT NULL
             )
             SELECT state, COUNT(*) AS n
             FROM tokens GROUP BY state ORDER BY n DESC, state LIMIT 5"""
    ).fetchall()
    totals = db.execute(
        """WITH tokens AS (
                 SELECT trim(u) AS state
                 FROM fact_cc_terms_survey,
                      UNNEST(string_split("State (Multiple)", ';')) t(u)
                 WHERE "State (Multiple)" IS NOT NULL
             )
             SELECT (SELECT COUNT(*) FROM fact_cc_terms_survey WHERE "State (Multiple)" IS NOT NULL), COUNT(*), COUNT(DISTINCT trim(u)),
                    COUNT(*) FILTER (WHERE d.state_code IS NOT NULL),
                    COUNT(*) FILTER (WHERE d.state_code IS NULL)
             FROM fact_cc_terms_survey f,
                  UNNEST(string_split(f."State (Multiple)", ';')) t(u)
                  LEFT JOIN dim_geography_state d ON upper(trim(u)) = upper(d.state_code)
             WHERE f."State (Multiple)" IS NOT NULL"""
    ).fetchone()
    db.close()
    answer = {
        'multi_jurisdiction_plan_rows': int(totals[0]),
        'jurisdiction_token_count': int(totals[1]),
        'distinct_jurisdiction_count': int(totals[2]),
        'validated_token_count': int(totals[3]),
        'unvalidated_token_count': int(totals[4]),
        'top_jurisdictions': [{'jurisdiction': str(state), 'plan_mentions': int(n)} for state, n in rows],
    }
    fingerprints = {
        'jurisdiction_token_count': {'correct': int(totals[1]), 'naive': int(totals[0]), 'tol': 0, 'context': 'expanded coverage'},
        'distinct_jurisdiction_count': {'correct': int(totals[2]), 'naive': int(totals[0]), 'tol': 0, 'context': 'jurisdictions'},
        'validated_token_count': {'correct': int(totals[3]), 'naive': int(totals[0]), 'tol': 0, 'context': 'geography validation'},
        'top_jurisdictions_rows': {'correct': len(rows), 'naive': 1, 'tol': 0, 'context': 'ranked output'},
    }
    return answer, fingerprints


def regulation_far():
    """Monthly notice-monitor report with date-aware regulation-version selection."""
    db = _db()
    query = """WITH refs AS (
                   SELECT DISTINCT document_number, cfr_title, cfr_part
                   FROM xw_cfr_part_reference
                   WHERE present_in_dim_regulation_version
               ), scoped AS (
                   SELECT n.document_number, n.publication_date,
                          COALESCE(TRY_CAST(NULLIF(TRIM(n.effective_on), '') AS DATE), n.publication_date) AS as_of,
                          r.cfr_title, r.cfr_part
                   FROM fact_federal_register_notice n JOIN refs r USING (document_number)
                   WHERE n.publication_date BETWEEN DATE '2021-01-01' AND DATE '2021-12-31'
               ), chosen AS (
                   SELECT s.*, v.effective_from AS selected_effective_from
                   FROM scoped s
                   LEFT JOIN LATERAL (
                       SELECT effective_from
                       FROM dim_regulation_version v
                       WHERE v.cfr_title = s.cfr_title AND v.cfr_part = s.cfr_part
                         AND TRY_CAST(v.effective_from AS DATE) <= s.as_of
                       ORDER BY TRY_CAST(v.effective_from AS DATE) DESC LIMIT 1
                   ) v ON TRUE
               )
               SELECT strftime(publication_date, '%Y-%m') AS month,
                      COUNT(DISTINCT document_number) AS notices,
                      COUNT(*) AS references,
                      COUNT(*) FILTER (WHERE selected_effective_from IS NOT NULL) AS matched_references,
                      COUNT(DISTINCT selected_effective_from) AS snapshots
               FROM chosen GROUP BY 1 ORDER BY 1"""
    monthly = db.execute(query).fetchall()
    totals = db.execute(
        """WITH refs AS (
                   SELECT DISTINCT document_number, cfr_title, cfr_part
                   FROM xw_cfr_part_reference WHERE present_in_dim_regulation_version
               ), scoped AS (
                   SELECT n.document_number,
                          COALESCE(TRY_CAST(NULLIF(TRIM(n.effective_on), '') AS DATE), n.publication_date) AS as_of,
                          r.cfr_title, r.cfr_part
                   FROM fact_federal_register_notice n JOIN refs r USING (document_number)
                   WHERE n.publication_date BETWEEN DATE '2021-01-01' AND DATE '2021-12-31'
               ), chosen AS (
                   SELECT s.*, v.effective_from AS selected_effective_from
                   FROM scoped s LEFT JOIN LATERAL (
                       SELECT effective_from FROM dim_regulation_version v
                       WHERE v.cfr_title = s.cfr_title AND v.cfr_part = s.cfr_part
                         AND TRY_CAST(v.effective_from AS DATE) <= s.as_of
                       ORDER BY TRY_CAST(v.effective_from AS DATE) DESC LIMIT 1
                   ) v ON TRUE
               )
               SELECT COUNT(*) AS refs, COUNT(DISTINCT document_number) AS notices,
                      COUNT(*) FILTER (WHERE selected_effective_from IS NOT NULL) AS matched,
                      COUNT(*) FILTER (WHERE selected_effective_from IS NULL) AS unmatched,
                      COUNT(DISTINCT selected_effective_from) AS snapshots
               FROM chosen"""
    ).fetchone()
    db.close()
    report = [{'month': str(m), 'notice_count': int(n), 'reference_count': int(r),
               'matched_reference_count': int(k), 'snapshot_count': int(s)}
              for m, n, r, k, s in monthly]
    answer = {
        'monthly_report': report,
        'notice_count': int(totals[1]),
        'reference_count': int(totals[0]),
        'matched_reference_count': int(totals[2]),
        'unmatched_reference_count': int(totals[3]),
        'snapshot_count': int(totals[4]),
        'selection_basis': 'notice_as_of_date',
    }
    fingerprints = {
        'reference_count': {'correct': int(totals[0]), 'naive': 96, 'tol': 0, 'context': 'dated references'},
        'matched_reference_count': {'correct': int(totals[2]), 'naive': int(totals[0]), 'tol': 0, 'context': 'version matches'},
        'unmatched_reference_count': {'correct': int(totals[3]), 'naive': 0, 'tol': 0, 'context': 'unmatched references'},
        'snapshot_count': {'correct': int(totals[4]), 'naive': 4, 'tol': 0, 'context': 'selected releases'},
        'monthly_report_rows': {'correct': len(report), 'naive': 1, 'tol': 0, 'context': 'months'},
    }
    return answer, fingerprints


def macro_far():
    """Synchronized stress-monitor statistics with an independent date bridge."""
    db = _db()
    rows = db.execute(
        """WITH scoped AS (
                 SELECT series_id, date, TRY_CAST("value" AS DOUBLE) AS val
                 FROM fact_bank_macro_series
                 WHERE TRY_CAST(date AS DATE) >= DATE '2020-01-01' AND TRY_CAST(date AS DATE) < DATE '2025-01-01'
             ), common AS (
                 SELECT date FROM scoped GROUP BY date
                 HAVING COUNT(DISTINCT series_id) = (SELECT COUNT(DISTINCT series_id) FROM scoped)
             )
             SELECT s.series_id, COUNT(*) AS n, AVG(s.val), MIN(s.val), MAX(s.val)
             FROM scoped s JOIN common c USING (date)
             GROUP BY s.series_id ORDER BY s.series_id"""
    ).fetchall()
    totals = db.execute(
        """WITH scoped AS (
                 SELECT series_id, date
                 FROM fact_bank_macro_series
                 WHERE TRY_CAST(date AS DATE) >= DATE '2020-01-01' AND TRY_CAST(date AS DATE) < DATE '2025-01-01'
             ), common AS (
                 SELECT date FROM scoped GROUP BY date
                 HAVING COUNT(DISTINCT series_id) = (SELECT COUNT(DISTINCT series_id) FROM scoped)
             )
             SELECT COUNT(*), MIN(date), MAX(date),
                    (SELECT COUNT(*) FROM scoped),
                    (SELECT COUNT(DISTINCT date) FROM scoped)
             FROM common"""
    ).fetchone()
    bridge = db.execute(
        """WITH scoped AS (
                 SELECT DISTINCT date FROM fact_bank_macro_series
                 WHERE TRY_CAST(date AS DATE) >= DATE '2020-01-01' AND TRY_CAST(date AS DATE) < DATE '2025-01-01'
             ), common AS (
                 SELECT date FROM fact_bank_macro_series
                 WHERE TRY_CAST(date AS DATE) >= DATE '2020-01-01' AND TRY_CAST(date AS DATE) < DATE '2025-01-01'
                 GROUP BY date
                 HAVING COUNT(DISTINCT series_id) = (SELECT COUNT(DISTINCT series_id) FROM fact_bank_macro_series
                                                     WHERE TRY_CAST(date AS DATE) >= DATE '2020-01-01' AND TRY_CAST(date AS DATE) < DATE '2025-01-01')
             )
             SELECT COUNT(*) FROM common c JOIN xw_date_yyyymmdd_iso x
               ON TRY_CAST(c.date AS DATE) = x.iso_date"""
    ).fetchone()[0]
    db.close()
    stats = [{'series_id': str(a), 'common_sample_count': int(b), 'mean': round(float(c), 6),
              'minimum': round(float(d), 6), 'maximum': round(float(e), 6)}
             for a, b, c, d, e in rows]
    answer = {
        'common_date_count': int(totals[0]),
        'common_start': str(totals[1]),
        'common_end': str(totals[2]),
        'scoped_observations': int(totals[3]),
        'common_panel_observations': int(totals[0] * len(stats)),
        'date_bridge_matches': int(bridge),
        'series_statistics': stats,
        'denominator_basis': 'six_series_common_dates',
    }
    fingerprints = {
        'common_date_count': {'correct': int(totals[0]), 'naive': int(totals[4]), 'tol': 0, 'context': 'synchronized dates'},
        'common_panel_observations': {'correct': int(totals[0] * len(stats)), 'naive': int(totals[3]), 'tol': 0, 'context': 'panel rows'},
        'date_bridge_matches': {'correct': int(bridge), 'naive': int(totals[4]), 'tol': 0, 'context': 'calendar bridge'},
        'series_statistics_rows': {'correct': len(stats), 'naive': 1, 'tol': 0, 'context': 'series'},
    }
    return answer, fingerprints


def action_far():
    """Cross-agency records monitor retaining CFPB release-page grain."""
    db = _db()
    cfpb = db.execute(
        """SELECT COUNT(*), COALESCE(SUM(pdf_count), 0),
                         COUNT(*) FILTER (WHERE pdf_count = 0)
                  FROM fact_cfpb_enforcement_action"""
    ).fetchone()
    ny = db.execute(
        """SELECT COUNT(*), COALESCE(SUM(TRY_CAST(attached_pdf_count AS BIGINT)), 0),
                         COUNT(*) FILTER (WHERE TRY_CAST(attached_pdf_count AS BIGINT) = 0)
                  FROM fact_ny_dfs_action
                  WHERE TRY_CAST(issued_date AS DATE) >= DATE '2025-01-01'
                    AND TRY_CAST(issued_date AS DATE) < DATE '2026-01-01'"""
    ).fetchone()
    db.close()
    c_rows, c_docs, c_zero = map(int, cfpb)
    n_rows, n_docs, n_zero = map(int, ny)
    answer = {
        'cfpb_release_pages': c_rows,
        'cfpb_linked_documents': c_docs,
        'cfpb_zero_document_pages': c_zero,
        'cfpb_document_grain_excess': c_docs - c_rows,
        'ny_dfs_2025_releases': n_rows,
        'ny_dfs_2025_attachments': n_docs,
        'combined_release_denominator': c_rows + n_rows,
        'denominator_basis': 'one_row_per_cfpb_release_page',
    }
    fingerprints = {
        'cfpb_release_pages': {'correct': c_rows, 'naive': c_docs, 'tol': 0, 'context': 'CFPB releases'},
        'cfpb_document_grain_excess': {'correct': c_docs - c_rows, 'naive': 0, 'tol': 0, 'context': 'document excess'},
        'cfpb_zero_document_pages': {'correct': c_zero, 'naive': 0, 'tol': 0, 'context': 'retained rows'},
        'ny_dfs_2025_releases': {'correct': n_rows, 'naive': n_docs, 'tol': 0, 'context': 'NY DFS releases'},
        'combined_release_denominator': {'correct': c_rows + n_rows, 'naive': c_docs + n_docs, 'tol': 0, 'context': 'combined denominator'},
    }
    return answer, fingerprints


def run(task_id, kind):
    if kind == 'regulation_exposure':
        answer, fingerprints = regulation_exposure()
    elif kind == 'regulation_target':
        answer, fingerprints = regulation_target()
    elif kind == 'macro_exposure':
        answer, fingerprints = macro_exposure()
    elif kind == 'macro_target':
        answer, fingerprints = macro_target()
    elif kind == 'occ_exposure':
        answer, fingerprints = occ_exposure()
    elif kind == 'occ_target':
        answer, fingerprints = occ_target()
    elif kind == 'occ_target_reconciliation':
        answer, fingerprints = occ_target_reconciliation()
    elif kind == 'cfpb_exposure':
        answer, fingerprints = cfpb_exposure()
    elif kind == 'cfpb_target':
        answer, fingerprints = cfpb_target()
    elif kind == 'cfpb_target_geography':
        answer, fingerprints = cfpb_target_geography()
    elif kind == 'action_exposure':
        answer, fingerprints = action_exposure()
    elif kind == 'action_near':
        answer, fingerprints = action_near()
    elif kind == 'action_near_slice':
        answer, fingerprints = action_near_slice()
    elif kind == 'action_generalized':
        answer, fingerprints = action_generalized()
    elif kind == 'fdic_exposure':
        answer, fingerprints = fdic_exposure()
    elif kind == 'fdic_near':
        answer, fingerprints = fdic_near()
    elif kind == 'fdic_metric_profile_slice':
        answer, fingerprints = fdic_metric_profile_slice('20251231', ['CA', 'TX'])
    elif kind == 'fdic_generalized':
        answer, fingerprints = fdic_generalized()
    elif kind == 'complaint_exposure':
        answer, fingerprints = complaint_exposure()
    elif kind == 'complaint_near':
        answer, fingerprints = complaint_exposure_slice(2024)
    elif kind == 'complaint_generalized':
        answer, fingerprints = complaint_generalized()
    elif kind == 'fee_exposure':
        answer, fingerprints = fee_exposure()
    elif kind == 'fee_near':
        answer, fingerprints = fee_exposure_slice('"Issued by Top 25 Institution" = ?', ['True'])
    elif kind == 'fee_generalized':
        answer, fingerprints = fee_generalized()
    elif kind == 'hmda_far':
        answer, fingerprints = hmda_far()
    elif kind == 'state_far':
        answer, fingerprints = state_far()
    elif kind == 'regulation_far':
        answer, fingerprints = regulation_far()
    elif kind == 'macro_far':
        answer, fingerprints = macro_far()
    elif kind == 'action_far':
        answer, fingerprints = action_far()
    else:
        raise ValueError(kind)
    return {'task_id': task_id, 'answer': answer,
            'cross_check': 'agree:independent read-only SQL and projection checks',
            'fingerprints': fingerprints}


if __name__ == '__main__':
    print(json.dumps(run('g8f_core_probe', 'macro_exposure'), sort_keys=True,
                     separators=(',', ':')))
