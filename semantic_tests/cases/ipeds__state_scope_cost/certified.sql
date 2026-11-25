-- Certified metric: mean published cost of attendance (USD) by institutional control,
-- national scope = the 50 states, DC AND all other jurisdictions (PR, GU, VI, AS, MP, FM, MH, PW).
WITH staged AS (
    SELECT
        unitid,
        TRIM(state)                              AS state,
        TRIM(control)                            AS control,
        TRY_CAST(cost_attendance AS DOUBLE)      AS cost_attendance   -- 'NA' sentinel -> NULL (unavailable)
    FROM fact_scorecard_institution
),
national_scope AS (
    -- Rule: the national grouping covers every location code in the snapshot;
    -- territories / other jurisdictions are retained, never filtered out.
    SELECT *
    FROM staged
    WHERE state IS NOT NULL
),
available AS (
    SELECT * FROM national_scope WHERE cost_attendance IS NOT NULL
),
by_control AS (
    SELECT control, AVG(cost_attendance) AS value
    FROM available
    GROUP BY control
),
all_controls AS (
    SELECT 'ALL' AS control, AVG(cost_attendance) AS value
    FROM available
)
SELECT control, value FROM by_control
UNION ALL
SELECT control, value FROM all_controls
