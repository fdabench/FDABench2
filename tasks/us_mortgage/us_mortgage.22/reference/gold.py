import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb


def main():
    os.chdir(f"{_DATA_ROOT}/us_mortgage")
    con = duckdb.connect("output/duckdb/us_mortgage.duckdb", read_only=True)

    scoped = con.execute(
        """
        SELECT
          COUNT(*)::BIGINT AS raw_rows,
          COUNT(*) FILTER (WHERE complaint_id IS NULL)::BIGINT AS null_ids,
          COUNT(DISTINCT complaint_id)::BIGINT AS entities,
          (COUNT(*) FILTER (WHERE complaint_id IS NOT NULL)
             - COUNT(DISTINCT complaint_id))::BIGINT AS duplicate_extras
        FROM events_complaints
        WHERE try_cast(date_received AS DATE)
              BETWEEN DATE '2015-01-01' AND DATE '2026-12-31'
        """
    ).fetchone()
    raw_rows, null_ids, entities, duplicate_extras = map(int, scoped)

    assert null_ids == 0



    full = con.execute(
        """
        SELECT
          COUNT(*)::BIGINT,
          COUNT(*) FILTER (WHERE complaint_id IS NULL)::BIGINT,
          COUNT(DISTINCT complaint_id)::BIGINT,
          (COUNT(*) FILTER (WHERE complaint_id IS NOT NULL)
             - COUNT(DISTINCT complaint_id))::BIGINT
        FROM events_complaints
        """
    ).fetchone()
    full_rows, full_null_ids, full_entities, full_duplicate_extras = map(int, full)






    assert full_entities == entities

    processed = con.execute(
        """
        SELECT COUNT(*)::BIGINT AS rows,
               COUNT(DISTINCT complaint_id)::BIGINT AS ids,
               COUNT(*) FILTER (WHERE complaint_id IS NULL)::BIGINT AS null_ids
        FROM read_csv_auto(
          'output/datasets/events/complaints/cfpb_complaints_mortgage.csv'
        )
        """
    ).fetchone()
    processed_rows, processed_ids, processed_null_ids = map(int, processed)

    assert processed_rows == entities

    naive_entities = full_rows

    assert naive_entities != entities

    fingerprints = {
        "raw_event_rows": {
            "correct": full_rows,
            "naive": None,
            "tol": 0,
            "context": "raw complaint rows",
        },
        "null_complaint_id_rows": {
            "correct": full_null_ids,
            "naive": None,
            "tol": 0,
            "context": "null complaint IDs",
        },
        "duplicate_nonnull_extras": {
            "correct": full_duplicate_extras,
            "naive": None,
            "tol": 0,
            "context": "duplicate complaint rows",
        },
        "distinct_identified_entities": {
            "correct": entities,
            "naive": naive_entities,
            "tol": 0,
            "context": "complaint entities",
        },
        "processed_entity_rows": {
            "correct": processed_rows,
            "naive": full_rows,
            "tol": 0,
            "context": "processed complaint rows",
        },
    }
    answer = {"complaint_entities": entities}
    answer.update({'dated_intake_rows': raw_rows, 'repeated_case_rows': duplicate_extras, 'unassigned_date_rows': full_rows - raw_rows})
    out = {
        "task_id": "us_mortgage.22",
        "answer": answer,
        "cross_check": "agree:processed CFPB complaint CSV",
        "fingerprints": fingerprints,
    }
    print(json.dumps(out, separators=(",", ":"), sort_keys=True))


if __name__ == "__main__":
    main()
