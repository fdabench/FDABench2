#!/usr/bin/env python3
"""Gold computation for the 2022 AWLEVEL reference artifact."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import csv
import json
import os
__TASKDIR__ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")

import duckdb


SCENARIO = f"{_DATA_ROOT}/ipeds"
DB = "output/duckdb/ipeds.duckdb"
CA = "output/datasets/raw/C_A/year=2022/part-0.parquet"
ARTIFACT = os.path.join(__TASKDIR__, "./reference/gold_artifact.csv")


def main() -> None:
    os.chdir(SCENARIO)
    con = duckdb.connect(DB, read_only=True)

    xw_rows = con.execute(
        """
        SELECT award_level_id, award_name, degree_name, mapping_status
        FROM xw_award_degree
        ORDER BY TRY_CAST(award_level_id AS INTEGER)
        """
    ).fetchall()
    mapping_rows = len(xw_rows)
    assert mapping_rows == 17
    expected_rows = [
        {
            "source_code": str(code).zfill(2),
            "normalized_code": str(code),
            "award_name": award,
            "mapped_degree": degree or None,
            "unmapped": status == "unmapped",
        }
        for code, award, degree, status in xw_rows
    ]
    assert sum(r["unmapped"] for r in expected_rows) == 11
    assert sum(not r["unmapped"] for r in expected_rows) == 6

    normalized_sql = """
        WITH c AS (
            SELECT AWLEVEL,
                   regexp_replace(AWLEVEL, '^0+', '') AS normalized_code
            FROM read_parquet(?)
        ), joined AS (
            SELECT c.normalized_code, x.mapping_status
            FROM c
            LEFT JOIN xw_award_degree x
              ON x.award_level_id = c.normalized_code
        )
        SELECT COUNT(*) AS completion_rows,
               COUNT(*) FILTER (WHERE mapping_status = 'mapped') AS mapped_rows,
               COUNT(*) FILTER (WHERE mapping_status = 'unmapped') AS unmapped_rows,
               COUNT(*) FILTER (WHERE mapping_status IS NULL) AS missing_crosswalk_rows
        FROM joined
    """
    completion_rows, mapped_rows, unmapped_rows, missing_rows = con.execute(
        normalized_sql, [CA]
    ).fetchone()
    completion_rows = int(completion_rows)
    mapped_rows = int(mapped_rows)
    unmapped_rows = int(unmapped_rows)
    missing_rows = int(missing_rows)
    assert completion_rows == 300877
    assert mapped_rows == 214136
    assert unmapped_rows == 86741
    assert missing_rows == 0
    conservation_delta = mapped_rows + unmapped_rows - completion_rows
    assert conservation_delta == 0
    mapped_share = round(mapped_rows / completion_rows, 4)
    assert mapped_share == 0.7117

    exact_mapped_rows = int(con.execute(
        """
        SELECT COUNT(*)
        FROM read_parquet(?) c
        JOIN xw_award_degree x ON x.award_level_id = c.AWLEVEL
        WHERE x.mapping_status = 'mapped'
        """, [CA]
    ).fetchone()[0])
    exact_share = round(exact_mapped_rows / completion_rows, 4)
    assert exact_mapped_rows == 16698
    assert exact_share == 0.0555
    assert mapped_rows != exact_mapped_rows
    assert mapped_share != exact_share

    mapping = {str(code): status for code, _award, _degree, status in xw_rows}
    raw_codes = con.execute("SELECT AWLEVEL FROM read_parquet(?)", [CA]).fetchall()
    py_mapped = sum(mapping.get(str(code).lstrip("0") or "0") == "mapped" for (code,) in raw_codes)
    py_unmapped = sum(mapping.get(str(code).lstrip("0") or "0") == "unmapped" for (code,) in raw_codes)
    assert py_mapped == mapped_rows
    assert py_unmapped == unmapped_rows

    with open(ARTIFACT, newline="") as fh:
        artifact_rows = list(csv.DictReader(fh))
    assert len(artifact_rows) == mapping_rows
    for got, want in zip(artifact_rows, expected_rows):
        assert got["source_code"] == want["source_code"]
        assert got["normalized_code"] == want["normalized_code"]
        assert got["award_name"] == want["award_name"]
        assert (got["mapped_degree"] or None) == want["mapped_degree"]
        assert got["unmapped"].lower() == str(want["unmapped"]).lower()
    category_coverage = any(r["unmapped"] for r in expected_rows)
    assert category_coverage is True

    fingerprints = {
        "crosswalk_category_rows": {
            "correct": mapping_rows, "naive": 6, "tol": 0, "context": "rows"
        },
        "completion_rows_2022": {
            "correct": completion_rows, "naive": None, "tol": 0, "context": "completion rows"
        },
        "normalized_mapped_rows": {
            "correct": mapped_rows, "naive": exact_mapped_rows, "tol": 0, "context": "mapped rows"
        },
        "normalized_mapped_share": {
            "correct": mapped_share, "naive": exact_share, "tol": 0.00005, "context": "fraction"
        },
        "retained_unmapped_rows": {
            "correct": unmapped_rows, "naive": 0, "tol": 0, "context": "unmapped rows"
        },
        "mapping_row_conservation_delta": {
            "correct": conservation_delta, "naive": None, "tol": 0, "context": "rows"
        },
        "reference_duplicate_rows": {
            "correct": 0, "naive": None, "tol": 0, "context": "duplicate rows"
        },
    }
    for ref, fp in fingerprints.items():
        if fp["naive"] is not None:
            assert abs(fp["correct"] - fp["naive"]) > fp["tol"], ref

    answer = {
        "mapping_rows": mapping_rows,
        "mapped_share": mapped_share,
        "category_coverage": category_coverage,
    }
    print(json.dumps({
        "task_id": "ipeds.04",
        "answer": answer,
        "cross_check": "agree:normalized SQL join, independent Python code scan, and artifact row verification",
        "fingerprints": fingerprints,
    }, sort_keys=True, separators=(",", ":")))
    con.close()


if __name__ == "__main__":
    main()
