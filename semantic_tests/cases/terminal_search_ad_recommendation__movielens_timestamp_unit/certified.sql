WITH staged AS (
    -- staging: the MovieLens table mixes movie, link, tag and rating rows; keep rating events
    SELECT
        userId,
        movieId,
        CAST(rating AS DOUBLE)    AS rating,
        CAST(timestamp AS BIGINT) AS epoch_seconds
    FROM content_interaction_movielens_small
    WHERE rating IS NOT NULL
      AND timestamp IS NOT NULL
),
rated_at AS (
    -- rule: MovieLens timestamps are Unix SECONDS since 1970-01-01 00:00 UTC (not milliseconds)
    SELECT
        userId,
        movieId,
        rating,
        to_timestamp(epoch_seconds) AT TIME ZONE 'UTC' AS rated_at_utc
    FROM staged
),
by_year AS (
    SELECT
        CAST(EXTRACT(year FROM rated_at_utc) AS VARCHAR) AS rating_year,
        COUNT(*) AS n_ratings
    FROM rated_at
    GROUP BY 1
)
SELECT rating_year, CAST(n_ratings AS DOUBLE) AS value
FROM by_year
ORDER BY rating_year
