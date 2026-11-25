-- Certified metric: QCEW total covered wages (total compensation paid in the quarter,
-- NOT the UI-taxable portion) for every New York area, all ownerships, all industries.
WITH staged AS (
    SELECT
        area_fips,
        CAST(year AS VARCHAR)            AS year,
        CAST(qtr AS VARCHAR)             AS qtr,
        own_code,
        industry_code,
        size_code,
        CAST(total_qtrly_wages AS DOUBLE) AS total_qtrly_wages      -- total compensation (wages scope rule)
        -- taxable_qtrly_wages is deliberately NOT used: it is only the UI-taxable part of wages
    FROM fact_qcew_quarterly_ny
    WHERE area_fips LIKE '36%'                                       -- New York State and its counties
),
total_covered AS (
    SELECT *
    FROM staged
    WHERE own_code = '0'          -- total covered, all ownerships
      AND industry_code = '10'    -- total, all industries
      AND size_code = '0'         -- all establishment sizes
),
wages AS (
    -- Rule: QCEW wages = total compensation paid during the calendar quarter
    SELECT area_fips, year, qtr, SUM(total_qtrly_wages) AS value
    FROM total_covered
    GROUP BY area_fips, year, qtr
)
SELECT area_fips, year, qtr, value
FROM wages
ORDER BY area_fips, year, qtr
