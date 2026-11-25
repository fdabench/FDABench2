-- Certified metric: total gross annual applicant income in US dollars, by HMDA activity year.
-- Rule (HMDA LAR filing guide): the `income` field is gross annual income IN THOUSANDS OF DOLLARS.
WITH staged AS (
    SELECT
        activity_year,
        TRY_CAST(income AS DOUBLE) AS income_thousands
    FROM fact_hmda_applications
),
reported_income AS (
    -- keep only applications with a usable, positive reported income
    SELECT activity_year, income_thousands
    FROM staged
    WHERE income_thousands IS NOT NULL
      AND income_thousands > 0
),
income_usd AS (
    -- unit conversion: thousands of dollars -> dollars
    SELECT activity_year, income_thousands * 1000.0 AS income_dollars
    FROM reported_income
)
SELECT activity_year, SUM(income_dollars) AS value
FROM income_usd
GROUP BY activity_year
ORDER BY activity_year
