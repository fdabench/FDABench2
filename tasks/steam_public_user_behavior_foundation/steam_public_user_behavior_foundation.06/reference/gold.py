#!/usr/bin/env python3
"""Executable, data-backed answer for steam_public_user_behavior_foundation.06."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb


TASK_ID = "steam_public_user_behavior_foundation.06"
SCENARIO_ROOT = f"{_DATA_ROOT}/steam_public_user_behavior_foundation"
DB_PATH = "output/duckdb/steam_public_user_behavior_foundation.duckdb"
LOW_SENTINEL = 4294967000
HIGH_SENTINEL = 4294967295


def main() -> None:
    os.chdir(SCENARIO_ROOT)
    con = duckdb.connect(DB_PATH, read_only=True)

    row = con.execute(
        f"""
        SELECT
          COUNT(*)::BIGINT AS total_rows,
          COUNT(*) FILTER (
            WHERE TRY_CAST(funny AS BIGINT) BETWEEN {LOW_SENTINEL} AND {HIGH_SENTINEL}
          )::BIGINT AS artifact_rows,
          COUNT(*) FILTER (
            WHERE TRY_CAST(funny AS BIGINT) < {LOW_SENTINEL}
          )::BIGINT AS legitimate_rows,
          COALESCE(SUM(TRY_CAST(funny AS BIGINT)) FILTER (
            WHERE TRY_CAST(funny AS BIGINT) < {LOW_SENTINEL}
          ), 0)::BIGINT AS clean_total,
          COALESCE(SUM(TRY_CAST(funny AS BIGINT)), 0)::BIGINT AS naive_total,
          COALESCE(MAX(TRY_CAST(funny AS BIGINT)) FILTER (
            WHERE TRY_CAST(funny AS BIGINT) < {LOW_SENTINEL}
          ), 0)::BIGINT AS largest_legitimate
        FROM fact_zenodo_historical_steam_review
        """
    ).fetchone()
    total_rows, artifact_rows, legitimate_rows, clean_total, naive_total, largest_legitimate = map(int, row)
    excluded_rows = artifact_rows

    raw = con.execute(
        """
        SELECT funny
        FROM fact_zenodo_historical_steam_review
        ORDER BY zenodo_review_id
        """
    ).fetchall()
    values = [int(v[0]) for v in raw if v[0] is not None and str(v[0]).strip() != ""]
    py_artifacts = [v for v in values if LOW_SENTINEL <= v <= HIGH_SENTINEL]
    py_legitimate = [v for v in values if v < LOW_SENTINEL]
    py_clean_total = sum(py_legitimate)
    py_naive_total = sum(values)
    py_largest_legitimate = max(py_legitimate)

    assert total_rows == 434891
    assert total_rows == len(raw) == len(values)
    assert artifact_rows == 54
    assert legitimate_rows == total_rows - artifact_rows == len(py_legitimate)
    assert excluded_rows == artifact_rows == len(py_artifacts)
    assert clean_total == 162989
    assert naive_total == 231928396906
    assert largest_legitimate == 7472
    assert py_clean_total == clean_total
    assert py_naive_total == naive_total
    assert py_largest_legitimate == largest_legitimate
    assert clean_total != naive_total

    findings = [
        {
            "defect_kind": "unsigned_32_bit_wraparound_sentinel",
            "location": "fact_zenodo_historical_steam_review.funny",
            "magnitude": artifact_rows,
            "evidence": "54 funny values in the inclusive 4294967000-4294967295 artifact band",
            "naive_total": naive_total,
            "clean_total": clean_total,
            "excess_votes": naive_total - clean_total,
            "expected_treatment": "treat_artifact_band_as_missing_before_sum",
        }
    ]
    with open(os.path.join(os.path.dirname(__file__), "gold_findings.json"), encoding="utf-8") as fh:
        assert json.load(fh) == findings

    excess_votes = naive_total - clean_total
    assert excess_votes == 231928233917
    partition_rows = artifact_rows + legitimate_rows
    assert partition_rows == total_rows

    fingerprints = {
        "historical_review_rows": {
            "correct": total_rows, "naive": None, "tol": 0, "context": "historical review rows"
        },
        "artifact_funny_rows": {
            "correct": artifact_rows, "naive": 0, "tol": 0, "context": "funny artifact rows"
        },
        "legitimate_funny_rows": {
            "correct": legitimate_rows, "naive": total_rows, "tol": 0, "context": "legitimate funny rows"
        },
        "clean_funny_total": {
            "correct": clean_total, "naive": naive_total, "tol": 0, "context": "clean funny votes"
        },
        "unclean_funny_total": {
            "correct": naive_total, "naive": clean_total, "tol": 0, "context": "unclean funny votes"
        },
        "artifact_excess_votes": {
            "correct": excess_votes, "naive": 0, "tol": 0, "context": "funny vote excess"
        },
        "largest_legitimate_funny": {
            "correct": largest_legitimate, "naive": None, "tol": 0, "context": "legitimate funny votes"
        },
        "funny_partition_rows": {
            "correct": partition_rows, "naive": None, "tol": 0, "context": "funny row partition"
        },
    }
    for ref, fp in fingerprints.items():
        if fp["naive"] is not None:
            assert abs(fp["correct"] - fp["naive"]) > fp["tol"], ref

    answer = {
        "clean_funny_total": clean_total,
        "excluded_rows": excluded_rows,
        "findings": findings,
    }
    print(json.dumps({
        "task_id": TASK_ID,
        "answer": answer,
        "cross_check": "agree:SQL sentinel partition and ordered Python text-value recomputation",
        "fingerprints": fingerprints,
    }, sort_keys=True, separators=(",", ":")))
    con.close()


if __name__ == "__main__":
    main()
