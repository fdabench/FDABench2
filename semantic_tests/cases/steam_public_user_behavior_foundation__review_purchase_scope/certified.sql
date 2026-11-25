-- Certified metric: Steam-purchaser review count (Reviews API purchase_type = steam)
-- Rule: only reviews whose steam_purchase flag is true are counted; non-Steam
-- purchasers (keys, gifts, free copies without a Steam purchase) are a separate population.
WITH staged_reviews AS (
    SELECT
        trim(recommendationid)                    AS recommendationid,
        trim(steam_appid)                         AS steam_appid,
        trim(review_created_month)                AS review_created_month,
        lower(trim(steam_purchase)) = 'true'      AS is_steam_purchase,
        extracted_at
    FROM fact_steam_review
    WHERE recommendationid IS NOT NULL
),
dedup_reviews AS (
    -- one row per review id (keep the latest capture)
    SELECT *
    FROM staged_reviews
    QUALIFY row_number() OVER (PARTITION BY recommendationid ORDER BY extracted_at DESC) = 1
),
steam_purchase_scope AS (
    -- documented scope: reviews by users who paid for the product on Steam
    SELECT *
    FROM dedup_reviews
    WHERE is_steam_purchase
)
SELECT
    steam_appid,
    review_created_month,
    COUNT(*)::DOUBLE AS value
FROM steam_purchase_scope
GROUP BY steam_appid, review_created_month
