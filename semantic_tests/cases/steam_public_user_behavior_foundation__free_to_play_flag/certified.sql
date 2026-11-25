WITH staged_catalog AS (
    SELECT
        trim(steam_appid)                                   AS steam_appid,
        lower(trim(is_free))                                AS is_free_flag,
        regexp_extract(release_date, '(\d{4})', 1)          AS release_year
    FROM dim_game
    WHERE steam_appid IS NOT NULL
),
dedup_catalog AS (
    SELECT steam_appid,
           max(is_free_flag) AS is_free_flag,
           min(release_year) AS release_year
    FROM staged_catalog
    GROUP BY steam_appid
),
classified AS (
    -- Rule: Free To Play comes from the catalog is_free flag, never from a missing price.
    SELECT steam_appid,
           coalesce(nullif(release_year, ''), 'UNKNOWN') AS release_year,
           CASE WHEN is_free_flag IN ('true', '1') THEN 1 ELSE 0 END AS is_free_to_play
    FROM dedup_catalog
),
by_year AS (
    SELECT release_year, sum(is_free_to_play)::DOUBLE AS value
    FROM classified GROUP BY release_year
),
overall AS (
    SELECT 'ALL' AS release_year, sum(is_free_to_play)::DOUBLE AS value FROM classified
)
SELECT release_year, value FROM by_year
UNION ALL
SELECT release_year, value FROM overall
