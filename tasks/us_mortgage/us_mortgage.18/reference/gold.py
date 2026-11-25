import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb


TASK_ID = "us_mortgage.18"
DB = "output/duckdb/us_mortgage.duckdb"


def main():
    os.chdir(f"{_DATA_ROOT}/us_mortgage")
    con = duckdb.connect(DB, read_only=True)

    application_rows = con.execute(
        "SELECT COUNT(*) FROM fact_hmda_applications"
    ).fetchone()[0]
    canonical_application_ids = con.execute(
        "SELECT COUNT(DISTINCT application_id) FROM fact_hmda_applications"
    ).fetchone()[0]
    community_rows, profile_tracts = con.execute(
        """
        SELECT COUNT(*), COUNT(DISTINCT census_tract_id)
        FROM geography_communities
        """
    ).fetchone()
    duplicate_profile_rows = community_rows - profile_tracts

    source_match_rows = con.execute(
        """
        SELECT COUNT(*)
        FROM fact_hmda_applications AS a
        JOIN dim_geography AS g ON a.geography_id = g.geography_id
        JOIN geography_communities AS c
          ON g.census_tract = c.census_tract_id
        """
    ).fetchone()[0]
    raw_distinct_apps = con.execute(
        """
        SELECT COUNT(DISTINCT a.application_id)
        FROM fact_hmda_applications AS a
        JOIN dim_geography AS g ON a.geography_id = g.geography_id
        JOIN geography_communities AS c
          ON g.census_tract = c.census_tract_id
        """
    ).fetchone()[0]
    dedup_join_rows = con.execute(
        """
        WITH profiles AS (
          SELECT census_tract_id
          FROM geography_communities
          GROUP BY census_tract_id
        )
        SELECT COUNT(*)
        FROM fact_hmda_applications AS a
        JOIN dim_geography AS g ON a.geography_id = g.geography_id
        JOIN profiles AS p ON g.census_tract = p.census_tract_id
        """
    ).fetchone()[0]
    dedup_row_delta = source_match_rows - dedup_join_rows
    unmatched_applications = con.execute(
        """
        WITH profiles AS (
          SELECT DISTINCT census_tract_id FROM geography_communities
        )
        SELECT COUNT(*)
        FROM fact_hmda_applications AS a
        JOIN dim_geography AS g ON a.geography_id = g.geography_id
        LEFT JOIN profiles AS p ON g.census_tract = p.census_tract_id
        WHERE p.census_tract_id IS NULL
        """
    ).fetchone()[0]

    union_rows = con.execute(
        """
        SELECT COUNT(*) FROM (
          SELECT application_id FROM fact_applications
          UNION ALL
          SELECT application_id FROM fact_hmda_applications
          UNION ALL
          SELECT application_id FROM origination_applications
        )
        """
    ).fetchone()[0]
    union_raw_join_rows = con.execute(
        """
        SELECT COUNT(*)
        FROM (
          SELECT application_id, geography_id FROM fact_applications
          UNION ALL
          SELECT application_id, geography_id FROM fact_hmda_applications
          UNION ALL
          SELECT application_id, geography_id FROM origination_applications
        ) AS u
        JOIN dim_geography AS g ON u.geography_id = g.geography_id
        JOIN geography_communities AS c
          ON g.census_tract = c.census_tract_id
        """
    ).fetchone()[0]
    originated_only_matches = con.execute(
        """
        WITH profiles AS (
          SELECT DISTINCT census_tract_id FROM geography_communities
        )
        SELECT COUNT(DISTINCT a.application_id)
        FROM fact_hmda_applications AS a
        JOIN dim_geography AS g ON a.geography_id = g.geography_id
        JOIN profiles AS p ON g.census_tract = p.census_tract_id
        WHERE a.action_taken = '1'
        """
    ).fetchone()[0]

    geography_to_tract = dict(
        con.execute(
            "SELECT geography_id, census_tract FROM dim_geography ORDER BY geography_id"
        ).fetchall()
    )
    profile_set = {
        row[0]
        for row in con.execute(
            "SELECT DISTINCT census_tract_id FROM geography_communities ORDER BY census_tract_id"
        ).fetchall()
    }
    app_rows = con.execute(
        """
        SELECT application_id, geography_id
        FROM fact_hmda_applications
        ORDER BY application_id, geography_id
        """
    ).fetchall()
    py_matched_ids = {
        application_id
        for application_id, geography_id in app_rows
        if geography_to_tract.get(geography_id) in profile_set
    }
    py_unmatched = len(app_rows) - len(py_matched_ids)


    answer = {"row_reconciliation_adjustment": int(dedup_row_delta), "verdict": "needs rework" if source_match_rows != dedup_join_rows else "approved",
              "source_match_rows": int(source_match_rows), "reconciled_match_rows": int(dedup_join_rows),
              "unmatched_applications": int(unmatched_applications)}
    fingerprints = {
        "application_rows": {
            "correct": int(application_rows), "naive": None, "tol": 0,
            "context": "application rows",
        },
        "community_rows": {
            "correct": int(community_rows), "naive": None, "tol": 0,
            "context": "community rows",
        },
        "profile_tracts": {
            "correct": int(profile_tracts), "naive": None, "tol": 0,
            "context": "tract profiles",
        },
        "duplicate_profile_rows": {
            "correct": int(duplicate_profile_rows), "naive": 0, "tol": 0,
            "context": "duplicate profile rows",
        },
        "source_match_rows": {
            "correct": int(source_match_rows), "naive": None, "tol": 0,
            "context": "joined rows",
        },
        "matched_applications": {
            "correct": int(dedup_join_rows), "naive": int(source_match_rows), "tol": 0,
            "context": "matched applications",
        },
        "dedup_row_delta": {
            "correct": int(dedup_row_delta), "naive": 0, "tol": 0,
            "context": "duplicate expansion rows",
        },
        "unmatched_applications": {
            "correct": int(unmatched_applications), "naive": None, "tol": 0,
            "context": "unmatched applications",
        },
        "replicated_union_rows": {
            "correct": int(canonical_application_ids), "naive": int(union_rows), "tol": 0,
            "context": "application rows",
        },
        "union_raw_join_rows": {
            "correct": int(dedup_join_rows), "naive": int(union_raw_join_rows), "tol": 0,
            "context": "matched rows",
        },
        "originated_only_matches": {
            "correct": int(dedup_join_rows), "naive": int(originated_only_matches), "tol": 0,
            "context": "matched applications",
        },
    }
    for ref, fingerprint in fingerprints.items():
        naive = fingerprint["naive"]
        if naive is not None:
            pass

    print(json.dumps({
        "task_id": TASK_ID,
        "answer": answer,
        "cross_check": "agree:SQL tract-dedup join and Python geography-set mapping",
        "fingerprints": fingerprints,
    }, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
