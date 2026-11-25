WITH staged AS (
    SELECT
        TRIM(unitid)                              AS unitid,
        TRIM(state)                               AS state,
        TRIM(control)                             AS control,
        TRY_CAST(cost_attendance AS DOUBLE)       AS cost_attendance  -- 'NA' -> NULL (unavailable, excluded)
    FROM fact_scorecard_institution
),
private_scope AS (
    -- Rule: private control = private nonprofit (2) AND private for-profit (3)
    SELECT unitid, state, cost_attendance
    FROM staged
    WHERE control IN ('2', '3')
      AND cost_attendance IS NOT NULL
),
by_state AS (
    SELECT state, AVG(cost_attendance) AS value
    FROM private_scope
    GROUP BY state
),
national AS (
    SELECT 'ALL' AS state, AVG(cost_attendance) AS value
    FROM private_scope
)
SELECT state, value FROM by_state
UNION ALL
SELECT state, value FROM national
