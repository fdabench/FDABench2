WITH staged AS (
    SELECT
        unitid,
        TRIM(state)                              AS state,
        TRIM(control)                            AS control,
        TRY_CAST(completion_c150_4 AS DOUBLE)    AS completion_rate
    FROM fact_scorecard_institution
),
private_scope AS (
    -- Rule: private control = private nonprofit ('2') AND private for-profit ('3')
    SELECT *
    FROM staged
    WHERE control IN ('2', '3')
),
reported AS (
    -- Unavailable ('NA') / nonnumeric outcomes are excluded from the denominator
    SELECT *
    FROM private_scope
    WHERE completion_rate IS NOT NULL
),
by_state AS (
    SELECT state, AVG(completion_rate) AS value
    FROM reported
    GROUP BY state
),
overall AS (
    SELECT 'ALL' AS state, AVG(completion_rate) AS value
    FROM reported
)
SELECT state, value FROM by_state
UNION ALL
SELECT state, value FROM overall
