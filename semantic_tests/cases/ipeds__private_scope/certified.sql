WITH staged AS (
    SELECT
        unitid,
        TRIM(state)                              AS state,
        TRIM(control)                            AS control,
        TRY_CAST(earnings_md_10yr AS DOUBLE)     AS earnings_md_10yr   -- 'NA' -> NULL
    FROM fact_scorecard_institution
),
private_institutions AS (
    -- IPEDS private control = private nonprofit (2) AND private for-profit (3)
    SELECT s.*
    FROM staged s
    WHERE s.control IN ('2', '3')
),
reported AS (
    SELECT * FROM private_institutions WHERE earnings_md_10yr IS NOT NULL
),
by_state AS (
    SELECT state, AVG(earnings_md_10yr) AS value FROM reported GROUP BY state
),
national AS (
    SELECT 'ALL' AS state, AVG(earnings_md_10yr) AS value FROM reported
)
SELECT state, value FROM by_state
UNION ALL
SELECT state, value FROM national
