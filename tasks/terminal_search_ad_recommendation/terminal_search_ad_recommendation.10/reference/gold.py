#!/usr/bin/env python3
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb

TASK_ID = "terminal_search_ad_recommendation.10"
SCENARIO = f"{_DATA_ROOT}/terminal_search_ad_recommendation"


def main():
    os.chdir(SCENARIO)
    con = duckdb.connect(
        "output/duckdb/terminal_search_ad_recommendation.duckdb", read_only=True
    )

    audience_category_count, audience_parent_rows, audience_parent_refs = con.execute(
        """
        SELECT
          COUNT(*) FILTER (
            WHERE NOT EXISTS (
              SELECT 1
              FROM audience_taxonomy_iab_audience_taxonomy p
              WHERE p.parent_id IS NOT NULL
                AND p.parent_id = n.unique_id
            )
          ),
          COUNT(*) FILTER (WHERE parent_id IS NOT NULL),
          COUNT(DISTINCT parent_id) FILTER (WHERE parent_id IS NOT NULL)
        FROM audience_taxonomy_iab_audience_taxonomy n
        """
    ).fetchone()
    content_category_count, content_parent_rows, content_parent_refs = con.execute(
        """
        SELECT
          COUNT(*) FILTER (
            WHERE NOT EXISTS (
              SELECT 1
              FROM audience_taxonomy_iab_content_taxonomy p
              WHERE p.parent IS NOT NULL
                AND p.parent = n.unique_id
            )
          ),
          COUNT(*) FILTER (WHERE parent IS NOT NULL),
          COUNT(DISTINCT parent) FILTER (WHERE parent IS NOT NULL)
        FROM audience_taxonomy_iab_content_taxonomy n
        """
    ).fetchone()
    audience_category_count = int(audience_category_count)
    content_category_count = int(content_category_count)
    audience_parent_rows = int(audience_parent_rows)
    content_parent_rows = int(content_parent_rows)
    audience_parent_refs = int(audience_parent_refs)
    content_parent_refs = int(content_parent_refs)

    audience_nodes = int(
        con.execute("SELECT COUNT(*) FROM audience_taxonomy_iab_audience_taxonomy").fetchone()[0]
    )
    content_nodes = int(
        con.execute("SELECT COUNT(*) FROM audience_taxonomy_iab_content_taxonomy").fetchone()[0]
    )
    audience_internal_nodes = audience_parent_refs
    content_internal_nodes = content_parent_refs

    assert audience_nodes == 1558
    assert content_nodes == 703
    assert audience_category_count == 1345
    assert content_category_count == 616
    assert audience_internal_nodes == 213
    assert content_internal_nodes == 87
    assert audience_parent_rows == 1555
    assert content_parent_rows == 667
    assert audience_category_count + audience_internal_nodes == audience_nodes
    assert content_category_count + content_internal_nodes == content_nodes

    audience_rows = con.execute(
        "SELECT unique_id, parent_id FROM audience_taxonomy_iab_audience_taxonomy"
    ).fetchall()
    content_rows = con.execute(
        "SELECT unique_id, parent FROM audience_taxonomy_iab_content_taxonomy"
    ).fetchall()
    audience_ids = {row[0] for row in audience_rows}
    audience_parents = {row[1] for row in audience_rows if row[1] is not None}
    content_ids = {row[0] for row in content_rows}
    content_parents = {row[1] for row in content_rows if row[1] is not None}
    assert len(audience_ids - audience_parents) == audience_category_count
    assert len(content_ids - content_parents) == content_category_count
    assert len(audience_ids & audience_parents) == audience_internal_nodes
    assert len(content_ids & content_parents) == content_internal_nodes

    naive_audience_category_count = audience_nodes
    naive_content_category_count = content_nodes
    assert naive_audience_category_count != audience_category_count
    assert naive_content_category_count != content_category_count

    answer = {
        "audience_category_count": audience_category_count,
        "content_category_count": content_category_count,
        "audit_verdict": "Category review complete",
        "audience_parent_count": audience_internal_nodes,
        "content_parent_count": content_internal_nodes,
    }
    fingerprints = {
        "audience_total_nodes": {
            "correct": audience_nodes,
            "naive": None,
            "tol": 0,
            "context": "audience",
        },
        "audience_leaf_nodes": {
            "correct": audience_category_count,
            "naive": naive_audience_category_count,
            "tol": 0,
            "context": "audience",
        },
        "content_leaf_nodes": {
            "correct": content_category_count,
            "naive": naive_content_category_count,
            "tol": 0,
            "context": "content",
        },
        "content_total_nodes": {
            "correct": content_nodes,
            "naive": None,
            "tol": 0,
            "context": "content",
        },
    }
    print(
        json.dumps(
            {
                "task_id": TASK_ID,
                "answer": answer,
                "cross_check": "agree:SQL-anti-join-and-independent-set-difference",
                "fingerprints": fingerprints,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
    )


if __name__ == "__main__":
    main()
