WITH stg_game AS (
    SELECT DISTINCT
        CAST(steam_appid AS VARCHAR) AS steam_appid,
        CASE WHEN lower(trim(is_free)) = 'true' THEN 'True' ELSE 'False' END AS is_free
    FROM dim_game
    WHERE steam_appid IS NOT NULL
),
stg_descriptor AS (
    SELECT DISTINCT
        CAST(steam_appid AS VARCHAR) AS steam_appid,
        trim(CAST(descriptor_id AS VARCHAR)) AS descriptor_id
    FROM bridge_game_content_descriptor
    WHERE steam_appid IS NOT NULL
),
-- Rule: only Steam content descriptors in the documented rating-content set
-- (IDs 1, 2, 5) are rating-relevant. ESRB Interactive Elements such as
-- In-App Purchases (bridge_game_category) are feature disclosures that do not
-- influence the rating and are therefore NOT sourced here.
rating_content_apps AS (
    SELECT DISTINCT steam_appid
    FROM stg_descriptor
    WHERE descriptor_id IN ('1', '2', '5')
),
rated_games AS (
    SELECT g.steam_appid, g.is_free
    FROM stg_game g
    JOIN rating_content_apps r ON r.steam_appid = g.steam_appid
),
by_price_model AS (
    SELECT is_free, COUNT(DISTINCT steam_appid)::DOUBLE AS value
    FROM rated_games
    GROUP BY is_free
),
overall AS (
    SELECT 'ALL' AS is_free, COUNT(DISTINCT steam_appid)::DOUBLE AS value
    FROM rated_games
)
SELECT is_free, value FROM by_price_model
UNION ALL
SELECT is_free, value FROM overall
