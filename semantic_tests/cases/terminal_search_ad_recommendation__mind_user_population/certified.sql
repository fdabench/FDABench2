-- Certified metric: MIND user population (distinct users), by news category and impression hour.
-- Rule: MIND-small is a sample of users; user-population metrics count DISTINCT user_id,
-- never impression rows. News-catalog rows (no user_id / no impression) are not behavior records.
WITH staged AS (
    SELECT
        TRIM(user_id)        AS user_id,
        TRIM(imp_id)         AS imp_id,
        TRIM(cat)            AS cat,
        TRIM(hour)           AS hour
    FROM content_interaction_mind_news_rec
),
behavior_rows AS (
    -- keep only impression/behavior log rows that carry a user
    SELECT *
    FROM staged
    WHERE user_id IS NOT NULL AND user_id <> ''
),
population AS (
    -- population = number of distinct sampled users (dedup on user_id), with 'ALL' rollups
    SELECT
        CASE WHEN GROUPING(cat)  = 1 THEN 'ALL' ELSE COALESCE(cat,  'UNKNOWN') END AS cat,
        CASE WHEN GROUPING(hour) = 1 THEN 'ALL' ELSE COALESCE(hour, 'UNKNOWN') END AS hour,
        COUNT(DISTINCT user_id)::DOUBLE AS value
    FROM behavior_rows
    GROUP BY GROUPING SETS ((cat, hour), (cat), (hour), ())
)
SELECT cat, hour, value
FROM population
ORDER BY cat, hour
