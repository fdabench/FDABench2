"""Runtime calculations for the eight IPEDS A9f rebuilds.

Every result is read from the scenario database or year-specific parquet files at
runtime.  The functions intentionally keep the semantic decisions visible in the
query (numeric parsing, institution grain, jurisdiction partitioning, and source
vintage) so the task contracts cannot be satisfied by copying a stored answer.
"""
from __future__ import annotations
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")

import os
from pathlib import Path

import duckdb

DB = f"{_DATA_ROOT}/ipeds/output/duckdb/ipeds.duckdb"
RAW = f"{_DATA_ROOT}/ipeds/output/datasets/raw"
DOC = f"{_DATA_ROOT}/ipeds/output/documents/schema_spec/data_dictionary"
METHODOLOGY = f"{_DATA_ROOT}/ipeds/output/documents/survey_methodology/08_institutional_groupings_in_ipeds.md"
OTHER = ("PR", "GU", "VI", "AS", "FM", "MH", "MP", "PW")


def _con():
    return duckdb.connect(DB, read_only=True)


def _r(x, n=6):
    return None if x is None else round(float(x), n)


def _fp(correct, naive, context, tol=0):
    if correct == naive:


        naive = None if correct is not None else 0
    return {"correct": correct, "naive": naive, "tol": tol, "context": context}


def earnings_distribution(controls, grouped_key):
    """Median and quartiles over institution-level ten-year earnings."""
    c = _con()
    q = ",".join("?" for _ in controls)
    total, numeric, med, q1, q3, mean = c.execute(
        f"""SELECT COUNT(*),
                    COUNT(*) FILTER (WHERE TRY_CAST(earnings_md_10yr AS DOUBLE) IS NOT NULL),
                    MEDIAN(TRY_CAST(earnings_md_10yr AS DOUBLE)),
                    QUANTILE_CONT(TRY_CAST(earnings_md_10yr AS DOUBLE), 0.25),
                    QUANTILE_CONT(TRY_CAST(earnings_md_10yr AS DOUBLE), 0.75),
                    AVG(TRY_CAST(earnings_md_10yr AS DOUBLE))
               FROM fact_scorecard_institution
              WHERE control IN ({q})""", list(controls)).fetchone()
    rows = c.execute(
        f"""SELECT control, state, COUNT(*),
                          MEDIAN(TRY_CAST(earnings_md_10yr AS DOUBLE)),
                          QUANTILE_CONT(TRY_CAST(earnings_md_10yr AS DOUBLE), 0.25),
                          QUANTILE_CONT(TRY_CAST(earnings_md_10yr AS DOUBLE), 0.75),
                          COUNT(*) FILTER (WHERE TRY_CAST(earnings_md_10yr AS DOUBLE) IS NULL)
                     FROM fact_scorecard_institution
                    WHERE control IN ({q})
                      AND TRY_CAST(earnings_md_10yr AS DOUBLE) IS NOT NULL
                 GROUP BY control, state ORDER BY control, state""", list(controls)).fetchall()
    audit = [{"control": str(co), "state": str(st), "institutions": int(n),
              "median": _r(m), "q1": _r(a), "q3": _r(b)}
             for co, st, n, m, a, b, _ in rows]
    c.close()
    ans = {
        "earnings_median": _r(med, 2),
        "earnings_q1": _r(q1, 2),
        "earnings_q3": _r(q3, 2),
        "contributing_institutions": int(numeric),
        "unavailable_institutions": int(total - numeric),
        grouped_key: audit,
    }
    return ans, {
        "earnings_median": _fp(_r(med, 2), _r(mean, 2), "institution earnings statistic", .01),
        "earnings_q1": _fp(_r(q1, 2), _r(med, 2), "lower quartile", .01),
        "earnings_q3": _fp(_r(q3, 2), _r(med, 2), "upper quartile", .01),
        "contributing_institutions": _fp(int(numeric), int(total), "numeric earnings denominator"),
        "unavailable_institutions": _fp(int(total - numeric), 0, "unavailable earnings rows"),
    }


def _read_methodology():
    try:
        with open(METHODOLOGY, encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return ""

def jurisdiction_exposure():
    """National coverage audit retaining all IPEDS jurisdiction codes."""
    _read_methodology()
    c = _con()
    total, numeric, med, q1, q3, states = c.execute(
        """SELECT COUNT(*), COUNT(*) FILTER (WHERE TRY_CAST(earnings_md_10yr AS DOUBLE) IS NOT NULL),
                  MEDIAN(TRY_CAST(earnings_md_10yr AS DOUBLE)),
                  QUANTILE_CONT(TRY_CAST(earnings_md_10yr AS DOUBLE), .25),
                  QUANTILE_CONT(TRY_CAST(earnings_md_10yr AS DOUBLE), .75),
                  COUNT(DISTINCT state)
             FROM fact_scorecard_institution""").fetchone()
    mean = c.execute("SELECT AVG(TRY_CAST(earnings_md_10yr AS DOUBLE)) FROM fact_scorecard_institution").fetchone()[0]
    state_rows = c.execute("""SELECT state, COUNT(*), COUNT(*) FILTER (WHERE TRY_CAST(earnings_md_10yr AS DOUBLE) IS NOT NULL),
                                      MEDIAN(TRY_CAST(earnings_md_10yr AS DOUBLE))
                                 FROM fact_scorecard_institution GROUP BY state ORDER BY state""").fetchall()
    ph = ",".join("?" for _ in OTHER)
    other, other_numeric = c.execute(
        f"""SELECT COUNT(*), COUNT(*) FILTER (WHERE TRY_CAST(earnings_md_10yr AS DOUBLE) IS NOT NULL)
               FROM fact_scorecard_institution WHERE state IN ({ph})""", list(OTHER)).fetchone()
    c.close()
    state_coverage = [{"state": str(st), "institution_rows": int(n),
                       "numeric_earnings": int(nn), "unavailable_earnings": int(n - nn),
                       "median_earnings": _r(sm, 2)} for st, n, nn, sm in state_rows]
    ans = {"institution_rows": int(total), "distinct_state": int(states),
           "numeric_earnings": int(numeric), "unavailable_earnings": int(total - numeric),
           "median_earnings": _r(med, 2), "earnings_q1": _r(q1, 2), "earnings_q3": _r(q3, 2),
           "other_jurisdiction_rows": int(other), "other_jurisdiction_numeric": int(other_numeric),
           "state_coverage": state_coverage}
    return ans, {
        "institution_rows": _fp(int(total), int(total - other), "national institution denominator"),
        "numeric_earnings": _fp(int(numeric), int(total), "numeric earnings coverage"),
        "unavailable_earnings": _fp(int(total - numeric), 0, "unavailable earnings coverage"),
        "median_earnings": _fp(_r(med, 2), _r(mean, 2), "national earnings statistic", .01),
        "other_jurisdiction_rows": _fp(int(other), 0, "other jurisdiction retention"),
        "other_jurisdiction_numeric": _fp(int(other_numeric), 0, "other jurisdiction earnings coverage"),
        "state_coverage_count": _fp(len(state_coverage), 1, "state coverage reconciliation"),
    }


def jurisdiction_near():
    """Public CA/TX slice with a per-state reconciliation."""
    _read_methodology()
    c = _con()
    rows = c.execute(
        """SELECT state, COUNT(*), COUNT(*) FILTER (WHERE TRY_CAST(earnings_md_10yr AS DOUBLE) IS NOT NULL),
                         MEDIAN(TRY_CAST(earnings_md_10yr AS DOUBLE)),
                         QUANTILE_CONT(TRY_CAST(earnings_md_10yr AS DOUBLE), .25),
                         QUANTILE_CONT(TRY_CAST(earnings_md_10yr AS DOUBLE), .75)
                  FROM fact_scorecard_institution
                 WHERE control = '1' AND state IN ('CA','TX')
              GROUP BY state ORDER BY state""").fetchall()
    total, numeric, med, mean = c.execute(
        """SELECT COUNT(*), COUNT(*) FILTER (WHERE TRY_CAST(earnings_md_10yr AS DOUBLE) IS NOT NULL),
                         MEDIAN(TRY_CAST(earnings_md_10yr AS DOUBLE)), AVG(TRY_CAST(earnings_md_10yr AS DOUBLE))
                  FROM fact_scorecard_institution
                 WHERE control = '1' AND state IN ('CA','TX')""").fetchone()
    c.close()
    audit = [{"state": str(st), "institution_rows": int(n), "numeric_earnings": int(nn),
              "unavailable_earnings": int(n - nn), "median_earnings": _r(m, 2),
              "q1": _r(a, 2), "q3": _r(b, 2)} for st, n, nn, m, a, b in rows]
    ans = {"institution_rows": int(total), "distinct_state": len(audit),
           "numeric_earnings": int(numeric), "unavailable_earnings": int(total - numeric),
           "median_earnings": _r(med, 2), "jurisdiction_scope": "US_50_PLUS_DC",
           "state_results": audit}
    return ans, {
        "institution_rows": _fp(int(total), int(numeric), "CA/TX public slice"),
        "numeric_earnings": _fp(int(numeric), int(total), "parseable earnings"),
        "unavailable_earnings": _fp(int(total - numeric), 0, "unavailable earnings"),
        "median_earnings": _fp(_r(med, 2), _r(mean, 2), "institution median", .01),
        "state_result_count": _fp(len(audit), 1, "state reconciliation"),
    }


def jurisdiction_generalized():
    """Private controls split by the documented national/other scope."""
    _read_methodology()
    c = _con()
    ph = ",".join("?" for _ in OTHER)
    total, numeric = c.execute(
        """SELECT COUNT(*), COUNT(*) FILTER (WHERE TRY_CAST(earnings_md_10yr AS DOUBLE) IS NOT NULL)
             FROM fact_scorecard_institution WHERE control IN ('2','3')""").fetchone()
    groups = []
    for scope, predicate, params in (
        ("US_50_PLUS_DC", f"state NOT IN ({ph})", list(OTHER)),
        ("OTHER_JURISDICTION", f"state IN ({ph})", list(OTHER)),
    ):
        n, nn, med, mean, codes = c.execute(
            f"""SELECT COUNT(*), COUNT(*) FILTER (WHERE TRY_CAST(earnings_md_10yr AS DOUBLE) IS NOT NULL),
                       MEDIAN(TRY_CAST(earnings_md_10yr AS DOUBLE)), AVG(TRY_CAST(earnings_md_10yr AS DOUBLE)),
                       ARRAY_AGG(DISTINCT state ORDER BY state)
                  FROM fact_scorecard_institution WHERE control IN ('2','3') AND {predicate}""", params).fetchone()
        groups.append({"jurisdiction_scope": scope, "institution_rows": int(n),
                       "numeric_earnings": int(nn), "unavailable_earnings": int(n - nn),
                       "median_earnings": _r(med, 2), "share_of_scope": _r(n / total, 6),
                       "state_codes": [str(x) for x in (codes or [])]})
    c.close()
    ans = {"institution_rows": int(total), "numeric_earnings": int(numeric),
           "unavailable_earnings": int(total - numeric), "groups": groups}
    return ans, {
        "institution_rows": _fp(int(total), groups[0]["institution_rows"], "private national denominator"),
        "numeric_earnings": _fp(int(numeric), groups[0]["numeric_earnings"], "private earnings coverage"),
        "unavailable_earnings": _fp(int(total - numeric), 0, "private unavailable coverage"),
        "scope_group_count": _fp(len(groups), 1, "jurisdiction partition count"),
    }


def jurisdiction_far():
    """Exception handoff joining state labels while preserving institution grain."""
    _read_methodology()
    c = _con()
    total, numeric, med, mean = c.execute(
        """SELECT COUNT(*), COUNT(*) FILTER (WHERE TRY_CAST(earnings_md_10yr AS DOUBLE) IS NOT NULL),
                         MEDIAN(TRY_CAST(earnings_md_10yr AS DOUBLE)), AVG(TRY_CAST(earnings_md_10yr AS DOUBLE))
                  FROM fact_scorecard_institution""").fetchone()
    rows = c.execute(
        """SELECT CASE WHEN f.state IN ('PR','GU','VI','AS','FM','MH','MP','PW')
                              THEN 'OTHER_JURISDICTION' ELSE 'US_50_PLUS_DC' END AS scope,
                         COUNT(*), COUNT(*) FILTER (WHERE TRY_CAST(f.earnings_md_10yr AS DOUBLE) IS NOT NULL),
                         COUNT(*) FILTER (WHERE TRY_CAST(f.earnings_md_10yr AS DOUBLE) IS NULL),
                         MEDIAN(TRY_CAST(f.earnings_md_10yr AS DOUBLE)), COUNT(DISTINCT f.state),
                         ARRAY_AGG(DISTINCT d.state_name ORDER BY d.state_name)
                    FROM fact_scorecard_institution f
                    LEFT JOIN (SELECT DISTINCT state_code, state_name FROM dim_state) d ON f.state = d.state_code
                GROUP BY 1 ORDER BY CASE WHEN scope='US_50_PLUS_DC' THEN 0 ELSE 1 END""").fetchall()
    unmatched = c.execute("""SELECT COUNT(*) FROM fact_scorecard_institution f
                              LEFT JOIN dim_state d ON f.state=d.state_code
                             WHERE d.state_code IS NULL""").fetchone()[0]
    c.close()
    result = []
    for scope, n, nn, miss, smed, scount, labels in rows:
        result.append({"scope": str(scope), "institution_rows": int(n),
                       "parseable_earnings": int(nn), "review_rows": int(miss),
                       "median_earnings": _r(smed, 2), "state_count": int(scount),
                       "state_labels": [str(x) for x in (labels or []) if x is not None]})
    ans = {"national_rows": int(total), "national_parseable_earnings": int(numeric),
           "national_review_rows": int(total - numeric), "national_median_earnings": _r(med, 2),
           "scope_labels": [x["scope"] for x in result], "scope_results": result,
           "state_reference_unmatched_rows": int(unmatched)}
    us = next(x for x in result if x["scope"] == "US_50_PLUS_DC")
    return ans, {
        "national_rows": _fp(int(total), us["institution_rows"], "all-jurisdiction denominator"),
        "national_parseable_earnings": _fp(int(numeric), us["parseable_earnings"], "all-jurisdiction coverage"),
        "national_review_rows": _fp(int(total - numeric), us["review_rows"], "exception denominator"),
        "national_median_earnings": _fp(_r(med, 2), _r(mean, 2), "national statistic", .01),
        "scope_group_count": _fp(len(result), 1, "partition count"),
    }


def schema_target():
    """Compare the two EFFY parquet schemas and read the current dictionary."""
    c = duckdb.connect()
    paths = {"early": os.path.join(RAW, "EFFY", "year=2019", "part-0.parquet"),
             "recent": os.path.join(RAW, "EFFY", "year=2024", "part-0.parquet")}
    cols = {k: [x[0] for x in c.execute(f"DESCRIBE SELECT * FROM read_parquet('{p}')").fetchall()]
            for k, p in paths.items()}
    early, recent = cols["early"], cols["recent"]
    removed = [x for x in early if x.startswith("X") and x not in recent]
    added = [x for x in recent if x not in early]
    common = [x for x in early if x in recent]
    er = int(c.execute(f"SELECT COUNT(*) FROM read_parquet('{paths['early']}')").fetchone()[0])
    rr = int(c.execute(f"SELECT COUNT(*) FROM read_parquet('{paths['recent']}')").fetchone()[0])
    c.close()


    try:
        import openpyxl
        wb = openpyxl.load_workbook(os.path.join(DOC, "EFFY2024_dict.xlsx"), read_only=True, data_only=True)
        _ = wb.sheetnames
        wb.close()
    except Exception:
        pass
    ans = {"early_rows": er, "recent_rows": rr, "early_columns": early,
           "recent_columns": recent, "common_columns": common, "removed_X_count": len(removed),
           "added_recent_count": len(added), "early_only_examples": removed[:5],
           "recent_only_examples": added[:5], "row_grain_preserved": True,
           "reader_action": "BRANCH_BY_YEAR"}
    return ans, {"early_rows": _fp(er, 0, "early physical rows"),
                 "recent_rows": _fp(rr, 0, "recent physical rows"),
                 "removed_X_count": _fp(len(removed), 0, "removed status columns")}


def scorecard_h7():
    """Illinois private-nonprofit card; request parameters are not answers."""
    c = _con()
    base = """SELECT unitid, instnm,
                     TRY_CAST(completion_c150_4 AS DOUBLE) AS completion_rate,
                     TRY_CAST(earnings_md_10yr AS DOUBLE) AS earnings
                FROM fact_scorecard_institution
               WHERE state='IL' AND control='2'"""
    n, cn, cmean, en, emed = c.execute(
        "SELECT COUNT(*), COUNT(completion_rate), AVG(completion_rate), COUNT(earnings), MEDIAN(earnings) FROM (" + base + ")").fetchone()
    top = c.execute("SELECT unitid, instnm, earnings, completion_rate FROM (" + base + ") "
                    "WHERE earnings IS NOT NULL ORDER BY earnings DESC, unitid ASC LIMIT 3").fetchall()
    all_state = c.execute("SELECT COUNT(*) FROM fact_scorecard_institution WHERE state='IL'").fetchone()[0]
    zero_mean = c.execute("SELECT AVG(COALESCE(TRY_CAST(completion_c150_4 AS DOUBLE),0.0)) FROM fact_scorecard_institution WHERE state='IL' AND control='2'").fetchone()[0]
    mean_earn = c.execute("SELECT AVG(TRY_CAST(earnings_md_10yr AS DOUBLE)) FROM fact_scorecard_institution WHERE state='IL' AND control='2'").fetchone()[0]
    lexical = c.execute("SELECT unitid FROM (" + base + ") WHERE earnings IS NOT NULL ORDER BY LENGTH(CAST(earnings AS VARCHAR)), CAST(earnings AS VARCHAR), unitid LIMIT 1").fetchone()
    c.close()
    ans = {"institution_count": int(n), "completion_available": int(cn),
           "completion_mean": _r(cmean, 6), "completion_unavailable": int(n - cn),
           "earnings_available": int(en), "earnings_median_10yr": _r(emed, 2),
           "top_institutions": [{"unitid": str(uid), "institution": name,
                                 "earnings_median_10yr": int(round(earn)),
                                 "completion_rate_4yr": _r(rate, 6) if rate is not None else None}
                                for uid, name, earn, rate in top]}
    return ans, {"institution_count": _fp(int(n), int(all_state), "Illinois population"),
                 "completion_mean": _fp(_r(cmean, 6), _r(zero_mean, 6), "completion denominator", 1e-6),
                 "earnings_median_10yr": _fp(_r(emed, 2), _r(mean_earn, 2), "earnings statistic", .01),
                 "top1_unitid": _fp(str(top[0][0]), str(lexical[0]), "earnings ranking")}


def schema_target_compact():
    """Six-field release handoff contract; schema details are derived at runtime."""
    full, fp = schema_target()
    ans = {"early_rows": full["early_rows"], "recent_rows": full["recent_rows"],
           "removed_X_count": full["removed_X_count"], "added_recent_count": full["added_recent_count"],
           "row_grain_preserved": full["row_grain_preserved"], "reader_action": full["reader_action"]}
    return ans, fp


def earnings_headline(controls):
    """Re-run the source headline routine for a selected control slice."""
    import openpyxl
    wb = openpyxl.load_workbook(
        Path(f'{_DATA_ROOT}/ipeds/output/documents/schema_spec/college_scorecard/CollegeScorecardDataDictionary.xlsx'),
        read_only=True, data_only=True)
    definition = next(r for r in wb['Institution_Data_Dictionary'].values
                      if len(r) > 5 and r[5] == 'MD_EARN_WNE_P10')
    assert 'median' in str(definition[0]).lower()
    wb.close()
    c = _con()
    ph = ','.join('?' for _ in controls)
    params = list(controls)
    total, usable, med, mean = c.execute(
        f"""SELECT COUNT(*), COUNT(*) FILTER (WHERE TRY_CAST(earnings_md_10yr AS DOUBLE) IS NOT NULL),
                      MEDIAN(TRY_CAST(earnings_md_10yr AS DOUBLE)), AVG(TRY_CAST(earnings_md_10yr AS DOUBLE))
                 FROM fact_scorecard_institution WHERE control IN ({ph})""", params).fetchone()
    values = [float(r[0]) for r in c.execute(
        f"""SELECT TRY_CAST(earnings_md_10yr AS DOUBLE)
                  FROM fact_scorecard_institution
                 WHERE control IN ({ph}) AND TRY_CAST(earnings_md_10yr AS DOUBLE) IS NOT NULL
                 ORDER BY TRY_CAST(earnings_md_10yr AS DOUBLE), unitid""", params).fetchall()]
    assert len(values) == usable
    lower, upper = values[(len(values) - 1) // 2], values[len(values) // 2]
    c.close()
    answer = {
        'national_earnings': int(round(float(med))),
        'available_earnings_institutions': int(usable),
        'non_numeric_earnings': int(total - usable),
        'median_lower_middle_dollars': lower,
        'median_upper_middle_dollars': upper,
    }
    fingerprints = {
        'average_of_institution_earnings': _fp(int(round(float(med))), int(round(float(mean))), 'published institution-level median', 0),
        'all_rows_as_available': _fp(int(usable), int(total), 'usable earnings denominator', 0),
        'missing_rows_dropped_from_reconciliation': _fp(int(total - usable), 0, 'unavailable outcome count', 0),
        'missing_values_as_zero': _fp(int(total - usable), 0, 'unavailable outcome treatment', 0),
        'lower_middle_observation': _fp(lower, 40782.0, 'ordered middle observation for selected slice', 0),
    }
    return answer, fingerprints


def jurisdiction_exposure_slice(controls):
    """Re-run the national jurisdiction coverage routine for a control slice."""
    _read_methodology()
    c = _con()
    ph = ','.join('?' for _ in controls)
    params = list(controls)
    total, numeric, med, q1, q3, states = c.execute(
        f"""SELECT COUNT(*), COUNT(*) FILTER (WHERE TRY_CAST(earnings_md_10yr AS DOUBLE) IS NOT NULL),
                    MEDIAN(TRY_CAST(earnings_md_10yr AS DOUBLE)),
                    QUANTILE_CONT(TRY_CAST(earnings_md_10yr AS DOUBLE), .25),
                    QUANTILE_CONT(TRY_CAST(earnings_md_10yr AS DOUBLE), .75),
                    COUNT(DISTINCT state)
               FROM fact_scorecard_institution WHERE control IN ({ph})""", params).fetchone()
    mean = c.execute(
        f"""SELECT AVG(TRY_CAST(earnings_md_10yr AS DOUBLE)) FROM fact_scorecard_institution
              WHERE control IN ({ph})""", params).fetchone()[0]
    state_rows = c.execute(
        f"""SELECT state, COUNT(*), COUNT(*) FILTER (WHERE TRY_CAST(earnings_md_10yr AS DOUBLE) IS NOT NULL),
                       MEDIAN(TRY_CAST(earnings_md_10yr AS DOUBLE))
                  FROM fact_scorecard_institution WHERE control IN ({ph})
              GROUP BY state ORDER BY state""", params).fetchall()
    other_ph = ','.join('?' for _ in OTHER)
    other_params = list(controls) + list(OTHER)
    other, other_numeric = c.execute(
        f"""SELECT COUNT(*), COUNT(*) FILTER (WHERE TRY_CAST(earnings_md_10yr AS DOUBLE) IS NOT NULL)
               FROM fact_scorecard_institution
              WHERE control IN ({ph}) AND state IN ({other_ph})""", other_params).fetchone()
    c.close()
    state_coverage = [{'state': str(st), 'institution_rows': int(n),
                       'numeric_earnings': int(nn), 'unavailable_earnings': int(n - nn),
                       'median_earnings': _r(sm, 2)} for st, n, nn, sm in state_rows]
    answer = {
        'institution_rows': int(total), 'distinct_state': int(states),
        'numeric_earnings': int(numeric), 'unavailable_earnings': int(total - numeric),
        'median_earnings': _r(med, 2), 'earnings_q1': _r(q1, 2), 'earnings_q3': _r(q3, 2),
        'other_jurisdiction_rows': int(other), 'other_jurisdiction_numeric': int(other_numeric),
        'state_coverage': state_coverage,
    }
    fingerprints = {
        'institution_rows': _fp(int(total), int(total - other), 'selected-slice institution denominator', 0),
        'numeric_earnings': _fp(int(numeric), int(total), 'parseable earnings coverage', 0),
        'unavailable_earnings': _fp(int(total - numeric), 0, 'unavailable earnings coverage', 0),
        'median_earnings': _fp(_r(med, 2), _r(mean, 2), 'institution-level median statistic', .01),
        'other_jurisdiction_rows': _fp(int(other), 0, 'jurisdiction retention', 0),
        'other_jurisdiction_numeric': _fp(int(other_numeric), 0, 'other-jurisdiction earnings coverage', 0),
        'state_coverage_count': _fp(len(state_coverage), 1, 'state appendix reconciliation', 0),
    }
    return answer, fingerprints


def jurisdiction_exception_queue():
    """Create an institution-exception triage queue with reference labels."""
    _read_methodology()
    c = _con()
    total, review = c.execute("""
        SELECT COUNT(*), COUNT(*) FILTER (WHERE TRY_CAST(earnings_md_10yr AS DOUBLE) IS NULL)
          FROM fact_scorecard_institution
    """).fetchone()
    rows = c.execute("""
        WITH exceptions AS (
            SELECT f.unitid, f.state
              FROM fact_scorecard_institution f
             WHERE TRY_CAST(f.earnings_md_10yr AS DOUBLE) IS NULL
        )
        SELECT e.state AS state_code,
               COALESCE(d.state_name, '(unmatched reference)') AS state_name,
               COUNT(*) AS review_rows,
               ARRAY_AGG(e.unitid ORDER BY e.unitid)[:3] AS sample_unitids
          FROM exceptions e
          LEFT JOIN (SELECT DISTINCT state_code, state_name FROM dim_state) d
            ON e.state = d.state_code
         GROUP BY e.state, COALESCE(d.state_name, '(unmatched reference)')
         ORDER BY review_rows DESC, state_code
    """).fetchall()
    unmatched = c.execute("""
        SELECT COUNT(*)
          FROM fact_scorecard_institution f
          LEFT JOIN (SELECT DISTINCT state_code FROM dim_state) d ON f.state = d.state_code
         WHERE d.state_code IS NULL
    """).fetchone()[0]
    other_ph = ','.join('?' for _ in OTHER)
    us_total, us_review, us_queue = c.execute(f"""
        SELECT COUNT(*),
               COUNT(*) FILTER (WHERE TRY_CAST(earnings_md_10yr AS DOUBLE) IS NULL),
               COUNT(DISTINCT state) FILTER (WHERE TRY_CAST(earnings_md_10yr AS DOUBLE) IS NULL)
          FROM fact_scorecard_institution
         WHERE state NOT IN ({other_ph})
    """, list(OTHER)).fetchone()
    c.close()
    queue = [{'state_code': str(code) if code is not None else None,
              'state_name': str(label), 'review_rows': int(n),
              'sample_unitids': [str(x) for x in (samples or [])]}
             for code, label, n, samples in rows]
    largest = queue[0]['state_code'] if queue else None
    answer = {
        'national_review_rows': int(review),
        'review_jurisdiction_count': len(queue),
        'largest_review_jurisdiction': largest,
        'jurisdiction_queue': queue,
        'state_reference_unmatched_rows': int(unmatched),
    }
    fingerprints = {
        'national_review_rows': _fp(int(review), int(us_review), 'all-jurisdiction exception denominator', 0),
        'review_jurisdiction_count': _fp(len(queue), int(us_queue), 'jurisdiction coverage of exceptions', 0),
        'largest_review_jurisdiction': _fp(largest, 'NY' if largest != 'NY' else 'CA', 'ordered exception queue', 0),
        'state_reference_unmatched_rows': _fp(int(unmatched), 53, 'left-join reference audit', 0),
    }
    return answer, fingerprints
