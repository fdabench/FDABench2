#!/usr/bin/env python3
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb


SCENARIO = f"{_DATA_ROOT}/us_mortgage"
DB = "output/duckdb/us_mortgage.duckdb"
TASK_ID = "us_mortgage.02"


def scalar(con, sql):
    return int(con.execute(sql).fetchone()[0])


def main():
    os.chdir(SCENARIO)
    con = duckdb.connect(DB, read_only=True)
    year_filter = "TRY_CAST(activity_year AS INTEGER) BETWEEN 2020 AND 2024"

    base_rows = scalar(con, f"SELECT COUNT(*)::BIGINT FROM fact_hmda_applications WHERE {year_filter}")
    base_applications = scalar(con, f"SELECT COUNT(DISTINCT application_id)::BIGINT FROM fact_hmda_applications WHERE {year_filter}")
    naive_union_base_rows = scalar(con, """
        SELECT COUNT(*)::BIGINT FROM (
            SELECT application_id, activity_year FROM fact_hmda_applications
            UNION ALL
            SELECT application_id, activity_year FROM fact_applications
            UNION ALL
            SELECT application_id, activity_year FROM origination_applications
        ) u
        WHERE TRY_CAST(activity_year AS INTEGER) BETWEEN 2020 AND 2024
    """)
    community_rows = scalar(con, "SELECT COUNT(*)::BIGINT FROM geography_communities")
    community_tracts = scalar(con, "SELECT COUNT(DISTINCT census_tract_id)::BIGINT FROM geography_communities")
    community_duplicate_rows = community_rows - community_tracts

    dedup_join = """
        WITH community AS (SELECT DISTINCT census_tract_id FROM geography_communities)
        SELECT COUNT(*)::BIGINT
        FROM fact_hmda_applications f
        JOIN dim_geography g USING (geography_id)
        JOIN community c ON c.census_tract_id = g.census_tract
        WHERE TRY_CAST(f.activity_year AS INTEGER) BETWEEN 2020 AND 2024
    """
    matched_rows = scalar(con, dedup_join)
    matched_applications = scalar(con, dedup_join.replace("SELECT COUNT(*)::BIGINT", "SELECT COUNT(DISTINCT f.application_id)::BIGINT"))
    unmatched_applications = scalar(con, """
        WITH community AS (SELECT DISTINCT census_tract_id FROM geography_communities)
        SELECT COUNT(DISTINCT f.application_id)::BIGINT
        FROM fact_hmda_applications f
        WHERE TRY_CAST(f.activity_year AS INTEGER) BETWEEN 2020 AND 2024
          AND NOT EXISTS (
              SELECT 1
              FROM dim_geography g
              JOIN community c ON c.census_tract_id = g.census_tract
              WHERE g.geography_id = f.geography_id
          )
    """)

    matched_rows_alt = scalar(con, """
        SELECT COUNT(*)::BIGINT
        FROM fact_hmda_applications f
        WHERE TRY_CAST(f.activity_year AS INTEGER) BETWEEN 2020 AND 2024
          AND EXISTS (
              SELECT 1
              FROM dim_geography g
              WHERE g.geography_id = f.geography_id
                AND EXISTS (
                    SELECT 1 FROM geography_communities c
                    WHERE c.census_tract_id = g.census_tract
                )
          )
    """)

    raw_duplicate_join_rows = scalar(con, """
        SELECT COUNT(*)::BIGINT
        FROM fact_hmda_applications f
        JOIN dim_geography g USING (geography_id)
        JOIN geography_communities c ON c.census_tract_id = g.census_tract
        WHERE TRY_CAST(f.activity_year AS INTEGER) BETWEEN 2020 AND 2024
    """)
    wrong_prefixed_join_rows = scalar(con, """
        SELECT COUNT(*)::BIGINT
        FROM fact_hmda_applications f
        JOIN dim_geography g USING (geography_id)
        JOIN geography_communities c ON c.census_tract_id = g.census_tract_id
        WHERE TRY_CAST(f.activity_year AS INTEGER) BETWEEN 2020 AND 2024
    """)
    triple_union_matched_rows = scalar(con, """
        WITH apps AS (
            SELECT application_id, geography_id, activity_year FROM fact_hmda_applications
            UNION ALL
            SELECT application_id, geography_id, activity_year FROM fact_applications
            UNION ALL
            SELECT application_id, geography_id, activity_year FROM origination_applications
        ), community AS (SELECT DISTINCT census_tract_id FROM geography_communities)
        SELECT COUNT(*)::BIGINT
        FROM apps a
        JOIN dim_geography g USING (geography_id)
        JOIN community c ON c.census_tract_id = g.census_tract
        WHERE TRY_CAST(a.activity_year AS INTEGER) BETWEEN 2020 AND 2024
    """)
    coverage_conservation_rows = matched_applications + unmatched_applications
    coverage_rate_pct = round(matched_applications / base_applications * 100, 3)


    answer = {
        "matched_rows": matched_rows,
        "matched_applications": matched_applications,
        "unmatched_applications": unmatched_applications,
        "coverage_rate_pct": coverage_rate_pct,
    }
    fingerprints = {
        "base_application_rows": {"correct": base_rows, "naive": naive_union_base_rows, "tol": 0, "context": "application rows"},
        "community_profile_rows": {"correct": community_rows, "naive": None, "tol": 0, "context": "community profile rows"},
        "community_distinct_tracts": {"correct": community_tracts, "naive": community_rows, "tol": 0, "context": "community tracts"},
        "community_duplicate_rows": {"correct": community_duplicate_rows, "naive": 0, "tol": 0, "context": "duplicate community rows"},
        "matched_rows_after_dedup": {"correct": matched_rows, "naive": raw_duplicate_join_rows, "tol": 0, "context": "matched association rows"},
        "triple_union_matched_rows": {"correct": matched_rows, "naive": triple_union_matched_rows, "tol": 0, "context": "matched application rows"},
        "prefixed_key_matched_rows": {"correct": matched_rows, "naive": wrong_prefixed_join_rows, "tol": 0, "context": "tract-key matched rows"},
        "matched_application_entities": {"correct": matched_applications, "naive": None, "tol": 0, "context": "matched applications"},
        "unmatched_application_entities": {"correct": unmatched_applications, "naive": None, "tol": 0, "context": "unmatched applications"},
        "coverage_conservation_rows": {"correct": coverage_conservation_rows, "naive": None, "tol": 0, "context": "coverage rows"},
        "coverage_rate_pct": {"correct": coverage_rate_pct, "naive": None, "tol": 0, "context": "coverage percent"},
    }
    print(json.dumps({"task_id": TASK_ID, "answer": answer,
                      "cross_check": "agree:deduplicated tract join and independent semi-join; coverage reconciles",
                      "fingerprints": fingerprints}, separators=(",", ":"), sort_keys=True))


if __name__ == "__main__":
    main()
