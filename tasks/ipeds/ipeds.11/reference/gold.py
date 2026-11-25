#!/usr/bin/env python3
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb


SCENARIO = f"{_DATA_ROOT}/ipeds"

GROUP_OTHER = "Other U.S. jurisdictions (AS, FM, GU, MH, MP, PR, PW, VI)"
EXPECTED_SCOPE = ["50 states", "District of Columbia", GROUP_OTHER]


def main() -> None:
    os.chdir(SCENARIO)
    con = duckdb.connect("output/duckdb/ipeds.duckdb", read_only=True)

    grouped = con.execute(
        """
        WITH u AS (
            SELECT DISTINCT state_code, state_name, CAST(fips_code AS INTEGER) AS fips
            FROM xw_state_codes
        )
        SELECT
            CASE
                WHEN fips = 11 THEN 'District of Columbia'
                WHEN fips BETWEEN 1 AND 56 THEN '50 states'
                ELSE 'Other U.S. jurisdictions (AS, FM, GU, MH, MP, PR, PW, VI)'
            END AS group_name,
            COUNT(*) AS jurisdiction_count
        FROM u
        GROUP BY 1
        ORDER BY 1
        """
    ).fetchall()
    group_counts = {name: int(n) for name, n in grouped}
    scope = sorted(group_counts)
    unique_codes = int(con.execute("SELECT COUNT(DISTINCT state_code) FROM xw_state_codes").fetchone()[0])
    states = group_counts["50 states"]
    dc = group_counts["District of Columbia"]
    other = group_counts[GROUP_OTHER]

    rows = con.execute(
        "SELECT state_code, state_name, CAST(fips_code AS INTEGER) FROM xw_state_codes"
    ).fetchall()
    by_code = {code: (name, fips) for code, name, fips in rows}
    py_groups = {"50 states": set(), "District of Columbia": set(), GROUP_OTHER: set()}
    for code, (_name, fips) in by_code.items():
        if fips == 11:
            py_groups["District of Columbia"].add(code)
        elif 1 <= fips <= 56:
            py_groups["50 states"].add(code)
        else:
            py_groups[GROUP_OTHER].add(code)
    assert len(by_code) == unique_codes
    assert {k: len(v) for k, v in py_groups.items()} == group_counts
    assert sorted(py_groups) == EXPECTED_SCOPE

    assert unique_codes == 59
    assert states == 50
    assert dc == 1
    assert other == 8
    assert scope == EXPECTED_SCOPE
    naive_scope = [name for name in scope if name != GROUP_OTHER]
    naive_codes = unique_codes - other
    assert naive_codes == 51
    assert naive_codes != unique_codes
    assert naive_scope != scope

    dim_rows, dim_codes = con.execute(
        "SELECT COUNT(*), COUNT(DISTINCT state_code) FROM dim_state"
    ).fetchone()
    dim_duplicate_rows = int(dim_rows) - int(dim_codes)
    assert dim_duplicate_rows == 6

    fingerprints = {
        "covered_jurisdiction_codes": {
            "correct": unique_codes,
            "naive": naive_codes,
            "tol": 0,
            "context": "jurisdictions",
        },
        "scope_group_count": {
            "correct": len(scope),
            "naive": len(naive_scope),
            "tol": 0,
            "context": "groups",
        },
        "state_jurisdiction_count": {
            "correct": states,
            "naive": None,
            "tol": 0,
            "context": "jurisdictions",
        },
        "other_jurisdiction_count": {
            "correct": other,
            "naive": 0,
            "tol": 0,
            "context": "jurisdictions",
        },
        "dim_state_duplicate_rows": {
            "correct": dim_duplicate_rows,
            "naive": None,
            "tol": 0,
            "context": "duplicate rows",
        },
    }
    for ref, fp in fingerprints.items():
        if fp["naive"] is not None:
            assert abs(fp["correct"] - fp["naive"]) > fp["tol"], ref

    answer = {"jurisdiction_scope": scope, "scope_complete": scope == EXPECTED_SCOPE,
              "covered_jurisdiction_codes": unique_codes,
              "other_jurisdiction_count": other,
              "scope_group_count": len(scope),
              "dim_state_duplicate_rows": dim_duplicate_rows}
    print(json.dumps({
        "task_id": "ipeds.11",
        "answer": answer,
        "cross_check": "agree:distinct state-code crosswalk and independent Python FIPS classification",
        "fingerprints": fingerprints,
    }, sort_keys=True, separators=(",", ":")))
    con.close()


if __name__ == "__main__":
    main()
