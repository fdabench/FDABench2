WITH staged_reviews AS (
    -- staging: normalise the text-typed boolean flags
    SELECT
        trim(recommendationid)                        AS recommendationid,
        trim(steam_appid)                             AS steam_appid,
        trim(review_created_month)                    AS review_created_month,
        TRY_CAST(lower(trim(received_for_free)) AS BOOLEAN) AS received_for_free,
        TRY_CAST(lower(trim(steam_purchase)) AS BOOLEAN)    AS steam_purchase
    FROM fact_steam_review
    WHERE recommendationid IS NOT NULL
),
dedup_reviews AS (
    -- one row per Steam review
    SELECT * FROM staged_reviews
    QUALIFY row_number() OVER (PARTITION BY recommendationid ORDER BY steam_appid) = 1
),
free_acquisition_reviews AS (
    -- RULE: a free-acquisition review is one where the reviewer checked Steam's
    -- "received for free" box. steam_purchase = false (non-Steam purchase, e.g. key
    -- reseller / retail) is NOT a free copy and is deliberately not used here.
    SELECT * FROM dedup_reviews
    WHERE received_for_free IS TRUE
)
SELECT
    d.steam_appid,
    d.review_created_month,
    CAST(count(f.recommendationid) AS DOUBLE) AS value
FROM dedup_reviews d
LEFT JOIN free_acquisition_reviews f ON f.recommendationid = d.recommendationid
GROUP BY d.steam_appid, d.review_created_month
ORDER BY d.steam_appid, d.review_created_month
