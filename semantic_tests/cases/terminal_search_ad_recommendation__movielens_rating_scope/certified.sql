WITH staged AS (
    -- staging: the delivered relation unions movies, links, ratings and tags files
    SELECT
        userId,
        movieId,
        TRY_CAST(rating AS DOUBLE)      AS rating_stars,
        TRY_CAST("timestamp" AS BIGINT) AS epoch_s
    FROM content_interaction_movielens_small
),
ratings_file AS (
    -- rule: only ratings-file records are ratings; tag / link / metadata rows
    -- carry NULL rating and are excluded (never coerced to 0 stars)
    SELECT
        userId,
        movieId,
        rating_stars,
        CAST(year(make_timestamp(epoch_s * 1000000)) AS VARCHAR) AS rating_year
    FROM staged
    WHERE rating_stars IS NOT NULL
      AND epoch_s IS NOT NULL
),
by_year AS (
    SELECT rating_year, AVG(rating_stars) AS value
    FROM ratings_file
    GROUP BY rating_year
),
all_years AS (
    SELECT 'ALL' AS rating_year, AVG(rating_stars) AS value
    FROM ratings_file
)
SELECT rating_year, value FROM by_year
UNION ALL
SELECT rating_year, value FROM all_years
ORDER BY rating_year
