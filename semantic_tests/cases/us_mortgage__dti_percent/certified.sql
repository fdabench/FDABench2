WITH staged AS (
    SELECT
        activity_year,
        TRY_CAST(debt_to_income_ratio AS DOUBLE) AS dti_raw
    FROM fact_hmda_applications
),
numeric_dti AS (
    -- Keep only exact numeric DTI values; range buckets ('20%-<30%', '>60%'), 'Exempt', 'NA' and NULL are excluded
    SELECT activity_year, dti_raw
    FROM staged
    WHERE dti_raw IS NOT NULL
),
dti_percent AS (
    -- Rule: HMDA DTI is already reported as a percentage (43 = 43%); do NOT divide by 100
    SELECT activity_year, dti_raw AS dti_pct
    FROM numeric_dti
),
by_year AS (
    SELECT activity_year, AVG(dti_pct) AS value FROM dti_percent GROUP BY activity_year
),
all_years AS (
    SELECT 'ALL' AS activity_year, AVG(dti_pct) AS value FROM dti_percent
)
SELECT activity_year, value FROM by_year
UNION ALL
SELECT activity_year, value FROM all_years
