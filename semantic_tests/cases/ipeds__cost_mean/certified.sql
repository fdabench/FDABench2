WITH staged AS (
    SELECT
        unitid,
        TRIM(control) AS control,
        TRY_CAST(cost_attendance AS DOUBLE) AS cost_attendance_usd   -- 'NA' tokens become NULL
    FROM fact_scorecard_institution
),
published_cost AS (
    -- Rule: affordability = full published cost of attendance (sticker price),
    -- institutions with an available numeric amount only
    SELECT unitid, control, cost_attendance_usd
    FROM staged
    WHERE cost_attendance_usd IS NOT NULL
),
by_control AS (
    SELECT control, AVG(cost_attendance_usd) AS value
    FROM published_cost
    GROUP BY control
),
national AS (
    SELECT 'ALL' AS control, AVG(cost_attendance_usd) AS value
    FROM published_cost
)
SELECT control, value FROM by_control
UNION ALL
SELECT control, value FROM national
