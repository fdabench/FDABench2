WITH staged AS (
    SELECT
        unitid,
        TRIM(state)                              AS state,
        TRIM(control)                            AS control,
        TRY_CAST(earnings_md_10yr AS DOUBLE)     AS earnings_md_10yr  -- 'NA' -> NULL
    FROM fact_scorecard_institution
),
for_profit AS (
    -- Rule: private control is split into nonprofit (2) and for-profit (3);
    -- a for-profit result uses control = '3' only, never the pooled private group.
    SELECT * FROM staged
    WHERE control = '3'
      AND earnings_md_10yr IS NOT NULL
),
by_state AS (
    SELECT state, AVG(earnings_md_10yr) AS value
    FROM for_profit
    GROUP BY state
),
national AS (
    SELECT 'ALL' AS state, AVG(earnings_md_10yr) AS value
    FROM for_profit
)
SELECT state, value FROM by_state
UNION ALL
SELECT state, value FROM national
