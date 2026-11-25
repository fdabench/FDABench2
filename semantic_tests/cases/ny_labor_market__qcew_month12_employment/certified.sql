-- Certified metric: NYS QCEW monthly covered employment (New York State, all ownerships), by year, calendar month, NAICS sector.
-- Rule (BLS Handbook of Methods, QCEW): monthly employment = covered workers in the pay period that includes the 12th of
-- that month. Each quarterly record carries three such monthly counts (MNTH1EMP, MNTH2EMP, MNTH3EMP); a month's
-- employment is read from its own field and is never the quarter's three-month average.
WITH staged AS (
    SELECT
        TRY_CAST(CAST(YEAR AS VARCHAR) AS INTEGER) AS yr,
        TRY_CAST(QUARTER AS INTEGER)               AS qtr,
        TRIM(NAICS)                                AS naics,
        TRY_CAST(MNTH1EMP AS BIGINT)               AS m1_emp,
        TRY_CAST(MNTH2EMP AS BIGINT)               AS m2_emp,
        TRY_CAST(MNTH3EMP AS BIGINT)               AS m3_emp
    FROM fact_nys_qcew_quarterly
    WHERE AREATYPE = 'State'
      AND AREA = 'New York State'
      AND Owner = 'Total Private and Government'          -- all ownerships; avoids double counting component rows
      AND (NAICS = '00' OR NAICS_LEVEL = '2')             -- statewide total and 2-digit sectors
),
monthly AS (
    -- unpivot: month-in-quarter k maps to calendar month 3*(qtr-1)+k; value is that month's 12th-of-month pay-period count
    SELECT yr, 3 * (qtr - 1) + 1 AS month, naics, m1_emp AS emp FROM staged
    UNION ALL
    SELECT yr, 3 * (qtr - 1) + 2 AS month, naics, m2_emp AS emp FROM staged
    UNION ALL
    SELECT yr, 3 * (qtr - 1) + 3 AS month, naics, m3_emp AS emp FROM staged
)
SELECT yr AS year, month, naics, CAST(MAX(emp) AS DOUBLE) AS value   -- one published record per key; MAX guards against re-delivered duplicates
FROM monthly
WHERE yr IS NOT NULL AND month BETWEEN 1 AND 12 AND emp IS NOT NULL
GROUP BY yr, month, naics
