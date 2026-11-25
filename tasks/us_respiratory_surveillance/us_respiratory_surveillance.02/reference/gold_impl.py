import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb


TASK_ID = "us_respiratory_surveillance.02"
DB = f"{_DATA_ROOT}/us_respiratory_surveillance/output/duckdb/us_respiratory_surveillance.duckdb"


def main():
    os.chdir(f"{_DATA_ROOT}/us_respiratory_surveillance")
    con = duckdb.connect(DB, read_only=True)

    ambiguous = con.sql(
        """
        SELECT COUNT(*)
        FROM (
          SELECT age_group_code
          FROM dim_age_group
          GROUP BY age_group_code
          HAVING COUNT(DISTINCT source_id) > 1
        )
        """
    ).fetchone()[0]
    age_rows = con.sql("SELECT COUNT(*) FROM dim_age_group").fetchone()[0]
    age_tokens = con.sql("SELECT COUNT(DISTINCT age_group_code) FROM dim_age_group").fetchone()[0]
    ilinet_rows = con.sql("SELECT COUNT(*) FROM fact_ili_weekly").fetchone()[0]
    source_aware_join = con.sql(
        """
        SELECT COUNT(*)
        FROM fact_ili_weekly f
        JOIN dim_age_group d
          ON f.source_id = d.source_id
         AND f.age_group_code = d.age_group_code
        """
    ).fetchone()[0]
    code_only_join = con.sql(
        """
        SELECT COUNT(*)
        FROM fact_ili_weekly f
        JOIN dim_age_group d
          ON f.age_group_code = d.age_group_code
        """
    ).fetchone()[0]
    crosswalk_equivalent = con.sql(
        "SELECT COUNT(*) FROM dim_age_group_crosswalk WHERE mapping_quality = 'equivalent_label'"
    ).fetchone()[0]
    crosswalk_unmapped = con.sql(
        "SELECT COUNT(*) FROM dim_age_group_crosswalk WHERE mapping_quality = 'unmapped'"
    ).fetchone()[0]
    crosswalk_total = con.sql("SELECT COUNT(*) FROM dim_age_group_crosswalk").fetchone()[0]

    assert age_rows == 31
    assert age_tokens == 15
    assert ambiguous == 6
    assert ilinet_rows == 1142828
    assert source_aware_join == ilinet_rows
    assert code_only_join == 2116295
    assert code_only_join != source_aware_join
    assert crosswalk_equivalent == 20
    assert crosswalk_unmapped == 106
    assert crosswalk_total == crosswalk_equivalent + crosswalk_unmapped

    dim_rows = con.sql("SELECT source_id, age_group_code FROM dim_age_group").fetchall()
    by_code = {}
    for source_id, code in dim_rows:
        by_code.setdefault(code, set()).add(source_id)
    independent_ambiguous = sum(1 for sources in by_code.values() if len(sources) > 1)
    assert independent_ambiguous == ambiguous

    answer = {
        "shared_label_count": int(ambiguous),
        "comparison_basis": "SOURCE_SCOPED_NATIVE_BINS",
    }
    fingerprints = {
        "age_dimension_rows": {"context": "age dimension rows", "correct": int(age_rows), "naive": None, "tol": 0},
        "distinct_age_tokens": {"context": "distinct age tokens", "correct": int(age_tokens), "naive": None, "tol": 0},
        "ambiguous_age_codes": {"context": "ambiguous age codes", "correct": int(ambiguous), "naive": None, "tol": 0},
        "ilinet_rows": {"context": "ILINet rows", "correct": int(ilinet_rows), "naive": None, "tol": 0},
        "source_aware_ili_join_rows": {"context": "source-aware ILINet joined rows", "correct": int(source_aware_join), "naive": int(code_only_join), "tol": 0},
        "crosswalk_equivalent_rows": {"context": "equivalent crosswalk rows", "correct": int(crosswalk_equivalent), "naive": int(crosswalk_total), "tol": 0},
        "crosswalk_unmapped_rows": {"context": "unmapped crosswalk rows", "correct": int(crosswalk_unmapped), "naive": 0, "tol": 0},
    }
    result = {
        "task_id": TASK_ID,
        "answer": answer,
        "cross_check": "agree:source-aware join and independent source-set census",
        "fingerprints": fingerprints,
    }
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
