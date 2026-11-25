-- Certified metric: FERC Form 1 income-statement amounts in US dollars,
-- by report year, utility_type (department: total / electric / gas / other / other1) and income line.
-- Rule (Form 1 General Instructions): "Enter in whole numbers (dollars or MWH) only, except where otherwise noted."
-- dollar_value is therefore already in whole dollars; it must NOT be rescaled as $000.
-- utility_type is a hierarchy ('total' = sum of the departments), so it is kept as a key:
-- never add 'total' rows to department rows. Company-wide figures use utility_type = 'total'.
WITH staged AS (
    SELECT
        CAST(report_year AS BIGINT)   AS report_year,
        CAST(utility_type AS VARCHAR) AS utility_type,
        CAST(income_type AS VARCHAR)  AS income_type,
        CAST(dollar_value AS DOUBLE)  AS reported_amount
    FROM fact_ferc1_income_statement
    WHERE dollar_value IS NOT NULL
),
unit_rule AS (
    -- reported unit = whole dollars, so dollars per reported unit = 1 (not 1000)
    SELECT 1.0 AS dollars_per_reported_unit
),
in_dollars AS (
    SELECT s.report_year, s.utility_type, s.income_type,
           s.reported_amount * u.dollars_per_reported_unit AS amount_dollars
    FROM staged s CROSS JOIN unit_rule u
)
SELECT report_year, utility_type, income_type, SUM(amount_dollars) AS value
FROM in_dollars
GROUP BY report_year, utility_type, income_type
