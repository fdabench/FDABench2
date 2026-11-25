"""Data-derived answers and counterfactuals for the six batch targets."""
from __future__ import annotations
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")

import json
from pathlib import Path

import duckdb


DATA = Path(f'{_DATA_ROOT}/terminal_search_ad_recommendation')
DB = DATA / 'output/duckdb/terminal_search_ad_recommendation.duckdb'


def _query(sql, parameters=()):
    with duckdb.connect(str(DB), read_only=True) as connection:
        connection.execute("SET TimeZone='UTC'")
        return connection.execute(sql, parameters).fetchone()


def _result(fields, correct, naive, contexts, tolerances=None):
    tolerances = tolerances or [0.5] * len(fields)
    answer = dict(zip(fields, correct))
    fingerprints = {
        field: {'correct': value, 'naive': wrong, 'tol': tolerance, 'context': context}
        for field, value, wrong, tolerance, context in
        zip(fields, correct, naive, tolerances, contexts)
    }
    assert all(abs(fp['correct'] - fp['naive']) > 3 * fp['tol']
               for fp in fingerprints.values())
    return {'answer': answer, 'fingerprints': fingerprints}


def _mind_daypart(category, start, stop):
    def aggregate(hour_expression):
        return _query(f"""
            WITH exposure AS (
                SELECT user_id, CAST(click AS INTEGER) AS clicked,
                       {hour_expression} AS clock_hour
                FROM content_interaction_mind_news_rec
                WHERE cat = ? AND click IS NOT NULL
            )
            SELECT COUNT(*) FILTER (WHERE clock_hour >= ? AND clock_hour < ?),
                   COUNT(*) FILTER (WHERE clock_hour >= ? AND clock_hour < ? AND clicked = 1),
                   COUNT(DISTINCT user_id) FILTER (WHERE clock_hour >= ? AND clock_hour < ?),
                   ROUND(COUNT(*) FILTER (WHERE clock_hour >= ? AND clock_hour < ?)::DOUBLE
                         / COUNT(*), 6)
            FROM exposure
        """, [category] + [start, stop] * 4)

    number = "CAST(regexp_extract(hour, '[0-9]+') AS INTEGER)"
    correct = aggregate(f"({number} % 12) + CASE WHEN right(hour, 2) = 'PM' THEN 12 ELSE 0 END")
    naive = aggregate(number)
    return _result(
        ['daypart_impressions', 'daypart_clicks', 'daypart_readers', 'daypart_exposure_share'],
        correct, naive,
        ['Impressions in the requested category and daypart', 'Clicks in that daypart',
         'Distinct readers exposed in that daypart', 'Fraction of category impressions in that daypart'],
        [0.5, 0.5, 0.5, 0.000001],
    )


def tsa_r1_05_t1():
    return _mind_daypart('health', 0, 12)


def tsa_r1_05_t2():
    return _mind_daypart('travel', 12, 24)


def _movie_clock(divisor):
    return f"to_timestamp(CAST(timestamp AS DOUBLE) / {divisor})"


def tsa_r1_09_t1():
    def aggregate(divisor):
        return _query(f"""
            SELECT COUNT(*), COUNT(DISTINCT tag), COUNT(DISTINCT movieId), COUNT(DISTINCT userId)
            FROM content_interaction_movielens_small
            WHERE tag IS NOT NULL AND {_movie_clock(divisor)} < TIMESTAMPTZ '2010-01-01 00:00:00+00'
        """)
    return _result(
        ['tag_assignments', 'distinct_tag_texts', 'tagged_films', 'tag_contributors'],
        aggregate(1), aggregate(1000),
        ['Tag assignments before 2010', 'Distinct verbatim tag texts before 2010',
         'Films tagged before 2010', 'Contributors tagging before 2010'],
    )


def tsa_r1_09_t2():
    def aggregate(divisor):
        return _query(f"""
            SELECT COUNT(*), COUNT(DISTINCT movieId), COUNT(DISTINCT userId),
                   COUNT(*) FILTER (WHERE CAST(rating AS DOUBLE) <= 1)
            FROM content_interaction_movielens_small
            WHERE CAST(rating AS DOUBLE) <= 2
              AND {_movie_clock(divisor)} >= TIMESTAMPTZ '2008-01-01 00:00:00+00'
              AND {_movie_clock(divisor)} < TIMESTAMPTZ '2009-01-01 00:00:00+00'
        """)
    return _result(
        ['low_score_reviews', 'reviewed_films', 'review_contributors', 'severe_reviews'],
        aggregate(1), aggregate(1000),
        ['Ratings of at most two stars in 2008', 'Films receiving those ratings',
         'Contributors of those ratings', 'Ratings of at most one star in 2008'],
    )


def tsa_r2_10_t1():
    def aggregate(divisor):
        return _query(f"""
            WITH comedy AS (
                SELECT movieId FROM content_interaction_movielens_small
                WHERE list_contains(string_split(genres, '|'), 'Comedy')
            ), observations AS (
                SELECT r.movieId, r.userId, r.rating, r.timestamp
                FROM content_interaction_movielens_small r
                JOIN comedy c ON r.movieId = c.movieId
                WHERE r.rating IS NOT NULL
            )
            SELECT COUNT(*), COUNT(DISTINCT movieId), COUNT(DISTINCT userId),
                   COUNT(*) FILTER (WHERE CAST(rating AS DOUBLE) >= 4)
            FROM observations
            WHERE {_movie_clock(divisor)} < TIMESTAMPTZ '2012-01-01 00:00:00+00'
        """)
    return _result(
        ['comedy_reviews', 'comedy_films', 'comedy_reviewers', 'comedy_endorsements'],
        aggregate(1), aggregate(1000),
        ['Comedy ratings before 2012', 'Comedy films rated before 2012',
         'Comedy reviewers before 2012', 'Comedy ratings of at least four stars before 2012'],
    )


def tsa_r2_10_t2():
    def aggregate(divisor):
        return _query(f"""
            WITH dated AS (
                SELECT movieId, userId, rating, {_movie_clock(divisor)} AS recorded_at
                FROM content_interaction_movielens_small WHERE rating IS NOT NULL
            )
            SELECT COUNT(*), COUNT(DISTINCT movieId), COUNT(DISTINCT userId),
                   COUNT(*) FILTER (WHERE CAST(rating AS DOUBLE) >= 4)
            FROM dated
            WHERE recorded_at >= TIMESTAMPTZ '2014-01-01 00:00:00+00'
              AND recorded_at < TIMESTAMPTZ '2015-01-01 00:00:00+00'
              AND isodow(recorded_at) = 7
        """)
    return _result(
        ['sunday_reviews', 'sunday_films', 'sunday_reviewers', 'sunday_endorsements'],
        aggregate(1), aggregate(1000),
        ['Ratings recorded on Sundays in 2014 UTC', 'Films rated on those Sundays',
         'Reviewers active on those Sundays', 'Sunday ratings of at least four stars in 2014'],
    )


def emit(task_id, result):
    print(json.dumps({'task_id': task_id, **result}, sort_keys=True, separators=(',', ':')))
