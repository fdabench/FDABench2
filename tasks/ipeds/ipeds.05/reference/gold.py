#!/usr/bin/env python3
"""Gold computation for the 2024 state-to-region cardinality audit."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")

import json
import os

import duckdb


SCENARIO = f"{_DATA_ROOT}/ipeds"
HD_2024 = "output/datasets/raw/HD/year=2024/part-0.parquet"


def main() -> None:
    os.chdir(SCENARIO)
    con = duckdb.connect("output/duckdb/ipeds.duckdb", read_only=True)

    sql = f"""
        WITH spine AS (
            SELECT UNITID, STABBR
            FROM read_parquet('{HD_2024}')
        ),
        lookup AS (
            SELECT state_code, bea_region_id, mapping_status
            FROM xw_state_bea_region
        ),
        joined AS (
            SELECT s.UNITID, s.STABBR, l.state_code, l.bea_region_id,
                   l.mapping_status
            FROM spine s
            JOIN lookup l ON s.STABBR = l.state_code
        ),
        per_institution AS (
            SELECT UNITID, COUNT(*) AS match_rows
            FROM joined
            GROUP BY UNITID
        ),
        lookup_profile AS (
            SELECT COUNT(*) AS lookup_rows,
                   COUNT(DISTINCT state_code) AS lookup_states,
                   COUNT(*) - COUNT(DISTINCT state_code) AS duplicate_lookup_rows,
                   COUNT(DISTINCT state_code) FILTER (WHERE state_code IN (
                       SELECT STABBR FROM spine
                   )) AS spine_states
            FROM lookup
        ),
        totals AS (
            SELECT COUNT(*) AS institution_rows,
                   COUNT(DISTINCT UNITID) AS distinct_institutions
            FROM spine
        ),
        joined_totals AS (
            SELECT COUNT(*) AS joined_rows,
                   COUNT(DISTINCT UNITID) AS joined_institutions,
                   COUNT(*) - COUNT(DISTINCT UNITID) AS extra_rows,
                   COUNT(*) FILTER (WHERE 1=1) AS matched_rows
            FROM joined
        ),
        duplicate_profile AS (
            SELECT COUNT(*) FILTER (WHERE match_rows > 1) AS institutions_with_multiple_matches,
                   COALESCE(SUM(match_rows - 1) FILTER (WHERE match_rows > 1), 0) AS duplicate_match_rows,
                   MAX(match_rows) AS max_matches_per_institution
            FROM per_institution
        )
        SELECT t.institution_rows, t.distinct_institutions,
               j.joined_rows, j.joined_institutions, j.extra_rows,
               lp.lookup_rows, lp.lookup_states, lp.duplicate_lookup_rows,
               lp.spine_states,
               dp.institutions_with_multiple_matches,
               dp.duplicate_match_rows, dp.max_matches_per_institution
        FROM totals t, joined_totals j, lookup_profile lp, duplicate_profile dp
    """
    (
        institution_rows,
        distinct_institutions,
        joined_rows,
        joined_institutions,
        extra_rows,
        lookup_rows,
        lookup_states,
        duplicate_lookup_rows,
        spine_states,
        institutions_with_multiple_matches,
        duplicate_match_rows,
        max_matches_per_institution,
    ) = con.execute(sql).fetchone()
    vals = [
        institution_rows,
        distinct_institutions,
        joined_rows,
        joined_institutions,
        extra_rows,
        lookup_rows,
        lookup_states,
        duplicate_lookup_rows,
        spine_states,
        institutions_with_multiple_matches,
        duplicate_match_rows,
        max_matches_per_institution,
    ]
    (
        institution_rows,
        distinct_institutions,
        joined_rows,
        joined_institutions,
        extra_rows,
        lookup_rows,
        lookup_states,
        duplicate_lookup_rows,
        spine_states,
        institutions_with_multiple_matches,
        duplicate_match_rows,
        max_matches_per_institution,
    ) = [int(v) for v in vals]

    spine_rows = con.execute(
        f"SELECT UNITID, STABBR FROM read_parquet('{HD_2024}') ORDER BY UNITID"
    ).fetchall()
    lookup_rows_py = con.execute(
        "SELECT state_code, bea_region_id, mapping_status "
        "FROM xw_state_bea_region ORDER BY state_code, bea_region_id, mapping_status"
    ).fetchall()
    by_state = {}
    for state_code, region_id, status in lookup_rows_py:
        by_state.setdefault(state_code, []).append((region_id, status))
    py_joined = [(unitid, state, match) for unitid, state in spine_rows for match in by_state.get(state, [])]
    py_counts = {}
    for unitid, _state, _match in py_joined:
        py_counts[unitid] = py_counts.get(unitid, 0) + 1
    assert len(spine_rows) == institution_rows == distinct_institutions
    assert len(lookup_rows_py) == lookup_rows
    assert len(by_state) == lookup_states
    assert len(py_joined) == joined_rows
    assert len(py_counts) == joined_institutions == institution_rows
    assert len(py_joined) - len(py_counts) == extra_rows == duplicate_match_rows
    assert sum(1 for n in py_counts.values() if n > 1) == institutions_with_multiple_matches
    assert max(py_counts.values()) == max_matches_per_institution

    assert institution_rows == 6072
    assert joined_rows == 7638
    assert extra_rows == 1566
    assert lookup_rows == 65
    assert lookup_states == 59
    assert duplicate_lookup_rows == 6
    assert spine_states == 59
    assert institutions_with_multiple_matches == 1566
    assert duplicate_match_rows == 1566
    assert max_matches_per_institution == 2

    naive_joined_rows = institution_rows
    naive_extra_rows = 0
    assert joined_rows != naive_joined_rows
    assert extra_rows != naive_extra_rows

    answer = {
        "cardinality_verdict": "Multiple-reference outcome",
        "institution_rows": institution_rows,
        "joined_rows": joined_rows,
        "extra_rows": extra_rows,
        "lookup_rows": lookup_rows,
        "reference_code_audit_count": duplicate_lookup_rows,
    }
    fingerprints = {
        "institution_spine_rows": {
            "correct": institution_rows,
            "naive": None,
            "tol": 0,
            "context": "institution rows",
        },
        "state_lookup_rows": {
            "correct": lookup_rows,
            "naive": lookup_states,
            "tol": 0,
            "context": "lookup rows",
        },
        "reference_code_audit_count": {
            "correct": duplicate_lookup_rows,
            "naive": 0,
            "tol": 0,
            "context": "duplicate state codes",
        },
        "joined_region_rows": {
            "correct": joined_rows,
            "naive": naive_joined_rows,
            "tol": 0,
            "context": "joined rows",
        },
        "excess_join_rows": {
            "correct": extra_rows,
            "naive": naive_extra_rows,
            "tol": 0,
            "context": "extra rows",
        },
        "institutions_with_multiple_matches": {
            "correct": institutions_with_multiple_matches,
            "naive": 0,
            "tol": 0,
            "context": "institutions with multiple matches",
        },
    }
    print(
        json.dumps(
            {
                "task_id": "ipeds.05",
                "answer": answer,
                "cross_check": "agree:DuckDB state join and independent Python key-frequency audit",
                "fingerprints": fingerprints,
            },
            separators=(",", ":"),
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
