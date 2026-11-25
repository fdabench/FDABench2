-- Certified metric: average reviewer playtime AT REVIEW TIME (minutes), per game the author was first seen reviewing.
-- Rule (Steam reviews API doc): author.playtime_at_review = "playtime when the review was written";
-- author.playtime_forever is lifetime playtime as of extraction and must NOT be used for reviewer experience.
WITH stg_author AS (
    SELECT
        author_steamid,
        source_appid_first_seen                          AS steam_appid,
        TRY_CAST(playtime_at_review AS DOUBLE)           AS playtime_at_review_min
    FROM dim_review_author_public
    WHERE author_steamid IS NOT NULL
),
rule_author_experience AS (
    -- one row per reviewer-author; playtime measured at the moment the review was authored
    SELECT steam_appid, author_steamid, playtime_at_review_min
    FROM stg_author
    WHERE playtime_at_review_min IS NOT NULL
),
per_game AS (
    SELECT steam_appid, AVG(playtime_at_review_min) AS value
    FROM rule_author_experience
    GROUP BY steam_appid
),
all_games AS (
    SELECT 'ALL' AS steam_appid, AVG(playtime_at_review_min) AS value
    FROM rule_author_experience
)
SELECT steam_appid, value FROM per_game
UNION ALL
SELECT steam_appid, value FROM all_games
