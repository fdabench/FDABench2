import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb


os.chdir(f"{_DATA_ROOT}/terminal_search_ad_recommendation")
con = duckdb.connect(
    "output/duckdb/terminal_search_ad_recommendation.duckdb", read_only=True
)

counts = con.execute(
    """
    SELECT
      COUNT(*) FILTER (WHERE title IS NOT NULL OR genres IS NOT NULL) AS metadata_rows,
      COUNT(*) FILTER (WHERE imdbId IS NOT NULL OR tmdbId IS NOT NULL) AS link_rows,
      COUNT(*) FILTER (WHERE rating IS NOT NULL) AS rating_rows,
      COUNT(*) FILTER (WHERE tag IS NOT NULL) AS tag_rows,
      COUNT(*) AS total_rows
    FROM content_interaction_movielens_small
    """
).fetchone()
metadata_rows, link_rows, rating_rows, tag_rows, total_rows = [int(x) for x in counts]
assert metadata_rows == 9742
assert link_rows == 9742
assert rating_rows == 100836
assert tag_rows == 3683
assert total_rows == 124003
assert metadata_rows + link_rows + rating_rows + tag_rows == total_rows

overlap_rows, unclassified_rows = con.execute(
    """
    WITH flags AS (
      SELECT
        ((title IS NOT NULL OR genres IS NOT NULL)::INT
         + (imdbId IS NOT NULL OR tmdbId IS NOT NULL)::INT
         + (rating IS NOT NULL)::INT
         + (tag IS NOT NULL)::INT) AS class_count
      FROM content_interaction_movielens_small
    )
    SELECT COUNT(*) FILTER (WHERE class_count > 1),
           COUNT(*) FILTER (WHERE class_count = 0)
    FROM flags
    """
).fetchone()
overlap_rows, unclassified_rows = int(overlap_rows), int(unclassified_rows)
assert overlap_rows == 0
assert unclassified_rows == 0

distinct_movie_rows = int(
    con.execute(
        "SELECT COUNT(DISTINCT movieId) FROM content_interaction_movielens_small"
    ).fetchone()[0]
)
naive_all_as_ratings = total_rows
assert naive_all_as_ratings != rating_rows
assert distinct_movie_rows != total_rows

csv_counts = con.execute(
    """
    SELECT
      (SELECT COUNT(*) FROM read_csv_auto('output/datasets/content_interaction/tables/movielens_small/movies.csv')),
      (SELECT COUNT(*) FROM read_csv_auto('output/datasets/content_interaction/tables/movielens_small/links.csv')),
      (SELECT COUNT(*) FROM read_csv_auto('output/datasets/content_interaction/tables/movielens_small/ratings.csv')),
      (SELECT COUNT(*) FROM read_csv_auto('output/datasets/content_interaction/tables/movielens_small/tags.csv'))
    """
).fetchone()
assert tuple(int(x) for x in csv_counts) == (
    metadata_rows,
    link_rows,
    rating_rows,
    tag_rows,
)

answer = {
    "metadata_rows": metadata_rows,
    "link_rows": link_rows,
    "rating_rows": rating_rows,
    "tag_rows": tag_rows,
    "total_rows": total_rows,
}
fingerprints = {
    "metadata_rows": {
        "correct": metadata_rows,
        "naive": None,
        "tol": 0,
        "context": "metadata rows",
    },
    "link_rows": {
        "correct": link_rows,
        "naive": None,
        "tol": 0,
        "context": "external-link rows",
    },
    "rating_rows": {
        "correct": rating_rows,
        "naive": naive_all_as_ratings,
        "tol": 0,
        "context": "rating rows",
    },
    "tag_rows": {
        "correct": tag_rows,
        "naive": None,
        "tol": 0,
        "context": "tag rows",
    },
    "total_rows": {
        "correct": total_rows,
        "naive": distinct_movie_rows,
        "tol": 0,
        "context": "union rows",
    },
    "overlap_rows": {
        "correct": overlap_rows,
        "naive": None,
        "tol": 0,
        "context": "overlap rows",
    },
    "unclassified_rows": {
        "correct": unclassified_rows,
        "naive": None,
        "tol": 0,
        "context": "unclassified rows",
    },
}

print(
    json.dumps(
        {
            "task_id": "terminal_search_ad_recommendation.02",
            "answer": answer,
            "cross_check": "agree:union relation and four raw MovieLens CSV files",
            "fingerprints": fingerprints,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
)
