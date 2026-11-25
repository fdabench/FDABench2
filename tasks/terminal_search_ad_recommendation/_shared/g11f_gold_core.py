"""Runtime reference computations for the three TSA R2 supplement events."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
from pathlib import Path

import duckdb


ROOT = Path(__file__).resolve().parents[3]
DATA = Path(_DATA_ROOT) / 'terminal_search_ad_recommendation'
DB = DATA / 'output/duckdb/terminal_search_ad_recommendation.duckdb'
ESCI = 'search_query_amazon_query_product'
APPS = 'app_catalog_itunes_search_api'
MOVIES = 'content_interaction_movielens_small'


def _query(sql, parameters=()):
    with duckdb.connect(str(DB), read_only=True) as connection:
        connection.execute('SET threads=1')
        return connection.execute(sql, parameters).fetchone()


def _result(fields, correct, naive, tolerances, contexts):
    def clean(value):
        return round(value, 9) if isinstance(value, float) else value

    answer = dict(zip(fields, map(clean, correct)))
    wrong = dict(zip(fields, map(clean, naive)))
    fingerprints = {
        field: {'correct': answer[field], 'naive': wrong[field],
                'tol': tol, 'context': context}
        for field, tol, context in zip(fields, tolerances, contexts)
    }
    assert any(
        abs(fp['correct'] - fp['naive']) >= 3 * fp['tol']
        and fp['correct'] != fp['naive']
        if isinstance(fp['correct'], (int, float)) else fp['correct'] != fp['naive']
        for fp in fingerprints.values()
    )
    return {'answer': answer, 'naive': wrong, 'fingerprints': fingerprints}


def tsa_r2s_01_src():
    def aggregate(identity):
        return _query(f"""
            WITH phrases AS (
                SELECT query, COUNT(DISTINCT {identity}) AS identities,
                       COUNT(*) AS judgments
                FROM {ESCI} WHERE split = 'train'
                GROUP BY query HAVING COUNT(DISTINCT product_locale) > 1
            )
            SELECT COUNT(*), SUM(identities), SUM(identities - 1), SUM(judgments)
            FROM phrases
        """)
    return _result(
        ['reusable_phrases', 'localized_queries', 'translations_saved', 'training_judgments'],
        aggregate('query_id'), aggregate('query'), [0.1] * 4,
        ['Training phrases shared across storefronts', 'Query identities behind shared phrases',
         'Translations saved by sharing across identities', 'Judgments for shared training phrases'],
    )


def tsa_r2s_01_t1():
    def aggregate(identity):
        return _query(f"""
            WITH queries AS (
                SELECT {identity}, COUNT(*) AS depth FROM {ESCI}
                WHERE split = 'test' GROUP BY 1
            )
            SELECT COUNT(*), CAST(SUM(CEIL(depth / 30.0)) AS BIGINT),
                   COUNT(*) FILTER (WHERE depth > 30), MAX(depth) FROM queries
        """)
    return _result(
        ['review_cases', 'review_packets', 'overflow_cases', 'largest_case'],
        aggregate('query_id'), aggregate('query'), [0.1] * 4,
        ['Test queries to review', 'Packets holding at most thirty judgments from one query',
         'Queries requiring more than one packet', 'Largest query judgment count'],
    )


def tsa_r2s_01_t2():
    def aggregate(identity):
        return _query(f"""
            WITH queries AS (
                SELECT {identity}, COUNT(*) AS n,
                       COUNT(*) FILTER (WHERE esci_label = 'E') AS exact,
                       COUNT(*) FILTER (WHERE esci_label = 'I') AS irrelevant
                FROM {ESCI} WHERE split = 'test' GROUP BY 1
            )
            SELECT AVG(exact::DOUBLE / n), COUNT(*) FILTER (WHERE exact = n),
                   COUNT(*) FILTER (WHERE exact > 0 AND exact < n),
                   AVG(irrelevant::DOUBLE / n) FROM queries
        """)
    return _result(
        ['mean_exact_share', 'entirely_exact_queries', 'partly_exact_queries', 'mean_irrelevant_share'],
        aggregate('query_id'), aggregate('query'), [0.00000001, 0.1, 0.1, 0.00000001],
        ['Equal-query mean Exact fraction in test', 'Test queries whose judgments are all Exact',
         'Test queries with both Exact and other judgments', 'Equal-query mean Irrelevant fraction in test'],
    )


def tsa_r2s_02_src():
    def lowest(require_feedback):
        predicate = 'AND CAST(userRatingCount AS BIGINT) > 0' if require_feedback else ''
        return _query(f"""
            SELECT trackName, CAST(averageUserRating AS DOUBLE),
                   CAST(userRatingCount AS BIGINT), YEAR(CAST(releaseDate AS TIMESTAMP))
            FROM {APPS} WHERE primaryGenreName = 'Utilities' {predicate}
            ORDER BY CAST(averageUserRating AS DOUBLE), CAST(trackId AS BIGINT) LIMIT 1
        """)
    return _result(
        ['triage_app', 'observed_score', 'supporting_reviews', 'debut_year'],
        lowest(True), lowest(False), [0, 0.000001, 0.1, 0.1],
        ['Lowest customer-scored Utilities app', 'Its observed customer score',
         'Reviews supporting that score', 'First release year of the selected app'],
    )


def tsa_r2s_02_t1():
    def summarize(require_feedback):
        predicate = 'AND CAST(userRatingCount AS BIGINT) > 0' if require_feedback else ''
        return _query(f"""
            SELECT AVG(CAST(averageUserRating AS DOUBLE)),
                   STDDEV_POP(CAST(averageUserRating AS DOUBLE)), COUNT(*),
                   COUNT(*) FILTER (WHERE CAST(averageUserRating AS DOUBLE) < 4)
            FROM {APPS} WHERE primaryGenreName = 'Productivity' {predicate}
        """)
    return _result(
        ['portfolio_mean', 'portfolio_spread', 'scored_apps', 'below_four_apps'],
        summarize(True), summarize(False), [0.000001, 0.000001, 0.1, 0.1],
        ['Equal-app mean score for Productivity', 'Population standard deviation of those scores',
         'Apps contributing customer scores', 'Scored Productivity apps below four stars'],
    )


def tsa_r2s_02_t2():
    def budget(require_feedback):
        predicate = 'AND CAST(userRatingCount AS BIGINT) > 0' if require_feedback else ''
        return _query(f"""
            SELECT COUNT(*) FILTER (WHERE CAST(averageUserRating AS DOUBLE) < 4.5),
                   75 * COUNT(*) FILTER (WHERE CAST(averageUserRating AS DOUBLE) < 4.5),
                   COUNT(*) FILTER (WHERE CAST(averageUserRating AS DOUBLE) < 4.5)::DOUBLE / COUNT(*),
                   SUM(GREATEST(4.5 - CAST(averageUserRating AS DOUBLE), 0))
            FROM {APPS} WHERE releaseDate >= '2025' AND releaseDate < '2026' {predicate}
        """)
    return _result(
        ['outreach_apps', 'outreach_dollars', 'outreach_share', 'combined_shortfall'],
        budget(True), budget(False), [0.1, 0.01, 0.000001, 0.000001],
        ['Customer-scored launches below the outreach threshold', 'Outreach cost at the requested rate',
         'Share of scored launches needing outreach', 'Sum of score shortfalls below the threshold'],
    )


def tsa_r2s_03_src():
    def audit(require_identifier):
        ready = 'l.tmdbId IS NOT NULL' if require_identifier else 'l.imdbId IS NOT NULL'
        return _query(f"""
            SELECT COUNT(*) FILTER (WHERE NOT ({ready})),
                   COUNT(*) FILTER (WHERE NOT ({ready}) AND m.title LIKE '%(1994)'),
                   COALESCE(LIST(m.title ORDER BY m.title) FILTER (WHERE NOT ({ready})), []),
                   COUNT(*) FILTER (WHERE {ready})::DOUBLE / COUNT(*)
            FROM {MOVIES} m JOIN {MOVIES} l USING (movieId)
            WHERE m.genres = 'Documentary' AND l.imdbId IS NOT NULL
        """)
    return _result(
        ['unmatched_documentaries', 'unmatched_1994', 'manual_research_titles', 'documentary_readiness'],
        audit(True), audit(False), [0.1, 0.1, 0, 0.000001],
        ['Documentary-only titles needing manual TMDB matching', 'Unmatched titles released in 1994',
         'Alphabetized titles needing matching', 'Documentary-only share ready for TMDB lookup'],
    )


def tsa_r2s_03_t1():
    def price(require_identifier):
        predicate = 'AND l.tmdbId IS NOT NULL' if require_identifier else ''
        return _query(f"""
            SELECT COUNT(*), COUNT(*) * CAST(0.03 AS DOUBLE),
                   COUNT(*)::DOUBLE / (SELECT COUNT(*) FROM {MOVIES} WHERE title IS NOT NULL),
                   COUNT(*) FILTER (WHERE m.genres = 'Sci-Fi')
            FROM {MOVIES} m JOIN {MOVIES} l USING (movieId)
            WHERE LIST_CONTAINS(STRING_SPLIT(m.genres, '|'), 'Sci-Fi')
              AND l.imdbId IS NOT NULL {predicate}
        """)
    return _result(
        ['lookup_titles', 'lookup_dollars', 'catalog_lookup_share', 'sole_genre_lookups'],
        price(True), price(False), [0.1, 0.001, 0.000001, 0.1],
        ['Sci-Fi titles addressable through delivered TMDB links', 'Cost at three cents per lookup',
         'Addressable Sci-Fi titles as a fraction of the whole movie catalog',
         'Addressable titles classified solely as Sci-Fi'],
    )


def tsa_r2s_03_t2():
    def profile(require_identifier):
        predicate = 'AND l.tmdbId IS NOT NULL' if require_identifier else ''
        return _query(f"""
            SELECT COUNT(*), SUM(CAST(r.rating AS DOUBLE)), AVG(CAST(r.rating AS DOUBLE)),
                   COUNT(*) FILTER (WHERE CAST(r.rating AS DOUBLE) < 1)
            FROM {MOVIES} r JOIN {MOVIES} l USING (movieId)
            WHERE r.userId = '448' AND r.rating IS NOT NULL AND l.imdbId IS NOT NULL {predicate}
        """)
    return _result(
        ['enrichable_reviews', 'enrichable_star_total', 'enrichable_mean', 'enrichable_low_scores'],
        profile(True), profile(False), [0.1, 0.01, 0.000001, 0.1],
        ['User review rows whose films support a TMDB lookup', 'Sum of stars in enrichable reviews',
         'Mean stars in enrichable reviews', 'Enrichable reviews below one star'],
    )
