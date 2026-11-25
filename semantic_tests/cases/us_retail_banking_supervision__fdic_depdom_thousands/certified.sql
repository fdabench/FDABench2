-- Certified metric: FDIC domestic deposits in US dollars, by report date and state.
-- Rule (FDIC API docs): DEPDOM is reported in thousands of dollars -> multiply by 1000.
WITH staged AS (
    SELECT
        CERT                                  AS cert,
        REPDTE                                AS report_date,
        COALESCE(STALP, 'UNKNOWN')            AS state,
        TRY_CAST(DEPDOM AS DOUBLE)            AS depdom_thousands
    FROM fact_fdic_financials_quarterly
    WHERE DEPDOM IS NOT NULL
),
converted AS (
    SELECT
        cert, report_date, state,
        depdom_thousands * 1000.0             AS depdom_usd   -- $thousands -> dollars
    FROM staged
    WHERE depdom_thousands IS NOT NULL
)
SELECT report_date, state, SUM(depdom_usd) AS value
FROM converted
GROUP BY report_date, state
