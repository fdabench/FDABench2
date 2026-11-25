WITH applications AS (
    SELECT CAST(f.application_id AS VARCHAR) AS application_id,
           TRIM(CAST(f.activity_year AS VARCHAR)) AS activity_year,
           f.property_id
    FROM fact_hmda_applications AS f
),
property AS (
    SELECT property_id,
           TRIM(CAST(total_units AS VARCHAR)) AS total_units
    FROM dim_property
),
one_unit_applications AS (
    -- HMDA total_units: code '1' is the one-unit segment; '2','3','4' are
    -- separate multi-unit categories and are NOT part of the one-unit scope.
    SELECT DISTINCT a.application_id, a.activity_year
    FROM applications AS a
    JOIN property AS p ON p.property_id = a.property_id
    WHERE p.total_units = '1'
)
SELECT activity_year,
       CAST(COUNT(*) AS DOUBLE) AS value
FROM one_unit_applications
GROUP BY activity_year
ORDER BY activity_year
