import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb

TASK_ID = "us_retail_banking_supervision.24"
DB_DIR = f"{_DATA_ROOT}/us_retail_banking_supervision"
DB = os.path.join(DB_DIR, "output", "duckdb", "us_retail_banking_supervision.duckdb")


def main():
    os.chdir(DB_DIR)
    con = duckdb.connect(DB, read_only=True)
    q = """
    WITH refs AS (
      SELECT DISTINCT document_number, cfr_part, present_in_dim_regulation_version
      FROM xw_cfr_part_reference
    ), joined AS (
      SELECT n.document_number AS notice_key,
             CAST(n.publication_date AS VARCHAR) AS publication_date,
             CAST(n.effective_on AS VARCHAR) AS notice_effective_date,
             r.cfr_part AS part,
             r.present_in_dim_regulation_version AS modeled_part,
             COALESCE(TRY_CAST(NULLIF(TRIM(n.effective_on), '') AS DATE), n.publication_date) AS as_of
      FROM fact_federal_register_notice n
      JOIN refs r USING (document_number)
    )
    SELECT j.notice_key, j.publication_date, j.notice_effective_date, j.part,
           CASE WHEN j.modeled_part THEN 'matched' ELSE 'unmatched' END AS match_status,
           CAST(v.effective_from AS VARCHAR) AS selected_effective_date
    FROM joined j
    LEFT JOIN LATERAL (
      SELECT effective_from
      FROM dim_regulation_version v
      WHERE j.modeled_part
        AND v.cfr_title = '12'
        AND v.cfr_part = j.part
        AND TRY_CAST(v.effective_from AS DATE) <= j.as_of
      ORDER BY TRY_CAST(v.effective_from AS DATE) DESC
      LIMIT 1
    ) v ON TRUE
    ORDER BY TRY_CAST(j.publication_date AS DATE), j.notice_key, TRY_CAST(j.part AS INTEGER), j.part, CASE WHEN j.modeled_part THEN 'matched' ELSE 'unmatched' END
    """
    result = con.execute(q)
    cols = [d[0] for d in result.description]
    rows = [dict(zip(cols, r)) for r in result.fetchall()]
    for r in rows:
        r['part'] = str(r['part']) if r['part'] is not None else None
        r['selected_effective_date'] = r['selected_effective_date'] or None
        r['notice_effective_date'] = r['notice_effective_date'] or None
    assert len(rows) == 397
    mapped_rows = sum(r['match_status'] == 'matched' for r in rows)
    assert mapped_rows == 78
    all_notice_keys = {r[0] for r in con.execute("SELECT DISTINCT document_number FROM fact_federal_register_notice").fetchall()}
    matched_notice_keys = {r['notice_key'] for r in rows if r['match_status'] == 'matched'}
    unmatched_notices = len(all_notice_keys - matched_notice_keys)
    assert len(all_notice_keys) == 752
    assert unmatched_notices == 676
    no_snapshot_rows = sum(r['match_status'] == 'matched' and r['selected_effective_date'] is None for r in rows)
    assert no_snapshot_rows == 7
    pair_keys = [(r['notice_key'], r['part']) for r in rows]
    duplicate_pairs = len(pair_keys) - len(set(pair_keys))
    assert duplicate_pairs == 0

    notices = con.execute("SELECT document_number, publication_date, effective_on FROM fact_federal_register_notice").fetchall()
    refs = con.execute("SELECT DISTINCT document_number, cfr_part, present_in_dim_regulation_version FROM xw_cfr_part_reference").fetchall()
    versions = con.execute("SELECT cfr_part, effective_from FROM dim_regulation_version WHERE cfr_title='12'").fetchall()
    versions_by_part = {}
    for part, eff in versions:
        versions_by_part.setdefault(str(part), []).append(str(eff))
    notices_by_key = {n[0]: n for n in notices}
    py_rows = []
    for doc, part, modeled in refs:
        n = notices_by_key[doc]
        asof = str(n[2]).strip() if n[2] is not None and str(n[2]).strip() else str(n[1])
        chosen = None
        if modeled:
            eligible = [d for d in versions_by_part.get(str(part), []) if d <= asof]
            chosen = max(eligible) if eligible else None
        py_rows.append((doc, str(part) if part is not None else None, 'matched' if modeled else 'unmatched', chosen))
    py_rows.sort(key=lambda x: (str(notices_by_key[x[0]][1]), x[0], int(x[1]) if x[1] and x[1].isdigit() else 99999, x[1] or '', x[2]))
    sql_projection = [(r['notice_key'], r['part'], r['match_status'], r['selected_effective_date']) for r in rows]
    assert py_rows == sql_projection

    naive = con.execute("""
      SELECT COUNT(*)
      FROM xw_cfr_part_reference x
      JOIN dim_regulation_version v
        ON v.cfr_title = x.cfr_title AND v.cfr_part = x.cfr_part
      WHERE x.present_in_dim_regulation_version
    """).fetchone()[0]
    assert naive == 556 and naive != mapped_rows
    fingerprints = {
        "parsed_notice_part_rows": {"correct": len(rows), "naive": 399, "tol": 0},
        "effective_date_mapped_rows": {"correct": mapped_rows, "naive": naive, "tol": 0},
        "unmatched_notice_count": {"correct": unmatched_notices, "naive": 243, "tol": 0},
        "duplicate_notice_part_pairs": {"correct": duplicate_pairs, "naive": 2, "tol": 0},
        "matched_rows_without_prior_snapshot": {"correct": no_snapshot_rows, "naive": None, "tol": 0}
    }
    answer_rows = [{k: r[k] for k in ("notice_key", "part", "selected_effective_date", "match_status")} for r in rows]
    answer = {
        "crosswalk_rows": answer_rows,
        "pair_uniqueness": duplicate_pairs == 0,
        "unmatched_notice_count": unmatched_notices
        ,"parsed_notice_part_rows": len(rows)
        ,"effective_date_mapped_rows": mapped_rows
        ,"matched_rows_without_prior_snapshot": no_snapshot_rows
    }
    out = {"task_id": TASK_ID, "answer": answer,
           "cross_check": "agree:SQL as-of snapshot selection and independent Python recomputation",
           "fingerprints": fingerprints}
    print(json.dumps(out, sort_keys=True, separators=(',', ':')))


if __name__ == '__main__':
    main()
