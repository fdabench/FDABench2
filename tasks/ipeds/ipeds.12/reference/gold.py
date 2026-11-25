import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb


os.chdir(f"{_DATA_ROOT}/ipeds")
DB = duckdb.connect("output/duckdb/ipeds.duckdb", read_only=True)

states_plus_dc = (
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN "
    "MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA "
    "WV WI WY"
).split()
state_sql = ",".join("'" + s + "'" for s in states_plus_dc)

total_rows, jurisdiction_count, proposed_rows = DB.execute(
    f"""
    SELECT count(*), count(DISTINCT state),
           count(*) FILTER (WHERE state IN ({state_sql}))
    FROM fact_scorecard_institution
    """
).fetchone()
total_rows = int(total_rows)
jurisdiction_count = int(jurisdiction_count)
proposed_rows = int(proposed_rows)

omitted_rows, omitted_codes = DB.execute(
    f"""
    SELECT count(*) FILTER (WHERE state NOT IN ({state_sql})),
           list_sort(list(DISTINCT state) FILTER (WHERE state NOT IN ({state_sql})))
    FROM fact_scorecard_institution
    """
).fetchone()
omitted_rows = int(omitted_rows)
omitted_codes = sorted(str(x) for x in (omitted_codes or []))

assert total_rows == 6273
assert jurisdiction_count == 59
assert proposed_rows == 6119
assert omitted_rows == 154
assert omitted_codes == ["AS", "FM", "GU", "MH", "MP", "PR", "PW", "VI"]
assert total_rows - proposed_rows == omitted_rows
assert len(omitted_codes) == jurisdiction_count - len(states_plus_dc)

rows = DB.execute(
    "SELECT state FROM fact_scorecard_institution ORDER BY unitid"
).fetchall()
py_states = [str(r[0]) for r in rows]
py_omitted_codes = sorted(set(py_states) - set(states_plus_dc))
py_proposed_rows = sum(s in states_plus_dc for s in py_states)
assert len(rows) == total_rows
assert py_proposed_rows == proposed_rows
assert len(rows) - py_proposed_rows == omitted_rows
assert py_omitted_codes == omitted_codes

verdict = (
    "Coverage review needed" if omitted_codes else "Coverage complete"
)
assert verdict == "Coverage review needed"

fingerprints = {
    "complete_population_rows": {
        "correct": total_rows,
        "naive": proposed_rows,
        "tol": 0,
        "context": "institutions",
    },
    "jurisdiction_code_count": {
        "correct": jurisdiction_count,
        "naive": len(states_plus_dc),
        "tol": 0,
        "context": "jurisdictions",
    },
    "proposed_denominator_rows": {
        "correct": proposed_rows,
        "naive": total_rows,
        "tol": 0,
        "context": "institutions",
    },
    "omitted_institution_rows": {
        "correct": omitted_rows,
        "naive": 0,
        "tol": 0,
        "context": "institutions",
    },
    "omitted_jurisdiction_count": {
        "correct": len(omitted_codes),
        "naive": 0,
        "tol": 0,
        "context": "jurisdictions",
    },
}
for fp in fingerprints.values():
    if fp["naive"] is not None:
        assert abs(fp["correct"] - fp["naive"]) > fp["tol"]

answer = {
    "covered_institutions": total_rows,
    "proposed_denominator_rows": proposed_rows,
    "omitted_institution_rows": omitted_rows,
    "jurisdiction_code_count": jurisdiction_count,
    "omitted_jurisdictions": omitted_codes,
    "verdict": verdict,
}
print(json.dumps({
    "task_id": "ipeds.12",
    "answer": answer,
    "cross_check": "agree:duckdb_population_and_python_state_set",
    "fingerprints": fingerprints,
}, separators=(",", ":")))
