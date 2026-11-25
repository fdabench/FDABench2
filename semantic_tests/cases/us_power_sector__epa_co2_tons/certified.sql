-- Certified metric: annual CEMS CO2 mass by state, in US short tons (EPA Part 75 reporting unit).
WITH staged AS (
    SELECT
        CAST(year AS INTEGER)            AS year,
        state,
        CAST(co2_mass_tons AS DOUBLE)    AS co2_short_tons   -- Part 75 "CO2 (tons)" = US short tons (2,000 lb)
    FROM fact_cems_hourly_emissions
),
rule AS (
    -- Rule: keep the reported value in short tons; NO conversion to metric tonnes (x0.907184).
    -- Hours with no CO2 reported (NULL) contribute nothing.
    SELECT year, state, co2_short_tons
    FROM staged
    WHERE co2_short_tons IS NOT NULL
)
SELECT
    CAST(year AS VARCHAR)   AS year,
    state,
    SUM(co2_short_tons)     AS value      -- short tons of CO2
FROM rule
GROUP BY year, state
