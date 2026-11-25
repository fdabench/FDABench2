-- Certified metric: EPA Part 75 unit operating hours by state, reporting year 2023.
-- Rule: operating_time_hours is the fraction of each clock hour the unit operated,
-- so operating hours = SUM(operating_time_hours), never a count of hourly records.
-- Scope: one reporting year (2023) so the hourly CEMS scan stays within the metric SLA.
WITH staged AS (
    SELECT
        CAST(year AS INTEGER)                  AS year,
        UPPER(TRIM(state))                     AS state,
        CAST(operating_time_hours AS DOUBLE)   AS operating_time_hours
    FROM fact_cems_hourly_emissions
    WHERE year = 2023 AND state IS NOT NULL
),
weighted_hours AS (
    -- each hourly record contributes only the operated fraction of the hour (0..1);
    -- a missing operating-time value contributes no operated time
    SELECT year, state, COALESCE(operating_time_hours, 0.0) AS operated_fraction_hours
    FROM staged
)
SELECT year, state, SUM(operated_fraction_hours) AS value
FROM weighted_hours
GROUP BY year, state
