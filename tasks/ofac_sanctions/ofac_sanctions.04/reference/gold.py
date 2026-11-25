#!/usr/bin/env python3
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb


os.chdir(f"{_DATA_ROOT}/ofac_sanctions")
con = duckdb.connect(
    "output/duckdb/ofac_sanctions.duckdb", read_only=True
)
table = "fact_sdn_id_document"

document_rows = int(con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
finite_numeric_values = int(
    con.execute(
        f"SELECT COUNT(*) FILTER (WHERE isfinite(doc_value)) FROM {table}"
    ).fetchone()[0]
)
null_values = int(
    con.execute(f"SELECT COUNT(*) FILTER (WHERE doc_value IS NULL) FROM {table}").fetchone()[0]
)
infinite_values = int(
    con.execute(
        f"SELECT COUNT(*) FILTER (WHERE isinf(doc_value)) FROM {table}"
    ).fetchone()[0]
)
distinct_document_entities = int(
    con.execute(f"SELECT COUNT(DISTINCT entity_uid) FROM {table}").fetchone()[0]
)
unusable_rows = document_rows - finite_numeric_values
exact_match_ready = finite_numeric_values == document_rows
precision_risk_values = int(
    con.execute(
        f"SELECT COUNT(*) FILTER (WHERE isfinite(doc_value) AND abs(doc_value) > 9007199254740991) FROM {table}"
    ).fetchone()[0]
)
non_integral_numeric_identifiers = int(
    con.execute(
        f"SELECT COUNT(*) FILTER (WHERE isfinite(doc_value) AND doc_value != trunc(doc_value)) FROM {table}"
    ).fetchone()[0]
)

assert document_rows == 62541
assert finite_numeric_values == 16019
assert null_values == 46349
assert infinite_values == 173
assert distinct_document_entities == 18073
assert unusable_rows == null_values + infinite_values == 46522
assert exact_match_ready is False
assert precision_risk_values == 154
assert non_integral_numeric_identifiers == 13

partition = con.execute(
    f"""
    SELECT
      COUNT(*) AS total_rows,
      COUNT(*) FILTER (WHERE doc_value IS NULL) AS null_rows,
      COUNT(*) FILTER (WHERE isinf(doc_value)) AS infinite_rows,
      COUNT(*) FILTER (WHERE isfinite(doc_value)) AS finite_rows
    FROM {table}
    """
).fetchone()
partition_total, partition_null, partition_inf, partition_finite = map(int, partition)
assert (partition_total, partition_null, partition_inf, partition_finite) == (
    document_rows,
    null_values,
    infinite_values,
    finite_numeric_values,
)
assert partition_null + partition_inf + partition_finite == partition_total

schema_rows = con.execute(f"DESCRIBE {table}").fetchall()
doc_value_type = next(row[1] for row in schema_rows if row[0] == "doc_value")
assert doc_value_type.upper() == "DOUBLE"

naive_document_rows = distinct_document_entities
naive_finite_numeric_values = int(
    con.execute(f"SELECT COUNT(doc_value) FROM {table}").fetchone()[0]
)
naive_exact_match_ready = True
assert naive_document_rows != document_rows
assert naive_finite_numeric_values != finite_numeric_values
assert naive_exact_match_ready != exact_match_ready

findings = [
    {
        "finding_id": "id_document_null_values",
        "severity": "high",
        "defect_kind": "null_doc_value",
        "location": "fact_sdn_id_document.doc_value",
        "magnitude_value": null_values,
        "magnitude": null_values,
        "check": "count_null_doc_value",
        "treatment": "preserve_raw_identifier_text_and_flag_missing",
    },
    {
        "finding_id": "id_document_infinite_values",
        "severity": "high",
        "defect_kind": "infinite_doc_value",
        "location": "fact_sdn_id_document.doc_value",
        "magnitude_value": infinite_values,
        "magnitude": infinite_values,
        "check": "count_infinite_doc_value",
        "treatment": "exclude_nonfinite_values_from_exact_matching",
    },
    {
        "finding_id": "id_document_precision_risk",
        "severity": "high",
        "defect_kind": "floating_point_precision_risk",
        "location": "fact_sdn_id_document.doc_value",
        "magnitude_value": precision_risk_values,
        "magnitude": precision_risk_values,
        "check": "count_finite_values_above_2^53",
        "treatment": "use_lossless_raw_source_for_identifier_matching",
    },
    {
        "finding_id": "id_document_non_integral_values",
        "severity": "high",
        "defect_kind": "non_integral_numeric_identifiers",
        "location": "fact_sdn_id_document.doc_value",
        "magnitude_value": non_integral_numeric_identifiers,
        "magnitude": non_integral_numeric_identifiers,
        "check": "count_finite_non_integral_values",
        "treatment": "use_lossless_raw_source_for_identifier_matching",
    },
]

answer = {
    "records_total": document_rows,
    "values_usable": finite_numeric_values,
    "values_missing": null_values,
    "values_unusable": infinite_values,
    "exact_matching_suitable": exact_match_ready,
    "findings": findings,
}

fingerprints = {
    "records_total": {
        "correct": document_rows,
        "naive": naive_document_rows,
        "tol": 0,
        "context": "document rows",
    },
    "values_usable": {
        "correct": finite_numeric_values,
        "naive": naive_finite_numeric_values,
        "tol": 0,
        "context": "finite numeric values",
    },
    "values_missing": {
        "correct": null_values,
        "naive": None,
        "tol": 0,
        "context": "null values",
    },
    "values_unusable": {
        "correct": infinite_values,
        "naive": None,
        "tol": 0,
        "context": "infinite values",
    },
    "unusable_rows": {
        "correct": unusable_rows,
        "naive": 0,
        "tol": 0,
        "context": "unusable identifier rows",
    },
    "precision_risk_values": {
        "correct": precision_risk_values,
        "naive": 0,
        "tol": 0,
        "context": "finite values above 2^53",
    },
    "non_integral_numeric_identifiers": {
        "correct": non_integral_numeric_identifiers,
        "naive": 0,
        "tol": 0,
        "context": "finite non-integral numeric identifiers",
    },
    "partition_sum": {
        "correct": partition_total,
        "naive": None,
        "tol": 0,
        "context": "document rows",
    },
    "exact_match_readiness": {
        "correct": 0,
        "naive": 1,
        "tol": 0,
        "context": "exact matching",
    },
}

print(
    json.dumps(
        {
            "task_id": "ofac_sanctions.04",
            "answer": answer,
            "cross_check": "agree:conditional sentinel partition and DOUBLE schema inspection",
            "fingerprints": fingerprints,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
)
