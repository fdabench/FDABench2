-- Certified metric: number of Steam reviews written while the game was in Early Access,
-- per game and review month. Early Access status comes from the API flag
-- written_during_early_access ("if the user posted this review while the game was in Early Access"),
-- never from comparing review dates to the catalog release date.
WITH stg_review AS (
    SELECT
        recommendationid,
        steam_appid,
        review_created_month,
        TRY_CAST(written_during_early_access AS BOOLEAN) AS is_early_access_review
    FROM fact_steam_review
    WHERE recommendationid IS NOT NULL
),
dedup_review AS (
    SELECT *
    FROM stg_review
    QUALIFY ROW_NUMBER() OVER (PARTITION BY recommendationid ORDER BY steam_appid, review_created_month) = 1
),
catalog_review AS (
    -- keep reviews of catalogued games
    SELECT r.*
    FROM dedup_review r
    JOIN dim_game g ON g.steam_appid = r.steam_appid
),
rule_flag AS (
    SELECT
        steam_appid,
        review_created_month,
        CASE WHEN is_early_access_review THEN 1 ELSE 0 END AS early_access_review
    FROM catalog_review
)
SELECT
    steam_appid,
    review_created_month,
    CAST(SUM(early_access_review) AS DOUBLE) AS value
FROM rule_flag
GROUP BY steam_appid, review_created_month
ORDER BY steam_appid, review_created_month
