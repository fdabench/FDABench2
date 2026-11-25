WITH staged_reviews AS (
    -- staging: one row per Steam recommendation, flags normalised from text
    SELECT
        TRIM(recommendationid)                       AS recommendation_id,
        TRIM(steam_appid)                            AS steam_appid,
        TRY_CAST(TRIM(voted_up) AS BOOLEAN)          AS voted_up_flag,
        TRY_CAST(votes_up AS INTEGER)                AS helpful_votes
    FROM fact_steam_review
),
classified_reviews AS (
    -- rule: a review is a positive recommendation iff voted_up is true.
    -- votes_up (helpful votes from other users) is NOT the recommendation label.
    SELECT
        steam_appid,
        recommendation_id,
        CASE WHEN voted_up_flag THEN 1 ELSE 0 END    AS is_positive
    FROM staged_reviews
)
SELECT
    steam_appid,
    CAST(SUM(is_positive) AS DOUBLE)                 AS value
FROM classified_reviews
GROUP BY steam_appid
